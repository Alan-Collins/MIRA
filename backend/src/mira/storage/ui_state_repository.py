"""aiosqlite-backed UiStateRepository.

Per-user UI flags, keyed ``(user_id, key)``. The whole set for a user is small
(a handful of rows), so the read is always "give me everything" — the client
fetches once on mount and answers its own questions locally.
"""

from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class UiStateRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get_all(self, user_id: int) -> dict[str, str]:
        async with self._conn.execute(
            "SELECT key, value FROM user_ui_state WHERE user_id = ?",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return {row[0]: row[1] for row in rows}

    async def set(self, user_id: int, key: str, value: str) -> None:
        """Upsert. The client re-sends a flag it has already set (a reload
        between opening the modal and dismissing it), so this must not error."""
        await self._conn.execute(
            "INSERT INTO user_ui_state (user_id, key, value, updated_at)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT(user_id, key) DO UPDATE SET value = excluded.value,"
            " updated_at = excluded.updated_at",
            (user_id, key, value, _now_iso()),
        )
        await self._conn.commit()
