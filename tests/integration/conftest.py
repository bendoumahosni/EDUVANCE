"""Tests d'intégration : vraie base PostgreSQL, migrations Alembic appliquées.

Le journal étant append-only, on ne nettoie jamais la base entre les tests :
chaque test travaille sur des élèves aux identifiants neufs.
"""

import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from alembic import command
from alembic.config import Config
from fastapi import FastAPI

from eduvance.api.dependencies import get_pool
from eduvance.auth.principal import Principal
from eduvance.auth.verify import get_principal
from eduvance.config import get_settings
from eduvance.db.pool import DictPool, create_pool
from eduvance.main import create_app

ROOT = Path(__file__).resolve().parents[2]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in str(item.path):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def database_url() -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.fail(
            "TEST_DATABASE_URL est requis pour les tests d'intégration "
            "(ou lancer : pytest -m 'not integration')."
        )
    os.environ["DATABASE_URL"] = url
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "migrations"))
    command.upgrade(config, "head")
    return url


@pytest_asyncio.fixture(scope="session")
async def pool(database_url: str) -> AsyncIterator[DictPool]:
    async with create_pool(database_url, get_settings()) as p:
        yield p


@asynccontextmanager
async def _no_resources(app: FastAPI) -> AsyncIterator[None]:
    yield


AsPrincipal = Callable[..., None]


@pytest.fixture
def app(pool: DictPool) -> FastAPI:
    app = create_app(lifespan_handler=_no_resources)
    app.dependency_overrides[get_pool] = lambda: pool
    return app


@pytest.fixture
def as_principal(app: FastAPI) -> AsPrincipal:
    def _set(subject: str = "service", *roles: str) -> None:
        principal = Principal(subject=subject, roles=frozenset(roles))
        app.dependency_overrides[get_principal] = lambda: principal

    return _set


@pytest_asyncio.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        yield c
