"""Consultation et contestation du jumeau par l'élève (cahier §4.2).

- Consulter : les preuves d'une notion, avec leurs dates, la production et la
  fiche attribuée — « on conteste un dossier, pas une conversation » (§5).
- Contester : « ce n'est pas ce que j'ai fait » inscrit un événement `dispute`
  qui baisse la confiance sans toucher à l'estimation (projection), garde la
  fiche contestée (AC-6 : taux de contestation par fiche) et renvoie une
  question supplémentaire. Une seule contestation par preuve.
- Répondre à la question supplémentaire : possible quand la preuve contestée
  porte une fiche, son énoncé et la production de l'élève. La réponse est
  évaluée par le Tuteur (séance `answer_dispute`), jamais rediagnostiquée.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from eduvance.catalogue.models import Misconception
from eduvance.db.pool import DictConnection, DictPool
from eduvance.db.repositories.events import EventRepository
from eduvance.db.repositories.misconceptions import MisconceptionRepository
from eduvance.services.knowledge_engine import KnowledgeEngine
from eduvance.twin.models import Event, EvidenceKind, NewEvent

DISPUTE_SOURCE = "student/dispute"
MAX_COMMENT_CHARS = 500
FOLLOW_UP_WITHOUT_FICHE = (
    "Explique-moi, étape par étape, comment tu as procédé : c'est ce qui me "
    "permettra de corriger ce que j'ai retenu."
)


class EvidenceNotFoundError(Exception):
    """Preuve inconnue, ou appartenant à un autre élève."""


class NotDisputableError(Exception):
    """Une contestation ne se conteste pas."""


class DisputeNotFoundError(Exception):
    """Contestation inconnue, ou appartenant à un autre élève."""


class FollowUpUnavailableError(Exception):
    """La preuve contestée ne porte pas de quoi évaluer une réponse (pas de
    fiche, ou ni énoncé ni production)."""


@dataclass(frozen=True, slots=True)
class FollowUp:
    """De quoi évaluer la réponse à la question supplémentaire."""

    dispute_id: UUID
    notion_id: str
    fiche: Misconception
    statement: str
    production: str


def follow_up_session_id(dispute: UUID) -> UUID:
    """Séance dérivée de la contestation : une seule réponse par contestation."""
    return uuid.uuid5(dispute, "follow-up")


def _payload_text(event: Event, *keys: str) -> str:
    for key in keys:
        value = event.payload.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _follow_up(
    dispute: UUID, target: Event, fiches: dict[str, Misconception]
) -> FollowUp | None:
    fiche = fiches.get(target.misconception or "")
    statement = _payload_text(target, "statement")
    # Mode 2 : le contenu importé tient lieu de production.
    production = _payload_text(target, "production", "content")
    if fiche is None or not statement or not production:
        return None
    return FollowUp(dispute, target.notion_id, fiche, statement, production)


async def load_follow_up(
    conn: DictConnection, student_id: UUID, dispute: UUID
) -> FollowUp:
    """Charge la contestation, la preuve contestée et sa fiche.

    Lève DisputeNotFoundError (inconnue ou d'un autre élève) ou
    FollowUpUnavailableError (rien à évaluer).
    """
    events = EventRepository(conn)
    event = await events.get(dispute)
    if (
        event is None
        or event.student_id != student_id
        or event.kind is not EvidenceKind.DISPUTE
    ):
        raise DisputeNotFoundError(str(dispute))
    target = await events.get(UUID(str(event.payload["disputed_event_id"])))
    if target is None or target.student_id != student_id:
        raise DisputeNotFoundError(str(dispute))
    fiches = await MisconceptionRepository(conn).get_many(
        [target.misconception] if target.misconception else []
    )
    follow_up = _follow_up(dispute, target, fiches)
    if follow_up is None:
        raise FollowUpUnavailableError(str(dispute))
    return follow_up


@dataclass(frozen=True, slots=True)
class EvidenceItem:
    event: Event
    fiche_title: str | None
    disputed: bool

    @property
    def disputable(self) -> bool:
        return self.event.kind is not EvidenceKind.DISPUTE and not self.disputed


@dataclass(frozen=True, slots=True)
class DisputeResult:
    event: Event
    created: bool
    follow_up: str
    # La réponse à la question supplémentaire peut être évaluée.
    answerable: bool = False


def dispute_id(event_id: UUID) -> UUID:
    """Identifiant dérivé de la preuve contestée : une seule contestation."""
    return uuid.uuid5(event_id, "dispute")


def _disputed_ids(events: list[Event]) -> set[str]:
    return {
        str(e.payload.get("disputed_event_id"))
        for e in events
        if e.kind is EvidenceKind.DISPUTE
    }


class TwinService:
    def __init__(self, pool: DictPool, engine: KnowledgeEngine) -> None:
        self._pool = pool
        self._engine = engine

    async def evidence(self, student_id: UUID, notion_id: str) -> list[EvidenceItem]:
        async with self._pool.connection() as conn:
            events = await EventRepository(conn).list_for_student(student_id, notion_id)
            codes = sorted({e.misconception for e in events if e.misconception})
            fiches = await MisconceptionRepository(conn).get_many(codes)
        disputed = _disputed_ids(events)
        return [
            EvidenceItem(
                event=e,
                fiche_title=fiches[e.misconception].title
                if e.misconception in fiches
                else None,
                disputed=str(e.id) in disputed,
            )
            for e in events
        ]

    async def dispute(
        self, student_id: UUID, event_id: UUID, comment: str
    ) -> DisputeResult:
        async with self._pool.connection() as conn:
            events = EventRepository(conn)
            target = await events.get(event_id)
            if target is None or target.student_id != student_id:
                raise EvidenceNotFoundError(str(event_id))
            if target.kind is EvidenceKind.DISPUTE:
                raise NotDisputableError(str(event_id))
            fiches = await MisconceptionRepository(conn).get_many(
                [target.misconception] if target.misconception else []
            )
            existing = await events.get(dispute_id(event_id))
        fiche = fiches.get(target.misconception or "")
        follow_up = fiche.discriminating_question if fiche else FOLLOW_UP_WITHOUT_FICHE
        answerable = _follow_up(dispute_id(event_id), target, fiches) is not None
        if existing is not None:
            return DisputeResult(
                existing, created=False, follow_up=follow_up, answerable=answerable
            )
        payload: dict[str, Any] = {
            "disputed_event_id": str(event_id),
            "disputed_kind": target.kind.value,
            "comment": comment.strip()[:MAX_COMMENT_CHARS],
        }
        event, created = await self._engine.record_event(
            NewEvent(
                id=dispute_id(event_id),
                student_id=student_id,
                occurred_at=datetime.now(UTC),
                kind=EvidenceKind.DISPUTE,
                outcome=None,  # une contestation n'est pas une tentative
                notion_id=target.notion_id,
                # La fiche contestée : base du taux de contestation (AC-6).
                misconception=target.misconception,
                payload=payload,
                source=DISPUTE_SOURCE,
            )
        )
        return DisputeResult(
            event, created=created, follow_up=follow_up, answerable=answerable
        )
