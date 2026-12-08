"""Coût des appels de modèle et plafond dur par séance (AC-12, cahier §11.6).

Le coût est calculé dans l'application, à partir des tokens réellement
consommés, pour pouvoir **refuser** un appel avant qu'il ne dépasse le
plafond : Langfuse calcule aussi le coût, mais après coup.

Plafond dur : avant chaque appel, on réserve son coût dans le pire cas
(entrée estimée + plafond de tokens de sortie). Si la réserve dépasse le
budget restant, l'appel n'a pas lieu. Le plafond n'est donc jamais franchi,
même d'un appel.

Le compteur d'un tour est porté par une variable de contexte : les agents
n'ont rien à transmettre, et un appel hors séance (évaluation, RAG) n'est
pas compté.
"""

import math
from collections.abc import Awaitable, Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

# Estimation prudente pour la réserve : environ 3 caractères par token en
# français mathématique (une estimation basse en caractères surestime le coût).
CHARS_PER_TOKEN = 3


class BudgetExceededError(Exception):
    """Un appel ferait dépasser le plafond de la séance : il n'a pas lieu."""


class UnknownModelPriceError(KeyError):
    """Modèle sans tarif : son coût ne peut être ni borné ni compté."""


@dataclass(frozen=True, slots=True)
class ModelPrice:
    """Tarif en dollars par million de tokens."""

    input_per_mtok: float
    output_per_mtok: float


@dataclass(frozen=True, slots=True)
class PriceTable:
    prices: Mapping[str, ModelPrice]
    eur_per_usd: float

    def price(self, model: str) -> ModelPrice:
        try:
            return self.prices[model]
        except KeyError:
            raise UnknownModelPriceError(model) from None

    def cost_eur(self, model: str, input_tokens: int, output_tokens: int) -> float:
        price = self.price(model)
        usd = (
            input_tokens * price.input_per_mtok + output_tokens * price.output_per_mtok
        ) / 1_000_000
        return usd * self.eur_per_usd


def parse_prices(raw: Mapping[str, Any]) -> dict[str, ModelPrice]:
    """`{"modèle": [entrée, sortie]}` (dollars par million de tokens)."""
    return {
        model: ModelPrice(float(pair[0]), float(pair[1])) for model, pair in raw.items()
    }


@dataclass(frozen=True, slots=True)
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_eur: float = 0.0


@dataclass(slots=True)
class TurnBudget:
    """Compteur d'un tour de séance, borné par ce qui reste du plafond."""

    prices: PriceTable
    limit_eur: float
    spent_before_eur: float = 0.0
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_eur: float = 0.0
    _reserved: list[float] = field(default_factory=list)

    @property
    def spent_eur(self) -> float:
        """Dépense de la séance : tours précédents + ce tour."""
        return self.spent_before_eur + self.cost_eur

    @property
    def exhausted(self) -> bool:
        return self.spent_eur >= self.limit_eur

    def reserve(self, model: str, prompt_chars: int, max_output_tokens: int) -> float:
        """Réserve le coût de l'appel dans le pire cas et le renvoie. Lève
        `BudgetExceededError` si l'appel, au pire, dépasserait le plafond
        (réserves des appels parallèles en cours comprises)."""
        worst = self.prices.cost_eur(
            model, math.ceil(prompt_chars / CHARS_PER_TOKEN), max_output_tokens
        )
        if self.spent_eur + sum(self._reserved) + worst > self.limit_eur:
            raise BudgetExceededError(model)
        self._reserved.append(worst)
        return worst

    def record(
        self, model: str, input_tokens: int, output_tokens: int, reserved: float
    ) -> None:
        """Comptabilise un appel terminé et libère sa réserve."""
        self.release(reserved)
        self.calls += 1
        self.input_tokens += input_tokens
        self.output_tokens += output_tokens
        self.cost_eur += self.prices.cost_eur(model, input_tokens, output_tokens)

    def release(self, reserved: float) -> None:
        """Libère la réserve d'un appel (terminé, ou échoué sans consommation)."""
        if reserved in self._reserved:
            self._reserved.remove(reserved)

    def forfeit(self, reserved: float) -> None:
        """Appel échoué ou sans consommation connue : il a pu être facturé, on
        compte sa réserve (pire cas) comme dépensée."""
        self.release(reserved)
        self.calls += 1
        self.cost_eur += reserved

    def usage(self) -> Usage:
        return Usage(self.calls, self.input_tokens, self.output_tokens, self.cost_eur)


_CURRENT: ContextVar[TurnBudget | None] = ContextVar(
    "eduvance_turn_budget", default=None
)


def current_budget() -> TurnBudget | None:
    return _CURRENT.get()


@contextmanager
def metered(budget: TurnBudget) -> Iterator[TurnBudget]:
    """Compte les appels de modèle faits dans ce contexte (tâches filles comprises)."""
    token = _CURRENT.set(budget)
    try:
        yield budget
    finally:
        _CURRENT.reset(token)


@dataclass(frozen=True, slots=True)
class BudgetPolicy:
    """Tarifs et plafond dur d'une séance (cahier §11.3 : 0,112 € visés,
    0,15 € de plafond dur)."""

    prices: PriceTable
    hard_cap_eur: float

    def turn(self, spent_before_eur: float) -> TurnBudget:
        return TurnBudget(
            prices=self.prices,
            limit_eur=self.hard_cap_eur,
            spent_before_eur=spent_before_eur,
        )


async def charge[T](
    model: str,
    prompt_chars: int,
    max_output_tokens: int,
    call: Callable[[], Awaitable[tuple[T, tuple[int, int] | None]]],
) -> T:
    """Exécute un appel de modèle sous le budget du tour, s'il y en a un.

    `call` renvoie (résultat, (tokens d'entrée, tokens de sortie)) ; une
    consommation inconnue, ou un appel qui échoue, est comptée au pire cas.
    """
    budget = current_budget()
    if budget is None:
        return (await call())[0]
    reserved = budget.reserve(model, prompt_chars, max_output_tokens)
    try:
        result, usage = await call()
    except BaseException:
        budget.forfeit(reserved)
        raise
    if usage is None:
        budget.forfeit(reserved)
    else:
        budget.record(model, usage[0], usage[1], reserved)
    return result
