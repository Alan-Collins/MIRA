"""Shared objective-coverage helpers.

The "orphan criterion" computation (a criterion of a covered objective that none of the
objective's active exercises target — a permanent mastery blocker) lives here so both the
course coverage/publish surface (``course/routes.py``) and the module-review
``orphan_criterion`` check call the same logic instead of duplicating it.
"""

from __future__ import annotations

import json
from typing import Any


def _decode_targeting(objective_criteria_uids_json: str | None) -> dict:
    try:
        value = json.loads(objective_criteria_uids_json or "{}")
    except (ValueError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


def untargeted_criteria(
    objective_slug: str,
    criteria: list[Any],
    targeting_exercises: list[Any],
) -> list[dict[str, Any]]:
    """Criteria of ``objective_slug`` targeted by none of its active exercises.

    Union over the targeting exercises: an exercise with no criteria subset for this
    objective targets *all* of its criteria (so nothing is orphaned); a subset targets only
    the listed uids. An uncovered objective (no targeting exercises) or one with no criteria
    yields ``[]`` — orphaning only applies to a covered objective with a criterion left out.
    """
    if not targeting_exercises or not criteria:
        return []
    targeted: set[str] = set()
    for ex in targeting_exercises:
        by_slug = _decode_targeting(getattr(ex, "objective_criteria_uids_json", None))
        selected = by_slug.get(objective_slug)
        if selected:
            targeted.update(str(uid) for uid in selected)
        else:
            # No subset ⇒ this exercise targets every criterion; nothing is orphaned.
            return []
    return [
        {"criterion_uid": crit.criterion_uid, "label": crit.label}
        for crit in criteria
        if crit.criterion_uid not in targeted
    ]
