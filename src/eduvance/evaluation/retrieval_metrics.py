"""Métriques de récupération du RAG : recall@k, hit@k, MRR.

L'unité de pertinence est la **section** (`document#ancre`) : un passage
découpé en plusieurs morceaux compte une seule fois, à son meilleur rang.
Les résultats sont donnés par style de question, pas seulement en moyenne :
une moyenne globale cache exactement la catégorie qui échoue.
"""

from collections.abc import Sequence
from dataclasses import dataclass


def dedupe_sections(refs: Sequence[str]) -> list[str]:
    """Garde chaque section à son premier (meilleur) rang."""
    seen: list[str] = []
    for ref in refs:
        if ref not in seen:
            seen.append(ref)
    return seen


@dataclass(frozen=True, slots=True)
class QuestionResult:
    question_id: str
    style: str
    relevant: frozenset[str]
    ranked: tuple[str, ...]  # sections, dédupliquées, meilleur rang d'abord

    def recall_at(self, k: int) -> float:
        found = self.relevant.intersection(self.ranked[:k])
        return len(found) / len(self.relevant)

    def hit_at(self, k: int) -> bool:
        return bool(self.relevant.intersection(self.ranked[:k]))

    def reciprocal_rank(self, k: int = 10) -> float:
        for rank, ref in enumerate(self.ranked[:k], start=1):
            if ref in self.relevant:
                return 1.0 / rank
        return 0.0


@dataclass(frozen=True, slots=True)
class RetrievalScores:
    count: int
    recall_at_5: float
    hit_at_5: float
    mrr_at_10: float


def score(results: Sequence[QuestionResult]) -> RetrievalScores:
    if not results:
        return RetrievalScores(0, 0.0, 0.0, 0.0)
    n = len(results)
    return RetrievalScores(
        count=n,
        recall_at_5=sum(r.recall_at(5) for r in results) / n,
        hit_at_5=sum(r.hit_at(5) for r in results) / n,
        mrr_at_10=sum(r.reciprocal_rank(10) for r in results) / n,
    )


def score_by_style(results: Sequence[QuestionResult]) -> dict[str, RetrievalScores]:
    styles = sorted({r.style for r in results})
    return {s: score([r for r in results if r.style == s]) for s in styles}
