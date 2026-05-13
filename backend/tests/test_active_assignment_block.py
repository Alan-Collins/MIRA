"""Unit tests for active_assignment_policies.render_active_assignment_block."""

from mira.course.active_assignment_policies import (
    DEFAULT_POST_DUE_POLICY,
    DEFAULT_PRE_DUE_POLICY,
    render_active_assignment_block,
)


def test_render_pre_due_block_with_no_addendum() -> None:
    block = render_active_assignment_block(
        assignment_slug="hw1",
        due_at="2026-06-01T23:59:00+00:00",
        is_pre_due=True,
        manager_addendum=None,
    )
    assert '<active_assignment slug="hw1"' in block
    assert 'due_at="2026-06-01T23:59:00+00:00"' in block
    assert "<pre_due_policy>" in block
    assert DEFAULT_PRE_DUE_POLICY in block
    assert "<post_due_policy>" not in block
    assert "<manager_addendum></manager_addendum>" in block


def test_render_pre_due_block_with_addendum() -> None:
    addendum = "Do not give any hints about the loop structure."
    block = render_active_assignment_block(
        assignment_slug="hw1",
        due_at="2026-06-01T23:59:00+00:00",
        is_pre_due=True,
        manager_addendum=addendum,
    )
    assert addendum in block
    assert "<manager_addendum>" in block


def test_render_post_due_block() -> None:
    block = render_active_assignment_block(
        assignment_slug="hw2",
        due_at="2026-05-01T23:59:00+00:00",
        is_pre_due=False,
        manager_addendum=None,
    )
    assert "<post_due_policy>" in block
    assert DEFAULT_POST_DUE_POLICY in block
    assert "<pre_due_policy>" not in block


def test_render_strips_whitespace_addendum() -> None:
    block = render_active_assignment_block(
        assignment_slug="hw1",
        due_at="2026-06-01T23:59:00+00:00",
        is_pre_due=True,
        manager_addendum="   ",
    )
    assert "<manager_addendum></manager_addendum>" in block
