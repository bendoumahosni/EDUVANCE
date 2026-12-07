"""Point d'entrée : fabrique `create_app`, ressources ouvertes par `lifespan`."""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from eduvance import __version__
from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.diagnostic.openai_classifier import OpenAIClassifier
from eduvance.api.routers import diagnostics, events, health, twin
from eduvance.config import Settings, get_settings
from eduvance.db.pool import create_pool
from eduvance.logging_setup import setup_logging

logger = logging.getLogger(__name__)

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


def build_diagnostic_agent(settings: Settings) -> DiagnosticAgent | None:
    """Agent Diagnostic, ou None si aucune clé de modèle n'est configurée."""
    if not settings.openai_api_key:
        logger.warning("OPENAI_API_KEY absente : /diagnostics répondra 503.")
        return None
    classifier = OpenAIClassifier(
        model=settings.diagnostic_model,
        api_key=settings.openai_api_key,
        max_output_tokens=settings.diagnostic_max_output_tokens,
        timeout_seconds=settings.diagnostic_timeout_seconds,
    )
    return DiagnosticAgent(
        classifier,
        DiagnosticLimits(
            # Marge au-dessus du délai HTTP : le délai du client s'applique d'abord.
            timeout_seconds=settings.diagnostic_timeout_seconds * 2 + 5,
            abstention_threshold=settings.diagnostic_abstention_threshold,
        ),
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Ouvre le pool au démarrage, le ferme à l'arrêt."""
    settings = get_settings()
    setup_logging(settings.log_level)
    async with create_pool(settings.database_url, settings) as pool:
        app.state.pool = pool
        app.state.diagnostic_agent = build_diagnostic_agent(settings)
        logger.info("Pool Postgres ouvert.")
        yield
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
    return app


def __getattr__(name: str) -> FastAPI:
    # `uvicorn eduvance.main:app` : l'application n'est construite qu'à la
    # demande, jamais à l'import (pas d'état global, tests sans variables
    # d'environnement).
    if name == "app":
        return create_app()
    raise AttributeError(name)
