"""Banque d'exercices rédigée dans le corpus : lecture, validation, correction."""

from pathlib import Path

import pytest

from eduvance.services.exercises.bank import (
    ExerciseFormatError,
    parse_exercises,
    read_exercises,
)
from eduvance.services.exercises.checking import check_answer
from eduvance.services.rag.chunking import read_corpus

CORPUS = Path(__file__).resolve().parents[2] / "data" / "corpus" / "derivabilite"


def _doc(block: str, statement: str = "Calculer $f'(x)$.") -> str:
    head = (
        "# Exercices\n\n```notions\nderivee-composee: Dérivée composée\nn: N\n```\n\n"
        "## Un exercice {#ex-test}\n\n"
    )
    return f"{head}```exercice\n{block}\n```\n\n{statement}\n"


DERIVATIVE = """notion: derivee-composee
difficulte: 1
sections: cours#composee
fiches: DER-005
verification: derivative
fonction: \\sin(3x)
reponse: 3\\cos(3x)"""


def test_the_chapter_bank_is_valid_and_cites_existing_course_sections() -> None:
    sections = {c.section_ref for c in read_corpus(CORPUS, chapter="derivabilite")}
    bank = read_exercises(CORPUS, chapter="derivabilite", known_sections=sections)
    assert len(bank) >= 18
    assert {e.notion_id for e in bank} == {
        "derivabilite-point",
        "derivee-composee",
        "sens-de-variation",
    }
    # Chaque notion a des exercices de plusieurs difficultés : de quoi proposer
    # un exercice d'entraînement puis un exercice nouveau de vérification.
    for notion in {e.notion_id for e in bank}:
        assert len({e.difficulty for e in bank if e.notion_id == notion}) >= 2
    assert all(e.status == "provisional" for e in bank)


def test_the_bank_is_not_vectorized_with_the_course() -> None:
    documents = {c.document for c in read_corpus(CORPUS, chapter="derivabilite")}
    assert "exercices" not in documents


def test_a_wrong_expected_derivative_is_refused_at_load() -> None:
    wrong = DERIVATIVE.replace("reponse: 3\\cos(3x)", "reponse: \\cos(3x)")
    with pytest.raises(ExerciseFormatError, match="SymPy"):
        parse_exercises(_doc(wrong), chapter="derivabilite")


@pytest.mark.parametrize(
    ("block", "message"),
    [
        (DERIVATIVE.replace("difficulte: 1", "difficulte: 5"), "difficulté"),
        (DERIVATIVE.replace("derivative", "oral"), "inconnue"),
        (DERIVATIVE.replace("notion: derivee-composee\n", ""), "manquants"),
        (DERIVATIVE + "\nauteur: moi", "inconnue"),
        (
            "notion: n\ndifficulte: 1\nsections: cours#x\nverification: choice\n"
            "choix: oui | non\nreponse: peut-être",
            "choix",
        ),
    ],
)
def test_malformed_exercises_are_refused(block: str, message: str) -> None:
    with pytest.raises(ExerciseFormatError, match=message):
        parse_exercises(_doc(block), chapter="derivabilite")


def test_unknown_course_sections_are_refused() -> None:
    with pytest.raises(ExerciseFormatError, match="absentes du cours"):
        parse_exercises(
            _doc(DERIVATIVE), chapter="derivabilite", known_sections={"cours#autre"}
        )


@pytest.fixture(scope="module")
def bank() -> dict[str, object]:
    return {e.id: e for e in read_exercises(CORPUS, chapter="derivabilite")}


@pytest.mark.parametrize(
    ("exercise", "answer", "verdict"),
    [
        ("ex-composee-sinus", r"3\cos(3x)", "correct"),
        ("ex-composee-sinus", "3cos(3x)", "correct"),  # saisie au clavier
        ("ex-composee-sinus", r"f'(x) = 3\cos(3x)", "correct"),
        ("ex-composee-sinus", r"\cos(3x)", "incorrect"),  # DER-005
        ("ex-composee-sinus", "", "unverifiable"),
        ("ex-composee-sinus", "la dérivée du sinus", "unverifiable"),
        ("ex-composee-nombre-derive", "f'(2)=12", "correct"),
        ("ex-composee-nombre-derive", "4", "incorrect"),
        ("ex-point-racine", "Non", "correct"),
        ("ex-point-racine", "oui", "incorrect"),
        ("ex-point-racine", "peut-être", "unverifiable"),
    ],
)
def test_answers_are_checked_by_code(
    bank: dict[str, object], exercise: str, answer: str, verdict: str
) -> None:
    assert check_answer(bank[exercise], answer).verdict == verdict  # type: ignore[arg-type]
