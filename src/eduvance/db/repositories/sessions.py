"""Accès à la table `sessions` : qui possède quelle séance, et où elle en est."""

from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from eduvance.db.pool import DictConnection
from eduvance.observability.budget import Usage

SessionStatus = Literal["awaiting_answer", "closed"]


@dataclass(frozen=True, slots=True)
class SessionRecord:
    id: UUID
    student_id: UUID
    notion_id: str
    mode: str
    status: SessionStatus
    # Coût cumulé des tours précédents : comparé au plafond dur.
    cost_eur: float = 0.0


_COLUMNS = "id, student_id, notion_id, mode, status, cost_eur"


def _record(row: dict[str, Any]) -> SessionRecord:
    return SessionRecord(**{**row, "cost_eur": float(row["cost_eur"])})


class SessionRepository:
    def __init__(self, conn: DictConnection) -> None:
        self._conn = conn

    async def create(self, record: SessionRecord) -> bool:
        """Crée la séance ; False si l'identifiant existe déjà."""
        cur = await self._conn.execute(
            "INSERT INTO sessions (id, student_id, notion_id, mode, status)"
            " VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING RETURNING id",
            (
                record.id,
                record.student_id,
                record.notion_id,
                record.mode,
                record.status,
            ),
        )
        return await cur.fetchone() is not None

    async def get(self, session_id: UUID) -> SessionRecord | None:
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM sessions WHERE id = %s",
            (session_id,),
        )
        row = await cur.fetchone()
        return _record(row) if row else None

    async def lock(self, session_id: UUID) -> SessionRecord | None:
        """Verrouille la séance pour la transaction en cours.

        SKIP LOCKED : une seconde réponse simultanée ne trouve pas la ligne et
        échoue proprement, au lieu d'attendre puis de rejouer le graphe.
        """
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM sessions WHERE id = %s FOR UPDATE SKIP LOCKED",
            (session_id,),
        )
        row = await cur.fetchone()
        return _record(row) if row else None

    async def set_status(self, session_id: UUID, status: SessionStatus) -> None:
        await self._conn.execute(
            "UPDATE sessions SET status = %s, updated_at = now() WHERE id = %s",
            (status, session_id),
        )

    async def add_usage(
        self,
        session_id: UUID,
        usage: Usage,
        *,
        first_reply_ms: int | None = None,
        budget_exhausted: bool = False,
    ) -> None:
        """Cumule la consommation d'un tour (coût, appels, tokens)."""
        await self._conn.execute(
            """
            UPDATE sessions SET
                cost_eur = cost_eur + %s,
                model_calls = model_calls + %s,
                input_tokens = input_tokens + %s,
                output_tokens = output_tokens + %s,
                first_reply_ms = COALESCE(first_reply_ms, %s),
                budget_exhausted = budget_exhausted OR %s,
                updated_at = now()
            WHERE id = %s
            """,
            (
                usage.cost_eur,
                usage.calls,
                usage.input_tokens,
                usage.output_tokens,
                first_reply_ms,
                budget_exhausted,
                session_id,
            ),
        )
