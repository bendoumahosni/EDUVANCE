"""Séance complète sur une vraie base, avec le checkpointer Postgres.

production → diagnostic → question discriminante → réponse → remédiation,
et AC-7 de bout en bout : la partie Tuteur ne bouge ni l'estimation ni la
confiance du jumeau.
"""

import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.session.graph import SessionGraph
from eduvance.agents.tutor.agent import TutorAgent, TutorLimits
from eduvance.api.dependencies import get_session_graph
from eduvance.catalogue.loader import load_fiches
from eduvance.db.pool import DictPool
from tests.factories import ScriptedClassifier, make_fiche, session_script
from tests.integration.conftest import AsPrincipal

WRITER = ("service", "twin-writer")
CODE = "TST-801"


@pytest.fixture
async def catalogue(database_url: str) -> None:
    await load_fiches(database_url, [make_fiche(CODE)])


async def _graph(pool: DictPool, classifier: ScriptedClassifier) -> SessionGraph:
    saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    await saver.setup()
    return SessionGraph(
        DiagnosticAgent(classifier, DiagnosticLimits(5, 0.5)),
        TutorAgent(classifier, TutorLimits(timeout_seconds=5, verdict_threshold=0.6)),
        saver,
        "fake-model",
    )


async def _install(
    app: FastAPI, pool: DictPool, classifier: ScriptedClassifier
) -> SessionGraph:
    graph = await _graph(pool, classifier)
    app.dependency_overrides[get_session_graph] = lambda: graph
    return graph


def _start_body(student: uuid.UUID, **overrides: Any) -> dict[str, Any]:
    body = {
        "session_id": str(uuid.uuid4()),
        "student_id": str(student),
        "notion_id": "derivee-composee",
        "statement": r"Calculer $f'(x)$ pour $f(x)=\sin(2x)$.",
        "production": r"$f'(x)=\cos(2x)$",
    }
    return body | overrides


async def _notion(client: httpx.AsyncClient, student: uuid.UUID) -> dict[str, Any]:
    twin = (await client.get(f"/twin/{student}")).json()
    notion: dict[str, Any] = twin["notions"][0]
    return notion


async def test_full_session_and_tutor_never_moves_mastery(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    classifier = ScriptedClassifier(session_script(label=CODE))
    await _install(app, pool, classifier)
    student = uuid.uuid4()
    as_principal(str(student))  # l'élève agit pour lui-même
    body = _start_body(student)

    first = await client.post("/sessions", json=body)
    assert first.status_code == 201, first.text
    assert first.json() == {
        "session_id": body["session_id"],
        "status": "awaiting_answer",
        "message": f"Question discriminante {CODE}",
    }

    before = await _notion(client, student)
    assert before["evidence"]["autonomous_failure"] == 1

    second = await client.post(
        f"/sessions/{body['session_id']}/answer",
        json={"answer": "je garde la même règle"},
    )
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "closed"
    assert second.json()["message"] == "Dérive $(2x)^2$ de deux façons et compare."

    after = await _notion(client, student)
    # AC-7 : la partie Tuteur s'inscrit en `assisted`, rien d'autre ne bouge.
    assert (after["estimate"], after["confidence"]) == (
        before["estimate"],
        before["confidence"],
    )
    assert after["evidence"]["assisted_count"] == 1
    assert after["evidence"]["autonomous_failure"] == 1

    # Ni identifiant d'élève ni identifiant de séance dans les appels au modèle.
    sent = classifier.sent_text()
    assert str(student) not in sent and body["session_id"] not in sent


async def test_session_survives_a_new_graph_instance(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    """L'état de séance vit dans Postgres, pas dans la mémoire du processus."""
    as_principal(*WRITER)
    await _install(app, pool, ScriptedClassifier(session_script(label=CODE)))
    body = _start_body(uuid.uuid4())
    assert (await client.post("/sessions", json=body)).status_code == 201

    await _install(app, pool, ScriptedClassifier(session_script(label=CODE)))
    resp = await client.post(
        f"/sessions/{body['session_id']}/answer", json={"answer": "réponse"}
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "closed"


async def test_unclassified_session_closes_at_once(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    as_principal(*WRITER)
    await _install(app, pool, ScriptedClassifier(session_script(label="unclassified")))
    body = _start_body(uuid.uuid4())
    resp = await client.post("/sessions", json=body)
    assert resp.status_code == 201
    assert resp.json()["status"] == "closed"

    again = await client.post(
        f"/sessions/{body['session_id']}/answer", json={"answer": "x"}
    )
    assert again.status_code == 409


async def test_closed_session_rejects_a_second_answer(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    as_principal(*WRITER)
    await _install(app, pool, ScriptedClassifier(session_script(label=CODE)))
    body = _start_body(uuid.uuid4())
    await client.post("/sessions", json=body)
    url = f"/sessions/{body['session_id']}/answer"
    assert (await client.post(url, json={"answer": "a"})).status_code == 200
    assert (await client.post(url, json={"answer": "b"})).status_code == 409


async def test_duplicate_session_id_conflicts(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    as_principal(*WRITER)
    await _install(app, pool, ScriptedClassifier(session_script(label=CODE)))
    body = _start_body(uuid.uuid4())
    assert (await client.post("/sessions", json=body)).status_code == 201
    assert (await client.post("/sessions", json=body)).status_code == 409


async def test_other_students_session_is_not_found(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    catalogue: None,
) -> None:
    owner, intruder = uuid.uuid4(), uuid.uuid4()
    await _install(app, pool, ScriptedClassifier(session_script(label=CODE)))
    as_principal(str(owner))
    body = _start_body(owner)
    assert (await client.post("/sessions", json=body)).status_code == 201

    as_principal(str(intruder))
    url = f"/sessions/{body['session_id']}/answer"
    assert (await client.post(url, json={"answer": "x"})).status_code == 404
    unknown = f"/sessions/{uuid.uuid4()}/answer"
    assert (await client.post(unknown, json={"answer": "x"})).status_code == 404
    # Un élève ne démarre pas de séance au nom d'un autre.
    forged = await client.post("/sessions", json=_start_body(owner))
    assert forged.status_code == 403


async def test_sessions_unavailable_without_model(
    client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    as_principal(*WRITER)
    resp = await client.post("/sessions", json=_start_body(uuid.uuid4()))
    assert resp.status_code == 503
