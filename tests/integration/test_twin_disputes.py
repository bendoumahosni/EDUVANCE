"""Consultation et contestation du jumeau (cahier §4.2), sur une vraie base.

« Ce n'est pas ce que j'ai fait » : un événement `dispute` au journal, la
confiance baisse, l'estimation ne bouge pas, une question supplémentaire est
renvoyée — et le rejeu redonne exactement le même état.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance.api.dependencies import get_acceptance_metrics, get_session_graph
from eduvance.auth import roles
from eduvance.catalogue.loader import load_fiches
from eduvance.db.pool import DictPool
from eduvance.services.acceptance_metrics import (
    AcceptanceMetrics,
    AcceptanceThresholds,
)
from tests.factories import (
    ScriptedClassifier,
    build_session_graph,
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
