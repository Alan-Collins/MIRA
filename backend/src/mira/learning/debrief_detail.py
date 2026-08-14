"""The per-session debrief pack the standalone mentor reads before a review.

A session summary says what a student *demonstrated*; it does not say what they
were asked to do, what they were looking at, or what they typed. This module
assembles the second half, per kind, from the artifacts the exercise and the
session already hold — the same sources the summarizer's extraction context
draws on (``Summarizer._exercise_context``).

**What goes in.** Everything the exercise concealed from the student while they
were working: a broken-code answer key, a TA topic's expected answers, the open
decision points and the reading the persona actually chose. Concealment there
protects roleplay fidelity *inside* the exercise — no exercise in MIRA is graded,
and a student who wants to talk through the answer afterwards is doing the thing
the debrief is for.

**What stays out, on cost rather than secrecy.** The ai_assisted_dev tool source
(the largest block in any transcript, and a debrief never needs to read it) and
the hidden-test source (bulky; the run's verdict is the part that matters). Both
would be spent on every turn of the conversation that fetched them.
"""

from __future__ import annotations

import json
from typing import Any

from ..ai_assisted_dev import checks_counts
from ..storage.evidence_repository import HiddenTestRun, ProbeRun, resolve_probe_runs
from ..storage.exercise_repository import Exercise

# One probe's script/output is already capped at storage time; this bounds how
# many of them a single detail call can spend. Later probes are the refined
# experiments, so the tail is what a debrief wants.
_MAX_PROBE_RUNS = 12
_PROBE_OUTPUT_CHARS = 600

_EDITOR_UNLOCKED_MARKER = "[EDITOR UNLOCKED]"


def load_debrief_brief(prompts, kind: str) -> str | None:
    """The per-kind "how this exercise works" briefing, or None.

    Delivered with the detail payload rather than as a section of the mentor's
    system prompt: shares queue up, so one conversation can debrief exercises of
    several kinds, and the opening section is chosen once from a session-stable
    signal. Attached to the tool result it is self-scoping — the briefing always
    describes the exercise it arrived with — and costs nothing in a conversation
    that never asks (the ``get_exercise_authoring_guide`` precedent).
    """
    if prompts is None or not kind:
        return None
    try:
        return prompts.load(f"debrief_brief_{kind}")
    except Exception:
        # A kind with no brief (or a missing file) simply contributes nothing;
        # the artifacts below still stand on their own.
        return None


def _decode(raw: str | None, fallback: Any) -> Any:
    try:
        value = json.loads(raw or "")
    except (TypeError, json.JSONDecodeError):
        return fallback
    return value if isinstance(value, type(fallback)) else fallback


def _fence(language: str | None, body: str) -> str:
    return f"```{language or ''}\n{body}\n```"


def _clip(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + "\n… (truncated)"


def _topic_for_session(exercise: Exercise, topic_uid: str | None) -> dict | None:
    """The TA topic this session was about.

    Each topic is a separate sitting with a separate persona, so a debrief of one
    must not be handed another's question or rubric.
    """
    for topic in _decode(exercise.ta_topics_json, []):
        if isinstance(topic, dict) and topic.get("uid") == (topic_uid or ""):
            return topic
    return None


def _latest_decision_log(messages: list) -> list[dict]:
    """The persona's most recent ``decision_log``, newest turn wins.

    Which cheap reading it settled on is a runtime fact the authored decision
    points cannot carry, and it is what maps a probe to the thing it found.
    """
    for message in reversed(messages or []):
        if getattr(message, "role", None) != "assistant":
            continue
        try:
            payload = json.loads(message.content)
        except (TypeError, json.JSONDecodeError):
            continue
        log = payload.get("decision_log") if isinstance(payload, dict) else None
        if isinstance(log, list) and log:
            return [entry for entry in log if isinstance(entry, dict)]
    return []


def _checks_line(messages: list) -> str | None:
    """The latest ``[CHECKS p/t]`` breadcrumb, rendered.

    The breadcrumb is hidden and is filtered out of the aidev persona's own
    context, so it reaches the mentor by no other route — and for this kind it is
    the whole completion verdict.
    """
    counts = [
        c for message in messages or []
        if (c := checks_counts(getattr(message, "content", ""))) is not None
    ]
    if not counts:
        return "Never submitted for checking."
    passed, total = counts[-1]
    first_passed, first_total = counts[0]
    line = f"Latest submission passed {passed}/{total} checks."
    if len(counts) > 1:
        line += f" First submission: {first_passed}/{first_total}."
    return line


def _kind_sections(exercise: Exercise, session, messages: list, probe_runs: list) -> list[str]:
    kind = exercise.kind
    out: list[str] = []

    if kind == "ta_office_hours":
        topic = _topic_for_session(exercise, getattr(session, "topic_uid", None))
        if topic:
            out.append(f"## The topic they took\n\n{topic.get('question', '')}")
            answers = [
                str(a) for a in topic.get("expected_answers", []) if str(a).strip()
            ]
            if answers:
                out.append(
                    "## What the persona was waiting to hear (its private rubric)\n\n"
                    "These gate the topic's completion; they are not the mastery bar.\n\n"
                    + "\n".join(f"- {a}" for a in answers)
                )

    if kind == "broken_code":
        if exercise.starter_code:
            out.append(
                "## The program they were given (with the planted bug)\n\n"
                + _fence(exercise.starter_code_language, exercise.starter_code)
            )
        if exercise.manager_prompt:
            out.append(
                "## The answer key\n\n"
                "The coach held this and never revealed it. You may discuss it now — "
                "working through the actual bug is a legitimate way to finish "
                "learning what they got stuck on.\n\n"
                + exercise.manager_prompt
            )
        out.append(
            "## The editor gate\n\n"
            + (
                "The student submitted a sound diagnosis and the editor was unlocked."
                if any(
                    getattr(m, "content", "") == _EDITOR_UNLOCKED_MARKER
                    for m in messages or []
                )
                else "The editor was never unlocked — their diagnosis did not land, "
                "so they never got to attempt the fix."
            )
        )

    if kind == "pair_coding":
        role = (
            "The student wrote the code; the AI guided in words only."
            if (exercise.mode or "driver") == "driver"
            else "The AI wrote the code; the student directed it in English and "
            "could not type. `writes` evidence is not available from this session."
        )
        out.append(f"## How they worked\n\nMode: {exercise.mode or 'driver'}. {role}")
        if exercise.manager_prompt:
            out.append(f"## The manager's instructions to the partner\n\n{exercise.manager_prompt}")

    if kind == "predict_run":
        items = _decode(exercise.prediction_items_json, [])
        rendered = []
        for index, item in enumerate(items, start=1):
            if not isinstance(item, dict):
                continue
            uid = item.get("item_uid", "")
            rendered.append(
                f"### {index}. item-{uid}\n\n"
                f"{item.get('question', '')}\n\n"
                + _fence(item.get("language"), str(item.get("code", "")))
            )
        if rendered:
            out.append(
                "## The snippets, in order\n\n"
                "The transcript's `[PREDICTION item-N]` and `[RUN OUTPUT item-N]` "
                "turns refer to these. No expected output is stored — the runner "
                "was the answer key.\n\n"
                + "\n\n".join(rendered)
            )

    if kind == "ai_assisted_dev":
        if exercise.invocation_contract:
            out.append(
                "## The invocation contract\n\n"
                "Both sides had this, and it is the standard a probe's "
                "well-formedness is judged against.\n\n"
                + exercise.invocation_contract
            )
        points = [p for p in _decode(exercise.decision_points_json, []) if isinstance(p, dict)]
        if points:
            log = {
                entry.get("point_uid"): entry
                for entry in _latest_decision_log(messages)
            }
            lines = []
            for point in points:
                uid = point.get("point_uid", "")
                entry = log.get(uid)
                suffix = ""
                if entry:
                    pinned = (
                        "the student's instructions pinned it"
                        if entry.get("pinned_by_student")
                        else "the student left it open"
                    )
                    suffix = f" → the tool actually did: {entry.get('reading', '')} ({pinned})"
                lines.append(f"- **{uid}**: {point.get('text', '')}{suffix}")
            out.append(
                "## The open decision points\n\n"
                "The brief left these unsaid, so the persona resolved each in the "
                "cheapest way the student's words allowed — in effect, planted bugs.\n\n"
                + "\n".join(lines)
            )
        resolved = resolve_probe_runs(list(probe_runs or []))
        if resolved:
            shown = resolved[-_MAX_PROBE_RUNS:]
            blocks = []
            for run in shown:
                output = _clip(
                    "\n".join(filter(None, [run.stdout or "", run.stderr or ""])),
                    _PROBE_OUTPUT_CHARS,
                )
                blocks.append(
                    f"### Probe {run.seq} (exit {run.exit_code})\n\n"
                    + _fence("bash", run.script or "")
                    + (f"\n\nOutput:\n\n{_fence('', output)}" if output.strip() else "")
                )
            omitted = (
                f"\n\n({len(resolved) - len(shown)} earlier probes omitted.)"
                if len(resolved) > len(shown) else ""
            )
            out.append(
                "## The student's probe runs\n\n"
                "This is the primary evidence for this kind: writing the experiment "
                "is the assessed skill, and the sequence is where the refinement "
                f"shows.{omitted}\n\n" + "\n\n".join(blocks)
            )
        else:
            out.append("## The student's probe runs\n\nThey never ran a probe.")
        checks = _checks_line(messages)
        if checks:
            out.append(f"## Hidden checks\n\n{checks}")

    return out


def render_session_detail(
    *,
    exercise: Exercise,
    session,
    messages: list,
    student_code: tuple[str, str] | None = None,
    probe_runs: list[ProbeRun] | None = None,
    hidden_test_runs: list[HiddenTestRun] | None = None,
    outcome_status: str | None = None,
    brief: str | None = None,
) -> str:
    """Render one session's debrief pack as Markdown for the mentor."""
    head = [f"# Debrief detail: {exercise.title}", "", f"Kind: `{exercise.kind}`"]
    head.append(f"Session: `{getattr(session, 'conv_id', '')}`")
    if getattr(session, "created_at", None):
        head.append(f"Started: {session.created_at}")
    if outcome_status:
        head.append(f"Assessed outcome: **{outcome_status}**")
    sections = ["\n".join(head)]

    if brief:
        sections.append(brief)

    if exercise.description:
        sections.append(f"## What the student was asked to do\n\n{exercise.description}")

    sections.extend(_kind_sections(exercise, session, messages, probe_runs or []))

    if student_code is not None:
        language, code = student_code
        sections.append(
            "## The student's code, as they left it\n\n" + _fence(language, code)
        )
    if exercise.starter_code and exercise.kind != "broken_code":
        # Broken code renders the starter above, as the artifact under diagnosis.
        sections.append(
            "## The starter code they began from\n\n"
            + _fence(exercise.starter_code_language, exercise.starter_code)
        )

    runs = list(hidden_test_runs or [])
    if runs:
        latest = runs[-1]
        # The verdict, never the source: the tests are bulky and the exercise may
        # be attempted again.
        sections.append(
            f"## Hidden tests\n\nLatest run: **{latest.status}** "
            f"(exit {latest.exit_code}, {latest.created_at}). "
            f"{len(runs)} run(s) in this session."
        )
    elif exercise.hidden_tests and exercise.kind in ("pair_coding", "broken_code"):
        sections.append("## Hidden tests\n\nConfigured, but never run in this session.")

    return "\n\n".join(section for section in sections if section)
