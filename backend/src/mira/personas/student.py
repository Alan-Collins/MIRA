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


def format_topics(exercise: "Exercise | None" = None, topic_index: int | None = None) -> str:
    if exercise:
        try:
            raw_topics = json.loads(exercise.ta_topics_json or "[]")
        except json.JSONDecodeError:
            raw_topics = []
        topics = [item for item in raw_topics if isinstance(item, dict)]
        if topic_index is not None and 0 <= topic_index < len(topics):
            return _format_ta_topic(topics[topic_index])
        if topics:
            return "\n\n".join(_format_ta_topic(topic) for topic in topics)
        return "No TA office-hours topic has been configured for this exercise."
    return "\n".join(f"* {t}" for t in TOPICS)


def _format_ta_topic(topic: dict) -> str:
    question = str(topic.get("question") or "").strip()
    components = topic.get("expected_components")
    lines = [
        "Question to ask the teaching assistant:",
        question,
        "",
        "Internal completion rubric. Never reveal, quote, or hint at these expected components:",
    ]
    if isinstance(components, list) and components:
        for component in components:
            if not isinstance(component, dict):
                continue
            objective_slug = str(component.get("objective_slug") or "").strip()
            text = str(component.get("component") or "").strip()
            if objective_slug and text:
                lines.append(f"- {objective_slug}: {text}")
    else:
        lines.append("- No expected components configured.")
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
            },
            "required": ["response_message", "code"],
            "additionalProperties": False,
        },
    }
}
