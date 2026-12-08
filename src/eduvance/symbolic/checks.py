"""Vérifications calculables : dérivée, limite, équivalence, ensemble de solutions.

Chaque fonction est pure, synchrone, et renvoie un `SymbolicCheck` : verdict
établi par le calcul, raison en français, et des écritures LaTeX canoniques
produites par SymPy — jamais recopiées du contenu importé. Domaine : les réels.
"""

from dataclasses import dataclass
from typing import Literal

import sympy as sp

from eduvance.symbolic.parsing import (
    UnparseableError,
    parse_chain,
    parse_equation,
    parse_expr,
    parse_variable,
)

CheckVerdict = Literal["correct", "incorrect", "incomplete", "unverifiable"]
Direction = Literal["left", "right", "both"]

# Points d'essai numériques, quand la simplification symbolique ne conclut pas.
_SAMPLES = (-2.7, -1.3, -0.4, 0.25, 0.6, 1.7, 3.1)
_MIN_AGREEING = 3
_TOLERANCE = 1e-9
_DOES_NOT_EXIST = r"\text{n'existe pas}"
_UNDECIDED = "Le calcul ne permet pas de trancher."
_DIR = {"left": "-", "right": "+", "both": "+-"}


@dataclass(frozen=True, slots=True)
class SymbolicCheck:
    """Résultat d'une vérification. Les champs LaTeX sont écrits par SymPy."""

    verdict: CheckVerdict
    reason: str
    subject: str | None = None  # ce qui est vérifié : fonction, limite, équation
    claimed: str | None = None  # ce que le contenu affirme
    computed: str | None = None  # ce que le calcul établit


def _unverifiable(reason: str) -> SymbolicCheck:
    return SymbolicCheck("unverifiable", reason)


def _numeric(expr: sp.Expr, x: sp.Symbol, value: float) -> complex | None:
    try:
        result = complex(expr.subs(x, value).evalf())
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if result != result or abs(result) == float("inf"):  # NaN ou infini
        return None
    return result


def equal(a: sp.Expr, b: sp.Expr, x: sp.Symbol) -> bool | None:
    """True / False établis par le calcul ; None si le calcul ne tranche pas.

    Simplification symbolique d'abord ; à défaut, essais numériques aux points
    où les deux expressions sont réelles et finies (domaine commun).
    """
    if sp.simplify(a - b) == 0:
        return True
    agreeing = 0
    for value in _SAMPLES:
        va, vb = _numeric(a, x, value), _numeric(b, x, value)
        if va is None or vb is None or abs(va.imag) > _TOLERANCE:
            continue
        if abs(va - vb) > 1e-6 * (1 + abs(va)):
            return False
        agreeing += 1
    return True if agreeing >= _MIN_AGREEING else None


def warm_up() -> None:
    """Paie une fois le démarrage à froid du lecteur LaTeX et de simplify.

    Sans cela, le premier contenu vérifié après un démarrage peut dépasser le
    plafond de durée du calcul et basculer à tort en abstention."""
    check_derivative("x^2", "2x", "x")
    check_limit("\\frac{1}{x}", "\\infty", "0", "x", None)


def check_derivative(
    function: str, claimed: str, variable: str | None
) -> SymbolicCheck:
    try:
        x = parse_variable(variable)
        f = parse_expr(function, x)
        members = parse_chain(claimed, x)
    except UnparseableError as exc:
        return _unverifiable(str(exc))
    derivative = sp.simplify(sp.diff(f, x))
    verdicts = [equal(derivative, g, x) for g in members]
    # Membre affiché : le premier faux s'il y en a un, sinon le résultat final.
    shown = next(
        (g for g, v in zip(members, verdicts, strict=True) if v is False),
        members[-1],
    )
    latex = {
        "subject": sp.latex(f),
        "claimed": sp.latex(shown),
        "computed": sp.latex(derivative),
    }
    if False in verdicts:
        return SymbolicCheck(
            "incorrect", "La dérivée calculée diffère de celle annoncée.", **latex
        )
    if None in verdicts:
        return _unverifiable(_UNDECIDED)
    return SymbolicCheck("correct", "La dérivée annoncée est exacte.", **latex)


def check_equivalence(lhs: str, rhs: str, variable: str | None) -> SymbolicCheck:
    try:
        x = parse_variable(variable)
        a, b = parse_expr(lhs, x), parse_expr(rhs, x)
    except UnparseableError as exc:
        return _unverifiable(str(exc))
    equality = f"{sp.latex(a)} = {sp.latex(b)}"
    difference = f"{sp.latex(a)} - {sp.latex(b)} = {sp.latex(sp.simplify(a - b))}"
    match equal(a, b, x):
        case True:
            return SymbolicCheck(
                "correct",
                "Les deux expressions sont égales.",
                subject=equality,
                claimed=equality,
            )
        case False:
            return SymbolicCheck(
                "incorrect",
                "Les deux expressions ne sont pas égales.",
                subject=equality,
                claimed=equality,
                computed=difference,
            )
        case None:
            return _unverifiable(_UNDECIDED)


def check_limit(
    expression: str,
    point: str,
    claimed: str,
    variable: str | None,
    direction: Direction | None,
) -> SymbolicCheck:
    try:
        x = parse_variable(variable)
        f = parse_expr(expression, x)
        a = parse_expr(point, x)
        c = parse_expr(claimed, x)
    except UnparseableError as exc:
        return _unverifiable(str(exc))
    side = _DIR[direction or "both"]
    if a.is_infinite:
        side = "-" if a == sp.oo else "+"
    subject = sp.latex(sp.Limit(f, x, a, side))
    shown = sp.latex(c)
    try:
        value = sp.limit(f, x, a, side)
    except ValueError:
        # SymPy lève ValueError quand les limites à gauche et à droite diffèrent.
        value = sp.zoo
    if value == sp.zoo:  # infinie, de signes opposés à gauche et à droite
        return SymbolicCheck(
            "incorrect", "Cette limite n'existe pas.", subject, shown, _DOES_NOT_EXIST
        )
    if isinstance(value, (sp.Limit, sp.AccumBounds)) or value.has(sp.Limit):
        return _unverifiable(_UNDECIDED)
    infinite = bool(value.is_infinite or c.is_infinite)
    same = value == c if infinite else sp.simplify(value - c) == 0
    if same:
        return SymbolicCheck(
            "correct", "La limite annoncée est exacte.", subject, shown, sp.latex(value)
        )
    return SymbolicCheck(
        "incorrect", "La limite calculée diffère.", subject, shown, sp.latex(value)
    )


def check_solution_set(
    equation: str, claimed: list[str], variable: str | None
) -> SymbolicCheck:
    try:
        x = parse_variable(variable)
        expr = parse_equation(equation, x)
        proposed = [parse_expr(c, x) for c in claimed]
    except UnparseableError as exc:
        return _unverifiable(str(exc))
    solutions = sp.solveset(expr, x, domain=sp.S.Reals)
    if solutions == sp.S.EmptySet:
        actual: list[sp.Basic] = []
    elif isinstance(solutions, sp.FiniteSet):
        actual = list(solutions)
    else:
        return _unverifiable("L'ensemble des solutions n'est pas fini.")
    latex = {
        "subject": f"{sp.latex(expr)} = 0",
        "claimed": sp.latex(sp.FiniteSet(*proposed)),
        "computed": sp.latex(solutions),
    }

    def same(u: sp.Basic, v: sp.Basic) -> bool:
        return bool(sp.simplify(u - v) == 0)

    if not all(any(same(p, s) for s in actual) for p in proposed):
        return SymbolicCheck(
            "incorrect", "Une valeur proposée ne vérifie pas l'équation.", **latex
        )
    if not all(any(same(p, s) for p in proposed) for s in actual):
        return SymbolicCheck(
            "incomplete", "Des solutions manquent à l'ensemble proposé.", **latex
        )
    return SymbolicCheck("correct", "L'ensemble des solutions est exact.", **latex)
