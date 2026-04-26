"""Tests for the student persona format_topics helper."""

from __future__ import annotations

from aibil.personas.student import format_topics
from aibil.storage.exercise_repository import Exercise


def _ex(topics: str) -> Exercise:
    return Exercise(
        id=1,
        kind="ta_office_hours",
        title="T",
        description=None,
        manager_prompt=None,
        topics=topics,
        is_active=True,
        created_at="t",
        updated_at="t",
    )


def test_format_topics_no_exercise_uses_defaults():
    result = format_topics(None)
    assert result


def test_format_topics_no_index_returns_all_topics():
    ex = _ex("Lists\n---\nTuples\n---\nDicts")
    result = format_topics(ex)
    assert "Lists" in result
    assert "Tuples" in result
    assert "Dicts" in result


def test_format_topics_with_index_returns_single_topic():
    ex = _ex("Lists\n---\nTuples\n---\nDicts")
    result = format_topics(ex, topic_index=1)
    assert "Tuples" in result
    assert "Lists" not in result
    assert "Dicts" not in result


def test_format_topics_index_zero_returns_first_topic():
    ex = _ex("Lists\n---\nTuples")
    result = format_topics(ex, topic_index=0)
    assert "Lists" in result
    assert "Tuples" not in result


def test_format_topics_index_last_returns_last_topic():
    ex = _ex("Lists\n---\nTuples\n---\nDicts")
    result = format_topics(ex, topic_index=2)
    assert "Dicts" in result
    assert "Lists" not in result
    assert "Tuples" not in result


def test_format_topics_index_out_of_range_returns_all():
    ex = _ex("Lists\n---\nTuples")
    result = format_topics(ex, topic_index=5)
    assert "Lists" in result
    assert "Tuples" in result


def test_format_topics_no_exercise_ignores_index():
    result = format_topics(None, topic_index=0)
    assert result


def test_format_topics_topic_may_contain_internal_newlines():
    """A topic can span multiple lines; only \n---\n separates topics."""
    ex = _ex("Lists are sequences\nThey hold items\n---\nTuples are immutable")
    result = format_topics(ex, topic_index=0)
    assert "Lists are sequences" in result
    assert "They hold items" in result
    assert "Tuples" not in result


def test_format_topics_blank_topics_skipped():
    ex = _ex("Lists\n---\n\n---\nTuples")
    result = format_topics(ex)
    assert "Lists" in result
    assert "Tuples" in result
