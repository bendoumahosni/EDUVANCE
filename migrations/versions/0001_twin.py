"""Jumeau pédagogique : journal `events` (append-only) et projection `mastery`.

Revision ID: 0001_twin
Revises:
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001_twin"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE events (
            id            uuid PRIMARY KEY,
            -- Ordre d'enregistrement : départage deux événements de même date,
            -- pour que le rejeu soit strictement déterministe.
            seq           bigint GENERATED ALWAYS AS IDENTITY UNIQUE,
            student_id    uuid        NOT NULL,
            occurred_at   timestamptz NOT NULL,
            recorded_at   timestamptz NOT NULL DEFAULT now(),
            kind          text        NOT NULL CHECK (kind IN (
                              'solve', 'explain', 'defend', 'teach',
                              'transfer', 'retention', 'dispute', 'assisted')),
            -- Issue de la preuve. Absente pour une contestation, qui n'est
            -- pas une tentative.
            outcome       text CHECK (outcome IN ('success', 'failure')),
            notion_id     text        NOT NULL,
            -- Code de fiche (DER-001...). Pas de clé étrangère : le journal
            -- garde la trace de ce qui a été affirmé, même si la fiche est
            -- ensuite rejetée du catalogue.
            misconception text,
            payload       jsonb       NOT NULL DEFAULT '{}'::jsonb,
            source        text        NOT NULL,
            CONSTRAINT events_outcome_matches_kind CHECK (
                (kind = 'dispute' AND outcome IS NULL)
                OR (kind <> 'dispute' AND outcome IS NOT NULL)
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX idx_events_student_notion"
        " ON events (student_id, notion_id, occurred_at, seq)"
    )

    # Append-only garanti par la base, pas par la discipline du code :
    # tout UPDATE, DELETE ou TRUNCATE sur le journal échoue.
    op.execute(
        """
        CREATE FUNCTION events_append_only() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Le journal events est append-only (% interdit)', TG_OP
                USING ERRCODE = 'restrict_violation';
        END;
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER events_no_update_delete BEFORE UPDATE OR DELETE ON events"
        " FOR EACH ROW EXECUTE FUNCTION events_append_only()"
    )
    op.execute(
        "CREATE TRIGGER events_no_truncate BEFORE TRUNCATE ON events"
        " FOR EACH STATEMENT EXECUTE FUNCTION events_append_only()"
    )

    # Projection : entièrement recalculable depuis `events`. Seul le
    # Knowledge Engine y écrit.
    op.execute(
        """
        CREATE TABLE mastery (
            student_id          uuid        NOT NULL,
            notion_id           text        NOT NULL,
            -- Maîtrise estimée et confiance : deux champs, jamais fusionnés.
            estimate            numeric(7, 6) NOT NULL
                                CHECK (estimate BETWEEN 0 AND 1),
            confidence          numeric(7, 6) NOT NULL
                                CHECK (confidence BETWEEN 0 AND 1),
            -- Ce qui justifie l'estimation, pour pouvoir l'expliquer à l'élève.
            autonomous_success  numeric(10, 4) NOT NULL,
            autonomous_failure  numeric(10, 4) NOT NULL,
            assisted_count      integer     NOT NULL,
            dispute_count       integer     NOT NULL,
            event_count         integer     NOT NULL,
            last_event_at       timestamptz NOT NULL,
            PRIMARY KEY (student_id, notion_id)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE mastery")
    op.execute("DROP TABLE events")
    op.execute("DROP FUNCTION events_append_only()")
