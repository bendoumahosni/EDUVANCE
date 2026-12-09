"""RAG sur une vraie base : pgvector, ingestion idempotente, citations."""

import uuid

import pytest

from eduvance.db.pool import DictPool
from eduvance.db.repositories.course_chunks import CourseChunkRepository
from eduvance.db.repositories.exercises import ExerciseRepository
from eduvance.services.exercises.bank import parse_exercises
from eduvance.services.rag.chunking import parse_document
from eduvance.services.rag.ingest import IngestReport, ingest
from eduvance.services.rag.retriever import (
    CourseRetriever,
    RetrievalError,
    RetrieverLimits,
    SearchMode,
)
from tests.factories import FakeEmbedder, FakeReranker, offline_langfuse

DOC = """# Cours de test

## Tangente {#tangente}

La tangente à la courbe au point d'abscisse a a pour coefficient directeur f'(a).

## Produit {#produit}

La dérivée d'un produit uv vaut u'v + uv'.

## Composée {#composee}

La dérivée de sin(u) vaut u' cos(u) : ne pas oublier le facteur u'.
"""


def _chapter() -> str:
    # Chapitre neuf par test : les tests ne se voient pas entre eux.
    return f"test-{uuid.uuid4().hex[:8]}"


async def _ingest(
    pool: DictPool, chapter: str, text: str, embedder: FakeEmbedder
) -> IngestReport:
    chunks = parse_document(text, chapter=chapter, document="cours")
    async with pool.connection() as conn, conn.transaction():
        return await ingest(conn, chunks, embedder, chapter)


async def test_ingestion_is_idempotent_and_follows_the_corpus(pool: DictPool) -> None:
    chapter, embedder = _chapter(), FakeEmbedder()
    first = await _ingest(pool, chapter, DOC, embedder)
    assert (first.total, first.embedded, first.removed) == (3, 3, 0)

    again = await _ingest(pool, chapter, DOC, embedder)
    assert (again.embedded, again.removed) == (0, 0)

    edited = DOC.replace("u'v + uv'", "u'v + uv' (et non u'v')").split("## Composée")[0]
    changed = await _ingest(pool, chapter, edited, embedder)
    assert (changed.total, changed.embedded, changed.removed) == (2, 1, 1)


async def test_a_new_embedding_model_reindexes_everything(pool: DictPool) -> None:
    chapter = _chapter()
    await _ingest(pool, chapter, DOC, FakeEmbedder("modele-a"))
    report = await _ingest(pool, chapter, DOC, FakeEmbedder("modele-b"))
    assert report.embedded == 3


async def test_vector_search_only_compares_vectors_of_the_same_model(
    pool: DictPool,
) -> None:
    chapter = _chapter()
    await _ingest(pool, chapter, DOC, FakeEmbedder("modele-a"))
    query = (await FakeEmbedder().embed(["tangente"]))[0]
    async with pool.connection() as conn:
        repo = CourseChunkRepository(conn)
        assert await repo.nearest(chapter, query, "modele-b", 5) == []
        hits = await repo.nearest(chapter, query, "modele-a", 5)
    assert hits[0].chunk_id == "cours#tangente/0"


@pytest.mark.parametrize("mode", ["vector", "lexical", "hybrid"])
async def test_every_passage_carries_its_source(
    pool: DictPool, mode: SearchMode
) -> None:
    chapter, embedder = _chapter(), FakeEmbedder()
    await _ingest(pool, chapter, DOC, embedder)
    retriever = await CourseRetriever.load(pool, embedder, chapter, RetrieverLimits())

    passages = await retriever.search("dérivée d'un produit", k=2, mode=mode)

    assert passages[0].citation.ref == "cours#produit"
    assert passages[0].citation.label == "Cours de test, « Produit »"
    assert [p.rank for p in passages] == list(range(1, len(passages) + 1))


async def test_rerank_reorders_the_head_without_losing_passages(
    pool: DictPool,
) -> None:
    chapter, embedder = _chapter(), FakeEmbedder()
    await _ingest(pool, chapter, DOC, embedder)
    reranker = FakeReranker()  # inverse l'ordre reçu
    limits = RetrieverLimits(rerank_candidates=3)
    retriever = await CourseRetriever.load(pool, embedder, chapter, limits, reranker)

    hybrid = await retriever.search("dérivée produit sin", k=3, mode="hybrid")
    reranked = await retriever.search("dérivée produit sin", k=3, mode="rerank")

    assert [p.chunk_id for p in reranked] == [p.chunk_id for p in reversed(hybrid)]
    question, passages = reranker.calls[0]
    assert question == "dérivée produit sin"
    assert len(passages) == len(hybrid)


async def test_query_bounds_and_missing_corpus(pool: DictPool) -> None:
    chapter, embedder = _chapter(), FakeEmbedder()
    with pytest.raises(RetrievalError, match="vide"):
        await CourseRetriever.load(pool, embedder, chapter, RetrieverLimits())

    await _ingest(pool, chapter, DOC, embedder)
    retriever = await CourseRetriever.load(
        pool, embedder, chapter, RetrieverLimits(max_query_chars=10)
    )
    with pytest.raises(RetrievalError, match="trop longue"):
        await retriever.search("une question bien trop longue")
    with pytest.raises(RetrievalError, match="vide"):
        await retriever.search("   ")
    with pytest.raises(RetrievalError, match="reranker"):
        await retriever.search("tangente", mode="rerank")


async def test_rag_pipeline_is_traced_step_by_step(pool: DictPool) -> None:
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import (
        InMemorySpanExporter,
    )

    from eduvance.observability.tracing import Tracer

    exporter = InMemorySpanExporter()
    client = offline_langfuse("pk-lf-rag-test", exporter, [])
    tracer = Tracer(client, "pk-lf-rag-test")
    chapter, embedder = _chapter(), FakeEmbedder()
    await _ingest(pool, chapter, DOC, embedder)
    retriever = await CourseRetriever.load(
        pool, embedder, chapter, RetrieverLimits(), FakeReranker(), tracer
    )
    try:
        with tracer.trace("rag.question", tags=["test"]):
            await retriever.search("dérivée d'un produit", k=2, mode="rerank")
        tracer.flush()
        names = [s.name for s in exporter.get_finished_spans()]
    finally:
        client.shutdown()

    assert {
        "rag.question",
        "rag.search",
        "rag.vector",
        "rag.lexical",
        "rag.fusion",
        "rag.rerank",
    } <= set(names)


# --- Banque d'exercices du corpus : chargée par l'ingestion, choisie par SQL ---

EXERCISES = r"""# Exercices

```notions
derivee-composee: Dérivée composée
tangente: Tangente
```

## Sinus composé {#ex-sinus}

```exercice
notion: derivee-composee
difficulte: 1
sections: cours#composee
verification: derivative
fonction: \sin(3x)
reponse: 3\cos(3x)
```

Calculer $f'(x)$ pour $f(x)=\sin(3x)$.

## Puissance {#ex-puissance}

```exercice
notion: derivee-composee
difficulte: 2
sections: cours#produit
verification: derivative
fonction: (2x+1)^4
reponse: 8(2x+1)^3
```

Calculer $f'(x)$ pour $f(x)=(2x+1)^4$.

## Tangente {#ex-tangente}

```exercice
notion: tangente
difficulte: 1
sections: cours#tangente
verification: expression
reponse: 3
```

Donner le coefficient directeur de la tangente.
"""


async def test_exercises_are_ingested_with_the_corpus_and_picked_by_sql(
    pool: DictPool,
) -> None:
    chapter, embedder = _chapter(), FakeEmbedder()
    chunks = parse_document(DOC, chapter=chapter, document="cours")
    sections = {c.section_ref for c in chunks}
    bank = parse_exercises(EXERCISES, chapter=chapter, known_sections=sections)
    async with pool.connection() as conn, conn.transaction():
        report = await ingest(conn, chunks, embedder, chapter, bank)
    assert (report.exercises, report.exercises_updated) == (3, 3)
    async with pool.connection() as conn, conn.transaction():
        again = await ingest(conn, chunks, embedder, chapter, bank)
    assert (again.exercises_updated, again.exercises_removed) == (0, 0)

    async with pool.connection() as conn:
        repo = ExerciseRepository(conn)
        assert await repo.notions(chapter) == [
            ("derivee-composee", "Dérivée composée"),
            ("tangente", "Tangente"),
        ]
        first = await repo.pick(chapter, "derivee-composee")
        assert first is not None and first.id == "ex-sinus"  # le plus facile
        # Lié aux sections expliquées d'abord, même plus difficile.
        linked = await repo.pick(
            chapter, "derivee-composee", sections=["cours#produit"]
        )
        assert linked is not None and linked.id == "ex-puissance"
        # Jamais deux fois le même exercice dans une séance.
        other = await repo.pick(chapter, "derivee-composee", exclude=["ex-sinus"])
        assert other is not None and other.id == "ex-puissance"
        none = await repo.pick(
            chapter, "derivee-composee", exclude=["ex-sinus", "ex-puissance"]
        )
        assert none is None
        stored = await repo.get(chapter, "ex-sinus")
        assert stored == bank[0]

    async with pool.connection() as conn, conn.transaction():
        shrunk = await ingest(conn, chunks, embedder, chapter, bank[:1])
    assert shrunk.exercises_removed == 2
