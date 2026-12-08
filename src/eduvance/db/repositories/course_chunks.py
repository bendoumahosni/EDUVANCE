"""Accès aux passages du corpus de cours (RAG, itération 5)."""

from collections.abc import Sequence
from dataclasses import dataclass

from eduvance.db.pool import DictConnection
from eduvance.services.rag.chunking import Chunk


def vector_literal(vector: Sequence[float]) -> str:
    """Littéral pgvector : évite une dépendance de plus pour un format trivial."""
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"


@dataclass(frozen=True, slots=True)
class StoredChunk:
    id: str
    document: str
    document_title: str
    section: str
    section_title: str
    position: int
    content: str


@dataclass(frozen=True, slots=True)
class VectorHit:
    chunk_id: str
    distance: float


_STORED = "id, document, document_title, section, section_title, position, content"


class CourseChunkRepository:
    def __init__(self, conn: DictConnection) -> None:
        self._conn = conn

    async def fingerprints(self, chapter: str) -> dict[str, tuple[str, str]]:
        """Pour chaque passage : (empreinte du texte, modèle d'embedding)."""
        cur = await self._conn.execute(
            "SELECT id, content_hash, embedding_model FROM course_chunks"
            " WHERE chapter = %s",
            (chapter,),
        )
        return {
            row["id"]: (row["content_hash"], row["embedding_model"])
            for row in await cur.fetchall()
        }

    async def upsert(
        self, chunk: Chunk, embedding: Sequence[float], embedding_model: str
    ) -> None:
        await self._conn.execute(
            """
            INSERT INTO course_chunks (
                id, chapter, document, document_title, section, section_title,
                position, content, content_hash, embedding_model, embedding)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::vector)
            ON CONFLICT (id) DO UPDATE SET
                chapter = EXCLUDED.chapter,
                document_title = EXCLUDED.document_title,
                section_title = EXCLUDED.section_title,
                content = EXCLUDED.content,
                content_hash = EXCLUDED.content_hash,
                embedding_model = EXCLUDED.embedding_model,
                embedding = EXCLUDED.embedding,
                updated_at = now()
            """,
            (
                chunk.id,
                chunk.chapter,
                chunk.document,
                chunk.document_title,
                chunk.section,
                chunk.section_title,
                chunk.position,
                chunk.content,
                chunk.content_hash,
                embedding_model,
                vector_literal(embedding),
            ),
        )

    async def delete_except(self, chapter: str, keep: Sequence[str]) -> int:
        """Retire les passages disparus du corpus. (Table dérivée des fichiers
        du corpus, pas un journal : la supprimer et réindexer est sans perte.)"""
        cur = await self._conn.execute(
            "DELETE FROM course_chunks WHERE chapter = %s AND NOT (id = ANY(%s))",
            (chapter, list(keep)),
        )
        return cur.rowcount

    async def list_chunks(self, chapter: str) -> list[StoredChunk]:
        cur = await self._conn.execute(
            f"SELECT {_STORED} FROM course_chunks WHERE chapter = %s"
            " ORDER BY document, section, position",
            (chapter,),
        )
        return [StoredChunk(**row) for row in await cur.fetchall()]

    async def nearest(
        self,
        chapter: str,
        query_embedding: Sequence[float],
        embedding_model: str,
        k: int,
    ) -> list[VectorHit]:
        """Plus proches voisins en distance cosinus, même modèle uniquement."""
        cur = await self._conn.execute(
            """
            SELECT id, embedding <=> %s::vector AS distance
            FROM course_chunks
            WHERE chapter = %s AND embedding_model = %s
            ORDER BY distance, id
            LIMIT %s
            """,
            (vector_literal(query_embedding), chapter, embedding_model, k),
        )
        return [
            VectorHit(row["id"], float(row["distance"])) for row in await cur.fetchall()
        ]
