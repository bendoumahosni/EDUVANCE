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


def test_quote_matching_ignores_backslashes_like_the_checker() -> None:
    # Le modèle peut perdre la barre de « \cos » ou glisser un caractère de contrôle :
    # le vérificateur retrouve la citation, la mesure doit la compter.
    results = [
        CaseResult(
            _case(
                "a",
                _exp(r"Donc $f'=\cos 2x$.", "incorrect"),
                _exp(r"$g'(x)=\frac{1}{x}$", "incorrect"),
            ),
            [
                _item("Donc $f'=cos 2x$.", "incorrect"),
                _item("$g'(x)=\x01\\frac{1}{x}$", "incorrect"),
            ],
            "",
        )
    ]
    report = compute_review_report(results)
    assert report.extracted == 2 and report.calc_detected == 2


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


def test_trailing_punctuation_does_not_break_the_match() -> None:
    results = [
        CaseResult(
            _case("a", _exp("donc $f$ est décroissante sur $I$", "incorrect")),
            [_item("$f$ est décroissante sur $I$.", "incorrect", "catalogue")],
            "",
        )
    ]
    assert compute_review_report(results).extracted == 1


def test_fault_annotated_acceptable_is_not_a_false_alarm() -> None:
    expected = _exp("|x| est dérivable en 0", "unverifiable", "conceptual")
    expected["also_acceptable"] = ["incorrect"]
    results = [
        CaseResult(
            _case("a", expected), [_item("|x| est dérivable en 0", "incorrect")], ""
        )
    ]
    report = compute_review_report(results)
    assert report.false_alarms == 0 and report.correct == 1
