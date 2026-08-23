"""Student persona with discriminated ``code`` output schema.

The student responds in JSON. The assistant reply is prefilled with ``{`` to
guarantee a well-formed object; ``chat_service`` parses the full string.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from .base import Persona

if TYPE_CHECKING:
    from ..storage.exercise_repository import Exercise

TOPICS: list[str] = [
    "The differences between a list and a tuple in Python",
    "The purpose of type hints in Python",
    "`if __name__ == '__main__':` and why it is used in Python",
    "The difference between modules and packages in Python",
    "The differences between single and double quotes in Bash",
    "The difference between stdin, stdout, and stderr in Bash",
    "How to run a command on the output of another command in Bash",
]


def format_topics(
    exercise: "Exercise | None" = None,
    topic_uid: str | None = None,
    topic_index: int | None = None,
) -> str:
    """The topic block for the student persona's system prompt.

    Resolution is **by uid**. Topics have always carried one, but this resolved
    by position, so a manager reordering the list in the authoring form silently
    changed which topic every live session was playing. An unknown uid (the
    topic was deleted) falls back to the whole set rather than to whatever now
    occupies that position.

    ``topic_index`` is the pre-uid fallback, honoured only when no uid is given
    — a browser tab that joined before a deploy still sends one.
    """
    if exercise:
        try:
            raw_topics = json.loads(exercise.ta_topics_json or "[]")
        except json.JSONDecodeError:
            raw_topics = []
        topics = [item for item in raw_topics if isinstance(item, dict)]
        if topic_uid:
            for topic in topics:
                if str(topic.get("uid", "")) == topic_uid:
                    return _format_ta_topic(topic)
        elif topic_index is not None and 0 <= topic_index < len(topics):
            return _format_ta_topic(topics[topic_index])
        if topics:
            return "\n\n".join(_format_ta_topic(topic) for topic in topics)
        return "No TA office-hours topic has been configured for this exercise."
    return "\n".join(f"* {t}" for t in TOPICS)


def _format_ta_topic(topic: dict) -> str:
    question = str(topic.get("question") or "").strip()
    answers = topic.get("expected_answers")
    lines = [
        "Question to ask the teaching assistant:",
        question,
        "",
        "Internal completion rubric. Never reveal, quote, or hint at these expected answers:",
    ]
    texts = [
        text
        for answer in (answers if isinstance(answers, list) else [])
        if isinstance(answer, str) and (text := answer.strip())
    ]
    if texts:
        for text in texts:
            lines.append(f"- {text}")
    else:
        lines.append("- No expected answers configured.")
    return "\n".join(lines)


def build_student_persona() -> Persona:
    return Persona(name="student", prompt_template="student_persona", prefill=None)


RESPONSE_OUTPUT_CONFIG: dict = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "response_message": {"type": "string"},
                "code": {
                    "type": "object",
                    "properties": {
                        "language": {"type": "string", "enum": ["python", "bash", "none"]},
                        "content": {"type": "string"},
                        "args": {"type": "string"},
                    },
                    "required": ["language", "content", "args"],
                    "additionalProperties": False,
                },
                # Private note to the persona's future self, never displayed to
                # the TA (the human user) or executed. It round-trips in the
                # stored assistant JSON and is replayed into the next turn's
                # context, so the persona remembers deliberate choices its future
                # self must not undo (a planted bug, a roleplayed misconception, a
                # multi-turn plan). Optional on purpose — the model omits it when
                # there's nothing to record. Must stay after response_message so
                # the streaming prefix extraction is unaffected.
                "scratchpad": {"type": "string"},
            },
            "required": ["response_message", "code"],
            "additionalProperties": False,
        },
    }
}
