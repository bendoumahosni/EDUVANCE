"""Recherche dans le corpus de cours : vectorielle, lexicale, hybride, reranking.

Le RAG ne sert que sur le corpus de cours (invariant 11). Chaque passage
retourné porte sa source : document, section et ancre, pour être cité.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

from eduvance.db.pool import DictPool
from eduvance.db.repositories.course_chunks import CourseChunkRepository, StoredChunk
from eduvance.services.rag.embeddings import Embedder
from eduvance.services.rag.lexical import BM25Index

SearchMode = Literal["vector", "lexical", "hybrid", "rerank"]
SEARCH_MODES: tuple[SearchMode, ...] = ("vector", "lexical", "hybrid", "rerank")

# Constante de la fusion par rangs réciproques (valeur usuelle de la littérature).
RRF_K = 60


class Reranker(Protocol):
    async def rerank(self, question: str, passages: Sequence[str]) -> list[int]: ...


class RetrievalError(RuntimeError):
    """Recherche impossible (question vide, corpus absent, appel hors délai)."""


@dataclass(frozen=True, slots=True)
class RetrieverLimits:
    max_query_chars: int = 500
    candidates: int = 20  # profondeur de chaque liste avant fusion
    rerank_candidates: int = 10  # passages soumis au reranking
    timeout_seconds: float = 30.0


@dataclass(frozen=True, slots=True)
class Citation:
    document: str
    document_title: str
    section: str
    section_title: str

    @property
    def ref(self) -> str:
        return f"{self.document}#{self.section}"

    @property
    def label(self) -> str:
        return f"{self.document_title}, « {self.section_title} »"


@dataclass(frozen=True, slots=True)
class Passage:
    chunk_id: str
    content: str
    citation: Citation
    rank: int
    score: float


def _indexed_text(chunk: StoredChunk) -> str:
    return f"{chunk.document_title} — {chunk.section_title}\n\n{chunk.content}"


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]], k: int = RRF_K
) -> list[tuple[str, float]]:
    """Fusionne des classements par rangs, sans comparer des scores hétérogènes
    (distance cosinus et score BM25 n'ont pas la même échelle)."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


class CourseRetriever:
    """Construit par `load` : l'index BM25 est figé sur le corpus du moment."""

    def __init__(
        self,
        pool: DictPool,
        embedder: Embedder,
        chapter: str,
        chunks: Sequence[StoredChunk],
        limits: RetrieverLimits,
        reranker: Reranker | None = None,
    ) -> None:
        self._pool = pool
        self._embedder = embedder
        self._chapter = chapter
        self._chunks = {c.id: c for c in chunks}
        self._order = [c.id for c in chunks]
        self._lexical = BM25Index([_indexed_text(c) for c in chunks])
        self._limits = limits
        self._reranker = reranker

    @classmethod
    async def load(
        cls,
        pool: DictPool,
        embedder: Embedder,
        chapter: str,
        limits: RetrieverLimits,
        reranker: Reranker | None = None,
    ) -> "CourseRetriever":
        async with pool.connection() as conn:
            chunks = await CourseChunkRepository(conn).list_chunks(chapter)
        if not chunks:
            raise RetrievalError(f"Corpus « {chapter} » vide : lancer l'ingestion.")
        return cls(pool, embedder, chapter, chunks, limits, reranker)

    def __len__(self) -> int:
        return len(self._order)

    async def search(
        self, question: str, *, k: int = 5, mode: SearchMode = "hybrid"
    ) -> list[Passage]:
        """Les `k` meilleurs passages. La question est une donnée : elle ne
        contient ni nom ni identifiant d'élève (invariant 5)."""
        question = question.strip()
        if not question:
            raise RetrievalError("Question vide.")
        if len(question) > self._limits.max_query_chars:
            raise RetrievalError("Question trop longue.")
        if mode == "rerank" and self._reranker is None:
            raise RetrievalError("Aucun reranker configuré.")
        try:
            ranked = await asyncio.wait_for(
                self._rank(question, mode), timeout=self._limits.timeout_seconds
            )
        except TimeoutError as exc:
            raise RetrievalError("Recherche hors délai.") from exc
        return [self._passage(cid, i, s) for i, (cid, s) in enumerate(ranked[:k], 1)]

    async def _rank(self, question: str, mode: SearchMode) -> list[tuple[str, float]]:
        depth = self._limits.candidates
        if mode == "lexical":
            return self._lexical_ranking(question, depth)
        vector = await self._vector_ranking(question, depth)
        if mode == "vector":
            return vector
        fused = reciprocal_rank_fusion(
            [
                [cid for cid, _ in vector],
                [cid for cid, _ in self._lexical_ranking(question, depth)],
            ]
        )
        if mode == "hybrid":
            return fused
        return await self._reranked(question, fused)

    def _lexical_ranking(self, question: str, depth: int) -> list[tuple[str, float]]:
        return [
            (self._order[hit.index], hit.score)
            for hit in self._lexical.search(question, depth)
        ]

    async def _vector_ranking(
        self, question: str, depth: int
    ) -> list[tuple[str, float]]:
        [embedding] = await self._embedder.embed([question])
        async with self._pool.connection() as conn:
            hits = await CourseChunkRepository(conn).nearest(
                self._chapter, embedding, self._embedder.model, depth
            )
        # Similarité cosinus = 1 - distance : plus grand est meilleur, comme BM25.
        return [
            (h.chunk_id, 1.0 - h.distance) for h in hits if h.chunk_id in self._chunks
        ]

    async def _reranked(
        self, question: str, fused: list[tuple[str, float]]
    ) -> list[tuple[str, float]]:
        assert self._reranker is not None  # vérifié dans search()
        head = fused[: self._limits.rerank_candidates]
        texts = [_indexed_text(self._chunks[cid]) for cid, _ in head]
        order = await self._reranker.rerank(question, texts)
        reranked = [head[i] for i in order]
        # Score = rang inversé : le reranker ne fournit pas d'échelle comparable.
        count = len(reranked)
        rescored = [(cid, float(count - i)) for i, (cid, _) in enumerate(reranked)]
        return rescored + fused[len(head) :]

    def _passage(self, chunk_id: str, rank: int, score: float) -> Passage:
        chunk = self._chunks[chunk_id]
        return Passage(
            chunk_id=chunk_id,
            content=chunk.content,
            citation=Citation(
                document=chunk.document,
                document_title=chunk.document_title,
                section=chunk.section,
                section_title=chunk.section_title,
            ),
            rank=rank,
            score=score,
        )
