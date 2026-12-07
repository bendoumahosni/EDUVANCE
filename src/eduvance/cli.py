"""Outils communs aux commandes en ligne (chargeur, évaluation)."""

import asyncio
import os
import sys
from collections.abc import Coroutine


def run_async[T](coro: Coroutine[object, object, T]) -> T:
    """Lance une coroutine ; sous Windows, avec une boucle compatible psycopg."""
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    return asyncio.run(coro)


def database_url_from_env() -> str:
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise SystemExit("DATABASE_URL est requis.")
    return url
