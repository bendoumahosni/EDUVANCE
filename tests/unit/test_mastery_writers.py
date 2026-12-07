"""Invariant 3 : seul le Knowledge Engine écrit dans `mastery` (AC-7).

Vérification statique sur le code source : ne pas désactiver ce test.
"""

import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "eduvance"
MASTERY_REPO = SRC / "db" / "repositories" / "mastery.py"
KNOWLEDGE_ENGINE = SRC / "services" / "knowledge_engine.py"

SQL_WRITE = re.compile(
    r"(INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE)\s+mastery\b", re.IGNORECASE
)
WRITE_METHODS = re.compile(r"\.(upsert_projection|delete_projection)\s*\(")


def _sources() -> list[Path]:
    return sorted(SRC.rglob("*.py"))


def test_only_mastery_repository_contains_sql_writes() -> None:
    offenders = [
        p.relative_to(SRC)
        for p in _sources()
        if p != MASTERY_REPO and SQL_WRITE.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_only_knowledge_engine_calls_mastery_writes() -> None:
    offenders = [
        p.relative_to(SRC)
        for p in _sources()
        if p not in (MASTERY_REPO, KNOWLEDGE_ENGINE)
        and WRITE_METHODS.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_guard_actually_detects_writes() -> None:
    """Le test ci-dessus ne passe pas par accident."""
    assert SQL_WRITE.search(MASTERY_REPO.read_text(encoding="utf-8"))
    assert WRITE_METHODS.search(KNOWLEDGE_ENGINE.read_text(encoding="utf-8"))
