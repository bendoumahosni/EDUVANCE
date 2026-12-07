"""Contrôle d'accès des endpoints du jumeau, sans base de données."""

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager

import httpx
import pytest
from fastapi import FastAPI

from eduvance.api.dependencies import get_pool
from eduvance.auth.principal import Principal
from eduvance.auth.verify import get_principal
from eduvance.main import create_app
from tests.factories import event_body


@asynccontextmanager
async def _no_resources(app: FastAPI) -> AsyncIterator[None]:
    yield


class _PoolNotAllowed:
    """Toute tentative d'accès à la base fait échouer le test."""

    def connection(self) -> None:
        raise AssertionError("L'accès aurait dû être refusé avant la base.")


@pytest.fixture
def app() -> Iterator[FastAPI]:
    app = create_app(lifespan_handler=_no_resources)
    app.dependency_overrides[get_pool] = lambda: _PoolNotAllowed()
    yield app


def _as(app: FastAPI, subject: str, *roles: str) -> None:
    principal = Principal(subject=subject, roles=frozenset(roles))
    app.dependency_overrides[get_principal] = lambda: principal


async def _call(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://t") as c:
        return await c.request(method, url, **kw)  # type: ignore[arg-type]


async def test_missing_token_is_401(app: FastAPI) -> None:
    resp = await _call(app, "GET", f"/twin/{uuid.uuid4()}")
    assert resp.status_code == 401


async def test_student_cannot_read_another_twin(app: FastAPI) -> None:
    _as(app, str(uuid.uuid4()))
    resp = await _call(app, "GET", f"/twin/{uuid.uuid4()}")
    assert resp.status_code == 403


async def test_student_cannot_write_evidence(app: FastAPI) -> None:
    student = uuid.uuid4()
    _as(app, str(student))
    resp = await _call(app, "POST", "/events", json=event_body(student_id=student))
    assert resp.status_code == 403


async def test_rebuild_requires_admin(app: FastAPI) -> None:
    _as(app, "service", "twin-writer", "teacher")
    resp = await _call(app, "POST", f"/twin/{uuid.uuid4()}/rebuild")
    assert resp.status_code == 403
