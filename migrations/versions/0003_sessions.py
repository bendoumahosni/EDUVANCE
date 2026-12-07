"""Séances : rattachement d'un fil de conversation à un élève.

L'état de la séance (graphe LangGraph) vit dans les tables du checkpointer,
créées par `AsyncPostgresSaver.setup()`. Cette table garde ce que le graphe
ne doit jamais contenir : l'identifiant de l'élève (invariant 5).

Revision ID: 0003_sessions
Revises: 0002_misconceptions
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0003_sessions"
down_revision: str | None = "0002_misconceptions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE sessions (
            id          uuid PRIMARY KEY,
            student_id  uuid        NOT NULL,
            notion_id   text        NOT NULL,
            mode        text        NOT NULL CHECK (mode IN ('explain_my_error')),
            status      text        NOT NULL CHECK (status IN (
                            'awaiting_answer', 'closed')),
            created_at  timestamptz NOT NULL DEFAULT now(),
            updated_at  timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute("CREATE INDEX idx_sessions_student ON sessions (student_id, created_at)")


def downgrade() -> None:
    op.execute("DROP TABLE sessions")
