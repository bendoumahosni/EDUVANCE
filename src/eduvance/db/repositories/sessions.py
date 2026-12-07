"""Accès à la table `sessions` : qui possède quelle séance, et où elle en est."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from eduvance.db.pool import DictConnection

SessionStatus = Literal["awaiting_answer", "closed"]


@dataclass(frozen=True, slots=True)
class SessionRecord:
    id: UUID
    student_id: UUID
    notion_id: str
    mode: str
    status: SessionStatus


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
            "SELECT id, student_id, notion_id, mode, status FROM sessions"
            " WHERE id = %s",
            (session_id,),
        )
        row = await cur.fetchone()
        return SessionRecord(**row) if row else None

    async def lock(self, session_id: UUID) -> SessionRecord | None:
        """Verrouille la séance pour la transaction en cours.

        SKIP LOCKED : une seconde réponse simultanée ne trouve pas la ligne et
        échoue proprement, au lieu d'attendre puis de rejouer le graphe.
        """
        cur = await self._conn.execute(
            "SELECT id, student_id, notion_id, mode, status FROM sessions"
            " WHERE id = %s FOR UPDATE SKIP LOCKED",
            (session_id,),
        )
        row = await cur.fetchone()
        return SessionRecord(**row) if row else None

    async def set_status(self, session_id: UUID, status: SessionStatus) -> None:
        await self._conn.execute(
            "UPDATE sessions SET status = %s, updated_at = now() WHERE id = %s",
            (status, session_id),
        )
