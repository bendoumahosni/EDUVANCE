"""Vectorisation des passages et des questions.

Le service ne connaît que le Protocol `Embedder` : les tests lui substituent
un double déterministe, sans réseau.
"""

import math
from collections.abc import Sequence
from typing import Protocol

from langchain_openai import OpenAIEmbeddings
from pydantic import SecretStr

from eduvance.observability.budget import CHARS_PER_TOKEN, charge
from eduvance.observability.tracing import Tracer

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

    def __init__(
        self,
        *,
        model: str,
        api_key: str,
        timeout_seconds: float,
        tracer: Tracer | None = None,
    ) -> None:
        self.model = model
        self._tracer = tracer or Tracer()
        self._client = OpenAIEmbeddings(
            model=model,
            api_key=SecretStr(api_key),
            dimensions=EMBEDDING_DIMENSIONS,
            timeout=timeout_seconds,
            max_retries=1,
        )

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        # Une question seule est tracée en clair ; un lot d'ingestion, en volume.
        traced = list(texts) if len(texts) == 1 else {"count": len(texts)}
        with self._tracer.observe(
            "embedding", as_type="embedding", input=traced, model=self.model
        ) as observation:
            chars = sum(len(t) for t in texts)

            async def call() -> tuple[list[list[float]], tuple[int, int] | None]:
                # Le client ne renvoie pas les tokens : estimation prudente.
                result = await self._client.aembed_documents(list(texts))
                return result, (math.ceil(chars / CHARS_PER_TOKEN), 0)

            # Pendant une séance, compté sous le plafond dur (AC-12).
            vectors = await charge(self.model, chars, 0, call)
            check_vectors(texts, vectors)
            observation.update(
                output={"vectors": len(vectors), "dimensions": EMBEDDING_DIMENSIONS}
            )
        return vectors
