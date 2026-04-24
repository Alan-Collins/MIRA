"""aiosqlite-backed ProfileRepository for learning profiles and session summaries."""

from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class ProfileRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get_profile(self, user_id: str, persona_name: str) -> str | None:
        async with self._conn.execute(
            "SELECT profile_text FROM learning_profiles WHERE user_id = ? AND persona_name = ?",
            (user_id, persona_name),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def upsert_profile(self, user_id: str, persona_name: str, profile_text: str) -> None:
        await self._conn.execute(
            "INSERT INTO learning_profiles (user_id, persona_name, profile_text, updated_at)"
            " VALUES (?, ?, ?, ?)"
            " ON CONFLICT(user_id, persona_name)"
            " DO UPDATE SET profile_text = excluded.profile_text, updated_at = excluded.updated_at",
            (user_id, persona_name, profile_text, _now_iso()),
        )
        await self._conn.commit()

    async def save_session_summary(
        self,
        *,
        conv_id: str,
        user_id: str,
        persona_name: str,
        session_id: str,
        summary_text: str,
    ) -> None:
        await self._conn.execute(
            "INSERT INTO session_summaries"
            " (conv_id, user_id, persona_name, session_id, summary_text, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (conv_id, user_id, persona_name, session_id, summary_text, _now_iso()),
        )
        await self._conn.commit()

    async def get_all_persona_profiles(self, user_id: str) -> dict[str, str]:
        """Return all non-unified per-persona profiles for a user."""
        async with self._conn.execute(
            "SELECT persona_name, profile_text FROM learning_profiles"
            " WHERE user_id = ? AND persona_name != 'unified'",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        return {r[0]: r[1] for r in rows}

    async def count_persona_sessions(self, user_id: str, persona_name: str) -> int:
        async with self._conn.execute(
            "SELECT COUNT(*) FROM session_summaries WHERE user_id = ? AND persona_name = ?",
            (user_id, persona_name),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else 0

    async def get_earliest_session_id(self, user_id: str, persona_name: str) -> str | None:
        async with self._conn.execute(
            "SELECT session_id FROM session_summaries"
            " WHERE user_id = ? AND persona_name = ? ORDER BY id ASC LIMIT 1",
            (user_id, persona_name),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None
