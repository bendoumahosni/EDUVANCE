"""Ports du graphe de séance : ce qu'il attend, sans dépendre des services.

Le graphe n'importe aucun service (AC-7) : les implémentations (Source Checker,
recherche dans le cours, banque d'exercices) sont injectées à la construction.
"""

from collections.abc import Sequence
from typing import Protocol, TypedDict

from pydantic import JsonValue

from eduvance.agents.session.state import AssertionReview


class ContentChecker(Protocol):
    """Source Checker : extrait les assertions d'un contenu importé et vérifie
    les calculables. Les conceptuelles reviennent avec le verdict `pending`."""

    source: str

    async def check(self, *, statement: str, content: str) -> list[AssertionReview]: ...


class CoursePassage(TypedDict):
    """Passage du cours retrouvé par le RAG, avec de quoi le citer."""

    ref: str  # `cours#composee`
    label: str  # `Dérivabilité — cours, « Fonction composée »`
    content: str


class PublicExercise(TypedDict):
    """Ce que l'élève voit d'un exercice : jamais la réponse attendue."""

    id: str
    title: str
    statement: str
    check_kind: str
    choices: list[str]


class AnswerVerdict(TypedDict):
    verdict: str  # correct, incorrect, unverifiable
    reason: str


class CourseSearch(Protocol):
    """RAG sur le corpus de cours (invariant 11 : le cours seulement)."""

    async def search(self, query: str, *, k: int) -> list[CoursePassage]: ...


class ExerciseSource(Protocol):
    """Banque d'exercices : sélection par SQL sur métadonnées (invariant 11),
    correction par le code (invariant 7). Les exercices circulent dans l'état
    du graphe sous forme de dictionnaires JSON, réponse attendue comprise :
    l'état reste côté serveur ; seule `PublicExercise` part vers l'élève."""

    async def pick(
        self,
        notion_id: str,
        *,
        exclude: Sequence[str],
        sections: Sequence[str],
        min_difficulty: int,
    ) -> dict[str, JsonValue] | None: ...

    def check(self, exercise: dict[str, JsonValue], answer: str) -> AnswerVerdict: ...
