"""aiosqlite-backed UserExerciseStateRepository.

Tracks per-student progress and archive state for exercises and (for TA office
hours) individual topics within an exercise. The table is keyed
`(user_id, exercise_id, topic_uid)` with `topic_uid = ''` reserved for the
parent / non-topic row that carries `archived_at` and `pinned`.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Final

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class UserExerciseState:
    user_id: str
    exercise_id: int
    topic_uid: str  # '' for the parent / non-topic row
    status: str  # 'not_started' | 'in_progress' | 'finished'
    archived_at: str | None
    pinned: bool
    display_title: str | None
    manual_status: str | None
    review_flag_cleared_event_id: int
    updated_at: str


_SELECT_COLS = (
    "user_id, exercise_id, topic_uid, status, archived_at, pinned,"
    " display_title, manual_status, review_flag_cleared_event_id, updated_at"
)

_UNSET: Final = object()


def _row_to_state(row: tuple) -> UserExerciseState:
    return UserExerciseState(
        user_id=row[0],
        exercise_id=row[1],
        topic_uid=row[2],
        status=row[3],
        archived_at=row[4],
        pinned=bool(row[5]),
        display_title=row[6],
        manual_status=row[7],
        review_flag_cleared_event_id=row[8],
        updated_at=row[9],
    )


class UserExerciseStateRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get_state(
        self,
        user_id: str,
        exercise_id: int,
        topic_uid: str = "",
    ) -> UserExerciseState | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM user_exercise_state"
            " WHERE user_id = ? AND exercise_id = ? AND topic_uid = ?",
            (user_id, exercise_id, topic_uid),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_state(row) if row is not None else None

    async def set_status(
        self,
        user_id: str,
        exercise_id: int,
        *,
        status: str,
        topic_uid: str = "",
    ) -> None:
        """Upsert the status column. Preserves archived_at and pinned on existing rows."""
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO user_exercise_state"
            " (user_id, exercise_id, topic_uid, status, archived_at, pinned,"
            "  display_title, manual_status, updated_at)"
            " VALUES (?, ?, ?, ?, NULL, 0, NULL, NULL, ?)"
            " ON CONFLICT(user_id, exercise_id, topic_uid) DO UPDATE SET"
            "   status = excluded.status,"
            "   updated_at = excluded.updated_at",
            (user_id, exercise_id, topic_uid, status, now),
        )
        await self._conn.commit()

    async def promote_to_in_progress(
        self,
        user_id: str,
        exercise_id: int,
        *,
        topic_uid: str = "",
    ) -> None:
        """Mark a session as started, without ever lowering an existing status.

        Written when a session *opens*, so a student who reads the AI's greeting
        and leaves is not still reported as Not Started. Deliberately not
        ``set_status``: reopening a topic to re-read it would then undo the
        student's own Finished, and unlike the parent row a topic row has no
        ``manual_status`` column to shield their choice.
        """
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO user_exercise_state"
            " (user_id, exercise_id, topic_uid, status, archived_at, pinned,"
            "  display_title, manual_status, updated_at)"
            " VALUES (?, ?, ?, 'in_progress', NULL, 0, NULL, NULL, ?)"
            " ON CONFLICT(user_id, exercise_id, topic_uid) DO UPDATE SET"
            "   status = excluded.status,"
            "   updated_at = excluded.updated_at"
            " WHERE user_exercise_state.status = 'not_started'",
            (user_id, exercise_id, topic_uid, now),
        )
        await self._conn.commit()

    async def archive_for_user(self, user_id: str, exercise_id: int) -> None:
        """Mark the parent (topic_uid='') row as archived for this user.

        Creates the row with status='not_started' if it does not yet exist.
        Preserves existing status / pinned on update.
        """
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO user_exercise_state"
            " (user_id, exercise_id, topic_uid, status, archived_at, pinned,"
            "  display_title, manual_status, updated_at)"
            " VALUES (?, ?, '', 'not_started', ?, 0, NULL, NULL, ?)"
            " ON CONFLICT(user_id, exercise_id, topic_uid) DO UPDATE SET"
            "   archived_at = excluded.archived_at,"
            "   updated_at = excluded.updated_at",
            (user_id, exercise_id, now, now),
        )
        await self._conn.commit()

    async def unarchive_for_user(self, user_id: str, exercise_id: int) -> None:
        """Clear archived_at on the parent row. No-op if no row exists."""
        now = _now_iso()
        await self._conn.execute(
            "UPDATE user_exercise_state SET archived_at = NULL, updated_at = ?"
            " WHERE user_id = ? AND exercise_id = ? AND topic_uid = ''",
            (now, user_id, exercise_id),
        )
        await self._conn.commit()

    async def set_pinned(
        self, user_id: str, exercise_id: int, *, pinned: bool
    ) -> None:
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO user_exercise_state"
            " (user_id, exercise_id, topic_uid, status, archived_at, pinned,"
            "  display_title, manual_status, updated_at)"
            " VALUES (?, ?, '', 'not_started', NULL, ?, NULL, NULL, ?)"
            " ON CONFLICT(user_id, exercise_id, topic_uid) DO UPDATE SET"
            "   pinned = excluded.pinned,"
            "   updated_at = excluded.updated_at",
            (user_id, exercise_id, int(pinned), now),
        )
        await self._conn.commit()

    async def clear_review_flag(
        self, user_id: str, exercise_id: int, *, event_id: int
    ) -> None:
        """Record that the student has cleared the "Review suggested" flag through
        ``event_id`` for this exercise (parent row). Monotonic: never lowers a
        previously-recorded watermark, so a later smaller id cannot un-clear a
        flag the student already dismissed at a higher id.
        """
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO user_exercise_state"
            " (user_id, exercise_id, topic_uid, status, archived_at, pinned,"
            "  display_title, manual_status, review_flag_cleared_event_id, updated_at)"
            " VALUES (?, ?, '', 'not_started', NULL, 0, NULL, NULL, ?, ?)"
            " ON CONFLICT(user_id, exercise_id, topic_uid) DO UPDATE SET"
            "   review_flag_cleared_event_id ="
            "     MAX(user_exercise_state.review_flag_cleared_event_id, excluded.review_flag_cleared_event_id),"
            "   updated_at = excluded.updated_at",
            (user_id, exercise_id, event_id, now),
        )
        await self._conn.commit()

    async def set_student_state(
        self,
        user_id: str,
        exercise_id: int,
        *,
        display_title: str | None | object = _UNSET,
        manual_status: str | None | object = _UNSET,
    ) -> None:
        """Upsert parent-row student display settings.

        Omitted fields are preserved. Passing None clears that field.
        """
        now = _now_iso()
        normalized_title = display_title
        if isinstance(display_title, str):
            stripped = display_title.strip()
            normalized_title = stripped or None
        await self._conn.execute(
            "INSERT INTO user_exercise_state"
            " (user_id, exercise_id, topic_uid, status, archived_at, pinned,"
            "  display_title, manual_status, updated_at)"
            " VALUES (?, ?, '', 'not_started', NULL, 0,"
            "  ?, ?, ?)"
            " ON CONFLICT(user_id, exercise_id, topic_uid) DO UPDATE SET"
            "   display_title = CASE WHEN ? THEN user_exercise_state.display_title ELSE excluded.display_title END,"
            "   manual_status = CASE WHEN ? THEN user_exercise_state.manual_status ELSE excluded.manual_status END,"
            "   updated_at = excluded.updated_at",
            (
                user_id,
                exercise_id,
                None if normalized_title is _UNSET else normalized_title,
                None if manual_status is _UNSET else manual_status,
                now,
                int(display_title is _UNSET),
                int(manual_status is _UNSET),
            ),
        )
        await self._conn.commit()

    async def list_states_for_exercise(
        self, user_id: str, exercise_id: int
    ) -> list[UserExerciseState]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM user_exercise_state"
            " WHERE user_id = ? AND exercise_id = ?"
            " ORDER BY topic_uid",
            (user_id, exercise_id),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_state(r) for r in rows]

    async def list_states_for_exercise_all_users(
        self, exercise_id: int
    ) -> list[UserExerciseState]:
        """Every student's state rows for one exercise.

        Answers "has anyone ever worked on this?", which is what decides whether
        a save needs a changelog prompt at all: an exercise still being iterated
        on before release should accumulate no history.
        """
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM user_exercise_state"
            " WHERE exercise_id = ?"
            " ORDER BY user_id, topic_uid",
            (exercise_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_state(r) for r in rows]

    async def list_for_user(self, user_id: str) -> list[UserExerciseState]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM user_exercise_state"
            " WHERE user_id = ?"
            " ORDER BY exercise_id, topic_uid",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_state(r) for r in rows]
