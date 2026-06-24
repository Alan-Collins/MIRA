"""Shared system-prompt / per-turn-context helpers used by ChatService and the
persona handlers.

Kept in their own module so handlers can import them without importing
ChatService (which imports the handlers).
"""

from __future__ import annotations

import json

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
    try:
        criteria = json.loads(exercise.objective_success_criteria_json or "{}")
    except json.JSONDecodeError:
        criteria = {}
    if isinstance(criteria, dict) and criteria:
        lines = ["Objective success criteria:"]
        for slug, items in criteria.items():
            if isinstance(items, list):
                joined = "; ".join(str(item) for item in items)
            else:
                joined = str(items)
            lines.append(f"- {slug}: {joined}")
        parts.append("\n".join(lines))
    return "\n\n".join(parts)
