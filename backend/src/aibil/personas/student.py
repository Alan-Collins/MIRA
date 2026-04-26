"""Student persona with discriminated ``code`` output schema.

The student responds in JSON. The assistant reply is prefilled with ``{`` to
guarantee a well-formed object; ``chat_service`` parses the full string.
"""

from __future__ import annotations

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
    if exercise and exercise.topics:
        topics = [t.strip() for t in exercise.topics.split("\n---\n") if t.strip()]
        if topic_index is not None and 0 <= topic_index < len(topics):
            return f"* {topics[topic_index]}"
        return "\n".join(f"* {t}" for t in topics)
    return "\n".join(f"* {t}" for t in TOPICS)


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
