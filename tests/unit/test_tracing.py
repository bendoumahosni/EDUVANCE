"""Traçage Langfuse : ce qui partirait vers le service, capté en mémoire.

Le client Langfuse est le vrai, branché sur un exportateur OpenTelemetry en
mémoire : on inspecte exactement les spans qui seraient envoyés, après
masquage, sans réseau.
"""

import json
import uuid
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
from langgraph.checkpoint.memory import InMemorySaver
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
    InMemorySpanExporter,
)

from eduvance.observability.tracing import (
    Tracer,
    as_output,
    build_tracer,
    redact,
    session_pseudonym,
)
from tests.factories import (
    ScriptedClassifier,
    build_session_graph,
    extracted,
    make_fiche,
    offline_langfuse,
    review_script,
    session_script,
)

CODE = "TST-901"
FICHES = [make_fiche(CODE)]
STUDENT_ID = "0b6f3a52-6a7e-4b8e-9d0c-1f2e3d4c5b6a"
EMAIL = "eleve.test@example.com"

_EXPORTER = InMemorySpanExporter()
_REQUESTS: list[httpx.Request] = []


@pytest.fixture(scope="module")
def langfuse_tracer() -> Iterator[Tracer]:
    client = offline_langfuse("pk-lf-unit-test", _EXPORTER, _REQUESTS)
    yield Tracer(client, "pk-lf-unit-test")
    client.shutdown()


@pytest.fixture
def tracer(langfuse_tracer: Tracer) -> Tracer:
    _EXPORTER.clear()
    _REQUESTS.clear()
    return langfuse_tracer


def _spans(tracer: Tracer) -> list[ReadableSpan]:
    tracer.flush()
    return list(_EXPORTER.get_finished_spans())


def _scores(tracer: Tracer) -> list[dict[str, Any]]:
    tracer.flush()
    return [
        score
        for request in _REQUESTS
        if request.url.path.endswith("/scores")
        for score in json.loads(request.content)
    ]


def _exported_text(spans: list[ReadableSpan]) -> str:
    return "\n".join(
        json.dumps(dict(s.attributes or {}), ensure_ascii=False) for s in spans
    )


def test_redact_removes_identifying_keys_emails_and_uuids() -> None:
    data = {
        "student_id": STUDENT_ID,
        "Email": EMAIL,
        "nested": [{"user_id": 3, "text": f"écrire à {EMAIL}, id {STUDENT_ID}"}],
        "production": "f'(x) = 2x",
    }
    assert redact(data) == {
        "nested": [{"text": "écrire à [courriel], id [uuid]"}],
        "production": "f'(x) = 2x",
    }


def test_session_pseudonym_is_stable_and_hides_the_uuid() -> None:
    pseudonym = session_pseudonym(STUDENT_ID)
    assert pseudonym == session_pseudonym(STUDENT_ID)
    assert pseudonym.startswith("s-") and STUDENT_ID not in pseudonym
    assert redact(pseudonym) == pseudonym  # pas pris pour un UUID


def test_without_keys_tracing_is_off_and_harmless() -> None:
    tracer = build_tracer(
        public_key=None,
        secret_key=None,
        base_url="https://cloud.langfuse.com",
        environment="test",
        release="0",
    )
    assert not tracer.enabled
    assert tracer.langchain_callbacks() == []
    with tracer.trace("t", session_id=STUDENT_ID) as root:
        with tracer.observe("o") as step:
            step.update(output=1)
        root.update(output=2)
    tracer.flush()
    tracer.shutdown()


def test_as_output_serializes_agent_results() -> None:
    check = {"verdict": "correct"}
    assert as_output(check) == check
    assert as_output(make_fiche(CODE))["code"] == CODE


async def test_session_turns_are_traced_per_agent_under_a_pseudonym(
    tracer: Tracer,
) -> None:
    session_id = str(uuid.uuid4())
    graph = build_session_graph(
        ScriptedClassifier(session_script(label=CODE)), InMemorySaver(), tracer=tracer
    )
    # Une production qui contiendrait, par erreur, des données identifiantes.
    await graph.start(
        session_id,
        statement="Dériver f(x)=x^2",
        production=f"f'(x)=x (élève {STUDENT_ID}, {EMAIL})",
        fiches=FICHES,
    )
    await graph.answer(session_id, "2x")

    spans = _spans(tracer)
    names = {s.name for s in spans}
    assert {"session.start", "diagnostic", "session.answer", "tutor.assess"} <= names
    assert "tutor.remediate" in names
    pseudonym = session_pseudonym(session_id)
    assert {(s.attributes or {}).get("session.id") for s in spans} == {pseudonym}

    exported = _exported_text(spans)
    assert STUDENT_ID not in exported and session_id not in exported
    assert EMAIL not in exported
    assert "user.id" not in exported and "student_id" not in exported
    assert "f'(x)=x" in exported  # le contenu mathématique, lui, est tracé

    # Scores AC-4 / AC-5 / AC-12 : par fiche, sous le pseudonyme, sans identifiant.
    scores = _scores(tracer)
    by_name = {s["name"]: s for s in scores}
    assert by_name["ac5_unclassified"]["value"] == 0
    assert by_name["diagnostic_label"]["value"] == CODE
    assert f"ac4_false_positive.{CODE}" in by_name
    assert by_name["ac12_session_cost_eur"]["sessionId"] == pseudonym
    assert {"ac13_first_reply_ms", "turn_cost_eur", "turn_latency_ms"} <= set(by_name)
    payload = json.dumps(scores)
    assert session_id not in payload and STUDENT_ID not in payload
    assert EMAIL not in payload


async def test_mode_2_traces_the_checker_and_each_sympy_check(tracer: Tracer) -> None:
    assertion = extracted(
        r"f'(x)=\cos(2x)", "derivative", expression=r"\sin(2x)", claimed=r"\cos(2x)"
    )
    graph = build_session_graph(
        ScriptedClassifier(review_script([assertion])), InMemorySaver(), tracer=tracer
    )
    await graph.start(
        str(uuid.uuid4()),
        statement="",
        production=r"On a f'(x)=\cos(2x).",
        fiches=FICHES,
        mode="understand_answer",
    )
    spans = {s.name: s for s in _spans(tracer)}
    assert {"session.start", "source_checker", "sympy.derivative"} <= set(spans)
    tool = spans["sympy.derivative"].attributes or {}
    assert tool.get("langfuse.observation.type") == "tool"
    assert "incorrect" in str(tool.get("langfuse.observation.output"))


def test_a_failing_step_is_marked_as_error_without_its_message(tracer: Tracer) -> None:
    with pytest.raises(ValueError), tracer.observe("step"):
        raise ValueError(f"contenu sensible {EMAIL}")
    [span] = _spans(tracer)
    attributes = span.attributes or {}
    assert attributes.get("langfuse.observation.level") == "ERROR"
    assert attributes.get("langfuse.observation.status_message") == "ValueError"
    assert EMAIL not in _exported_text([span])
    # Pas d'événement « exception » : son message et sa pile partiraient tels quels.
    assert not span.events


def test_model_error_messages_are_cut_and_redacted() -> None:
    from types import SimpleNamespace

    from eduvance.observability.tracing import _mask_status_messages

    status = "langfuse.observation.status_message"
    params = SimpleNamespace(
        spans={
            "a": SimpleNamespace(
                attributes={status: f"Error code: 400 - {EMAIL}\nTraceback…"}
            ),
            "b": SimpleNamespace(attributes={status: "TimeoutError"}),
            "c": SimpleNamespace(attributes={}),
        }
    )
    result = _mask_status_messages(params=params)
    assert set(result.span_patches) == {"a"}
    patched = result.span_patches["a"].set_attributes[status]
    assert patched == "Error code: 400 - [courriel]"
