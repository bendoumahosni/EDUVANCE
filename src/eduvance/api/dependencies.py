"""Dépendances FastAPI : les endpoints demandent leurs ressources, les tests
les remplacent par `app.dependency_overrides`."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from eduvance.agents.diagnostic.graph import DiagnosticAgent
from eduvance.config import get_settings
from eduvance.db.pool import DictPool
from eduvance.services.diagnostic_service import DiagnosticService
from eduvance.services.knowledge_engine import KnowledgeEngine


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
