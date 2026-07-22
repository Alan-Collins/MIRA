"""Machine-applicable fix handlers for module-review findings (design §7).

Findings may carry a ``fix_kind`` + ``fix_payload_json``; the payload embeds precondition
snapshots (``expected_*`` fields) captured when the review ran. The core safety contract:
**the module may have changed since the review ran.** Every handler re-resolves its
entities by uid, compares the current state against the snapshot, and raises
``FixPreconditionError`` (route → 409 ``precondition_failed``) rather than applying a stale
edit. On success it returns the ``applied_result`` dict recorded on the finding.

The registry is deliberately trimmed to the fixes the shipped checks actually produce
(design §12 item 5): ``set_criterion_verb`` (``criterion_lint``),
``update_exercise_targeting`` (``exercise_evidence``), ``set_entity_window``
(``date_window``). Do not add speculative fix kinds here.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from .verbs import normalize_verb
from ..storage.course_repository import CourseRepository
from ..storage.exercise_repository import ExerciseRepository


class FixPreconditionError(Exception):
    """A fix handler refused to apply because the module changed since the review ran.

    Carries a human-readable reason the route surfaces to the manager instead of a silent
    wrong edit.
    """


@dataclass
class FixContext:
    course_repo: CourseRepository
    exercise_repo: ExerciseRepository
    run: Any
    module: Any
    user_id: int | None = None


FixHandler = Callable[["FixContext", dict], Awaitable[dict]]


def _decode_list(value: Any) -> list:
    if isinstance(value, list):
        return value
    if not value:
        return []
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return []
    return parsed if isinstance(parsed, list) else []


def _decode_dict(value: Any) -> dict:
    if isinstance(value, dict):
        return value
    if not value:
        return {}
    try:
        parsed = json.loads(value)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


async def _set_criterion_verb(ctx: FixContext, payload: dict) -> dict:
    """Set a criterion's verb to the payload verb (``infer_verb(label)`` at review time).

    Precondition (design §7): the criterion still exists, its verb is unchanged from the
    snapshot, and so is its label. The snapshot comparison (rather than "is still
    ``literal``") is what lets this serve ``verb_label_conflict`` too, where the flagged
    verb is a vocabulary class; a legacy payload with no ``expected_verb`` normalizes to
    ``literal``, reproducing the original precondition exactly.
    """
    criterion_uid = payload.get("criterion_uid")
    verb = payload.get("verb")
    crit = await ctx.course_repo.get_criterion_by_uid(criterion_uid)
    if crit is None:
        raise FixPreconditionError("The criterion no longer exists.")
    expected_verb = normalize_verb(payload.get("expected_verb"))
    if crit.verb != expected_verb:
        if crit.verb == verb:
            raise FixPreconditionError(
                f"The criterion's verb is already “{crit.verb}”, so there is nothing to fix."
            )
        raise FixPreconditionError(
            f"The criterion's verb changed to “{crit.verb}” since the review ran; "
            "re-run the review."
        )
    if crit.label != payload.get("expected_label"):
        raise FixPreconditionError(
            "The criterion's label changed since the review ran; re-run the review."
        )
    await ctx.course_repo.update_criterion(crit.id, verb=verb)
    return {"criterion_uid": criterion_uid, "verb": verb}


async def _update_exercise_targeting(ctx: FixContext, payload: dict) -> dict:
    """Apply add/remove criterion-uid lists to an exercise's ``objective_criteria_uids_json``.

    Precondition (design §7): the exercise still exists and its current targeting map
    equals the snapshot. ``objective_criteria_uids_json`` is ``{slug: [criterion_uid]}``
    where an empty/absent subset for a targeted objective means *all* of its criteria, so a
    removal against an implicit-all objective is materialized to the full list minus the
    removed uid before persisting.
    """
    exercise_uid = payload.get("exercise_uid")
    ex = await ctx.exercise_repo.get_by_uid(exercise_uid)
    if ex is None:
        raise FixPreconditionError("The exercise no longer exists.")
    current = _decode_dict(ex.objective_criteria_uids_json)
    if current != _decode_dict(payload.get("expected_criteria_uids_json")):
        raise FixPreconditionError(
            "The exercise's criterion targeting changed since the review ran."
        )

    add_list = list(payload.get("add_criterion_uids") or [])
    remove_list = list(payload.get("remove_criterion_uids") or [])
    add_set, remove_set = set(add_list), set(remove_list)

    objectives_by_slug = {
        obj.slug: obj for obj in await ctx.course_repo.list_objectives(ctx.run.id)
    }
    new_map = dict(current)
    for slug in _decode_list(ex.objective_ids_json):
        obj = objectives_by_slug.get(slug)
        if obj is None:
            continue
        all_uids = [
            crit.criterion_uid
            for crit in await ctx.course_repo.list_criteria_for_objective(obj.id)
        ]
        subset = current.get(slug)
        effective = list(subset) if subset else list(all_uids)
        relevant_removes = [u for u in effective if u in remove_set]
        relevant_adds = [u for u in all_uids if u in add_set and u not in effective]
        if not relevant_removes and not relevant_adds:
            continue
        kept = [u for u in effective if u not in remove_set]
        kept.extend(u for u in all_uids if u in add_set and u not in kept)
        new_map[slug] = kept

    await ctx.exercise_repo.update(ex.id, objective_criteria_uids_json=json.dumps(new_map))
    return {
        "exercise_uid": exercise_uid,
        "add_criterion_uids": add_list,
        "remove_criterion_uids": remove_list,
        "objective_criteria_uids_json": json.dumps(new_map),
    }


async def _set_entity_window(ctx: FixContext, payload: dict) -> dict:
    """Set a material's/exercise's availability window to the proposed (clamped) values.

    Precondition (design §7): the entity still exists and its current window equals the
    snapshot. The proposed window was clamped to the module window at review time.
    """
    entity_type = payload.get("entity_type")
    entity_uid = payload.get("entity_uid")
    if entity_type == "material":
        entity = await ctx.course_repo.get_material_by_uid(entity_uid)
    elif entity_type == "exercise":
        entity = await ctx.exercise_repo.get_by_uid(entity_uid)
    else:
        raise FixPreconditionError(f"Unknown entity type “{entity_type}”.")
    if entity is None:
        raise FixPreconditionError(f"The {entity_type} no longer exists.")
    if (entity.available_from, entity.available_until) != (
        payload.get("expected_available_from"),
        payload.get("expected_available_until"),
    ):
        raise FixPreconditionError(
            f"The {entity_type}'s availability window changed since the review ran."
        )

    new_from = payload.get("proposed_available_from")
    new_until = payload.get("proposed_available_until")
    if entity_type == "material":
        await ctx.course_repo.update_material(
            entity.id, available_from=new_from, available_until=new_until
        )
    else:
        await ctx.exercise_repo.update(
            entity.id, available_from=new_from, available_until=new_until
        )
    return {
        "entity_type": entity_type,
        "entity_uid": entity_uid,
        "available_from": new_from,
        "available_until": new_until,
    }


FIX_HANDLERS: dict[str, FixHandler] = {
    "set_criterion_verb": _set_criterion_verb,
    "update_exercise_targeting": _update_exercise_targeting,
    "set_entity_window": _set_entity_window,
}
