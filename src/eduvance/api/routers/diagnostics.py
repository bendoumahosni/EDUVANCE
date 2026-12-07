"""Diagnostic d'une production incorrecte (itération 2)."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from eduvance.agents.diagnostic.schemas import DiagnosticOutputError
from eduvance.api.dependencies import DiagnosticServiceDep
from eduvance.api.schemas import (
    DiagnosisOut,
    DiagnosticOut,
    DiagnosticRequest,
    EventOut,
)
from eduvance.auth import roles
from eduvance.auth.verify import require_roles
from eduvance.services.diagnostic_service import EmptyCatalogueError, Submission
from eduvance.services.knowledge_engine import EventConflictError

router = APIRouter(tags=["diagnostic"])


@router.post(
    "/diagnostics",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(roles.TWIN_WRITER))],
    responses={
        200: {"description": "Production déjà diagnostiquée (aucun nouvel appel)."},
        409: {"description": "Identifiant déjà utilisé pour une autre production."},
        503: {"description": "Diagnostic indisponible (configuration ou catalogue)."},
    },
)
async def post_diagnostic(
    body: DiagnosticRequest, service: DiagnosticServiceDep, response: Response
) -> DiagnosticOut:
    submission = Submission(
        event_id=body.event_id,
        student_id=body.student_id,
        notion_id=body.notion_id,
        occurred_at=body.occurred_at,
        statement=body.statement,
        production=body.production,
    )
    try:
        event, created = await service.diagnose(submission)
    except EventConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cet identifiant correspond déjà à une autre production.",
        ) from exc
    except EmptyCatalogueError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Aucune fiche active dans le catalogue.",
        ) from exc
    except (DiagnosticOutputError, TimeoutError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Le diagnostic n'a pas pu aboutir. Réessayez plus tard.",
        ) from exc
    if not created:
        response.status_code = status.HTTP_200_OK
    return DiagnosticOut(
        event=EventOut.from_domain(event),
        diagnosis=DiagnosisOut.model_validate(event.payload["diagnosis"]),
    )
