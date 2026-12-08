"""Graphe LangGraph du Diagnostic : un seul nœud, sortie structurée fermée.

Le modèle est injecté sous la forme d'un `StructuredClassifier` : le graphe
ne connaît ni le fournisseur ni la clé, et les tests le remplacent par un
double déterministe.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NotRequired, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph import END, START, StateGraph

from eduvance.agents.classifier import StructuredClassifier
from eduvance.agents.diagnostic.prompts import (
    ASSERTION_PROMPT_VERSION,
    PROMPT_VERSION,
    build_assertion_messages,
    build_messages,
)
from eduvance.agents.diagnostic.schemas import (
    Diagnosis,
    build_output_model,
    to_diagnosis,
)
from eduvance.catalogue.models import Misconception
from eduvance.observability.tracing import Tracer, as_output


@dataclass(frozen=True, slots=True)
class DiagnosticLimits:
    """Bornes déterministes autour de l'appel au modèle (invariant 12)."""

    timeout_seconds: float
    abstention_threshold: float


class DiagnosticState(TypedDict):
    messages: list[BaseMessage]
    fiches: list[Misconception]
    diagnosis: NotRequired[Diagnosis]


class DiagnosticAgent:
    """Enveloppe typée autour du graphe compilé."""

    def __init__(
        self,
        classifier: StructuredClassifier,
        limits: DiagnosticLimits,
        tracer: Tracer | None = None,
    ):
        self._classifier = classifier
        self._limits = limits
        self._tracer = tracer or Tracer()
        graph = StateGraph(DiagnosticState)
        graph.add_node("diagnose", self._diagnose)
        graph.add_edge(START, "diagnose")
        graph.add_edge("diagnose", END)
        # Any : les paramètres génériques de CompiledStateGraph varient d'une
        # version de LangGraph à l'autre ; l'interface publique est `run`.
        self._graph: Any = graph.compile()

    async def _diagnose(self, state: DiagnosticState) -> dict[str, Diagnosis]:
        fiches = state["fiches"]
        schema = build_output_model([f.code for f in fiches])
        output = await asyncio.wait_for(
            self._classifier(state["messages"], schema),
            timeout=self._limits.timeout_seconds,
        )
        diagnosis = to_diagnosis(
            output,
            questions={f.code: f.discriminating_question for f in fiches},
            abstention_threshold=self._limits.abstention_threshold,
        )
        return {"diagnosis": diagnosis}

    async def run(
        self, *, statement: str, production: str, fiches: Sequence[Misconception]
    ) -> Diagnosis:
        """Diagnostique une production. Ne reçoit que des mathématiques :
        aucun identifiant d'élève ne peut atteindre le modèle."""
        messages = build_messages(
            statement=statement, production=production, fiches=fiches
        )
        with self._tracer.observe(
            "diagnostic",
            as_type="agent",
            input={"statement": statement, "production": production},
            metadata={"prompt": PROMPT_VERSION, "fiches": [f.code for f in fiches]},
        ) as observation:
            diagnosis = await self._classify(messages, fiches)
            observation.update(output=as_output(diagnosis))
        return diagnosis

    async def classify_assertion(
        self,
        *,
        statement: str,
        assertion: str,
        context: str,
        fiches: Sequence[Misconception],
    ) -> Diagnosis:
        """Confronte une affirmation extraite d'un contenu importé au catalogue
        (voie conceptuelle du mode 2). Une affirmation juste reçoit
        `unclassified` : le catalogue ne sait établir qu'une erreur.

        `context` : le contenu d'où l'affirmation est extraite. Une implication
        se juge avec sa prémisse, souvent citée dans une autre phrase."""
        messages = build_assertion_messages(
            statement=statement, assertion=assertion, context=context, fiches=fiches
        )
        with self._tracer.observe(
            "diagnostic.classify_assertion",
            as_type="agent",
            input={"assertion": assertion},
            metadata={
                "prompt": ASSERTION_PROMPT_VERSION,
                "fiches": [f.code for f in fiches],
            },
        ) as observation:
            diagnosis = await self._classify(messages, fiches)
            observation.update(output=as_output(diagnosis))
        return diagnosis

    async def _classify(
        self, messages: list[BaseMessage], fiches: Sequence[Misconception]
    ) -> Diagnosis:
        state: DiagnosticState = {"messages": messages, "fiches": list(fiches)}
        result = await self._graph.ainvoke(state)
        diagnosis: Diagnosis = result["diagnosis"]
        return diagnosis
