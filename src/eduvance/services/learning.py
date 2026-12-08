"""Implémentations des ports du mode « Apprends-moi » (agents/session/ports.py).

- `SqlExerciseSource` : banque d'exercices, sélection SQL sur métadonnées
  (invariant 11), correction par le code (invariant 7).
- `RetrieverCourseSearch` : RAG sur le corpus de cours seulement.
"""

from collections.abc import Sequence
from dataclasses import asdict
from typing import Any

from pydantic import JsonValue

from eduvance.agents.session.ports import AnswerVerdict, CoursePassage
from eduvance.db.pool import DictPool
from eduvance.db.repositories.exercises import ExerciseRepository
from eduvance.services.exercises.bank import Exercise
from eduvance.services.exercises.checking import check_answer
from eduvance.services.rag.retriever import CourseRetriever, SearchMode


def exercise_to_state(exercise: Exercise) -> dict[str, JsonValue]:
    data: dict[str, Any] = asdict(exercise)
    for key in ("section_refs", "misconceptions", "choices"):
        data[key] = list(data[key])
    return data


def exercise_from_state(data: dict[str, JsonValue]) -> Exercise:
    # Any : l'état du graphe est du JSON ; les champs sont relus tels quels.
    values: dict[str, Any] = dict(data)
    for key in ("section_refs", "misconceptions", "choices"):
        values[key] = tuple(values[key])
    return Exercise(**values)


class SqlExerciseSource:
    def __init__(self, pool: DictPool, chapter: str) -> None:
        self._pool = pool
        self._chapter = chapter

    async def pick(
        self,
        notion_id: str,
        *,
        exclude: Sequence[str],
        sections: Sequence[str],
        min_difficulty: int,
    ) -> dict[str, JsonValue] | None:
        async with self._pool.connection() as conn:
            exercise = await ExerciseRepository(conn).pick(
                self._chapter,
                notion_id,
                exclude=exclude,
                sections=sections,
                min_difficulty=min_difficulty,
            )
        return exercise_to_state(exercise) if exercise else None

    def check(self, exercise: dict[str, JsonValue], answer: str) -> AnswerVerdict:
        result = check_answer(exercise_from_state(exercise), answer)
        return {"verdict": result.verdict, "reason": result.reason}


class RetrieverCourseSearch:
    def __init__(self, retriever: CourseRetriever, mode: SearchMode) -> None:
        self._retriever = retriever
        self._mode = mode

    async def search(self, query: str, *, k: int) -> list[CoursePassage]:
        passages = await self._retriever.search(query, k=k, mode=self._mode)
        return [
            {
                "ref": p.citation.ref,
                "label": p.citation.label,
                "content": p.content,
            }
            for p in passages
        ]
