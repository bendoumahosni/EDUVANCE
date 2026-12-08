"""Mode 2 : de la liste des verdicts à ce que l'élève lit.

Fonctions pures, sans modèle. Le message ne contient que des gabarits fixes,
du LaTeX écrit par SymPy et des questions de fiche lues en base : aucun texte
du contenu importé n'y est recopié, une injection ne peut donc pas s'y glisser.
La sortie est une question de relance, pas une explication (cahier §8.3).
"""

from collections import Counter

from pydantic import JsonValue

from eduvance.agents.session.state import AssertionReview

FAULTY = ("incorrect", "incomplete")

REPLY_NOTHING_TO_REVIEW = (
    "Je ne trouve dans ce contenu aucune affirmation mathématique à vérifier. "
    "Quel passage te pose question ? Recopie-le avec le calcul détaillé."
)
_ALL_UNVERIFIABLE = (
    "Je ne peux vérifier aucun passage de ce contenu. Lequel te pose question ? "
    "Réécris-le avec le calcul détaillé."
)
_ALL_HOLD = (
    "Les passages que j'ai pu vérifier tiennent. Choisis-en un et refais-le sans "
    "regarder : arrives-tu au même résultat ?"
)


def has_fault(review: list[AssertionReview]) -> bool:
    return any(r["verdict"] in FAULTY for r in review)


def summary(review: list[AssertionReview]) -> str:
    counts = Counter(r["verdict"] for r in review)
    parts = [
        f"exacts : {counts['correct']}",
        f"faux : {counts['incorrect']}",
    ]
    if counts["incomplete"]:
        parts.append(f"incomplets : {counts['incomplete']}")
    parts.append(f"non vérifiables : {counts['unverifiable']}")
    return f"Passages relus : {len(review)} — " + ", ".join(parts) + "."


def _question_for(item: AssertionReview, fiche_questions: dict[str, str]) -> str:
    fiche = item["fiche"]
    if item["path"] == "catalogue" and fiche is not None:
        return fiche_questions[fiche["code"]]
    subject, claimed = item["subject"], item["claimed"]
    match item["kind"], item["verdict"]:
        case "derivative", _:
            return (
                f"Calcule toi-même la dérivée de ${subject}$. Obtiens-tu ${claimed}$ ?"
            )
        case "limit", _:
            return f"Reprends ${subject}$ pas à pas. Trouves-tu ${claimed}$ ?"
        case "equivalence", _:
            return (
                f"Teste l'égalité ${claimed}$ pour une valeur de $x$ de ton choix. "
                "Que constates-tu ?"
            )
        case "solution_set", "incomplete":
            return (
                f"L'équation ${subject}$ a-t-elle d'autres solutions que ${claimed}$ ? "
                "Vérifie chaque cas et le domaine."
            )
        case "solution_set", _:
            return (
                f"Remplace chaque valeur de ${claimed}$ dans l'équation ${subject}$ : "
                "la vérifient-elles toutes ?"
            )
    return _ALL_UNVERIFIABLE


def follow_up_question(
    review: list[AssertionReview], fiche_questions: dict[str, str]
) -> str:
    """Relance sur le premier passage fautif, sinon invitation à refaire."""
    faulty = [r for r in review if r["verdict"] in FAULTY]
    if faulty:
        return _question_for(faulty[0], fiche_questions)
    if any(r["verdict"] == "correct" for r in review):
        return _ALL_HOLD
    return _ALL_UNVERIFIABLE


def reply(review: list[AssertionReview], fiche_questions: dict[str, str]) -> str:
    return f"{summary(review)}\n\n{follow_up_question(review, fiche_questions)}"


def to_json(review: list[AssertionReview]) -> list[JsonValue]:
    """Verdicts sous forme de valeurs JSON, pour la charge utile du journal."""
    items: list[JsonValue] = []
    for r in review:
        fiche = r["fiche"]
        items.append(
            {
                "index": r["index"],
                "quote": r["quote"],
                "kind": r["kind"],
                "path": r["path"],
                "verdict": r["verdict"],
                "reason": r["reason"],
                "subject": r["subject"],
                "claimed": r["claimed"],
                "computed": r["computed"],
                "fiche": (
                    {"code": fiche["code"], "title": fiche["title"]} if fiche else None
                ),
                "transcription": r.get("transcription"),
            }
        )
    return items
