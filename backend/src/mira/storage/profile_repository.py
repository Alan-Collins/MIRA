"""aiosqlite-backed ProfileRepository for learning profiles and session summaries."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import aiosqlite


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

    async def get_parent_exercise_id(self, conv_id: str) -> int | None:
        """For a popup session, return the exercise_id recorded on its parent."""
        async with self._conn.execute(
            "SELECT s2.exercise_id"
            " FROM sessions s1 JOIN sessions s2 ON s2.conv_id = s1.parent_conv_id"
            " WHERE s1.conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def get_session_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        async with self._conn.execute(
            "SELECT code_snapshot_language, code_snapshot_content FROM sessions WHERE conv_id = ?",
            (conv_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None or row[0] is None or row[1] is None:
            return None
        return row[0], row[1]

    async def list_popup_evidence_for_parent(self, parent_conv_id: str) -> list[dict]:
        """Popup-derived evidence events emitted during a parent's popup sessions."""
        async with self._conn.execute(
            """
            SELECT
                json_extract(e.source_json, '$.objective_slug') AS objective_slug,
                e.status, e.evidence_kind, e.evidence_excerpt, e.interpretation,
                e.confidence, e.created_at, e.conv_id AS popup_conv_id
            FROM learning_evidence_events e
            JOIN sessions s ON s.conv_id = e.conv_id
            WHERE s.parent_conv_id = ?
              AND json_extract(e.source_json, '$.assistance_context') = 'mentor_popup'
            ORDER BY e.created_at
            """,
            (parent_conv_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "objective_slug": row[0],
                "status": row[1],
                "evidence_kind": row[2],
                "evidence_excerpt": row[3],
                "interpretation": row[4],
                "confidence": row[5],
                "created_at": row[6],
                "popup_conv_id": row[7],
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
