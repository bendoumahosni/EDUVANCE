"""Routage de séance : du code pur, testé arête par arête (invariant 4)."""

from typing import Any

import pytest

from eduvance.agents.session.routing import (
    UnknownModeError,
    route_after_assessment,
    route_after_diagnosis,
    route_after_verification,
    route_entry,
)


def _state(**kw: Any) -> Any:
    return kw


def test_submission_is_verified_before_diagnosis() -> None:
    assert route_entry(_state(mode="explain_my_error")) == "verify_production"


@pytest.mark.parametrize(
    ("verdicts", "route"),
    [
        (["correct"], "close_correct"),
        (["correct", "pending"], "close_correct"),
        (["correct", "unverifiable"], "close_correct"),
        (["correct", "incorrect"], "diagnose"),
        (["correct", "incomplete"], "diagnose"),
        (["incorrect"], "diagnose"),
        (["unverifiable"], "diagnose"),
        (["pending"], "diagnose"),  # le conceptuel seul ne conclut jamais
        ([], "diagnose"),
    ],
)
def test_only_sympy_can_declare_a_production_correct(
    verdicts: list[str], route: str
) -> None:
    state = _state(verification=[{"verdict": v} for v in verdicts])
    assert route_after_verification(state) == route


def test_dispute_answer_goes_straight_to_assessment() -> None:
    # Fiche et question déjà connues : rien n'est rediagnostiqué.
    assert route_entry(_state(mode="answer_dispute")) == "assess"


def test_unknown_mode_has_no_route() -> None:
    with pytest.raises(UnknownModeError):
        route_entry(_state(mode="teach_me"))


def test_fiche_leads_to_discriminating_question() -> None:
    assert route_after_diagnosis(_state(diagnosis={"label": "TST-1"})) == "ask_question"


def test_abstention_closes_with_open_question() -> None:
    state = _state(diagnosis={"label": "unclassified"})
    assert route_after_diagnosis(state) == "close_unclassified"


@pytest.mark.parametrize(
    ("verdict", "route"),
    [
        ("confirms", "remediate"),
        ("refutes", "close_refuted"),
        ("unclear", "close_unclear"),
    ],
)
def test_verdict_routes(verdict: str, route: str) -> None:
    assert route_after_assessment(_state(assessment={"verdict": verdict})) == route
