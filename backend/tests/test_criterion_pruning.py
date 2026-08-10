"""Pruning an exercise's targeting when a mastery criterion is deleted."""

from __future__ import annotations

import json

from mira.course.criterion_pruning import prune_exercise_targeting


def _prune(
    *,
    slugs: list[str] | None = None,
    subsets: dict[str, list[str]] | None = None,
    completion: list[str] | None = None,
    topics: list[dict] | None = None,
    removed: set[str],
):
    return prune_exercise_targeting(
        objective_ids_json=json.dumps(slugs if slugs is not None else []),
        objective_criteria_uids_json=json.dumps(subsets if subsets is not None else {}),
        completion_criterion_uids_json=json.dumps(completion if completion is not None else []),
        ta_topics_json=json.dumps(topics if topics is not None else []),
        removed_uids=removed,
    )


def test_returns_none_when_the_exercise_references_no_removed_criterion() -> None:
    assert _prune(
        slugs=["conditionals"], subsets={"conditionals": ["crit_a"]}, removed={"crit_z"}
    ) is None


def test_returns_none_for_an_exercise_with_no_targeting_at_all() -> None:
    assert _prune(removed={"crit_a"}) is None


def test_drops_the_removed_uid_and_keeps_the_rest() -> None:
    result = _prune(
        slugs=["conditionals"],
        subsets={"conditionals": ["crit_a", "crit_b", "crit_c"]},
        removed={"crit_b"},
    )
    assert result is not None
    assert json.loads(result.fields["objective_criteria_uids_json"]) == {
        "conditionals": ["crit_a", "crit_c"]
    }
    # The objective is still targeted, so the slug list is not rewritten at all.
    assert "objective_ids_json" not in result.fields
    assert result.unlinked_slugs == []


def test_unlinks_the_objective_when_its_last_targeted_criterion_goes() -> None:
    """An empty subset means 'targets every criterion' in storage, so pruning to empty
    would silently widen the exercise onto criteria it was never built for. It drops
    the objective instead, which coverage then reports as a gap."""
    result = _prune(
        slugs=["conditionals", "loops"],
        subsets={"conditionals": ["crit_b"], "loops": ["crit_x"]},
        removed={"crit_b"},
    )
    assert result is not None
    assert json.loads(result.fields["objective_ids_json"]) == ["loops"]
    assert json.loads(result.fields["objective_criteria_uids_json"]) == {"loops": ["crit_x"]}
    assert result.unlinked_slugs == ["conditionals"]


def test_leaves_a_whole_objective_target_untouched() -> None:
    """An exercise that targets the whole objective (no subset) named no criterion, so
    deleting one changes nothing about what it targets."""
    assert _prune(slugs=["conditionals"], subsets={}, removed={"crit_b"}) is None


def test_prunes_completion_criteria() -> None:
    result = _prune(
        slugs=["conditionals"],
        subsets={"conditionals": ["crit_a", "crit_b"]},
        completion=["crit_a", "crit_b"],
        removed={"crit_b"},
    )
    assert result is not None
    assert json.loads(result.fields["completion_criterion_uids_json"]) == ["crit_a"]


def test_prunes_completion_criteria_of_a_whole_objective_target() -> None:
    """Targeting is untouched (no subset), but the completion tick named the criterion
    directly and has to go."""
    result = _prune(
        slugs=["conditionals"], subsets={}, completion=["crit_b"], removed={"crit_b"}
    )
    assert result is not None
    assert json.loads(result.fields["completion_criterion_uids_json"]) == []
    # Only the completion column is rewritten — targeting was never in question.
    assert set(result.fields) == {"completion_criterion_uids_json"}
    assert result.unlinked_slugs == []


def _topic(uid: str, refs: list[dict]) -> dict:
    return {
        "uid": uid,
        "question": f"Question {uid}",
        "objective_references": refs,
        "expected_answers": ["something"],
    }


def test_prunes_ta_topic_references_and_rederives_the_aggregate() -> None:
    topics = [
        _topic("t1", [{"objective_slug": "conditionals", "criterion_uids": ["crit_a", "crit_b"]}]),
        _topic("t2", [{"objective_slug": "conditionals", "criterion_uids": ["crit_b"]}]),
    ]
    result = _prune(
        slugs=["conditionals"],
        subsets={"conditionals": ["crit_a", "crit_b"]},
        topics=topics,
        removed={"crit_b"},
    )
    assert result is not None
    stored = json.loads(result.fields["ta_topics_json"])
    assert stored[0]["objective_references"] == [
        {"objective_slug": "conditionals", "criterion_uids": ["crit_a"]}
    ]
    # t2 targeted only the deleted criterion, so its reference goes rather than
    # collapsing to "the whole objective".
    assert stored[1]["objective_references"] == []
    assert stored[1]["question"] == "Question t2"
    # The exercise-level aggregate is the union across the pruned topics.
    assert json.loads(result.fields["objective_criteria_uids_json"]) == {
        "conditionals": ["crit_a"]
    }
    assert json.loads(result.fields["objective_ids_json"]) == ["conditionals"]


def test_ta_aggregate_keeps_a_slug_some_topic_targets_whole() -> None:
    topics = [
        _topic("t1", [{"objective_slug": "conditionals", "criterion_uids": []}]),
        _topic("t2", [{"objective_slug": "conditionals", "criterion_uids": ["crit_b"]}]),
    ]
    result = _prune(
        slugs=["conditionals"],
        subsets={"conditionals": ["crit_b"]},
        topics=topics,
        removed={"crit_b"},
    )
    assert result is not None
    # A slug any topic targets whole is whole at exercise level — an empty subset here
    # is the "all criteria" convention, not an accident of pruning.
    assert json.loads(result.fields["objective_criteria_uids_json"]) == {}
    assert json.loads(result.fields["objective_ids_json"]) == ["conditionals"]
    assert result.unlinked_slugs == []


def test_ta_unlinks_a_slug_no_surviving_topic_reference_names() -> None:
    topics = [
        _topic("t1", [
            {"objective_slug": "conditionals", "criterion_uids": ["crit_b"]},
            {"objective_slug": "loops", "criterion_uids": ["crit_x"]},
        ]),
    ]
    result = _prune(
        slugs=["conditionals", "loops"],
        subsets={"conditionals": ["crit_b"], "loops": ["crit_x"]},
        topics=topics,
        removed={"crit_b"},
    )
    assert result is not None
    assert json.loads(result.fields["objective_ids_json"]) == ["loops"]
    assert result.unlinked_slugs == ["conditionals"]


def test_tolerates_malformed_stored_json() -> None:
    assert prune_exercise_targeting(
        objective_ids_json="not json",
        objective_criteria_uids_json=None,
        completion_criterion_uids_json="{}",
        ta_topics_json="[[[",
        removed_uids={"crit_b"},
    ) is None
