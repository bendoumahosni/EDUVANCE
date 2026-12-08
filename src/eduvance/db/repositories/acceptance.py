"""Lectures agrégées pour les critères d'acceptation (AC-4, AC-5, AC-12, AC-13).

Tout se recalcule depuis le journal `events` et la table `sessions` : les
scores envoyés à Langfuse n'en sont que l'affichage.
"""

from dataclasses import dataclass
from datetime import datetime

from eduvance.db.pool import DictConnection


@dataclass(frozen=True, slots=True)
class DiscriminationCount:
    misconception: str
    confirmed: int
    refuted: int


@dataclass(frozen=True, slots=True)
class DisputeCount:
    misconception: str
    attributed: int
    disputed: int


@dataclass(frozen=True, slots=True)
class DiagnosisCount:
    total: int
    unclassified: int


@dataclass(frozen=True, slots=True)
class SessionCostStats:
    sessions: int
    mean_eur: float
    p90_eur: float
    max_eur: float
    over_target: int
    over_cap: int
    budget_exhausted: int


@dataclass(frozen=True, slots=True)
class LatencyStats:
    sessions: int
    p90_ms: float | None


class AcceptanceRepository:
    def __init__(self, conn: DictConnection) -> None:
        self._conn = conn

    async def discriminations(
        self, since: datetime | None
    ) -> list[DiscriminationCount]:
        """Issue des questions discriminantes, par fiche classée : une
        hypothèse réfutée est un faux positif du Diagnostic."""
        cur = await self._conn.execute(
            """
            SELECT payload->>'hypothesis' AS misconception,
                   count(*) FILTER (WHERE payload->>'status' = 'confirmed')
                       AS confirmed,
                   count(*) FILTER (WHERE payload->>'status' = 'refuted') AS refuted
            FROM events
            WHERE kind = 'assisted'
              AND payload ? 'hypothesis'
              AND payload->>'status' IN ('confirmed', 'refuted')
              AND (%(since)s::timestamptz IS NULL OR occurred_at >= %(since)s)
            GROUP BY 1
            ORDER BY 1
            """,
            {"since": since},
        )
        return [DiscriminationCount(**row) for row in await cur.fetchall()]

    async def disputes(self, since: datetime | None) -> list[DisputeCount]:
        """Par fiche : diagnostics qui l'attribuent, et contestations de l'élève
        portant sur une preuve qui la cite (AC-6)."""
        cur = await self._conn.execute(
            """
            SELECT misconception,
                   count(*) FILTER (WHERE payload ? 'diagnosis'
                                    AND payload->>'status' = 'hypothesis')
                       AS attributed,
                   count(*) FILTER (WHERE kind = 'dispute') AS disputed
            FROM events
            WHERE misconception IS NOT NULL
              AND (%(since)s::timestamptz IS NULL OR occurred_at >= %(since)s)
            GROUP BY 1
            ORDER BY 1
            """,
            {"since": since},
        )
        return [DisputeCount(**row) for row in await cur.fetchall()]

    async def diagnoses(self, since: datetime | None) -> DiagnosisCount:
        """Diagnostics inscrits ; sans fiche = abstention (`unclassified`)."""
        cur = await self._conn.execute(
            """
            SELECT count(*) AS total,
                   count(*) FILTER (WHERE misconception IS NULL) AS unclassified
            FROM events
            WHERE payload ? 'diagnosis'
              AND payload->>'status' = 'hypothesis'
              AND (%(since)s::timestamptz IS NULL OR occurred_at >= %(since)s)
            """,
            {"since": since},
        )
        row = await cur.fetchone()
        assert row is not None
        return DiagnosisCount(**row)

    async def session_costs(
        self, since: datetime | None, *, target_eur: float, cap_eur: float
    ) -> SessionCostStats:
        cur = await self._conn.execute(
            """
            SELECT count(*) AS sessions,
                   coalesce(avg(cost_eur), 0)::float AS mean_eur,
                   coalesce(percentile_cont(0.9) WITHIN GROUP (ORDER BY cost_eur),
                            0)::float AS p90_eur,
                   coalesce(max(cost_eur), 0)::float AS max_eur,
                   count(*) FILTER (WHERE cost_eur > %(target)s) AS over_target,
                   count(*) FILTER (WHERE cost_eur > %(cap)s) AS over_cap,
                   count(*) FILTER (WHERE budget_exhausted) AS budget_exhausted
            FROM sessions
            WHERE model_calls > 0
              AND (%(since)s::timestamptz IS NULL OR created_at >= %(since)s)
            """,
            {"since": since, "target": target_eur, "cap": cap_eur},
        )
        row = await cur.fetchone()
        assert row is not None
        return SessionCostStats(**row)

    async def first_reply_latency(self, since: datetime | None) -> LatencyStats:
        cur = await self._conn.execute(
            """
            SELECT count(*) AS sessions,
                   (percentile_cont(0.9) WITHIN GROUP (ORDER BY first_reply_ms))
                       ::float AS p90_ms
            FROM sessions
            WHERE first_reply_ms IS NOT NULL
              AND (%(since)s::timestamptz IS NULL OR created_at >= %(since)s)
            """,
            {"since": since},
        )
        row = await cur.fetchone()
        assert row is not None
        return LatencyStats(**row)
