"""AI-assisted development persona.

The persona writes a command-line tool it was never given a specification for,
resolving every underspecified point against the student's own words. Its reply
is JSON: the student sees ``response_message`` and nothing else — ``code`` is
executed server-side and never broadcast, which is the whole point of the kind.
"""

from __future__ import annotations

from .base import Persona

RESPONSE_OUTPUT_CONFIG: dict = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "response_message": {"type": "string"},
                # The tool's full source. Always Python, always concealed: it is
                # compiled to bytecode inside the sandbox and never reaches the
                # client. Unlike pair coding, there is no `planned_code` — code
                # here is withheld on every turn, so staging it would be
                # meaningless.
                "code": {
                    "type": "object",
                    "properties": {
                        "language": {"type": "string", "enum": ["python", "none"]},
                        "content": {"type": "string"},
                    },
                    "required": ["language", "content"],
                    "additionalProperties": False,
                },
                # How each open decision point currently stands. This is what
                # stops the persona quietly repairing its own earlier reading on
                # a later turn — the failure mode that would erase the exercise.
                # It also gives the debrief exact data to reveal at the end.
                "decision_log": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "point_uid": {"type": "string"},
                            "reading": {"type": "string"},
                            "pinned_by_student": {"type": "boolean"},
                        },
                        "required": ["point_uid", "reading", "pinned_by_student"],
                        "additionalProperties": False,
                    },
                },
                # Free-form private strategy, replayed to the persona inside its
                # own earlier messages. Must stay after response_message so the
                # streaming prefix extraction is unaffected.
                "scratchpad": {"type": "string"},
            },
            "required": ["response_message", "code", "decision_log"],
            "additionalProperties": False,
        },
    }
}


def build_ai_assisted_dev_persona() -> Persona:
    return Persona(
        name="ai_assisted_dev",
        prompt_template="ai_assisted_dev_persona",
        prefill=None,
    )
