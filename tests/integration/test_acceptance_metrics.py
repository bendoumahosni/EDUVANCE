"""AC-4, AC-5, AC-12 et AC-13 recalculés depuis la base, à jour à chaque séance.

De vraies séances passent par l'API ; l'endpoint relit le journal et la table
`sessions`. `since` isole les séances de ce test de celles déjà en base.
"""

import uuid
from datetime import datetime
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from eduvance.api.dependencies import get_acceptance_metrics, get_session_graph
from eduvance.auth import roles
from eduvance.catalogue.loader import load_fiches
from eduvance.db.pool import DictPool
from eduvance.observability.budget import BudgetPolicy, ModelPrice, PriceTable
from eduvance.services.acceptance_metrics import (
    AcceptanceMetrics,
    AcceptanceThresholds,
)
from tests.factories import MeteredClassifier, build_session_graph, make_fiche
from tests.factories import session_script as script
from tests.integration.conftest import AsPrincipal

GOOD, BAD = "TST-711", "TST-712"
PRICES = PriceTable({"fake-model": ModelPrice(1.0, 10.0)}, eur_per_usd=1.0)
THRESHOLDS = AcceptanceThresholds(
    max_false_positive_rate=0.15,
    max_dispute_rate=0.20,
    min_unclassified_rate=0.10,
    max_unclassified_rate=0.40,
    target_cost_eur=0.112,
    hard_cap_eur=0.15,
    first_reply_p90_ms=4000,
    min_sample=2,
)


@pytest.fixture
async def metrics_app(app: FastAPI, pool: DictPool, database_url: str) -> FastAPI:
    await load_fiches(database_url, [make_fiche(GOOD), make_fiche(BAD)])
    saver = AsyncPostgresSaver(pool)  # type: ignore[arg-type]
    await saver.setup()
    app.state.saver = saver
    app.dependency_overrides[get_acceptance_metrics] = lambda: AcceptanceMetrics(
        pool, THRESHOLDS
    )
    return app


async def _session(
    app: FastAPI, client: httpx.AsyncClient, responses: dict[str, Any], answer: bool
) -> None:
    graph = build_session_graph(
        MeteredClassifier(responses),
        app.state.saver,
        budget=BudgetPolicy(PRICES, hard_cap_eur=0.15),
    )
    app.dependency_overrides[get_session_graph] = lambda: graph
    session_id = str(uuid.uuid4())
    body = {
        "session_id": session_id,
        "student_id": str(uuid.uuid4()),
        "notion_id": "derivee-composee",
        "statement": "Dériver f(x)=x^2",
        "production": "f'(x)=x",
    }
    assert (await client.post("/sessions", json=body)).status_code == 201
    if answer:
        resp = await client.post(f"/sessions/{session_id}/answer", json={"answer": "x"})
        assert resp.status_code == 200, resp.text


async def _report(client: httpx.AsyncClient, since: datetime) -> dict[str, Any]:
    resp = await client.get("/metrics/acceptance", params={"since": since.isoformat()})
    assert resp.status_code == 200, resp.text
    report: dict[str, Any] = resp.json()
    return report


def _fiche(report: dict[str, Any], code: str) -> dict[str, Any]:
    fiche: dict[str, Any] = next(
        f for f in report["ac4"]["fiches"] if f["misconception"] == code
    )
    return fiche


async def _db_now(pool: DictPool) -> datetime:
    """Heure de la base : `created_at` y est horodaté, et l'horloge du conteneur
    peut devancer celle de l'hôte de quelques millisecondes."""
    async with pool.connection() as conn:
        cur = await conn.execute("SELECT clock_timestamp() AS now")
        row = await cur.fetchone()
    assert row is not None
    now: datetime = row["now"]
    return now


async def test_acceptance_is_computed_per_fiche_and_updated_each_session(
    metrics_app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    pool: DictPool,
) -> None:
    since = await _db_now(pool)
    as_principal("service", roles.TWIN_WRITER, roles.ADMIN)

    empty = await _report(client, since)
    assert _fiche(empty, GOOD)["status"] == "insufficient_data"  # fiche visible
    assert empty["ac5"]["diagnoses"] == 0 and empty["ac12"]["sessions"] == 0

    # GOOD : deux hypothèses confirmées. BAD : une confirmée, une réfutée.
    await _session(metrics_app, client, script(label=GOOD), answer=True)
    await _session(metrics_app, client, script(label=GOOD), answer=True)
    await _session(metrics_app, client, script(label=BAD), answer=True)
    after_three = await _report(client, since)
    assert _fiche(after_three, BAD)["status"] == "insufficient_data"
    assert after_three["ac12"]["sessions"] == 3

    await _session(metrics_app, client, script(label=BAD, verdict="refutes"), True)
    await _session(metrics_app, client, script(label="unclassified"), answer=False)
    report = await _report(client, since)

    good, bad = _fiche(report, GOOD), _fiche(report, BAD)
    assert (good["confirmed"], good["refuted"], good["status"]) == (2, 0, "ok")
    assert (bad["confirmed"], bad["refuted"]) == (1, 1)
    assert bad["false_positive_rate"] == pytest.approx(0.5)
    # La fiche défaillante fait échouer AC-4, même si la moyenne globale (1/4)
    # serait proche du seuil.
    assert bad["status"] == "failing" and report["ac4"]["status"] == "failing"

    ac5 = report["ac5"]
    assert (ac5["diagnoses"], ac5["unclassified"]) == (5, 1)
    assert ac5["unclassified_rate"] == pytest.approx(0.2)
    assert ac5["status"] == "ok"

    ac12 = report["ac12"]
    assert ac12["sessions"] == 5 and ac12["over_cap"] == 0
    assert 0 < ac12["mean_eur"] <= ac12["max_eur"] <= ac12["hard_cap_eur"]
    assert ac12["status"] == "ok"

    ac13 = report["ac13"]
    assert ac13["sessions"] == 5 and ac13["p90_ms"] is not None
    assert ac13["status"] == "ok"


async def test_acceptance_metrics_are_for_operators_only(
    metrics_app: FastAPI, client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    as_principal(str(uuid.uuid4()))  # un élève
    assert (await client.get("/metrics/acceptance")).status_code == 403
    as_principal("enseignant", roles.TEACHER)
    assert (await client.get("/metrics/acceptance")).status_code == 403
