"""Corpus de cours découpé en passages, pour le RAG (itération 5).

Le RAG ne sert que sur le corpus de cours (invariant 11) : la sélection
d'exercices reste une requête SQL sur métadonnées, pas une recherche ici.

Revision ID: 0005_course_chunks
Revises: 0004_session_modes
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005_course_chunks"
down_revision: str | None = "0004_session_modes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute(
        """
        CREATE TABLE course_chunks (
            -- « document#section/position » : stable tant que le corpus ne change pas.
            id              text PRIMARY KEY,
            chapter         text NOT NULL,
            document        text NOT NULL,
            document_title  text NOT NULL,
            section         text NOT NULL,
            section_title   text NOT NULL,
            position        integer NOT NULL CHECK (position >= 0),
            -- Texte du passage, en Markdown et LaTeX (invariant 10).
            content         text NOT NULL,
            content_hash    text NOT NULL,
            -- Les vecteurs de deux modèles ne se comparent pas : le modèle est noté.
            embedding_model text NOT NULL,
            embedding       vector(1536) NOT NULL,
            updated_at      timestamptz NOT NULL DEFAULT now(),
            UNIQUE (document, section, position)
        )
        """
    )
    op.execute(
        "CREATE INDEX course_chunks_embedding_idx ON course_chunks"
        " USING hnsw (embedding vector_cosine_ops)"
    )
    op.execute("CREATE INDEX course_chunks_chapter_idx ON course_chunks (chapter)")


def downgrade() -> None:
    op.execute("DROP TABLE course_chunks")
