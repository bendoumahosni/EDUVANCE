"""Indexe un dossier du corpus : le cours dans `course_chunks`, la banque
d'exercices (`exercices.md`) dans `exercises`.

    python -m eduvance.services.rag.ingest data/corpus/derivabilite \
        --chapter derivabilite

Idempotent : seuls les passages nouveaux ou modifiés (ou vectorisés par un
autre modèle) sont revectorisés ; les passages disparus du corpus sont retirés.
"""

import argparse
import logging
import os
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from eduvance.cli import database_url_from_env, run_async, setting_from_env
from eduvance.db.pool import DictConnection
from eduvance.db.repositories.course_chunks import CourseChunkRepository
from eduvance.db.repositories.exercises import ExerciseRepository
from eduvance.services.exercises.bank import Exercise, read_exercises
from eduvance.services.rag.chunking import Chunk, read_corpus
from eduvance.services.rag.embeddings import Embedder, OpenAIEmbedder

logger = logging.getLogger(__name__)

# Passages vectorisés par appel : borne la taille de chaque requête.
EMBED_BATCH = 32


@dataclass(frozen=True, slots=True)
class IngestReport:
    total: int
    embedded: int
    removed: int
    exercises: int = 0
    exercises_updated: int = 0
    exercises_removed: int = 0


async def ingest(
    conn: DictConnection,
    chunks: Sequence[Chunk],
    embedder: Embedder,
    chapter: str,
    exercises: Sequence[Exercise] = (),
) -> IngestReport:
    """Synchronise les tables avec le corpus, dans une seule transaction."""
    if any(c.chapter != chapter for c in chunks) or any(
        e.chapter != chapter for e in exercises
    ):
        raise ValueError("Tous les passages doivent appartenir au chapitre indexé.")
    repo = CourseChunkRepository(conn)
    known = await repo.fingerprints(chapter)
    stale = [c for c in chunks if known.get(c.id) != (c.content_hash, embedder.model)]
    vectors: list[list[float]] = []
    for start in range(0, len(stale), EMBED_BATCH):
        batch = stale[start : start + EMBED_BATCH]
        vectors.extend(await embedder.embed([c.indexed_text for c in batch]))
    for chunk, vector in zip(stale, vectors, strict=True):
        await repo.upsert(chunk, vector, embedder.model)
    removed = await repo.delete_except(chapter, [c.id for c in chunks])

    bank = ExerciseRepository(conn)
    hashes = await bank.fingerprints(chapter)
    changed = [e for e in exercises if hashes.get(e.id) != e.content_hash]
    for exercise in changed:
        await bank.upsert(exercise)
    retired = await bank.delete_except(chapter, [e.id for e in exercises])
    return IngestReport(
        total=len(chunks),
        embedded=len(stale),
        removed=removed,
        exercises=len(exercises),
        exercises_updated=len(changed),
        exercises_removed=retired,
    )


async def _main(directory: Path, chapter: str) -> IngestReport:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY est requis pour vectoriser le corpus.")
    embedder = OpenAIEmbedder(
        model=setting_from_env("rag_embedding_model"),
        api_key=api_key,
        timeout_seconds=float(setting_from_env("rag_embedding_timeout_seconds")),
    )
    chunks = read_corpus(directory, chapter=chapter)
    # Une section citée par un exercice doit exister dans le cours.
    exercises = read_exercises(
        directory, chapter=chapter, known_sections={c.section_ref for c in chunks}
    )
    conn = await AsyncConnection.connect(database_url_from_env(), row_factory=dict_row)
    async with conn, conn.transaction():
        return await ingest(conn, chunks, embedder, chapter, exercises)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--chapter", required=True)
    args = parser.parse_args()
    report = run_async(_main(args.directory, args.chapter))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(
        f"{report.total} passage(s) dans le corpus, {report.embedded} vectorisé(s),"
        f" {report.removed} retiré(s) ; {report.exercises} exercice(s),"
        f" {report.exercises_updated} mis à jour, {report.exercises_removed} retiré(s)."
    )


if __name__ == "__main__":
    main()
