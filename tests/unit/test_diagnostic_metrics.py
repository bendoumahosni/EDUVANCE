"""Métriques par fiche."""

import pytest

from eduvance.evaluation.diagnostic_metrics import compute_report, resolve_expected


def test_per_label_counts() -> None:
    pairs = [
        ("A", "A"),
        ("A", "unclassified"),
        ("B", "A"),  # faux positif pour A
        ("unclassified", "unclassified"),
        ("unclassified", "B"),  # faux positif pour B
    ]
    report = compute_report(pairs, ["A", "B"])
    by = {m.label: m for m in report.per_label}

    assert report.total == 5 and report.correct == 2
    assert report.unclassified_rate == pytest.approx(2 / 5)
    a = by["A"]
    assert (a.true_positives, a.false_positives, a.false_negatives) == (1, 1, 1)
    assert by["A"].precision == pytest.approx(0.5)
    assert by["A"].false_discovery_rate == pytest.approx(0.5)
    assert by["B"].precision == 0.0 and by["B"].recall == 0.0
    assert by["unclassified"].recall == pytest.approx(0.5)


def test_never_predicted_label_has_undefined_precision() -> None:
    report = compute_report([("A", "unclassified")], ["A"])
    a = report.per_label[0]
    assert a.precision is None and a.false_discovery_rate is None


def test_double_reading_accepts_either_label() -> None:
    assert resolve_expected("DER-009", "DER-005", ["DER-005"]) == "DER-005"
    assert resolve_expected("DER-009", "DER-009", ["DER-005"]) == "DER-009"


def test_double_reading_still_penalizes_other_labels() -> None:
    assert resolve_expected("DER-009", "DER-001", ["DER-005"]) == "DER-009"
    assert resolve_expected("DER-009", "unclassified") == "DER-009"
