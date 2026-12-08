"""Point d'entrée : fabrique `create_app`, ressources ouvertes par `lifespan`."""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance import __version__
from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.diagnostic.openai_classifier import OpenAIClassifier
from eduvance.agents.session.graph import SessionGraph
from eduvance.agents.tutor.agent import TutorAgent, TutorLimits
from eduvance.api.routers import diagnostics, events, health, metrics, sessions, twin
from eduvance.config import Settings, get_settings
from eduvance.db.pool import create_pool
from eduvance.logging_setup import setup_logging
from eduvance.observability.budget import BudgetPolicy, PriceTable, parse_prices
from eduvance.observability.tracing import Tracer, build_tracer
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
    for model in (settings.diagnostic_model, settings.source_checker_model):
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
            app.state.session_graph = SessionGraph(
                diagnostic,
                build_tutor_agent(settings, classifier, tracer),
                checker,
                checkpointer,
                settings.diagnostic_model,
                tracer,
                build_budget_policy(settings),
            )
        logger.info("Pool Postgres ouvert.")
        try:
            yield
        finally:
            # Envoie les traces en attente avant l'arrêt.
            tracer.shutdown()
    logger.info("Pool Postgres fermé.")


def create_app(lifespan_handler: Lifespan = lifespan) -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="EDUVANCE API",
        description="Jumeau pédagogique — journal d'événements et projection",
        version=__version__,
        lifespan=lifespan_handler,
        root_path=settings.root_path,
    )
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
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn eduvance.main:app` : l'application n'est construite qu'à la
    # demande, jamais à l'import (pas d'état global, tests sans variables
    # d'environnement).
    if name == "app":
        return create_app()
    raise AttributeError(name)
