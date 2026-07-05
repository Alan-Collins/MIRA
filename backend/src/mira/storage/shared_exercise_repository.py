"""Pending student exercise shares for mentor discussions."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class SharedExercise:
    id: int
    user_id: str
    exercise_id: int
    topic_uid: str | None
    conv_id: str | None
    shared_at: str
    consumed_at: str | None
    consumed_conv_id: str | None


_SELECT_COLS = (
    "id, user_id, exercise_id, topic_uid, conv_id, shared_at,"
    " consumed_at, consumed_conv_id"
)


def _row_to_shared_exercise(row: tuple) -> SharedExercise:
    return SharedExercise(
        id=row[0],
        user_id=row[1],
        exercise_id=row[2],
        topic_uid=row[3],
        conv_id=row[4],
        shared_at=row[5],
        consumed_at=row[6],
        consumed_conv_id=row[7],
    )


class SharedExerciseRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def record_share(
        self,
        *,
        user_id: str,
        exercise_id: int,
        topic_uid: str | None,
        conv_id: str | None,
    ) -> SharedExercise:
        shared_at = _now_iso()
        async with self._conn.execute(
            "INSERT INTO user_shared_exercises"
            " (user_id, exercise_id, topic_uid, conv_id, shared_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (user_id, exercise_id, topic_uid, conv_id, shared_at),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get(row_id)
        assert result is not None
        return result

    async def get(self, share_id: int) -> SharedExercise | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM user_shared_exercises WHERE id = ?",
            (share_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_shared_exercise(row) if row is not None else None

    async def list_pending_for_user(self, user_id: str) -> list[SharedExercise]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM user_shared_exercises"
            " WHERE user_id = ? AND consumed_at IS NULL"
            " ORDER BY shared_at, id",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_shared_exercise(row) for row in rows]

    async def consume_share(
        self, share_id: int, user_id: str, consumed_conv_id: str
    ) -> SharedExercise | None:
        """Consume a single pending share owned by ``user_id``.

        Returns the updated row, or ``None`` when the share does not exist, is
        not owned by the user, or was already consumed. Unlike
        ``consume_pending_for_user`` (which eats the whole queue), this consumes
        exactly one share — the unit a per-exercise review session starts from.
        """
        consumed_at = _now_iso()
        await self._conn.execute("BEGIN IMMEDIATE")
        try:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM user_shared_exercises"
                " WHERE id = ? AND user_id = ? AND consumed_at IS NULL",
                (share_id, user_id),
            ) as cur:
                row = await cur.fetchone()
            if row is None:
                await self._conn.commit()
                return None
            await self._conn.execute(
                "UPDATE user_shared_exercises"
                " SET consumed_at = ?, consumed_conv_id = ? WHERE id = ?",
                (consumed_at, consumed_conv_id, share_id),
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise
        return replace(
            _row_to_shared_exercise(row),
            consumed_at=consumed_at,
            consumed_conv_id=consumed_conv_id,
        )

    async def consume_pending_for_user(
        self, user_id: str, consumed_conv_id: str
    ) -> list[SharedExercise]:
        consumed_at = _now_iso()
        await self._conn.execute("BEGIN IMMEDIATE")
        try:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM user_shared_exercises"
                " WHERE user_id = ? AND consumed_at IS NULL"
                " ORDER BY shared_at, id",
                (user_id,),
            ) as cur:
                rows = await cur.fetchall()
            if not rows:
                await self._conn.commit()
                return []
            ids = [row[0] for row in rows]
            placeholders = ",".join("?" for _ in ids)
            await self._conn.execute(
                "UPDATE user_shared_exercises"
                " SET consumed_at = ?, consumed_conv_id = ?"
                f" WHERE id IN ({placeholders})",
                (consumed_at, consumed_conv_id, *ids),
            )
            await self._conn.commit()
        except Exception:
            await self._conn.rollback()
            raise

        return [
            SharedExercise(
                id=row[0],
                user_id=row[1],
                exercise_id=row[2],
                topic_uid=row[3],
                conv_id=row[4],
                shared_at=row[5],
                consumed_at=consumed_at,
                consumed_conv_id=consumed_conv_id,
            )
            for row in rows
        ]
