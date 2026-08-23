"""Tests for the student persona format_topics helper and output config."""

from __future__ import annotations

import json

from mira.personas.student import RESPONSE_OUTPUT_CONFIG, format_topics
from mira.storage.exercise_repository import Exercise


def _topic(uid: str, question: str, component: str) -> dict:
    return {
        "uid": uid,
        "question": question,
        "objective_references": [
            {"objective_slug": "tuple-mutability", "criterion_uids": []}
        ],
        "expected_answers": [component],
    }


def _ex(ta_topics: list[dict | str]) -> Exercise:
    return Exercise(
        id=1,
        kind="ta_office_hours",
        title="T",
        description=None,
        manager_prompt=None,
        topics=None,
        ta_topics_json=json.dumps(ta_topics),
        created_at="t",
        updated_at="t",
    )


def test_format_topics_no_exercise_uses_defaults():
    result = format_topics(None)
    assert result


def test_format_topics_no_index_returns_all_topics():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
        _topic("dicts", "Why use dicts?", "Dicts map keys to values."),
    ])
    result = format_topics(ex)
    assert "Why use lists?" in result
    assert "Why use tuples?" in result
    assert "Why use dicts?" in result
    assert "Internal completion rubric" in result


def test_format_topics_with_index_returns_single_topic():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
        _topic("dicts", "Why use dicts?", "Dicts map keys to values."),
    ])
    result = format_topics(ex, topic_index=1)
    assert "Why use tuples?" in result
    assert "Tuples are immutable." in result
    assert "Why use lists?" not in result
    assert "Why use dicts?" not in result


def test_format_topics_index_zero_returns_first_topic():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex, topic_index=0)
    assert "Why use lists?" in result
    assert "Why use tuples?" not in result


def test_format_topics_index_last_returns_last_topic():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
        _topic("dicts", "Why use dicts?", "Dicts map keys to values."),
    ])
    result = format_topics(ex, topic_index=2)
    assert "Why use dicts?" in result
    assert "Why use lists?" not in result
    assert "Why use tuples?" not in result


def test_format_topics_index_out_of_range_returns_all():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex, topic_index=5)
    assert "Why use lists?" in result
    assert "Why use tuples?" in result


def test_format_topics_no_exercise_ignores_index():
    result = format_topics(None, topic_index=0)
    assert result


def test_format_topics_question_may_contain_internal_newlines():
    ex = _ex([
        _topic("lists", "Lists are sequences\nWhy use them?", "Lists hold items."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex, topic_index=0)
    assert "Lists are sequences" in result
    assert "Why use them?" in result
    assert "Why use tuples?" not in result


# ---------------------------------------------------------------------------
# Response output config (structured outputs schema)
# ---------------------------------------------------------------------------


def test_response_output_config_has_scratchpad_property():
    """The student can leave itself private notes (planted bugs, roleplayed
    misconceptions) that future turns replay but the TA never sees."""
    schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]
    assert "scratchpad" in schema["properties"]
    assert schema["properties"]["scratchpad"]["type"] == "string"


def test_response_output_config_scratchpad_is_optional():
    """Optional on purpose: emitting a note is a deliberate act, not a slot to
    habitually fill every turn."""
    schema = RESPONSE_OUTPUT_CONFIG["format"]["schema"]
    assert "scratchpad" not in schema["required"]


def test_response_output_config_response_message_precedes_scratchpad():
    """response_message must stay first so the JSON stream parser can extract it
    as a prefix; scratchpad goes after code, not before."""
    keys = list(RESPONSE_OUTPUT_CONFIG["format"]["schema"]["properties"].keys())
    assert keys.index("response_message") == 0
    assert keys.index("scratchpad") > keys.index("code")


def test_format_topics_invalid_topic_records_skipped():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        "not a topic",
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex)
    assert "Why use lists?" in result
    assert "Why use tuples?" in result


# ---------------------------------------------------------------------------
# Topic resolution by uid
#
# Topics carry uids but were resolved by position, so reordering them in the
# authoring form silently changed which topic a live session was playing.
# ---------------------------------------------------------------------------


def test_format_topics_with_uid_returns_that_topic():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex, topic_uid="tuples")
    assert "Why use tuples?" in result
    assert "Why use lists?" not in result


def test_format_topics_uid_survives_a_reorder():
    """The whole point: the same uid must resolve to the same topic after the
    manager reorders the list."""
    before = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
        _topic("dicts", "Why use dicts?", "Dicts map keys to values."),
    ])
    after = _ex([
        _topic("dicts", "Why use dicts?", "Dicts map keys to values."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
        _topic("lists", "Why use lists?", "Lists are mutable."),
    ])
    assert format_topics(before, topic_uid="lists") == format_topics(after, topic_uid="lists")


def test_format_topics_unknown_uid_returns_all_topics():
    """A topic deleted out from under a live session falls back to the whole
    set rather than to whatever now sits at its old position."""
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex, topic_uid="deleted")
    assert "Why use lists?" in result
    assert "Why use tuples?" in result


def test_format_topics_uid_wins_over_index():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex, topic_uid="tuples", topic_index=0)
    assert "Why use tuples?" in result
    assert "Why use lists?" not in result
