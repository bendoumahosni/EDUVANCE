"""Vectorisation des passages et des questions.

Le service ne connaît que le Protocol `Embedder` : les tests lui substituent
un double déterministe, sans réseau.
"""

from collections.abc import Sequence
from typing import Protocol

from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr

# Dimension fixée par la migration 0005 (colonne vector(1536)).
EMBEDDING_DIMENSIONS = 1536


class EmbeddingError(RuntimeError):
    """Réponse de vectorisation inutilisable (nombre ou dimension des vecteurs)."""


class Embedder(Protocol):
    model: str

    async def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


def check_vectors(texts: Sequence[str], vectors: list[list[float]]) -> None:
    if len(vectors) != len(texts):
        raise EmbeddingError("Nombre de vecteurs différent du nombre de textes.")
    if any(len(v) != EMBEDDING_DIMENSIONS for v in vectors):
        raise EmbeddingError(
            f"Vecteur de dimension différente de {EMBEDDING_DIMENSIONS}."
        )


class OpenAIEmbedder:
    """Embeddings OpenAI ; durée et nouvelles tentatives bornées (invariant 12)."""

    def __init__(self, *, model: str, api_key: str, timeout_seconds: float) -> None:
        self.model = model
        self._client = OpenAIEmbeddings(
            model=model,
            api_key=SecretStr(api_key),
            dimensions=EMBEDDING_DIMENSIONS,
            timeout=timeout_seconds,
            max_retries=1,
        )

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors = await self._client.aembed_documents(list(texts))
        check_vectors(texts, vectors)
        return vectors
