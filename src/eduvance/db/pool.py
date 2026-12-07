"""Pool de connexions Postgres (psycopg 3), ouvert par le `lifespan`."""

from psycopg import AsyncConnection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import AsyncConnectionPool

from eduvance.config import Settings

DictConnection = AsyncConnection[DictRow]
DictPool = AsyncConnectionPool[DictConnection]


def create_pool(conninfo: str, settings: Settings) -> DictPool:
    return AsyncConnectionPool(
        conninfo=conninfo,
        min_size=settings.pool_min_size,
        max_size=settings.pool_max_size,
        timeout=settings.pool_timeout_seconds,
        check=AsyncConnectionPool.check_connection,
        kwargs={
            # autocommit : chaque écriture multi-requêtes ouvre explicitement
            # sa transaction (`conn.transaction()`), rien n'est implicite.
            "autocommit": True,
            "row_factory": dict_row,
            "prepare_threshold": 0,
        },
        open=False,
    )
