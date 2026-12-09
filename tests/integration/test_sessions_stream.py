"""Tours de séance en flux SSE : étapes annoncées à leur début, puis le même
tour qu'en JSON.

Le flux ne porte jamais le coût (invariant 12), et les erreurs arrivent en
événement `error` une fois le flux ouvert.
"""

import json
import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance.api.dependencies import get_session_graph
from eduvance.catalogue.loader import load_fiches
from eduvance.db.pool import DictPool
from tests.factories import (
    ScriptedClassifier,
    build_session_graph,
    make_fiche,
    session_script,
)
from tests.integration.conftest import AsPrincipal

CODE = "TST-811"


@pytest.fixture
async def catalogue(database_url: str) -> None:
    await load_fiches(database_url, [make_fiche(CODE)])


async def _install(app: FastAPI, pool: DictPool, label: str = CODE) -> None:
    saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    await saver.setup()
    graph = build_session_graph(ScriptedClassifier(session_script(label=label)), saver)
    app.dependency_overrides[get_session_graph] = lambda: graph


def _body(student: uuid.UUID) -> dict[str, Any]:
    return {
        "session_id": str(uuid.uuid4()),
        "student_id": str(student),
        "notion_id": "derivee-composee",
        "statement": r"Calculer $f'(x)$ pour $f(x)=\sin(2x)$.",
        "production": r"$f'(x)=\cos(2x)$",
    }


def _events(text: str) -> list[tuple[str, Any]]:
    """Découpe un corps `text/event-stream` en (événement, données)."""
    events: list[tuple[str, Any]] = []
    for block in text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    return events


async def test_stream_announces_steps_then_the_same_turn_as_json(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    await _install(app, pool)
    student = uuid.uuid4()
    as_principal(str(student))
    body = _body(student)

    resp = await client.post("/sessions/stream", json=body)
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith("text/event-stream")
    events = _events(resp.text)
    names = [name for name, _ in events]
    assert names == ["progress", "progress", "turn"]
    # Vérification par le calcul d'abord (invariant 7), puis le Diagnostic.
    assert [data for _, data in events[:2]] == [
        {"step": "verify_production", "label": "Je vérifie ton calcul…"},
        {"step": "diagnose", "label": "Je lis ta production…"},
    ]
    turn = events[-1][1]
    assert turn["status"] == "awaiting_answer"
    assert turn["message"] == f"Question discriminante {CODE}"
    # Jamais de coût ni de tokens dans le flux.
    assert "cost" not in resp.text and "token" not in resp.text

    answer = await client.post(
        f"/sessions/{body['session_id']}/answer/stream",
        json={"answer": "je garde la même règle"},
    )
    events = _events(answer.text)
    assert ("progress", {"step": "assess", "label": "Je lis ta réponse…"}) in events
    name, final = events[-1]
    assert name == "turn" and final["status"] == "closed"

    # Le tour en flux est journalisé comme le tour JSON.
    twin = (await client.get(f"/twin/{student}")).json()
    evidence = twin["notions"][0]["evidence"]
    assert evidence["autonomous_failure"] == 1
    assert evidence["assisted_count"] == 1


async def test_stream_errors_arrive_as_events(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    await _install(app, pool)
    student = uuid.uuid4()
    as_principal(str(student))

    unknown = await client.post(
        f"/sessions/{uuid.uuid4()}/answer/stream", json={"answer": "x"}
    )
    assert _events(unknown.text) == [
        ("error", {"status": 404, "detail": "Séance introuvable."})
    ]

    body = _body(student)
    assert (await client.post("/sessions/stream", json=body)).status_code == 200
    again = _events((await client.post("/sessions/stream", json=body)).text)
    assert again == [("error", {"status": 409, "detail": "Cette séance existe déjà."})]


async def test_stream_refuses_to_start_for_another_student(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    await _install(app, pool)
    as_principal(str(uuid.uuid4()))
    resp = await client.post("/sessions/stream", json=_body(uuid.uuid4()))
    # Refus avant l'ouverture du flux : un vrai code HTTP.
    assert resp.status_code == 403
