"""Service de séance : propriété, verrou, graphe, journal.

Le graphe ne voit jamais l'identifiant de l'élève : ce service le garde dans
la table `sessions` et l'ajoute seulement au moment d'inscrire les événements.
"""

import logging
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from uuid import UUID

from eduvance.agents.session.graph import ProgressCallback, SessionGraph, SessionTurn
from eduvance.agents.session.routing import Mode
from eduvance.agents.session.state import PlannedEvent
from eduvance.db.pool import DictPool
from eduvance.db.repositories.events import EventRepository
from eduvance.db.repositories.misconceptions import MisconceptionRepository
from eduvance.db.repositories.sessions import SessionRecord, SessionRepository
from eduvance.services.diagnostic_service import EmptyCatalogueError
from eduvance.services.knowledge_engine import KnowledgeEngine
from eduvance.services.twin_service import load_follow_up
from eduvance.twin.models import EvidenceKind, NewEvent, Outcome

logger = logging.getLogger(__name__)


class SessionNotFoundError(Exception):
    """Séance inconnue, ou appartenant à un autre élève."""


class SessionConflictError(Exception):
    """Séance déjà existante, close, ou réponse simultanée en cours."""


class LearningUnavailableError(Exception):
    """Mode « Apprends-moi » non configuré (corpus non indexé, pas de modèle)."""


@dataclass(frozen=True, slots=True)
class SessionStart:
    session_id: UUID
    student_id: UUID
    notion_id: str
    statement: str
    production: str  # en mode 2 : le contenu importé ; answer_dispute : la réponse
    mode: Mode = "explain_my_error"
    # answer_dispute : la contestation dont on répond à la question
    # supplémentaire. Séance, notion, énoncé et production en sont dérivés.
    dispute_id: UUID | None = None


class SessionService:
    def __init__(
        self, pool: DictPool, graph: SessionGraph, engine: KnowledgeEngine
    ) -> None:
        self._pool = pool
        self._graph = graph
        self._engine = engine

    async def start(
        self, request: SessionStart, *, progress: ProgressCallback | None = None
    ) -> SessionTurn:
        if request.mode == "answer_dispute":
            return await self._answer_dispute(request, progress)
        async with self._pool.connection() as conn:
            if await SessionRepository(conn).get(request.session_id) is not None:
                raise SessionConflictError(str(request.session_id))
            fiches = await MisconceptionRepository(conn).list_active()
            tried: list[str] = []
            seen: list[str] = []
            if request.mode == "learn_notion":
                if not self._graph.supports_learning:
                    raise LearningUnavailableError
                tried, seen = await EventRepository(conn).learning_history(
                    request.student_id, request.notion_id
                )
        if not fiches:
            raise EmptyCatalogueError

        turn = await self._graph.start(
            str(request.session_id),
            statement=request.statement,
            production=request.production,
            fiches=fiches,
            mode=request.mode,
            notion_id=request.notion_id,
            tried_sections=tried,
            seen_exercises=seen,
            progress=progress,
        )
        return await self._open(request, turn)

    async def _answer_dispute(
        self, request: SessionStart, progress: ProgressCallback | None
    ) -> SessionTurn:
        """Réponse à la question supplémentaire d'une contestation.

        Le Tuteur évalue la réponse au regard de la fiche contestée ; l'échange
        s'inscrit en `assisted` (confirmée → échec avec la fiche, réfutée →
        succès sans fiche, indécise → rien), jamais en `solve`. La séance
        est dérivée de la contestation : une seule réponse par contestation.
        """
        if request.dispute_id is None:
            raise ValueError("answer_dispute : dispute_id requis")
        async with self._pool.connection() as conn:
            follow_up = await load_follow_up(
                conn, request.student_id, request.dispute_id
            )
            if await SessionRepository(conn).get(request.session_id) is not None:
                raise SessionConflictError(str(request.session_id))
        turn = await self._graph.start(
            str(request.session_id),
            statement=follow_up.statement,
            production=follow_up.production,
            fiches=[follow_up.fiche],
            mode="answer_dispute",
            follow_up_answer=request.production,
            progress=progress,
        )
        return await self._open(replace(request, notion_id=follow_up.notion_id), turn)

    async def _open(self, request: SessionStart, turn: SessionTurn) -> SessionTurn:
        """Crée la séance en base, note son coût, inscrit ses événements."""
        record = SessionRecord(
            id=request.session_id,
            student_id=request.student_id,
            notion_id=request.notion_id,
            mode=request.mode,
            status="awaiting_answer" if turn.awaiting_answer else "closed",
        )
        async with self._pool.connection() as conn, conn.transaction():
            sessions = SessionRepository(conn)
            if not await sessions.create(record):
                raise SessionConflictError(str(request.session_id))
            await sessions.add_usage(
                request.session_id,
                turn.usage,
                first_reply_ms=turn.latency_ms,
                budget_exhausted=turn.budget_exhausted,
            )
        await self._journal(record, turn.planned_events)
        return turn

    async def answer(
        self,
        session_id: UUID,
        *,
        student_id: UUID | None,
        answer: str,
        progress: ProgressCallback | None = None,
    ) -> SessionTurn:
        """Reprend la séance avec la réponse de l'élève.

        `student_id` à None : appel d'un service autorisé (rôle twin-writer).
        """
        async with self._pool.connection() as conn, conn.transaction():
            sessions = SessionRepository(conn)
            record = await sessions.lock(session_id)
            if record is None:
                if await sessions.get(session_id) is None:
                    raise SessionNotFoundError(str(session_id))
                raise SessionConflictError("Réponse déjà en cours de traitement.")
            if student_id is not None and record.student_id != student_id:
                raise SessionNotFoundError(str(session_id))
            if record.status != "awaiting_answer":
                raise SessionConflictError("Séance close.")

            turn = await self._graph.answer(
                str(session_id),
                answer,
                spent_eur=record.cost_eur,
                progress=progress,
            )
            await sessions.add_usage(
                session_id, turn.usage, budget_exhausted=turn.budget_exhausted
            )
            await sessions.set_status(
                session_id, "awaiting_answer" if turn.awaiting_answer else "closed"
            )
        await self._journal(record, turn.planned_events)
        return turn

    async def owner(self, session_id: UUID) -> UUID | None:
        async with self._pool.connection() as conn:
            record = await SessionRepository(conn).get(session_id)
        return record.student_id if record else None

    async def _journal(
        self, record: SessionRecord, planned: list[PlannedEvent]
    ) -> None:
        """Inscrit les événements planifiés. Idempotent : chaque événement a un
        identifiant dérivé de la séance, et le Knowledge Engine ignore une
        resoumission identique."""
        for event in planned:
            await self._engine.record_event(
                NewEvent(
                    id=uuid.uuid5(record.id, event["key"]),
                    student_id=record.student_id,
                    occurred_at=datetime.fromisoformat(event["occurred_at"]),
                    kind=EvidenceKind(event["kind"]),
                    outcome=Outcome(event["outcome"]),
                    notion_id=record.notion_id,
                    misconception=event["misconception"],
                    payload=event["payload"],
                    source=event["source"],
                )
            )
        if planned:
            logger.info(
                "Séance %s : %d événement(s) au journal", record.id, len(planned)
            )
