"""Graphe de séance « Comprends ton erreur ».

    diagnose ─┬─ fiche → ask_question (pause) → assess ─┬─ confirms → remediate
              │                                         ├─ refutes  → close_refuted
              └─ unclassified → close_unclassified      └─ unclear  → close_unclear

- Le routage est porté par `routing.py` (code pur), jamais par le modèle.
- `ask_question` interrompt le graphe : la séance attend la réponse de l'élève,
  et le checkpointer garde l'état entre les deux requêtes.
- Les nœuds n'écrivent pas en base : ils *planifient* des événements que le
  service inscrit ensuite. Tout ce qui suit le diagnostic est `assisted` : ni
  le Tuteur ni son verdict ne touchent à l'estimation ou à la confiance.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from eduvance.agents.diagnostic.graph import DiagnosticAgent
from eduvance.agents.diagnostic.prompts import PROMPT_VERSION
from eduvance.agents.diagnostic.schemas import diagnosis_payload
from eduvance.agents.session.routing import (
    route_after_assessment,
    route_after_diagnosis,
    route_entry,
)
from eduvance.agents.session.state import PlannedEvent, SessionState
from eduvance.agents.tutor.agent import TutorAgent
from eduvance.agents.tutor.prompts import TUTOR_PROMPT_VERSION
from eduvance.catalogue.models import Misconception

# Contenu pédagogique adressé à l'élève quand la séance se ferme sans remédiation.
REPLY_UNCLASSIFIED = (
    "Je ne vois pas encore d'où vient l'écart. Peux-tu m'expliquer, étape par "
    "étape, comment tu as obtenu ta réponse ?"
)
REPLY_REFUTED = (
    "Ta réponse montre que tu fais bien la distinction. Reprends ta première "
    "production avec ce regard : qu'est-ce qui a changé ?"
)
REPLY_UNCLEAR = (
    "Je n'arrive pas à trancher avec ta réponse. On reprendra ce point sur un "
    "autre exercice."
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True, slots=True)
class SessionTurn:
    """Ce que l'élève voit à l'issue d'une requête, et ce qu'il faut journaliser."""

    awaiting_answer: bool
    reply: str
    planned_events: list[PlannedEvent]


class SessionGraph:
    def __init__(
        self,
        diagnostic: DiagnosticAgent,
        tutor: TutorAgent,
        checkpointer: BaseCheckpointSaver[Any],
        model_name: str,
    ) -> None:
        self._diagnostic = diagnostic
        self._tutor = tutor
        self._diagnostic_source = f"diagnostic/{PROMPT_VERSION}/{model_name}"
        self._tutor_source = f"tutor/{TUTOR_PROMPT_VERSION}/{model_name}"

        graph = StateGraph(SessionState)
        graph.add_node("diagnose", self._diagnose)
        graph.add_node("ask_question", self._ask_question)
        graph.add_node("assess", self._assess)
        graph.add_node("remediate", self._remediate)
        graph.add_node("close_unclassified", self._close_unclassified)
        graph.add_node("close_refuted", self._close_refuted)
        graph.add_node("close_unclear", self._close_unclear)

        graph.add_conditional_edges(START, route_entry, ["diagnose"])
        graph.add_conditional_edges(
            "diagnose", route_after_diagnosis, ["ask_question", "close_unclassified"]
        )
        graph.add_edge("ask_question", "assess")
        graph.add_conditional_edges(
            "assess",
            route_after_assessment,
            ["remediate", "close_refuted", "close_unclear"],
        )
        for terminal in (
            "remediate",
            "close_unclassified",
            "close_refuted",
            "close_unclear",
        ):
            graph.add_edge(terminal, END)
        # Any : les paramètres génériques de CompiledStateGraph varient d'une
        # version de LangGraph à l'autre ; l'interface publique est start/answer.
        self._graph: Any = graph.compile(checkpointer=checkpointer)

    # --- interface ---

    async def start(
        self,
        session_id: str,
        *,
        statement: str,
        production: str,
        fiches: list[Misconception],
    ) -> SessionTurn:
        state: SessionState = {
            "mode": "explain_my_error",
            "statement": statement,
            "production": production,
            "fiches": [f.model_dump() for f in fiches],
            "planned_events": [],
        }
        result = await self._graph.ainvoke(state, self._config(session_id))
        return self._turn(result)

    async def answer(self, session_id: str, answer: str) -> SessionTurn:
        result = await self._graph.ainvoke(
            Command(resume=answer), self._config(session_id)
        )
        return self._turn(result)

    async def is_awaiting_answer(self, session_id: str) -> bool:
        snapshot = await self._graph.aget_state(self._config(session_id))
        return bool(snapshot.next)

    @staticmethod
    def _config(session_id: str) -> dict[str, Any]:
        return {"configurable": {"thread_id": session_id}}

    @staticmethod
    def _turn(result: dict[str, Any]) -> SessionTurn:
        interrupts = result.get("__interrupt__") or []
        if interrupts:
            return SessionTurn(
                awaiting_answer=True,
                reply=str(interrupts[0].value["message"]),
                planned_events=list(result.get("planned_events", [])),
            )
        return SessionTurn(
            awaiting_answer=False,
            reply=str(result["reply"]),
            planned_events=list(result.get("planned_events", [])),
        )

    # --- nœuds ---

    async def _diagnose(self, state: SessionState) -> dict[str, Any]:
        fiches = [Misconception.model_validate(f) for f in state["fiches"]]
        diagnosis = await self._diagnostic.run(
            statement=state["statement"],
            production=state["production"],
            fiches=fiches,
        )
        event: PlannedEvent = {
            "key": "diagnosis",
            "kind": "solve",
            "outcome": "failure",
            "misconception": diagnosis.misconception,
            "occurred_at": _now(),
            "source": self._diagnostic_source,
            "payload": diagnosis_payload(
                statement=state["statement"],
                production=state["production"],
                catalogue=[f.code for f in fiches],
                diagnosis=diagnosis,
            ),
        }
        update: dict[str, Any] = {
            "diagnosis": diagnosis.to_payload(),
            "planned_events": [event],
        }
        fiche = next((f for f in state["fiches"] if f["code"] == diagnosis.label), None)
        if fiche is not None:
            update["fiche"] = fiche
        return update

    async def _ask_question(self, state: SessionState) -> dict[str, Any]:
        # Question lue dans la fiche : déterministe, donc rejouable à la reprise.
        question = state["fiche"]["discriminating_question"]
        answer = interrupt({"message": question})
        return {"question": question, "answer": str(answer)}

    async def _assess(self, state: SessionState) -> dict[str, Any]:
        assessment = await self._tutor.assess(
            fiche=state["fiche"],
            statement=state["statement"],
            production=state["production"],
            question=state["question"],
            answer=state["answer"],
        )
        return {
            "assessment": {
                "verdict": assessment.verdict,
                "model_verdict": assessment.model_verdict,
                "confidence": assessment.confidence,
                "abstained": assessment.abstained,
                "observed": list(assessment.observed),
            }
        }

    async def _remediate(self, state: SessionState) -> dict[str, Any]:
        intervention = await self._tutor.remediate(
            fiche=state["fiche"],
            statement=state["statement"],
            production=state["production"],
            question=state["question"],
            answer=state["answer"],
        )
        payload = {
            "palier": intervention.palier,
            "kind": intervention.kind,
            "message": intervention.message,
        }
        return {
            "intervention": payload,
            "reply": intervention.message,
            "planned_events": [
                self._exchange_event(state, "failure", payload, confirmed=True)
            ],
        }

    async def _close_refuted(self, state: SessionState) -> dict[str, Any]:
        return {
            "reply": REPLY_REFUTED,
            "planned_events": [
                self._exchange_event(state, "success", None, confirmed=False)
            ],
        }

    async def _close_unclear(self, state: SessionState) -> dict[str, Any]:
        # Rien de tranché : aucune preuve, ni pour ni contre.
        return {"reply": REPLY_UNCLEAR}

    async def _close_unclassified(self, state: SessionState) -> dict[str, Any]:
        return {"reply": REPLY_UNCLASSIFIED}

    def _exchange_event(
        self,
        state: SessionState,
        outcome: str,
        intervention: dict[str, Any] | None,
        *,
        confirmed: bool,
    ) -> PlannedEvent:
        """Échange autour de la question discriminante : toujours `assisted`.

        L'élève a reçu une question ciblée, donc de l'aide : ce n'est jamais
        une preuve de maîtrise autonome, quel que soit le verdict.
        """
        return {
            "key": "discrimination",
            "kind": "assisted",
            "outcome": outcome,
            "misconception": state["fiche"]["code"] if confirmed else None,
            "occurred_at": _now(),
            "source": self._tutor_source,
            "payload": {
                "hypothesis": state["fiche"]["code"],
                "status": "confirmed" if confirmed else "refuted",
                "question": state["question"],
                "answer": state["answer"],
                "assessment": state["assessment"],
                "intervention": intervention,
                "palier": intervention["palier"] if intervention else 0,
            },
        }
