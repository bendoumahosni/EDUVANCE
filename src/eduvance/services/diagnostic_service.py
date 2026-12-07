"""Service Diagnostic : catalogue en base → graphe → événement au journal.

Le Diagnostic n'écrit jamais dans `mastery` : il inscrit un événement, et c'est
le Knowledge Engine qui met la projection à jour.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from pydantic import JsonValue

from eduvance.agents.diagnostic.graph import DiagnosticAgent
from eduvance.agents.diagnostic.prompts import PROMPT_VERSION
from eduvance.db.pool import DictPool
from eduvance.db.repositories.events import EventRepository
from eduvance.db.repositories.misconceptions import MisconceptionRepository
from eduvance.services.knowledge_engine import EventConflictError, KnowledgeEngine
from eduvance.twin.models import Event, EvidenceKind, NewEvent, Outcome

logger = logging.getLogger(__name__)


class EmptyCatalogueError(Exception):
    """Aucune fiche active : le Diagnostic n'a pas de vocabulaire de sortie."""


@dataclass(frozen=True, slots=True)
class Submission:
    """Production incorrecte soumise à un exercice connu.

    `event_id` sert de clé d'idempotence : resoumettre ne rappelle pas le modèle.
    """

    event_id: UUID
    student_id: UUID
    notion_id: str
    occurred_at: datetime
    statement: str
    production: str


class DiagnosticService:
    def __init__(
        self,
        pool: DictPool,
        agent: DiagnosticAgent,
        engine: KnowledgeEngine,
        model_name: str,
    ) -> None:
        self._pool = pool
        self._agent = agent
        self._engine = engine
        self._source = f"diagnostic/{PROMPT_VERSION}/{model_name}"

    async def diagnose(self, submission: Submission) -> tuple[Event, bool]:
        """Diagnostique la production et inscrit l'événement au journal.

        Renvoie l'événement et `created` (False si déjà diagnostiquée).
        """
        async with self._pool.connection() as conn:
            existing = await EventRepository(conn).get(submission.event_id)
            fiches = await MisconceptionRepository(conn).list_active()
        if existing is not None:
            return self._replayed(existing, submission), False
        if not fiches:
            raise EmptyCatalogueError

        # Seuls l'énoncé et la production partent vers le modèle.
        diagnosis = await self._agent.run(
            statement=submission.statement,
            production=submission.production,
            fiches=fiches,
        )
        payload: dict[str, JsonValue] = {
            "statement": submission.statement,
            "production": submission.production,
            # Hypothèse classée, pas encore confirmée par la question
            # discriminante (itération 3).
            "status": "hypothesis",
            "catalogue": [f.code for f in fiches],
            "diagnosis": diagnosis.to_payload(),
        }
        event, created = await self._engine.record_event(
            NewEvent(
                id=submission.event_id,
                student_id=submission.student_id,
                occurred_at=submission.occurred_at,
                kind=EvidenceKind.SOLVE,
                outcome=Outcome.FAILURE,
                notion_id=submission.notion_id,
                misconception=diagnosis.misconception,
                payload=payload,
                source=self._source,
            )
        )
        logger.info(
            "Diagnostic %s : %s (confiance %.2f%s)",
            event.id,
            diagnosis.label,
            diagnosis.confidence,
            ", abstention" if diagnosis.abstained else "",
        )
        return event, created

    @staticmethod
    def _replayed(existing: Event, submission: Submission) -> Event:
        same = (
            existing.student_id == submission.student_id
            and existing.notion_id == submission.notion_id
            and existing.payload.get("statement") == submission.statement
            and existing.payload.get("production") == submission.production
            and "diagnosis" in existing.payload
        )
        if not same:
            raise EventConflictError(str(submission.event_id))
        return existing
