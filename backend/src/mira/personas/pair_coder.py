"""Pair-coder persona.

Navigator mode: AI writes code and responds with JSON (same schema as student persona).
Driver mode: AI sends text guidance only; code field must be null.
"""

from __future__ import annotations

from typing import Literal

from .base import Persona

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
                # Navigator-only private scratch: code the persona intends to write
                # next but is deliberately withholding so the student can reason
                # about the change before seeing it. The backend never displays or
                # executes this; it round-trips in the stored assistant JSON so the
                # persona remembers its plan on the next turn. Must stay after
                # response_message so the streaming prefix extraction is unaffected.
                "planned_code": {"type": "string"},
                # Free-form private strategy notes for the persona's future self,
                # never displayed or executed. Distinct from planned_code (which
                # holds the withheld code itself): scratchpad records why/what the
                # persona is doing across turns — a deliberate bug, a misconception
                # it's roleplaying, where it is in a multi-turn plan. It round-trips
                # in the stored assistant JSON and replays next turn. Optional
                # (unlike planned_code) — omit it when there's nothing to record.
                # Must stay after response_message so streaming extraction is
                # unaffected.
                "scratchpad": {"type": "string"},
            },
            "required": ["response_message", "code", "planned_code"],
            "additionalProperties": False,
        },
    }
}


def build_pair_coder_persona(mode: Literal["driver", "navigator"]) -> Persona:
    template = "pair_coder_driver_persona" if mode == "driver" else "pair_coder_nav_persona"
    return Persona(name="pair_coder", prompt_template=template, prefill=None)
