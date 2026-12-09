"""État d'une séance, sérialisé par le checkpointer.

Uniquement des valeurs JSON. Aucun identifiant d'élève (invariant 5) : le
rattachement séance → élève vit dans la table `sessions`, hors du graphe.
"""

import operator
from typing import Annotated, TypedDict

from pydantic import JsonValue


class PlannedEvent(TypedDict):
    """Événement que le graphe demande d'inscrire au journal.

    Le graphe ne touche pas à la base : le service de séance inscrit ces
    événements via le Knowledge Engine, avec un identifiant dérivé de la
    séance et de `key` (inscription idempotente).
    """

    key: str
    kind: str
    outcome: str
    misconception: str | None
    occurred_at: str
    source: str
    payload: dict[str, JsonValue]


class FicheRef(TypedDict):
    code: str
    title: str


class AssertionReview(TypedDict):
    """Verdict d'une assertion d'un contenu importé (mode 2), sérialisable.

    `subject`, `claimed` et `computed` sont du LaTeX écrit par SymPy ; `quote`
    est un passage vérifié comme présent dans le contenu de l'élève.
    `verdict` : correct, incorrect, incomplete, unverifiable — ou pending tant
    que le catalogue n'a pas été consulté. `path` : symbolic, catalogue, none.
    """

    index: int
    quote: str
    kind: str
    path: str
    verdict: str
    reason: str
    subject: str | None
    claimed: str | None
    computed: str | None
    fiche: FicheRef | None
    # Ce que le modèle a transcrit (expression, valeur annoncée…), pour l'audit.
    transcription: dict[str, JsonValue] | None


class SessionState(TypedDict, total=False):
    mode: str
    statement: str
    production: str
    fiches: list[dict[str, str]]
    diagnosis: dict[str, JsonValue]
    fiche: dict[str, str]
    question: str
    answer: str
    assessment: dict[str, JsonValue]
    intervention: dict[str, JsonValue]
    reply: str
    # Mode 2 : verdicts du Source Checker, puis complétés par le catalogue.
    review: list[AssertionReview]
    # Mode 1 : vérification de la production par le calcul, avant tout
    # diagnostic. Jamais montrée à l'élève (elle contient la valeur attendue).
    verification: list[AssertionReview]
    # Mode 3 (« Apprends-moi ») : notion choisie, ce qui a déjà été tenté lors
    # des séances passées (sections expliquées, exercices proposés), passages du
    # cours retrouvés par le RAG, exercice en cours (réponse attendue comprise :
    # l'état reste côté serveur) et étape (practice, puis verification).
    notion_id: str
    tried_sections: list[str]
    seen_exercises: list[str]
    passages: list[dict[str, str]]
    explained_sections: list[str]
    exercise: dict[str, JsonValue]
    stage: str
    hints: list[str]
    attempts: list[dict[str, str]]
    unreadable: int
    pending_message: str
    practice_result: str
    planned_events: Annotated[list[PlannedEvent], operator.add]
