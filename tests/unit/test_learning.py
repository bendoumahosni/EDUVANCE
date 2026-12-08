"""Mode « Apprends-moi » : explication fondée sur le cours, indices gradués,
puis exercice nouveau de vérification. Verdicts par le code, jamais par le modèle."""

import uuid
from pathlib import Path
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from eduvance.agents.session.graph import SessionGraph
from eduvance.agents.session.learning import (
    REPLY_NO_EXERCISE,
    REPLY_READ_FIRST,
    REPLY_UNREADABLE,
    REPLY_VERIFICATION,
)
from eduvance.agents.session.routing import MAX_HINTS
from eduvance.agents.tutor.schemas import leaks_answer
from eduvance.services.exercises.bank import read_exercises
from tests.factories import (
    FakeCourseSearch,
    InMemoryExerciseSource,
    ScriptedClassifier,
    build_session_graph,
    learn_script,
    make_fiche,
)

CORPUS = Path(__file__).resolve().parents[2] / "data" / "corpus" / "derivabilite"
BANK = read_exercises(CORPUS, chapter="derivabilite")
FICHES = [make_fiche("TST-970")]
NOTION = "derivee-composee"
# Ordre de la banque : entraînement « puissance » (difficulté 1), puis
# vérification « sinus », liée à la section expliquée (cours#composee).
PRACTICE, PRACTICE_ANSWER = "ex-composee-puissance", "8(2x+1)^3"
VERIFICATION, VERIFICATION_ANSWER = "ex-composee-sinus", r"3\cos(3x)"


def _graph(
    classifier: ScriptedClassifier,
    *,
    course: FakeCourseSearch | None = None,
    bank: list[Any] | None = None,
) -> SessionGraph:
    return build_session_graph(
        classifier,
        InMemorySaver(),
        course=course or FakeCourseSearch(),
        exercises=InMemoryExerciseSource(BANK if bank is None else bank),
    )


async def _start(graph: SessionGraph, session_id: str, **kwargs: Any) -> Any:
    return await graph.start(
        session_id,
        statement="",
        production="",
        fiches=FICHES,
        mode="learn_notion",
        notion_id=NOTION,
        **kwargs,
    )


def _event(turn: Any, key: str) -> dict[str, Any]:
    """Les événements planifiés s'accumulent sur la séance (inscription
    idempotente) : on lit celui du tour par sa clé."""
    event: dict[str, Any] = next(e for e in turn.planned_events if e["key"] == key)
    return event


def _expected(exercise_id: str) -> str:
    return next(e.expected for e in BANK if e.id == exercise_id)


async def test_explanation_then_practice_then_a_new_exercise_to_verify() -> None:
    classifier = ScriptedClassifier(learn_script())
    course = FakeCourseSearch()
    graph, session_id = _graph(classifier, course=course), str(uuid.uuid4())

    first = await _start(graph, session_id)
    assert first.awaiting_answer
    assert first.exercise is not None and first.exercise["id"] == PRACTICE
    # L'explication vient du Tuteur, appuyée sur le cours, avec ses sources.
    assert "cos(u)" in first.reply
    # Le message reste de la prose : énoncé et sources voyagent à part.
    assert first.exercise["statement"] not in first.reply
    assert [c["ref"] for c in first.citations or []] == ["cours#composee"]
    assert first.citations == [
        {"ref": "cours#composee", "label": "Cours, « Fonction composée »"}
    ]
    # La réponse attendue ne part jamais vers l'élève.
    assert "expected" not in first.exercise
    assert _expected(PRACTICE) not in first.reply
    # Le RAG est interrogé avec l'exercice choisi par SQL, pas l'inverse.
    assert "(2x+1)^4" in course.queries[0]

    second = await graph.answer(session_id, PRACTICE_ANSWER)
    assert second.awaiting_answer
    assert second.exercise is not None and second.exercise["id"] == VERIFICATION
    assert REPLY_VERIFICATION in second.reply
    practice = _event(second, "learn-practice")
    assert (practice["kind"], practice["outcome"]) == ("assisted", "success")

    third = await graph.answer(session_id, VERIFICATION_ANSWER)
    assert not third.awaiting_answer
    verification = _event(third, "learn-verification")
    # Même réussie, la vérification qui suit l'explication reste `assisted`.
    assert (verification["kind"], verification["outcome"]) == ("assisted", "success")
    assert verification["misconception"] is None
    assert verification["payload"]["explained_sections"] == ["cours#composee"]
    # Aucun indice, aucun verdict de modèle : explication seulement.
    assert classifier.schemas_called() == ["ExplanationOutput"]


async def test_wrong_answers_get_graduated_hints_then_the_answer() -> None:
    classifier = ScriptedClassifier(learn_script())
    graph, session_id = _graph(classifier), str(uuid.uuid4())
    await _start(graph, session_id)

    for _ in range(MAX_HINTS):
        turn = await graph.answer(session_id, "4(2x+1)^3")  # DER-005
        assert turn.awaiting_answer and turn.exercise["id"] == PRACTICE  # type: ignore[index]
        assert "fonction intérieure" in turn.reply
    hint_prompts = [
        str(m[0].content) for name, m in classifier.calls if name == "HintOutput"
    ]
    assert "palier 1" in hint_prompts[0] and "palier 3" in hint_prompts[1]

    after = await graph.answer(session_id, "4(2x+1)^3")
    # Indices épuisés : la réponse attendue est montrée, puis la vérification.
    assert _expected(PRACTICE) in after.reply
    assert after.exercise is not None and after.exercise["id"] == VERIFICATION
    practice = _event(after, "learn-practice")
    assert practice["outcome"] == "failure"
    assert practice["payload"]["hints"] == MAX_HINTS
    assert len(practice["payload"]["attempts"]) == MAX_HINTS + 1

    closing = await graph.answer(session_id, r"\cos(3x)")
    assert not closing.awaiting_answer
    assert _event(closing, "learn-verification")["outcome"] == "failure"
    # Pas d'indice sur l'exercice de vérification.
    assert classifier.schemas_called().count("HintOutput") == MAX_HINTS


async def test_unreadable_answers_are_asked_again_without_a_hint() -> None:
    classifier = ScriptedClassifier(learn_script())
    graph, session_id = _graph(classifier), str(uuid.uuid4())
    await _start(graph, session_id)
    turn = await graph.answer(session_id, "je ne sais pas")
    assert turn.awaiting_answer and REPLY_UNREADABLE in turn.reply
    assert "HintOutput" not in classifier.schemas_called()
    assert turn.planned_events == []


async def test_past_sessions_steer_the_explanation_and_the_exercises() -> None:
    classifier = ScriptedClassifier(learn_script(grounding=["cours#nombre-derive"]))
    graph = _graph(classifier)
    first = await _start(
        graph,
        str(uuid.uuid4()),
        tried_sections=["cours#composee", "cours#composee-usuelles"],
        seen_exercises=[PRACTICE],
    )
    # Exercice déjà proposé : écarté. Sections déjà expliquées : relayées en
    # second, et signalées au Tuteur pour qu'il change d'angle.
    assert first.exercise is not None and first.exercise["id"] != PRACTICE
    [(_, messages)] = classifier.calls
    system = str(messages[0].content)
    assert "Déjà expliqué à cet élève" in system
    assert system.index("[methodes#methode-calcul-derivee]") < system.index(
        "[cours#composee]"
    )


async def test_an_ungrounded_explanation_falls_back_to_the_course() -> None:
    graph = _graph(ScriptedClassifier(learn_script(sufficient=False)))
    turn = await _start(graph, str(uuid.uuid4()))
    assert turn.reply == REPLY_READ_FIRST
    assert "cos(u)" not in turn.reply  # rien d'inventé n'est affiché
    # Le renvoi désigne des passages réels du cours, en citations.
    assert turn.citations


async def test_invented_sources_are_never_cited() -> None:
    graph = _graph(ScriptedClassifier(learn_script(grounding=["cours#inexistant"])))
    turn = await _start(graph, str(uuid.uuid4()))
    # Aucune source fournie citée : abstention, renvoi au cours réel.
    assert "inexistant" not in turn.reply
    assert turn.reply.startswith("Avant l'exercice")


async def test_a_hint_that_leaks_the_answer_is_replaced_by_the_code() -> None:
    leaky = learn_script(hint="La réponse est $8(2x+1)^3$.")
    graph, session_id = _graph(ScriptedClassifier(leaky)), str(uuid.uuid4())
    await _start(graph, session_id)
    turn = await graph.answer(session_id, "4(2x+1)^3")
    assert "8(2x+1)" not in turn.reply
    assert "étape par étape" in turn.reply


async def test_no_exercise_left_closes_cleanly() -> None:
    classifier = ScriptedClassifier(learn_script())
    turn = await _start(_graph(classifier, bank=[]), str(uuid.uuid4()))
    assert not turn.awaiting_answer and turn.reply == REPLY_NO_EXERCISE
    assert classifier.calls == []  # aucun appel de modèle sans exercice


def test_mode_3_is_unavailable_without_course_or_bank() -> None:
    graph = build_session_graph(ScriptedClassifier(learn_script()), InMemorySaver())
    assert not graph.supports_learning


@pytest.mark.parametrize(
    ("message", "leaked"),
    [
        ("Essaie $8 (2x+1)^{3}$", True),
        ("Pense au facteur 2.", False),
        ("Le résultat vaut 2", False),  # réponse trop courte pour être cherchée
    ],
)
def test_leak_detection(message: str, leaked: bool) -> None:
    expected = "2" if "vaut" in message else "8(2x+1)^3"
    assert leaks_answer(message, expected) is leaked


async def test_a_choice_exercise_shows_its_answer_in_plain_words() -> None:
    choices = [e for e in BANK if e.check_kind == "choice"][:2]
    assert len(choices) == 2 and choices[0].notion_id == choices[1].notion_id
    graph = _graph(ScriptedClassifier(learn_script()), bank=choices)
    session_id = str(uuid.uuid4())
    first = await graph.start(
        session_id,
        statement="",
        production="",
        fiches=FICHES,
        mode="learn_notion",
        notion_id=choices[0].notion_id,
    )
    assert first.exercise is not None and first.exercise["choices"]
    wrong = next(c for c in first.exercise["choices"] if c != choices[0].expected)
    for _ in range(MAX_HINTS + 1):  # indices épuisés : la réponse est montrée
        after = await graph.answer(session_id, wrong)
    # Un choix n'est pas une formule : « non », pas $non$ ; et pas de « calcul ».
    assert f"« {choices[0].expected} »" in after.reply
    assert f"${choices[0].expected}$" not in after.reply
