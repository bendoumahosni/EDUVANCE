"""Graphe LangGraph du Diagnostic : un seul nœud, sortie structurée fermée.

Le modèle est injecté sous la forme d'un `StructuredClassifier` : le graphe
ne connaît ni le fournisseur ni la clé, et les tests le remplacent par un
double déterministe.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, NotRequired, Protocol, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from eduvance.agents.diagnostic.prompts import build_messages
from eduvance.agents.diagnostic.schemas import (
    Diagnosis,
    build_output_model,
    to_diagnosis,
)
from eduvance.catalogue.models import Misconception


class StructuredClassifier(Protocol):
    """Appelle un modèle et renvoie une instance de `schema`."""

    async def __call__(
        self, messages: Sequence[BaseMessage], schema: type[BaseModel]
    ) -> BaseModel: ...


@dataclass(frozen=True, slots=True)
class DiagnosticLimits:
    """Bornes déterministes autour de l'appel au modèle (invariant 12)."""

    timeout_seconds: float
    abstention_threshold: float


class DiagnosticState(TypedDict):
    statement: str
    production: str
    fiches: list[Misconception]
    diagnosis: NotRequired[Diagnosis]


class DiagnosticAgent:
    """Enveloppe typée autour du graphe compilé."""

    def __init__(self, classifier: StructuredClassifier, limits: DiagnosticLimits):
        self._classifier = classifier
        self._limits = limits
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
        messages = build_messages(
            statement=state["statement"],
            production=state["production"],
            fiches=fiches,
        )
        output = await asyncio.wait_for(
            self._classifier(messages, schema), timeout=self._limits.timeout_seconds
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
        state: DiagnosticState = {
            "statement": statement,
            "production": production,
            "fiches": list(fiches),
        }
        result = await self._graph.ainvoke(state)
        diagnosis: Diagnosis = result["diagnosis"]
        return diagnosis
