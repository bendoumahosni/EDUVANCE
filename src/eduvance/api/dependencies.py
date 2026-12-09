"""Dépendances FastAPI : les endpoints demandent leurs ressources, les tests
les remplacent par `app.dependency_overrides`."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from eduvance.agents.diagnostic.graph import DiagnosticAgent
from eduvance.agents.session.graph import SessionGraph
from eduvance.config import get_settings
from eduvance.db.pool import DictPool
from eduvance.services.acceptance_metrics import (
    AcceptanceMetrics,
    AcceptanceThresholds,
)
from eduvance.services.diagnostic_service import DiagnosticService
from eduvance.services.knowledge_engine import KnowledgeEngine
from eduvance.services.session_service import SessionService
from eduvance.services.twin_service import TwinService


def get_pool(request: Request) -> DictPool:
    pool: DictPool = request.app.state.pool
    return pool


PoolDep = Annotated[DictPool, Depends(get_pool)]


def get_knowledge_engine(pool: PoolDep) -> KnowledgeEngine:
    return KnowledgeEngine(pool)


KnowledgeEngineDep = Annotated[KnowledgeEngine, Depends(get_knowledge_engine)]


def get_diagnostic_agent(request: Request) -> DiagnosticAgent:
    agent: DiagnosticAgent | None = getattr(request.app.state, "diagnostic_agent", None)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Le diagnostic n'est pas configuré.",
        )
    return agent


def get_diagnostic_service(
    pool: PoolDep,
    engine: KnowledgeEngineDep,
    agent: Annotated[DiagnosticAgent, Depends(get_diagnostic_agent)],
) -> DiagnosticService:
    return DiagnosticService(pool, agent, engine, get_settings().diagnostic_model)


DiagnosticServiceDep = Annotated[DiagnosticService, Depends(get_diagnostic_service)]


def get_session_graph(request: Request) -> SessionGraph:
    graph: SessionGraph | None = getattr(request.app.state, "session_graph", None)
    if graph is None:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Les séances ne sont pas configurées.",
        )
    return graph


def get_session_service(
    pool: PoolDep,
    engine: KnowledgeEngineDep,
    graph: Annotated[SessionGraph, Depends(get_session_graph)],
) -> SessionService:
    return SessionService(pool, graph, engine)


SessionServiceDep = Annotated[SessionService, Depends(get_session_service)]


def get_acceptance_metrics(pool: PoolDep) -> AcceptanceMetrics:
    settings = get_settings()
    return AcceptanceMetrics(
        pool,
        AcceptanceThresholds(
            max_false_positive_rate=settings.ac4_max_false_positive_rate,
            max_dispute_rate=settings.ac6_max_dispute_rate,
            min_unclassified_rate=settings.ac5_min_unclassified_rate,
            max_unclassified_rate=settings.ac5_max_unclassified_rate,
            target_cost_eur=settings.session_target_cost_eur,
            hard_cap_eur=settings.session_hard_cap_eur,
            first_reply_p90_ms=settings.first_reply_p90_ms,
            min_sample=settings.acceptance_min_sample,
        ),
    )


AcceptanceMetricsDep = Annotated[AcceptanceMetrics, Depends(get_acceptance_metrics)]


def get_twin_service(pool: PoolDep, engine: KnowledgeEngineDep) -> TwinService:
    return TwinService(pool, engine)


TwinServiceDep = Annotated[TwinService, Depends(get_twin_service)]
