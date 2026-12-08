"""Mesure la récupération du RAG sur les 30 questions annotées.

    python -m evals.rag.run [--modes vector lexical hybrid rerank] [--limit N]

Compare vectoriel seul, lexical (BM25) seul, hybride (fusion RRF) et hybride
suivi du reranking, sur la même base. Requiert DATABASE_URL (corpus indexé par
`python -m eduvance.services.rag.ingest`) et OPENAI_API_KEY.
Rapport dans evals/rag/reports/.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from eduvance import __version__
from eduvance.agents.diagnostic.openai_classifier import OpenAIClassifier
from eduvance.cli import database_url_from_env, run_async, setting_from_env
from eduvance.config import Settings
from eduvance.db.pool import DictConnection, DictPool
from eduvance.db.repositories.course_chunks import CourseChunkRepository
from eduvance.evaluation.retrieval_metrics import (
    QuestionResult,
    RetrievalScores,
    dedupe_sections,
    score,
    score_by_style,
)
from eduvance.observability.tracing import build_tracer
from eduvance.services.rag.chunking import read_corpus
from eduvance.services.rag.embeddings import OpenAIEmbedder
from eduvance.services.rag.reranker import RERANK_PROMPT_VERSION, LLMReranker
from eduvance.services.rag.retriever import (
    SEARCH_MODES,
    CourseRetriever,
    RetrieverLimits,
    SearchMode,
)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
QUESTIONS = HERE / "questions.jsonl"
REPORTS = HERE / "reports"
CORPUS_ROOT = ROOT / "data" / "corpus"
# Passages demandés : assez pour remplir 5 sections distinctes et le MRR@10.
DEPTH = 10


def _settings() -> dict[str, Any]:
    """Valeurs par défaut de l'application, surchargeables par l'environnement."""
    return {
        name: os.environ.get(name.upper(), field.default)
        for name, field in Settings.model_fields.items()
        if name.startswith("rag_")
    }


def _load_questions(limit: int | None) -> list[dict[str, Any]]:
    lines = QUESTIONS.read_text(encoding="utf-8").splitlines()
    items = [json.loads(line) for line in lines if line.strip()]
    return items[:limit] if limit else items


async def _check_index(pool: DictPool, chapter: str, model: str) -> int:
    """Refuse de mesurer un index qui ne correspond pas aux fichiers du corpus."""
    chunks = read_corpus(CORPUS_ROOT / chapter, chapter=chapter)
    async with pool.connection() as conn:
        known = await CourseChunkRepository(conn).fingerprints(chapter)
    expected = {c.id: (c.content_hash, model) for c in chunks}
    if known != expected:
        raise SystemExit(
            "Index périmé ou absent : lancer"
            f" `python -m eduvance.services.rag.ingest data/corpus/{chapter}"
            f" --chapter {chapter}`."
        )
    return len(chunks)


def _fmt(s: RetrievalScores) -> str:
    return f"{s.recall_at_5:.0%} | {s.hit_at_5:.0%} | {s.mrr_at_10:.2f}"


def _markdown(results: dict[str, list[QuestionResult]], meta: dict[str, Any]) -> str:
    lines = [
        f"# Évaluation du RAG — {meta['started_at']}",
        "",
        f"Corpus `{meta['chapter']}` : {meta['chunks']} passages · embeddings"
        f" `{meta['embedding_model']}` · reranking `{meta['rerank_model']}`"
        f" (`{meta['rerank_prompt']}`) · {meta['questions']} questions ·"
        f" {meta['seconds']:.0f} s.",
        "",
        "## Ensemble",
        "",
        "| mode | recall@5 | hit@5 | MRR@10 |",
        "|---|---|---|---|",
    ]
    for mode, rows in results.items():
        lines.append(f"| {mode} | {_fmt(score(rows))} |")
    styles = sorted({r.style for rows in results.values() for r in rows})
    lines += ["", "## Par style de question (recall@5)", ""]
    lines.append("| mode | " + " | ".join(styles) + " |")
    lines.append("|---|" + "---|" * len(styles))
    for mode, rows in results.items():
        by_style = score_by_style(rows)
        cells = [
            f"{by_style[s].recall_at_5:.0%} (n={by_style[s].count})" for s in styles
        ]
        lines.append(f"| {mode} | " + " | ".join(cells) + " |")
    lines += ["", "## Questions manquées (recall@5 < 100 %)", ""]
    for mode, rows in results.items():
        missed = [r for r in rows if r.recall_at(5) < 1]
        lines.append(f"**{mode}** : {len(missed)}")
        for r in missed:
            lacking = sorted(r.relevant - set(r.ranked[:5]))
            lines.append(f"- {r.question_id} ({r.style}) : manque {', '.join(lacking)}")
        lines.append("")
    return "\n".join(lines)


async def evaluate(
    modes: list[SearchMode], limit: int | None, concurrency: int
) -> Path:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY est requis.")
    settings = _settings()
    chapter = str(settings["rag_chapter"])
    # Traçage Langfuse si les clés sont présentes, étiqueté « eval ».
    tracer = build_tracer(
        public_key=os.environ.get("LANGFUSE_PUBLIC_KEY"),
        secret_key=os.environ.get("LANGFUSE_SECRET_KEY"),
        base_url=setting_from_env("langfuse_base_url"),
        environment=setting_from_env("langfuse_environment"),
        release=__version__,
    )
    embedder = OpenAIEmbedder(
        tracer=tracer,
        model=str(settings["rag_embedding_model"]),
        api_key=api_key,
        timeout_seconds=float(settings["rag_embedding_timeout_seconds"]),
    )
    reranker = LLMReranker(
        OpenAIClassifier(
            model=str(settings["rag_rerank_model"]),
            api_key=api_key,
            max_output_tokens=int(settings["rag_rerank_max_output_tokens"]),
            timeout_seconds=float(settings["rag_rerank_timeout_seconds"]),
            callbacks=tracer.langchain_callbacks(),
        )
    )
    limits = RetrieverLimits(
        max_query_chars=int(settings["rag_max_query_chars"]),
        candidates=int(settings["rag_candidates"]),
        rerank_candidates=int(settings["rag_rerank_candidates"]),
        timeout_seconds=float(settings["rag_rerank_timeout_seconds"]) * 2 + 5,
    )
    questions = _load_questions(limit)
    pool: AsyncConnectionPool[DictConnection] = AsyncConnectionPool(
        database_url_from_env(),
        min_size=1,
        max_size=concurrency,
        kwargs={"autocommit": True, "row_factory": dict_row},
        open=False,
    )
    started = datetime.now(UTC)
    t0 = time.perf_counter()
    async with pool:
        chunks = await _check_index(pool, chapter, embedder.model)
        retriever = await CourseRetriever.load(
            pool, embedder, chapter, limits, reranker, tracer
        )
        semaphore = asyncio.Semaphore(concurrency)

        async def one(q: dict[str, Any], mode: SearchMode) -> QuestionResult:
            async with semaphore:
                with tracer.trace(
                    "rag.eval",
                    tags=["eval", mode],
                    metadata={"question": q["id"], "style": q["style"]},
                ):
                    passages = await retriever.search(q["question"], k=DEPTH, mode=mode)
            return QuestionResult(
                question_id=q["id"],
                style=q["style"],
                relevant=frozenset(q["relevant"]),
                ranked=tuple(dedupe_sections([p.citation.ref for p in passages])),
            )

        try:
            results: dict[str, list[QuestionResult]] = {
                mode: list(await asyncio.gather(*(one(q, mode) for q in questions)))
                for mode in modes
            }
        finally:
            tracer.shutdown()
    meta = {
        "started_at": started.strftime("%Y-%m-%d %H:%M UTC"),
        "chapter": chapter,
        "chunks": chunks,
        "embedding_model": embedder.model,
        "rerank_model": settings["rag_rerank_model"],
        "rerank_prompt": RERANK_PROMPT_VERSION,
        "questions": len(questions),
        "seconds": time.perf_counter() - t0,
    }
    REPORTS.mkdir(exist_ok=True)
    stem = REPORTS / started.strftime("%Y%m%d-%H%M%S")
    raw = {
        mode: [
            {"id": r.question_id, "ranked": list(r.ranked), "recall@5": r.recall_at(5)}
            for r in rows
        ]
        for mode, rows in results.items()
    }
    stem.with_suffix(".json").write_text(
        json.dumps({"meta": meta, "results": raw}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md = stem.with_suffix(".md")
    md.write_text(_markdown(results, meta), encoding="utf-8")
    return md


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--modes", nargs="+", choices=SEARCH_MODES, default=list(SEARCH_MODES)
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()
    md = run_async(evaluate(args.modes, args.limit, args.concurrency))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(md.read_text(encoding="utf-8"))
    print(f"Rapport : {md}")


if __name__ == "__main__":
    main()
