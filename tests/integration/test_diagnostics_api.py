"""POST /diagnostics : catalogue en base → graphe → événement au journal."""

import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.api.dependencies import get_diagnostic_agent
from eduvance.catalogue.loader import load_fiches
from eduvance.db.pool import DictPool
from tests.factories import T0, FakeClassifier, make_fiche
from tests.integration.conftest import AsPrincipal

WRITER = ("service", "twin-writer", "teacher")
CODE = "TST-701"


@pytest.fixture
async def catalogue(database_url: str) -> None:
    await load_fiches(database_url, [make_fiche(CODE)])


def _install(app: FastAPI, classifier: FakeClassifier) -> None:
    agent = DiagnosticAgent(classifier, DiagnosticLimits(5, 0.5))
    app.dependency_overrides[get_diagnostic_agent] = lambda: agent


def _body(student: uuid.UUID, **overrides: Any) -> dict[str, Any]:
    body = {
        "event_id": str(uuid.uuid4()),
        "student_id": str(student),
        "notion_id": "derivee-composee",
        "occurred_at": T0.isoformat(),
        "statement": r"Calculer $f'(x)$ pour $f(x)=\sin(2x)$.",
        "production": r"$f'(x)=\cos(2x)$",
    }
    return body | overrides


async def test_diagnosis_is_journaled_and_updates_twin(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    catalogue: None,
) -> None:
    as_principal(*WRITER)
    classifier = FakeClassifier(CODE)
    _install(app, classifier)
    student = uuid.uuid4()

    resp = await client.post("/diagnostics", json=_body(student))
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["diagnosis"]["label"] == CODE
    question = data["diagnosis"]["discriminating_question"]
    assert question == f"Question discriminante {CODE}"
    event = data["event"]
    assert (event["kind"], event["outcome"], event["misconception"]) == (
        "solve",
        "failure",
        CODE,
    )
    assert event["payload"]["status"] == "hypothesis"
    assert event["source"].startswith("diagnostic/")

    twin = (await client.get(f"/twin/{student}")).json()
    assert twin["notions"][0]["evidence"]["autonomous_failure"] == 1


async def test_no_identifying_data_reaches_the_model(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    catalogue: None,
) -> None:
    """AC-11 : ni identifiant d'élève ni identifiant d'événement dans l'appel."""
    as_principal(*WRITER)
    classifier = FakeClassifier(CODE)
    _install(app, classifier)
    student = uuid.uuid4()
    body = _body(student)

    assert (await client.post("/diagnostics", json=body)).status_code == 201
    sent = classifier.sent_text()
    assert str(student) not in sent
    assert body["event_id"] not in sent
    assert body["production"] in sent


async def test_unclassified_writes_no_misconception(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    catalogue: None,
) -> None:
    as_principal(*WRITER)
    _install(app, FakeClassifier("unclassified"))
    resp = await client.post("/diagnostics", json=_body(uuid.uuid4()))
    assert resp.status_code == 201
    assert resp.json()["event"]["misconception"] is None
    assert resp.json()["diagnosis"]["alternative_cause"] == "calculation"


async def test_low_confidence_abstains(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    catalogue: None,
) -> None:
    as_principal(*WRITER)
    _install(app, FakeClassifier(CODE, confidence=0.2))
    data = (await client.post("/diagnostics", json=_body(uuid.uuid4()))).json()
    assert data["diagnosis"]["label"] == "unclassified"
    assert data["diagnosis"]["abstained"] is True
    assert data["event"]["misconception"] is None


async def test_resubmission_does_not_call_the_model_again(
    app: FastAPI,
    client: httpx.AsyncClient,
    as_principal: AsPrincipal,
    catalogue: None,
) -> None:
    as_principal(*WRITER)
    classifier = FakeClassifier(CODE)
    _install(app, classifier)
    body = _body(uuid.uuid4())

    first = await client.post("/diagnostics", json=body)
    again = await client.post("/diagnostics", json=body)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json() == first.json()
    assert len(classifier.calls) == 1

    other = body | {"production": "$f'(x)=2\\cos(2x)$"}
    assert (await client.post("/diagnostics", json=other)).status_code == 409


async def test_diagnostic_unavailable_without_model(
    client: httpx.AsyncClient, as_principal: AsPrincipal, pool: DictPool
) -> None:
    as_principal(*WRITER)
    resp = await client.post("/diagnostics", json=_body(uuid.uuid4()))
    assert resp.status_code == 503


async def test_student_cannot_call_diagnostic(
    app: FastAPI, client: httpx.AsyncClient, as_principal: AsPrincipal
) -> None:
    student = uuid.uuid4()
    as_principal(str(student))
    _install(app, FakeClassifier(CODE))
    assert (await client.post("/diagnostics", json=_body(student))).status_code == 403
