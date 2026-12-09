"""Routage de la séance : du code, jamais une décision du modèle (invariant 4).

Chaque arête conditionnelle se lit dans le mode d'interaction et dans l'état
déjà calculé. Fonctions pures, testées une à une.
"""

from typing import Literal

from eduvance.agents.diagnostic.schemas import UNCLASSIFIED
from eduvance.agents.session.state import SessionState

Mode = Literal[
    "explain_my_error", "understand_answer", "learn_notion", "answer_dispute"
]
MODES: tuple[Mode, ...] = (
    "explain_my_error",
    "understand_answer",
    "learn_notion",
    "answer_dispute",
)

# Mode 3 : indices sur l'exercice d'entraînement, réponses illisibles tolérées.
MAX_HINTS = 2
MAX_UNREADABLE = 2


class UnknownModeError(ValueError):
    """Mode d'interaction sans route (pas encore implémenté)."""


def route_entry(
    state: SessionState,
) -> Literal["verify_production", "check_source", "learn_prepare", "assess"]:
    """Cahier §7.2 : réponse soumise à un exercice connu → vérification par le
    calcul (invariant 7), puis Diagnostic si elle n'est pas établie juste ;
    contenu externe importé → Source Checker, puis Diagnostic ; notion à
    travailler → explication puis exercices (mode 3) ; réponse à la question
    supplémentaire d'une contestation → évaluation directe par le Tuteur : la
    fiche et la question sont déjà connues, rien n'est rediagnostiqué."""
    mode = state["mode"]
    if mode == "explain_my_error":
        return "verify_production"
    if mode == "understand_answer":
        return "check_source"
    if mode == "learn_notion":
        return "learn_prepare"
    if mode == "answer_dispute":
        return "assess"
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


def route_after_verification(
    state: SessionState,
) -> Literal["close_correct", "diagnose"]:
    """Mode 1 : la production n'est déclarée juste que si SymPy en valide au
    moins un calcul et n'en réfute aucun. Calcul faux, incomplet, ou rien de
    vérifiable : le Diagnostic prend la main, comme avant. Les assertions
    conceptuelles (`pending`) ne suffisent jamais à conclure."""
    verdicts = {r["verdict"] for r in state.get("verification", [])}
    if "correct" in verdicts and not verdicts & {"incorrect", "incomplete"}:
        return "close_correct"
    return "diagnose"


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


def route_after_learn_prepare(
    state: SessionState,
) -> Literal["learn_ask", "learn_no_exercise"]:
    return "learn_ask" if state.get("exercise") else "learn_no_exercise"


def route_after_learn_check(
    state: SessionState,
) -> Literal["learn_reask", "learn_hint", "learn_next", "learn_close"]:
    """Mode 3 (cahier §4) : explication, indices gradués sur l'exercice
    d'entraînement, puis un exercice nouveau de vérification, sans indice.
    Le verdict vient du code (SymPy ou choix fermé), jamais du modèle."""
    verdict = state["attempts"][-1]["verdict"]
    practice = state["stage"] == "practice"
    if verdict == "unverifiable" and state.get("unreadable", 0) <= MAX_UNREADABLE:
        return "learn_reask"
    if verdict == "correct":
        return "learn_next" if practice else "learn_close"
    if practice and len(state.get("hints", [])) < MAX_HINTS:
        return "learn_hint"
    return "learn_next" if practice else "learn_close"


def route_after_learn_next(
    state: SessionState,
) -> Literal["learn_ask", "learn_close"]:
    """Plus d'exercice nouveau disponible : la séance se clôt sur l'entraînement."""
    return "learn_ask" if state["stage"] == "verification" else "learn_close"
