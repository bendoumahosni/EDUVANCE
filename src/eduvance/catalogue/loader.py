"""Charge un fichier de fiches (JSON) dans la table `misconceptions`.

    python -m eduvance.catalogue.loader data/catalogue/derivabilite-provisional.json

Idempotent : une fiche existante est mise à jour par son code. C'est par ce
chemin que les quinze fiches validées remplaceront les trois provisoires.
"""

import argparse
import json
import logging
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row
from pydantic import TypeAdapter

from eduvance.catalogue.models import Misconception
from eduvance.cli import database_url_from_env, run_async
from eduvance.db.repositories.misconceptions import MisconceptionRepository

logger = logging.getLogger(__name__)

_FICHES = TypeAdapter(list[Misconception])


def read_fiches(path: Path) -> list[Misconception]:
    return _FICHES.validate_python(json.loads(path.read_text(encoding="utf-8")))


async def load_fiches(conninfo: str, fiches: list[Misconception]) -> None:
    conn = await AsyncConnection.connect(conninfo, row_factory=dict_row)
    async with conn, conn.transaction():
        repo = MisconceptionRepository(conn)
        for fiche in fiches:
            await repo.upsert(fiche)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    fiches = read_fiches(args.path)
    run_async(load_fiches(database_url_from_env(), fiches))
    print(f"{len(fiches)} fiche(s) chargée(s) : {', '.join(f.code for f in fiches)}")


if __name__ == "__main__":
    main()
