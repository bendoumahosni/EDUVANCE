"""Coût par séance et plafond dur (AC-12, cahier §11.6).

Le plafond n'est jamais franchi, même d'un appel : chaque appel réserve son
coût dans le pire cas avant d'avoir lieu. Au-delà, la séance se termine
proprement, par une synthèse que le code construit, sans montrer le coût.
"""

import asyncio
import uuid

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from eduvance.agents.session.graph import REPLY_SESSION_END
from eduvance.api.schemas import SessionTurnOut
from eduvance.config import Settings
from eduvance.main import build_budget_policy
from eduvance.observability.budget import (
    BudgetExceededError,
    BudgetPolicy,
    ModelPrice,
    PriceTable,
    TurnBudget,
    UnknownModelPriceError,
    charge,
    current_budget,
    metered,
    parse_prices,
)
from tests.factories import (
    MeteredClassifier,
    build_session_graph,
    make_fiche,
    session_script,
)

CODE = "TST-950"
FICHES = [make_fiche(CODE)]
# Tarif lisible : 1 $ / Mtok en entrée, 10 $ / Mtok en sortie, 1 € = 1 $.
PRICES = PriceTable({"fake-model": ModelPrice(1.0, 10.0)}, eur_per_usd=1.0)
CALL_EUR = (1000 * 1.0 + 200 * 10.0) / 1_000_000  # tokens fixes du double
CAP_EUR = 0.15


def _budget(limit: float = 1.0, spent: float = 0.0) -> TurnBudget:
    return TurnBudget(PRICES, limit_eur=limit, spent_before_eur=spent)


def test_cost_is_computed_from_tokens_and_converted() -> None:
    table = PriceTable(parse_prices({"m": [0.10, 0.50]}), eur_per_usd=0.86)
    assert table.cost_eur("m", 1_000_000, 1_000_000) == pytest.approx(0.6 * 0.86)
    with pytest.raises(UnknownModelPriceError):
        table.cost_eur("autre", 1, 1)


def test_reserve_refuses_a_call_that_could_cross_the_cap() -> None:
    # Pire cas : 3 000 caractères = 1 000 tokens d'entrée, 1 000 de sortie.
    with pytest.raises(BudgetExceededError):
        _budget(limit=0.010).reserve("fake-model", 3000, 1000)
    assert _budget(limit=0.012).reserve("fake-model", 3000, 1000) == pytest.approx(
        0.011
    )


def test_parallel_reservations_share_the_remaining_budget() -> None:
    budget = _budget(limit=0.015)
    first = budget.reserve("fake-model", 3000, 1000)  # 0,011 €
    with pytest.raises(BudgetExceededError):
        budget.reserve("fake-model", 3000, 1000)  # 0,022 € > 0,015 €
    budget.record("fake-model", 1000, 200, first)
    assert budget.usage().calls == 1
    assert budget.cost_eur == pytest.approx(CALL_EUR)
    # La réserve libérée, un second appel tient de nouveau dans le budget.
    budget.release(budget.reserve("fake-model", 30, 100))


def test_a_failed_call_is_counted_at_its_worst_case() -> None:
    budget = _budget()
    reserved = budget.reserve("fake-model", 3000, 1000)
    budget.forfeit(reserved)
    assert budget.cost_eur == pytest.approx(reserved)
    assert budget.calls == 1


def test_previous_turns_count_against_the_cap() -> None:
    assert _budget(limit=CAP_EUR, spent=CAP_EUR).exhausted
    with pytest.raises(BudgetExceededError):
        _budget(limit=CAP_EUR, spent=CAP_EUR - 0.005).reserve("fake-model", 30, 1000)


async def test_charge_counts_calls_made_in_child_tasks() -> None:
    async def model_call() -> tuple[str, tuple[int, int] | None]:
        return "ok", (1000, 200)

    async def unknown_usage() -> tuple[str, tuple[int, int] | None]:
        return "ok", None

    async def failing() -> tuple[str, tuple[int, int] | None]:
        raise TimeoutError

    budget = _budget()
    with metered(budget):
        results = await asyncio.gather(
            charge("fake-model", 30, 100, model_call),
            asyncio.wait_for(charge("fake-model", 30, 100, unknown_usage), 5),
            charge("fake-model", 30, 100, failing),
            return_exceptions=True,
        )
    assert results[:2] == ["ok", "ok"]
    assert isinstance(results[2], TimeoutError)
    worst = PRICES.cost_eur("fake-model", 10, 100)
    assert budget.calls == 3
    assert budget.cost_eur == pytest.approx(CALL_EUR + 2 * worst)
    assert budget._reserved == []
    assert current_budget() is None


async def test_charge_outside_a_session_is_not_counted() -> None:
    async def model_call() -> tuple[str, tuple[int, int] | None]:
        return "ok", (1000, 200)

    assert await charge("modèle-sans-tarif", 30, 100, model_call) == "ok"


def _graph(classifier: MeteredClassifier, cap: float = CAP_EUR):  # type: ignore[no-untyped-def]
    return build_session_graph(
        classifier, InMemorySaver(), budget=BudgetPolicy(PRICES, hard_cap_eur=cap)
    )


async def _start(graph, session_id: str):  # type: ignore[no-untyped-def]
    return await graph.start(
        session_id, statement="Dériver f(x)=x^2", production="f'(x)=x", fiches=FICHES
    )


async def test_session_turns_report_their_cost_and_latency() -> None:
    classifier = MeteredClassifier(session_script(label=CODE))
    graph, session_id = _graph(classifier), str(uuid.uuid4())

    started = await _start(graph, session_id)
    assert started.awaiting_answer and not started.budget_exhausted
    assert started.usage.calls == len(classifier.calls) > 0
    assert started.usage.cost_eur == pytest.approx(started.usage.calls * CALL_EUR)
    assert started.latency_ms >= 0

    calls_before = len(classifier.calls)
    answered = await graph.answer(session_id, "2x", spent_eur=started.usage.cost_eur)
    assert answered.usage.calls == len(classifier.calls) - calls_before > 0
    assert answered.usage.input_tokens == answered.usage.calls * 1000


async def test_cap_reached_mid_session_ends_it_with_a_synthesis() -> None:
    classifier = MeteredClassifier(session_script(label=CODE))
    graph, session_id = _graph(classifier), str(uuid.uuid4())
    await _start(graph, session_id)
    calls_before = len(classifier.calls)

    # Il reste 0,005 € : la réserve du prochain appel (≈ 0,01 €) ne tient pas.
    turn = await graph.answer(session_id, "2x", spent_eur=CAP_EUR - 0.005)

    assert turn.budget_exhausted and not turn.awaiting_answer
    assert len(classifier.calls) == calls_before  # aucun appel n'est parti
    assert turn.planned_events == []
    assert turn.reply.startswith(REPLY_SESSION_END)
    assert FICHES[0].title in turn.reply
    # Le coût n'est jamais montré à l'élève.
    for word in ("€", "coût", "budget", "plafond", "token"):
        assert word not in turn.reply.lower()


async def test_spent_session_makes_no_model_call() -> None:
    classifier = MeteredClassifier(session_script(label=CODE))
    graph, session_id = _graph(classifier), str(uuid.uuid4())
    await _start(graph, session_id)
    calls_before = len(classifier.calls)

    turn = await graph.answer(session_id, "2x", spent_eur=CAP_EUR)
    assert turn.budget_exhausted and turn.usage.calls == 0
    assert len(classifier.calls) == calls_before


async def test_cap_too_low_for_the_first_call_closes_the_session_cleanly() -> None:
    classifier = MeteredClassifier(session_script(label=CODE))
    turn = await _start(_graph(classifier, cap=0.001), str(uuid.uuid4()))
    assert turn.budget_exhausted and not turn.awaiting_answer
    assert classifier.calls == []
    assert turn.reply.startswith(REPLY_SESSION_END)


def test_student_facing_schema_never_carries_cost() -> None:
    fields = set(SessionTurnOut.model_fields)
    assert fields == {
        "session_id",
        "status",
        "message",
        "review",
        "exercise",
        "citations",
    }
    assert not any("cost" in f or "token" in f for f in fields)


def test_startup_is_refused_for_a_model_without_price() -> None:
    settings = Settings()  # type: ignore[call-arg]  # valeurs de tests/conftest.py
    policy = build_budget_policy(settings)  # tarifs par défaut : complets
    assert policy.hard_cap_eur == settings.session_hard_cap_eur == CAP_EUR
    unpriced = settings.model_copy(update={"model_prices_usd": {}})
    with pytest.raises(UnknownModelPriceError):
        build_budget_policy(unpriced)
