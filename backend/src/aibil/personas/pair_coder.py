"""Pair-coder persona.

Driver mode: AI writes code and responds with JSON (same schema as student persona).
Navigator mode: AI sends text guidance only; code field must be null.
"""

from __future__ import annotations

from typing import Literal

from .base import Persona

RESPONSE_SCHEMA_HINT = (
    "\n\nRespond with a single JSON object and nothing else — no markdown fences,"
    ' no prose. Shape:\n'
    '{"response_message": "<string>",'
    ' "code": {"language": "python"|"bash"|"none", "content": "<string>", "args": "<string>"}}'
)


def build_pair_coder_persona(mode: Literal["driver", "navigator"]) -> Persona:
    prefill = "{" if mode == "driver" else None
    return Persona(name="pair_coder", prompt_template="pair_coder_persona", prefill=prefill)
