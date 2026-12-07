"""Métriques du Diagnostic, calculées **par fiche**, jamais en moyenne globale.

Pour chaque étiquette : faux positifs (la fiche est attribuée à tort), faux
négatifs, précision, rappel. Plus le taux d'abstention `unclassified` (AC-5).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from eduvance.agents.diagnostic.schemas import UNCLASSIFIED


@dataclass(frozen=True, slots=True)
class LabelMetrics:
    label: str
    support: int  # occurrences attendues
    predicted: int
    true_positives: int
    false_positives: int
    false_negatives: int

    @property
    def precision(self) -> float | None:
        return self.true_positives / self.predicted if self.predicted else None

    @property
    def recall(self) -> float | None:
        return self.true_positives / self.support if self.support else None

    @property
    def false_discovery_rate(self) -> float | None:
        """Part des attributions de cette fiche qui sont fausses (AC-4)."""
        return self.false_positives / self.predicted if self.predicted else None


@dataclass(frozen=True, slots=True)
class DiagnosticReport:
    total: int
    correct: int
    unclassified_rate: float
    per_label: tuple[LabelMetrics, ...]


def compute_report(
    pairs: Sequence[tuple[str, str]], labels: Sequence[str]
) -> DiagnosticReport:
    """`pairs` : (attendu, prédit). `labels` : codes du catalogue évalué."""
    if not pairs:
        raise ValueError("Aucune paire à évaluer.")
    all_labels = [*labels, UNCLASSIFIED]
    per_label = []
    for label in all_labels:
        tp = sum(1 for e, p in pairs if e == label and p == label)
        fp = sum(1 for e, p in pairs if e != label and p == label)
        fn = sum(1 for e, p in pairs if e == label and p != label)
        per_label.append(
            LabelMetrics(
                label=label,
                support=sum(1 for e, _ in pairs if e == label),
                predicted=sum(1 for _, p in pairs if p == label),
                true_positives=tp,
                false_positives=fp,
                false_negatives=fn,
            )
        )
    return DiagnosticReport(
        total=len(pairs),
        correct=sum(1 for e, p in pairs if e == p),
        unclassified_rate=sum(1 for _, p in pairs if p == UNCLASSIFIED) / len(pairs),
        per_label=tuple(per_label),
    )


def resolve_expected(
    expected: str, predicted: str, also_acceptable: Sequence[str] = ()
) -> str:
    """Étiquette de référence effective pour un cas à double lecture.

    Certains cas portent deux erreurs, ou relèvent d'une frontière que le
    référent doit trancher : la prédiction est juste si elle est l'une des
    étiquettes défendables. Sinon l'étiquette principale fait foi.
    """
    return predicted if predicted in also_acceptable else expected
