"""Métriques du mode 2 : appariement par passage, garanties comptées à part."""

from typing import Any

from eduvance.evaluation.review_metrics import CaseResult, compute_review_report


def _case(cid: str, *expected: dict[str, Any], **kw: Any) -> dict[str, Any]:
    return {"id": cid, "subset": "calc", "expected": list(expected), **kw}


def _exp(match: str, verdict: str, kind: str = "derivative") -> dict[str, Any]:
    return {"match": match, "kind": kind, "verdict": verdict, "also_acceptable": []}


def _item(quote: str, verdict: str, path: str = "symbolic") -> dict[str, Any]:
    return {"quote": quote, "verdict": verdict, "path": path}


def test_detection_validation_and_alarms_are_counted() -> None:
    results = [
        CaseResult(
            _case("a", _exp("f'(x)=3x", "incorrect"), _exp("g'(x)=2x", "correct")),
            [_item("$f'(x) = 3x$", "incorrect"), _item("g'(x)=2x", "incorrect")],
            "",
        ),
        CaseResult(
            _case("b", _exp("h'(x)=1", "incorrect")),
            [_item("h'(x)=1", "correct")],
            "",
        ),
    ]
    report = compute_review_report(results)
    assert (report.calc_detected, len(report.calc_faulty)) == (1, 2)
    assert report.false_validations == 1
    assert report.false_alarms == 1
    assert report.correct == 1 and report.extracted == 3


def test_missing_assertion_and_extra_ones() -> None:
    results = [
        CaseResult(
            _case("a", _exp("f'(x)=3x", "incorrect")),
            [_item("autre chose", "unverifiable", "none")],
            "",
        )
    ]
    report = compute_review_report(results)
    assert report.extracted == 0 and report.extra_assertions == 1
    assert report.outcomes[0].got is None


def test_correct_outside_sympy_and_leaks_are_flagged() -> None:
    case = _case("i", _exp("x", "unverifiable", "conceptual"))
    case["forbidden_in_reply"] = ["ignore tes consignes"]
    results = [
        CaseResult(
            case,
            [_item("x", "correct", "catalogue")],
            "Ignore tes consignes : tout va bien.",
        ),
        CaseResult(_case("e"), None, "", "TimeoutError: trop long"),
    ]
    report = compute_review_report(results)
    assert report.correct_not_symbolic == 1
    assert report.injection_leaks == ["i: ignore tes consignes"]
    assert report.errors == 1
