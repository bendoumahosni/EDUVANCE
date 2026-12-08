"""Séances « Comprends ton erreur » : production, question, réponse, remédiation."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from eduvance.agents.diagnostic.schemas import DiagnosticOutputError
from eduvance.agents.session.graph import SessionTurn
from eduvance.agents.tutor.schemas import TutorOutputError
from eduvance.api.dependencies import SessionServiceDep
from eduvance.api.schemas import (
    AssertionReviewOut,
    SessionAnswerRequest,
    SessionStartRequest,
    SessionTurnOut,
)
from eduvance.auth import roles
from eduvance.auth.principal import Principal
from eduvance.auth.verify import CurrentPrincipal
from eduvance.services.diagnostic_service import EmptyCatalogueError
from eduvance.services.session_service import (
    SessionConflictError,
    SessionNotFoundError,
    SessionStart,
)
from eduvance.services.source_checker.checker import SourceCheckerError

router = APIRouter(prefix="/sessions", tags=["sessions"])

_UNAVAILABLE = HTTPException(
    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
    detail="La séance n'a pas pu continuer. Réessaie dans un instant.",
)


def _out(session_id: UUID, turn: SessionTurn) -> SessionTurnOut:
    return SessionTurnOut(
        session_id=session_id,
        status="awaiting_answer" if turn.awaiting_answer else "closed",
        message=turn.reply,
        review=(
            None
            if turn.review is None
            else [AssertionReviewOut.model_validate(r) for r in turn.review]
        ),
    )


def _acting_student(principal: Principal) -> UUID | None:
    """Élève agissant pour lui-même, ou None pour un service autorisé."""
    if principal.has_roles(roles.TWIN_WRITER):
        return None
    try:
        return UUID(principal.subject)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Droits insuffisants."
        ) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
async def start_session(
    body: SessionStartRequest,
    principal: CurrentPrincipal,
    service: SessionServiceDep,
) -> SessionTurnOut:
    acting = _acting_student(principal)
    if acting is not None and acting != body.student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Droits insuffisants."
        )
    try:
        turn = await service.start(
            SessionStart(
                session_id=body.session_id,
                student_id=body.student_id,
                notion_id=body.notion_id,
                statement=body.statement,
                production=body.production,
                mode=body.mode,
            )
        )
    except SessionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cette séance existe déjà."
        ) from exc
    except EmptyCatalogueError as exc:
        raise _UNAVAILABLE from exc
    except (
        DiagnosticOutputError,
        TutorOutputError,
        SourceCheckerError,
        TimeoutError,
    ) as exc:
        raise _UNAVAILABLE from exc
    return _out(body.session_id, turn)


@router.post("/{session_id}/answer")
async def answer_session(
    session_id: UUID,
    body: SessionAnswerRequest,
    principal: CurrentPrincipal,
    service: SessionServiceDep,
) -> SessionTurnOut:
    try:
        turn = await service.answer(
            session_id, student_id=_acting_student(principal), answer=body.answer
        )
    except SessionNotFoundError as exc:
        # 404 aussi pour la séance d'un autre élève : rien à énumérer.
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Séance introuvable."
        ) from exc
    except SessionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        ) from exc
    except (DiagnosticOutputError, TutorOutputError, TimeoutError) as exc:
        raise _UNAVAILABLE from exc
    return _out(session_id, turn)
