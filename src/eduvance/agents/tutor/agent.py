"""Agent Tuteur : appels bornés, contrats fermés.

Modes 1 et 2 : verdict sur la réponse à la question discriminante, puis
remédiation. Mode 3 (« Apprends-moi ») : explication appuyée sur des passages
du cours retrouvés par le RAG, puis indices gradués.

Le Tuteur reçoit des textes et une fiche, rend un verdict ou une intervention.
Il n'a aucune dépendance vers la base : il ne peut ni écrire au journal ni
toucher à la projection (invariant 3, AC-7).
"""

import asyncio
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from eduvance.agents.classifier import StructuredClassifier
from eduvance.agents.tutor.prompts import (
    LEARN_PROMPT_VERSION,
    TUTOR_PROMPT_VERSION,
    build_assessment_messages,
    build_explanation_messages,
    build_hint_messages,
    build_remediation_messages,
)
from eduvance.agents.tutor.schemas import (
    AnswerAssessmentOutput,
    Assessment,
    Explanation,
    ExplanationOutput,
    HintOutput,
    Intervention,
    InterventionOutput,
    TutorOutputError,
    leaks_answer,
    to_assessment,
    to_explanation,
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
    max_explanation_chars: int = 2000
    explanation_threshold: float = 0.5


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

    async def explain(
        self,
        *,
        notion: str,
        exercise: Mapping[str, object],
        passages: Sequence[Mapping[str, str]],
        tried_labels: Sequence[str],
    ) -> Explanation:
        """Explication appuyée sur les passages fournis ; abstention décidée par
        le code (cf. `to_explanation`)."""
        messages = build_explanation_messages(
            notion=notion,
            exercise=exercise,
            passages=passages,
            tried_labels=tried_labels,
        )
        with self._tracer.observe(
            "tutor.explain",
            as_type="agent",
            input={"notion": notion, "sources": [p["ref"] for p in passages]},
            metadata={"prompt": LEARN_PROMPT_VERSION, "exercise": exercise.get("id")},
        ) as observation:
            output = await asyncio.wait_for(
                self._classifier(messages, ExplanationOutput),
                timeout=self._limits.timeout_seconds,
            )
            if not isinstance(output, ExplanationOutput):
                raise TutorOutputError("Sortie de l'explication invalide.")
            explanation = to_explanation(
                output,
                allowed_refs=[p["ref"] for p in passages],
                threshold=self._limits.explanation_threshold,
                max_chars=self._limits.max_explanation_chars,
            )
            observation.update(output=as_output(explanation))
        return explanation

    async def hint(
        self,
        *,
        exercise: Mapping[str, object],
        passages: Sequence[Mapping[str, str]],
        answer: str,
        palier: int,
    ) -> str | None:
        """Indice au palier fixé par le code. None si le modèle a recopié la
        réponse attendue : le graphe donne alors un indice écrit par le code."""
        messages = build_hint_messages(
            exercise=exercise, passages=passages, answer=answer, palier=palier
        )
        with self._tracer.observe(
            "tutor.hint",
            as_type="agent",
            input={"answer": answer, "palier": palier},
            metadata={"prompt": LEARN_PROMPT_VERSION, "exercise": exercise.get("id")},
        ) as observation:
            output = await asyncio.wait_for(
                self._classifier(messages, HintOutput),
                timeout=self._limits.timeout_seconds,
            )
            if not isinstance(output, HintOutput):
                raise TutorOutputError("Sortie de l'indice invalide.")
            message = output.message.strip()
            if not message or len(message) > self._limits.max_message_chars:
                raise TutorOutputError("Indice vide ou trop long.")
            leaked = leaks_answer(message, str(exercise["expected"]))
            observation.update(output={"message": message, "leaked": leaked})
        return None if leaked else message
