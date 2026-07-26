"""aiosqlite-backed store for an exercise's derived sandbox file listing.

One row per exercise (see ``exercise_sandbox_listings`` in ``schema.sql``). The
listing itself is derived — recomputed whenever the setup script or data files
change — while the per-file notes are authored, so the two are written by
separate methods and a recompute never clobbers a note.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

import aiosqlite

from ..execution.sandbox_listing import SandboxFile, sort_files


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class SandboxListing:
    exercise_id: int
    files: list[SandboxFile] = field(default_factory=list)
    notes: dict[str, str] = field(default_factory=dict)
    status: str = "unknown"
    fingerprint: str = ""
    computed_at: str = ""

    @property
    def known(self) -> bool:
        return self.status == "ok"


_SELECT_COLS = "exercise_id, files_json, notes_json, status, fingerprint, computed_at"


def _row_to_listing(row: tuple) -> SandboxListing:
    try:
        raw_files = json.loads(row[1] or "[]")
    except json.JSONDecodeError:
        raw_files = []
    try:
        raw_notes = json.loads(row[2] or "{}")
    except json.JSONDecodeError:
        raw_notes = {}
    files = [
        f
        for f in (
            SandboxFile.from_dict(item)
            for item in raw_files
            if isinstance(item, dict)
        )
        if f is not None
    ]
    notes = (
        {str(k): str(v) for k, v in raw_notes.items()}
        if isinstance(raw_notes, dict)
        else {}
    )
    return SandboxListing(
        exercise_id=row[0],
        files=sort_files(files),
        notes=notes,
        status=row[3],
        fingerprint=row[4] or "",
        computed_at=row[5] or "",
    )


class ExerciseSandboxRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get(self, exercise_id: int) -> SandboxListing | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercise_sandbox_listings WHERE exercise_id = ?",
            (exercise_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_listing(row) if row is not None else None

    async def save(
        self, *, exercise_id: int, files: list[SandboxFile] | None, fingerprint: str
    ) -> None:
        """Record a freshly derived listing, preserving any authored notes.

        ``files=None`` means the probe could not establish the listing; it is
        stored as ``status='unknown'`` rather than as an empty directory.
        """
        payload = json.dumps([f.to_dict() for f in sort_files(files or [])])
        status = "unknown" if files is None else "ok"
        await self._conn.execute(
            "INSERT INTO exercise_sandbox_listings"
            " (exercise_id, files_json, notes_json, status, fingerprint, computed_at)"
            " VALUES (?, ?, '{}', ?, ?, ?)"
            " ON CONFLICT(exercise_id) DO UPDATE SET"
            "   files_json = excluded.files_json,"
            "   status = excluded.status,"
            "   fingerprint = excluded.fingerprint,"
            "   computed_at = excluded.computed_at",
            (exercise_id, payload, status, fingerprint, _now_iso()),
        )
        await self._conn.commit()

    async def set_notes(self, exercise_id: int, notes: dict[str, str]) -> None:
        """Replace the whole note map, creating the row if the listing is not computed yet."""
        payload = json.dumps({str(k): str(v) for k, v in notes.items()})
        await self._conn.execute(
            "INSERT INTO exercise_sandbox_listings"
            " (exercise_id, files_json, notes_json, status, fingerprint, computed_at)"
            " VALUES (?, '[]', ?, 'unknown', '', ?)"
            " ON CONFLICT(exercise_id) DO UPDATE SET notes_json = excluded.notes_json",
            (exercise_id, payload, _now_iso()),
        )
        await self._conn.commit()

    async def delete(self, exercise_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM exercise_sandbox_listings WHERE exercise_id = ?",
            (exercise_id,),
        )
        await self._conn.commit()
