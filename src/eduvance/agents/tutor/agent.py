"""Agent Tuteur : deux appels bornés, deux contrats fermés.

Le Tuteur reçoit des textes et une fiche, rend un verdict ou une intervention.
Il n'a aucune dépendance vers la base : il ne peut ni écrire au journal ni
toucher à la projection (invariant 3, AC-7).
"""

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass

from eduvance.agents.classifier import StructuredClassifier
from eduvance.agents.tutor.prompts import (
    build_assessment_messages,
    build_remediation_messages,
)
from eduvance.agents.tutor.schemas import (
    AnswerAssessmentOutput,
    Assessment,
    Intervention,
    InterventionOutput,
    TutorOutputError,
    to_assessment,
    to_intervention,
)


@dataclass(frozen=True, slots=True)
class TutorLimits:
    timeout_seconds: float
    verdict_threshold: float
    # Première intervention : jamais au-delà du contre-exemple.
    max_first_palier: int = 2
    max_message_chars: int = 800


class TutorAgent:
    def __init__(self, classifier: StructuredClassifier, limits: TutorLimits):
        self._classifier = classifier
        self._limits = limits

    async def assess(
        self,
        *,
        fiche: Mapping[str, str],
        statement: str,
        production: str,
        question: str,
        answer: str,
    ) -> Assessment:
        messages = build_assessment_messages(
            fiche=fiche,
            statement=statement,
            production=production,
            question=question,
            answer=answer,
        )
        output = await asyncio.wait_for(
            self._classifier(messages, AnswerAssessmentOutput),
            timeout=self._limits.timeout_seconds,
        )
        if not isinstance(output, AnswerAssessmentOutput):
            raise TutorOutputError("Sortie du verdict invalide.")
        return to_assessment(output, threshold=self._limits.verdict_threshold)

    async def remediate(
        self,
        *,
        fiche: Mapping[str, str],
        statement: str,
        production: str,
        question: str,
        answer: str,
    ) -> Intervention:
        messages = build_remediation_messages(
            fiche=fiche,
            statement=statement,
            production=production,
            question=question,
            answer=answer,
            max_palier=self._limits.max_first_palier,
        )
        output = await asyncio.wait_for(
            self._classifier(messages, InterventionOutput),
            timeout=self._limits.timeout_seconds,
        )
        if not isinstance(output, InterventionOutput):
            raise TutorOutputError("Sortie de l'intervention invalide.")
        return to_intervention(
            output,
            max_palier=self._limits.max_first_palier,
            max_chars=self._limits.max_message_chars,
        )
