"""Consultation et contestation du jumeau (cahier §4.2), sur une vraie base.

« Ce n'est pas ce que j'ai fait » : un événement `dispute` au journal, la
confiance baisse, l'estimation ne bouge pas, une question supplémentaire est
renvoyée — et le rejeu redonne exactement le même état. La réponse à cette
question est évaluée par le Tuteur, une seule fois, et s'inscrit en `assisted`.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance.agents.session.graph import REPLY_REFUTED
from eduvance.api.dependencies import get_acceptance_metrics, get_session_graph
from eduvance.auth import roles
from eduvance.catalogue.loader import load_fiches
from eduvance.db.pool import DictPool
from eduvance.services.acceptance_metrics import (
    AcceptanceMetrics,
    AcceptanceThresholds,
)
from eduvance.services.twin_service import follow_up_session_id
from tests.factories import (
    ScriptedClassifier,
    build_session_graph,
    event_body,
    make_fiche,
    session_script,
)
from tests.integration.conftest import AsPrincipal

CODE = "TST-990"
NOTION = "derivee-composee"


@pytest.fixture
async def diagnosed(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
    database_url: str,
) -> uuid.UUID:
    """Un élève dont la production a été classée dans la fiche CODE."""
    await load_fiches(database_url, [make_fiche(CODE)])
    saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    await saver.setup()
    graph = build_session_graph(ScriptedClassifier(session_script(label=CODE)), saver)
    app.dependency_overrides[get_session_graph] = lambda: graph
    student = uuid.uuid4()
    as_principal(str(student))
    body = {
        "session_id": str(uuid.uuid4()),
        "student_id": str(student),
        "notion_id": NOTION,
        "statement": r"Dériver $f(x)=\sin(2x)$.",
        "production": r"$f'(x)=\cos(2x)$",
    }
    assert (await client.post("/sessions", json=body)).status_code == 201
    return student


async def _evidence(client: httpx.AsyncClient, student: uuid.UUID) -> list[Any]:
    resp = await client.get(f"/twin/{student}/evidence", params={"notion_id": NOTION})
    assert resp.status_code == 200, resp.text
    items: list[Any] = resp.json()
    return items


async def _notion(client: httpx.AsyncClient, student: uuid.UUID) -> dict[str, Any]:
    notion: dict[str, Any] = (await client.get(f"/twin/{student}")).json()["notions"][0]
    return notion


async def test_student_reads_evidence_and_disputes_it(
    client: httpx.AsyncClient, diagnosed: uuid.UUID, as_principal: AsPrincipal
) -> None:
    student = diagnosed
    [diagnosis] = await _evidence(client, student)
    assert diagnosis["misconception"] == CODE
    assert diagnosis["fiche_title"] == f"Fiche de test {CODE}"
    assert diagnosis["production"] == r"$f'(x)=\cos(2x)$"
    assert diagnosis["disputable"] and not diagnosis["disputed"]
    before = await _notion(client, student)

    resp = await client.post(
        f"/twin/{student}/disputes",
        json={"event_id": diagnosis["id"], "comment": "J'ai oublié, pas confondu."},
    )
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["created"] and out["follow_up"] == f"Question discriminante {CODE}"

    after = await _notion(client, student)
    # La confiance baisse ; l'estimation, jamais (deux champs distincts).
    assert after["confidence"] < before["confidence"]
    assert after["estimate"] == before["estimate"]
    assert after["evidence"]["dispute_count"] == 1

    items = await _evidence(client, student)
    original = next(i for i in items if i["id"] == diagnosis["id"])
    dispute = next(i for i in items if i["kind"] == "dispute")
    assert original["disputed"] and not original["disputable"]
    assert dispute["misconception"] == CODE and not dispute["disputable"]

    # Une seule contestation par preuve ; une contestation ne se conteste pas.
    again = await client.post(
        f"/twin/{student}/disputes", json={"event_id": diagnosis["id"]}
    )
    assert again.status_code == 200 and not again.json()["created"]
    assert (await _notion(client, student))["evidence"]["dispute_count"] == 1
    meta = await client.post(
        f"/twin/{student}/disputes", json={"event_id": dispute["id"]}
    )
    assert meta.status_code == 409

    # Rejeu : effacer la projection, la recalculer, retrouver le même état.
    as_principal("ops", roles.ADMIN)
    rebuilt = (await client.post(f"/twin/{student}/rebuild")).json()["notions"][0]
    assert rebuilt == after


async def test_only_the_student_disputes_their_own_twin(
    client: httpx.AsyncClient, diagnosed: uuid.UUID, as_principal: AsPrincipal
) -> None:
    student = diagnosed
    [diagnosis] = await _evidence(client, student)
    body = {"event_id": diagnosis["id"]}

    as_principal("enseignant", roles.TEACHER)
    assert len(await _evidence(client, student)) == 1  # l'enseignant consulte
    resp = await client.post(f"/twin/{student}/disputes", json=body)
    assert resp.status_code == 403  # mais ne conteste pas à la place de l'élève

    other = uuid.uuid4()
    as_principal(str(other))
    forbidden = await client.get(f"/twin/{student}/evidence?notion_id={NOTION}")
    assert forbidden.status_code == 403
    # Contester la preuve d'un autre élève depuis son propre jumeau : introuvable.
    resp = await client.post(f"/twin/{other}/disputes", json=body)
    assert resp.status_code == 404


async def test_dispute_rate_is_tracked_per_fiche(
    app: FastAPI,
    client: httpx.AsyncClient,
    pool: DictPool,
    as_principal: AsPrincipal,
    diagnosed: uuid.UUID,
) -> None:
    since = datetime(2000, 1, 1, tzinfo=UTC)
    [diagnosis] = await _evidence(client, diagnosed)
    await client.post(f"/twin/{diagnosed}/disputes", json={"event_id": diagnosis["id"]})
    app.dependency_overrides[get_acceptance_metrics] = lambda: AcceptanceMetrics(
        pool,
        AcceptanceThresholds(
            max_false_positive_rate=0.15,
            max_dispute_rate=0.20,
            min_unclassified_rate=0.10,
            max_unclassified_rate=0.40,
            target_cost_eur=0.112,
            hard_cap_eur=0.15,
            first_reply_p90_ms=4000,
            min_sample=1,
        ),
    )
    as_principal("ops", roles.ADMIN)
    report = (
        await client.get("/metrics/acceptance", params={"since": since.isoformat()})
    ).json()
    fiche = next(f for f in report["ac6"]["fiches"] if f["misconception"] == CODE)
    assert fiche["disputed"] >= 1 and fiche["attributed"] >= 1
    rate = fiche["disputed"] / fiche["attributed"]
    assert fiche["dispute_rate"] == pytest.approx(rate)


async def _dispute(client: httpx.AsyncClient, student: uuid.UUID) -> dict[str, Any]:
    [diagnosis] = await _evidence(client, student)
    resp = await client.post(
        f"/twin/{student}/disputes", json={"event_id": diagnosis["id"]}
    )
    assert resp.status_code == 201, resp.text
    out: dict[str, Any] = resp.json()
    return out


def _answer_body(student: uuid.UUID, dispute: str, answer: str) -> dict[str, Any]:
    return {
        "student_id": str(student),
        "mode": "answer_dispute",
        "dispute_id": dispute,
        "production": answer,
    }


async def test_student_answers_the_follow_up_question(
    app: FastAPI,
    client: httpx.AsyncClient,
    pool: DictPool,
    diagnosed: uuid.UUID,
    as_principal: AsPrincipal,
) -> None:
    """Réponse juste à la question supplémentaire : le Tuteur réfute la fiche,
    l'échange s'inscrit en `assisted/success` — jamais un `solve/failure`."""
    student = diagnosed
    dispute = await _dispute(client, student)
    assert dispute["answerable"]
    saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    classifier = ScriptedClassifier(session_script(label=CODE, verdict="refutes"))
    app.dependency_overrides[get_session_graph] = lambda: build_session_graph(
        classifier, saver
    )
    body = _answer_body(student, dispute["dispute_id"], "Je multiplie par 2.")

    resp = await client.post("/sessions", json=body)
    assert resp.status_code == 201, resp.text
    out = resp.json()
    expected_session = follow_up_session_id(uuid.UUID(dispute["dispute_id"]))
    assert out["session_id"] == str(expected_session)
    assert out["status"] == "closed" and out["message"] == REPLY_REFUTED
    assert classifier.schemas_called() == ["AnswerAssessmentOutput"]

    items = await _evidence(client, student)
    assert [i["kind"] for i in items].count("solve") == 1  # pas de nouvel essai
    [exchange] = [i for i in items if i["kind"] == "assisted"]
    assert exchange["outcome"] == "success" and exchange["misconception"] is None

    # Une seule réponse par contestation.
    again = await client.post("/sessions", json=body)
    assert again.status_code == 409
    assert again.json()["detail"] == "Tu as déjà répondu à cette question."

    # Rejeu : même état depuis le journal seul.
    after = await _notion(client, student)
    as_principal("ops", roles.ADMIN)
    rebuilt = (await client.post(f"/twin/{student}/rebuild")).json()["notions"][0]
    assert rebuilt == after


async def test_only_the_student_answers_their_own_dispute(
    client: httpx.AsyncClient, diagnosed: uuid.UUID, as_principal: AsPrincipal
) -> None:
    student = diagnosed
    dispute = (await _dispute(client, student))["dispute_id"]

    as_principal("service", roles.TWIN_WRITER)
    resp = await client.post("/sessions", json=_answer_body(student, dispute, "r"))
    assert resp.status_code == 403

    other = uuid.uuid4()
    as_principal(str(other))
    resp = await client.post("/sessions", json=_answer_body(other, dispute, "r"))
    assert resp.status_code == 404


async def test_dispute_without_production_is_not_answerable(
    client: httpx.AsyncClient, diagnosed: uuid.UUID, as_principal: AsPrincipal
) -> None:
    """Preuve sans énoncé ni production (inscrite par un service) : la question
    s'affiche, mais aucune réponse ne peut être évaluée."""
    student = diagnosed
    as_principal("service", roles.TWIN_WRITER)
    bare = event_body(
        student_id=student, outcome="failure", notion_id=NOTION, misconception=CODE
    )
    assert (await client.post("/events", json=bare)).status_code == 201
    as_principal(str(student))
    resp = await client.post(f"/twin/{student}/disputes", json={"event_id": bare["id"]})
    assert resp.status_code == 201, resp.text
    out = resp.json()
    assert out["follow_up"] == f"Question discriminante {CODE}"
    assert not out["answerable"]

    body = _answer_body(student, out["dispute_id"], "ma réponse")
    resp = await client.post("/sessions", json=body)
    assert resp.status_code == 409
