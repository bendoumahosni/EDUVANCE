"""Synchronisation des jeux d'évaluation vers les datasets Langfuse."""

import json
from pathlib import Path
from typing import Any

import pytest
from evals.langfuse_datasets import (
    DATASETS,
    DatasetSpec,
    IdentifyingDataError,
    load_items,
    sync,
)


class RecordingClient:
    def __init__(self) -> None:
        self.datasets: list[str] = []
        self.items: dict[str, dict[str, Any]] = {}

    def create_dataset(self, *, name: str, description: str, metadata: Any) -> None:
        self.datasets.append(name)

    def create_dataset_item(self, **kwargs: Any) -> None:
        self.items[kwargs["id"]] = kwargs  # même id : mise à jour (upsert)


def test_the_three_eval_sets_are_published_with_stable_ids() -> None:
    client = RecordingClient()
    counts = sync(client, DATASETS)
    assert counts == {
        "eduvance/diagnostic-golden": 40,
        "eduvance/source-checker-golden": 46,
        "eduvance/rag-questions": 30,
    }
    first = client.items["eduvance/diagnostic-golden/g01"]
    assert first["dataset_name"] == "eduvance/diagnostic-golden"
    assert first["expected_output"] == {"label": "DER-001"}
    assert first["metadata"]["fiche"] == "DER-001"  # filtrage par fiche

    sync(client, DATASETS)  # relancer ne duplique rien
    assert len(client.items) == sum(counts.values())


def test_an_identifying_case_blocks_the_whole_sync(tmp_path: Path) -> None:
    path = tmp_path / "golden.jsonl"
    path.write_text(
        json.dumps({"id": "x", "question": "écrire à eleve@example.com"}) + "\n",
        encoding="utf-8",
    )
    spec = DatasetSpec(
        "t", "t", path, lambda c: ({"question": c["question"]}, None, {})
    )
    with pytest.raises(IdentifyingDataError):
        load_items(spec)
    client = RecordingClient()
    with pytest.raises(IdentifyingDataError):
        sync(client, [DATASETS[2], spec])
    assert client.items == {}  # rien n'est parti
