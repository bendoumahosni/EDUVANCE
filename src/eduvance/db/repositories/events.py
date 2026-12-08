"""Accès au journal `events`.

Ce dépôt n'offre que l'insertion et la lecture : il n'existe aucune méthode
de modification ou de suppression, et la base les refuse de toute façon
(trigger `events_append_only`).
"""

from typing import cast
from uuid import UUID

from psycopg.rows import DictRow
from psycopg.types.json import Jsonb
from pydantic import JsonValue

from eduvance.db.pool import DictConnection
from eduvance.twin.models import Event, EvidenceKind, NewEvent, Outcome

_COLUMNS = (
    "id, seq, recorded_at, student_id, occurred_at, kind, outcome,"
    " notion_id, misconception, payload, source"
)


def _to_event(row: DictRow) -> Event:
    outcome = row["outcome"]
    return Event(
        id=row["id"],
        seq=row["seq"],
        recorded_at=row["recorded_at"],
        student_id=row["student_id"],
        occurred_at=row["occurred_at"],
        kind=EvidenceKind(row["kind"]),
        outcome=Outcome(outcome) if outcome is not None else None,
        notion_id=row["notion_id"],
        misconception=row["misconception"],
        payload=cast(dict[str, JsonValue], row["payload"]),
        source=row["source"],
    )


class EventRepository:
    def __init__(self, conn: DictConnection) -> None:
        self._conn = conn

    async def insert(self, event: NewEvent) -> Event | None:
        """Inscrit l'événement. Renvoie None si son identifiant existe déjà."""
        cur = await self._conn.execute(
            "INSERT INTO events (id, student_id, occurred_at, kind, outcome,"
            " notion_id, misconception, payload, source)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
            f" ON CONFLICT (id) DO NOTHING RETURNING {_COLUMNS}",
            (
                event.id,
                event.student_id,
                event.occurred_at,
                event.kind.value,
                event.outcome.value if event.outcome else None,
                event.notion_id,
                event.misconception,
                Jsonb(event.payload),
                event.source,
            ),
        )
        row = await cur.fetchone()
        return _to_event(row) if row else None

    async def get(self, event_id: UUID) -> Event | None:
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM events WHERE id = %s", (event_id,)
        )
        row = await cur.fetchone()
        return _to_event(row) if row else None

    async def list_for_student(
        self, student_id: UUID, notion_id: str | None = None
    ) -> list[Event]:
        """Événements d'un élève (ou d'une notion), dans l'ordre du rejeu."""
        if notion_id is None:
            cur = await self._conn.execute(
                f"SELECT {_COLUMNS} FROM events WHERE student_id = %s"
                " ORDER BY occurred_at, seq",
                (student_id,),
            )
        else:
            cur = await self._conn.execute(
                f"SELECT {_COLUMNS} FROM events"
                " WHERE student_id = %s AND notion_id = %s"
                " ORDER BY occurred_at, seq",
                (student_id, notion_id),
            )
        return [_to_event(row) for row in await cur.fetchall()]

    async def learning_history(
        self, student_id: UUID, notion_id: str
    ) -> tuple[list[str], list[str]]:
        """Ce que le mode « Apprends-moi » a déjà tenté pour cet élève sur cette
        notion : sections du cours expliquées et exercices proposés. Lu dans le
        journal seul, donc rejouable."""
        cur = await self._conn.execute(
            """
            SELECT payload->'explained_sections' AS sections,
                   payload->>'exercise_id' AS exercise_id
            FROM events
            WHERE student_id = %s AND notion_id = %s
              AND payload->>'mode' = 'learn_notion'
            ORDER BY occurred_at, seq
            """,
            (student_id, notion_id),
        )
        sections: list[str] = []
        exercises: list[str] = []
        for row in await cur.fetchall():
            for ref in row["sections"] or []:
                if ref not in sections:
                    sections.append(str(ref))
            if row["exercise_id"] and row["exercise_id"] not in exercises:
                exercises.append(row["exercise_id"])
        return sections, exercises
