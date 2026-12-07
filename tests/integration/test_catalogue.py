"""Catalogue en base : chargement, statuts, et vocabulaire extensible sans code."""

from pathlib import Path

from eduvance.agents.diagnostic.schemas import build_output_model
from eduvance.catalogue.loader import load_fiches, read_fiches
from eduvance.db.pool import DictPool
from eduvance.db.repositories.misconceptions import MisconceptionRepository
from tests.factories import make_fiche

ROOT = Path(__file__).resolve().parents[2]
PROVISIONAL = ROOT / "data" / "catalogue" / "derivabilite-provisional.json"


async def _active_codes(pool: DictPool) -> list[str]:
    async with pool.connection() as conn:
        return [f.code for f in await MisconceptionRepository(conn).list_active()]


async def test_provisional_file_loads_idempotently(
    database_url: str, pool: DictPool
) -> None:
    fiches = read_fiches(PROVISIONAL)
    assert [f.code for f in fiches] == ["DER-001", "DER-005", "DER-009"]

    await load_fiches(database_url, fiches)
    await load_fiches(database_url, fiches)

    codes = await _active_codes(pool)
    assert {"DER-001", "DER-005", "DER-009"} <= set(codes)


async def test_rejected_fiche_leaves_the_vocabulary(
    database_url: str, pool: DictPool
) -> None:
    await load_fiches(database_url, [make_fiche("TST-801")])
    assert "TST-801" in await _active_codes(pool)

    await load_fiches(database_url, [make_fiche("TST-801", status="rejected")])
    assert "TST-801" not in await _active_codes(pool)


async def test_new_fiche_extends_output_vocabulary_without_code_change(
    database_url: str, pool: DictPool
) -> None:
    """Itération 8 en miniature : une ligne en base, un mot de plus en sortie."""
    await load_fiches(database_url, [make_fiche("TST-802")])
    schema = build_output_model(await _active_codes(pool)).model_json_schema()
    assert "TST-802" in schema["properties"]["label"]["enum"]
