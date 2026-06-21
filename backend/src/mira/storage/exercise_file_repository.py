"""aiosqlite-backed ExerciseFileRepository.

Stores only metadata for per-exercise data files; the bytes live on disk under
``<data_files_dir>/<exercise_id>/<filename>`` (see ``config.data_files_dir``).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ExerciseFile:
    id: int
    exercise_id: int
    filename: str
    size_bytes: int
    content_sha256: str
    created_at: str


_SELECT_COLS = "id, exercise_id, filename, size_bytes, content_sha256, created_at"


def _row_to_file(row: tuple) -> ExerciseFile:
    return ExerciseFile(
        id=row[0],
        exercise_id=row[1],
        filename=row[2],
        size_bytes=row[3],
        content_sha256=row[4],
        created_at=row[5],
    )


class ExerciseFileRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create(
        self,
        *,
        exercise_id: int,
        filename: str,
        content_sha256: str,
        size_bytes: int,
    ) -> ExerciseFile:
        """Insert (or replace, keyed on (exercise_id, filename)) a file's metadata."""
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO exercise_files"
            " (exercise_id, filename, size_bytes, content_sha256, created_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(exercise_id, filename) DO UPDATE SET"
            "   size_bytes = excluded.size_bytes,"
            "   content_sha256 = excluded.content_sha256,"
            "   created_at = excluded.created_at",
            (exercise_id, filename, size_bytes, content_sha256, now),
        ):
            pass
        await self._conn.commit()
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercise_files"
            " WHERE exercise_id = ? AND filename = ?",
            (exercise_id, filename),
        ) as cur:
            row = await cur.fetchone()
        assert row is not None
        return _row_to_file(row)

    async def get(self, file_id: int) -> ExerciseFile | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercise_files WHERE id = ?",
            (file_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_file(row) if row is not None else None

    async def list_for_exercise(self, exercise_id: int) -> list[ExerciseFile]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercise_files"
            " WHERE exercise_id = ? ORDER BY filename",
            (exercise_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_file(r) for r in rows]

    async def total_bytes_for_exercise(self, exercise_id: int) -> int:
        async with self._conn.execute(
            "SELECT COALESCE(SUM(size_bytes), 0) FROM exercise_files"
            " WHERE exercise_id = ?",
            (exercise_id,),
        ) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row is not None else 0

    async def delete(self, file_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM exercise_files WHERE id = ?", (file_id,)
        )
        await self._conn.commit()
