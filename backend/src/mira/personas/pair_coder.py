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
            },
            "required": ["response_message", "code"],
            "additionalProperties": False,
        },
    }
}


def build_pair_coder_persona(mode: Literal["driver", "navigator"]) -> Persona:
    template = "pair_coder_driver_persona" if mode == "driver" else "pair_coder_nav_persona"
    return Persona(name="pair_coder", prompt_template=template, prefill=None)
