"""Projection pure : propriétés du calcul de maîtrise."""

import random
import uuid
from decimal import Decimal

from eduvance.twin.models import Event, MasteryState
from eduvance.twin.models import EvidenceKind as K
from eduvance.twin.models import Outcome as O
from eduvance.twin.projection import project
from tests.factories import make_event

S = uuid.uuid4()


def _only(events: list[Event]) -> MasteryState:
    states = project(events)
    assert len(states) == 1
    return states[0]


def test_no_event_no_row() -> None:
    assert project([]) == []


def test_success_raises_estimate_and_confidence() -> None:
    one = _only([make_event(student_id=S, kind=K.SOLVE, outcome=O.SUCCESS)])
    assert one.estimate == Decimal("0.666667")  # (1+1)/(1+2)
    assert one.confidence == Decimal("0.250000")  # 1/(1+3)


def test_failure_lowers_estimate() -> None:
    state = _only([make_event(student_id=S, kind=K.SOLVE, outcome=O.FAILURE)])
    assert state.estimate == Decimal("0.333333")
    assert state.autonomous_failure == 1


def test_transfer_weighs_more_than_solve() -> None:
    solve = _only([make_event(student_id=S, kind=K.SOLVE, outcome=O.SUCCESS)])
    transfer = _only([make_event(student_id=S, kind=K.TRANSFER, outcome=O.SUCCESS)])
    assert transfer.estimate > solve.estimate
    assert transfer.confidence > solve.confidence


def test_assisted_is_never_autonomous_evidence() -> None:
    """Une réussite avec aide est journalisée mais ne prouve rien (§4)."""
    base = [make_event(student_id=S, kind=K.SOLVE, outcome=O.FAILURE, seq=1)]
    helped = base + [
        make_event(student_id=S, kind=K.ASSISTED, outcome=O.SUCCESS, seq=i)
        for i in range(2, 12)
    ]
    before, after = _only(base), _only(helped)
    assert after.estimate == before.estimate
    assert after.confidence == before.confidence
    assert after.assisted_count == 10
    assert after.event_count == 11


def test_dispute_lowers_confidence_not_estimate() -> None:
    base = [
        make_event(student_id=S, kind=K.SOLVE, outcome=O.FAILURE, seq=1),
        make_event(student_id=S, kind=K.SOLVE, outcome=O.FAILURE, seq=2),
    ]
    disputed = base + [make_event(student_id=S, kind=K.DISPUTE, outcome=None, seq=3)]
    before, after = _only(base), _only(disputed)
    assert after.estimate == before.estimate
    assert after.confidence < before.confidence
    assert after.dispute_count == 1


def test_estimate_and_confidence_are_independent() -> None:
    """Même estimation, confiances différentes : deux indicateurs, pas un."""
    few = _only(
        [
            make_event(student_id=S, kind=K.SOLVE, outcome=O.SUCCESS, seq=1),
            make_event(student_id=S, kind=K.SOLVE, outcome=O.FAILURE, seq=2),
        ]
    )
    many = _only(
        [
            make_event(student_id=S, kind=K.SOLVE, outcome=o, seq=i)
            for i, o in enumerate([O.SUCCESS, O.FAILURE] * 10)
        ]
    )
    assert few.estimate == many.estimate == Decimal("0.5")
    assert many.confidence > few.confidence


def test_notions_are_projected_separately() -> None:
    states = project(
        [
            make_event(student_id=S, kind=K.SOLVE, outcome=O.SUCCESS, notion_id="a"),
            make_event(student_id=S, kind=K.SOLVE, outcome=O.FAILURE, notion_id="b"),
        ]
    )
    assert [s.notion_id for s in states] == ["a", "b"]
    assert states[0].estimate > states[1].estimate


def test_projection_does_not_depend_on_input_order() -> None:
    events = [
        make_event(
            student_id=S,
            kind=random.choice(list(K)),
            outcome=O.SUCCESS,
            seq=i,
            minutes=i,
        )
        for i in range(50)
    ]
    events = [
        e
        if e.kind is not K.DISPUTE
        else make_event(
            student_id=S, kind=K.DISPUTE, outcome=None, seq=e.seq, minutes=e.seq
        )
        for e in events
    ]
    shuffled = events[:]
    random.shuffle(shuffled)
    assert project(events) == project(shuffled)
    assert project(events)[0].last_event_at == events[-1].occurred_at
