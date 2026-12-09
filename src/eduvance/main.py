"""Point d'entrée : fabrique `create_app`, ressources ouvertes par `lifespan`."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance import __version__
from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.diagnostic.openai_classifier import OpenAIClassifier
from eduvance.agents.session.graph import SessionGraph
from eduvance.agents.tutor.agent import TutorAgent, TutorLimits
from eduvance.api.routers import (
    diagnostics,
    events,
    health,
    metrics,
    notions,
    sessions,
    twin,
)
from eduvance.config import Settings, get_settings
from eduvance.db.pool import DictPool, create_pool
from eduvance.logging_setup import setup_logging
from eduvance.observability.budget import BudgetPolicy, PriceTable, parse_prices
from eduvance.observability.tracing import Tracer, build_tracer
from eduvance.services.learning import RetrieverCourseSearch, SqlExerciseSource
from eduvance.services.rag.embeddings import OpenAIEmbedder
from eduvance.services.rag.reranker import LLMReranker
from eduvance.services.rag.retriever import (
    CourseRetriever,
    RetrievalError,
    RetrieverLimits,
)
from eduvance.services.source_checker.checker import (
    SourceChecker,
    SourceCheckerLimits,
)

logger = logging.getLogger(__name__)

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def build_settings_tracer(settings: Settings) -> Tracer:
    return build_tracer(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_base_url,
        environment=settings.langfuse_environment,
        release=__version__,
    )


def build_budget_policy(settings: Settings) -> BudgetPolicy:
    """Tarifs et plafond ; refuse un modèle utilisé sans tarif."""
    prices = PriceTable(parse_prices(settings.model_prices_usd), settings.eur_per_usd)
    models = [
        settings.diagnostic_model,
        settings.source_checker_model,
        settings.rag_embedding_model,  # mode « Apprends-moi »
    ]
    if settings.rag_session_mode == "rerank":
        models.append(settings.rag_rerank_model)
    for model in models:
        prices.price(model)  # UnknownModelPriceError : démarrage refusé
    return BudgetPolicy(prices, settings.session_hard_cap_eur)


def build_classifier(
    settings: Settings, tracer: Tracer | None = None
) -> OpenAIClassifier | None:
    """Classifieur partagé par les agents, ou None sans clé de modèle."""
    if not settings.openai_api_key:
        logger.warning("OPENAI_API_KEY absente : diagnostic et séances répondront 503.")
        return None
    return OpenAIClassifier(
        model=settings.diagnostic_model,
        api_key=settings.openai_api_key,
        max_output_tokens=settings.diagnostic_max_output_tokens,
        timeout_seconds=settings.diagnostic_timeout_seconds,
        callbacks=(tracer or Tracer()).langchain_callbacks(),
    )


def build_diagnostic_agent(
    settings: Settings, classifier: OpenAIClassifier, tracer: Tracer | None = None
) -> DiagnosticAgent:
    return DiagnosticAgent(
        classifier,
        DiagnosticLimits(
            # Marge au-dessus du délai HTTP : le délai du client s'applique d'abord.
            timeout_seconds=settings.diagnostic_timeout_seconds * 2 + 5,
            abstention_threshold=settings.diagnostic_abstention_threshold,
        ),
        tracer,
    )


def build_tutor_agent(
    settings: Settings, classifier: OpenAIClassifier, tracer: Tracer | None = None
) -> TutorAgent:
    return TutorAgent(
        classifier,
        TutorLimits(
            timeout_seconds=settings.tutor_timeout_seconds * 2 + 5,
            verdict_threshold=settings.tutor_verdict_threshold,
        ),
        tracer,
    )


def build_source_checker(
    settings: Settings, tracer: Tracer | None = None
) -> SourceChecker | None:
    """Source Checker sur son propre modèle, ou None sans clé de modèle."""
    if not settings.openai_api_key:
        return None
    classifier = OpenAIClassifier(
        model=settings.source_checker_model,
        api_key=settings.openai_api_key,
        max_output_tokens=settings.source_checker_max_output_tokens,
        timeout_seconds=settings.source_checker_timeout_seconds,
        callbacks=(tracer or Tracer()).langchain_callbacks(),
    )
    return SourceChecker(
        classifier,
        SourceCheckerLimits(
            timeout_seconds=settings.source_checker_timeout_seconds * 2 + 5,
            symbolic_timeout_seconds=settings.symbolic_timeout_seconds,
            max_assertions=settings.source_checker_max_assertions,
        ),
        settings.source_checker_model,
        tracer,
    )


async def build_learning_ports(
    settings: Settings, pool: DictPool, tracer: Tracer | None = None
) -> tuple[RetrieverCourseSearch | None, SqlExerciseSource | None]:
    """Ports du mode « Apprends-moi » : RAG sur le cours et banque d'exercices.
    Corpus non indexé ou pas de clé : le mode est indisponible (503), les deux
    autres fonctionnent à l'identique."""
    if not settings.openai_api_key:
        return None, None
    embedder = OpenAIEmbedder(
        model=settings.rag_embedding_model,
        api_key=settings.openai_api_key,
        timeout_seconds=settings.rag_embedding_timeout_seconds,
        tracer=tracer,
    )
    reranker = None
    if settings.rag_session_mode == "rerank":
        reranker = LLMReranker(
            OpenAIClassifier(
                model=settings.rag_rerank_model,
                api_key=settings.openai_api_key,
                max_output_tokens=settings.rag_rerank_max_output_tokens,
                timeout_seconds=settings.rag_rerank_timeout_seconds,
                callbacks=(tracer or Tracer()).langchain_callbacks(),
            )
        )
    try:
        retriever = await CourseRetriever.load(
            pool,
            embedder,
            settings.rag_chapter,
            RetrieverLimits(
                max_query_chars=settings.rag_max_query_chars,
                candidates=settings.rag_candidates,
                rerank_candidates=settings.rag_rerank_candidates,
                timeout_seconds=settings.rag_rerank_timeout_seconds
                + settings.rag_embedding_timeout_seconds,
            ),
            reranker,
            tracer,
        )
    except RetrievalError:
        logger.warning(
            "Corpus « %s » non indexé : mode « Apprends-moi » indisponible.",
            settings.rag_chapter,
        )
        return None, None
    return (
        RetrieverCourseSearch(retriever, settings.rag_session_mode),
        SqlExerciseSource(pool, settings.rag_chapter),
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Ouvre le pool et le checkpointer au démarrage, les ferme à l'arrêt."""
    settings = get_settings()
    setup_logging(settings.log_level)
    async with create_pool(settings.database_url, settings) as pool:
        app.state.pool = pool
        # Tables du checkpointer : créées si absentes, sans effet sinon.
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()

        tracer = build_settings_tracer(settings)
        app.state.tracer = tracer
        classifier = build_classifier(settings, tracer)
        checker = build_source_checker(settings, tracer)
        app.state.diagnostic_agent = None
        app.state.session_graph = None
        if classifier is not None and checker is not None:
            await checker.warm_up()
            diagnostic = build_diagnostic_agent(settings, classifier, tracer)
            app.state.diagnostic_agent = diagnostic
            course, exercises = await build_learning_ports(settings, pool, tracer)
            app.state.session_graph = SessionGraph(
                diagnostic,
                build_tutor_agent(settings, classifier, tracer),
                checker,
                checkpointer,
                settings.diagnostic_model,
                tracer,
                build_budget_policy(settings),
                course,
                exercises,
            )
        logger.info("Pool Postgres ouvert.")
        try:
            yield
        finally:
            # Les tours en flux commencés vont au bout avant la fermeture du pool.
            await drain_stream_tasks(app)
            # Envoie les traces en attente avant l'arrêt.
            tracer.shutdown()
    logger.info("Pool Postgres fermé.")


async def drain_stream_tasks(app: FastAPI) -> None:
    tasks: set[asyncio.Task[None]] = app.state.stream_tasks
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)


def create_app(lifespan_handler: Lifespan = lifespan) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="EDUVANCE API",
        description="Jumeau pédagogique — journal d'événements et projection",
        version=__version__,
        lifespan=lifespan_handler,
        root_path=settings.root_path,
    )
    # Tours servis en SSE : référence forte tant qu'ils tournent.
    app.state.stream_tasks = set()
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=False,
            allow_methods=["GET", "POST", "OPTIONS"],
            allow_headers=["Authorization", "Content-Type"],
        )
    app.include_router(health.router)
    app.include_router(events.router)
    app.include_router(twin.router)
    app.include_router(diagnostics.router)
    app.include_router(sessions.router)
    app.include_router(metrics.router)
    app.include_router(notions.router)
    mount_web(app, Path(settings.web_dist))
    return app


def mount_web(app: FastAPI, dist: Path) -> None:
    """Sert l'interface React sous /app quand son build est présent."""
    if (dist / "index.html").is_file():
        app.mount("/app", StaticFiles(directory=dist, html=True), name="web")
    else:
        logger.info("Interface non construite (%s absent) : API seule.", dist)


def __getattr__(name: str) -> FastAPI:
    # `uvicorn eduvance.main:app` : l'application n'est construite qu'à la
    # demande, jamais à l'import (pas d'état global, tests sans variables
    # d'environnement).
    if name == "app":
        return create_app()
    raise AttributeError(name)
