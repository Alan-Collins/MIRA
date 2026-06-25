"""Shared exercise-authoring constants.

These limits are the single source of truth for how long each free-text exercise
field may be. The manager HTTP create/update path, the mentor ``create_exercise``
tool, and the AI exercise drafter all enforce the same caps, so they import from
here rather than redeclaring them.
"""

from __future__ import annotations

EXERCISE_FIELD_LIMITS: dict[str, int] = {
    "title": 200,
    "description": 2000,
    "manager_prompt": 4000,
    "starter_code": 32000,
    "completion_criteria": 4000,
    "hidden_tests": 32000,
    "before_script": 32000,
}
