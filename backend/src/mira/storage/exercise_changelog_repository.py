"""aiosqlite-backed ExerciseChangelogRepository.

One row per manager edit to a live exercise. See the table comment in
``schema.sql`` for why there are two notes and why an entry is redacted rather
than edited.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ChangelogEntry:
    id: int
    exercise_id: int
    # '' for an entry that applies to the whole exercise.
    topic_uid: str
    created_at: str
    author_user_id: int | None
    severity: str
    sessions_reset: bool
    student_note: str
    internal_note: str
    redacted_at: str | None

    @property
    def student_visible(self) -> bool:
        """Whether this entry says anything to a student.

        A blank student note is the normal shape of a small silent fix (a note
        is only required when the manager resets sessions), and a redacted one
        has been deliberately withdrawn. Neither should reach a student list.
        """
        return bool(self.student_note.strip()) and self.redacted_at is None


_COLS = (
    "id, exercise_id, topic_uid, created_at, author_user_id, severity,"
    " sessions_reset, student_note, internal_note, redacted_at"
)


def _row(r: tuple) -> ChangelogEntry:
    return ChangelogEntry(
        id=r[0],
        exercise_id=r[1],
        topic_uid=r[2],
        created_at=r[3],
        author_user_id=r[4],
        severity=r[5],
        sessions_reset=bool(r[6]),
        student_note=r[7] or "",
        internal_note=r[8] or "",
        redacted_at=r[9],
    )


class ExerciseChangelogRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def add(
        self,
        exercise_id: int,
        *,
        severity: str,
        topic_uid: str = "",
        sessions_reset: bool = False,
        student_note: str = "",
        internal_note: str = "",
        author_user_id: int | None = None,
    ) -> ChangelogEntry:
        created_at = _now_iso()
        cur = await self._conn.execute(
            "INSERT INTO exercise_changelog"
            " (exercise_id, topic_uid, created_at, author_user_id, severity,"
            "  sessions_reset, student_note, internal_note)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exercise_id,
                topic_uid,
                created_at,
                author_user_id,
                severity,
                1 if sessions_reset else 0,
                student_note,
                internal_note,
            ),
        )
        await self._conn.commit()
        entry = await self.get(int(cur.lastrowid))
        assert entry is not None  # just inserted
        return entry

    async def get(self, entry_id: int) -> ChangelogEntry | None:
        async with self._conn.execute(
            f"SELECT {_COLS} FROM exercise_changelog WHERE id = ?", (entry_id,)
        ) as cur:
            row = await cur.fetchone()
        return _row(row) if row else None

    async def list_for_exercise(self, exercise_id: int) -> list[ChangelogEntry]:
        """Newest first — the order both the manager modal and the student one
        read in, since the reason anyone opens a changelog is the latest entry."""
        async with self._conn.execute(
            f"SELECT {_COLS} FROM exercise_changelog WHERE exercise_id = ?"
            " ORDER BY id DESC",
            (exercise_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row(r) for r in rows]

    async def list_for_exercises(
        self, exercise_ids: list[int]
    ) -> dict[int, list[ChangelogEntry]]:
        """Every exercise's entries in one query.

        The student list renders a whole course run's cards at once and each one
        needs to know whether it has anything unread; a query per card would be
        one per exercise on every list load.
        """
        if not exercise_ids:
            return {}
        placeholders = ",".join("?" for _ in exercise_ids)
        async with self._conn.execute(
            f"SELECT {_COLS} FROM exercise_changelog"
            f" WHERE exercise_id IN ({placeholders}) ORDER BY id DESC",
            tuple(exercise_ids),
        ) as cur:
            rows = await cur.fetchall()
        grouped: dict[int, list[ChangelogEntry]] = {}
        for r in rows:
            entry = _row(r)
            grouped.setdefault(entry.exercise_id, []).append(entry)
        return grouped

    async def redact(self, entry_id: int) -> ChangelogEntry | None:
        """Withdraw an entry's student note, keeping the entry itself.

        Blanking rather than deleting is the point: students were shown that
        note, and a changelog that can lose a row is not a record of what they
        were told. Already-redacted entries are left alone so the first
        redaction's timestamp survives.
        """
        entry = await self.get(entry_id)
        if entry is None:
            return None
        if entry.redacted_at is not None:
            return entry
        await self._conn.execute(
            "UPDATE exercise_changelog SET student_note = '', redacted_at = ?"
            " WHERE id = ?",
            (_now_iso(), entry_id),
        )
        await self._conn.commit()
        return await self.get(entry_id)

    async def delete_for_exercise(self, exercise_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM exercise_changelog WHERE exercise_id = ?", (exercise_id,)
        )
        await self._conn.commit()
