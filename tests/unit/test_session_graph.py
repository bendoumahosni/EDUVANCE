"""Graphe de séance complet, avec un checkpointer en mémoire et un modèle factice."""

import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from eduvance.agents.session.graph import (
    REPLY_REFUTED,
    REPLY_UNCLASSIFIED,
    REPLY_UNCLEAR,
    SessionGraph,
    SessionTurn,
)
from tests.factories import (
    ScriptedClassifier,
    build_session_graph,
    make_fiche,
    session_script,
)

CODE = "TST-301"
FICHES = [make_fiche(CODE), make_fiche("TST-302")]


def _graph(classifier: ScriptedClassifier) -> SessionGraph:
    return build_session_graph(classifier, InMemorySaver())


async def _start(graph: SessionGraph, session_id: str) -> object:
    return await graph.start(
        session_id, statement="énoncé", production="production", fiches=FICHES
    )


async def test_full_session_confirms_then_remediates() -> None:
    classifier = ScriptedClassifier(session_script(label=CODE))
    graph, sid = _graph(classifier), str(uuid.uuid4())

    first = await graph.start(
        sid, statement="énoncé", production="production", fiches=FICHES
    )
    assert first.awaiting_answer
    assert first.reply == f"Question discriminante {CODE}"  # lue dans la fiche
    assert [e["key"] for e in first.planned_events] == ["diagnosis"]
    assert await graph.is_awaiting_answer(sid)

    second = await graph.answer(sid, "toujours la même règle")
    assert not second.awaiting_answer
    assert second.reply == "Dérive $(2x)^2$ de deux façons et compare."
    events = {e["key"]: e for e in second.planned_events}
    assert events["diagnosis"]["kind"] == "solve"
    assert events["diagnosis"]["misconception"] == CODE
    exchange = events["discrimination"]
    assert (exchange["kind"], exchange["outcome"]) == ("assisted", "failure")
    assert exchange["misconception"] == CODE
    assert exchange["payload"]["palier"] == 2
    assert classifier.schemas_called() == [
        "DiagnosticOutput",
        "AnswerAssessmentOutput",
        "InterventionOutput",
    ]
    assert not await graph.is_awaiting_answer(sid)


async def test_refuted_hypothesis_closes_without_remediation() -> None:
    classifier = ScriptedClassifier(session_script(label=CODE, verdict="refutes"))
    graph, sid = _graph(classifier), str(uuid.uuid4())
    await graph.start(sid, statement="é", production="p", fiches=FICHES)
    turn = await graph.answer(sid, "ah non, je me corrige")

    assert turn.reply == REPLY_REFUTED
    exchange = {e["key"]: e for e in turn.planned_events}["discrimination"]
    assert (exchange["kind"], exchange["outcome"]) == ("assisted", "success")
    assert exchange["misconception"] is None
    assert "InterventionOutput" not in classifier.schemas_called()


async def test_unclear_answer_records_no_evidence() -> None:
    script = session_script(label=CODE, verdict="confirms", verdict_confidence=0.3)
    graph, sid = _graph(ScriptedClassifier(script)), str(uuid.uuid4())
    await graph.start(sid, statement="é", production="p", fiches=FICHES)
    turn = await graph.answer(sid, "je sais pas")

    assert turn.reply == REPLY_UNCLEAR
    assert [e["key"] for e in turn.planned_events] == ["diagnosis"]


async def test_unclassified_closes_immediately_with_open_question() -> None:
    classifier = ScriptedClassifier(session_script(label="unclassified"))
    graph, sid = _graph(classifier), str(uuid.uuid4())
    turn = await graph.start(sid, statement="é", production="p", fiches=FICHES)

    assert not turn.awaiting_answer
    assert turn.reply == REPLY_UNCLASSIFIED
    assert classifier.schemas_called() == ["DiagnosticOutput"]


async def test_sessions_are_isolated_by_thread() -> None:
    graph = _graph(ScriptedClassifier(session_script(label=CODE)))
    a, b = str(uuid.uuid4()), str(uuid.uuid4())
    await graph.start(a, statement="é", production="p", fiches=FICHES)
    await graph.start(b, statement="é", production="p", fiches=FICHES)
    await graph.answer(a, "réponse")
    assert not await graph.is_awaiting_answer(a)
    assert await graph.is_awaiting_answer(b)


async def _answer_dispute(classifier: ScriptedClassifier, answer: str) -> object:
    return await _graph(classifier).start(
        str(uuid.uuid4()),
        statement="énoncé contesté",
        production="production contestée",
        fiches=[FICHES[0]],
        mode="answer_dispute",
        follow_up_answer=answer,
    )


async def test_dispute_answer_is_assessed_without_rediagnosis() -> None:
    """Réponse juste à la question d'une contestation : réfutée, succès assisté,
    jamais un `solve/failure` (pas de Diagnostic, pas de nouvelle production)."""
    classifier = ScriptedClassifier(session_script(label=CODE, verdict="refutes"))
    turn = await _answer_dispute(classifier, "je multiplie par la dérivée de 2x")

    assert isinstance(turn, SessionTurn)
    assert not turn.awaiting_answer and turn.reply == REPLY_REFUTED
    [exchange] = turn.planned_events
    assert exchange["key"] == "discrimination"
    assert (exchange["kind"], exchange["outcome"]) == ("assisted", "success")
    assert exchange["misconception"] is None
    assert exchange["payload"]["question"] == f"Question discriminante {CODE}"
    assert exchange["payload"]["answer"] == "je multiplie par la dérivée de 2x"
    assert classifier.schemas_called() == ["AnswerAssessmentOutput"]


async def test_dispute_answer_confirming_the_fiche_remediates() -> None:
    classifier = ScriptedClassifier(session_script(label=CODE))
    turn = await _answer_dispute(classifier, "la même règle")

    assert isinstance(turn, SessionTurn)
    [exchange] = turn.planned_events
    assert (exchange["kind"], exchange["outcome"]) == ("assisted", "failure")
    assert exchange["misconception"] == CODE
    assert "DiagnosticOutput" not in classifier.schemas_called()


async def test_unclear_dispute_answer_records_nothing() -> None:
    script = session_script(label=CODE, verdict_confidence=0.3)
    turn = await _answer_dispute(ScriptedClassifier(script), "je sais pas")
    assert isinstance(turn, SessionTurn)
    assert turn.reply == REPLY_UNCLEAR and turn.planned_events == []


async def test_dispute_answer_needs_one_fiche_and_an_answer() -> None:
    graph = _graph(ScriptedClassifier(session_script(label=CODE)))
    with pytest.raises(ValueError):
        await graph.start(
            "s",
            statement="é",
            production="p",
            fiches=FICHES,
            mode="answer_dispute",
            follow_up_answer="réponse",
        )
    with pytest.raises(ValueError):
        await graph.start(
            "s",
            statement="é",
            production="p",
            fiches=[FICHES[0]],
            mode="answer_dispute",
            follow_up_answer="  ",
        )
