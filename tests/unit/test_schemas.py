"""Validation des preuves à l'entrée de l'API."""

import uuid

import pytest
from pydantic import ValidationError

from eduvance.api.schemas import EventIn, SessionStartRequest
from tests.factories import event_body

S = uuid.uuid4()


def test_valid_event() -> None:
    event = EventIn.model_validate(event_body(student_id=S))
    assert event.to_domain().student_id == S


def test_dispute_has_no_outcome() -> None:
    with pytest.raises(ValidationError):
        EventIn.model_validate(
            event_body(student_id=S, kind="dispute", outcome="failure")
        )
    EventIn.model_validate(event_body(student_id=S, kind="dispute", outcome=None))


def test_outcome_required_for_evidence() -> None:
    with pytest.raises(ValidationError):
        EventIn.model_validate(event_body(student_id=S, kind="solve", outcome=None))


def test_misconception_excludes_success() -> None:
    with pytest.raises(ValidationError):
        EventIn.model_validate(event_body(student_id=S, misconception="DER-001"))
    EventIn.model_validate(
        event_body(student_id=S, outcome="failure", misconception="DER-004A")
    )


@pytest.mark.parametrize("code", ["der-001", "DER001", "DER-01", "DER-001AB"])
def test_misconception_code_shape(code: str) -> None:
    with pytest.raises(ValidationError):
        EventIn.model_validate(
            event_body(student_id=S, outcome="failure", misconception=code)
        )


def test_naive_datetime_rejected() -> None:
    body = event_body(student_id=S)
    body["occurred_at"] = "2026-12-01T09:00:00"
    with pytest.raises(ValidationError):
        EventIn.model_validate(body)


def test_unknown_field_rejected() -> None:
    body = event_body(student_id=S)
    body["student_name"] = "x"
    with pytest.raises(ValidationError):
        EventIn.model_validate(body)


def _dispute_answer(**kw: object) -> dict[str, object]:
    body: dict[str, object] = {
        "student_id": str(uuid.uuid4()),
        "mode": "answer_dispute",
        "dispute_id": str(uuid.uuid4()),
        "production": "ma réponse",
    }
    return body | kw


def test_dispute_answer_derives_session_and_notion() -> None:
    req = SessionStartRequest.model_validate(_dispute_answer())
    assert req.session_id is None and req.notion_id == ""


@pytest.mark.parametrize(
    "override",
    [
        {"dispute_id": None},
        {"production": " "},
        {"production": "x" * 2001},
        {"session_id": str(uuid.uuid4())},
        {"notion_id": "derivee"},
        {"statement": "énoncé"},
    ],
)
def test_dispute_answer_rejects_other_inputs(override: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SessionStartRequest.model_validate(_dispute_answer(**override))


def test_other_modes_still_need_session_and_notion() -> None:
    base = {
        "session_id": str(uuid.uuid4()),
        "student_id": str(uuid.uuid4()),
        "notion_id": "derivee",
        "mode": "learn_notion",
    }
    SessionStartRequest.model_validate(base)
    for missing in ("session_id", "notion_id"):
        with pytest.raises(ValidationError):
            SessionStartRequest.model_validate(
                {k: v for k, v in base.items() if k != missing}
            )
    with pytest.raises(ValidationError):
        SessionStartRequest.model_validate(base | {"dispute_id": str(uuid.uuid4())})
