"""Contrats du Source Checker.

Le modèle *transcrit* les assertions d'un contenu importé ; il ne les juge
jamais. Le schéma d'extraction ne contient donc aucun champ de verdict : un
contenu qui tenterait de faire « valider » un passage n'a aucun moyen de le
faire passer par la sortie du modèle.
"""

from typing import Literal

from pydantic import BaseModel, Field

AssertionKind = Literal[
    "derivative",  # f'(x) = ...
    "limit",
    "equivalence",  # égalité algébrique valable pour tout x
    "solution_set",  # solutions d'une équation
    "conceptual",  # affirmation de cours, implication, théorème
    "other",
]
CALCULABLE_KINDS: frozenset[str] = frozenset(
    {"derivative", "limit", "equivalence", "solution_set"}
)

ReviewVerdict = Literal["correct", "incorrect", "incomplete", "unverifiable"]
# Voie qui a établi le verdict (cahier §8.2). Le verdict lui-même est porté par
# `AssertionReview` (agents/session/state.py), contrat partagé avec le graphe.
ReviewPath = Literal["symbolic", "catalogue", "none"]


class ExtractedAssertion(BaseModel):
    quote: str = Field(
        description="Copie exacte du passage du contenu importé, sans reformulation."
    )
    kind: AssertionKind
    variable: str | None = Field(description="Variable, par défaut x.")
    expression: str | None = Field(
        description="LaTeX. derivative : f(x) ; limit : l'expression ; "
        "equivalence : membre de gauche ; solution_set : l'équation."
    )
    claimed: str | None = Field(
        description="LaTeX. derivative : dérivée annoncée ; limit : limite annoncée "
        "(+\\infty, -\\infty) ; equivalence : membre de droite."
    )
    point: str | None = Field(description="limit : point en LaTeX (+\\infty...).")
    direction: Literal["left", "right", "both"] | None = Field(
        description="limit : à gauche, à droite, ou des deux côtés."
    )
    claimed_solutions: list[str] = Field(
        description="solution_set : solutions annoncées, une par élément, en LaTeX."
    )


class ExtractionOutput(BaseModel):
    assertions: list[ExtractedAssertion]
