"""Mode « Apprends-moi » de bout en bout, sur une vraie base.

Exercices choisis par SQL dans la banque chargée, réponses corrigées par le
code, preuves `assisted` au journal ; la séance suivante relit le journal pour
ne pas reproposer ce qui a déjà été tenté.
"""

import logging
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance.api.dependencies import get_session_graph
from eduvance.catalogue.loader import load_fiches
from eduvance.config import get_settings
from eduvance.db.pool import DictPool
from eduvance.db.repositories.exercises import ExerciseRepository
from eduvance.services.exercises.bank import read_exercises
from eduvance.services.learning import SqlExerciseSource
from tests.factories import (
    FakeCourseSearch,
    ScriptedClassifier,
    build_session_graph,
    learn_script,
    make_fiche,
)
from tests.integration.conftest import AsPrincipal

CORPUS = Path(__file__).resolve().parents[2] / "data" / "corpus" / "derivabilite"
NOTION = "derivee-composee"
ANSWERS = {e.id: e.expected for e in read_exercises(CORPUS, chapter="derivabilite")}


@pytest.fixture
async def learning_app(app: FastAPI, pool: DictPool, database_url: str) -> FastAPI:
    await load_fiches(database_url, [make_fiche("TST-980")])
    chapter = get_settings().rag_chapter
    async with pool.connection() as conn, conn.transaction():
        repo = ExerciseRepository(conn)
        for exercise in read_exercises(CORPUS, chapter=chapter):
            await repo.upsert(exercise)
    saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    await saver.setup()
    graph = build_session_graph(
        ScriptedClassifier(learn_script()),
        saver,
        course=FakeCourseSearch(),
        exercises=SqlExerciseSource(pool, chapter),
    )
    app.dependency_overrides[get_session_graph] = lambda: graph
    return app


def _start(student: uuid.UUID) -> dict[str, Any]:
    return {
        "session_id": str(uuid.uuid4()),
        "student_id": str(student),
        "notion_id": NOTION,
        "mode": "learn_notion",
    }


async def _events(pool: DictPool, student: uuid.UUID) -> list[dict[str, Any]]:
    async with pool.connection() as conn:
        cur = await conn.execute(
            "SELECT kind, outcome, notion_id, payload FROM events"
            " WHERE student_id = %s ORDER BY seq",
            (student,),
        )
        return list(await cur.fetchall())


async def test_learn_session_through_the_api_and_its_journal(
    learning_app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
) -> None:
    student = uuid.uuid4()
    as_principal(str(student))

    notions = await client.get("/notions")
    assert notions.status_code == 200
    assert {"id": NOTION, "title": "Dérivée d'une fonction composée"} in notions.json()

    body = _start(student)
    first = await client.post("/sessions", json=body)
    assert first.status_code == 201, first.text
    out = first.json()
    assert out["status"] == "awaiting_answer"
    exercise = out["exercise"]
    assert set(exercise) == {"id", "title", "statement", "check_kind", "choices"}
    assert out["citations"][0]["ref"] == "cours#composee"
    practice_id = exercise["id"]

    url = f"/sessions/{body['session_id']}/answer"
    second = (await client.post(url, json={"answer": ANSWERS[practice_id]})).json()
    verification_id = second["exercise"]["id"]
    assert verification_id != practice_id
    third = (await client.post(url, json={"answer": ANSWERS[verification_id]})).json()
    assert third["status"] == "closed" and third["exercise"] is None

    events = await _events(pool, student)
    assert [(e["kind"], e["outcome"], e["notion_id"]) for e in events] == [
        ("assisted", "success", NOTION),
        ("assisted", "success", NOTION),
    ]
    assert [e["payload"]["exercise_id"] for e in events] == [
        practice_id,
        verification_id,
    ]

    # Séance suivante : ni l'un ni l'autre exercice n'est reproposé.
    again = (await client.post("/sessions", json=_start(student))).json()
    assert again["exercise"]["id"] not in {practice_id, verification_id}


async def test_learn_mode_needs_no_production_but_a_known_mode(
    learning_app: FastAPI, client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    student = uuid.uuid4()
    as_principal(str(student))
    bad = _start(student) | {"mode": "teach_me"}
    assert (await client.post("/sessions", json=bad)).status_code == 422
    own_answer = _start(student) | {"mode": "understand_answer"}
    assert (await client.post("/sessions", json=own_answer)).status_code == 422


async def test_learn_mode_is_unavailable_without_course_index(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    database_url: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await load_fiches(database_url, [make_fiche("TST-981")])
    saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    await saver.setup()
    graph = build_session_graph(ScriptedClassifier(learn_script()), saver)
    app.dependency_overrides[get_session_graph] = lambda: graph
    student = uuid.uuid4()
    as_principal(str(student))
    # Gestionnaire posé sur le logger lui-même : setup_logging(force=True), au
    # démarrage de l'app, retire ceux de la racine ; et le fileConfig d'Alembic
    # (migrations de la base de test) désactive les loggers déjà créés.
    sessions_logger = logging.getLogger("eduvance.api.routers.sessions")
    was_disabled, sessions_logger.disabled = sessions_logger.disabled, False
    sessions_logger.addHandler(caplog.handler)
    try:
        resp = await client.post("/sessions", json=_start(student))
    finally:
        sessions_logger.removeHandler(caplog.handler)
        sessions_logger.disabled = was_disabled
    assert resp.status_code == 503
    # L'élève voit un message générique ; l'exploitation voit la cause.
    assert "corpus non indexé" in caplog.text
    assert "corpus" not in resp.json()["detail"]
