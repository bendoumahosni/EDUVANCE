"""Notions travaillables en mode « Apprends-moi » : celles qui ont des exercices."""

from fastapi import APIRouter

from eduvance.api.dependencies import PoolDep
from eduvance.api.schemas import NotionOut
from eduvance.auth.verify import CurrentPrincipal
from eduvance.config import get_settings
from eduvance.db.repositories.exercises import ExerciseRepository

router = APIRouter(tags=["learning"])


@router.get("/notions")
async def list_notions(_: CurrentPrincipal, pool: PoolDep) -> list[NotionOut]:
    async with pool.connection() as conn:
        notions = await ExerciseRepository(conn).notions(get_settings().rag_chapter)
    return [NotionOut(id=notion_id, title=title) for notion_id, title in notions]
