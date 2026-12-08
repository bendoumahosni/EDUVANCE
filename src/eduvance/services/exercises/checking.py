"""Correction d'une réponse à un exercice : par le code, jamais par le modèle.

Dérivée et expression passent par SymPy (invariant 7) ; un choix fermé se
compare exactement. Une réponse illisible est « unverifiable » : le Tuteur
demande alors de la réécrire, il ne la devine pas.
"""

import re
from dataclasses import dataclass
from typing import Literal

from eduvance.services.exercises.bank import Exercise
from eduvance.symbolic.checks import check_derivative, check_equivalence
from eduvance.symbolic.parsing import strip_definition

AnswerVerdict = Literal["correct", "incorrect", "unverifiable"]

# Saisie au clavier : « 3cos(3x) » pour « 3\cos(3x) ».
_BARE_FUNCTION = re.compile(r"(?<![\\a-zA-Z])(sin|cos|tan|ln|exp)(?![a-zA-Z])")


@dataclass(frozen=True, slots=True)
class AnswerCheck:
    verdict: AnswerVerdict
    reason: str


def _normalize(answer: str) -> str:
    text = answer.strip().strip("$").strip()
    return _BARE_FUNCTION.sub(r"\\\1", text)


def check_answer(exercise: Exercise, answer: str) -> AnswerCheck:
    if not answer.strip():
        return AnswerCheck("unverifiable", "Réponse vide.")
    if exercise.check_kind == "choice":
        chosen = answer.strip().lower()
        if chosen not in {c.lower() for c in exercise.choices}:
            return AnswerCheck("unverifiable", "Réponse hors des choix proposés.")
        if chosen == exercise.expected.lower():
            return AnswerCheck("correct", "Bonne réponse.")
        return AnswerCheck("incorrect", "Ce n'est pas la bonne réponse.")
    text = strip_definition(_normalize(answer))
    if exercise.check_kind == "expression" and text.count("=") == 1:
        # « f'(2) = 12 », « f'_g(2)=-4 » : seule la valeur compte.
        text = text.split("=")[1]
    if exercise.check_kind == "derivative":
        assert exercise.function_latex is not None  # vérifié au chargement
        check = check_derivative(exercise.function_latex, text, "x")
    else:
        check = check_equivalence(exercise.expected, text, "x")
    if check.verdict == "correct":
        return AnswerCheck("correct", "Le calcul confirme ta réponse.")
    if check.verdict == "incorrect":
        return AnswerCheck("incorrect", "Le calcul ne confirme pas ta réponse.")
    return AnswerCheck("unverifiable", "Je n'arrive pas à lire ta réponse.")
