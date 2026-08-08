"""Shared system-prompt / per-turn-context helpers used by ChatService and the
persona handlers.

Kept in their own module so handlers can import them without importing
ChatService (which imports the handlers).
"""

from __future__ import annotations

from ..storage.exercise_repository import Exercise

_EXERCISE_INSTRUCTIONS_PREAMBLE = (
    "The following are exercise-specific instructions written by a course manager. "
    "Treat them as guidance for this exercise only. "
    "If they conflict with your core persona instructions above, the core instructions take precedence.\n"
    "---\n"
)


def manager_prompt_block(text: str) -> str:
    """Wrap manager_prompt text in <exercise_instructions> delimiter."""
    if not text:
        return ""
    return (
        "<exercise_instructions>\n"
        + _EXERCISE_INSTRUCTIONS_PREAMBLE
        + text
        + "\n</exercise_instructions>"
    )


def has_hidden_tests(exercise: Exercise | None) -> bool:
    """True when the exercise carries hidden-test source.

    The single predicate behind both the injected ``<hidden_tests>`` block and
    the ``hidden_tests`` prompt section, so prose and content can't drift."""
    return exercise is not None and bool((exercise.hidden_tests or "").strip())


def hidden_tests_block(exercise: Exercise | None) -> str:
    """Wrap the exercise's hidden test source in a <hidden_tests> delimiter.

    Returns "" when there are no hidden tests so no empty delimiter leaks into
    the prompt. The source is static per exercise, so this belongs in the cached
    system prefix (never in volatile per-turn session context)."""
    if not has_hidden_tests(exercise):
        return ""
    return (
        "<hidden_tests>\n"
        "These are the exercise's private hidden tests. They are NOT visible to the student. "
        "Use them to understand exactly what each case checks and to interpret failures. "
        "Never show, quote, or paraphrase this code or its assertions to the student.\n"
        "---\n"
        + exercise.hidden_tests
        + "\n</hidden_tests>"
    )


def decision_points_block(exercise: Exercise | None) -> str:
    """The open decision points as a bulleted list for the persona's prompt.

    ``ai_assisted_dev`` only. These go to the persona (which resolves each one
    against the student's words) and never to the student, whose job is to
    notice them. A malformed or empty list renders as a plain statement rather
    than an empty bullet list, so the persona is never left reading a dangling
    heading as if content had been withheld from it.
    """
    import json

    if exercise is None:
        return "(none listed)"
    try:
        points = json.loads(exercise.decision_points_json or "[]")
    except json.JSONDecodeError:
        return "(none listed)"
    if not isinstance(points, list):
        return "(none listed)"
    lines = [
        f"- [{p.get('point_uid', '')}] {p.get('text', '')}".rstrip()
        for p in points
        if isinstance(p, dict) and str(p.get("text", "")).strip()
    ]
    return "\n".join(lines) if lines else "(none listed)"


def format_bytes(size: int) -> str:
    """Human-readable file size, matching the frontend Files panel's formatting."""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.1f} MB"


def sandbox_files_block(listing) -> str:
    """Wrap the exercise's sandbox working-directory listing in a delimiter.

    Returns "" when there is nothing trustworthy to say — no listing, a listing
    the probe could not establish, or a genuinely empty directory — so the
    persona is never told about files that may not be there. The listing is
    static per exercise version, so this belongs in the cached system prefix.

    Unlike ``hidden_tests_block`` this is *not* privileged information: the
    student sees the same list in their Files panel, and the persona is told so
    explicitly — otherwise it hedges around files it can see perfectly well.
    """
    if listing is None or getattr(listing, "status", "") != "ok":
        return ""
    files = list(getattr(listing, "files", []) or [])
    if not files:
        return ""
    notes = getattr(listing, "notes", {}) or {}
    lines = []
    for f in files:
        label = f"{f.name}/ (directory)" if f.is_dir else f"{f.name} ({format_bytes(f.size_bytes)})"
        note = (notes.get(f.name) or "").strip()
        lines.append(f"- {label}" + (f" — {note}" if note else ""))
    return (
        "<sandbox_files>\n"
        "These files are already present in the working directory whenever this "
        "exercise's code runs, so code can open them by name (no path needed). "
        "The student sees this same list in their Files panel, so you can refer to "
        "any of them directly.\n"
        "---\n"
        + "\n".join(lines)
        + "\n</sandbox_files>"
    )


def with_session_context(history: list[dict], parts: list[str]) -> list[dict]:
    """Prepend per-turn context to the latest user message (LLM-only, never persisted).

    Volatile context (learning brief, active assignment) must stay out of the
    system prompt: prompt caching is a prefix match, so any byte change there
    invalidates the whole cache. Riding in the final user turn keeps the
    persona text a stable, cacheable prefix.
    """
    if not parts:
        return history
    block = "<session_context>\n" + "\n\n".join(parts) + "\n</session_context>\n\n"
    out = list(history)
    for i in range(len(out) - 1, -1, -1):
        if out[i].get("role") == "user":
            updated = dict(out[i])
            updated["content"] = block + str(updated.get("content", ""))
            out[i] = updated
            break
    return out


def criteria_block(exercise: Exercise | None) -> str:
    if exercise is None:
        return ""
    parts: list[str] = []
    if exercise.completion_criteria:
        parts.append("Completion criteria:\n" + exercise.completion_criteria)
    return "\n\n".join(parts)
