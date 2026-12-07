"""AC-7 : le Tuteur ne modifie jamais la maîtrise.

Deux garanties, vérifiées ici :
1. structurelle — le Tuteur et le graphe de séance n'importent rien qui
   donne accès à la base, au journal ou au Knowledge Engine ;
2. comportementale — tout événement issu du Tuteur est `assisted`, et la
   projection ignore `assisted` pour l'estimation comme pour la confiance.
Le test d'intégration `test_sessions_api` le vérifie de bout en bout.
"""

import ast
import uuid
from pathlib import Path

from eduvance.twin.models import EvidenceKind, Outcome
from eduvance.twin.projection import project
from tests.factories import make_event

SRC = Path(__file__).resolve().parents[2] / "src" / "eduvance"
FORBIDDEN = ("eduvance.db", "eduvance.services", "eduvance.twin", "psycopg")


def _imports(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def test_tutor_and_session_graph_have_no_data_access() -> None:
    offenders = []
    for folder in ("agents/tutor", "agents/session"):
        for path in (SRC / folder).rglob("*.py"):
            for name in _imports(path):
                if name.startswith(FORBIDDEN):
                    offenders.append(f"{path.relative_to(SRC)} → {name}")
    assert offenders == []


def test_assisted_evidence_never_moves_estimate_or_confidence() -> None:
    student = uuid.uuid4()
    diagnosis = make_event(
        student_id=student, kind=EvidenceKind.SOLVE, outcome=Outcome.FAILURE, seq=1
    )
    before = project([diagnosis])[0]
    after = project(
        [
            diagnosis,
            make_event(
                student_id=student,
                kind=EvidenceKind.ASSISTED,
                outcome=Outcome.SUCCESS,
                seq=2,
            ),
            make_event(
                student_id=student,
                kind=EvidenceKind.ASSISTED,
                outcome=Outcome.FAILURE,
                seq=3,
            ),
        ]
    )[0]
    assert (after.estimate, after.confidence) == (before.estimate, before.confidence)
    assert after.assisted_count == 2
