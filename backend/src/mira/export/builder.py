"""Builds in-memory ZIP exports of user session data as Markdown files."""

from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime

import aiosqlite

from ..llm.json_stream import visible_reply_text


def _format_timestamp(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(ts)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return ts


def _decode_json(raw: str | None, fallback):
    """Decode a JSON-typed column, falling back rather than failing the export.

    A malformed value is a defect in one exercise; refusing to build the whole
    archive over it would deny the student every other thing in it.
    """
    try:
        return json.loads(raw or "null") or fallback
    except json.JSONDecodeError:
        return fallback


def _date_prefix(ts: str) -> str:
    try:
        dt = datetime.fromisoformat(ts)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return "unknown-date"


def _format_content(
    content: str,
    role: str = "user",
    kind: str | None = None,
    *,
    privileged: bool = False,
) -> str:
    """One message as Markdown.

    A JSON persona turn is normally pretty-printed whole: for ``student`` and
    ``pair_coder`` the payload's ``code`` is code the student watched being
    written, and the transcript is the only place the export records it.

    ``ai_assisted_dev`` is the exception, and the reason this takes a ``kind``:
    there the ``code`` field is the tool the student is meant to characterise
    from the outside, concealed as bytecode in the sandbox precisely so it
    cannot be read. An export that dumps the payload hands over what the whole
    mechanism withholds, so those turns export as the message the student saw.

    ``privileged`` lifts that for the manager-wide export only. The concealment
    exists because the *student* can re-attempt the exercise, which is not a
    reason to keep the source out of the archive of record — auditing one of
    these sessions is largely a question of what the tool actually did.
    """
    if kind == "ai_assisted_dev" and role == "assistant" and not privileged:
        return visible_reply_text(content)
    try:
        parsed = json.loads(content)
        return f"```json\n{json.dumps(parsed, indent=2)}\n```"
    except (json.JSONDecodeError, TypeError):
        return content


def _transcript_md(
    messages: list[tuple[str, str, str]],
    kind: str | None = None,
    *,
    privileged: bool = False,
) -> str:
    lines = ["# Transcript\n"]
    for role, content, ts in messages:
        lines.append(f"**{role}** [{_format_timestamp(ts)}]\n")
        lines.append(_format_content(content, role, kind, privileged=privileged))
        lines.append("\n")
    return "\n".join(lines)


def _resolve_probe_rows(rows: list[tuple]) -> list[tuple]:
    """Fill each row's NULL script/stdout/stderr forward from the row before.

    The same rule as ``evidence_repository.resolve_probe_runs``, applied to raw
    tuples: the export reads SQL directly rather than through the repositories,
    so it cannot reuse that function without loading the dataclass.
    """
    resolved: list[tuple] = []
    script, stdout, stderr = "", "", ""
    for seq, row_script, args, exit_code, row_stdout, row_stderr, created_at in rows:
        script = row_script if row_script is not None else script
        stdout = row_stdout if row_stdout is not None else stdout
        stderr = row_stderr if row_stderr is not None else stderr
        resolved.append((seq, script, args, exit_code, stdout, stderr, created_at))
    return resolved


def _probe_runs_md(runs: list[tuple]) -> str:
    """The student's experiments, in order, with what each printed.

    Only ``ai_assisted_dev`` records these, and there they are most of what the
    student did — the transcript on its own understates the session badly.
    Fields are resolved forward first: a repeated run stores NULL rather than a
    copy, so the raw rows would show later probes as empty.
    """
    lines = ["# Probe runs\n"]
    for seq, script, args, exit_code, stdout, stderr, created_at in runs:
        lines.append(f"## Probe {seq} [{_format_timestamp(created_at)}] — exit {exit_code}\n")
        if args:
            lines.append(f"Arguments: `{args}`\n")
        lines.append(f"```bash\n{script}\n```\n")
        if stdout:
            lines.append(f"**stdout**\n\n```\n{stdout}\n```\n")
        if stderr:
            lines.append(f"**stderr**\n\n```\n{stderr}\n```\n")
    return "\n".join(lines)


async def build_user_zip(
    conn: aiosqlite.Connection, user_id: int, display_name: str | None = None
) -> bytes:
    """Export one user's data. ``user_id`` is the numeric users.id (storage key);
    ``display_name`` (the username) names the top-level folder for readability."""
    folder = display_name or str(user_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        await _write_user_data(zf, conn, user_id, prefix=f"{folder}/")
    return buf.getvalue()


async def build_all_users_zip(conn: aiosqlite.Connection) -> bytes:
    async with conn.execute("SELECT id, username FROM users") as cur:
        username_by_id = {row[0]: row[1] for row in await cur.fetchall()}
    async with conn.execute(
        "SELECT DISTINCT user_id FROM sessions WHERE user_id IS NOT NULL"
        " UNION SELECT DISTINCT user_id FROM session_summaries"
    ) as cur:
        rows = await cur.fetchall()
    user_ids = [r[0] for r in rows]

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for uid in user_ids:
            folder = username_by_id.get(uid, str(uid))
            await _write_user_data(zf, conn, uid, prefix=f"{folder}/", privileged=True)
    return buf.getvalue()


async def _write_user_data(
    zf: zipfile.ZipFile,
    conn: aiosqlite.Connection,
    user_id: int,
    prefix: str,
    *,
    privileged: bool = False,
) -> None:
    # Custom exercises created for this user.
    #
    # The whole design, not a summary of it. This is an archive of record: what
    # a student was actually set is decided by the objectives it targets, the
    # hidden tests and completion criteria it is graded on, the setup script its
    # sandbox runs, and — for predict_run — the snippets, which *are* the
    # exercise. A payload without those cannot answer what the student was asked
    # to do, and is not enough for anything to read the exercise back.
    async with conn.execute(
        "SELECT id, exercise_uid, kind, title, description, manager_prompt, topics,"
        "       ta_topics_json, mode, focus, starter_code, starter_code_language,"
        "       objective_ids_json, objective_criteria_uids_json,"
        "       completion_criterion_uids_json, completion_criteria, hidden_tests,"
        "       before_script, prediction_items_json, run_mem_limit_mb, run_timeout_s,"
        "       course_run_id, module_id, created_at"
        " FROM exercises WHERE target_user_id = ? ORDER BY id",
        (user_id,),
    ) as cur:
        custom_exercises = await cur.fetchall()

    for row in custom_exercises:
        (
            ex_id, exercise_uid, kind, title, description, manager_prompt, topics,
            ta_topics_json, mode, focus, starter_code, starter_code_language,
            objective_ids_json, objective_criteria_uids_json,
            completion_criterion_uids_json, completion_criteria, hidden_tests,
            before_script, prediction_items_json, run_mem_limit_mb, run_timeout_s,
            course_run_id, module_id, created_at,
        ) = row
        payload = json.dumps({
            "id": ex_id, "exercise_uid": exercise_uid, "kind": kind, "title": title,
            "description": description,
            "manager_prompt": manager_prompt, "topics": topics,
            "ta_topics": _decode_json(ta_topics_json, []), "mode": mode,
            "focus": focus, "starter_code": starter_code,
            "starter_code_language": starter_code_language,
            "objective_slugs": _decode_json(objective_ids_json, []),
            "objective_criteria_uids": _decode_json(objective_criteria_uids_json, {}),
            "completion_criterion_uids": _decode_json(completion_criterion_uids_json, []),
            "completion_criteria": completion_criteria,
            "hidden_tests": hidden_tests,
            "before_script": before_script,
            "prediction_items": _decode_json(prediction_items_json, []),
            "run_mem_limit_mb": run_mem_limit_mb, "run_timeout_s": run_timeout_s,
            "course_run_id": course_run_id, "module_id": module_id,
            "created_at": created_at,
        }, indent=2)
        safe_title = "".join(c if c.isalnum() or c in "-_ " else "_" for c in (title or ""))[:40]
        zf.writestr(f"{prefix}custom_exercises/{ex_id}_{safe_title}.json", payload)

    # Sessions and their messages/summaries
    async with conn.execute(
        "SELECT conv_id, created_at, conversation_title, kind FROM sessions"
        " WHERE user_id = ? AND archived = 0 ORDER BY created_at",
        (user_id,),
    ) as cur:
        sessions = await cur.fetchall()

    for conv_id, created_at, title, kind in sessions:
        date = _date_prefix(created_at)
        session_dir = f"{prefix}sessions/{date}_{conv_id}/"

        # Transcript
        async with conn.execute(
            "SELECT role, content, ts FROM messages WHERE conv_id = ? ORDER BY id",
            (conv_id,),
        ) as cur:
            messages = await cur.fetchall()

        transcript_header = f"# {title or conv_id}\n\nSession: `{conv_id}`  \nDate: {_format_timestamp(created_at)}\n\n---\n\n"
        transcript_body = (
            _transcript_md(list(messages), kind, privileged=privileged)
            if messages else "_No messages recorded._\n"
        )
        zf.writestr(f"{session_dir}transcript.md", transcript_header + transcript_body)

        # Probe runs (ai_assisted_dev only; no rows for any other kind)
        async with conn.execute(
            "SELECT seq, script, args, exit_code, stdout, stderr, created_at"
            " FROM probe_runs WHERE conv_id = ? ORDER BY seq",
            (conv_id,),
        ) as cur:
            probe_rows = await cur.fetchall()
        if probe_rows:
            zf.writestr(
                f"{session_dir}probe_runs.md", _probe_runs_md(_resolve_probe_rows(probe_rows))
            )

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

    await _write_learning_profile(zf, conn, user_id, prefix)


_STATE_ORDER = {
    "misconception": 0, "struggling": 1, "partial": 2, "mastered": 3, "untouched": 4,
}


async def _write_learning_profile(
    zf: zipfile.ZipFile,
    conn: aiosqlite.Connection,
    user_id: int,
    prefix: str,
) -> None:
    """Write the student's aggregated learning profile (per-objective mastery
    state) and the raw structured evidence events that back it."""
    # Aggregated per-objective state, joined to objective + course-run labels.
    async with conn.execute(
        "SELECT cr.slug, cr.title, co.slug, co.label, sos.current_status, sos.trend,"
        "       sos.mastered_at, sos.regressed_at, sos.updated_at"
        " FROM student_objective_states sos"
        " JOIN course_objectives co ON co.id = sos.objective_id"
        " LEFT JOIN course_runs cr ON cr.id = sos.course_run_id"
        " WHERE sos.user_id = ?"
        " ORDER BY cr.slug, co.slug",
        (user_id,),
    ) as cur:
        states = await cur.fetchall()

    if states:
        by_run: dict[str, list[tuple]] = {}
        for row in states:
            run_label = f"{row[1] or 'Unknown course'} (`{row[0] or '—'}`)"
            by_run.setdefault(run_label, []).append(row)
        lines = ["# Learning Profile\n",
                 "Aggregated mastery state per objective, derived from evidence "
                 "collected across all sessions.\n"]
        for run_label, rows in by_run.items():
            lines.append(f"\n## {run_label}\n")
            rows.sort(key=lambda r: (_STATE_ORDER.get(r[4], 9), r[2]))
            for _, _, obj_slug, obj_label, status, trend, mastered_at, _regressed, updated in rows:
                detail = f"**{obj_label}** (`{obj_slug}`): {status} (trend: {trend})"
                if mastered_at:
                    detail += f" — mastered {_format_timestamp(mastered_at)}"
                detail += f"  \n  _last updated {_format_timestamp(updated)}_"
                lines.append(f"- {detail}")
        zf.writestr(f"{prefix}learning_profile/profile.md", "\n".join(lines) + "\n")

    # Raw structured evidence events (the source rows the markdown summaries render from).
    async with conn.execute(
        "SELECT e.event_uid, e.created_at, e.status, e.evidence_kind, e.evidence_excerpt,"
        "       e.interpretation, e.confidence, e.source_json, e.conv_id, e.session_id,"
        "       co.slug, co.label"
        " FROM learning_evidence_events e"
        " LEFT JOIN course_objectives co ON co.id = e.objective_id"
        " WHERE e.user_id = ?"
        " ORDER BY e.created_at, e.id",
        (user_id,),
    ) as cur:
        events = await cur.fetchall()

    if events:
        payload = []
        for row in events:
            (event_uid, created_at, status, kind, excerpt, interpretation, confidence,
             source_json, conv_id, session_id, obj_slug, obj_label) = row
            try:
                source = json.loads(source_json) if source_json else {}
            except (json.JSONDecodeError, TypeError):
                source = source_json
            payload.append({
                "event_uid": event_uid, "created_at": created_at, "status": status,
                "evidence_kind": kind, "evidence_excerpt": excerpt,
                "interpretation": interpretation, "confidence": confidence,
                "objective_slug": obj_slug, "objective_label": obj_label,
                "conv_id": conv_id, "session_id": session_id, "source": source,
            })
        zf.writestr(
            f"{prefix}learning_profile/evidence_events.json",
            json.dumps(payload, indent=2),
        )
