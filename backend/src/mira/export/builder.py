"""Builds in-memory ZIP exports of user session data as Markdown files."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime

import aiosqlite


def _format_timestamp(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(ts)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return ts


def _date_prefix(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(ts)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return "unknown-date"


def _format_content(content: str) -> str:
    try:
        parsed = json.loads(content)
        return f"```json\n{json.dumps(parsed, indent=2)}\n```"
    except (json.JSONDecodeError, TypeError):
        return content


def _transcript_md(messages: list[tuple[str, str, str]]) -> str:
    lines = ["# Transcript\n"]
    for role, content, ts in messages:
        lines.append(f"**{role}** [{_format_timestamp(ts)}]\n")
        lines.append(_format_content(content))
        lines.append("\n")
    return "\n".join(lines)


async def build_user_zip(conn: aiosqlite.Connection, user_id: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        await _write_user_data(zf, conn, user_id, prefix=f"{user_id}/")
    return buf.getvalue()


async def build_all_users_zip(conn: aiosqlite.Connection) -> bytes:
    async with conn.execute(
        "SELECT DISTINCT user_id FROM sessions WHERE user_id IS NOT NULL"
        " UNION SELECT DISTINCT user_id FROM learning_profiles"
        " UNION SELECT DISTINCT user_id FROM session_summaries"
    ) as cur:
        rows = await cur.fetchall()
    user_ids = [r[0] for r in rows]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for uid in user_ids:
            await _write_user_data(zf, conn, uid, prefix=f"{uid}/")
    return buf.getvalue()


async def _write_user_data(
    zf: zipfile.ZipFile,
    conn: aiosqlite.Connection,
    user_id: str,
    prefix: str,
) -> None:
    # Custom exercises created for this user
    async with conn.execute(
        "SELECT id, kind, title, description, manager_prompt, topics, ta_topics_json, mode, focus,"
        "       starter_code, starter_code_language, created_at"
        " FROM exercises WHERE target_user_id = ? ORDER BY id",
        (user_id,),
    ) as cur:
        custom_exercises = await cur.fetchall()

    for row in custom_exercises:
        ex_id, kind, title, description, manager_prompt, topics, ta_topics_json, mode, focus, \
            starter_code, starter_code_language, created_at = row
        try:
            ta_topics = json.loads(ta_topics_json or "[]")
        except json.JSONDecodeError:
            ta_topics = []
        payload = json.dumps({
            "id": ex_id, "kind": kind, "title": title, "description": description,
            "manager_prompt": manager_prompt, "topics": topics, "ta_topics": ta_topics, "mode": mode,
            "focus": focus, "starter_code": starter_code,
            "starter_code_language": starter_code_language, "created_at": created_at,
        }, indent=2)
        safe_title = "".join(c if c.isalnum() or c in "-_ " else "_" for c in (title or ""))[:40]
        zf.writestr(f"{prefix}custom_exercises/{ex_id}_{safe_title}.json", payload)

    # Learning profiles
    async with conn.execute(
        "SELECT persona_name, profile_text FROM learning_profiles WHERE user_id = ?",
        (user_id,),
    ) as cur:
        profiles = await cur.fetchall()

    for persona_name, profile_text in profiles:
        filename = f"{prefix}profile_{persona_name}.md"
        zf.writestr(filename, profile_text)

    # Sessions and their messages/summaries
    async with conn.execute(
        "SELECT conv_id, created_at, conversation_title FROM sessions"
        " WHERE user_id = ? AND archived = 0 ORDER BY created_at",
        (user_id,),
    ) as cur:
        sessions = await cur.fetchall()

    for conv_id, created_at, title in sessions:
        date = _date_prefix(created_at)
        session_dir = f"{prefix}sessions/{date}_{conv_id}/"

        # Transcript
        async with conn.execute(
            "SELECT role, content, ts FROM messages WHERE conv_id = ? ORDER BY id",
            (conv_id,),
        ) as cur:
            messages = await cur.fetchall()

        transcript_header = f"# {title or conv_id}\n\nSession: `{conv_id}`  \nDate: {_format_timestamp(created_at)}\n\n---\n\n"
        transcript_body = _transcript_md(list(messages)) if messages else "_No messages recorded._\n"
        zf.writestr(f"{session_dir}transcript.md", transcript_header + transcript_body)

        # Per-session summaries
        async with conn.execute(
            "SELECT persona_name, summary_text FROM session_summaries WHERE conv_id = ? ORDER BY id",
            (conv_id,),
        ) as cur:
            summaries = await cur.fetchall()

        if summaries:
            for persona_name, summary_text in summaries:
                zf.writestr(f"{session_dir}summary_{persona_name}.md", summary_text)
        else:
            zf.writestr(f"{session_dir}summary_pending.md", "_Summary not yet available._\n")
