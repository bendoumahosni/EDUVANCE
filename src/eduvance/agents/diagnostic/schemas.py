"""Contrat de sortie du Diagnostic : vocabulaire fermé, lu en base.

Le modèle de sortie est construit à l'exécution à partir des codes du
catalogue : aucune fiche n'est écrite dans le code. `unclassified` est
toujours une sortie possible.
"""

import typing
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, JsonValue, create_model

UNCLASSIFIED = "unclassified"

AlternativeCause = Literal[
    "calculation",  # erreur de calcul isolée
    "reading",  # consigne mal lue
    "language",  # difficulté d'expression en français (§13)
    "inattention",
    "incomplete",  # réponse inachevée, rien à classer
    "other",
]


def build_output_model(codes: Sequence[str]) -> type[BaseModel]:
    """Schéma de sortie structurée dont l'étiquette est fermée sur `codes`.

    Pas de contrainte numérique dans le schéma (bornes, longueurs) : le mode
    strict des sorties structurées ne les accepte pas toutes. Elles sont
    vérifiées après coup par `to_diagnosis`.
    """
    if not codes:
        raise ValueError("Le catalogue actif est vide : aucun vocabulaire de sortie.")
    labels = (*codes, UNCLASSIFIED)
    # Any : type Literal construit à l'exécution depuis la base, invisible au
    # vérificateur statique par nature.
    label_type: Any = typing.Literal.__getitem__(labels)
    return create_model(
        "DiagnosticOutput",
        observed_cues=(
            list[str],
            Field(
                description="Indices relevés dans la production, cités brièvement, "
                "positifs comme contradictoires. Rédigés avant l'étiquette."
            ),
        ),
        label=(
            label_type,
            Field(description=f"Code de fiche, ou {UNCLASSIFIED!r} pour s'abstenir."),
        ),
        confidence=(float, Field(description="Confiance dans l'étiquette, de 0 à 1.")),
        second_hypothesis=(
            label_type | None,
            Field(description="Hypothèse concurrente la plus plausible, ou null."),
        ),
        alternative_cause=(
            AlternativeCause | None,
            Field(
                description="Si l'étiquette est unclassified : la cause banale la "
                "plus probable, sinon null."
            ),
        ),
    )


class DiagnosticOutputError(Exception):
    """La sortie du modèle viole le contrat (borne, étiquette)."""


@dataclass(frozen=True, slots=True)
class Diagnosis:
    """Résultat du Diagnostic, après application des règles déterministes."""

    label: str
    model_label: str
    confidence: float
    abstained: bool
    observed_cues: tuple[str, ...]
    second_hypothesis: str | None
    alternative_cause: str | None
    # Lue dans la fiche, jamais rédigée par le modèle.
    discriminating_question: str | None

    @property
    def misconception(self) -> str | None:
        return None if self.label == UNCLASSIFIED else self.label

    def to_payload(self) -> dict[str, JsonValue]:
        cues: list[JsonValue] = list(self.observed_cues)
        return {
            "label": self.label,
            "model_label": self.model_label,
            "confidence": self.confidence,
            "abstained": self.abstained,
            "observed_cues": cues,
            "second_hypothesis": self.second_hypothesis,
            "alternative_cause": self.alternative_cause,
            "discriminating_question": self.discriminating_question,
        }


def to_diagnosis(
    output: BaseModel,
    *,
    questions: dict[str, str],
    abstention_threshold: float,
) -> Diagnosis:
    """Applique les règles déterministes à la sortie brute du modèle.

    Sous le seuil de confiance, une étiquette de fiche devient `unclassified` :
    l'abstention est une décision du code, pas du modèle.
    """
    data = output.model_dump()
    model_label = str(data["label"])
    confidence = float(data["confidence"])
    if not 0.0 <= confidence <= 1.0:
        raise DiagnosticOutputError(f"Confiance hors de [0, 1] : {confidence}")
    if model_label != UNCLASSIFIED and model_label not in questions:
        raise DiagnosticOutputError(f"Étiquette hors vocabulaire : {model_label}")

    abstained = model_label != UNCLASSIFIED and confidence < abstention_threshold
    label = UNCLASSIFIED if abstained else model_label
    return Diagnosis(
        label=label,
        model_label=model_label,
        confidence=confidence,
        abstained=abstained,
        observed_cues=tuple(str(c) for c in data["observed_cues"]),
        second_hypothesis=data["second_hypothesis"],
        alternative_cause=data["alternative_cause"],
        discriminating_question=questions.get(label),
    )


def diagnosis_payload(
    *,
    statement: str,
    production: str,
    catalogue: list[str],
    diagnosis: Diagnosis,
) -> dict[str, JsonValue]:
    """Charge utile de l'événement qui inscrit un diagnostic au journal."""
    codes: list[JsonValue] = list(catalogue)
    return {
        "statement": statement,
        "production": production,
        # Hypothèse classée ; la question discriminante la confirme ou l'écarte.
        "status": "hypothesis",
        "catalogue": codes,
        "diagnosis": diagnosis.to_payload(),
    }
