"""aiosqlite-backed ProfileRepository for learning profiles and session summaries."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import aiosqlite

from .base import Message


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def join_summary_passes(texts: list[str]) -> str | None:
    """One readable record from a session's successive summary passes.

    Summarisation is incremental: each pass is told to emit nothing for evidence
    an earlier pass already recorded, so the newest row on its own can read as an
    empty summary of a session that was in fact rich. The honest reconstruction
    is every pass in order.

    A single pass — the common case — is returned untouched, so nothing acquires
    scaffolding it does not need.
    """
    passes = [text for text in texts if text and text.strip()]
    if not passes:
        return None
    if len(passes) == 1:
        return passes[0]
    return "\n\n".join(
        f"--- Pass {index} of {len(passes)} ---\n\n{text}"
        for index, text in enumerate(passes, start=1)
    )


class ProfileRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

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

    async def count_persona_sessions(self, user_id: str, persona_name: str) -> int:
        async with self._conn.execute(
            "SELECT COUNT(*) FROM session_summaries WHERE user_id = ? AND persona_name = ?",
            (user_id, persona_name),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else 0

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

    async def get_session_kind_and_exercise(
        self, conv_id: str
    ) -> tuple[str, int | None] | None:
        """Return (kind, exercise_id) for a session, or None when it is absent."""
        async with self._conn.execute(
            "SELECT kind, exercise_id FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return row[0], row[1]

    async def get_session_topic_uid(self, conv_id: str) -> str | None:
        """The TA office-hours topic a session is bound to, or None.

        Each office-hours topic runs as its own session, so this identifies which
        topic's per-objective mastery scope the extractor should use.
        """
        async with self._conn.execute(
            "SELECT topic_uid FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def get_session_testout_objective_id(self, conv_id: str) -> int | None:
        """The objective a test-out (assessor) session is assessing, or None."""
        async with self._conn.execute(
            "SELECT testout_objective_id FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def get_session_learning_signal_slugs(self, conv_id: str) -> list[str]:
        """Objective slugs the mentor named when flagging this session's learning signal.

        Empty when the session is unflagged or the mentor named no objectives (which
        means "assess against all the student's active objectives").
        """
        async with self._conn.execute(
            "SELECT learning_signal_objective_slugs FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None or not row[0]:
            return []
        try:
            slugs = json.loads(row[0])
        except json.JSONDecodeError:
            return []
        return [s for s in slugs if isinstance(s, str)] if isinstance(slugs, list) else []

    async def get_session_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        async with self._conn.execute(
            "SELECT code_snapshot_language, code_snapshot_content FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None or row[0] is None or row[1] is None:
            return None
        return row[0], row[1]

    async def list_popup_messages_for_parent(self, parent_conv_id: str) -> list[dict]:
        """Every turn from this session's in-session mentor popups, oldest first.

        The popup is where the student steps aside for help without leaving the
        exercise, so its turns belong in the exercise's own extraction, spliced
        into the transcript at the point they happened. Summarising the popup
        separately asked a model to judge a student's understanding from a
        conversation in which they were being helped, with no sight of the work
        that help fed into — and asked the exercise's own pass to take that
        verdict on trust.

        Archived popups are excluded, as they are for every other reader.
        """
        async with self._conn.execute(
            """
            SELECT m.conv_id, m.role, m.content, m.ts, m.hidden, m.id, m.content_json
            FROM messages m
            JOIN sessions s ON s.conv_id = m.conv_id
            WHERE s.parent_conv_id = ?
              AND s.kind = 'mentor'
              AND (s.archived = 0 OR s.archived IS NULL)
            ORDER BY m.ts, m.id
            """,
            (parent_conv_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "conv_id": row[0],
                "message": Message(
                    role=row[1],
                    content=row[2],
                    ts=row[3],
                    hidden=bool(row[4]),
                    id=row[5],
                    content_json=row[6],
                ),
            }
            for row in rows
        ]

    async def get_latest_session_summary(self, conv_id: str) -> str | None:
        """Return the most recent session summary for a conversation, or None."""
        async with self._conn.execute(
            "SELECT summary_text FROM session_summaries"
            " WHERE conv_id = ? ORDER BY id DESC LIMIT 1",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def list_session_summaries(self, conv_id: str) -> list[str]:
        """Every summary pass for a conversation, oldest first."""
        async with self._conn.execute(
            "SELECT summary_text FROM session_summaries"
            " WHERE conv_id = ? ORDER BY id",
            (conv_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [row[0] for row in rows]

    async def get_full_session_summary(self, conv_id: str) -> str | None:
        """The whole summary record for a session — every pass, in order.

        Prefer this over ``get_latest_session_summary`` anywhere a human or a
        persona is being told what happened in a session; the latest row alone
        is only the most recent increment.
        """
        return join_summary_passes(await self.list_session_summaries(conv_id))

    async def get_full_session_summary_for_exercise(
        self, user_id: str, exercise_id: int
    ) -> str | None:
        """Every pass of the student's most recent summarised session for an exercise.

        Scoped to one session on purpose: a repeat attempt is its own session with
        its own entry in Exercise History, and rolling several attempts into one
        blob would make it impossible to tell which run is being described.
        """
        async with self._conn.execute(
            "SELECT ss.conv_id"
            " FROM session_summaries ss"
            " JOIN sessions s ON ss.conv_id = s.conv_id"
            " WHERE ss.user_id = ? AND s.exercise_id = ?"
            " ORDER BY ss.id DESC LIMIT 1",
            (user_id, exercise_id),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return await self.get_full_session_summary(row[0])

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
