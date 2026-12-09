"""Accès au catalogue des conceptions erronées."""

from eduvance.catalogue.models import ACTIVE_STATUSES, Misconception
from eduvance.db.pool import DictConnection

_FIELDS = tuple(Misconception.model_fields)
_COLUMNS = ", ".join(_FIELDS)


class MisconceptionRepository:
    def __init__(self, conn: DictConnection) -> None:
        self._conn = conn

    async def list_active(self) -> list[Misconception]:
        """Fiches utilisables par le Diagnostic, dans l'ordre des codes."""
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM misconceptions"
            " WHERE status = ANY(%s) ORDER BY code",
            (list(ACTIVE_STATUSES),),
        )
        return [Misconception.model_validate(row) for row in await cur.fetchall()]

    async def upsert(self, fiche: Misconception) -> None:
        placeholders = ", ".join(["%s"] * len(_FIELDS))
        updates = ", ".join(f"{f} = EXCLUDED.{f}" for f in _FIELDS if f != "code")
        await self._conn.execute(
            f"INSERT INTO misconceptions ({_COLUMNS}) VALUES ({placeholders})"
            f" ON CONFLICT (code) DO UPDATE SET {updates}, updated_at = now()",
            tuple(getattr(fiche, f) for f in _FIELDS),
        )

    async def get_many(self, codes: list[str]) -> dict[str, Misconception]:
        """Fiches par code, quel que soit leur statut : le journal garde la
        trace d'une fiche même retirée du catalogue."""
        if not codes:
            return {}
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM misconceptions WHERE code = ANY(%s)",
            (codes,),
        )
        return {
            row["code"]: Misconception.model_validate(row)
            for row in await cur.fetchall()
        }
