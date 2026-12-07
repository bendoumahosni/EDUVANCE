"""Invariant 2 : aucune fiche n'est écrite dans le code.

Un littéral de chaîne qui est exactement un code de fiche (DER-001...) dans
src/ signifierait un catalogue codé en dur : la bascule de 3 à 15 fiches
exigerait alors de modifier du Python.
"""

import ast
import re
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "eduvance"
CODE = re.compile(r"^[A-Z]{2,5}-\d{3}[A-Z]?$")


def test_no_misconception_code_literal_in_source() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and CODE.match(node.value)
            ):
                offenders.append(f"{path.relative_to(SRC)}:{node.lineno} {node.value}")
    assert offenders == []
