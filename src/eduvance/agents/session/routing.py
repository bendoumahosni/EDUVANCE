"""Routage de la séance : du code, jamais une décision du modèle (invariant 4).

Chaque arête conditionnelle se lit dans le mode d'interaction et dans l'état
déjà calculé. Fonctions pures, testées une à une.
"""

from typing import Literal

from eduvance.agents.diagnostic.schemas import UNCLASSIFIED
from eduvance.agents.session.state import SessionState

Mode = Literal["explain_my_error", "understand_answer"]
MODES: tuple[Mode, ...] = ("explain_my_error", "understand_answer")


class UnknownModeError(ValueError):
    """Mode d'interaction sans route (pas encore implémenté)."""


def route_entry(state: SessionState) -> Literal["diagnose", "check_source"]:
    """Cahier §7.2 : réponse soumise à un exercice connu → Diagnostic ;
    contenu externe importé → Source Checker, puis Diagnostic."""
    mode = state["mode"]
    if mode == "explain_my_error":
        return "diagnose"
    if mode == "understand_answer":
        return "check_source"
    raise UnknownModeError(mode)


def route_after_source_check(
    state: SessionState,
) -> Literal["close_nothing_to_review", "classify_assertions", "conclude_review"]:
    """Rien à vérifier → fermeture ; assertions conceptuelles → catalogue ;
    sinon les verdicts du calcul suffisent."""
    review = state["review"]
    if not review:
        return "close_nothing_to_review"
    if any(r["verdict"] == "pending" for r in review):
        return "classify_assertions"
    return "conclude_review"


def route_after_diagnosis(
    state: SessionState,
) -> Literal["ask_question", "close_unclassified"]:
    """Une fiche → sa question discriminante ; abstention → question ouverte."""
    if state["diagnosis"]["label"] == UNCLASSIFIED:
        return "close_unclassified"
    return "ask_question"


def route_after_assessment(
    state: SessionState,
) -> Literal["remediate", "close_refuted", "close_unclear"]:
    verdict = state["assessment"]["verdict"]
    if verdict == "confirms":
        return "remediate"
    if verdict == "refutes":
        return "close_refuted"
    return "close_unclear"
