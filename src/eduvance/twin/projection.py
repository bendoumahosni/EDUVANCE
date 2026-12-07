"""Projection de maîtrise : fonction pure du journal.

Toute la logique de calcul vit ici, sans E/S. Le Knowledge Engine l'applique
aux événements lus en base, que ce soit après un nouvel événement ou lors d'un
recalcul complet : il n'existe qu'un seul chemin de calcul, donc la projection
« en direct » et la projection rejouée ne peuvent pas diverger.

Modèle (hypothèse de départ, à recalibrer sur données réelles) :

- Chaque preuve autonome pèse selon son type (§5.2) : `solve`, `explain`,
  `defend`, `teach` = 1 ; `transfer`, `retention` = 1,5.
- `estimate` = (succès + 1) / (succès + échecs + 2) : moyenne a posteriori
  d'une loi bêta à a priori uniforme. Sans preuve, 0,5.
- `confidence` = n / (n + K + K·contestations), n = poids total des preuves
  autonomes. Une contestation baisse la confiance, jamais l'estimation.
- `assisted` est compté mais ne touche ni l'estimation ni la confiance :
  une réussite avec aide n'est jamais une preuve de maîtrise autonome.

Calcul en `Decimal` et arrondi fixe : le rejeu redonne exactement les mêmes
valeurs, au chiffre près.
"""

from collections.abc import Iterable
from dataclasses import dataclass, replace
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from eduvance.twin.models import Event, EvidenceKind, MasteryState, Outcome

AUTONOMOUS_WEIGHTS: dict[EvidenceKind, Decimal] = {
    EvidenceKind.SOLVE: Decimal(1),
    EvidenceKind.EXPLAIN: Decimal(1),
    EvidenceKind.DEFEND: Decimal(1),
    EvidenceKind.TEACH: Decimal(1),
    EvidenceKind.TRANSFER: Decimal("1.5"),
    EvidenceKind.RETENTION: Decimal("1.5"),
}

# Poids de preuve pour lequel la confiance atteint 0,5 en l'absence de contestation.
CONFIDENCE_HALF_EVIDENCE = Decimal(3)

_SCORE_QUANTUM = Decimal("0.000001")


@dataclass(frozen=True, slots=True)
class _Accumulator:
    success: Decimal = Decimal(0)
    failure: Decimal = Decimal(0)
    assisted: int = 0
    disputes: int = 0
    events: int = 0
    last_event_at: datetime | None = None


def _apply(acc: _Accumulator, event: Event) -> _Accumulator:
    last = event.occurred_at
    if acc.last_event_at is not None and acc.last_event_at > last:
        last = acc.last_event_at
    acc = replace(acc, events=acc.events + 1, last_event_at=last)

    if event.kind is EvidenceKind.DISPUTE:
        return replace(acc, disputes=acc.disputes + 1)
    if event.kind is EvidenceKind.ASSISTED:
        return replace(acc, assisted=acc.assisted + 1)

    weight = AUTONOMOUS_WEIGHTS[event.kind]
    if event.outcome is Outcome.SUCCESS:
        return replace(acc, success=acc.success + weight)
    return replace(acc, failure=acc.failure + weight)


def _finalize(student_id: UUID, notion_id: str, acc: _Accumulator) -> MasteryState:
    assert acc.last_event_at is not None  # au moins un événement par construction
    evidence = acc.success + acc.failure
    estimate = (acc.success + 1) / (evidence + 2)
    damping = CONFIDENCE_HALF_EVIDENCE * (1 + acc.disputes)
    confidence = evidence / (evidence + damping)
    return MasteryState(
        student_id=student_id,
        notion_id=notion_id,
        estimate=estimate.quantize(_SCORE_QUANTUM),
        confidence=confidence.quantize(_SCORE_QUANTUM),
        autonomous_success=acc.success,
        autonomous_failure=acc.failure,
        assisted_count=acc.assisted,
        dispute_count=acc.disputes,
        event_count=acc.events,
        last_event_at=acc.last_event_at,
    )


def project(events: Iterable[Event]) -> list[MasteryState]:
    """Projette un ensemble d'événements en lignes de maîtrise.

    Les événements sont triés ici par (occurred_at, seq) : le résultat ne
    dépend pas de l'ordre dans lequel l'appelant les fournit.
    """
    ordered = sorted(events, key=lambda e: (e.occurred_at, e.seq))
    accumulators: dict[tuple[UUID, str], _Accumulator] = {}
    for event in ordered:
        key = (event.student_id, event.notion_id)
        accumulators[key] = _apply(accumulators.get(key, _Accumulator()), event)
    return [
        _finalize(student_id, notion_id, acc)
        for (student_id, notion_id), acc in sorted(
            accumulators.items(), key=lambda item: (str(item[0][0]), item[0][1])
        )
    ]
