"""Coût, consommation et latence par séance (AC-12, AC-13).

Le coût est cumulé tour après tour : c'est lui que le plafond dur compare
au budget. Rien de cela n'est jamais montré à l'élève (cahier §11.6).

Revision ID: 0006_session_usage
Revises: 0005_course_chunks
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0006_session_usage"
down_revision: str | None = "0005_course_chunks"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE sessions
            ADD COLUMN cost_eur         numeric(12, 6) NOT NULL DEFAULT 0
                                        CHECK (cost_eur >= 0),
            ADD COLUMN model_calls      integer NOT NULL DEFAULT 0
                                        CHECK (model_calls >= 0),
            ADD COLUMN input_tokens     bigint NOT NULL DEFAULT 0,
            ADD COLUMN output_tokens    bigint NOT NULL DEFAULT 0,
            -- AC-13 : latence de la première réponse utile (premier tour).
            ADD COLUMN first_reply_ms   integer CHECK (first_reply_ms >= 0),
            -- Séance terminée par le plafond dur, avec une synthèse.
            ADD COLUMN budget_exhausted boolean NOT NULL DEFAULT false
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE sessions
            DROP COLUMN budget_exhausted,
            DROP COLUMN first_reply_ms,
            DROP COLUMN output_tokens,
            DROP COLUMN input_tokens,
            DROP COLUMN model_calls,
            DROP COLUMN cost_eur
        """
    )
