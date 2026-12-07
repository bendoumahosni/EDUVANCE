"""Validation des preuves à l'entrée de l'API."""

import uuid

import pytest
from pydantic import ValidationError

from eduvance.api.schemas import EventIn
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
