"""Graphe de séance : un routage en code, une seule voix côté élève.

Mode « Comprends ton erreur » (explain_my_error) :

    diagnose ─┬─ fiche → ask_question (pause) → assess ─┬─ confirms → remediate
              │                                         ├─ refutes  → close_refuted
              └─ unclassified → close_unclassified      └─ unclear  → close_unclear

Mode « Apprends-moi » (learn_notion) : voir `learning.py`.

Mode « Comprends cette réponse » (understand_answer), cahier §8 :

    check_source ─┬─ rien à vérifier → close_nothing_to_review
                  ├─ conceptuelles → classify_assertions → conclude_review
                  └─ calculables seules → conclude_review

- Le routage est porté par `routing.py` (code pur), jamais par le modèle.
- `ask_question` interrompt le graphe : la séance attend la réponse de l'élève,
  et le checkpointer garde l'état entre les deux requêtes.
- Les nœuds n'écrivent pas en base : ils *planifient* des événements que le
  service inscrit ensuite. Tout ce qui suit le diagnostic est `assisted` : ni
  le Tuteur ni son verdict ne touchent à l'estimation ou à la confiance.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from contextlib import nullcontext
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from eduvance.agents.diagnostic.graph import DiagnosticAgent
from eduvance.agents.diagnostic.prompts import PROMPT_VERSION
from eduvance.agents.diagnostic.schemas import UNCLASSIFIED, diagnosis_payload
from eduvance.agents.session import review as review_text
from eduvance.agents.session.learning import LearningFlow
from eduvance.agents.session.ports import (
    ContentChecker,
    CourseSearch,
    ExerciseSource,
    PublicExercise,
)
from eduvance.agents.session.routing import (
    Mode,
    route_after_assessment,
    route_after_diagnosis,
    route_after_learn_check,
    route_after_learn_next,
    route_after_learn_prepare,
    route_after_source_check,
    route_after_verification,
    route_entry,
)
from eduvance.agents.session.state import AssertionReview, PlannedEvent, SessionState
from eduvance.agents.tutor.agent import TutorAgent
from eduvance.agents.tutor.prompts import LEARN_PROMPT_VERSION, TUTOR_PROMPT_VERSION
from eduvance.catalogue.models import Misconception
from eduvance.observability.budget import (
    BudgetExceededError,
    BudgetPolicy,
    Usage,
    metered,
)
from eduvance.observability.session_scores import report_turn
from eduvance.observability.tracing import Tracer

# Contenu pédagogique adressé à l'élève quand la séance se ferme sans remédiation.
REPLY_CORRECT = (
    "Ta réponse est juste : je l'ai vérifiée par le calcul, il n'y a pas d'erreur "
    "à comprendre ici. Pour revoir la méthode pas à pas, choisis « Apprends-moi » "
    "sur cette notion."
)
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
REPLY_SESSION_END = "On s'arrête ici pour cette séance."


def budget_synthesis(values: dict[str, Any]) -> str:
    """Synthèse de fin de séance, à partir de ce que l'état contient déjà."""
    parts = [REPLY_SESSION_END]
    fiche = values.get("fiche")
    if fiche:
        parts.append(
            f"Piste en cours : « {fiche['title']} ». Garde ta production et "
            "reprends-la dans une prochaine séance."
        )
    elif values.get("review"):
        parts.append(review_text.summary(values["review"]))
    elif values.get("exercise"):
        parts.append(
            f"Garde l'exercice « {values['exercise']['title']} » et reprends-le "
            "dans une prochaine séance."
        )
    else:
        parts.append("Reprends cet exercice dans une prochaine séance.")
    return " ".join(parts)


# Étapes annoncées à l'élève pendant un tour (flux SSE), au moment où elles
# commencent : ce que le système fait, jamais son coût ni ses hypothèses.
STEP_LABELS: dict[str, str] = {
    "verify_production": "Je vérifie ton calcul…",
    "diagnose": "Je lis ta production…",
    "assess": "Je lis ta réponse…",
    "remediate": "Je prépare une explication…",
    "check_source": "Je vérifie chaque calcul…",
    "classify_assertions": "Je relis le raisonnement…",
    "learn_prepare": "Je relis le cours et je choisis un exercice…",
    "learn_check": "Je vérifie ta réponse…",
    "learn_hint": "Je prépare un indice…",
    "learn_next": "Je choisis un exercice nouveau…",
}

ProgressCallback = Callable[[str, str], Awaitable[None]]


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True, slots=True)
class SessionTurn:
    """Ce que l'élève voit à l'issue d'une requête, et ce qu'il faut journaliser."""

    awaiting_answer: bool
    reply: str
    planned_events: list[PlannedEvent]
    review: list[AssertionReview] | None = None  # mode 2 seulement
    # Mode 3 : exercice en cours (sans sa réponse) et passages du cours cités.
    exercise: PublicExercise | None = None
    citations: list[dict[str, str]] | None = None
    # Exploitation seulement, jamais montrés à l'élève (cahier §11.6).
    usage: Usage = Usage()
    latency_ms: int = 0
    budget_exhausted: bool = False


class SessionGraph:
    def __init__(
        self,
        diagnostic: DiagnosticAgent,
        tutor: TutorAgent,
        checker: ContentChecker,
        checkpointer: BaseCheckpointSaver[Any],
        model_name: str,
        tracer: Tracer | None = None,
        budget: BudgetPolicy | None = None,
        course: CourseSearch | None = None,
        exercises: ExerciseSource | None = None,
    ) -> None:
        self._tracer = tracer or Tracer()
        # Mode 3 : RAG sur le cours et banque d'exercices ; sans eux, le mode
        # est indisponible et les deux autres fonctionnent à l'identique.
        self._learning = LearningFlow(
            tutor, course, exercises, f"tutor/{LEARN_PROMPT_VERSION}/{model_name}"
        )
        # Sans politique : pas de compteur (tests, outils hors séance).
        self._budget = budget
        self._diagnostic = diagnostic
        self._tutor = tutor
        self._checker = checker
        self._diagnostic_source = f"diagnostic/{PROMPT_VERSION}/{model_name}"
        self._tutor_source = f"tutor/{TUTOR_PROMPT_VERSION}/{model_name}"

        graph = StateGraph(SessionState)
        graph.add_node("verify_production", self._verify_production)
        graph.add_node("close_correct", self._close_correct)
        graph.add_node("diagnose", self._diagnose)
        graph.add_node("ask_question", self._ask_question)
        graph.add_node("assess", self._assess)
        graph.add_node("remediate", self._remediate)
        graph.add_node("close_unclassified", self._close_unclassified)
        graph.add_node("close_refuted", self._close_refuted)
        graph.add_node("close_unclear", self._close_unclear)
        graph.add_node("check_source", self._check_source)
        graph.add_node("classify_assertions", self._classify_assertions)
        graph.add_node("conclude_review", self._conclude_review)
        graph.add_node("close_nothing_to_review", self._close_nothing_to_review)
        learning = self._learning
        graph.add_node("learn_prepare", learning.prepare)
        graph.add_node("learn_ask", learning.ask)
        graph.add_node("learn_check", learning.check)
        graph.add_node("learn_reask", learning.reask)
        graph.add_node("learn_hint", learning.hint)
        graph.add_node("learn_next", learning.next)
        graph.add_node("learn_close", learning.close)
        graph.add_node("learn_no_exercise", learning.no_exercise)

        graph.add_conditional_edges(
            START,
            route_entry,
            ["verify_production", "check_source", "learn_prepare", "assess"],
        )
        graph.add_conditional_edges(
            "learn_prepare",
            route_after_learn_prepare,
            ["learn_ask", "learn_no_exercise"],
        )
        graph.add_edge("learn_ask", "learn_check")
        graph.add_conditional_edges(
            "learn_check",
            route_after_learn_check,
            ["learn_reask", "learn_hint", "learn_next", "learn_close"],
        )
        graph.add_edge("learn_reask", "learn_ask")
        graph.add_edge("learn_hint", "learn_ask")
        graph.add_conditional_edges(
            "learn_next", route_after_learn_next, ["learn_ask", "learn_close"]
        )
        graph.add_conditional_edges(
            "check_source",
            route_after_source_check,
            ["close_nothing_to_review", "classify_assertions", "conclude_review"],
        )
        graph.add_edge("classify_assertions", "conclude_review")
        graph.add_conditional_edges(
            "verify_production",
            route_after_verification,
            ["close_correct", "diagnose"],
        )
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
            "close_correct",
            "close_unclassified",
            "close_refuted",
            "close_unclear",
            "conclude_review",
            "close_nothing_to_review",
            "learn_close",
            "learn_no_exercise",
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
        mode: Mode = "explain_my_error",
        notion_id: str = "",
        tried_sections: list[str] | None = None,
        seen_exercises: list[str] | None = None,
        follow_up_answer: str = "",
        progress: ProgressCallback | None = None,
    ) -> SessionTurn:
        """Ouvre une séance. En mode 2, `production` est le contenu importé ;
        en mode 3, `notion_id` est la notion à travailler, et `tried_sections` /
        `seen_exercises` ce qui a déjà été tenté lors des séances passées.

        Mode `answer_dispute` : `statement` et `production` sont ceux de la
        preuve contestée, `fiches` contient la seule fiche en cause et
        `follow_up_answer` la réponse de l'élève à sa question discriminante.
        """
        state: SessionState = {
            "mode": mode,
            "statement": statement,
            "production": production,
            "fiches": [f.model_dump() for f in fiches],
            "planned_events": [],
        }
        if mode == "learn_notion":
            state |= {
                "notion_id": notion_id,
                "tried_sections": list(tried_sections or []),
                "seen_exercises": list(seen_exercises or []),
            }
        if mode == "answer_dispute":
            if len(fiches) != 1 or not follow_up_answer.strip():
                raise ValueError("answer_dispute : une fiche et une réponse requises")
            fiche = state["fiches"][0]
            state |= {
                "fiche": fiche,
                "question": fiche["discriminating_question"],
                "answer": follow_up_answer,
            }
        return await self._run_turn(
            "session.start",
            session_id,
            mode=mode,
            graph_input=state,
            trace_input={
                "statement": statement,
                "production": production,
                "notion": notion_id,
                "answer": follow_up_answer,
            },
            spent_before_eur=0.0,
            known_events=set(),
            progress=progress,
        )

    async def answer(
        self,
        session_id: str,
        answer: str,
        *,
        spent_eur: float = 0.0,
        progress: ProgressCallback | None = None,
    ) -> SessionTurn:
        """Reprend la séance. `spent_eur` : coût des tours précédents (en base)."""
        snapshot = await self._graph.aget_state(self._config(session_id))
        values = snapshot.values
        return await self._run_turn(
            "session.answer",
            session_id,
            mode=str(values.get("mode", "unknown")),
            graph_input=Command(resume=answer),
            trace_input={"answer": answer},
            spent_before_eur=spent_eur,
            known_events={e["key"] for e in values.get("planned_events", [])},
            progress=progress,
        )

    async def _run_turn(
        self,
        name: str,
        session_id: str,
        *,
        mode: str,
        graph_input: Any,
        trace_input: dict[str, str],
        spent_before_eur: float,
        known_events: set[str],
        progress: ProgressCallback | None = None,
    ) -> SessionTurn:
        """Un tour : trace, compteur de coût, plafond dur, scores."""
        budget = self._budget.turn(spent_before_eur) if self._budget else None
        started = time.perf_counter()
        # Une trace par tour ; la séance n'y figure que sous pseudonyme.
        with self._tracer.trace(
            name,
            session_id=session_id,
            tags=[mode],
            metadata={"mode": mode},
            input=trace_input,
        ) as trace:
            if budget is not None and budget.exhausted:
                turn = await self._budget_closing(session_id)
            else:
                try:
                    with metered(budget) if budget is not None else nullcontext():
                        result = await self._stream(
                            graph_input, self._config(session_id), progress
                        )
                    turn = self._turn(result)
                except BudgetExceededError:
                    turn = await self._budget_closing(session_id)
            turn = replace(
                turn,
                usage=budget.usage() if budget is not None else Usage(),
                latency_ms=round((time.perf_counter() - started) * 1000),
            )
            trace.update(output=self._trace_output(turn))
            report_turn(
                self._tracer,
                session_id=session_id,
                planned_events=[
                    e for e in turn.planned_events if e["key"] not in known_events
                ],
                usage=turn.usage,
                latency_ms=turn.latency_ms,
                session_cost_eur=spent_before_eur + turn.usage.cost_eur,
                budget_exhausted=turn.budget_exhausted,
                first_turn=not known_events and name == "session.start",
            )
        return turn

    async def _stream(
        self,
        graph_input: Any,
        config: dict[str, Any],
        progress: ProgressCallback | None,
    ) -> dict[str, Any]:
        """Exécute le graphe nœud par nœud : chaque étape connue est annoncée
        à son début (flux SSE), puis l'état final est rendu comme `ainvoke`."""
        values: dict[str, Any] = {}
        interrupts: list[Any] = []
        async for mode, chunk in self._graph.astream(
            graph_input, config, stream_mode=["tasks", "updates", "values"]
        ):
            if mode == "values":
                values = dict(chunk)
            elif mode == "updates":
                interrupts.extend(chunk.get("__interrupt__", ()))
            elif "result" not in chunk and progress is not None:
                # Début de tâche : l'étape est annoncée avant ses appels lents.
                label = STEP_LABELS.get(chunk["name"])
                if label is not None:
                    await progress(chunk["name"], label)
        if interrupts:
            values["__interrupt__"] = interrupts
        return values

    async def _budget_closing(self, session_id: str) -> SessionTurn:
        """Plafond atteint : la séance se termine proprement, avec une synthèse
        construite par le code (aucun appel de modèle). Le coût n'est jamais
        mentionné à l'élève (cahier §11.6)."""
        snapshot = await self._graph.aget_state(self._config(session_id))
        values = snapshot.values if snapshot else {}
        return SessionTurn(
            awaiting_answer=False,
            reply=budget_synthesis(values),
            planned_events=[],
            budget_exhausted=True,
        )

    @staticmethod
    def _trace_output(turn: SessionTurn) -> dict[str, Any]:
        return {
            "awaiting_answer": turn.awaiting_answer,
            "reply": turn.reply,
            "events": [
                {"kind": e["kind"], "outcome": e["outcome"]}
                for e in turn.planned_events
            ],
            "budget_exhausted": turn.budget_exhausted,
        }

    @property
    def supports_learning(self) -> bool:
        """Mode « Apprends-moi » configuré (RAG et banque d'exercices)."""
        return self._learning.available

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
            value = interrupts[0].value
            return SessionTurn(
                awaiting_answer=True,
                reply=str(value["message"]),
                planned_events=list(result.get("planned_events", [])),
                exercise=value.get("exercise"),
                citations=value.get("citations"),
            )
        return SessionTurn(
            awaiting_answer=False,
            reply=str(result["reply"]),
            planned_events=list(result.get("planned_events", [])),
            review=result.get("review"),
        )

    # --- nœuds ---

    async def _verify_production(self, state: SessionState) -> dict[str, Any]:
        """Invariant 7 : une dérivée juste se reconnaît par le calcul. Le mode
        « Comprends ton erreur » ne présume plus que la production est fausse."""
        verification = await self._checker.check(
            statement=state["statement"], content=state["production"]
        )
        return {"verification": verification}

    async def _close_correct(self, state: SessionState) -> dict[str, Any]:
        # Production de l'élève, établie juste par SymPy : un succès autonome,
        # sans conception erronée.
        event: PlannedEvent = {
            "key": "verification",
            "kind": "solve",
            "outcome": "success",
            "misconception": None,
            "occurred_at": _now(),
            "source": self._checker.source,
            "payload": {
                "statement": state["statement"],
                "production": state["production"],
                "assertions": review_text.to_json(state["verification"]),
            },
        }
        return {"reply": REPLY_CORRECT, "planned_events": [event]}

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

    # --- mode 2 : « Comprends cette réponse » ---

    async def _check_source(self, state: SessionState) -> dict[str, Any]:
        review = await self._checker.check(
            statement=state["statement"], content=state["production"]
        )
        return {"review": review}

    async def _classify_assertions(self, state: SessionState) -> dict[str, Any]:
        """Voie conceptuelle : le catalogue ne peut établir qu'une erreur. Sans
        fiche correspondante, l'assertion reste non vérifiable — jamais
        « correcte » sur la foi d'un modèle."""
        fiches = [Misconception.model_validate(f) for f in state["fiches"]]
        titles = {f.code: f.title for f in fiches}
        pending = [r for r in state["review"] if r["verdict"] == "pending"]
        diagnoses = await asyncio.gather(
            *(
                self._diagnostic.classify_assertion(
                    statement=state["statement"],
                    assertion=r["quote"],
                    context=state["production"],
                    fiches=fiches,
                )
                for r in pending
            )
        )
        resolved = {r["index"]: d for r, d in zip(pending, diagnoses, strict=True)}
        review: list[AssertionReview] = []
        for item in state["review"]:
            diagnosis = resolved.get(item["index"])
            if diagnosis is None:
                review.append(item)
            elif diagnosis.label == UNCLASSIFIED:
                review.append(
                    item
                    | {
                        "verdict": "unverifiable",
                        "reason": "Aucune fiche du catalogue ne correspond : je ne "
                        "peux pas valider ce passage.",
                    }
                )
            else:
                review.append(
                    item
                    | {
                        "verdict": "incorrect",
                        "reason": "Ce passage correspond à une conception erronée "
                        "du catalogue.",
                        "fiche": {
                            "code": diagnosis.label,
                            "title": titles[diagnosis.label],
                        },
                    }
                )
        return {"review": review}

    async def _conclude_review(self, state: SessionState) -> dict[str, Any]:
        review = state["review"]
        questions = {f["code"]: f["discriminating_question"] for f in state["fiches"]}
        message = review_text.reply(review, questions)
        # Comprendre une réponse trouvée ailleurs n'est pas savoir la produire :
        # toujours `assisted` (cahier §8.5). L'issue décrit le contenu relu, pas
        # l'élève ; aucune conception erronée ne lui est attribuée.
        event: PlannedEvent = {
            "key": "review",
            "kind": "assisted",
            "outcome": "failure" if review_text.has_fault(review) else "success",
            "misconception": None,
            "occurred_at": _now(),
            "source": self._checker.source,
            "payload": {
                "subject": "imported_content",
                "statement": state["statement"],
                "content": state["production"],
                "assertions": review_text.to_json(review),
                "question": review_text.follow_up_question(review, questions),
            },
        }
        return {"reply": message, "planned_events": [event]}

    async def _close_nothing_to_review(self, state: SessionState) -> dict[str, Any]:
        return {"reply": review_text.REPLY_NOTHING_TO_REVIEW}
