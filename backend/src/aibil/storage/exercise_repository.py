"""aiosqlite-backed ExerciseRepository."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from ..exercise.utils import assign_persona_names


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class Exercise:
    id: int
    kind: str
    title: str
    description: str | None
    manager_prompt: str | None
    topics: str | None
    is_active: bool
    created_at: str
    updated_at: str
    mode: str | None = None
    competence: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True
    persona_names: str | None = None
    created_by_user_id: str | None = None
    target_user_id: str | None = None


@dataclass(frozen=True)
class CustomExerciseRecord:
    exercise: Exercise
    interacted: bool


_SELECT_COLS = (
    "id, kind, title, description, manager_prompt, topics, is_active, created_at, updated_at,"
    " mode, competence, starter_code, starter_code_language, allow_student_reset, persona_names,"
    " created_by_user_id, target_user_id"
)


def _row_to_exercise(row: tuple) -> Exercise:
    return Exercise(
        id=row[0],
        kind=row[1],
        title=row[2],
        description=row[3],
        manager_prompt=row[4],
        topics=row[5],
        is_active=bool(row[6]),
        created_at=row[7],
        updated_at=row[8],
        mode=row[9] if len(row) > 9 else None,
        competence=row[10] if len(row) > 10 else None,
        starter_code=row[11] if len(row) > 11 else None,
        starter_code_language=row[12] if len(row) > 12 else None,
        allow_student_reset=bool(row[13]) if len(row) > 13 else True,
        persona_names=row[14] if len(row) > 14 else None,
        created_by_user_id=row[15] if len(row) > 15 else None,
        target_user_id=row[16] if len(row) > 16 else None,
    )


class ExerciseRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create(
        self,
        *,
        kind: str,
        title: str,
        description: str | None = None,
        manager_prompt: str | None = None,
        topics: str | None = None,
        mode: str | None = None,
        competence: str | None = None,
        starter_code: str | None = None,
        starter_code_language: str | None = None,
        allow_student_reset: bool = True,
        persona_names: str | None = None,
    ) -> Exercise:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO exercises"
            " (kind, title, description, manager_prompt, topics, is_active, created_at, updated_at,"
            "  mode, competence, starter_code, starter_code_language, allow_student_reset, persona_names)"
            " VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, title, description, manager_prompt, topics, now, now, mode, competence, starter_code, starter_code_language, int(allow_student_reset), persona_names),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get(row_id)
        assert result is not None
        return result

    async def create_user_exercise(
        self,
        *,
        kind: str,
        title: str,
        description: str | None = None,
        manager_prompt: str | None = None,
        topics: str | None = None,
        mode: str | None = None,
        competence: str | None = None,
        starter_code: str | None = None,
        starter_code_language: str | None = None,
        persona_names: str | None = None,
        created_by_user_id: str,
        target_user_id: str,
    ) -> Exercise:
        """Create an exercise scoped to a specific user (always active)."""
        if persona_names is None:
            persona_names = assign_persona_names(topics)
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO exercises"
            " (kind, title, description, manager_prompt, topics, is_active, created_at, updated_at,"
            "  mode, competence, starter_code, starter_code_language, persona_names,"
            "  created_by_user_id, target_user_id)"
            " VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (kind, title, description, manager_prompt, topics, now, now, mode, competence,
             starter_code, starter_code_language, persona_names, created_by_user_id, target_user_id),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get(row_id)
        assert result is not None
        return result

    async def get(self, exercise_id: int) -> Exercise | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises WHERE id = ?",
            (exercise_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_exercise(row)

    async def list_by_kind(self, kind: str) -> list[Exercise]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises WHERE kind = ? AND target_user_id IS NULL ORDER BY id",
            (kind,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def update(self, exercise_id: int, **fields) -> Exercise:
        allowed = {"title", "description", "manager_prompt", "topics", "mode", "competence", "starter_code", "starter_code_language", "is_active", "allow_student_reset", "persona_names"}
        updates = {k: v for k, v in fields.items() if k in allowed}
        updates["updated_at"] = _now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [exercise_id]
        await self._conn.execute(
            f"UPDATE exercises SET {set_clause} WHERE id = ?",
            values,
        )
        await self._conn.commit()
        result = await self.get(exercise_id)
        assert result is not None
        return result

    async def set_active(self, exercise_id: int, kind: str) -> None:
        now = _now_iso()
        # Only deactivate manager-created (global) exercises, never touch user-scoped ones
        await self._conn.execute(
            "UPDATE exercises SET is_active = 0, updated_at = ? WHERE kind = ? AND target_user_id IS NULL",
            (now, kind),
        )
        await self._conn.execute(
            "UPDATE exercises SET is_active = 1, updated_at = ? WHERE id = ?",
            (now, exercise_id),
        )
        await self._conn.commit()

    async def activate(self, exercise_id: int) -> None:
        now = _now_iso()
        await self._conn.execute(
            "UPDATE exercises SET is_active = 1, updated_at = ? WHERE id = ?",
            (now, exercise_id),
        )
        await self._conn.commit()

    async def list_active_by_kind(self, kind: str, user_id: str | None = None) -> list[Exercise]:
        """Return active exercises visible to the given user.

        Includes global active exercises (target_user_id IS NULL) plus any
        user-scoped active exercises for this specific user.
        """
        if user_id is not None:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM exercises"
                " WHERE kind = ? AND is_active = 1"
                " AND (target_user_id IS NULL OR target_user_id = ?)"
                " ORDER BY target_user_id IS NOT NULL, id",
                (kind, user_id),
            ) as cur:
                rows = await cur.fetchall()
        else:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM exercises"
                " WHERE kind = ? AND is_active = 1 AND target_user_id IS NULL ORDER BY id",
                (kind,),
            ) as cur:
                rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def delete(self, exercise_id: int) -> None:
        await self._conn.execute("DELETE FROM exercises WHERE id = ?", (exercise_id,))
        await self._conn.commit()

    async def get_active(self, kind: str) -> Exercise | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises WHERE kind = ? AND is_active = 1 AND target_user_id IS NULL",
            (kind,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_exercise(row)

    async def list_all_custom_exercises(self) -> list[CustomExerciseRecord]:
        """Return all user-scoped exercises with interacted flag for manager reporting."""
        async with self._conn.execute(
            f"SELECT e.{', e.'.join(_SELECT_COLS.split(', '))},"
            " EXISTS("
            "   SELECT 1 FROM sessions s"
            "   WHERE s.exercise_id = e.id AND s.user_id = e.target_user_id AND s.archived = 0"
            " ) as interacted"
            " FROM exercises e"
            " WHERE e.target_user_id IS NOT NULL"
            " ORDER BY e.created_at DESC",
        ) as cur:
            rows = await cur.fetchall()
        result = []
        for row in rows:
            exercise = _row_to_exercise(row[:17])
            interacted = bool(row[17])
            result.append(CustomExerciseRecord(exercise=exercise, interacted=interacted))
        return result
