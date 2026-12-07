"""Évalue le Diagnostic sur le jeu de référence et mesure les faux positifs par fiche.

    python -m evals.diagnostic.run [--limit N]

Requiert DATABASE_URL (le catalogue est lu en base, comme en production) et
OPENAI_API_KEY. N'écrit rien dans le journal : seul le graphe est exécuté.
Le rapport est écrit dans evals/diagnostic/reports/.
"""

import argparse
import asyncio
import json
import os
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from psycopg import AsyncConnection
from psycopg.rows import dict_row

from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.diagnostic.openai_classifier import OpenAIClassifier
from eduvance.agents.diagnostic.prompts import PROMPT_VERSION
from eduvance.catalogue.models import Misconception
from eduvance.cli import database_url_from_env, run_async
from eduvance.config import Settings
from eduvance.db.repositories.misconceptions import MisconceptionRepository
from eduvance.evaluation.diagnostic_metrics import (
    DiagnosticReport,
    compute_report,
    resolve_expected,
)

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / "golden.jsonl"
REPORTS = HERE / "reports"


def _load_golden(limit: int | None, subset: str | None) -> list[dict[str, Any]]:
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    items = [json.loads(line) for line in lines if line.strip()]
    for item in items:
        item.setdefault("subset", "base")
    if subset:
        items = [i for i in items if i["subset"] == subset]
    return items[:limit] if limit else items


def _subset_lines(rows: list[dict[str, Any]]) -> list[str]:
    lines = []
    for subset in sorted({r["subset"] for r in rows}):
        part = [r for r in rows if r["subset"] == subset]
        ok = sum(1 for r in part if r["expected"] == r["predicted"])
        lines.append(f"- `{subset}` : {ok}/{len(part)}")
    return lines


async def _load_catalogue(conninfo: str) -> list[Misconception]:
    conn = await AsyncConnection.connect(conninfo, row_factory=dict_row)
    async with conn:
        return await MisconceptionRepository(conn).list_active()


def _pct(value: float | None) -> str:
    return "—" if value is None else f"{value:.0%}"


def _markdown(
    report: DiagnosticReport, meta: dict[str, Any], rows: list[dict[str, Any]]
) -> str:
    lines = [
        f"# Évaluation du Diagnostic — {meta['started_at']}",
        "",
        f"Modèle `{meta['model']}`, invite `{meta['prompt_version']}`, "
        f"seuil d'abstention {meta['abstention_threshold']}, "
        f"catalogue : {', '.join(meta['catalogue'])}.",
        "",
        f"Exactitude : {report.correct}/{report.total} · "
        f"taux `unclassified` : {_pct(report.unclassified_rate)} (AC-5 : 10 à 40 %)",
        "",
        "Par sous-ensemble :",
        "",
        *_subset_lines(rows),
        "",
        "| Étiquette | Attendus | Prédits | VP | FP | FN | Précision | Rappel |"
        " Part de FP (AC-4 < 15 %) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for m in report.per_label:
        lines.append(
            f"| {m.label} | {m.support} | {m.predicted} | {m.true_positives} |"
            f" {m.false_positives} | {m.false_negatives} | {_pct(m.precision)} |"
            f" {_pct(m.recall)} | {_pct(m.false_discovery_rate)} |"
        )
    lines += [
        "",
        "## Erreurs",
        "",
        "| id | sous-ensemble | étiquettes | attendu | prédit | confiance | indices |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        if r["expected"] != r["predicted"]:
            cues = "; ".join(r.get("observed_cues", [])).replace("|", "\\|")
            lines.append(
                f"| {r['id']} | {r['subset']} | {', '.join(r['tags'])} |"
                f" {r['expected']} | {r['predicted']} |"
                f" {r.get('confidence', '—')} | {cues or r.get('error', '')} |"
            )
    return "\n".join(lines) + "\n"


async def evaluate(limit: int | None, concurrency: int, subset: str | None) -> Path:
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise SystemExit("OPENAI_API_KEY est requis.")
    # Mêmes valeurs par défaut que l'application : on évalue ce qui tourne.
    defaults = {name: field.default for name, field in Settings.model_fields.items()}
    model = os.environ.get("DIAGNOSTIC_MODEL", defaults["diagnostic_model"])
    threshold = float(
        os.environ.get(
            "DIAGNOSTIC_ABSTENTION_THRESHOLD",
            defaults["diagnostic_abstention_threshold"],
        )
    )
    max_tokens = int(defaults["diagnostic_max_output_tokens"])
    timeout = float(defaults["diagnostic_timeout_seconds"])

    fiches = await _load_catalogue(database_url_from_env())
    if not fiches:
        raise SystemExit(
            "Catalogue vide : python -m eduvance.catalogue.loader "
            "data/catalogue/derivabilite-provisional.json"
        )
    agent = DiagnosticAgent(
        OpenAIClassifier(
            model=model,
            api_key=api_key,
            max_output_tokens=max_tokens,
            timeout_seconds=timeout,
        ),
        DiagnosticLimits(
            timeout_seconds=timeout * 2 + 5, abstention_threshold=threshold
        ),
    )
    golden = _load_golden(limit, subset)
    semaphore = asyncio.Semaphore(concurrency)

    async def one(item: dict[str, Any]) -> dict[str, Any]:
        async with semaphore:
            row: dict[str, Any] = {
                "id": item["id"],
                "subset": item["subset"],
                "tags": item.get("tags", []),
                "gold": item["expected"],
                "also_acceptable": item.get("also_acceptable", []),
            }
            try:
                d = await agent.run(
                    statement=item["statement"],
                    production=item["production"],
                    fiches=fiches,
                )
            except Exception as exc:  # une erreur compte comme une abstention
                row |= {
                    "predicted": "unclassified",
                    "error": f"{type(exc).__name__}: {exc}",
                }
            else:
                row |= {"predicted": d.label} | d.to_payload()
            row["expected"] = resolve_expected(
                row["gold"], row["predicted"], row["also_acceptable"]
            )
            return row

    started = datetime.now(UTC)
    rows = await asyncio.gather(*(one(item) for item in golden))
    codes = [f.code for f in fiches]
    report = compute_report([(r["expected"], r["predicted"]) for r in rows], codes)
    meta = {
        "started_at": started.strftime("%Y-%m-%d %H:%M UTC"),
        "model": model,
        "prompt_version": PROMPT_VERSION,
        "abstention_threshold": threshold,
        "max_output_tokens": max_tokens,
        "catalogue": codes,
        "golden_size": len(golden),
    }
    REPORTS.mkdir(exist_ok=True)
    stem = REPORTS / started.strftime("%Y%m%d-%H%M%S")
    stem.with_suffix(".json").write_text(
        json.dumps(
            {"meta": meta, "report": asdict(report), "rows": rows},
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    md = stem.with_suffix(".md")
    md.write_text(_markdown(report, meta, rows), encoding="utf-8")
    return md


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--subset", choices=["base", "hard"], default=None)
    args = parser.parse_args()
    md = run_async(evaluate(args.limit, args.concurrency, args.subset))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    print(md.read_text(encoding="utf-8"))
    print(f"Rapport : {md}")


if __name__ == "__main__":
    main()
