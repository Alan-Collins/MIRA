"""aiosqlite-backed ProfileRepository for learning profiles and session summaries."""

from __future__ import annotations

import json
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

    async def list_exercises_with_sessions(self, user_id: str) -> list[dict]:
        """Return exercises the user has session history for, most recent first."""
        async with self._conn.execute(
            "SELECT DISTINCT e.id, e.title, e.kind, e.description, e.topics, e.ta_topics_json,"
            " MAX(s.created_at) as last_session"
            " FROM sessions s"
            " JOIN exercises e ON s.exercise_id = e.id"
            " WHERE s.user_id = ? AND s.kind NOT LIKE 'mentor%'"
            " GROUP BY e.id"
            " ORDER BY last_session DESC",
            (user_id,),
        ) as cur:
            rows = await cur.fetchall()
        result = []
        for row in rows:
            ex_id, title, kind, description, topics, ta_topics_json, last_session = row
            short_desc = (
                description
                or _first_ta_topic_question(ta_topics_json)
                or (topics.split("\n")[0] if topics else "")
            )
            result.append({
                "id": ex_id,
                "title": title,
                "kind": kind,
                "description": short_desc,
                "last_session": last_session,
            })
        return result

    async def get_latest_session_summary_for_exercise(
        self, user_id: str, exercise_id: int
    ) -> str | None:
        """Return the most recent session summary for a given exercise and user."""
        async with self._conn.execute(
            "SELECT ss.summary_text"
            " FROM session_summaries ss"
            " JOIN sessions s ON ss.conv_id = s.conv_id"
            " WHERE ss.user_id = ? AND s.exercise_id = ?"
            " ORDER BY ss.id DESC LIMIT 1",
            (user_id, exercise_id),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None


def _first_ta_topic_question(ta_topics_json: str | None) -> str:
    try:
        topics = json.loads(ta_topics_json or "[]")
    except json.JSONDecodeError:
        return ""
    if not isinstance(topics, list):
        return ""
    for topic in topics:
        if isinstance(topic, dict):
            question = str(topic.get("question") or "").strip()
            if question:
                return question
    return ""
