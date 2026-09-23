"""What the mentor knows about the student's assignments, split by how often it changes.

The **catalogue** — every released assignment's slug, title, other names, synopsis and
dates — goes in the mentor's system prompt. It changes only when an assignment is
released or edited, so it stays inside the cached prefix. It must therefore never depend
on the time of the turn: dates are absolute and nothing is labelled "open" or "overdue".

The **status** — the current time, which assignments are open, and the help policy for
their phase — changes as due dates pass, so it rides in the final user turn with the
other per-turn context (``orchestration.prompt_context.with_session_context``).

Before this, the mentor was told about one "active" assignment by slug alone, so a
student's "homework 3" or "Exercise 4" could not be matched to anything and the mentor
guessed slugs (``current``, ``assignment-1``) that the lookup tool rejected.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..storage.course_repository import CourseAssignment, CourseRepository, CourseRun
from .active_assignment_policies import render_help_policy
from .visibility import is_window_visible, parse_schedule_timestamp


@dataclass(frozen=True)
class RunAssignments:
    run: CourseRun
    # Released and visible, soonest due first; undated last.
    assignments: list[CourseAssignment]


def _zone(run: CourseRun) -> ZoneInfo:
    try:
        return ZoneInfo(run.timezone or "UTC")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("UTC")


def _fmt(moment: datetime | None, run: CourseRun) -> str | None:
    """A moment as wall-clock time in the run's zone, e.g. ``Mon 28 Sep 2026 23:59``."""
    if moment is None:
        return None
    return moment.astimezone(_zone(run)).strftime("%a %d %b %Y %H:%M")


def _due_key(assignment: CourseAssignment) -> tuple[bool, datetime, str]:
    due = parse_schedule_timestamp(assignment.due_at)
    return (due is None, due or datetime.max.replace(tzinfo=timezone.utc), assignment.slug)


async def load_released_assignments(
    course_repo: CourseRepository,
    run_slugs: list[str] | None,
    now: datetime,
) -> list[RunAssignments]:
    """The student's runs and the assignments released in each.

    ``run_slugs`` is the caller's resolution of the student's runs
    (``resolve_course_run_slugs``). ``None`` means nothing resolved them, and falls
    back to the same rule: every published run, else the sole run.
    """
    runs = await course_repo.list_runs()
    if run_slugs is None:
        published = [r for r in runs if getattr(r, "published", False)]
        runs = published or (runs if len(runs) == 1 else [])
    else:
        runs = [r for r in runs if r.slug in run_slugs]
    groups: list[RunAssignments] = []
    for run in runs:
        released = [
            a for a in await course_repo.list_assignments(run.id)
            if is_window_visible(
                status=a.status,
                available_from=a.release_at,
                available_until=None,
                archived_at=a.archived_at,
                now=now,
            )[0]
        ]
        released.sort(key=_due_key)
        groups.append(RunAssignments(run=run, assignments=released))
    return groups


def render_assignment_catalogue(groups: list[RunAssignments]) -> str:
    """System-prompt block listing every released assignment. Time-independent."""
    lines = ["<assignment_catalogue>"]
    listed = [g for g in groups if g.assignments]
    if not listed:
        lines.append("No assignments have been released in the student's course.")
    for group in listed:
        run = group.run
        lines.append(
            f"Course run `{run.slug}` (times in {run.timezone or 'UTC'}):"
        )
        for a in group.assignments:
            entry = f'- `{a.slug}`: "{a.title}".'
            if a.aliases:
                entry += f" Also called: {', '.join(a.aliases)}."
            released = _fmt(parse_schedule_timestamp(a.release_at), run)
            due = _fmt(parse_schedule_timestamp(a.due_at), run)
            if released:
                entry += f" Released {released}."
            entry += f" Due {due}." if due else " No due date."
            if a.synopsis:
                entry += f" About: {a.synopsis}"
            lines.append(entry)
    lines.append("</assignment_catalogue>")
    return "\n".join(lines)


def render_assignment_status(groups: list[RunAssignments], now: datetime) -> str:
    """Per-turn block: the time, what is open, and the help policy that applies.

    Empty when nothing is released. When nothing is open, the most recently due
    assignment stands in, since "the assignment" then most likely means that one.
    """
    released = [(g.run, a) for g in groups for a in g.assignments]
    if not released:
        return ""
    run0 = groups[0].run
    open_, past = [], []
    for run, a in released:
        due = parse_schedule_timestamp(a.due_at)
        (open_ if due is None or now < due else past).append((run, a))

    lines = [f'<assignment_status now="{_fmt(now, run0)} {run0.timezone or "UTC"}">']
    if open_:
        slugs = ", ".join(f"`{a.slug}`" for _, a in open_)
        lines.append(f"Open (before its due date): {slugs}.")
        for _, a in open_:
            lines.append(render_help_policy(a, is_pre_due=True))
    else:
        run, latest = max(past, key=lambda item: parse_schedule_timestamp(item[1].due_at))
        lines.append(
            "No assignment is open. Most recently due: "
            f"`{latest.slug}` (due {_fmt(parse_schedule_timestamp(latest.due_at), run)})."
        )
        lines.append(render_help_policy(latest, is_pre_due=False))
    lines.append("</assignment_status>")
    return "\n".join(lines)
