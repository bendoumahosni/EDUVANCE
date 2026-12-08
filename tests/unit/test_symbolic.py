"""Vérification symbolique (AC-10) : toute assertion calculable fausse est détectée
par le calcul, jamais par le jugement d'un modèle."""

import time

import pytest

from eduvance.symbolic.checks import (
    check_derivative,
    check_equivalence,
    check_limit,
    check_solution_set,
    warm_up,
)
from eduvance.symbolic.parsing import UnparseableError, parse_expr, parse_variable

# Dérivées fausses typiques du chapitre : chacune doit être détectée.
FALSE_DERIVATIVES = [
    (r"\sin(2x)", r"\cos(2x)"),  # facteur interne oublié
    (r"e^{2x}", r"e^{2x}"),
    (r"\sqrt{x}", r"\frac{1}{\sqrt{x}}"),
    (r"\ln(x^2+1)", r"\frac{1}{x^2+1}"),
    (r"x^3-3x+1", r"3x^2-3x"),
    (r"\frac{1}{x}", r"\frac{1}{x^2}"),  # signe
    (r"(2x+1)^3", r"3(2x+1)^2"),
    (r"x\ln(x)", r"\frac{1}{x}"),  # produit dérivé terme à terme
    (r"\frac{x^2+1}{x-1}", r"\frac{2x}{1}"),  # quotient dérivé terme à terme
    (r"\cos^2(x)", r"-\sin^2(x)"),
]

TRUE_DERIVATIVES = [
    (r"\sin(2x)", r"2\cos(2x)"),
    (r"e^{2x}", r"2e^{2x}"),
    (r"\sqrt{x}", r"\frac{1}{2\sqrt{x}}"),
    (r"\ln(x)", r"\frac{1}{x}"),
    (r"x\ln(x)-x", r"\ln(x)"),
    (r"(x+1)e^{x}", r"(x+2)e^{x}"),
    (r"|x|", r"\frac{x}{|x|}"),
    (r"\frac{x^2+1}{x-1}", r"\frac{x^2-2x-1}{(x-1)^2}"),
]


@pytest.mark.parametrize(("function", "claimed"), FALSE_DERIVATIVES)
def test_every_false_derivative_is_detected(function: str, claimed: str) -> None:
    result = check_derivative(function, claimed, "x")
    assert result.verdict == "incorrect", result
    assert result.computed  # la preuve : la dérivée calculée par SymPy


@pytest.mark.parametrize(("function", "claimed"), TRUE_DERIVATIVES)
def test_true_derivative_is_confirmed(function: str, claimed: str) -> None:
    assert check_derivative(function, claimed, "x").verdict == "correct"


@pytest.mark.parametrize(
    ("expression", "point", "claimed", "direction", "verdict"),
    [
        (r"\frac{\sin(x)}{x}", "0", "1", None, "correct"),
        (r"\frac{\sin(x)}{x}", "0", "0", None, "incorrect"),
        (r"\frac{1}{x}", "0", r"+\infty", "right", "correct"),
        (r"\frac{1}{x}", "0", r"+\infty", "left", "incorrect"),
        (r"\frac{1}{x}", "0", r"+\infty", "both", "incorrect"),  # n'existe pas
        (r"\frac{x^2+1}{x}", r"+\infty", r"+\infty", None, "correct"),
        (r"\frac{2x+1}{x-3}", r"+\infty", "1", None, "incorrect"),
        (r"x e^{-x}", r"+\infty", "0", None, "correct"),
    ],
)
def test_limits(
    expression: str, point: str, claimed: str, direction: str | None, verdict: str
) -> None:
    result = check_limit(expression, point, claimed, "x", direction)  # type: ignore[arg-type]
    assert result.verdict == verdict, result


@pytest.mark.parametrize(
    ("lhs", "rhs", "verdict"),
    [
        (r"(x+1)^2", r"x^2+1", "incorrect"),
        (r"(x+1)^2", r"x^2+2x+1", "correct"),
        (r"\ln(x^2)", r"2\ln(x)", "incorrect"),  # faux pour x < 0
        (r"\sqrt{x^2}", r"x", "incorrect"),
        (r"\sqrt{x^2}", r"|x|", "correct"),
        (r"e^{x+1}", r"e \cdot e^{x}", "correct"),
    ],
)
def test_equivalences(lhs: str, rhs: str, verdict: str) -> None:
    assert check_equivalence(lhs, rhs, "x").verdict == verdict


@pytest.mark.parametrize(
    ("equation", "claimed", "verdict"),
    [
        (r"x^2-4=0", ["2", "-2"], "correct"),
        (r"x^2-4=0", ["2"], "incomplete"),
        (r"x^2-4=0", ["2", "-2", "4"], "incorrect"),
        (r"\ln(x)=0", ["0", "1"], "incorrect"),  # 0 hors du domaine
        (r"\sqrt{x}=-1", ["1"], "incorrect"),  # aucune solution réelle
        (r"x^2+1=0", [], "correct"),
    ],
)
def test_solution_sets(equation: str, claimed: list[str], verdict: str) -> None:
    assert check_solution_set(equation, claimed, "x").verdict == verdict


def test_proof_is_canonical_latex_from_sympy() -> None:
    result = check_derivative(r"\sin(2x)", r"\cos(2x)", "x")
    assert result.computed == r"2 \cos{\left(2 x \right)}"
    assert result.claimed == r"\cos{\left(2 x \right)}"


@pytest.mark.parametrize(
    "latex",
    [
        "__import__('os').system('echo PWNED')",  # jamais évalué
        "x)(",
        r"\frac{d}{dx}x^2",  # opération non effectuée
        r"\int x dx",
        "y + x",  # paramètre non défini
        "",
        "x" * 400,
    ],
)
def test_unreadable_expressions_are_unverifiable(latex: str) -> None:
    result = check_derivative(latex, "0", "x")
    assert result.verdict == "unverifiable"
    assert result.computed is None


def test_huge_numeric_powers_are_refused_before_evaluation() -> None:
    start = time.perf_counter()
    for latex in [r"2^{2^{2^{2^{100}}}}", r"10^{10^{10}}", r"9^{99999}", "1234567"]:
        assert check_derivative(latex, "0", "x").verdict == "unverifiable"
    assert time.perf_counter() - start < 5


def test_e_is_euler_number_and_variable_is_real() -> None:
    x = parse_variable("x")
    assert parse_expr(r"e^{x}", x).free_symbols == {x}
    with pytest.raises(UnparseableError):
        parse_variable("e")
    with pytest.raises(UnparseableError):
        parse_variable("xx")


@pytest.mark.parametrize(
    ("latex", "expected"),
    [
        ("x(2-x)", "x*(2 - x)"),
        ("2x(x-1)^2", "2*x*(x - 1)**2"),  # la puissance porte sur la parenthèse
        ("x^2(x+1)", "x**2*(x + 1)"),
    ],
)
def test_variable_before_parenthesis_is_a_product(latex: str, expected: str) -> None:
    x = parse_variable("x")
    assert str(parse_expr(latex, x)) == expected


def test_product_form_of_derivative_is_recognized() -> None:
    assert check_derivative("x^2e^{-x}", "x(2-x)e^{-x}", "x").verdict == "correct"


def test_undefined_function_is_unreadable() -> None:
    with pytest.raises(UnparseableError):
        parse_expr("f(x)+1", parse_variable("x"))


@pytest.mark.parametrize(
    ("latex", "expected"),
    [
        ("f(x)=x^3+5", "x**3 + 5"),
        ("f'(x)=3x^2", "3*x**2"),
        ("y = 2x-1", "2*x - 1"),
    ],
)
def test_function_name_prefix_is_ignored(latex: str, expected: str) -> None:
    assert str(parse_expr(latex, parse_variable("x"))) == expected


def test_equations_keep_both_sides() -> None:
    assert check_solution_set("x^2=4", ["2", "-2"], "x").verdict == "correct"


def test_every_member_of_an_equality_chain_counts() -> None:
    right = check_derivative("x^2e^{-x}", r"2xe^{-x}-x^2e^{-x}=x(2-x)e^{-x}", "x")
    assert right.verdict == "correct"
    wrong_at_end = check_derivative("(x^2+1)^3", r"3(x^2+1)^2\times 2x=6x(x^2+1)", "x")
    assert wrong_at_end.verdict == "incorrect"
    assert wrong_at_end.claimed == r"6 x \left(x^{2} + 1\right)"  # le membre faux


@pytest.mark.parametrize(
    ("latex", "expected"),
    [
        (r"\left(x+1\right)^2", "(x + 1)**2"),
        (r"\left|x\right|", "Abs(x)"),
        (r"\mathrm{e}^{x}", "exp(x)"),
        (r"\operatorname{ln}(x)", "log(x)"),
        (r"\displaystyle\frac{1}{x}", "1/x"),
        ("x²−1", "x**2 - 1"),
    ],
)
def test_pure_notation_is_normalized(latex: str, expected: str) -> None:
    assert str(parse_expr(latex, parse_variable("x"))) == expected


def test_warm_up_runs_the_real_checks() -> None:
    # Le préchauffage passe par les vraies fonctions : s'il échouait, le démarrage
    # de l'application échouerait avec lui, pas le premier élève.
    warm_up()
