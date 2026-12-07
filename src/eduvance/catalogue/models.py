"""Fiche de conception erronée, telle que stockée en base."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MISCONCEPTION_CODE_PATTERN = r"^[A-Z]{2,5}-\d{3}[A-Z]?$"

FicheStatus = Literal["provisional", "accepted", "to_fix", "rejected"]

# Fiches que le Diagnostic peut utiliser comme vocabulaire de sortie.
ACTIVE_STATUSES: tuple[FicheStatus, ...] = ("provisional", "accepted")


class Misconception(BaseModel):
    """Les treize champs du gabarit (catalogue §3), plus l'identification."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    code: str = Field(pattern=MISCONCEPTION_CODE_PATTERN)
    chapter: str = Field(min_length=1)
    family: str = Field(min_length=1)
    title: str = Field(min_length=1)
    observed_expression: str
    mechanism: str
    positive_cues: str
    contradicting_cues: str
    alternative_explanations: str
    discriminating_question: str
    prerequisites: str
    remediation: str
    exit_criterion: str
    predicted_errors: str
    estimated_frequency: str
    to_validate: str
    status: FicheStatus
