"""Output configuration for the profile screening LLM call."""

from __future__ import annotations

RESPONSE_OUTPUT_CONFIG: dict = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "is_safe": {"type": "boolean"},
                "reason": {"type": "string"},
            },
            "required": ["is_safe", "reason"],
            "additionalProperties": False,
        },
    }
}
