"""Graphe de séance complet, avec un checkpointer en mémoire et un modèle factice."""

import uuid

from langgraph.checkpoint.memory import InMemorySaver

from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.session.graph import (
    REPLY_REFUTED,
    REPLY_UNCLASSIFIED,
    REPLY_UNCLEAR,
    SessionGraph,
)
from eduvance.agents.tutor.agent import TutorAgent, TutorLimits
from tests.factories import ScriptedClassifier, make_fiche, session_script

CODE = "TST-301"
FICHES = [make_fiche(CODE), make_fiche("TST-302")]


def _graph(classifier: ScriptedClassifier) -> SessionGraph:
    return SessionGraph(
        DiagnosticAgent(classifier, DiagnosticLimits(5, 0.5)),
        TutorAgent(classifier, TutorLimits(timeout_seconds=5, verdict_threshold=0.6)),
        InMemorySaver(),
        "fake-model",
    )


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
