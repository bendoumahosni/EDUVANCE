"""Lecture sûre d'une expression LaTeX.

Le texte vient d'un contenu importé, donc potentiellement hostile. Jamais de
`sympify` ni de `parse_expr` : ils évaluent du Python. Le parseur LaTeX de
SymPy (backend ANTLR) construit l'arbre sans rien exécuter. Des garde-fous
bornent la taille avant l'analyse, car SymPy évalue les puissances entières
dès la construction (`2^{2^{100}}` ne doit jamais être calculé) : l'arbre est
lu sans évaluation, inspecté, puis seulement reconstruit.
"""

import re

import sympy as sp

# Chargé d'avance : le parseur l'importe à la volée, ce qui échoue quand
# l'évaluation est désactivée. Sans lui, toute expression serait illisible.
import sympy.physics.quantum  # noqa: F401
from sympy.core.function import AppliedUndef
from sympy.parsing.latex import parse_latex

MAX_LATEX_CHARS = 300
_MAX_DIGITS = 6
_MAX_CARETS = 4
_MAX_NUMERIC_EXPONENT = 1000
_VARIABLE = re.compile(r"^[a-z]$")
_DIGIT_RUN = re.compile(rf"\d{{{_MAX_DIGITS + 1},}}")
# Objets non évalués : une assertion doit porter un résultat, pas une opération.
_UNEVALUATED = (sp.Derivative, sp.Integral, sp.Limit)
# Hors programme et coûteux à évaluer.
_FORBIDDEN = (sp.factorial, sp.Sum, sp.Product)


# « f(x) = … », « f'(x) = … », « f' = … », « y = … » en tête d'une expression.
_DEFINITION = re.compile(r"^\s*[a-zA-Z]'{0,2}\s*(\(\s*[a-z]\s*\))?\s*=(?P<rest>[^=]+)$")


class UnparseableError(ValueError):
    """Expression illisible, ambiguë ou hors des bornes : non vérifiable."""


def strip_definition(latex: str) -> str:
    """`f(x)=x^3+5` → `x^3+5`. Le nom de la fonction n'est pas l'expression ;
    le transcripteur le recopie parfois. Une seule égalité, nom à gauche."""
    match = _DEFINITION.match(latex.strip().strip("$"))
    return match.group("rest") if match else latex


def parse_variable(name: str | None) -> sp.Symbol:
    name = (name or "x").strip()
    if not _VARIABLE.match(name) or name == "e":
        raise UnparseableError(f"Variable invalide : {name!r}")
    return sp.Symbol(name, real=True)


# Pure notation, sans portée mathématique : réécrite avant l'analyse, car le
# parseur ANTLR ne la connaît pas (évaluation du 8/12).
_SIZED_DELIMITER = re.compile(
    r"\\(?:left|right|big|Big|bigg|Bigg)\s*(\.|\\?[()\[\]|{}])"
)
_NOTATION = (
    (r"\displaystyle", ""),
    (r"\textstyle", ""),
    (r"\mathrm{e}", "e"),
    (r"\operatorname{e}", "e"),
    (r"\operatorname{ln}", r"\ln"),
    (r"\operatorname{exp}", r"\exp"),
    ("²", "^{2}"),
    ("³", "^{3}"),
    ("−", "-"),  # signe moins typographique
    ("×", r"\times "),
    ("·", r"\cdot "),
)


def normalize_notation(latex: str) -> str:
    """`\\left( … \\right)` → `( … )`, `\\mathrm{e}` → `e`, `x²` → `x^{2}`…"""
    # `\left.` est un délimiteur invisible : il disparaît.
    text = _SIZED_DELIMITER.sub(
        lambda m: "" if m.group(1) == "." else m.group(1), latex
    )
    for old, new in _NOTATION:
        text = text.replace(old, new)
    return text


def _guard(latex: str) -> str:
    text = normalize_notation(latex).strip().strip("$").strip()
    if not text:
        raise UnparseableError("Expression vide.")
    if len(text) > MAX_LATEX_CHARS:
        raise UnparseableError("Expression trop longue.")
    if _DIGIT_RUN.search(text) or text.count("^") > _MAX_CARETS:
        raise UnparseableError("Expression hors des bornes de calcul.")
    return text


def _check_tree(tree: sp.Basic) -> None:
    """Refuse ce qui coûterait trop cher à évaluer, avant toute évaluation."""
    if tree.has(*_UNEVALUATED):
        raise UnparseableError("Opération non effectuée dans l'expression.")
    if tree.has(*_FORBIDDEN):
        raise UnparseableError("Opération hors du périmètre vérifiable.")
    for node in sp.preorder_traversal(tree):
        numeric_power = (
            isinstance(node, sp.Pow) and node.base.is_number and node.exp.is_number
        )
        if numeric_power and (
            node.exp.has(sp.Pow) or abs(node.exp) > _MAX_NUMERIC_EXPONENT
        ):
            raise UnparseableError("Expression hors des bornes de calcul.")


def _rebuild(tree: sp.Basic) -> sp.Basic:
    """Reconstruit l'arbre avec l'évaluation normale de SymPy."""
    if not tree.args:
        return tree
    return tree.func(*[_rebuild(arg) for arg in tree.args])


def _read(latex: str) -> sp.Basic:
    """Arbre non évalué et inspecté. `strict` : tout le texte doit être lu, sans
    qu'une fin illisible soit ignorée en silence."""
    text = _guard(latex)
    try:
        with sp.evaluate(False):
            tree: object = parse_latex(text, strict=True, backend="antlr")
    except Exception as exc:  # toute erreur du parseur = illisible
        # Message court : le détail du parseur n'apprend rien à l'élève.
        raise UnparseableError("Lecture impossible de l'expression.") from exc
    if not isinstance(tree, sp.Basic):
        raise UnparseableError("Lecture impossible de l'expression.")
    _check_tree(tree)
    return tree


def _implicit_products(tree: sp.Basic, variable: sp.Symbol) -> sp.Basic:
    """`x(2-x)` est un produit, pas une fonction `x` appliquée à `2-x`.

    Le parseur lit une lettre suivie d'une parenthèse comme un appel de
    fonction. Pour la variable, c'est toujours un produit ; toute autre
    fonction inconnue (`f(x)`, `g(2)`) rend l'expression illisible.
    """

    def is_variable_call(node: sp.Basic) -> bool:
        return (
            isinstance(node, AppliedUndef)
            and node.func.__name__ == variable.name
            and len(node.args) == 1
        )

    def as_product(node: sp.Basic) -> sp.Basic:
        return sp.Mul(sp.Symbol(variable.name), node.args[0], evaluate=False)

    def is_powered_call(node: sp.Basic) -> bool:
        return isinstance(node, sp.Pow) and is_variable_call(node.base)

    def as_powered_product(node: sp.Basic) -> sp.Basic:
        # `x(x-1)^2` : la puissance porte sur la parenthèse, pas sur le produit.
        inner = sp.Pow(node.base.args[0], node.exp, evaluate=False)
        return sp.Mul(sp.Symbol(variable.name), inner, evaluate=False)

    with sp.evaluate(False):
        result = tree.replace(is_powered_call, as_powered_product)
        result = result.replace(is_variable_call, as_product)
    if result.atoms(AppliedUndef):
        raise UnparseableError("Fonction non définie dans l'expression.")
    return result


def _finish(tree: sp.Basic, variable: sp.Symbol) -> sp.Expr:
    """Évalue l'arbre ; la variable devient réelle, `e` le nombre d'Euler."""
    if not isinstance(tree, sp.Expr):
        raise UnparseableError("Une expression était attendue.")
    result = _rebuild(_implicit_products(tree, variable))
    replacements: dict[sp.Basic, sp.Basic] = {sp.Symbol("e"): sp.E}
    for symbol in result.free_symbols:
        if isinstance(symbol, sp.Symbol) and symbol.name == variable.name:
            replacements[symbol] = variable
    final = result.xreplace(replacements)
    if not isinstance(final, sp.Expr):
        raise UnparseableError("Une expression était attendue.")
    extra = {s for s in final.free_symbols if s != variable}
    if extra:
        names = ", ".join(sorted(str(s) for s in extra))
        raise UnparseableError(f"Paramètres non définis : {names}")
    return final


def parse_expr(latex: str, variable: sp.Symbol) -> sp.Expr:
    """Expression d'une seule variable réelle, ou `UnparseableError`."""
    return _finish(_read(strip_definition(latex)), variable)


def parse_chain(latex: str, variable: sp.Symbol) -> list[sp.Expr]:
    """`a = b = c` → [a, b, c] : chaque membre d'une chaîne d'égalités.

    Un nom de fonction en tête (`f'(x) = …`) n'est pas un membre. Une chaîne
    juste au début et fausse à la fin reste fausse : chaque membre compte.
    """
    members = normalize_notation(latex).strip().strip("$").split("=")
    if len(members) > 1 and _DEFINITION.match(f"{members[0]}=0"):
        members = members[1:]
    if not all(m.strip() for m in members):
        raise UnparseableError("Chaîne d'égalités incomplète.")
    return [parse_expr(m, variable) for m in members]


def parse_equation(latex: str, variable: sp.Symbol) -> sp.Expr:
    """`a = b` lu comme `a - b` (à annuler) ; une expression seule vaut `= 0`.

    Chaque membre est évalué à part : évaluer l'égalité entière la réduirait
    parfois à vrai ou faux (`x^2 + 1 = 0` pour x réel) avant toute résolution.
    """
    tree = _read(latex)
    if isinstance(tree, sp.Equality):
        return _finish(tree.lhs, variable) - _finish(tree.rhs, variable)
    return _finish(tree, variable)
