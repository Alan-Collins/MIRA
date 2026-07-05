"""Unit tests for the shared orphan-criterion coverage helper."""

from __future__ import annotations

from dataclasses import dataclass

from mira.course.coverage import untargeted_criteria


@dataclass
class _Crit:
    criterion_uid: str
    label: str


@dataclass
class _Ex:
    objective_criteria_uids_json: str


def _crits(*uids):
    return [_Crit(uid, f"label-{uid}") for uid in uids]


def test_no_targeting_exercises_yields_nothing() -> None:
    assert untargeted_criteria("obj", _crits("c1", "c2"), []) == []


def test_no_criteria_yields_nothing() -> None:
    assert untargeted_criteria("obj", [], [_Ex('{"obj": ["c1"]}')]) == []


def test_exercise_without_subset_targets_all() -> None:
    # An exercise that lists the objective but no criteria subset targets every criterion.
    assert untargeted_criteria("obj", _crits("c1", "c2"), [_Ex("{}")]) == []


def test_subset_leaves_untargeted_criterion() -> None:
    orphans = untargeted_criteria(
        "obj", _crits("c1", "c2"), [_Ex('{"obj": ["c1"]}')]
    )
    assert orphans == [{"criterion_uid": "c2", "label": "label-c2"}]


def test_union_over_multiple_exercises() -> None:
    exercises = [_Ex('{"obj": ["c1"]}'), _Ex('{"obj": ["c2"]}')]
    assert untargeted_criteria("obj", _crits("c1", "c2", "c3"), exercises) == [
        {"criterion_uid": "c3", "label": "label-c3"}
    ]


def test_full_targeting_exercise_short_circuits_union() -> None:
    # A second exercise targeting all criteria wipes the orphan even if the first subsets.
    exercises = [_Ex('{"obj": ["c1"]}'), _Ex("{}")]
    assert untargeted_criteria("obj", _crits("c1", "c2"), exercises) == []


def test_malformed_json_treated_as_full_targeting() -> None:
    assert untargeted_criteria("obj", _crits("c1"), [_Ex("not json")]) == []
