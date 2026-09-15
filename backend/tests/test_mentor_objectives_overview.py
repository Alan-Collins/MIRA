"""Tests for the mentor get_objectives_overview tool: state classification,
module time-gating, exclusion, completion, and recommendation ordering."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from mira.learning.mentor_tools import get_objectives_overview
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository

from .conftest import seed_users

NOW = datetime(2026, 6, 14, 12, 0, tzinfo=timezone.utc)
USER = "1"


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "student-1"))
    try:
        yield repo
    finally:
        await repo.close()


async def _mark_completed(sqlite_repo: SqliteRepository, exercise_id: int) -> None:
    await sqlite_repo._conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (f"pair-{exercise_id}", "pair_coding", USER, exercise_id, NOW.isoformat()),
    )
    await sqlite_repo._conn.commit()


async def test_objectives_overview_state_gating_completion_and_ordering(
    sqlite_repo: SqliteRepository,
) -> None:
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-ov", template_id=None, slug="ov-run", title="Overview Run"
    )
    past_module = await course_repo.create_module(
        module_uid="mod-past", course_run_id=run.id, slug="week-01", title="Week 1",
        starts_at=(NOW - timedelta(days=1)).isoformat(),
    )
    future_module = await course_repo.create_module(
        module_uid="mod-future", course_run_id=run.id, slug="week-09", title="Week 9",
        starts_at=(NOW + timedelta(days=10)).isoformat(),
    )

    weak = await course_repo.create_objective(
        objective_uid="obj-weak", course_run_id=run.id, module_id=past_module.id,
        slug="weak", label="Weak",
    )
    await course_repo.create_objective(
        objective_uid="obj-fresh", course_run_id=run.id, module_id=None,
        slug="fresh", label="Fresh",
    )
    mastered = await course_repo.create_objective(
        objective_uid="obj-mastered", course_run_id=run.id, module_id=None,
        slug="mastered", label="Mastered",
    )
    # Omitted: future-module objective and an excluded one.
    await course_repo.create_objective(
        objective_uid="obj-future", course_run_id=run.id, module_id=future_module.id,
        slug="future-topic", label="Future",
    )
    excluded = await course_repo.create_objective(
        objective_uid="obj-excluded", course_run_id=run.id, module_id=None,
        slug="excluded", label="Excluded",
    )
    await course_repo.update_objective(excluded.id, practice_excluded=True)

    # A completed exercise targets "weak"; an uncompleted one targets "fresh".
    weak_ex = await exercise_repo.create(
        kind="pair_coding", title="Weak Drill", course_run_id=run.id,
        objective_ids_json='["weak"]',
    )
    await exercise_repo.create(
        kind="pair_coding", title="Fresh Drill", course_run_id=run.id,
        objective_ids_json='["fresh"]',
    )
    await _mark_completed(sqlite_repo, weak_ex.id)

    for objective_id, status in ((weak.id, "misconception"), (mastered.id, "mastered")):
        await evidence_repo.upsert_objective_state(
            user_id=USER, course_run_id=run.id, objective_id=objective_id,
            current_status=status, trend="stable", latest_evidence_event_id=None,
        )

    result = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="ov-run", at=NOW,
    )

    objectives = result["objectives"]
    slugs = [o["objective"]["slug"] for o in objectives]
    # future-topic and excluded omitted; ordered misconception -> untouched -> mastered.
    assert slugs == ["weak", "fresh", "mastered"]

    by_slug = {o["objective"]["slug"]: o for o in objectives}
    assert by_slug["weak"]["student_state"] == "misconception"
    assert by_slug["fresh"]["student_state"] == "untouched"
    assert by_slug["mastered"]["student_state"] == "mastered"
    assert by_slug["weak"]["targeting_exercises"][0]["student_completed"] is True
    assert by_slug["fresh"]["targeting_exercises"][0]["student_completed"] is False
    assert by_slug["mastered"]["targeting_exercises"] == []


async def test_objectives_overview_surfaces_excluded_as_reference_topics(
    sqlite_repo: SqliteRepository,
) -> None:
    """Practice-excluded objectives are dropped from recommendations but surfaced in a
    separate reference_topics bucket (with criteria labels) so the mentor can still
    advise a student who asks about a taught-but-not-practiced topic. Future-module
    excluded topics stay omitted, like everything else not yet taught."""
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-ref", template_id=None, slug="ref-run", title="Ref Run"
    )
    future_module = await course_repo.create_module(
        module_uid="mod-fut", course_run_id=run.id, slug="week-09", title="Week 9",
        starts_at=(NOW + timedelta(days=10)).isoformat(),
    )
    practiced = await course_repo.create_objective(
        objective_uid="obj-practiced", course_run_id=run.id, module_id=None,
        slug="practiced", label="Practiced",
    )
    ref = await course_repo.create_objective(
        objective_uid="obj-ref", course_run_id=run.id, module_id=None,
        slug="extglob", label="Extended globs",
        description="Awareness only.",
    )
    await course_repo.create_criterion(ref.id, position=0, label="Writes @(a|b)")
    await course_repo.update_objective(ref.id, practice_excluded=True)
    # A future-module excluded objective must NOT surface yet.
    future_ref = await course_repo.create_objective(
        objective_uid="obj-fref", course_run_id=run.id, module_id=future_module.id,
        slug="future-ref", label="Future Ref",
    )
    await course_repo.update_objective(future_ref.id, practice_excluded=True)
    assert practiced.id != ref.id

    result = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="ref-run", at=NOW,
    )

    obj_slugs = [o["objective"]["slug"] for o in result["objectives"]]
    assert obj_slugs == ["practiced"]

    ref_topics = result["reference_topics"]
    ref_slugs = {t["objective"]["slug"] for t in ref_topics}
    assert ref_slugs == {"extglob"}
    topic = ref_topics[0]
    assert topic["objective"]["description"] == "Awareness only."
    # The map names a reference topic; its criteria come only on request.
    assert "criteria" not in topic

    detail = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="ref-run", at=NOW, objective_slugs=["extglob"],
    )
    assert detail["objectives"] == []
    assert [c["label"] for c in detail["reference_topics"][0]["criteria"]] == ["Writes @(a|b)"]


async def test_objectives_overview_excludes_opted_out_when_enabled(
    sqlite_repo: SqliteRepository,
) -> None:
    from mira.storage.config_repository import ConfigRepository
    from mira.storage.optout_repository import (
        OPTOUT_ENABLED_CONFIG_KEY,
        StudentObjectiveOptoutRepository,
    )

    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)
    config_repo = ConfigRepository(sqlite_repo._conn)
    optout_repo = StudentObjectiveOptoutRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-oo", template_id=None, slug="oo-run", title="OO Run"
    )
    keep = await course_repo.create_objective(
        objective_uid="obj-keep", course_run_id=run.id, module_id=None,
        slug="keep", label="Keep",
    )
    drop = await course_repo.create_objective(
        objective_uid="obj-drop", course_run_id=run.id, module_id=None,
        slug="drop", label="Drop",
    )
    await optout_repo.set_optout(USER, drop.id)

    async def _overview():
        return await get_objectives_overview(
            course_repo=course_repo, exercise_repo=exercise_repo,
            evidence_repo=evidence_repo, profile_repo=profile_repo,
            user_id=USER, course_run_slug="oo-run", at=NOW,
            optout_repo=optout_repo, config_repo=config_repo,
        )

    # Disabled (default): both objectives present.
    slugs = [o["objective"]["slug"] for o in (await _overview())["objectives"]]
    assert set(slugs) == {"keep", "drop"}

    # Enabled: the opted-out objective is filtered from recommendations.
    await config_repo.set(OPTOUT_ENABLED_CONFIG_KEY, "true")
    slugs = [o["objective"]["slug"] for o in (await _overview())["objectives"]]
    assert slugs == ["keep"]
    assert keep.id != drop.id


async def test_objectives_overview_includes_all_criteria_and_active_notes(
    sqlite_repo: SqliteRepository,
) -> None:
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-mc", template_id=None, slug="mc-run", title="MC Run"
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-mc", course_run_id=run.id, module_id=None,
        slug="lists", label="Lists",
    )
    first = await course_repo.create_criterion(obj.id, position=0, label="Append")
    second = await course_repo.create_criterion(
        obj.id, position=1, label="Second checklist"
    )
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run.id, objective_id=obj.id, criterion_id=first.id,
        current_status="mastered", trend="stable", latest_evidence_event_id=None,
    )
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run.id, objective_id=obj.id, criterion_id=second.id,
        current_status="struggling", trend="declining", latest_evidence_event_id=None,
    )
    # A course-run-level anchor (note) and an objective-scoped misconception
    # (event ledger — the source of truth, surfaced from the open view).
    await evidence_repo.create_learning_note(
        note_uid="note-anchor", user_id=USER, course_run_id=run.id,
        kind="anchor", body="Knows Rust",
    )
    await evidence_repo.append_event(
        event_uid="mc-1", user_id=USER, course_run_id=run.id, objective_id=obj.id,
        exercise_id=None, conv_id="c0", session_id="s0", status="misconception",
        evidence_kind="student_statement", evidence_excerpt="x",
        interpretation="Thinks lists are immutable", confidence="high",
    )
    await evidence_repo.create_learning_note(
        note_uid="note-resolved", user_id=USER, course_run_id=run.id,
        kind="open_thread", body="Old thread", status="resolved",
    )

    result = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="mc-run", at=NOW,
    )
    detail = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="mc-run", at=NOW, objective_slugs=["lists"],
    )

    entry = next(o for o in detail["objectives"] if o["objective"]["slug"] == "lists")
    # All criteria with their states, on request (mentor is a teaching aid).
    states = {c["label"]: c["student_state"] for c in entry["criteria"]}
    assert states == {"Append": "mastered", "Second checklist": "struggling"}
    # The map keeps only the count, so a weak criterion under the objective still shows.
    summary = next(o for o in result["objectives"] if o["objective"]["slug"] == "lists")
    assert summary["weak_criterion_count"] == 1

    notes = result["learning_notes"]
    bodies = {n["body"] for n in notes}
    # Active notes only; resolved omitted.
    assert bodies == {"Knows Rust", "Thinks lists are immutable"}
    misc = next(n for n in notes if n["kind"] == "misconception")
    assert misc["objective_slug"] == "lists"
    anchor = next(n for n in notes if n["kind"] == "anchor")
    assert anchor["objective_slug"] is None


async def test_objectives_overview_carries_pending_unassisted_per_criterion(
    sqlite_repo: SqliteRepository,
) -> None:
    """The mentor overview flags a criterion capped pending an unassisted demo."""
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-pu", template_id=None, slug="pu-run", title="PU Run"
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-pu", course_run_id=run.id, module_id=None,
        slug="lists", label="Lists",
    )
    capped = await course_repo.create_criterion(obj.id, position=0, label="Append")
    solid = await course_repo.create_criterion(obj.id, position=1, label="Slice")
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run.id, objective_id=obj.id, criterion_id=capped.id,
        current_status="partial", trend="new", latest_evidence_event_id=None,
        pending_unassisted=True,
    )
    await evidence_repo.upsert_criterion_state(
        user_id=USER, course_run_id=run.id, objective_id=obj.id, criterion_id=solid.id,
        current_status="mastered", trend="stable", latest_evidence_event_id=None,
    )

    result = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="pu-run", at=NOW, objective_slugs=["lists"],
    )

    entry = next(o for o in result["objectives"] if o["objective"]["slug"] == "lists")
    pending = {c["label"]: c["pending_unassisted"] for c in entry["criteria"]}
    assert pending == {"Append": True, "Slice": False}

    overview = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="pu-run", at=NOW,
    )
    assert overview["objectives"][0]["pending_unassisted"] is True


async def test_objectives_overview_unknown_run_returns_error(
    sqlite_repo: SqliteRepository,
) -> None:
    course_repo = CourseRepository(sqlite_repo._conn)
    result = await get_objectives_overview(
        course_repo=course_repo,
        exercise_repo=ExerciseRepository(sqlite_repo._conn),
        evidence_repo=EvidenceRepository(sqlite_repo._conn),
        profile_repo=ProfileRepository(sqlite_repo._conn),
        user_id=USER, course_run_slug="nope", at=NOW,
    )
    assert result["error"] == "course_run_not_found"


async def test_objectives_overview_exposes_each_criterion_verb(
    sqlite_repo: SqliteRepository,
) -> None:
    """The verb the exercise-kind routing rule turns on must be visible.

    `mentor_exercise_authoring_guide.md` tells the mentor to check the criterion
    verbs here before choosing a kind, and `evaluate_verb_kind_fit` blocks
    creation on exactly those verbs. Without the field the instruction is
    unactionable: the mentor can only guess a classification from the label, and
    finds out it guessed wrong when the create tool refuses it.
    """
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-verb", template_id=None, slug="verb-run", title="Verb Run"
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-verb", course_run_id=run.id, module_id=None,
        slug="files", label="Read a text file",
    )
    await course_repo.create_criterion(
        obj.id, position=0, label="Opens a file with a context manager",
        verb="writes_implements",
    )
    await course_repo.create_criterion(
        obj.id, position=1, label="Fixes code that leaves a handle open",
        verb="debugs_corrects",
    )

    result = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="verb-run", at=NOW, objective_slugs=["files"],
    )

    entry = next(o for o in result["objectives"] if o["objective"]["slug"] == "files")
    assert {c["label"]: c["verb"] for c in entry["criteria"]} == {
        "Opens a file with a context manager": "writes_implements",
        "Fixes code that leaves a handle open": "debugs_corrects",
    }


async def test_objective_summary_exposes_each_criterion_verb(
    sqlite_repo: SqliteRepository,
) -> None:
    """The other tool that lists criteria carries the verb too.

    A mentor that drilled into one objective rather than reading the overview
    must not lose the field the routing rule needs.
    """
    from mira.learning.mentor_tools import get_objective_summary

    course_repo = CourseRepository(sqlite_repo._conn)
    run = await course_repo.create_run(
        run_uid="run-verb2", template_id=None, slug="verb-run2", title="Verb Run 2"
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-verb2", course_run_id=run.id, module_id=None,
        slug="recursion", label="Trace a recursive call",
    )
    await course_repo.create_criterion(
        obj.id, position=0, label="Predicts the output of a recursive call",
        verb="predicts_traces",
    )

    result = await get_objective_summary(
        course_repo=course_repo, course_run_slug="verb-run2",
        objective_slug="recursion",
    )

    assert [c["verb"] for c in result["criteria"]] == ["predicts_traces"]


async def test_objectives_overview_names_each_objectives_module_and_language(
    sqlite_repo: SqliteRepository,
) -> None:
    """An objective's label rarely names its language ("For loops"), and the mentor
    guessed from the slug — which is how a request for Bash loops became Python.
    Each entry now carries the module it belongs to and that module's language."""
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    evidence_repo = EvidenceRepository(sqlite_repo._conn)
    profile_repo = ProfileRepository(sqlite_repo._conn)

    run = await course_repo.create_run(
        run_uid="run-lang", template_id=None, slug="lang-run", title="Lang Run"
    )
    bash = await course_repo.create_section(
        section_uid="sec-lang-bash", course_run_id=run.id, slug="bash", title="Bash",
        language="bash",
    )
    module = await course_repo.create_module(
        module_uid="mod-lang-loops", course_run_id=run.id, section_id=bash.id,
        slug="bash-loops", title="Bash loops",
    )
    await course_repo.create_objective(
        objective_uid="obj-lang-for", course_run_id=run.id, module_id=module.id,
        slug="for-loops", label="For loops",
    )

    result = await get_objectives_overview(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=evidence_repo, profile_repo=profile_repo,
        user_id=USER, course_run_slug="lang-run", at=NOW,
    )

    entry = next(o for o in result["objectives"] if o["objective"]["slug"] == "for-loops")
    assert entry["module_slug"] == "bash-loops"
    assert entry["language"] == "bash"


# --- two depths: the map, and the objectives the mentor asks about -------------
#
# The overview used to carry every criterion of every objective, plus each
# targeting exercise's completion counts — 68k characters for a 44-objective
# course, 41 of them untouched — and it is replayed on every later call in the
# conversation. Criteria only matter for the objective the mentor is about to
# target, so they come on request.


async def _two_objective_course(sqlite_repo):
    course_repo = CourseRepository(sqlite_repo._conn)
    exercise_repo = ExerciseRepository(sqlite_repo._conn)
    run = await course_repo.create_run(
        run_uid="run-depth", template_id=None, slug="depth-run", title="Depth Run"
    )
    future = await course_repo.create_module(
        module_uid="mod-depth-future", course_run_id=run.id, slug="later", title="Later",
        starts_at=(NOW + timedelta(days=10)).isoformat(),
    )
    for slug in ("loops", "files"):
        obj = await course_repo.create_objective(
            objective_uid=f"obj-depth-{slug}", course_run_id=run.id, module_id=None,
            slug=slug, label=slug.title(),
        )
        await course_repo.create_criterion(obj.id, position=0, label=f"Writes {slug}")
    await course_repo.create_objective(
        objective_uid="obj-depth-future", course_run_id=run.id, module_id=future.id,
        slug="future-topic", label="Future",
    )
    await exercise_repo.create(
        kind="pair_coding", title="Loop drill", course_run_id=run.id,
        objective_ids_json='["loops"]',
    )
    return dict(
        course_repo=course_repo, exercise_repo=exercise_repo,
        evidence_repo=EvidenceRepository(sqlite_repo._conn),
        profile_repo=ProfileRepository(sqlite_repo._conn),
        user_id=USER, course_run_slug="depth-run", at=NOW,
    )


async def test_the_map_carries_no_criteria_and_a_lean_exercise_list(
    sqlite_repo: SqliteRepository,
) -> None:
    kwargs = await _two_objective_course(sqlite_repo)

    result = await get_objectives_overview(**kwargs)

    loops = next(o for o in result["objectives"] if o["objective"]["slug"] == "loops")
    assert "criteria" not in loops
    assert loops["weak_criterion_count"] == 0
    assert loops["pending_unassisted"] is False
    assert loops["targeting_exercises"] == [
        {"title": "Loop drill", "kind": "pair_coding", "student_completed": False}
    ]


async def test_objective_slugs_returns_only_those_objectives_in_full(
    sqlite_repo: SqliteRepository,
) -> None:
    kwargs = await _two_objective_course(sqlite_repo)

    result = await get_objectives_overview(
        **kwargs, objective_slugs=["loops", "no-such-objective", "future-topic"]
    )

    assert [o["objective"]["slug"] for o in result["objectives"]] == ["loops"]
    loops = result["objectives"][0]
    assert [c["label"] for c in loops["criteria"]] == ["Writes loops"]
    assert loops["targeting_exercises"][0]["completion"]["state"]
    # A not-yet-started module stays hidden at every depth.
    assert result["not_found"] == ["no-such-objective", "future-topic"]
    # The map's conversation-level extras are not repeated on a drill-down.
    assert "learning_notes" not in result
