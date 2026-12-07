"""Fabriques d'objets de test."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from eduvance.catalogue.models import Misconception
from eduvance.twin.models import Event, EvidenceKind, Outcome

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def make_event(
    *,
    student_id: uuid.UUID,
    kind: EvidenceKind,
    outcome: Outcome | None,
    notion_id: str = "derivabilite-point",
    seq: int = 1,
    minutes: int = 0,
    misconception: str | None = None,
) -> Event:
    return Event(
        id=uuid.uuid4(),
        seq=seq,
        recorded_at=T0,
        student_id=student_id,
        occurred_at=T0 + timedelta(minutes=minutes),
        kind=kind,
        outcome=outcome,
        notion_id=notion_id,
        misconception=misconception,
        payload={},
        source="test",
    )


def event_body(
    *,
    student_id: uuid.UUID,
    kind: str = "solve",
    outcome: str | None = "success",
    notion_id: str = "derivabilite-point",
    minutes: int = 0,
    misconception: str | None = None,
    event_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Corps JSON de POST /events."""
    return {
        "id": str(event_id or uuid.uuid4()),
        "student_id": str(student_id),
        "occurred_at": (T0 + timedelta(minutes=minutes)).isoformat(),
        "kind": kind,
        "outcome": outcome,
        "notion_id": notion_id,
        "misconception": misconception,
        "payload": {"latex": r"f'(x) = 2x"},
        "source": "test/v1",
    }


def make_fiche(code: str, status: str = "provisional") -> Misconception:
    """Fiche de test ; les vraies fiches viennent de data/catalogue/."""
    return Misconception.model_validate(
        {
            "code": code,
            "chapter": "test",
            "family": "T",
            "title": f"Fiche de test {code}",
            "observed_expression": f"expression {code}",
            "mechanism": f"mécanisme {code}",
            "positive_cues": "indices +",
            "contradicting_cues": "indices -",
            "alternative_explanations": "calcul",
            "discriminating_question": f"Question discriminante {code}",
            "prerequisites": "-",
            "remediation": "-",
            "exit_criterion": "-",
            "predicted_errors": "-",
            "estimated_frequency": "-",
            "to_validate": "-",
            "status": status,
        }
    )


class FakeClassifier:
    """Double déterministe du modèle : renvoie l'étiquette prévue et garde
    une copie de chaque message envoyé."""

    def __init__(self, label: str, confidence: float = 0.9) -> None:
        self.label = label
        self.confidence = confidence
        self.calls: list[list[Any]] = []

    async def __call__(self, messages: Any, schema: Any) -> Any:
        self.calls.append(list(messages))
        return schema(
            observed_cues=["indice relevé"],
            label=self.label,
            confidence=self.confidence,
            second_hypothesis=None,
            alternative_cause="calculation" if self.label == "unclassified" else None,
        )

    def sent_text(self) -> str:
        return "\n".join(str(m.content) for call in self.calls for m in call)
