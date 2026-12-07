"""Sondes de santé, publiques.

- /livez  : le processus répond-il ?
- /readyz : peut-il servir du trafic (base joignable) ?
- /health : alias de /readyz (critère de fin de l'itération 0).
"""

from fastapi import APIRouter, HTTPException, status

from eduvance.api.dependencies import PoolDep
from eduvance.api.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/livez")
async def livez() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/readyz")
@router.get("/health")
async def readyz(pool: PoolDep) -> HealthResponse:
    try:
        async with pool.connection() as conn:
            await conn.execute("SELECT 1")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Base de données injoignable.",
        ) from exc
    return HealthResponse(status="ok")
