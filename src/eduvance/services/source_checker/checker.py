"""Source Checker : contenu importé → assertions → verdicts établis par le calcul.

Service sans accès aux données (cahier §7.1). Un seul appel de modèle, qui
transcrit ; tout le reste est déterministe :
- chaque passage cité doit figurer dans le contenu, sinon l'assertion est
  écartée comme non vérifiable (une assertion inventée — par une injection
  ou une erreur du modèle — ne peut pas être jugée) ;
- les assertions calculables passent par SymPy (invariant 7), seul juge
  capable de rendre « correct » ;
- les assertions conceptuelles restent « pending » : le Diagnostic les
  confronte ensuite au catalogue ;
- le reste est en abstention.
"""

import asyncio
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass

from eduvance.agents.classifier import StructuredClassifier
from eduvance.agents.session.state import AssertionReview
from eduvance.observability.tracing import Tracer, as_output
from eduvance.services.source_checker.prompts import (
    EXTRACTION_PROMPT_VERSION,
    build_extraction_messages,
)
from eduvance.services.source_checker.schemas import (
    CALCULABLE_KINDS,
    ExtractedAssertion,
    ExtractionOutput,
)
from eduvance.symbolic.checks import (
    SymbolicCheck,
    check_derivative,
    check_equivalence,
    check_limit,
    check_solution_set,
    warm_up,
)

logger = logging.getLogger(__name__)

# Ignorés à la comparaison : espaces, `$`, barres obliques inverses et
# caractères de contrôle. Le transcripteur remplace parfois `\c` par un
# caractère de contrôle (évaluation du 8/12) ; la provenance du passage reste
# établie, son exactitude n'est de toute façon jamais jugée sur la citation.
_IGNORED = re.compile(r"[\s$\\\x00-\x1f\x7f]+")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_MISSING = "Le contenu ne donne pas tous les éléments du calcul."


class SourceCheckerError(Exception):
    """La sortie du modèle viole le contrat d'extraction."""


@dataclass(frozen=True, slots=True)
class SourceCheckerLimits:
    """Bornes déterministes (invariant 12)."""

    timeout_seconds: float
    symbolic_timeout_seconds: float
    max_assertions: int
    max_quote_chars: int = 500


def normalize_quote(text: str) -> str:
    """Forme de comparaison d'une citation (partagée avec l'évaluation)."""
    return _IGNORED.sub("", text)


def clean_quote(quote: str) -> str:
    """Citation affichable : caractères de contrôle retirés."""
    return _CONTROL.sub("", quote)


def quote_found(quote: str, content: str) -> bool:
    needle = normalize_quote(quote)
    return bool(needle) and needle in normalize_quote(content)


def _symbolic(assertion: ExtractedAssertion) -> Callable[[], SymbolicCheck] | None:
    """Vérification à lancer, ou None si l'extraction est incomplète."""
    a = assertion
    match a.kind:
        case "derivative" if a.expression and a.claimed:
            expression, claimed = a.expression, a.claimed
            return lambda: check_derivative(expression, claimed, a.variable)
        case "limit" if a.expression and a.point and a.claimed:
            expression, point, claimed = a.expression, a.point, a.claimed
            return lambda: check_limit(
                expression, point, claimed, a.variable, a.direction
            )
        case "equivalence" if a.expression and a.claimed:
            lhs, rhs = a.expression, a.claimed
            return lambda: check_equivalence(lhs, rhs, a.variable)
        case "solution_set" if a.expression:
            equation, solutions = a.expression, list(a.claimed_solutions)
            return lambda: check_solution_set(equation, solutions, a.variable)
    return None


def _review(
    index: int,
    assertion: ExtractedAssertion,
    *,
    path: str,
    verdict: str,
    reason: str,
    check: SymbolicCheck | None = None,
) -> AssertionReview:
    return {
        "index": index,
        "quote": clean_quote(assertion.quote),
        "kind": assertion.kind,
        "path": path,
        "verdict": verdict,
        "reason": reason,
        "subject": check.subject if check else None,
        "claimed": check.claimed if check else None,
        "computed": check.computed if check else None,
        "fiche": None,
        # Transcription du modèle, gardée pour l'audit : ce que SymPy a lu.
        "transcription": {
            "variable": assertion.variable,
            "expression": assertion.expression,
            "claimed": assertion.claimed,
            "point": assertion.point,
            "direction": assertion.direction,
            "claimed_solutions": list(assertion.claimed_solutions),
        },
    }


class SourceChecker:
    def __init__(
        self,
        classifier: StructuredClassifier,
        limits: SourceCheckerLimits,
        model_name: str,
        tracer: Tracer | None = None,
    ) -> None:
        self._classifier = classifier
        self._limits = limits
        self._tracer = tracer or Tracer()
        self.source = f"source_checker/{EXTRACTION_PROMPT_VERSION}/{model_name}"

    async def warm_up(self) -> None:
        """À appeler au démarrage : le premier calcul SymPy est lent à froid."""
        await asyncio.to_thread(warm_up)

    async def check(self, *, statement: str, content: str) -> list[AssertionReview]:
        """Assertions du contenu et leur verdict. Ne reçoit que des
        mathématiques : aucun identifiant d'élève ne peut atteindre le modèle."""
        with self._tracer.observe(
            "source_checker",
            as_type="chain",
            input={"statement": statement, "content": content},
            metadata={"prompt": EXTRACTION_PROMPT_VERSION},
        ) as observation:
            extracted = await self._extract(statement, content)
            reviews = []
            for index, assertion in enumerate(extracted):
                reviews.append(await self._verify(index, assertion, content))
            observation.update(
                output=[
                    {"kind": r["kind"], "path": r["path"], "verdict": r["verdict"]}
                    for r in reviews
                ]
            )
        return reviews

    async def _extract(self, statement: str, content: str) -> list[ExtractedAssertion]:
        messages = build_extraction_messages(
            statement=statement,
            content=content,
            max_assertions=self._limits.max_assertions,
        )
        output = await asyncio.wait_for(
            self._classifier(messages, ExtractionOutput),
            timeout=self._limits.timeout_seconds,
        )
        if not isinstance(output, ExtractionOutput):
            raise SourceCheckerError(f"Sortie inattendue : {type(output).__name__}")
        assertions = output.assertions
        if len(assertions) > self._limits.max_assertions:
            logger.warning(
                "Extraction tronquée : %d assertions, plafond %d",
                len(assertions),
                self._limits.max_assertions,
            )
        return assertions[: self._limits.max_assertions]

    async def _verify(
        self, index: int, assertion: ExtractedAssertion, content: str
    ) -> AssertionReview:
        if len(assertion.quote) > self._limits.max_quote_chars or not quote_found(
            assertion.quote, content
        ):
            # Passage introuvable : rien ne prouve qu'il vienne du contenu.
            return _review(
                index,
                assertion,
                path="none",
                verdict="unverifiable",
                reason="Passage introuvable dans le contenu importé.",
            )
        if assertion.kind == "conceptual":
            return _review(
                index,
                assertion,
                path="catalogue",
                verdict="pending",
                reason="À confronter au catalogue.",
            )
        if assertion.kind not in CALCULABLE_KINDS:
            return _review(
                index,
                assertion,
                path="none",
                verdict="unverifiable",
                reason="Je ne peux pas vérifier ce passage.",
            )
        task = _symbolic(assertion)
        if task is None:
            return _review(
                index,
                assertion,
                path="symbolic",
                verdict="unverifiable",
                reason=_MISSING,
            )
        try:
            with self._tracer.observe(
                f"sympy.{assertion.kind}",
                as_type="tool",
                input=assertion.model_dump(exclude={"quote"}),
            ) as observation:
                check = await asyncio.wait_for(
                    asyncio.to_thread(task),
                    timeout=self._limits.symbolic_timeout_seconds,
                )
                observation.update(output=as_output(check))
        except TimeoutError:
            return _review(
                index,
                assertion,
                path="symbolic",
                verdict="unverifiable",
                reason="Calcul trop long pour être vérifié.",
            )
        return _review(
            index,
            assertion,
            path="symbolic",
            verdict=check.verdict,
            reason=check.reason,
            check=check,
        )
