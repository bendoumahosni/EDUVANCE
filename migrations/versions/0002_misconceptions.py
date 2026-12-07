"""Catalogue des conceptions erronées.

Le Diagnostic lit son vocabulaire ici : passer de 3 à 15 fiches ne modifie
aucune ligne de Python, seulement des lignes de cette table.

Revision ID: 0002_misconceptions
Revises: 0001_twin
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002_misconceptions"
down_revision: str | None = "0001_twin"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE misconceptions (
            code                     text PRIMARY KEY
                                     CHECK (code ~ '^[A-Z]{2,5}-[0-9]{3}[A-Z]?$'),
            chapter                  text NOT NULL,
            family                   text NOT NULL,
            title                    text NOT NULL,
            -- Les treize champs du gabarit (catalogue §3), en texte LaTeX.
            observed_expression      text NOT NULL,
            mechanism                text NOT NULL,
            positive_cues            text NOT NULL,
            contradicting_cues       text NOT NULL,
            alternative_explanations text NOT NULL,
            discriminating_question  text NOT NULL,
            prerequisites            text NOT NULL,
            remediation              text NOT NULL,
            exit_criterion           text NOT NULL,
            predicted_errors         text NOT NULL,
            estimated_frequency      text NOT NULL,
            to_validate              text NOT NULL,
            -- provisional : brouillon utilisé pour développer ;
            -- accepted / to_fix / rejected : verdicts du référent.
            status                   text NOT NULL CHECK (status IN (
                                         'provisional', 'accepted', 'to_fix',
                                         'rejected')),
            updated_at               timestamptz NOT NULL DEFAULT now()
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE misconceptions")
