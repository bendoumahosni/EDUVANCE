"""Knowledge Engine : seul composant autorisé à écrire dans `mastery`.

Deux opérations, un seul chemin de calcul (`twin.projection.project`) :

- `record_event` inscrit un événement puis recalcule la ligne de la notion
  concernée **à partir du journal**, jamais par mise à jour incrémentale ;
- `rebuild_student` efface la projection d'un élève et la recalcule
  depuis le journal seul.

Les deux prennent le même verrou consultatif par élève : un recalcul ne peut
pas s'entrelacer avec l'inscription d'un événement.
"""

import logging
from uuid import UUID

from eduvance.db.pool import DictConnection, DictPool
from eduvance.db.repositories.events import EventRepository
from eduvance.db.repositories.mastery import MasteryRepository
from eduvance.twin.models import Event, MasteryState, NewEvent
from eduvance.twin.projection import project

logger = logging.getLogger(__name__)


class EventConflictError(Exception):
    """Un événement de même identifiant existe avec un contenu différent."""


async def _lock_student(conn: DictConnection, student_id: UUID) -> None:
    await conn.execute(
        "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
        (f"twin:{student_id}",),
    )


class KnowledgeEngine:
    def __init__(self, pool: DictPool) -> None:
        self._pool = pool

    async def record_event(self, new_event: NewEvent) -> tuple[Event, bool]:
        """Inscrit un événement et met la projection à jour.

        Idempotent : resoumettre un événement identique renvoie l'original
        avec `created=False`. Un même identifiant avec un contenu différent
        lève `EventConflictError`.
        """
        async with self._pool.connection() as conn, conn.transaction():
            await _lock_student(conn, new_event.student_id)
            events = EventRepository(conn)

            inserted = await events.insert(new_event)
            if inserted is None:
                existing = await events.get(new_event.id)
                if existing is None or not existing.same_content(new_event):
                    raise EventConflictError(str(new_event.id))
                return existing, False

            history = await events.list_for_student(
                new_event.student_id, new_event.notion_id
            )
            for state in project(history):
                await MasteryRepository(conn).upsert_projection(state)

        logger.info(
            "Événement %s inscrit (%s, notion %s)",
            inserted.id,
            inserted.kind.value,
            inserted.notion_id,
        )
        return inserted, True

    async def rebuild_student(self, student_id: UUID) -> list[MasteryState]:
        """Efface la projection de l'élève et la recalcule depuis le journal."""
        async with self._pool.connection() as conn, conn.transaction():
            await _lock_student(conn, student_id)
            mastery = MasteryRepository(conn)
            await mastery.delete_projection(student_id)
            states = project(await EventRepository(conn).list_for_student(student_id))
            for state in states:
                await mastery.upsert_projection(state)

        logger.info(
            "Projection recalculée depuis le journal : %d notion(s)", len(states)
        )
        return states
