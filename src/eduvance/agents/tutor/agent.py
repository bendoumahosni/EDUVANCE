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
    TUTOR_PROMPT_VERSION,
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
from eduvance.observability.tracing import Tracer, as_output


@dataclass(frozen=True, slots=True)
class TutorLimits:
    timeout_seconds: float
    verdict_threshold: float
    # Première intervention : jamais au-delà du contre-exemple.
    max_first_palier: int = 2
    max_message_chars: int = 800


class TutorAgent:
    def __init__(
        self,
        classifier: StructuredClassifier,
        limits: TutorLimits,
        tracer: Tracer | None = None,
    ):
        self._classifier = classifier
        self._limits = limits
        self._tracer = tracer or Tracer()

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
        with self._tracer.observe(
            "tutor.assess",
            as_type="agent",
            input={"question": question, "answer": answer},
            metadata={"prompt": TUTOR_PROMPT_VERSION, "fiche": fiche.get("code")},
        ) as observation:
            output = await asyncio.wait_for(
                self._classifier(messages, AnswerAssessmentOutput),
                timeout=self._limits.timeout_seconds,
            )
            if not isinstance(output, AnswerAssessmentOutput):
                raise TutorOutputError("Sortie du verdict invalide.")
            assessment = to_assessment(output, threshold=self._limits.verdict_threshold)
            observation.update(output=as_output(assessment))
        return assessment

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
        with self._tracer.observe(
            "tutor.remediate",
            as_type="agent",
            input={"question": question, "answer": answer},
            metadata={"prompt": TUTOR_PROMPT_VERSION, "fiche": fiche.get("code")},
        ) as observation:
            output = await asyncio.wait_for(
                self._classifier(messages, InterventionOutput),
                timeout=self._limits.timeout_seconds,
            )
            if not isinstance(output, InterventionOutput):
                raise TutorOutputError("Sortie de l'intervention invalide.")
            intervention = to_intervention(
                output,
                max_palier=self._limits.max_first_palier,
                max_chars=self._limits.max_message_chars,
            )
            observation.update(output=as_output(intervention))
        return intervention
