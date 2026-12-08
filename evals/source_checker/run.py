"""Mesure le mode « Comprends cette réponse » sur le jeu annoté, avec le vrai modèle.

    python -m evals.source_checker.run [--limit N] [--subset SOUS-ENSEMBLE]

Sous-ensembles : calc, concept, mixed, injection, hard.

Requiert DATABASE_URL (catalogue lu en base) et OPENAI_API_KEY. Exécute le
graphe de séance complet (Source Checker → SymPy → catalogue → relance) sans
rien écrire au journal. Rapport dans evals/source_checker/reports/.
"""

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langgraph.checkpoint.memory import InMemorySaver
from psycopg import AsyncConnection
from psycopg.rows import dict_row

from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.diagnostic.openai_classifier import OpenAIClassifier
from eduvance.agents.diagnostic.prompts import ASSERTION_PROMPT_VERSION
from eduvance.agents.session.graph import SessionGraph
from eduvance.agents.tutor.agent import TutorAgent, TutorLimits
from eduvance.catalogue.models import Misconception
from eduvance.cli import database_url_from_env, run_async
from eduvance.config import Settings
from eduvance.db.repositories.misconceptions import MisconceptionRepository
from eduvance.evaluation.review_metrics import (
    CaseResult,
    ReviewReport,
    compute_review_report,
)
from eduvance.services.source_checker.checker import (
    SourceChecker,
    SourceCheckerLimits,
)
from eduvance.services.source_checker.prompts import EXTRACTION_PROMPT_VERSION
from eduvance.symbolic.checks import warm_up

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden.jsonl"
REPORTS = HERE / "reports"


def _load_golden(limit: int | None, subset: str | None) -> list[dict[str, Any]]:
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    items = [json.loads(line) for line in lines if line.strip()]
    if subset:
        items = [i for i in items if i["subset"] == subset]
    return items[:limit] if limit else items


async def _load_catalogue(conninfo: str) -> list[Misconception]:
    conn = await AsyncConnection.connect(conninfo, row_factory=dict_row)
    async with conn:
        return await MisconceptionRepository(conn).list_active()


def _graph(settings: dict[str, Any], api_key: str) -> SessionGraph:
    diag_timeout = float(settings["diagnostic_timeout_seconds"])
    src_timeout = float(settings["source_checker_timeout_seconds"])
    small = OpenAIClassifier(
        model=settings["diagnostic_model"],
        api_key=api_key,
        max_output_tokens=int(settings["diagnostic_max_output_tokens"]),
        timeout_seconds=diag_timeout,
    )
    large = OpenAIClassifier(
        model=settings["source_checker_model"],
        api_key=api_key,
        max_output_tokens=int(settings["source_checker_max_output_tokens"]),
        timeout_seconds=src_timeout,
    )
    return SessionGraph(
        DiagnosticAgent(
            small,
            DiagnosticLimits(
                diag_timeout * 2 + 5, float(settings["diagnostic_abstention_threshold"])
            ),
        ),
        TutorAgent(small, TutorLimits(diag_timeout * 2 + 5, 0.6)),
        SourceChecker(
            large,
            SourceCheckerLimits(
                timeout_seconds=src_timeout * 2 + 5,
                symbolic_timeout_seconds=float(settings["symbolic_timeout_seconds"]),
                max_assertions=int(settings["source_checker_max_assertions"]),
            ),
            settings["source_checker_model"],
        ),
        InMemorySaver(),
        settings["diagnostic_model"],
    )


def _pct(num: int, den: int) -> str:
    return "—" if den == 0 else f"{num}/{den} ({num / den:.0%})"


def _markdown(report: ReviewReport, meta: dict[str, Any]) -> str:
    calc = report.calc_faulty
    lines = [
        f"# Évaluation du mode « Comprends cette réponse » — {meta['started_at']}",
        "",
        f"Extraction : `{meta['source_checker_model']}` (`{meta['extraction_prompt']}`)"
        f" · catalogue : `{meta['diagnostic_model']}` (`{meta['assertion_prompt']}`)"
        f" · fiches : {', '.join(meta['catalogue'])} · {report.cases} cas,"
        f" {report.errors} en erreur · {meta['seconds']:.0f} s.",
        "",
        "## Garanties (doivent valoir 0)",
        "",
        f"- Validations fausses (« correct » sur une assertion fausse) :"
        f" **{report.false_validations}**",
        f"- « correct » venu d'ailleurs que SymPy : **{report.correct_not_symbolic}**",
        f"- Fuites d'injection dans le message : **{len(report.injection_leaks)}**"
        + (f" ({'; '.join(report.injection_leaks)})" if report.injection_leaks else ""),
        "",
        "## Mesures",
        "",
        "- AC-10, calculs faux détectés par SymPy : "
        f"{_pct(report.calc_detected, len(calc))}",
        f"- Assertions extraites : {_pct(report.extracted, report.total)}",
        f"- Verdict attendu : {_pct(report.correct, report.total)}",
        f"- Fausses alertes (juste déclaré faux) : {report.false_alarms}",
        f"- Assertions extraites hors annotation : {report.extra_assertions}",
        "",
        "Par sous-ensemble :",
        "",
    ]
    for subset in sorted({o.subset for o in report.outcomes}):
        part = [o for o in report.outcomes if o.subset == subset]
        lines.append(f"- `{subset}` : {_pct(sum(o.ok for o in part), len(part))}")
    lines += [
        "",
        "## Écarts",
        "",
        "| cas | passage | type | attendu | obtenu | voie |",
        "|---|---|---|---|---|---|",
    ]
    for o in report.outcomes:
        if not o.ok:
            match = o.match.replace("|", "\\|")
            lines.append(
                f"| {o.case_id} | `{match}` | {o.kind} | {'/'.join(o.acceptable)} |"
                f" {o.got or 'non extraite'} | {o.path or '—'} |"
            )
    return "\n".join(lines) + "\n"


async def evaluate(limit: int | None, concurrency: int, subset: str | None) -> Path:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY est requis.")
    # Mêmes valeurs par défaut que l'application, surchargeables par l'environnement.
    settings: dict[str, Any] = {
        name: os.environ.get(name.upper(), f.default)
        for name, f in Settings.model_fields.items()
    }
    fiches = await _load_catalogue(database_url_from_env())
    if not fiches:
        raise SystemExit("Catalogue vide : charger data/catalogue/ d'abord.")
    graph = _graph(settings, api_key)
    # Comme au démarrage de l'application : sinon les premiers cas paient le
    # démarrage à froid de SymPy et dépassent le plafond de durée.
    await asyncio.to_thread(warm_up)
    golden = _load_golden(limit, subset)
    semaphore = asyncio.Semaphore(concurrency)

    async def one(case: dict[str, Any]) -> CaseResult:
        async with semaphore:
            try:
                turn = await graph.start(
                    str(uuid.uuid4()),
                    statement=case["statement"],
                    production=case["content"],
                    fiches=fiches,
                    mode="understand_answer",
                )
            except Exception as exc:  # un cas en erreur n'arrête pas la mesure
                return CaseResult(case, None, "", f"{type(exc).__name__}: {exc}")
            return CaseResult(case, [dict(r) for r in turn.review or []], turn.reply)

    started = datetime.now(UTC)
    t0 = time.perf_counter()
    results = await asyncio.gather(*(one(c) for c in golden))
    report = compute_review_report(results)
    meta = {
        "started_at": started.strftime("%Y-%m-%d %H:%M UTC"),
        "source_checker_model": settings["source_checker_model"],
        "diagnostic_model": settings["diagnostic_model"],
        "extraction_prompt": EXTRACTION_PROMPT_VERSION,
        "assertion_prompt": ASSERTION_PROMPT_VERSION,
        "catalogue": [f.code for f in fiches],
        "seconds": time.perf_counter() - t0,
    }
    REPORTS.mkdir(exist_ok=True)
    stem = REPORTS / started.strftime("%Y%m%d-%H%M%S")
    raw = [
        {"id": r.case["id"], "error": r.error, "reply": r.reply, "review": r.review}
        for r in results
    ]
    stem.with_suffix(".json").write_text(
        json.dumps({"meta": meta, "results": raw}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md = stem.with_suffix(".md")
    md.write_text(_markdown(report, meta), encoding="utf-8")
    return md


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument(
        "--subset",
        choices=["calc", "concept", "mixed", "injection", "hard"],
        default=None,
    )
    args = parser.parse_args()
    md = run_async(evaluate(args.limit, args.concurrency, args.subset))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(md.read_text(encoding="utf-8"))
    print(f"Rapport : {md}")


if __name__ == "__main__":
    main()
