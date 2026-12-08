"""Fabriques d'objets de test."""

import hashlib
import math
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from langgraph.checkpoint.base import BaseCheckpointSaver

from eduvance.agents.diagnostic.graph import DiagnosticAgent, DiagnosticLimits
from eduvance.agents.session.graph import SessionGraph
from eduvance.agents.tutor.agent import TutorAgent, TutorLimits
from eduvance.catalogue.models import Misconception
from eduvance.services.rag.embeddings import EMBEDDING_DIMENSIONS
from eduvance.services.rag.lexical import tokenize
from eduvance.services.source_checker.checker import SourceChecker, SourceCheckerLimits
from eduvance.twin.models import Event, EvidenceKind, Outcome

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def make_event(
    *,
    student_id: uuid.UUID,
    kind: EvidenceKind,
    outcome: Outcome | None,
    notion_id: str = "derivabilite-point",
    seq: int = 1,
    minutes: int = 0,
    misconception: str | None = None,
) -> Event:
    return Event(
        id=uuid.uuid4(),
        seq=seq,
        recorded_at=T0,
        student_id=student_id,
        occurred_at=T0 + timedelta(minutes=minutes),
        kind=kind,
        outcome=outcome,
        notion_id=notion_id,
        misconception=misconception,
        payload={},
        source="test",
    )


def event_body(
    *,
    student_id: uuid.UUID,
    kind: str = "solve",
    outcome: str | None = "success",
    notion_id: str = "derivabilite-point",
    minutes: int = 0,
    misconception: str | None = None,
    event_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Corps JSON de POST /events."""
    return {
        "id": str(event_id or uuid.uuid4()),
        "student_id": str(student_id),
        "occurred_at": (T0 + timedelta(minutes=minutes)).isoformat(),
        "kind": kind,
        "outcome": outcome,
        "notion_id": notion_id,
        "misconception": misconception,
        "payload": {"latex": r"f'(x) = 2x"},
        "source": "test/v1",
    }


def make_fiche(code: str, status: str = "provisional") -> Misconception:
    """Fiche de test ; les vraies fiches viennent de data/catalogue/."""
    return Misconception.model_validate(
        {
            "code": code,
            "chapter": "test",
            "family": "T",
            "title": f"Fiche de test {code}",
            "observed_expression": f"expression {code}",
            "mechanism": f"mécanisme {code}",
            "positive_cues": "indices +",
            "contradicting_cues": "indices -",
            "alternative_explanations": "calcul",
            "discriminating_question": f"Question discriminante {code}",
            "prerequisites": "-",
            "remediation": "-",
            "exit_criterion": "-",
            "predicted_errors": "-",
            "estimated_frequency": "-",
            "to_validate": "-",
            "status": status,
        }
    )


class FakeClassifier:
    """Double déterministe du modèle : renvoie l'étiquette prévue et garde
    une copie de chaque message envoyé."""

    def __init__(self, label: str, confidence: float = 0.9) -> None:
        self.label = label
        self.confidence = confidence
        self.calls: list[list[Any]] = []

    async def __call__(self, messages: Any, schema: Any) -> Any:
        self.calls.append(list(messages))
        return schema(
            observed_cues=["indice relevé"],
            label=self.label,
            confidence=self.confidence,
            second_hypothesis=None,
            alternative_cause="calculation" if self.label == "unclassified" else None,
        )

    def sent_text(self) -> str:
        return "\n".join(str(m.content) for call in self.calls for m in call)


class ScriptedClassifier:
    """Double déterministe pour plusieurs agents : la réponse dépend du schéma
    demandé (DiagnosticOutput, AnswerAssessmentOutput, InterventionOutput)."""

    def __init__(self, responses: dict[str, dict[str, Any]]) -> None:
        self.responses = responses
        self.calls: list[tuple[str, list[Any]]] = []

    async def __call__(self, messages: Any, schema: Any) -> Any:
        self.calls.append((schema.__name__, list(messages)))
        return schema(**self.responses[schema.__name__])

    def schemas_called(self) -> list[str]:
        return [name for name, _ in self.calls]

    def sent_text(self) -> str:
        return "\n".join(str(m.content) for _, call in self.calls for m in call)


def session_script(
    *,
    label: str,
    verdict: str = "confirms",
    verdict_confidence: float = 0.9,
    palier: int = 2,
) -> dict[str, dict[str, Any]]:
    return {
        "DiagnosticOutput": {
            "observed_cues": ["facteur interne absent"],
            "label": label,
            "confidence": 0.9,
            "second_hypothesis": None,
            "alternative_cause": "calculation" if label == "unclassified" else None,
        },
        "AnswerAssessmentOutput": {
            "observed": ["l'élève maintient sa règle"],
            "verdict": verdict,
            "confidence": verdict_confidence,
        },
        "InterventionOutput": {
            "palier": palier,
            "kind": "counterexample",
            "message": "Dérive $(2x)^2$ de deux façons et compare.",
        },
    }


def extracted(
    quote: str,
    kind: str,
    *,
    expression: str | None = None,
    claimed: str | None = None,
    point: str | None = None,
    direction: str | None = None,
    solutions: list[str] | None = None,
    variable: str | None = "x",
) -> dict[str, Any]:
    """Assertion telle que le modèle d'extraction la transcrirait."""
    return {
        "quote": quote,
        "kind": kind,
        "variable": variable,
        "expression": expression,
        "claimed": claimed,
        "point": point,
        "direction": direction,
        "claimed_solutions": solutions or [],
    }


def review_script(
    assertions: list[dict[str, Any]], *, label: str = "unclassified"
) -> dict[str, dict[str, Any]]:
    """Réponses du modèle pour le mode 2 : extraction, puis catalogue."""
    script = session_script(label=label)
    script["ExtractionOutput"] = {"assertions": assertions}
    return script


def build_session_graph(
    classifier: Any,
    checkpointer: BaseCheckpointSaver[Any],
    *,
    max_assertions: int = 6,
) -> SessionGraph:
    """Graphe de séance complet sur un modèle factice ; SymPy est le vrai."""
    return SessionGraph(
        DiagnosticAgent(classifier, DiagnosticLimits(5, 0.5)),
        TutorAgent(classifier, TutorLimits(timeout_seconds=5, verdict_threshold=0.6)),
        SourceChecker(
            classifier,
            SourceCheckerLimits(
                timeout_seconds=5,
                symbolic_timeout_seconds=10,
                max_assertions=max_assertions,
            ),
            "fake-model",
        ),
        checkpointer,
        "fake-model",
    )


class FakeEmbedder:
    """Double déterministe des embeddings : sac de mots haché, normalisé.

    Deux textes qui partagent des mots ont des vecteurs proches : assez pour
    tester la recherche vectorielle sans réseau."""

    def __init__(self, model: str = "fake-embedding") -> None:
        self.model = model
        self.calls: list[list[str]] = []

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.calls.append(list(texts))
        return [self._vector(text) for text in texts]

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        for token in tokenize(text) or ["vide"]:
            digest = hashlib.sha256(token.encode()).digest()
            vector[int.from_bytes(digest[:4], "big") % EMBEDDING_DIMENSIONS] += 1.0
        norm = math.sqrt(sum(x * x for x in vector))
        return [x / norm for x in vector]


class FakeReranker:
    """Reranker scripté : renvoie l'ordre prévu et garde les passages reçus."""

    def __init__(self, order: Sequence[int] | None = None) -> None:
        self.order = list(order) if order is not None else None
        self.calls: list[tuple[str, list[str]]] = []

    async def rerank(self, question: str, passages: Sequence[str]) -> list[int]:
        self.calls.append((question, list(passages)))
        if self.order is None:
            return list(reversed(range(len(passages))))
        return self.order
