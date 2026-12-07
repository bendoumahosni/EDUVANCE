"""Objets du domaine du jumeau : événements du journal et état projeté."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import JsonValue


class EvidenceKind(StrEnum):
    """Types de preuve (cahier des charges §5.2)."""

    SOLVE = "solve"
    EXPLAIN = "explain"
    DEFEND = "defend"
    TEACH = "teach"
    TRANSFER = "transfer"
    RETENTION = "retention"
    DISPUTE = "dispute"
    ASSISTED = "assisted"


class Outcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"


@dataclass(frozen=True, slots=True)
class NewEvent:
    """Événement à inscrire au journal, tel que soumis."""

    id: UUID
    student_id: UUID
    occurred_at: datetime
    kind: EvidenceKind
    outcome: Outcome | None
    notion_id: str
    misconception: str | None
    payload: dict[str, JsonValue]
    source: str


@dataclass(frozen=True, slots=True)
class Event:
    """Événement inscrit au journal : immuable, ordonné par (occurred_at, seq)."""

    id: UUID
    seq: int
    recorded_at: datetime
    student_id: UUID
    occurred_at: datetime
    kind: EvidenceKind
    outcome: Outcome | None
    notion_id: str
    misconception: str | None
    payload: dict[str, JsonValue]
    source: str

    def same_content(self, other: NewEvent) -> bool:
        """Vrai si `other` est une resoumission identique de cet événement."""
        return (
            self.id == other.id
            and self.student_id == other.student_id
            and self.occurred_at == other.occurred_at
            and self.kind == other.kind
            and self.outcome == other.outcome
            and self.notion_id == other.notion_id
            and self.misconception == other.misconception
            and self.payload == other.payload
            and self.source == other.source
        )


@dataclass(frozen=True, slots=True)
class MasteryState:
    """Ligne de la projection `mastery` pour un couple (élève, notion).

    `estimate` et `confidence` restent deux champs distincts : « probablement
    acquis, peu de preuves » et « acquis, beaucoup de preuves » appellent deux
    actions différentes.
    """

    student_id: UUID
    notion_id: str
    estimate: Decimal
    confidence: Decimal
    autonomous_success: Decimal
    autonomous_failure: Decimal
    assisted_count: int
    dispute_count: int
    event_count: int
    last_event_at: datetime
