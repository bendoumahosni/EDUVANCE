"""Accès à la projection `mastery`.

Lecture libre ; les méthodes d'écriture ne doivent être appelées que par le
Knowledge Engine (invariant 3, vérifié par `tests/unit/test_mastery_writers.py`).
"""

from uuid import UUID

from psycopg.rows import DictRow

from eduvance.db.pool import DictConnection
from eduvance.twin.models import MasteryState

_COLUMNS = (
    "student_id, notion_id, estimate, confidence, autonomous_success,"
    " autonomous_failure, assisted_count, dispute_count, event_count, last_event_at"
)


def _to_state(row: DictRow) -> MasteryState:
    return MasteryState(**row)


class MasteryRepository:
    def __init__(self, conn: DictConnection) -> None:
        self._conn = conn

    async def list_for_student(self, student_id: UUID) -> list[MasteryState]:
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM mastery WHERE student_id = %s ORDER BY notion_id",
            (student_id,),
        )
        return [_to_state(row) for row in await cur.fetchall()]

    # --- Écriture : réservée au Knowledge Engine ---

    async def upsert_projection(self, state: MasteryState) -> None:
        await self._conn.execute(
            f"INSERT INTO mastery ({_COLUMNS})"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (student_id, notion_id) DO UPDATE SET"
            " estimate = EXCLUDED.estimate,"
            " confidence = EXCLUDED.confidence,"
            " autonomous_success = EXCLUDED.autonomous_success,"
            " autonomous_failure = EXCLUDED.autonomous_failure,"
            " assisted_count = EXCLUDED.assisted_count,"
            " dispute_count = EXCLUDED.dispute_count,"
            " event_count = EXCLUDED.event_count,"
            " last_event_at = EXCLUDED.last_event_at",
            (
                state.student_id,
                state.notion_id,
                state.estimate,
                state.confidence,
                state.autonomous_success,
                state.autonomous_failure,
                state.assisted_count,
                state.dispute_count,
                state.event_count,
                state.last_event_at,
            ),
        )

    async def delete_projection(self, student_id: UUID) -> None:
        await self._conn.execute(
            "DELETE FROM mastery WHERE student_id = %s", (student_id,)
        )
