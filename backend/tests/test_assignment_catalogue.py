"""The mentor's assignment catalogue (system prompt) and status (per turn)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from mira.course.assignment_catalogue import (
    load_released_assignments,
    render_assignment_catalogue,
    render_assignment_status,
)
from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository

NOW = datetime(2026, 9, 23, 15, 0, tzinfo=timezone.utc)  # 11:00 in New York


@pytest.fixture
async def repo(tmp_path: Path):
    sqlite = SqliteRepository(tmp_path / "t.sqlite")
    await sqlite.connect()
    try:
        yield CourseRepository(sqlite._conn)
    finally:
        await sqlite.close()


async def _run(repo: CourseRepository, slug: str = "bio", *, published: bool = False):
    run = await repo.create_run(
        run_uid=f"r-{slug}", template_id=None, slug=slug, title="Bio",
        timezone="America/New_York",
    )
    if published:
        await repo.update_run(run.id, published=True)
    return run


async def _assignment(repo: CourseRepository, run_id: int, slug: str, **kw):
    defaults = dict(
        title=slug.title(), prompt_body="Prompt", status="available",
        release_at="2026-09-16T06:00:00-04:00", due_at="2026-09-21T23:59:00-04:00",
        synopsis="", aliases=(),
    )
    defaults.update(kw)
    return await repo.create_assignment(
        assignment_uid=f"a-{slug}", course_run_id=run_id, module_id=None, slug=slug,
        **defaults,
    )


async def test_load_keeps_released_assignments_only(repo: CourseRepository) -> None:
    run = await _run(repo)
    await _assignment(repo, run.id, "released")
    await _assignment(repo, run.id, "future", release_at="2026-09-30T06:00:00-04:00")
    await _assignment(repo, run.id, "archived", archived_at="2026-09-20T00:00:00+00:00")
    await _assignment(repo, run.id, "legacy-garbage", release_at="9/23/2026 06:00")
    await _assignment(repo, run.id, "naive", release_at="2026-09-20T06:00")

    [group] = await load_released_assignments(repo, ["bio"], NOW)

    assert [a.slug for a in group.assignments] == ["naive", "released"]  # same due date: by slug


async def test_load_orders_by_due_date_then_slug(repo: CourseRepository) -> None:
    run = await _run(repo)
    await _assignment(repo, run.id, "b-later", due_at="2026-09-28T23:59:00-04:00")
    await _assignment(repo, run.id, "a-undated", due_at=None)
    await _assignment(repo, run.id, "c-sooner", due_at="2026-09-21T23:59:00-04:00")

    [group] = await load_released_assignments(repo, ["bio"], NOW)

    assert [a.slug for a in group.assignments] == ["c-sooner", "b-later", "a-undated"]


async def test_load_without_resolved_slugs_uses_the_sole_run(repo: CourseRepository) -> None:
    run = await _run(repo)
    await _assignment(repo, run.id, "hw")

    groups = await load_released_assignments(repo, None, NOW)

    assert [g.run.slug for g in groups] == ["bio"]


async def test_load_with_resolved_slugs_ignores_other_runs(repo: CourseRepository) -> None:
    mine = await _run(repo, "bio")
    other = await _run(repo, "chem")
    await _assignment(repo, mine.id, "mine")
    await _assignment(repo, other.id, "theirs")

    groups = await load_released_assignments(repo, ["bio"], NOW)

    assert [a.slug for g in groups for a in g.assignments] == ["mine"]


async def test_catalogue_lists_names_synopsis_and_dates_in_run_timezone(
    repo: CourseRepository,
) -> None:
    run = await _run(repo)
    await _assignment(
        repo, run.id, "homolog-identify", title="Homolog_identify",
        release_at="2026-09-23T06:00:00-04:00", due_at="2026-09-28T23:59:00-04:00",
        synopsis="Extend find_homologs.sh with Bash loops over a BED file",
        aliases=("Exercise 4", "HW4"),
    )
    groups = await load_released_assignments(repo, ["bio"], NOW)

    text = render_assignment_catalogue(groups)

    assert "`homolog-identify`" in text
    assert "Homolog_identify" in text
    assert "Exercise 4, HW4" in text
    assert "Extend find_homologs.sh with Bash loops over a BED file" in text
    assert "Mon 28 Sep 2026 23:59" in text
    assert "America/New_York" in text


async def test_catalogue_does_not_depend_on_the_time_of_the_turn(
    repo: CourseRepository,
) -> None:
    """The catalogue rides in the cached system prefix: two turns an hour apart
    with no release or edit between them must render byte-identical text."""
    run = await _run(repo)
    await _assignment(repo, run.id, "hw", due_at="2026-09-23T15:30:00+00:00")

    first = render_assignment_catalogue(await load_released_assignments(repo, ["bio"], NOW))
    later = NOW.replace(hour=16)  # now past the due date
    second = render_assignment_catalogue(await load_released_assignments(repo, ["bio"], later))

    assert first == second


def test_catalogue_says_so_when_nothing_is_released() -> None:
    text = render_assignment_catalogue([])

    assert "No assignments have been released" in text


async def test_status_names_the_time_and_the_open_assignment_with_its_policy(
    repo: CourseRepository,
) -> None:
    run = await _run(repo)
    await _assignment(repo, run.id, "old", due_at="2026-09-21T23:59:00-04:00")
    await _assignment(
        repo, run.id, "current", due_at="2026-09-28T23:59:00-04:00",
        pre_due_help_policy="Student-led help only.",
    )
    groups = await load_released_assignments(repo, ["bio"], NOW)

    text = render_assignment_status(groups, NOW)

    assert "Wed 23 Sep 2026 11:00 America/New_York" in text
    assert "Open (before its due date): `current`" in text
    assert "Student-led help only." in text
    assert 'assignment="old"' not in text


async def test_status_points_at_the_most_recent_when_none_is_open(
    repo: CourseRepository,
) -> None:
    run = await _run(repo)
    await _assignment(repo, run.id, "older", due_at="2026-09-14T23:59:00-04:00")
    await _assignment(
        repo, run.id, "recent", due_at="2026-09-21T23:59:00-04:00",
        post_due_help_policy="Walk through the solution freely.",
    )
    groups = await load_released_assignments(repo, ["bio"], NOW)

    text = render_assignment_status(groups, NOW)

    assert "No assignment is open" in text
    assert "`recent`" in text
    assert "Walk through the solution freely." in text
    assert "`older`" not in text


def test_status_is_empty_when_nothing_is_released() -> None:
    assert render_assignment_status([], NOW) == ""
