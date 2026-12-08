"""Publie les jeux d'évaluation du dépôt comme datasets Langfuse.

    python -m evals.langfuse_datasets            # synchronise les trois jeux
    python -m evals.langfuse_datasets --dry-run  # compte, sans rien envoyer

Le dépôt reste la référence : les fichiers JSONL sont versionnés, Langfuse
n'en garde qu'une copie pour comparer les exécutions. Chaque item a un
identifiant stable (`<dataset>/<id du cas>`) : relancer la synchronisation met
à jour les items au lieu de les dupliquer.

Les cas sont rédigés par le projet, sans élève réel. Par prudence (invariant 5),
un item qui contiendrait un courriel ou un UUID est refusé avant tout envoi.
"""

import argparse
import json
import os
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from eduvance import __version__
from eduvance.cli import setting_from_env
from eduvance.observability.tracing import redact

ROOT = Path(__file__).resolve().parent


@dataclass(frozen=True, slots=True)
class DatasetItem:
    id: str
    # Any : contenu JSON d'un cas d'évaluation, libre par jeu.
    input: dict[str, Any]
    expected_output: Any
    metadata: dict[str, Any]


@dataclass(frozen=True, slots=True)
class DatasetSpec:
    name: str
    description: str
    path: Path
    to_item: Callable[[dict[str, Any]], tuple[dict[str, Any], Any, dict[str, Any]]]


def _diagnostic(case: dict[str, Any]) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    return (
        {"statement": case["statement"], "production": case["production"]},
        {"label": case["expected"]},
        # La fiche attendue en métadonnée : filtrer les résultats par fiche.
        {"fiche": case["expected"], "notion_id": case.get("notion_id")},
    )


def _source_checker(
    case: dict[str, Any],
) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    return (
        {"statement": case["statement"], "content": case["content"]},
        {
            "assertions": case["expected"],
            "forbidden_in_reply": case.get("forbidden_in_reply", []),
        },
        {"subset": case.get("subset")},
    )


def _rag(case: dict[str, Any]) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    return (
        {"question": case["question"]},
        {"relevant": case["relevant"]},
        {"style": case.get("style")},
    )


DATASETS = (
    DatasetSpec(
        "eduvance/diagnostic-golden",
        "Diagnostic : production d'élève → fiche attendue ou unclassified (AC-4/AC-5).",
        ROOT / "diagnostic" / "golden.jsonl",
        _diagnostic,
    ),
    DatasetSpec(
        "eduvance/source-checker-golden",
        "Source Checker : assertions et verdicts attendus (AC-10/AC-14).",
        ROOT / "source_checker" / "golden.jsonl",
        _source_checker,
    ),
    DatasetSpec(
        "eduvance/rag-questions",
        "RAG : question → passages pertinents du cours (recall@5).",
        ROOT / "rag" / "questions.jsonl",
        _rag,
    ),
)


class IdentifyingDataError(ValueError):
    """Un cas d'évaluation contient ce qui ressemble à une donnée identifiante."""


def load_items(spec: DatasetSpec) -> list[DatasetItem]:
    items: list[DatasetItem] = []
    for line in spec.path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        case = json.loads(line)
        input_, expected, metadata = spec.to_item(case)
        item = DatasetItem(
            id=f"{spec.name}/{case['id']}",
            input=input_,
            expected_output=expected,
            metadata={k: v for k, v in metadata.items() if v is not None},
        )
        content = [item.input, item.expected_output, item.metadata]
        if redact(content) != content:
            raise IdentifyingDataError(f"{item.id} : donnée identifiante refusée.")
        items.append(item)
    return items


class DatasetClient(Protocol):
    # Any : types de retour du SDK Langfuse, inutilisés ici.
    def create_dataset(self, *, name: str, description: str, metadata: Any) -> Any: ...

    def create_dataset_item(
        self,
        *,
        dataset_name: str,
        input: Any,
        expected_output: Any,
        metadata: Any,
        id: str,
    ) -> Any: ...


def sync(client: DatasetClient, specs: Iterable[DatasetSpec]) -> dict[str, int]:
    """Crée (ou met à jour) chaque dataset et ses items. Renvoie les effectifs."""
    # Tout lire et vérifier d'abord : rien ne part si un seul cas est refusé.
    loaded = [(spec, load_items(spec)) for spec in specs]
    counts: dict[str, int] = {}
    for spec, items in loaded:
        client.create_dataset(
            name=spec.name,
            description=spec.description,
            metadata={"source": str(spec.path.relative_to(ROOT.parent))},
        )
        for item in items:
            client.create_dataset_item(
                dataset_name=spec.name,
                input=item.input,
                expected_output=item.expected_output,
                metadata=item.metadata | {"release": __version__},
                id=item.id,
            )
        counts[spec.name] = len(items)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]

    if args.dry_run:
        for spec in DATASETS:
            print(f"{spec.name} : {len(load_items(spec))} items")
        return

    public_key = os.environ.get("LANGFUSE_PUBLIC_KEY")
    secret_key = os.environ.get("LANGFUSE_SECRET_KEY")
    if not public_key or not secret_key:
        raise SystemExit("LANGFUSE_PUBLIC_KEY et LANGFUSE_SECRET_KEY sont requis.")
    from langfuse import Langfuse

    client = Langfuse(
        public_key=public_key,
        secret_key=secret_key,
        base_url=setting_from_env("langfuse_base_url"),
        environment=setting_from_env("langfuse_environment"),
    )
    try:
        for name, count in sync(client, DATASETS).items():
            print(f"{name} : {count} items synchronisés")
    finally:
        client.shutdown()


if __name__ == "__main__":
    main()
