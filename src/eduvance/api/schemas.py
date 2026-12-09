"""Schémas Pydantic de l'API."""

from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    model_validator,
)

from eduvance.catalogue.models import MISCONCEPTION_CODE_PATTERN
from eduvance.twin.models import (
    Event,
    EvidenceKind,
    MasteryState,
    NewEvent,
    Outcome,
)


class HealthResponse(BaseModel):
    status: Literal["ok"]


class EventIn(BaseModel):
    """Preuve à inscrire au journal.

    `id` est fourni par l'émetteur : c'est la clé d'idempotence. Rejouer une
    requête après une coupure réseau ne crée pas de doublon.
    """

    model_config = ConfigDict(extra="forbid")

    id: UUID
    student_id: UUID
    occurred_at: AwareDatetime
    kind: EvidenceKind
    outcome: Outcome | None = None
    notion_id: str = Field(min_length=1, max_length=64)
    misconception: str | None = Field(default=None, pattern=MISCONCEPTION_CODE_PATTERN)
    payload: dict[str, JsonValue] = Field(default_factory=dict)
    source: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        if self.kind is EvidenceKind.DISPUTE:
            if self.outcome is not None:
                raise ValueError("Une contestation n'a pas d'issue (outcome).")
        elif self.outcome is None:
            raise ValueError("L'issue (outcome) est requise pour ce type de preuve.")
        if self.misconception is not None and self.outcome is Outcome.SUCCESS:
            raise ValueError("Une conception erronée exclut un succès.")
        return self

    def to_domain(self) -> NewEvent:
        return NewEvent(
            id=self.id,
            student_id=self.student_id,
            occurred_at=self.occurred_at,
            kind=self.kind,
            outcome=self.outcome,
            notion_id=self.notion_id,
            misconception=self.misconception,
            payload=self.payload,
            source=self.source,
        )


class EventOut(BaseModel):
    id: UUID
    seq: int
    recorded_at: datetime
    student_id: UUID
    occurred_at: datetime
    kind: EvidenceKind
    outcome: Outcome | None
    notion_id: str
    misconception: str | None
    payload: dict[str, JsonValue]
    source: str

    @classmethod
    def from_domain(cls, event: Event) -> Self:
        return cls(
            id=event.id,
            seq=event.seq,
            recorded_at=event.recorded_at,
            student_id=event.student_id,
            occurred_at=event.occurred_at,
            kind=event.kind,
            outcome=event.outcome,
            notion_id=event.notion_id,
            misconception=event.misconception,
            payload=event.payload,
            source=event.source,
        )


class EvidenceSummary(BaseModel):
    """Ce sur quoi repose l'estimation, pour pouvoir l'expliquer à l'élève."""

    autonomous_success: float
    autonomous_failure: float
    assisted_count: int
    dispute_count: int
    event_count: int


class NotionMastery(BaseModel):
    """Maîtrise d'une notion. `estimate` et `confidence` ne sont jamais fusionnés."""

    notion_id: str
    estimate: float = Field(ge=0, le=1, description="Maîtrise estimée")
    confidence: float = Field(ge=0, le=1, description="Confiance dans l'estimation")
    evidence: EvidenceSummary
    last_event_at: datetime

    @classmethod
    def from_domain(cls, state: MasteryState) -> Self:
        return cls(
            notion_id=state.notion_id,
            estimate=float(state.estimate),
            confidence=float(state.confidence),
            evidence=EvidenceSummary(
                autonomous_success=float(state.autonomous_success),
                autonomous_failure=float(state.autonomous_failure),
                assisted_count=state.assisted_count,
                dispute_count=state.dispute_count,
                event_count=state.event_count,
            ),
            last_event_at=state.last_event_at,
        )


class EvidenceOut(BaseModel):
    """Une preuve du jumeau, telle que l'élève peut la relire et la contester.

    Aucune confiance ni score par preuve : le jumeau affiche maîtrise et
    confiance au niveau de la notion, jamais fusionnées (invariant 8).
    """

    id: UUID
    occurred_at: datetime
    kind: str
    outcome: Literal["success", "failure"] | None
    misconception: str | None
    fiche_title: str | None
    statement: str | None  # LaTeX
    production: str | None  # LaTeX
    exercise_title: str | None
    disputed: bool
    disputable: bool


class DisputeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    comment: str = Field(default="", max_length=500)


class DisputeOut(BaseModel):
    """Contestation inscrite. `follow_up` : la question supplémentaire."""

    dispute_id: UUID
    disputed_event_id: UUID
    created: bool
    follow_up: str
    # La réponse peut être soumise (séance `answer_dispute`) : la preuve
    # contestée porte une fiche, son énoncé et la production.
    answerable: bool


class TwinOut(BaseModel):
    student_id: UUID
    notions: list[NotionMastery]


class DiagnosticRequest(BaseModel):
    """Production jugée incorrecte, soumise à un exercice connu.

    Aucune donnée identifiante dans `statement` ni `production` : seuls ces
    deux champs partent vers le modèle.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: UUID
    student_id: UUID
    notion_id: str = Field(min_length=1, max_length=64)
    occurred_at: AwareDatetime
    # Bornes de taille : coût d'appel borné (invariant 12).
    statement: str = Field(min_length=1, max_length=4000, description="LaTeX")
    production: str = Field(min_length=1, max_length=4000, description="LaTeX")


class DiagnosisOut(BaseModel):
    label: str
    confidence: float
    abstained: bool
    observed_cues: list[str]
    second_hypothesis: str | None
    alternative_cause: str | None
    discriminating_question: str | None


class DiagnosticOut(BaseModel):
    event: EventOut
    diagnosis: DiagnosisOut


class SessionStartRequest(BaseModel):
    """Ouvre une séance.

    - `explain_my_error` (« Comprends ton erreur ») : `production` est la
      réponse de l'élève à l'énoncé, obligatoire.
    - `understand_answer` (« Comprends cette réponse ») : `production` est le
      contenu importé (corrigé, réponse d'une autre IA…) ; l'énoncé est
      facultatif. Ce contenu est une donnée, jamais une instruction.
    - `learn_notion` (« Apprends-moi ») : seule `notion_id` compte (une notion
      de `GET /notions`) ; énoncé et production restent vides.
    - `answer_dispute` : réponse à la question supplémentaire d'une
      contestation. `dispute_id` et `production` (la réponse) seulement : la
      séance, la notion, l'énoncé et la production contestée viennent du
      journal. L'identifiant de séance est dérivé de la contestation (une
      seule réponse par contestation) et renvoyé dans la réponse.
    """

    model_config = ConfigDict(extra="forbid")

    session_id: UUID | None = None
    student_id: UUID
    notion_id: str = Field(default="", max_length=64)
    mode: Literal[
        "explain_my_error", "understand_answer", "learn_notion", "answer_dispute"
    ] = "explain_my_error"
    statement: str = Field(default="", max_length=4000, description="LaTeX")
    production: str = Field(default="", max_length=8000, description="LaTeX")
    dispute_id: UUID | None = None

    @model_validator(mode="after")
    def _inputs_match_the_mode(self) -> Self:
        if self.mode == "answer_dispute":
            if self.dispute_id is None:
                raise ValueError("La contestation est obligatoire dans ce mode.")
            if self.session_id is not None or self.statement or self.notion_id:
                raise ValueError(
                    "Séance, notion et énoncé viennent de la contestation."
                )
            if not self.production.strip():
                raise ValueError("La réponse est obligatoire.")
            if len(self.production) > 2000:
                raise ValueError("Réponse trop longue (2000 caractères au plus).")
            return self
        if self.dispute_id is not None:
            raise ValueError("Une contestation ne s'indique qu'en mode answer_dispute.")
        if self.session_id is None:
            raise ValueError("L'identifiant de séance est obligatoire.")
        if not self.notion_id:
            raise ValueError("La notion est obligatoire.")
        if self.mode == "explain_my_error" and not self.statement.strip():
            raise ValueError("L'énoncé est obligatoire pour « Comprends ton erreur ».")
        if self.mode != "learn_notion" and not self.production.strip():
            raise ValueError("La production est obligatoire dans ce mode.")
        return self


class SessionAnswerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str = Field(min_length=1, max_length=2000)


class FicheOut(BaseModel):
    code: str
    title: str


class AssertionReviewOut(BaseModel):
    """Verdict d'un passage du contenu importé, avec sa preuve (cahier §8.3).

    `subject`, `claimed` et `computed` sont du LaTeX écrit par SymPy. Pas de
    confiance affichée : un verdict « correct » ne vient que du calcul.
    """

    quote: str
    kind: str
    verdict: Literal["correct", "incorrect", "incomplete", "unverifiable"]
    path: Literal["symbolic", "catalogue", "none"]
    reason: str
    subject: str | None
    claimed: str | None
    computed: str | None
    fiche: FicheOut | None


class ExerciseOut(BaseModel):
    id: str
    title: str
    statement: str  # LaTeX
    check_kind: Literal["derivative", "expression", "choice"]
    choices: list[str]


class CitationOut(BaseModel):
    ref: str
    label: str


class NotionOut(BaseModel):
    id: str
    title: str


class SessionTurnOut(BaseModel):
    """Ce que voit l'élève : une seule voix, sans étiquette ni confiance.

    Le diagnostic et le verdict restent au journal, consultables via le jumeau.
    En mode « Comprends cette réponse », `review` porte un verdict par passage.
    """

    session_id: UUID
    status: Literal["awaiting_answer", "closed"]
    message: str
    review: list[AssertionReviewOut] | None = None
    # Mode « Apprends-moi » : exercice en cours (jamais sa réponse) et passages
    # du cours sur lesquels l'explication s'appuie.
    exercise: ExerciseOut | None = None
    citations: list[CitationOut] | None = None
