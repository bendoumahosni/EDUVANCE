"""Inscription des preuves au journal du jumeau."""

from fastapi import APIRouter, Depends, HTTPException, Response, status

from eduvance.api.dependencies import KnowledgeEngineDep
from eduvance.api.schemas import EventIn, EventOut
from eduvance.auth import roles
from eduvance.auth.verify import require_roles
from eduvance.services.knowledge_engine import EventConflictError

router = APIRouter(tags=["twin"])


@router.post(
    "/events",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(roles.TWIN_WRITER))],
    responses={
        200: {"description": "Événement déjà inscrit (resoumission identique)."},
        409: {"description": "Identifiant déjà utilisé avec un autre contenu."},
    },
)
async def post_event(
    body: EventIn, engine: KnowledgeEngineDep, response: Response
) -> EventOut:
    try:
        event, created = await engine.record_event(body.to_domain())
    except EventConflictError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cet identifiant d'événement existe déjà avec un autre contenu.",
        ) from exc
    if not created:
        response.status_code = status.HTTP_200_OK
    return EventOut.from_domain(event)
