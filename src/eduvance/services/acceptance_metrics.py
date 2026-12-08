"""Critères d'acceptation suivis en continu (cahier §15) : AC-4, AC-5, AC-6,
AC-12, AC-13.

Source de vérité : le journal et la table `sessions`, recalculés à chaque
lecture, donc à jour dès la séance suivante. Les scores Langfuse en sont
l'affichage, pas la référence.

AC-4 est rendu **par fiche** et jamais en moyenne globale (cahier §6.2) :
chaque fiche active apparaît, même sans donnée, pour qu'une fiche jamais
mise à l'épreuve se voie aussi.
"""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from eduvance.db.pool import DictPool
from eduvance.db.repositories.acceptance import (
    AcceptanceRepository,
    DiscriminationCount,
    DisputeCount,
)
from eduvance.db.repositories.misconceptions import MisconceptionRepository

Status = Literal["ok", "failing", "insufficient_data"]


@dataclass(frozen=True, slots=True)
class AcceptanceThresholds:
    max_false_positive_rate: float  # AC-4
    max_dispute_rate: float  # AC-6 : alerte au-delà
    min_unclassified_rate: float  # AC-5
    max_unclassified_rate: float
    target_cost_eur: float  # AC-12
    hard_cap_eur: float
    first_reply_p90_ms: int  # AC-13
    min_sample: int


class FicheFalsePositives(BaseModel):
    misconception: str
    confirmed: int
    refuted: int
    false_positive_rate: float | None
    status: Status


class Ac4(BaseModel):
    threshold: float
    status: Status
    fiches: list[FicheFalsePositives]


class FicheDisputes(BaseModel):
    misconception: str
    attributed: int
    disputed: int
    dispute_rate: float | None
    status: Status


class Ac6(BaseModel):
    """Taux de contestation par fiche : indicateur de qualité du diagnostic
    (cahier §4.2), « failing » vaut alerte."""

    threshold: float
    status: Status
    fiches: list[FicheDisputes]


class Ac5(BaseModel):
    diagnoses: int
    unclassified: int
    unclassified_rate: float | None
    range: tuple[float, float]
    status: Status


class Ac12(BaseModel):
    sessions: int
    mean_eur: float
    p90_eur: float
    max_eur: float
    target_eur: float
    hard_cap_eur: float
    over_target: int
    over_cap: int
    budget_exhausted: int
    status: Status


class Ac13(BaseModel):
    sessions: int
    p90_ms: float | None
    threshold_ms: int
    status: Status


class AcceptanceReport(BaseModel):
    since: datetime | None
    ac4: Ac4
    ac5: Ac5
    ac12: Ac12
    ac13: Ac13
    ac6: Ac6


def _overall(statuses: list[Status]) -> Status:
    if "failing" in statuses:
        return "failing"
    if statuses and all(s == "ok" for s in statuses):
        return "ok"
    return "insufficient_data"


class AcceptanceMetrics:
    def __init__(self, pool: DictPool, thresholds: AcceptanceThresholds) -> None:
        self._pool = pool
        self._t = thresholds

    async def report(self, since: datetime | None = None) -> AcceptanceReport:
        async with self._pool.connection() as conn:
            repo = AcceptanceRepository(conn)
            discriminations = await repo.discriminations(since)
            diagnoses = await repo.diagnoses(since)
            costs = await repo.session_costs(
                since, target_eur=self._t.target_cost_eur, cap_eur=self._t.hard_cap_eur
            )
            latency = await repo.first_reply_latency(since)
            disputes = await repo.disputes(since)
            active = [f.code for f in await MisconceptionRepository(conn).list_active()]
        return AcceptanceReport(
            since=since,
            ac4=self._ac4(active, {d.misconception: d for d in discriminations}),
            ac6=self._ac6(active, {d.misconception: d for d in disputes}),
            ac5=self._ac5(diagnoses.total, diagnoses.unclassified),
            ac12=Ac12(
                sessions=costs.sessions,
                mean_eur=costs.mean_eur,
                p90_eur=costs.p90_eur,
                max_eur=costs.max_eur,
                target_eur=self._t.target_cost_eur,
                hard_cap_eur=self._t.hard_cap_eur,
                over_target=costs.over_target,
                over_cap=costs.over_cap,
                budget_exhausted=costs.budget_exhausted,
                status=self._ac12_status(
                    costs.sessions, costs.mean_eur, costs.over_cap
                ),
            ),
            ac13=Ac13(
                sessions=latency.sessions,
                p90_ms=latency.p90_ms,
                threshold_ms=self._t.first_reply_p90_ms,
                status=self._ac13_status(latency.sessions, latency.p90_ms),
            ),
        )

    def _ac4(self, active: list[str], counts: dict[str, DiscriminationCount]) -> Ac4:
        fiches: list[FicheFalsePositives] = []
        # Fiches actives d'abord, puis celles qui ont quitté le catalogue mais
        # restent au journal.
        for code in [*active, *sorted(set(counts) - set(active))]:
            count = counts.get(code, DiscriminationCount(code, 0, 0))
            confirmed, refuted = count.confirmed, count.refuted
            total = confirmed + refuted
            rate = refuted / total if total else None
            if total < self._t.min_sample or rate is None:
                status: Status = "insufficient_data"
            elif rate <= self._t.max_false_positive_rate:
                status = "ok"
            else:
                status = "failing"
            fiches.append(
                FicheFalsePositives(
                    misconception=code,
                    confirmed=confirmed,
                    refuted=refuted,
                    false_positive_rate=rate,
                    status=status,
                )
            )
        return Ac4(
            threshold=self._t.max_false_positive_rate,
            status=_overall([f.status for f in fiches]),
            fiches=fiches,
        )

    def _ac6(self, active: list[str], counts: dict[str, DisputeCount]) -> Ac6:
        fiches: list[FicheDisputes] = []
        for code in [*active, *sorted(set(counts) - set(active))]:
            count = counts.get(code, DisputeCount(code, 0, 0))
            rate = count.disputed / count.attributed if count.attributed else None
            if count.attributed < self._t.min_sample or rate is None:
                status: Status = "insufficient_data"
            elif rate <= self._t.max_dispute_rate:
                status = "ok"
            else:
                status = "failing"
            fiches.append(
                FicheDisputes(
                    misconception=code,
                    attributed=count.attributed,
                    disputed=count.disputed,
                    dispute_rate=rate,
                    status=status,
                )
            )
        return Ac6(
            threshold=self._t.max_dispute_rate,
            status=_overall([f.status for f in fiches]),
            fiches=fiches,
        )

    def _ac5(self, total: int, unclassified: int) -> Ac5:
        rate = unclassified / total if total else None
        low, high = self._t.min_unclassified_rate, self._t.max_unclassified_rate
        if total < self._t.min_sample or rate is None:
            status: Status = "insufficient_data"
        elif low <= rate <= high:
            status = "ok"
        else:
            status = "failing"
        return Ac5(
            diagnoses=total,
            unclassified=unclassified,
            unclassified_rate=rate,
            range=(low, high),
            status=status,
        )

    def _ac12_status(self, sessions: int, mean_eur: float, over_cap: int) -> Status:
        # Un dépassement du plafond dur est un échec dès la première séance.
        if over_cap:
            return "failing"
        if sessions < self._t.min_sample:
            return "insufficient_data"
        return "ok" if mean_eur <= self._t.target_cost_eur else "failing"

    def _ac13_status(self, sessions: int, p90_ms: float | None) -> Status:
        if sessions < self._t.min_sample or p90_ms is None:
            return "insufficient_data"
        return "ok" if p90_ms <= self._t.first_reply_p90_ms else "failing"
