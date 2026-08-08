"""aiosqlite-backed RunnerImageFileRepository.

Metadata only for files staged into a runner image's build context; the bytes
live on disk under ``<runner_image_files_dir>/<image_id>/<filename>`` (see
``execution/image_files.py``). Deliberately the same shape as
``ExerciseFileRepository`` — the two solve the same problem at different points
in the lifecycle (build time vs run time), and keeping them parallel means one
mental model covers both.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class RunnerImageFile:
    id: int
    image_id: int
    filename: str
    size_bytes: int
    content_sha256: str
    created_at: str


_SELECT_COLS = "id, image_id, filename, size_bytes, content_sha256, created_at"


def _row_to_file(row: tuple) -> RunnerImageFile:
    return RunnerImageFile(
        id=row[0],
        image_id=row[1],
        filename=row[2],
        size_bytes=row[3],
        content_sha256=row[4],
        created_at=row[5],
    )


class RunnerImageFileRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create(
        self,
        *,
        image_id: int,
        filename: str,
        content_sha256: str,
        size_bytes: int,
    ) -> RunnerImageFile:
        """Insert (or replace, keyed on (image_id, filename)) a file's metadata."""
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO runner_image_files"
            " (image_id, filename, size_bytes, content_sha256, created_at)"
            " VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(image_id, filename) DO UPDATE SET"
            "   size_bytes = excluded.size_bytes,"
            "   content_sha256 = excluded.content_sha256,"
            "   created_at = excluded.created_at",
            (image_id, filename, size_bytes, content_sha256, now),
        ):
            pass
        await self._conn.commit()
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM runner_image_files"
            " WHERE image_id = ? AND filename = ?",
            (image_id, filename),
        ) as cur:
            row = await cur.fetchone()
        assert row is not None
        return _row_to_file(row)

    async def get_by_name(self, image_id: int, filename: str) -> RunnerImageFile | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM runner_image_files"
            " WHERE image_id = ? AND filename = ?",
            (image_id, filename),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_file(row) if row is not None else None

    async def list_for_image(self, image_id: int) -> list[RunnerImageFile]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM runner_image_files"
            " WHERE image_id = ? ORDER BY filename",
            (image_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_file(r) for r in rows]

    async def total_bytes_for_image(self, image_id: int) -> int:
        async with self._conn.execute(
            "SELECT COALESCE(SUM(size_bytes), 0) FROM runner_image_files"
            " WHERE image_id = ?",
            (image_id,),
        ) as cur:
            row = await cur.fetchone()
        return int(row[0]) if row is not None else 0

    async def delete(self, file_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM runner_image_files WHERE id = ?", (file_id,)
        )
        await self._conn.commit()

    async def delete_for_image(self, image_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM runner_image_files WHERE image_id = ?", (image_id,)
        )
        await self._conn.commit()
