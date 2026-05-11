"""aiosqlite-backed ExerciseRepository."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from ..course.visibility import is_window_visible
from ..exercise.utils import assign_persona_names, assign_persona_names_for_ta_topics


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
    ta_topics_json: str = "[]"
    mode: str | None = None
    focus: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True
    persona_names: str | None = None
    created_by_user_id: str | None = None
    target_user_id: str | None = None
    exercise_uid: str | None = None
    slug: str | None = None
    course_run_id: int | None = None
    module_id: int | None = None
    status: str = "available"
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None
    objective_ids_json: str = "[]"
    objective_success_criteria_json: str = "{}"
    completion_criteria: str | None = None
    hidden_tests: str | None = None
    hidden_test_language: str | None = None


@dataclass(frozen=True)
class CustomExerciseRecord:
    exercise: Exercise
    interacted: bool


@dataclass(frozen=True)
class ExerciseVisibilityRecord:
    exercise: Exercise
    visible: bool
    reason: str


_SELECT_COLS = (
    "id, exercise_uid, slug, course_run_id, module_id,"
    " kind, title, description, manager_prompt, topics, ta_topics_json, is_active,"
    " status, available_from, available_until, archived_at, objective_ids_json,"
    " objective_success_criteria_json, completion_criteria, hidden_tests,"
    " hidden_test_language, created_at, updated_at,"
    " mode, focus, starter_code, starter_code_language, allow_student_reset, persona_names,"
    " created_by_user_id, target_user_id"
)


def _row_to_exercise(row: tuple) -> Exercise:
    return Exercise(
        id=row[0],
        kind=row[5],
        title=row[6],
        description=row[7],
        manager_prompt=row[8],
        topics=row[9],
        ta_topics_json=row[10] if len(row) > 10 and row[10] is not None else "[]",
        is_active=bool(row[11]),
        created_at=row[21],
        updated_at=row[22],
        mode=row[23] if len(row) > 23 else None,
        focus=row[24] if len(row) > 24 else None,
        starter_code=row[25] if len(row) > 25 else None,
        starter_code_language=row[26] if len(row) > 26 else None,
        allow_student_reset=bool(row[27]) if len(row) > 27 else True,
        persona_names=row[28] if len(row) > 28 else None,
        created_by_user_id=row[29] if len(row) > 29 else None,
        target_user_id=row[30] if len(row) > 30 else None,
        exercise_uid=row[1],
        slug=row[2],
        course_run_id=row[3],
        module_id=row[4],
        status=row[12],
        available_from=row[13],
        available_until=row[14],
        archived_at=row[15],
        objective_ids_json=row[16],
        objective_success_criteria_json=row[17],
        completion_criteria=row[18],
        hidden_tests=row[19],
        hidden_test_language=row[20],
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
        ta_topics_json: str = "[]",
        mode: str | None = None,
        focus: str | None = None,
        starter_code: str | None = None,
        starter_code_language: str | None = None,
        allow_student_reset: bool = True,
        persona_names: str | None = None,
        exercise_uid: str | None = None,
        slug: str | None = None,
        course_run_id: int | None = None,
        module_id: int | None = None,
        status: str = "available",
        available_from: str | None = None,
        available_until: str | None = None,
        archived_at: str | None = None,
        objective_ids_json: str = "[]",
        objective_success_criteria_json: str = "{}",
        completion_criteria: str | None = None,
        hidden_tests: str | None = None,
        hidden_test_language: str | None = None,
    ) -> Exercise:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO exercises"
            " (exercise_uid, slug, course_run_id, module_id, kind, title, description,"
            "  manager_prompt, topics, ta_topics_json, is_active, status, available_from, available_until,"
            "  archived_at, objective_ids_json, objective_success_criteria_json,"
            "  completion_criteria, hidden_tests, hidden_test_language, created_at, updated_at,"
            "  mode, focus, starter_code, starter_code_language, allow_student_reset, persona_names)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exercise_uid, slug, course_run_id, module_id, kind, title, description,
                manager_prompt, topics, ta_topics_json, status, available_from, available_until,
                archived_at, objective_ids_json, objective_success_criteria_json,
                completion_criteria, hidden_tests, hidden_test_language, now, now, mode,
                focus, starter_code, starter_code_language, int(allow_student_reset),
                persona_names,
            ),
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
        ta_topics_json: str = "[]",
        mode: str | None = None,
        focus: str | None = None,
        starter_code: str | None = None,
        starter_code_language: str | None = None,
        persona_names: str | None = None,
        created_by_user_id: str,
        target_user_id: str,
        objective_ids_json: str = "[]",
        objective_success_criteria_json: str = "{}",
        completion_criteria: str | None = None,
        hidden_tests: str | None = None,
        hidden_test_language: str | None = None,
    ) -> Exercise:
        """Create an exercise scoped to a specific user (always active)."""
        if persona_names is None:
            if kind == "ta_office_hours":
                persona_names = assign_persona_names_for_ta_topics(ta_topics_json)
            else:
                persona_names = assign_persona_names(topics)
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO exercises"
            " (kind, title, description, manager_prompt, topics, ta_topics_json, is_active, status,"
            "  objective_ids_json, objective_success_criteria_json, completion_criteria,"
            "  hidden_tests, hidden_test_language, created_at, updated_at,"
            "  mode, focus, starter_code, starter_code_language, persona_names,"
            "  created_by_user_id, target_user_id)"
            " VALUES (?, ?, ?, ?, ?, ?, 1, 'available', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                kind, title, description, manager_prompt, topics, ta_topics_json, objective_ids_json,
                objective_success_criteria_json, completion_criteria, hidden_tests,
                hidden_test_language, now, now, mode, focus, starter_code,
                starter_code_language, persona_names, created_by_user_id, target_user_id,
            ),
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

    async def list_by_course_run(self, course_run_id: int) -> list[Exercise]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises"
            " WHERE course_run_id = ? AND target_user_id IS NULL ORDER BY module_id, slug, id",
            (course_run_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def update(self, exercise_id: int, **fields) -> Exercise:
        allowed = {
            "title", "description", "manager_prompt", "topics", "ta_topics_json", "mode", "focus",
            "starter_code", "starter_code_language", "is_active", "allow_student_reset",
            "persona_names", "exercise_uid", "slug", "course_run_id", "module_id",
            "status", "available_from", "available_until", "archived_at",
            "objective_ids_json", "objective_success_criteria_json",
            "completion_criteria", "hidden_tests", "hidden_test_language",
        }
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

    async def list_available_by_kind(
        self,
        kind: str,
        *,
        now: datetime,
        user_id: str | None = None,
    ) -> list[Exercise]:
        """Return exercises currently visible through scheduled availability."""
        exercises = await self._list_for_availability(kind, user_id=user_id)
        return [
            exercise for exercise in exercises
            if is_window_visible(
                status=exercise.status,
                available_from=exercise.available_from,
                available_until=exercise.available_until,
                archived_at=exercise.archived_at,
                now=now,
            )[0]
        ]

    async def list_visibility_by_kind(
        self,
        kind: str,
        *,
        now: datetime,
        user_id: str | None = None,
    ) -> list[ExerciseVisibilityRecord]:
        exercises = await self._list_for_availability(kind, user_id=user_id)
        return [
            ExerciseVisibilityRecord(
                exercise=exercise,
                visible=(visible := is_window_visible(
                    status=exercise.status,
                    available_from=exercise.available_from,
                    available_until=exercise.available_until,
                    archived_at=exercise.archived_at,
                    now=now,
                ))[0],
                reason=visible[1],
            )
            for exercise in exercises
        ]

    async def _list_active_by_kind_without_window(
        self,
        kind: str,
        user_id: str | None = None,
    ) -> list[Exercise]:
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

    async def _list_for_availability(
        self,
        kind: str,
        user_id: str | None = None,
    ) -> list[Exercise]:
        if user_id is not None:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM exercises"
                " WHERE kind = ?"
                " AND (target_user_id IS NULL OR (target_user_id = ? AND is_active = 1))"
                " ORDER BY target_user_id IS NOT NULL, id",
                (kind, user_id),
            ) as cur:
                rows = await cur.fetchall()
        else:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM exercises"
                " WHERE kind = ? AND target_user_id IS NULL ORDER BY id",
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
        col_count = len(_SELECT_COLS.split(", "))
        for row in rows:
            exercise = _row_to_exercise(row[:col_count])
            interacted = bool(row[col_count])
            result.append(CustomExerciseRecord(exercise=exercise, interacted=interacted))
        return result
