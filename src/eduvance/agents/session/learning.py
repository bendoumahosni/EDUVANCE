"""Mode « Apprends-moi » (learn_notion) : les nœuds du graphe de séance.

    learn_prepare ─┬─ pas d'exercice → learn_no_exercise
                   └─ learn_ask (pause) → learn_check, puis selon le verdict :
        - illisible                  → learn_reask → learn_ask
        - faux, indices restants     → learn_hint  → learn_ask
        - entraînement terminé       → learn_next  → learn_ask (vérification)
                                                    ou learn_close (plus d'exercice)
        - vérification terminée      → learn_close

- L'exercice d'entraînement est choisi par SQL (notion, difficulté, jamais déjà
  proposé à l'élève) ; le RAG ne sert qu'à retrouver les passages du cours qui
  fondent l'explication (invariant 11).
- L'explication évite les sections déjà expliquées lors des séances passées :
  « une explication choisie selon ce qui a déjà été tenté » (cahier §4).
- Chaque réponse est corrigée par le code (SymPy ou choix fermé, invariant 7).
- Tout est `assisted` : une notion travaillée avec explication et indices n'est
  jamais une preuve de maîtrise autonome (cahier §4), y compris l'exercice de
  vérification qui suit immédiatement l'explication.
"""

from datetime import UTC, datetime
from typing import Any

from langgraph.types import interrupt

from eduvance.agents.session.ports import (
    CoursePassage,
    CourseSearch,
    ExerciseSource,
    PublicExercise,
)
from eduvance.agents.session.state import PlannedEvent, SessionState
from eduvance.agents.tutor.agent import TutorAgent

# Passages retrouvés, puis retenus pour l'explication.
SEARCH_DEPTH = 6
EXPLANATION_PASSAGES = 3
MAX_QUERY_CHARS = 450

REPLY_NO_EXERCISE = (
    "Je n'ai pas encore d'exercice nouveau à te proposer sur cette notion. "
    "Choisis une autre notion, ou reviens plus tard."
)
REPLY_UNREADABLE = (
    "Je n'arrive pas à lire ta réponse. Écris-la comme une formule, par exemple "
    r"$3\cos(3x)$ ou 3cos(3x), sans phrase autour."
)
REPLY_READ_FIRST = (
    "Avant l'exercice, relis les passages du cours indiqués : je préfère t'y "
    "renvoyer plutôt que d'improviser une explication."
)
REPLY_EXERCISE = "Voici l'exercice."
REPLY_UNREADABLE_CHOICE = "Réponds simplement par l'un des choix proposés."
REPLY_VERIFICATION = (
    "Maintenant, un exercice nouveau, sans indice, pour vérifier que c'est acquis."
)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def public_exercise(exercise: dict[str, Any]) -> PublicExercise:
    """Ce qui part vers l'élève : jamais la réponse attendue."""
    return {
        "id": str(exercise["id"]),
        "title": str(exercise["title"]),
        "statement": str(exercise["statement"]),
        "check_kind": str(exercise["check_kind"]),
        "choices": [str(c) for c in exercise.get("choices") or []],
    }


def _labels(passages: list[dict[str, str]], refs: list[str]) -> list[str]:
    by_ref = {p["ref"]: p["label"] for p in passages}
    return [by_ref[r] for r in refs if r in by_ref]


def _expected(exercise: dict[str, Any]) -> str:
    """Réponse attendue : formule entre $…$, ou choix en clair (« non »)."""
    if exercise["check_kind"] == "choice":
        return f"« {exercise['expected']} »"
    return f"${exercise['expected']}$"


def _sources_line(passages: list[dict[str, str]], refs: list[str]) -> str:
    labels = _labels(passages, refs)
    return "Pour revoir : " + " ; ".join(labels) + "." if labels else ""


def _as_dict(passage: CoursePassage) -> dict[str, str]:
    return {key: passage[key] for key in ("ref", "label", "content")}


def _choose_passages(
    found: list[CoursePassage], tried: set[str]
) -> list[dict[str, str]]:
    """Les passages pas encore expliqués d'abord ; à défaut, les meilleurs."""
    unique: list[CoursePassage] = []
    for passage in found:
        if passage["ref"] not in {p["ref"] for p in unique}:
            unique.append(passage)
    fresh = [p for p in unique if p["ref"] not in tried]
    chosen = (fresh + [p for p in unique if p["ref"] in tried])[:EXPLANATION_PASSAGES]
    return [_as_dict(p) for p in chosen]


class LearningFlow:
    def __init__(
        self,
        tutor: TutorAgent,
        course: CourseSearch | None,
        exercises: ExerciseSource | None,
        source: str,
    ) -> None:
        self._tutor = tutor
        self._course = course
        self._exercises = exercises
        self._source = source

    @property
    def available(self) -> bool:
        return self._course is not None and self._exercises is not None

    def _ports(self) -> tuple[CourseSearch, ExerciseSource]:
        if self._course is None or self._exercises is None:
            raise RuntimeError("Mode « Apprends-moi » non configuré.")
        return self._course, self._exercises

    async def prepare(self, state: SessionState) -> dict[str, Any]:
        course, exercises = self._ports()
        exercise = await exercises.pick(
            state["notion_id"],
            exclude=state.get("seen_exercises", []),
            sections=[],
            min_difficulty=1,
        )
        if exercise is None:
            return {}
        query = ". ".join(
            str(exercise[key]) for key in ("notion_title", "title", "statement")
        )
        found = await course.search(query[:MAX_QUERY_CHARS], k=SEARCH_DEPTH)
        tried = set(state.get("tried_sections", []))
        passages = _choose_passages(found, tried)
        explanation = await self._tutor.explain(
            notion=str(exercise["notion_title"]),
            exercise=exercise,
            passages=passages,
            tried_labels=_labels([_as_dict(p) for p in found], [r for r in tried if r]),
        )
        if explanation.abstained:
            # Pas d'explication inventée : on renvoie au cours, cité tel quel.
            cited = [p["ref"] for p in passages[:2]]
            message = REPLY_READ_FIRST
        else:
            cited = list(explanation.cited)
            message = explanation.message
        return {
            "exercise": exercise,
            "stage": "practice",
            "passages": passages,
            "explained_sections": cited,
            "hints": [],
            "attempts": [],
            "unreadable": 0,
            "pending_message": message.strip(),
        }

    async def ask(self, state: SessionState) -> dict[str, Any]:
        # Le message reste de la prose : l'exercice et les passages cités
        # voyagent dans leurs champs structurés, l'interface les met en forme.
        answer = interrupt(
            {
                "message": state.get("pending_message", "") or REPLY_EXERCISE,
                "exercise": public_exercise(state["exercise"]),
                "citations": [
                    {"ref": p["ref"], "label": p["label"]}
                    for p in state.get("passages", [])
                    if p["ref"] in state.get("explained_sections", [])
                ],
            }
        )
        return {"answer": str(answer), "pending_message": ""}

    async def check(self, state: SessionState) -> dict[str, Any]:
        _, exercises = self._ports()
        verdict = exercises.check(state["exercise"], state["answer"])
        attempts = [
            *state.get("attempts", []),
            {"answer": state["answer"], "verdict": verdict["verdict"]},
        ]
        unreadable = state.get("unreadable", 0) + (
            1 if verdict["verdict"] == "unverifiable" else 0
        )
        return {"attempts": attempts, "unreadable": unreadable}

    async def reask(self, state: SessionState) -> dict[str, Any]:
        choice = state["exercise"]["check_kind"] == "choice"
        return {
            "pending_message": REPLY_UNREADABLE_CHOICE if choice else REPLY_UNREADABLE
        }

    async def hint(self, state: SessionState) -> dict[str, Any]:
        hints = list(state.get("hints", []))
        # Paliers du cahier §7.1 : indice ciblé, puis étape guidée.
        palier = 1 if not hints else 3
        message = await self._tutor.hint(
            exercise=state["exercise"],
            passages=state.get("passages", []),
            answer=state["answer"],
            palier=palier,
        )
        if message is None:
            # Le modèle a recopié la réponse : indice écrit par le code.
            sources = _sources_line(
                state.get("passages", []), state.get("explained_sections", [])
            )
            message = f"Pas encore. Reprends le calcul étape par étape. {sources}"
        hints.append(message)
        return {"hints": hints, "pending_message": f"Pas tout à fait. {message}"}

    async def next(self, state: SessionState) -> dict[str, Any]:
        """Clôt l'entraînement et propose un exercice nouveau de vérification."""
        _, exercises = self._ports()
        practice = state["exercise"]
        succeeded = state["attempts"][-1]["verdict"] == "correct"
        event = self._event(state, succeeded)
        if succeeded:
            feedback = (
                "Exact."
                if practice["check_kind"] == "choice"
                else "Exact, le calcul le confirme."
            )
        else:
            feedback = (
                f"Voici la réponse attendue : {_expected(practice)}. "
                "Compare-la avec la tienne."
            )
        verification = await exercises.pick(
            state["notion_id"],
            exclude=[*state.get("seen_exercises", []), str(practice["id"])],
            sections=state.get("explained_sections", []),
            min_difficulty=int(practice["difficulty"]),  # type: ignore[arg-type]
        )
        update: dict[str, Any] = {
            "planned_events": [event],
            "practice_result": "success" if succeeded else "failure",
        }
        if verification is None:
            return update | {"reply": f"{feedback} {REPLY_NO_EXERCISE}"}
        return update | {
            "exercise": verification,
            "stage": "verification",
            "hints": [],
            "attempts": [],
            "unreadable": 0,
            "pending_message": f"{feedback}\n\n{REPLY_VERIFICATION}",
        }

    async def close(self, state: SessionState) -> dict[str, Any]:
        if state["stage"] != "verification":
            # Plus d'exercice nouveau : `next` a déjà clos et répondu.
            return {}
        exercise = state["exercise"]
        succeeded = state["attempts"][-1]["verdict"] == "correct"
        sources = _sources_line(
            state.get("passages", []), state.get("explained_sections", [])
        )
        if succeeded:
            reply = (
                "Exact, et sur un exercice que tu n'avais jamais vu. Pour que ce soit "
                "solide, refais ce type d'exercice dans quelques jours, sans aide."
            )
        else:
            reply = (
                f"Ce n'est pas encore ça : la réponse attendue était "
                f"{_expected(exercise)}. {sources} On reprendra cette notion "
                "avec un autre angle."
            )
        return {"reply": reply, "planned_events": [self._event(state, succeeded)]}

    async def no_exercise(self, state: SessionState) -> dict[str, Any]:
        return {"reply": REPLY_NO_EXERCISE}

    def _event(self, state: SessionState, succeeded: bool) -> PlannedEvent:
        exercise = state["exercise"]
        stage = state["stage"]
        return {
            "key": f"learn-{stage}",
            "kind": "assisted",
            "outcome": "success" if succeeded else "failure",
            "misconception": None,
            "occurred_at": _now(),
            "source": self._source,
            "payload": {
                "mode": "learn_notion",
                "stage": stage,
                "exercise_id": str(exercise["id"]),
                "exercise_title": str(exercise["title"]),
                "statement": str(exercise["statement"]),
                "attempts": [dict(a) for a in state.get("attempts", [])],
                "hints": len(state.get("hints", [])),
                "explained_sections": list(state.get("explained_sections", [])),
            },
        }
