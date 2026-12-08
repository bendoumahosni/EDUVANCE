"""Accès à la banque d'exercices. La sélection est une requête SQL sur
métadonnées (invariant 11) : notion, difficulté, sections du cours."""

from collections.abc import Sequence
from typing import Any

from eduvance.db.pool import DictConnection
from eduvance.services.exercises.bank import Exercise

_COLUMNS = (
    "id, chapter, notion_id, notion_title, title, difficulty, statement, section_refs,"
    " misconceptions, check_kind, function_latex, expected, choices, status"
)


def _exercise(row: dict[str, Any]) -> Exercise:
    return Exercise(
        **{
            **row,
            "section_refs": tuple(row["section_refs"]),
            "misconceptions": tuple(row["misconceptions"]),
            "choices": tuple(row["choices"]),
        }
    )


class ExerciseRepository:
    def __init__(self, conn: DictConnection) -> None:
        self._conn = conn

    async def fingerprints(self, chapter: str) -> dict[str, str]:
        cur = await self._conn.execute(
            "SELECT id, content_hash FROM exercises WHERE chapter = %s", (chapter,)
        )
        return {row["id"]: row["content_hash"] for row in await cur.fetchall()}

    async def upsert(self, exercise: Exercise) -> None:
        await self._conn.execute(
            """
            INSERT INTO exercises (
                id, chapter, notion_id, notion_title, title, difficulty, statement,
                section_refs, misconceptions, check_kind, function_latex, expected,
                choices, status, content_hash
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (chapter, id) DO UPDATE SET
                notion_id = EXCLUDED.notion_id,
                notion_title = EXCLUDED.notion_title,
                title = EXCLUDED.title,
                difficulty = EXCLUDED.difficulty,
                statement = EXCLUDED.statement,
                section_refs = EXCLUDED.section_refs,
                misconceptions = EXCLUDED.misconceptions,
                check_kind = EXCLUDED.check_kind,
                function_latex = EXCLUDED.function_latex,
                expected = EXCLUDED.expected,
                choices = EXCLUDED.choices,
                status = EXCLUDED.status,
                content_hash = EXCLUDED.content_hash,
                updated_at = now()
            """,
            (
                exercise.id,
                exercise.chapter,
                exercise.notion_id,
                exercise.notion_title,
                exercise.title,
                exercise.difficulty,
                exercise.statement,
                list(exercise.section_refs),
                list(exercise.misconceptions),
                exercise.check_kind,
                exercise.function_latex,
                exercise.expected,
                list(exercise.choices),
                exercise.status,
                exercise.content_hash,
            ),
        )

    async def delete_except(self, chapter: str, keep: Sequence[str]) -> int:
        """Retire les exercices disparus du corpus. Les séances passées gardent
        leur trace : l'énoncé est recopié dans l'événement au journal."""
        cur = await self._conn.execute(
            "DELETE FROM exercises WHERE chapter = %s AND NOT (id = ANY(%s))",
            (chapter, list(keep)),
        )
        return cur.rowcount

    async def get(self, chapter: str, exercise_id: str) -> Exercise | None:
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM exercises WHERE chapter = %s AND id = %s",
            (chapter, exercise_id),
        )
        row = await cur.fetchone()
        return _exercise(row) if row else None

    async def notions(self, chapter: str) -> list[tuple[str, str]]:
        """Notions (identifiant, intitulé) qui ont au moins un exercice actif."""
        cur = await self._conn.execute(
            "SELECT DISTINCT notion_id, notion_title FROM exercises"
            " WHERE chapter = %s AND status <> 'retired' ORDER BY notion_id",
            (chapter,),
        )
        return [(row["notion_id"], row["notion_title"]) for row in await cur.fetchall()]

    async def list_for_notion(self, chapter: str, notion_id: str) -> list[Exercise]:
        cur = await self._conn.execute(
            f"SELECT {_COLUMNS} FROM exercises"
            " WHERE chapter = %s AND notion_id = %s AND status <> 'retired'"
            " ORDER BY difficulty, id",
            (chapter, notion_id),
        )
        return [_exercise(row) for row in await cur.fetchall()]

    async def pick(
        self,
        chapter: str,
        notion_id: str,
        *,
        exclude: Sequence[str] = (),
        sections: Sequence[str] = (),
        min_difficulty: int = 1,
    ) -> Exercise | None:
        """Le prochain exercice de la notion : pas encore proposé, de difficulté
        au moins `min_difficulty`, de préférence lié aux sections expliquées,
        puis le plus facile. Déterministe (départage par identifiant)."""
        cur = await self._conn.execute(
            f"""
            SELECT {_COLUMNS} FROM exercises
            WHERE chapter = %(chapter)s
              AND notion_id = %(notion)s
              AND status <> 'retired'
              AND NOT (id = ANY(%(exclude)s))
              AND difficulty >= %(min_difficulty)s
            ORDER BY (section_refs && %(sections)s::text[]) DESC, difficulty, id
            LIMIT 1
            """,
            {
                "chapter": chapter,
                "notion": notion_id,
                "exclude": list(exclude),
                "sections": list(sections),
                "min_difficulty": min_difficulty,
            },
        )
        row = await cur.fetchone()
        return _exercise(row) if row else None
