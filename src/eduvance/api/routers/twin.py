"""Lecture, consultation des preuves, contestation et recalcul du jumeau."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from eduvance.api.dependencies import KnowledgeEngineDep, PoolDep, TwinServiceDep
from eduvance.api.schemas import (
    DisputeIn,
    DisputeOut,
    EvidenceOut,
    NotionMastery,
    TwinOut,
)
from eduvance.auth import roles
from eduvance.auth.principal import Principal
from eduvance.auth.verify import CurrentPrincipal, require_roles
from eduvance.db.repositories.mastery import MasteryRepository
from eduvance.services.knowledge_engine import EventConflictError
from eduvance.services.twin_service import (
    EvidenceItem,
    EvidenceNotFoundError,
    NotDisputableError,
)

router = APIRouter(prefix="/twin", tags=["twin"])

_FORBIDDEN = HTTPException(
    status_code=status.HTTP_403_FORBIDDEN, detail="Droits insuffisants."
)


def _require_reader(principal: Principal, student_id: UUID) -> None:
    """L'élève lit son propre jumeau ; l'enseignant, celui de tout élève."""
    if principal.subject != str(student_id) and not principal.has_roles(roles.TEACHER):
        raise _FORBIDDEN


def _text(item: EvidenceItem, key: str) -> str | None:
    value = item.event.payload.get(key)
    return value if isinstance(value, str) and value else None


def _evidence_out(item: EvidenceItem) -> EvidenceOut:
    event = item.event
    return EvidenceOut(
        id=event.id,
        occurred_at=event.occurred_at,
        kind=event.kind.value,
        outcome=event.outcome.value if event.outcome else None,
        misconception=event.misconception,
        fiche_title=item.fiche_title,
        statement=_text(item, "statement"),
        production=_text(item, "production"),
        exercise_title=_text(item, "exercise_title"),
        disputed=item.disputed,
        disputable=item.disputable,
    )


@router.get("/{student_id}")
async def get_twin(
    student_id: UUID, principal: CurrentPrincipal, pool: PoolDep
) -> TwinOut:
    """État projeté du jumeau. Un jumeau vide est un état valide."""
    _require_reader(principal, student_id)
    async with pool.connection() as conn:
        states = await MasteryRepository(conn).list_for_student(student_id)
    return TwinOut(
        student_id=student_id,
        notions=[NotionMastery.from_domain(s) for s in states],
    )


@router.post(
    "/{student_id}/rebuild",
    dependencies=[Depends(require_roles(roles.ADMIN))],
)
async def rebuild_twin(student_id: UUID, engine: KnowledgeEngineDep) -> TwinOut:
    """Efface la projection de l'élève et la recalcule depuis le journal seul."""
    states = await engine.rebuild_student(student_id)
    return TwinOut(
        student_id=student_id,
        notions=[NotionMastery.from_domain(s) for s in states],
    )


@router.get("/{student_id}/evidence")
async def get_evidence(
    student_id: UUID,
    principal: CurrentPrincipal,
    service: TwinServiceDep,
    notion_id: Annotated[str, Query(min_length=1, max_length=64)],
) -> list[EvidenceOut]:
    """Les preuves d'une notion, dans l'ordre du journal : de quoi répondre à
    « pourquoi penses-tu que je ne maîtrise pas ça ? » (cahier §5.1)."""
    _require_reader(principal, student_id)
    return [_evidence_out(i) for i in await service.evidence(student_id, notion_id)]


@router.post(
    "/{student_id}/disputes",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"description": "Preuve déjà contestée."}},
)
async def dispute_evidence(
    student_id: UUID,
    body: DisputeIn,
    principal: CurrentPrincipal,
    service: TwinServiceDep,
    response: Response,
) -> DisputeOut:
    """« Ce n'est pas ce que j'ai fait » : seul l'élève conteste son jumeau."""
    if principal.subject != str(student_id):
        raise _FORBIDDEN
    try:
        result = await service.dispute(student_id, body.event_id, body.comment)
    except EvidenceNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Preuve introuvable."
        ) from exc
    except NotDisputableError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Une contestation ne se conteste pas.",
        ) from exc
    except EventConflictError:
        # Deux contestations simultanées : la première inscrite fait foi.
        result = await service.dispute(student_id, body.event_id, body.comment)
    if not result.created:
        response.status_code = status.HTTP_200_OK
    return DisputeOut(
        dispute_id=result.event.id,
        disputed_event_id=body.event_id,
        created=result.created,
        follow_up=result.follow_up,
        answerable=result.answerable,
    )
