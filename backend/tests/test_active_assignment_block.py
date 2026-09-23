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


# ---------------------------------------------------------------------------
# Assignment selection: dated assignments take precedence over undated ones
# ---------------------------------------------------------------------------


async def test_active_assignment_prefers_dated_over_undated() -> None:
    """A released assignment without a due date must not permanently shadow
    dated assignments (None used to sort before every ISO date)."""
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from mira.orchestration.chat_service import ChatService
    from mira.personas.prompt_loader import PromptLoader
    from mira.personas.registry import build_default_registry
    from mira.ws.connection_manager import ConnectionManager

    now = datetime.now(timezone.utc)
    undated = SimpleNamespace(
        slug="undated", release_at=(now - timedelta(days=3)).isoformat(),
        due_at=None, pre_due_help_policy="", post_due_help_policy="",
    )
    dated = SimpleNamespace(
        slug="dated-hw", release_at=(now - timedelta(days=2)).isoformat(),
        due_at=(now + timedelta(days=2)).isoformat(),
        pre_due_help_policy="hints only", post_due_help_policy="",
    )

    class FakeCourseRepo:
        async def list_runs(self):
            return [SimpleNamespace(id=1)]

        async def list_assignments(self, course_run_id):
            return [undated, dated]

    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    service = ChatService(
        repo=AsyncMock(),
        llm=AsyncMock(),
        runner=None,
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        course_repo=FakeCourseRepo(),
    )

    active = await service._active_assignment_for_student()

    assert active is not None
    assignment, is_pre_due = active
    assert assignment.slug == "dated-hw"
    assert is_pre_due is True


async def test_active_assignment_tolerates_naive_and_unparseable_dates() -> None:
    """A naive ISO date (what a datetime-local input yields) used to raise
    TypeError against the aware `now`, failing every mentor turn."""
    from datetime import datetime, timedelta, timezone
    from pathlib import Path
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from mira.orchestration.chat_service import ChatService
    from mira.personas.prompt_loader import PromptLoader
    from mira.personas.registry import build_default_registry
    from mira.ws.connection_manager import ConnectionManager

    now = datetime.now(timezone.utc)
    naive = SimpleNamespace(
        slug="naive-hw",
        release_at=(now - timedelta(days=1)).replace(tzinfo=None).isoformat(timespec="minutes"),
        due_at=(now + timedelta(days=3)).replace(tzinfo=None).isoformat(timespec="minutes"),
        pre_due_help_policy="", post_due_help_policy="",
    )
    garbage = SimpleNamespace(
        slug="garbage-hw", release_at="9/23/2026 06:00", due_at="9/28/2026 23:59",
        pre_due_help_policy="", post_due_help_policy="",
    )

    class FakeCourseRepo:
        async def list_runs(self):
            return [SimpleNamespace(id=1)]

        async def list_assignments(self, course_run_id):
            return [garbage, naive]

    service = ChatService(
        repo=AsyncMock(),
        llm=AsyncMock(),
        runner=None,
        prompt_loader=PromptLoader(Path(__file__).resolve().parents[1] / "prompts"),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        course_repo=FakeCourseRepo(),
    )

    active = await service._active_assignment_for_student()

    assert active is not None
    assert active[0].slug == "naive-hw"
    assert active[1] is True
