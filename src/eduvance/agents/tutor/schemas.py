"""Contrats de sortie du Tuteur : vocabulaires fermés, confiance, abstention."""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

Verdict = Literal["confirms", "refutes", "unclear"]

# Paliers d'aide, du moins au plus guidé (cahier des charges §7.1).
Palier = Literal[0, 1, 2, 3, 4, 5]
PALIER_LABELS: dict[int, str] = {
    0: "question de relance, sans indice",
    1: "indice ciblé",
    2: "contre-exemple à examiner",
    3: "étape guidée",
    4: "explication partielle",
    5: "explication complète",
}

InterventionKind = Literal[
    "question", "hint", "counterexample", "guided_step", "explanation"
]


class AnswerAssessmentOutput(BaseModel):
    """Lecture de la réponse de l'élève à la question discriminante."""

    observed: list[str] = Field(
        description="Ce que la réponse montre, cité brièvement, avant le verdict."
    )
    verdict: Verdict = Field(
        description="confirms : la réponse confirme l'hypothèse de la fiche ; "
        "refutes : elle l'écarte ; unclear : elle ne permet pas de trancher."
    )
    confidence: float = Field(description="Confiance dans le verdict, de 0 à 1.")


class InterventionOutput(BaseModel):
    """Prochaine intervention du Tuteur auprès de l'élève."""

    palier: Palier = Field(description="Palier d'aide de 0 à 5.")
    kind: InterventionKind
    message: str = Field(
        description="Message adressé à l'élève, en français, tutoiement, "
        "au plus quatre phrases. Ne donne jamais la réponse finale."
    )


class TutorOutputError(Exception):
    """La sortie du modèle viole le contrat du Tuteur."""


@dataclass(frozen=True, slots=True)
class Assessment:
    verdict: Verdict
    model_verdict: Verdict
    confidence: float
    abstained: bool
    observed: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Intervention:
    palier: int
    kind: InterventionKind
    message: str


def to_assessment(output: AnswerAssessmentOutput, *, threshold: float) -> Assessment:
    """Sous le seuil, un verdict tranché devient `unclear` : décision du code."""
    if not 0.0 <= output.confidence <= 1.0:
        raise TutorOutputError(f"Confiance hors de [0, 1] : {output.confidence}")
    abstained = output.verdict != "unclear" and output.confidence < threshold
    return Assessment(
        verdict="unclear" if abstained else output.verdict,
        model_verdict=output.verdict,
        confidence=output.confidence,
        abstained=abstained,
        observed=tuple(output.observed),
    )


def to_intervention(
    output: InterventionOutput, *, max_palier: int, max_chars: int
) -> Intervention:
    """Le palier est plafonné par le code : le modèle ne saute pas à l'explication."""
    message = output.message.strip()
    if not message:
        raise TutorOutputError("Message vide.")
    if len(message) > max_chars:
        raise TutorOutputError(f"Message trop long ({len(message)} caractères).")
    return Intervention(
        palier=min(int(output.palier), max_palier),
        kind=output.kind,
        message=message,
    )
