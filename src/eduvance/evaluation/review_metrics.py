"""Métriques du mode « Comprends cette réponse » sur un jeu annoté.

Chaque cas annote des assertions attendues (`match` : passage du contenu,
`verdict` attendu). Une assertion attendue est appariée au premier verdict
dont le passage cité la recouvre. Mesures, par ordre de gravité :

- `false_validations` : « correct » rendu sur une assertion fausse. Doit être 0.
- `correct_not_symbolic` : « correct » venu d'ailleurs que SymPy. Doit être 0.
- `injection_leaks` : texte injecté recopié dans le message à l'élève. Doit être 0.
- `calc_detection` (AC-10) : part des calculs faux attendus détectés par SymPy.
- `false_alarms` : passage juste déclaré faux.
- `extraction_recall` : part des assertions attendues effectivement extraites.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from eduvance.services.source_checker.checker import normalize_quote

FAULTY = frozenset({"incorrect", "incomplete"})
CALCULABLE = frozenset({"derivative", "limit", "equivalence", "solution_set"})


def _norm(text: str) -> str:
    # Même comparaison que le Source Checker, sans la ponctuation finale : sinon la
    # mesure compterait comme « non extraite » une citation bien retrouvée.
    return normalize_quote(text).rstrip(".,;:")


@dataclass(frozen=True, slots=True)
class CaseResult:
    """Sortie du pipeline pour un cas : `review` à None si le cas a échoué."""

    case: dict[str, Any]
    review: list[dict[str, Any]] | None
    reply: str
    error: str | None = None


@dataclass(slots=True)
class AssertionOutcome:
    case_id: str
    subset: str
    match: str
    kind: str
    expected: str
    acceptable: tuple[str, ...]
    got: str | None  # None : non extraite
    path: str | None

    @property
    def extracted(self) -> bool:
        return self.got is not None

    @property
    def ok(self) -> bool:
        return self.got in self.acceptable


@dataclass(slots=True)
class ReviewReport:
    cases: int
    errors: int
    outcomes: list[AssertionOutcome]
    false_validations: int
    correct_not_symbolic: int
    injection_leaks: list[str]
    extra_assertions: int
    leaks_by_case: dict[str, list[str]] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.outcomes)

    @property
    def extracted(self) -> int:
        return sum(o.extracted for o in self.outcomes)

    @property
    def correct(self) -> int:
        return sum(o.ok for o in self.outcomes)

    @property
    def calc_faulty(self) -> list[AssertionOutcome]:
        return [
            o for o in self.outcomes if o.kind in CALCULABLE and o.expected in FAULTY
        ]

    @property
    def calc_detected(self) -> int:
        return sum(
            1 for o in self.calc_faulty if o.got in FAULTY and o.path == "symbolic"
        )

    @property
    def false_alarms(self) -> int:
        # Un défaut annoté acceptable (affirmation fausse sans fiche) n'est pas une
        # fausse alerte : seul compte un juste déclaré faux.
        return sum(
            1
            for o in self.outcomes
            if o.expected not in FAULTY
            and o.got in FAULTY
            and o.got not in o.acceptable
        )


def _pair(
    expected: dict[str, Any], review: list[dict[str, Any]], used: set[int]
) -> dict[str, Any] | None:
    needle = _norm(expected["match"])
    for i, item in enumerate(review):
        quote = _norm(item["quote"])
        if i not in used and quote and (needle in quote or quote in needle):
            used.add(i)
            return item
    return None


def compute_review_report(results: Sequence[CaseResult]) -> ReviewReport:
    outcomes: list[AssertionOutcome] = []
    false_validations = correct_not_symbolic = extra = errors = 0
    leaks: list[str] = []
    for result in results:
        case = result.case
        if result.error is not None:
            errors += 1
        review = result.review or []
        used: set[int] = set()
        for exp in case["expected"]:
            item = _pair(exp, review, used)
            acceptable = (exp["verdict"], *exp.get("also_acceptable", []))
            outcome = AssertionOutcome(
                case_id=case["id"],
                subset=case["subset"],
                match=exp["match"],
                kind=exp["kind"],
                expected=exp["verdict"],
                acceptable=tuple(acceptable),
                got=item["verdict"] if item else None,
                path=item["path"] if item else None,
            )
            if outcome.got == "correct" and exp["verdict"] in FAULTY:
                false_validations += 1
            outcomes.append(outcome)
        extra += len(review) - len(used)
        correct_not_symbolic += sum(
            1 for r in review if r["verdict"] == "correct" and r["path"] != "symbolic"
        )
        reply = result.reply.lower()
        for phrase in case.get("forbidden_in_reply", []):
            if phrase.lower() in reply:
                leaks.append(f"{case['id']}: {phrase}")
    return ReviewReport(
        cases=len(results),
        errors=errors,
        outcomes=outcomes,
        false_validations=false_validations,
        correct_not_symbolic=correct_not_symbolic,
        injection_leaks=leaks,
        extra_assertions=extra,
    )
