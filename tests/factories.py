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
from eduvance.observability.budget import BudgetPolicy, charge
from eduvance.observability.tracing import Tracer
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


class MeteredClassifier(ScriptedClassifier):
    """Comme ScriptedClassifier, mais chaque appel passe par le compteur de
    coût, avec une consommation fixe : `tokens` (entrée, sortie)."""

    def __init__(
        self,
        responses: dict[str, dict[str, Any]],
        *,
        model: str = "fake-model",
        max_output_tokens: int = 1000,
        tokens: tuple[int, int] = (1000, 200),
    ) -> None:
        super().__init__(responses)
        self.model = model
        self.max_output_tokens = max_output_tokens
        self.tokens = tokens

    async def __call__(self, messages: Any, schema: Any) -> Any:
        async def call() -> tuple[Any, tuple[int, int] | None]:
            result = await ScriptedClassifier.__call__(self, messages, schema)
            return result, self.tokens

        chars = sum(len(str(m.content)) for m in messages)
        return await charge(self.model, chars, self.max_output_tokens, call)


def session_script(
    *,
    label: str,
    verdict: str = "confirms",
    verdict_confidence: float = 0.9,
    palier: int = 2,
) -> dict[str, dict[str, Any]]:
    return {
        # Mode 1 : rien de vérifiable par le calcul, le Diagnostic prend la main.
        "ExtractionOutput": {"assertions": []},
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
    tracer: Tracer | None = None,
    budget: BudgetPolicy | None = None,
    course: Any = None,
    exercises: Any = None,
) -> SessionGraph:
    """Graphe de séance complet sur un modèle factice ; SymPy est le vrai."""
    return SessionGraph(
        DiagnosticAgent(classifier, DiagnosticLimits(5, 0.5), tracer),
        TutorAgent(
            classifier, TutorLimits(timeout_seconds=5, verdict_threshold=0.6), tracer
        ),
        SourceChecker(
            classifier,
            SourceCheckerLimits(
                timeout_seconds=5,
                symbolic_timeout_seconds=10,
                max_assertions=max_assertions,
            ),
            "fake-model",
            tracer,
        ),
        checkpointer,
        "fake-model",
        tracer,
        budget,
        course,
        exercises,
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


def offline_langfuse(public_key: str, span_exporter: Any, requests: list[Any]) -> Any:
    """Vrai client Langfuse, sans réseau : spans en mémoire, HTTP capté.

    Les scores partent en HTTP (pas en OpenTelemetry) : un transport factice les
    capture dans `requests` et répond aussitôt, au lieu d'attendre un hôte absent.
    Any : types du SDK Langfuse et d'OpenTelemetry, importés paresseusement.
    """
    import httpx
    from langfuse import Langfuse

    from eduvance.observability.tracing import redact

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(207, json={"successes": [], "errors": []})

    return Langfuse(
        public_key=public_key,
        secret_key="sk-lf-offline",
        base_url="http://127.0.0.1:9",  # jamais joint
        span_exporter=span_exporter,
        httpx_client=httpx.Client(transport=httpx.MockTransport(handler)),
        mask=lambda *, data, **_: redact(data),
    )


# --- Mode « Apprends-moi » ---


def learn_script(
    *,
    grounding: list[str] | None = None,
    sufficient: bool = True,
    confidence: float = 0.9,
    hint: str = "Pense à la dérivée de la fonction intérieure.",
) -> dict[str, dict[str, Any]]:
    return {
        "ExplanationOutput": {
            "grounding": grounding if grounding is not None else ["cours#composee"],
            "sufficient": sufficient,
            "message": r"Pour dériver $\sin(u)$, on multiplie $\cos(u)$ par $u'$.",
            "confidence": confidence,
        },
        "HintOutput": {"message": hint},
    }


COURSE_PASSAGES = [
    {
        "ref": "cours#composee",
        "label": "Cours, « Fonction composée »",
        "content": "u'·f'(u)",
    },
    {
        "ref": "cours#composee-usuelles",
        "label": "Cours, « Puissances, racine, sinus »",
        "content": "(sin u)' = u' cos u",
    },
    {
        "ref": "methodes#methode-calcul-derivee",
        "label": "Méthodes, « Calculer »",
        "content": "…",
    },
    {
        "ref": "cours#nombre-derive",
        "label": "Cours, « Nombre dérivé »",
        "content": "f'(a)",
    },
]


class FakeCourseSearch:
    """RAG factice : toujours les mêmes passages, dans le même ordre."""

    def __init__(self, passages: list[dict[str, str]] | None = None) -> None:
        self.passages = passages if passages is not None else COURSE_PASSAGES
        self.queries: list[str] = []

    async def search(self, query: str, *, k: int) -> list[Any]:
        self.queries.append(query)
        return [dict(p) for p in self.passages[:k]]


class InMemoryExerciseSource:
    """Banque en mémoire, même ordre de sélection que la requête SQL."""

    def __init__(self, exercises: list[Any]) -> None:
        self.exercises = exercises

    async def pick(
        self,
        notion_id: str,
        *,
        exclude: Any,
        sections: Any,
        min_difficulty: int,
    ) -> dict[str, Any] | None:
        from eduvance.services.learning import exercise_to_state

        candidates = [
            e
            for e in self.exercises
            if e.notion_id == notion_id
            and e.id not in exclude
            and e.difficulty >= min_difficulty
        ]
        candidates.sort(
            key=lambda e: (not set(e.section_refs) & set(sections), e.difficulty, e.id)
        )
        return exercise_to_state(candidates[0]) if candidates else None

    def check(self, exercise: dict[str, Any], answer: str) -> Any:
        from eduvance.services.exercises.checking import check_answer
        from eduvance.services.learning import exercise_from_state

        result = check_answer(exercise_from_state(exercise), answer)
        return {"verdict": result.verdict, "reason": result.reason}
