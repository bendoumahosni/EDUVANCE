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
    planned_events: Annotated[list[PlannedEvent], operator.add]
