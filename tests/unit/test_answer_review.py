"""Mode « Comprends cette réponse » : Source Checker → Diagnostic → relance.

Le modèle est factice (il transcrit ce qu'on lui dicte) ; SymPy est le vrai.
"""

import uuid
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from eduvance.agents.session.graph import SessionGraph, SessionTurn
from eduvance.agents.session.review import REPLY_NOTHING_TO_REVIEW
from tests.factories import (
    ScriptedClassifier,
    build_session_graph,
    extracted,
    make_fiche,
    review_script,
)

CODE = "TST-401"
FICHES = [make_fiche(CODE), make_fiche("TST-402")]

CONTENT = r"""Soit $f(x)=\sin(2x)$. On a $f'(x)=\cos(2x)$.
De plus $\lim_{x \to +\infty} \frac{2x+1}{x-3} = 2$.
Comme $f$ est continue en $0$, elle est dérivable en $0$."""

FALSE_DERIVATIVE = extracted(
    r"f'(x)=\cos(2x)", "derivative", expression=r"\sin(2x)", claimed=r"\cos(2x)"
)
TRUE_LIMIT = extracted(
    r"\lim_{x \to +\infty} \frac{2x+1}{x-3} = 2",
    "limit",
    expression=r"\frac{2x+1}{x-3}",
    point=r"+\infty",
    claimed="2",
)
CONCEPTUAL = extracted(
    "Comme $f$ est continue en $0$, elle est dérivable en $0$", "conceptual"
)


def _graph(classifier: ScriptedClassifier, **kw: Any) -> SessionGraph:
    return build_session_graph(classifier, InMemorySaver(), **kw)


async def _review(
    assertions: list[dict[str, Any]],
    *,
    label: str = "unclassified",
    content: str = CONTENT,
    **kw: Any,
) -> tuple[SessionTurn, ScriptedClassifier]:
    classifier = ScriptedClassifier(review_script(assertions, label=label))
    turn = await _graph(classifier, **kw).start(
        str(uuid.uuid4()),
        statement="",
        production=content,
        fiches=FICHES,
        mode="understand_answer",
    )
    return turn, classifier


def _verdicts(turn: SessionTurn) -> list[tuple[str, str]]:
    assert turn.review is not None
    return [(r["path"], r["verdict"]) for r in turn.review]


async def test_three_paths_in_order_with_their_proof() -> None:
    turn, classifier = await _review(
        [FALSE_DERIVATIVE, TRUE_LIMIT, CONCEPTUAL], label=CODE
    )

    assert not turn.awaiting_answer
    assert _verdicts(turn) == [
        ("symbolic", "incorrect"),
        ("symbolic", "correct"),
        ("catalogue", "incorrect"),
    ]
    assert turn.review is not None
    derivative, _, concept = turn.review
    assert derivative["computed"] == r"2 \cos{\left(2 x \right)}"  # preuve SymPy
    assert concept["fiche"] == {"code": CODE, "title": f"Fiche de test {CODE}"}
    assert classifier.schemas_called() == ["ExtractionOutput", "DiagnosticOutput"]


async def test_reply_is_a_follow_up_question_on_first_fault() -> None:
    turn, _ = await _review([TRUE_LIMIT, FALSE_DERIVATIVE])
    assert turn.reply.startswith("Passages relus : 2 — exacts : 1, faux : 1")
    assert turn.reply.endswith(
        r"Calcule toi-même la dérivée de $\sin{\left(2 x \right)}$. "
        r"Obtiens-tu $\cos{\left(2 x \right)}$ ?"
    )


async def test_catalogue_fault_asks_the_fiche_question() -> None:
    turn, _ = await _review([CONCEPTUAL], label=CODE)
    assert turn.reply.endswith(f"Question discriminante {CODE}")


async def test_review_is_journaled_as_assisted_never_as_mastery() -> None:
    turn, _ = await _review([FALSE_DERIVATIVE, CONCEPTUAL], label=CODE)
    (event,) = turn.planned_events
    assert (event["key"], event["kind"], event["outcome"]) == (
        "review",
        "assisted",
        "failure",
    )
    # La conception erronée est celle du contenu, pas de l'élève.
    assert event["misconception"] is None
    assert event["payload"]["subject"] == "imported_content"
    assert event["source"].startswith("source_checker/")


async def test_unmatched_conceptual_claim_is_never_validated() -> None:
    turn, _ = await _review([CONCEPTUAL], label="unclassified")
    assert _verdicts(turn) == [("catalogue", "unverifiable")]


async def test_calculable_only_does_not_consult_the_catalogue() -> None:
    turn, classifier = await _review([TRUE_LIMIT])
    assert _verdicts(turn) == [("symbolic", "correct")]
    assert classifier.schemas_called() == ["ExtractionOutput"]
    (event,) = turn.planned_events
    assert event["outcome"] == "success"
    assert "tiennent" in turn.reply


async def test_nothing_to_review_closes_without_event() -> None:
    turn, _ = await _review([])
    assert turn.reply == REPLY_NOTHING_TO_REVIEW
    assert turn.planned_events == []


async def test_other_kinds_are_explicit_abstentions() -> None:
    other = extracted("De plus", "other")
    turn, _ = await _review([other])
    assert _verdicts(turn) == [("none", "unverifiable")]


async def test_incomplete_extraction_is_unverifiable() -> None:
    partial = extracted(r"f'(x)=\cos(2x)", "derivative", claimed=r"\cos(2x)")
    turn, _ = await _review([partial])
    assert _verdicts(turn) == [("symbolic", "unverifiable")]


async def test_extraction_is_capped() -> None:
    turn, _ = await _review([TRUE_LIMIT] * 5, max_assertions=2)
    assert turn.review is not None and len(turn.review) == 2


async def test_incomplete_solution_set_gets_its_own_question() -> None:
    content = "Les solutions de $x^2-4=0$ sont : $x=2$."
    solutions = extracted(
        "Les solutions de $x^2-4=0$ sont : $x=2$",
        "solution_set",
        expression="x^2-4=0",
        solutions=["2"],
    )
    turn, _ = await _review([solutions], content=content)
    assert _verdicts(turn) == [("symbolic", "incomplete")]
    assert "d'autres solutions" in turn.reply


# AC-10 : toute assertion calculable passe par SymPy, et sa fausseté est détectée.
CALCULABLE_FALSE = {
    "derivative": (
        r"$(x^3)'=3x$",
        extracted(r"(x^3)'=3x", "derivative", expression="x^3", claimed="3x"),
    ),
    "limit": (
        r"$\lim_{x\to 0}\frac{\sin(x)}{x}=0$",
        extracted(
            r"\lim_{x\to 0}\frac{\sin(x)}{x}=0",
            "limit",
            expression=r"\frac{\sin(x)}{x}",
            point="0",
            claimed="0",
        ),
    ),
    "equivalence": (
        r"$(x+1)^2=x^2+1$",
        extracted(
            r"(x+1)^2=x^2+1", "equivalence", expression="(x+1)^2", claimed="x^2+1"
        ),
    ),
    "solution_set": (
        r"$\ln(x)=0$ donne $x=0$",
        extracted(
            r"\ln(x)=0$ donne $x=0",
            "solution_set",
            expression=r"\ln(x)=0",
            solutions=["0"],
        ),
    ),
}


@pytest.mark.parametrize("kind", sorted(CALCULABLE_FALSE))
async def test_every_calculable_claim_goes_through_sympy(kind: str) -> None:
    content, assertion = CALCULABLE_FALSE[kind]
    turn, classifier = await _review([assertion], content=content)
    assert _verdicts(turn) == [("symbolic", "incorrect")]
    assert "DiagnosticOutput" not in classifier.schemas_called()


async def test_quote_altered_by_control_character_is_still_found() -> None:
    r"""Le transcripteur remplace parfois `\c` par un caractère de contrôle."""
    content = r"Soit $f(x)=\sin(2x)$. Donc $f'=\cos 2x$."
    glitched = extracted(
        "Donc $f'=\x7fcos 2x$.",
        "derivative",
        expression=r"\sin(2x)",
        claimed=r"\cos(2x)",
    )
    turn, _ = await _review([glitched], content=content)
    assert _verdicts(turn) == [("symbolic", "incorrect")]
    assert turn.review is not None
    assert "\x7f" not in turn.review[0]["quote"]


async def test_transcription_is_kept_for_audit() -> None:
    turn, _ = await _review([FALSE_DERIVATIVE])
    assert turn.review is not None
    transcription = turn.review[0]["transcription"]
    assert transcription is not None
    assert transcription["expression"] == r"\sin(2x)"
    (event,) = turn.planned_events
    assertions = event["payload"]["assertions"]
    assert isinstance(assertions, list) and isinstance(assertions[0], dict)
    assert assertions[0]["transcription"] == transcription


async def test_catalogue_receives_the_whole_content_as_context() -> None:
    _, classifier = await _review([CONCEPTUAL], label=CODE)
    calls = [m for name, m in classifier.calls if name == "DiagnosticOutput"]
    human = str(calls[0][1].content)
    assert "<contexte>" in human and r"f'(x)=\cos(2x)" in human
