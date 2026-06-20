"""Shared system-prompt helper tests (prompt_context)."""

from __future__ import annotations

from mira.orchestration.prompt_context import hidden_tests_block
from mira.storage.exercise_repository import Exercise


def _exercise(hidden_tests: str | None) -> Exercise:
    return Exercise(
        id=1,
        kind="pair_coding",
        title="T",
        description="d",
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        hidden_tests=hidden_tests,
    )


def test_hidden_tests_block_empty_for_none_exercise():
    assert hidden_tests_block(None) == ""


def test_hidden_tests_block_empty_when_no_hidden_tests():
    assert hidden_tests_block(_exercise(None)) == ""
    assert hidden_tests_block(_exercise("")) == ""
    assert hidden_tests_block(_exercise("   ")) == ""


def test_hidden_tests_block_wraps_source_in_delimiter():
    src = "assert add(1, 2) == 3, 'addition is wrong'"
    block = hidden_tests_block(_exercise(src))
    assert "<hidden_tests>" in block
    assert "</hidden_tests>" in block
    assert src in block
