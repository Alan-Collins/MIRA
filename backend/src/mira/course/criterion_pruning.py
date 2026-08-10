"""Prune an exercise's stored targeting when a mastery criterion is deleted.

An exercise names the criteria it targets by ``criterion_uid`` in three places — the
per-objective subset (``objective_criteria_uids_json``), the completion definition
(``completion_criterion_uids_json``) and, for TA office hours, each topic's own scope
inside ``ta_topics_json``. Deleting a criterion leaves every one of those pointing at a
row that no longer exists, and nothing downstream can tell a dead uid from a criterion
the manager deliberately left out.

The one case that needs a decision is an exercise whose subset for an objective is
*emptied* by the prune. An empty subset is the storage convention for "targets every
criterion of this objective", so leaving it empty would silently widen the exercise onto
criteria it was never built to elicit — the summarizer would start scoring them. The
objective is unlinked from the exercise instead: the exercise really does assess nothing
on it any more, and coverage then reports that as a gap the publish gate surfaces.

Pure and JSON-in/JSON-out, so it stays independent of the exercise route models (which
import from this package's repository, not the other way round) and is testable without
a database.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class TargetingPrune:
    """``fields`` are the storage columns to write; ``unlinked_slugs`` are the
    objectives the exercise stopped targeting entirely (worth reporting — it is the
    one outcome a manager would not predict from "I deleted a criterion")."""

    fields: dict[str, str]
    unlinked_slugs: list[str]


def _load(text: str | None, fallback: Any) -> Any:
    try:
        value = json.loads(text or "")
    except (ValueError, TypeError):
        return fallback
    return value if isinstance(value, type(fallback)) else fallback


def _dump_list(value: list) -> str:
    return json.dumps(value, separators=(",", ":"))


def _dump_map(value: dict) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _prune_topics(
    topics: list, removed_uids: set[str]
) -> tuple[list, bool]:
    """Drop removed uids from every topic reference, and drop a reference the prune
    empties (an empty ``criterion_uids`` on a surviving reference means "whole
    objective", which is not what a fully-pruned reference meant)."""
    changed = False
    out: list = []
    for topic in topics:
        if not isinstance(topic, dict):
            out.append(topic)
            continue
        refs = topic.get("objective_references")
        if not isinstance(refs, list):
            out.append(topic)
            continue
        new_refs: list = []
        for ref in refs:
            if not isinstance(ref, dict):
                new_refs.append(ref)
                continue
            uids = ref.get("criterion_uids")
            if not isinstance(uids, list) or not uids:
                new_refs.append(ref)
                continue
            kept = [u for u in uids if u not in removed_uids]
            if len(kept) == len(uids):
                new_refs.append(ref)
                continue
            changed = True
            if kept:
                new_refs.append({**ref, "criterion_uids": kept})
        out.append({**topic, "objective_references": new_refs})
    return out, changed


def _aggregate_from_topics(topics: list) -> tuple[list[str], dict[str, list[str]]]:
    """The exercise-level union across topics, mirroring the write path: a slug any
    topic targets whole is whole here too; otherwise its criteria are the union of the
    per-topic subsets, in first-seen order."""
    order: list[str] = []
    whole: set[str] = set()
    union: dict[str, list[str]] = {}
    for topic in topics:
        if not isinstance(topic, dict):
            continue
        for ref in topic.get("objective_references") or []:
            if not isinstance(ref, dict):
                continue
            slug = str(ref.get("objective_slug") or "").strip()
            if not slug:
                continue
            if slug not in union:
                order.append(slug)
                union[slug] = []
            uids = ref.get("criterion_uids")
            if not isinstance(uids, list) or not uids:
                whole.add(slug)
                continue
            for uid in uids:
                if uid not in union[slug]:
                    union[slug].append(uid)
    subsets = {slug: union[slug] for slug in order if slug not in whole and union[slug]}
    return order, subsets


def prune_exercise_targeting(
    *,
    objective_ids_json: str | None,
    objective_criteria_uids_json: str | None,
    completion_criterion_uids_json: str | None,
    ta_topics_json: str | None,
    removed_uids: set[str],
) -> TargetingPrune | None:
    """Return the storage fields to rewrite, or ``None`` when this exercise names none
    of ``removed_uids`` and needs no write."""
    if not removed_uids:
        return None

    slugs = [str(s) for s in _load(objective_ids_json, []) if isinstance(s, (str, int))]
    subsets_raw = _load(objective_criteria_uids_json, {})
    completion = [c for c in _load(completion_criterion_uids_json, []) if isinstance(c, str)]
    topics = _load(ta_topics_json, [])

    fields: dict[str, str] = {}
    unlinked: list[str] = []

    if topics:
        # TA office hours: the per-topic scope is the source of truth and the
        # exercise-level aggregate is derived from it, so prune the topics and
        # re-derive rather than pruning the two independently.
        pruned_topics, topics_changed = _prune_topics(topics, removed_uids)
        if topics_changed:
            new_slugs, new_subsets = _aggregate_from_topics(pruned_topics)
            unlinked = [s for s in slugs if s not in new_slugs]
            fields["ta_topics_json"] = _dump_list(pruned_topics)
            fields["objective_ids_json"] = _dump_list(new_slugs)
            fields["objective_criteria_uids_json"] = _dump_map(new_subsets)
    else:
        new_subsets: dict[str, list[str]] = {}
        subsets_changed = False
        for slug, uids in subsets_raw.items():
            if not isinstance(uids, list) or not uids:
                # Absent or empty already means "whole objective" — naming no criterion,
                # it cannot be invalidated by one being deleted.
                continue
            kept = [u for u in uids if u not in removed_uids]
            if len(kept) != len(uids):
                subsets_changed = True
            if kept:
                new_subsets[str(slug)] = kept
            else:
                unlinked.append(str(slug))
        if subsets_changed:
            fields["objective_criteria_uids_json"] = _dump_map(new_subsets)
            if unlinked:
                fields["objective_ids_json"] = _dump_list(
                    [s for s in slugs if s not in set(unlinked)]
                )

    kept_completion = [uid for uid in completion if uid not in removed_uids]
    if len(kept_completion) != len(completion):
        fields["completion_criterion_uids_json"] = _dump_list(kept_completion)

    if not fields:
        return None
    return TargetingPrune(fields=fields, unlinked_slugs=unlinked)
