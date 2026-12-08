"""Banque d'exercices du chapitre (mode « Apprends-moi »).

Les exercices sont rédigés dans le corpus (`data/corpus/<chapitre>/exercices.md`)
et chargés ici par l'ingestion. Ils sont sélectionnés par une requête SQL sur
leurs métadonnées — notion, difficulté, sections du cours travaillées —, jamais
par le RAG (invariant 11). Énoncés et réponses en LaTeX (invariant 10).

Revision ID: 0007_exercises
Revises: 0006_session_usage
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007_exercises"
down_revision: str | None = "0006_session_usage"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE exercises (
            id              text        NOT NULL,  -- ancre de la section du corpus
            chapter         text        NOT NULL,
            notion_id       text        NOT NULL,
            notion_title    text        NOT NULL,
            title           text        NOT NULL,
            difficulty      smallint    NOT NULL CHECK (difficulty BETWEEN 1 AND 3),
            statement       text        NOT NULL,
            -- Sections du cours travaillées (`cours#composee`) : le lien avec
            -- les passages que le RAG cite dans l'explication.
            section_refs    text[]      NOT NULL,
            misconceptions  text[]      NOT NULL DEFAULT '{}',
            check_kind      text        NOT NULL
                            CHECK (check_kind IN ('derivative', 'expression', 'choice')),
            function_latex  text,
            expected        text        NOT NULL,
            choices         text[]      NOT NULL DEFAULT '{}',
            status          text        NOT NULL DEFAULT 'provisional'
                            CHECK (status IN ('provisional', 'validated', 'retired')),
            content_hash    text        NOT NULL,
            updated_at      timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (chapter, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX idx_exercises_notion ON exercises (chapter, notion_id, difficulty)"
    )
    op.execute("CREATE INDEX idx_exercises_sections ON exercises USING gin (section_refs)")
    # Troisième mode de séance.
    op.execute("ALTER TABLE sessions DROP CONSTRAINT sessions_mode_check")
    op.execute(
        "ALTER TABLE sessions ADD CONSTRAINT sessions_mode_check CHECK (mode IN"
        " ('explain_my_error', 'understand_answer', 'learn_notion'))"
    )


def downgrade() -> None:
    op.execute("DELETE FROM sessions WHERE mode = 'learn_notion'")
    op.execute("ALTER TABLE sessions DROP CONSTRAINT sessions_mode_check")
    op.execute(
        "ALTER TABLE sessions ADD CONSTRAINT sessions_mode_check CHECK (mode IN"
        " ('explain_my_error', 'understand_answer'))"
    )
    op.execute("DROP TABLE exercises")
