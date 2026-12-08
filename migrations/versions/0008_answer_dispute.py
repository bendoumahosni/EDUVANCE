"""Séance de réponse à la question supplémentaire d'une contestation.

La réponse est évaluée par le Tuteur au regard de la fiche contestée, dans une
séance dont l'identifiant est dérivé de la contestation.

Revision ID: 0008_answer_dispute
Revises: 0007_exercises
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0008_answer_dispute"
down_revision: str | None = "0007_exercises"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE sessions DROP CONSTRAINT sessions_mode_check")
    op.execute(
        "ALTER TABLE sessions ADD CONSTRAINT sessions_mode_check CHECK (mode IN"
        " ('explain_my_error', 'understand_answer', 'learn_notion',"
        " 'answer_dispute'))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM sessions WHERE mode = 'answer_dispute'")
    op.execute("ALTER TABLE sessions DROP CONSTRAINT sessions_mode_check")
    op.execute(
        "ALTER TABLE sessions ADD CONSTRAINT sessions_mode_check CHECK (mode IN"
        " ('explain_my_error', 'understand_answer', 'learn_notion'))"
    )
