"""Critères d'acceptation suivis en continu (exploitation, jamais l'élève)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from eduvance.api.dependencies import AcceptanceMetricsDep
from eduvance.auth import roles
from eduvance.auth.verify import require_roles
from eduvance.services.acceptance_metrics import AcceptanceReport

router = APIRouter(prefix="/metrics", tags=["metrics"])


@router.get(
    "/acceptance",
    dependencies=[Depends(require_roles(roles.ADMIN))],
)
async def get_acceptance(
    metrics: AcceptanceMetricsDep,
    since: Annotated[
        datetime | None, Query(description="Ne compter qu'à partir de cette date.")
    ] = None,
) -> AcceptanceReport:
    """AC-4 par fiche, AC-5, AC-12 et AC-13, recalculés depuis la base."""
    return await metrics.report(since)
