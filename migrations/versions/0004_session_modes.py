"""Séances : mode « Comprends cette réponse » (understand_answer).

Revision ID: 0004_session_modes
Revises: 0003_sessions
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004_session_modes"
down_revision: str | None = "0003_sessions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("ALTER TABLE sessions DROP CONSTRAINT sessions_mode_check")
    op.execute(
        "ALTER TABLE sessions ADD CONSTRAINT sessions_mode_check"
        " CHECK (mode IN ('explain_my_error', 'understand_answer'))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM sessions WHERE mode = 'understand_answer'")
    op.execute("ALTER TABLE sessions DROP CONSTRAINT sessions_mode_check")
    op.execute(
        "ALTER TABLE sessions ADD CONSTRAINT sessions_mode_check"
        " CHECK (mode IN ('explain_my_error'))"
    )
