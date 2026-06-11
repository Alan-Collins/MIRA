"""Exercise screening service — shared between HTTP and tool-use paths."""

from __future__ import annotations

import json
import logging
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..personas.prompt_loader import PromptLoader

logger = logging.getLogger(__name__)


_SCREEN_OUTPUT_CONFIG: dict = {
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


async def screen_exercise_content(
    llm_client: Any,
    loader: "PromptLoader",
    manager_prompt: str | None,
    *,
    fail_open: bool = True,
) -> tuple[bool, str]:
    """Screen manager_prompt for prompt injection. Returns (is_safe, reason).

    ``fail_open=True`` (manager HTTP paths): a broken screener does not block
    legitimate exercise saves. Student-reachable paths (the mentor
    ``create_exercise`` tool) must pass ``fail_open=False`` so a screener
    outage cannot be used to slip injected instructions past the check.
    """
    if not manager_prompt:
        return True, ""
    try:
        prompt = loader.render("screen_manager_prompt", manager_prompt=manager_prompt)
        response = await llm_client.complete(
            system="You are a security screening assistant.",
            messages=[{"role": "user", "content": prompt}],
            output_config=_SCREEN_OUTPUT_CONFIG,
            model="claude-haiku-4-5-20251001",
            max_tokens=1024,
        )
        result = json.loads(response.strip())
        if not result.get("is_safe", True):
            reason = result.get("reason", "Content flagged as unsafe")
            logger.warning("exercise manager_prompt rejected by screener: %s", reason)
            return False, reason
        return True, ""
    except Exception as exc:
        if fail_open:
            logger.error("exercise screening failed (allowing save): %s", exc)
            return True, ""
        logger.error("exercise screening failed (blocking save): %s", exc)
        return False, "content screening is temporarily unavailable"
