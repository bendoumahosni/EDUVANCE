"""Lecture et recalcul du jumeau pédagogique."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from eduvance.api.dependencies import KnowledgeEngineDep, PoolDep
from eduvance.api.schemas import NotionMastery, TwinOut
from eduvance.auth import roles
from eduvance.auth.verify import CurrentPrincipal, require_roles
from eduvance.db.repositories.mastery import MasteryRepository

router = APIRouter(prefix="/twin", tags=["twin"])


@router.get("/{student_id}")
async def get_twin(
    student_id: UUID, principal: CurrentPrincipal, pool: PoolDep
) -> TwinOut:
    """État projeté du jumeau. Un jumeau vide est un état valide."""
    # L'élève lit son propre jumeau ; l'enseignant, celui de tout élève.
    if principal.subject != str(student_id) and not principal.has_roles(roles.TEACHER):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Droits insuffisants."
        )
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
