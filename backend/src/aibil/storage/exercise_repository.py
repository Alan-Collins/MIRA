"""aiosqlite-backed ExerciseRepository."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite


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

    async def get(self, exercise_id: int) -> Exercise | None:
        async with self._conn.execute(
            "SELECT id, kind, title, description, manager_prompt, topics, is_active, created_at, updated_at,"
            " mode, competence, starter_code, starter_code_language, allow_student_reset, persona_names"
            " FROM exercises WHERE id = ?",
            (exercise_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_exercise(row)

    async def list_by_kind(self, kind: str) -> list[Exercise]:
        async with self._conn.execute(
            "SELECT id, kind, title, description, manager_prompt, topics, is_active, created_at, updated_at,"
            " mode, competence, starter_code, starter_code_language, allow_student_reset, persona_names"
            " FROM exercises WHERE kind = ? ORDER BY id",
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
        await self._conn.execute(
            "UPDATE exercises SET is_active = 0, updated_at = ? WHERE kind = ?",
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

    async def list_active_by_kind(self, kind: str) -> list[Exercise]:
        async with self._conn.execute(
            "SELECT id, kind, title, description, manager_prompt, topics, is_active, created_at, updated_at,"
            " mode, competence, starter_code, starter_code_language, allow_student_reset, persona_names"
            " FROM exercises WHERE kind = ? AND is_active = 1 ORDER BY id",
            (kind,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def delete(self, exercise_id: int) -> None:
        await self._conn.execute("DELETE FROM exercises WHERE id = ?", (exercise_id,))
        await self._conn.commit()

    async def get_active(self, kind: str) -> Exercise | None:
        async with self._conn.execute(
            "SELECT id, kind, title, description, manager_prompt, topics, is_active, created_at, updated_at,"
            " mode, competence, starter_code, starter_code_language, allow_student_reset, persona_names"
            " FROM exercises WHERE kind = ? AND is_active = 1",
            (kind,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_exercise(row)
