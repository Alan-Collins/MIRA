"""Tests for the student persona format_topics helper."""

from __future__ import annotations

import json

from mira.personas.student import format_topics
from mira.storage.exercise_repository import Exercise


def _topic(uid: str, question: str, component: str) -> dict:
    return {
        "uid": uid,
        "question": question,
        "expected_components": [
            {
                "objective_slug": "tuple-mutability",
                "component": component,
            }
        ],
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
        is_active=True,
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


def test_format_topics_invalid_topic_records_skipped():
    ex = _ex([
        _topic("lists", "Why use lists?", "Lists are mutable."),
        "not a topic",
        _topic("tuples", "Why use tuples?", "Tuples are immutable."),
    ])
    result = format_topics(ex)
    assert "Why use lists?" in result
    assert "Why use tuples?" in result
