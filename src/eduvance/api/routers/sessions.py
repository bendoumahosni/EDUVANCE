"""Séances des trois modes : « Comprends ton erreur », « Comprends cette
réponse », « Apprends-moi ».

Chaque tour existe en deux formes : JSON (une réponse) et flux SSE
(`text/event-stream`) : un événement `progress` par étape terminée, puis
`turn` (la même charge que la forme JSON) ou `error`. Aucun événement ne
porte le coût (invariant 12).
"""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse

from eduvance.agents.diagnostic.schemas import DiagnosticOutputError
from eduvance.agents.session.graph import ProgressCallback, SessionTurn
from eduvance.agents.tutor.schemas import TutorOutputError
from eduvance.api.dependencies import SessionServiceDep
from eduvance.api.schemas import (
    AssertionReviewOut,
    CitationOut,
    ExerciseOut,
    SessionAnswerRequest,
    SessionStartRequest,
    SessionTurnOut,
)
from eduvance.auth import roles
from eduvance.auth.principal import Principal
from eduvance.auth.verify import CurrentPrincipal
from eduvance.services.diagnostic_service import EmptyCatalogueError
from eduvance.services.rag.retriever import RetrievalError
from eduvance.services.session_service import (
    LearningUnavailableError,
    SessionConflictError,
    SessionNotFoundError,
    SessionStart,
)
from eduvance.services.source_checker.checker import SourceCheckerError

logger = logging.getLogger(__name__)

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
        exercise=(
            None if turn.exercise is None else ExerciseOut.model_validate(turn.exercise)
        ),
        citations=(
            None
            if turn.citations is None
            else [CitationOut.model_validate(c) for c in turn.citations]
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


_MODEL_ERRORS = (
    DiagnosticOutputError,
    TutorOutputError,
    SourceCheckerError,
    RetrievalError,
    TimeoutError,
)


def _check_owner(principal: Principal, student_id: UUID) -> None:
    acting = _acting_student(principal)
    if acting is not None and acting != student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Droits insuffisants."
        )


async def _start(
    body: SessionStartRequest,
    service: SessionServiceDep,
    progress: ProgressCallback | None = None,
) -> SessionTurnOut:
    try:
        turn = await service.start(
            SessionStart(
                session_id=body.session_id,
                student_id=body.student_id,
                notion_id=body.notion_id,
                statement=body.statement,
                production=body.production,
                mode=body.mode,
            ),
            progress=progress,
        )
    except SessionConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Cette séance existe déjà."
        ) from exc
    except (EmptyCatalogueError, LearningUnavailableError) as exc:
        raise _UNAVAILABLE from exc
    except _MODEL_ERRORS as exc:
        raise _UNAVAILABLE from exc
    return _out(body.session_id, turn)


async def _answer(
    session_id: UUID,
    body: SessionAnswerRequest,
    student_id: UUID | None,
    service: SessionServiceDep,
    progress: ProgressCallback | None = None,
) -> SessionTurnOut:
    try:
        turn = await service.answer(
            session_id, student_id=student_id, answer=body.answer, progress=progress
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
    except _MODEL_ERRORS as exc:
        raise _UNAVAILABLE from exc
    return _out(session_id, turn)


def _sse(event: str, data: object) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _stream(
    request: Request,
    run: Callable[[ProgressCallback], Awaitable[SessionTurnOut]],
) -> StreamingResponse:
    """Exécute le tour dans une tâche et relaie ses étapes en SSE.

    La tâche va au bout même si le client se déconnecte : le tour est
    journalisé une fois commencé, l'élève le retrouve à la reprise.
    """

    async def events() -> AsyncIterator[str]:
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        async def progress(step: str, label: str) -> None:
            await queue.put(_sse("progress", {"step": step, "label": label}))

        async def worker() -> None:
            try:
                turn = await run(progress)
                await queue.put(_sse("turn", turn.model_dump(mode="json")))
            except HTTPException as exc:
                await queue.put(
                    _sse("error", {"status": exc.status_code, "detail": exc.detail})
                )
            except Exception:
                logger.exception("Tour de séance en flux interrompu")
                await queue.put(
                    _sse("error", {"status": 500, "detail": _UNAVAILABLE.detail})
                )
            finally:
                await queue.put(None)

        tasks: set[asyncio.Task[None]] = request.app.state.stream_tasks
        task = asyncio.create_task(worker())
        tasks.add(task)
        task.add_done_callback(tasks.discard)
        while (item := await queue.get()) is not None:
            yield item

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def start_session(
    body: SessionStartRequest,
    principal: CurrentPrincipal,
    service: SessionServiceDep,
) -> SessionTurnOut:
    _check_owner(principal, body.student_id)
    return await _start(body, service)


@router.post("/stream")
async def start_session_stream(
    request: Request,
    body: SessionStartRequest,
    principal: CurrentPrincipal,
    service: SessionServiceDep,
) -> StreamingResponse:
    _check_owner(principal, body.student_id)
    return _stream(request, lambda progress: _start(body, service, progress))


@router.post("/{session_id}/answer")
async def answer_session(
    session_id: UUID,
    body: SessionAnswerRequest,
    principal: CurrentPrincipal,
    service: SessionServiceDep,
) -> SessionTurnOut:
    return await _answer(session_id, body, _acting_student(principal), service)


@router.post("/{session_id}/answer/stream")
async def answer_session_stream(
    request: Request,
    session_id: UUID,
    body: SessionAnswerRequest,
    principal: CurrentPrincipal,
    service: SessionServiceDep,
) -> StreamingResponse:
    student = _acting_student(principal)
    return _stream(
        request, lambda progress: _answer(session_id, body, student, service, progress)
    )
