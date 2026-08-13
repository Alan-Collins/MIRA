from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from .conftest import seed_users
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


NOW = datetime(2026, 5, 10, 12, 0, tzinfo=timezone.utc)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "student-1"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


async def _count(sqlite_repo: SqliteRepository, table: str, where: str = "1 = 1", params: tuple = ()) -> int:
    async with sqlite_repo._conn.execute(f"SELECT COUNT(*) FROM {table} WHERE {where}", params) as cur:
        row = await cur.fetchone()
    return row[0]


async def _seed_run_with_module_children(repo: CourseRepository, *, suffix: str = ""):
    run = await repo.create_run(
        run_uid=f"run-delete{suffix}",
        template_id=None,
        slug=f"delete-run{suffix}",
        title="Delete Run",
    )
    module = await repo.create_module(
        module_uid=f"mod-delete{suffix}",
        course_run_id=run.id,
        slug=f"module{suffix}",
        title="Module",
    )
    material = await repo.create_material(
        material_uid=f"mat-delete{suffix}",
        course_run_id=run.id,
        module_id=module.id,
        slug=f"material{suffix}",
        title="Material",
        content_type="markdown",
        body="# Material",
    )
    assignment = await repo.create_assignment(
        assignment_uid=f"asn-delete{suffix}",
        course_run_id=run.id,
        module_id=module.id,
        slug=f"assignment{suffix}",
        title="Assignment",
        prompt_body="Prompt",
    )
    objective = await repo.create_objective(
        objective_uid=f"obj-delete{suffix}",
        course_run_id=run.id,
        module_id=module.id,
        slug=f"objective{suffix}",
        label="Objective",
    )
    return run, module, material, assignment, objective


async def test_objective_coverage_classifies_covered_excluded_uncovered(
    repo: CourseRepository, exercise_repo: ExerciseRepository
) -> None:
    run = await repo.create_run(
        run_uid="run-cov", template_id=None, slug="cov-run", title="Coverage Run"
    )
    await repo.create_objective(
        objective_uid="obj-covered", course_run_id=run.id, module_id=None,
        slug="covered", label="Covered",
    )
    await repo.create_objective(
        objective_uid="obj-uncovered", course_run_id=run.id, module_id=None,
        slug="uncovered", label="Uncovered",
    )
    excluded = await repo.create_objective(
        objective_uid="obj-excluded", course_run_id=run.id, module_id=None,
        slug="excluded", label="Excluded",
    )
    await repo.update_objective(excluded.id, practice_excluded=True)
    # A candidate (non-approved) objective must be ignored entirely by the gate.
    await repo.create_objective(
        objective_uid="obj-candidate", course_run_id=run.id, module_id=None,
        slug="candidate", label="Candidate", status="candidate",
    )

    # A live exercise targets "covered"; an archived exercise targets "uncovered"
    # (archived must not count as coverage).
    await exercise_repo.create(
        kind="pair_coding", title="Live", course_run_id=run.id,
        objective_ids_json='["covered"]',
    )
    await exercise_repo.create(
        kind="pair_coding", title="Archived", course_run_id=run.id,
        status="archived", objective_ids_json='["uncovered"]',
    )

    coverage = await repo.objective_coverage(run.id, exercise_repo=exercise_repo)
    by_slug = {c.objective.slug: c for c in coverage}

    assert set(by_slug) == {"covered", "uncovered", "excluded"}  # candidate excluded
    assert by_slug["covered"].covered is True
    assert [e.title for e in by_slug["covered"].targeting_exercises] == ["Live"]
    assert by_slug["uncovered"].covered is False
    assert by_slug["excluded"].covered is False


async def test_objective_coverage_ignores_test_draft_clones(
    repo: CourseRepository, exercise_repo: ExerciseRepository
) -> None:
    """A manager test-run clones an exercise; the clone must not double-count."""
    run = await repo.create_run(
        run_uid="run-draft", template_id=None, slug="draft-run", title="Draft Run"
    )
    await repo.create_objective(
        objective_uid="obj-drafted", course_run_id=run.id, module_id=None,
        slug="drafted", label="Drafted",
    )
    source = await exercise_repo.create(
        kind="pair_coding", title="Source", course_run_id=run.id,
        objective_ids_json='["drafted"]',
    )
    await exercise_repo.create(
        kind="pair_coding", title="Source", course_run_id=run.id,
        objective_ids_json='["drafted"]',
        is_test_draft=True, test_draft_source_id=source.id,
    )

    coverage = await repo.objective_coverage(run.id, exercise_repo=exercise_repo)
    by_slug = {c.objective.slug: c for c in coverage}

    assert [e.id for e in by_slug["drafted"].targeting_exercises] == [source.id]


async def test_create_get_list_update_course_template(repo: CourseRepository) -> None:
    template = await repo.create_template(
        template_uid="tmpl-intro-python",
        slug="intro-python",
        title="Intro Python",
        description="Reusable course shell",
    )

    updated = await repo.update_template(template.id, title="Intro Python Updated")

    assert (await repo.get_template(template.id)).title == "Intro Python Updated"
    assert (await repo.get_template_by_slug("intro-python")).id == template.id
    assert [item.slug for item in await repo.list_templates()] == ["intro-python"]
    assert updated.updated_at >= template.created_at


async def test_create_get_list_update_course_run_and_modules(repo: CourseRepository) -> None:
    template = await repo.create_template(
        template_uid="tmpl-cs1",
        slug="cs1",
        title="CS1",
    )
    run = await repo.create_run(
        run_uid="run-cs1-spring-2027",
        template_id=template.id,
        slug="cs1-spring-2027",
        title="CS1 Spring 2027",
        starts_at="2027-01-10T00:00:00+00:00",
        ends_at="2027-05-10T00:00:00+00:00",
    )
    module = await repo.create_module(
        module_uid="mod-week-01",
        course_run_id=run.id,
        slug="week-01",
        title="Week 1",
        position=1,
    )

    updated_run = await repo.update_run(run.id, title="CS1 Spring")
    updated_module = await repo.update_module(module.id, title="Week 1: Values")

    assert (await repo.get_run_by_slug("cs1-spring-2027")).title == "CS1 Spring"
    assert [item.slug for item in await repo.list_runs()] == ["cs1-spring-2027"]
    assert [item.slug for item in await repo.list_modules(run.id)] == ["week-01"]
    assert updated_run.updated_at >= run.created_at
    assert updated_module.title == "Week 1: Values"


async def test_list_modules_groups_by_section_order(repo: CourseRepository) -> None:
    """Modules come back section by section, in each section's own order.

    Module ``position`` is per-section, so ordering the flat list by position
    alone interleaves the sections ("Bash 1", "Python 1", "Bash 2", ...).
    Titles/slugs never enter the ordering — only the section's position and the
    module's position within it.
    """
    run = await repo.create_run(
        run_uid="run-order", template_id=None, slug="order-run", title="Order Run"
    )
    # "Python" is the *first* section despite sorting after "Bash" by name.
    python = await repo.create_section(
        section_uid="sec-python", course_run_id=run.id, slug="python", title="Python", position=0,
    )
    bash = await repo.create_section(
        section_uid="sec-bash", course_run_id=run.id, slug="bash", title="Bash", position=1,
    )
    # Created out of order, and each section restarts its module positions at 0.
    for section, slug, title, position in (
        (bash, "bash-2", "Bash 2", 1),
        (python, "python-2", "Python 2", 1),
        (bash, "bash-1", "Bash 1", 0),
        (python, "python-1", "Python 1", 0),
    ):
        await repo.create_module(
            module_uid=f"mod-{slug}", course_run_id=run.id, section_id=section.id,
            slug=slug, title=title, position=position,
        )

    assert [m.title for m in await repo.list_modules(run.id)] == [
        "Python 1", "Python 2", "Bash 1", "Bash 2",
    ]


async def test_section_and_module_language(repo: CourseRepository) -> None:
    run = await repo.create_run(
        run_uid="run-lang", template_id=None, slug="lang-run", title="Lang Run"
    )
    # Section language defaults to python and is a concrete value.
    section = await repo.create_section(
        section_uid="sec-py", course_run_id=run.id, slug="python-basics", title="Python Basics"
    )
    assert section.language == "python"

    bash_section = await repo.create_section(
        section_uid="sec-sh", course_run_id=run.id, slug="shell", title="Shell",
        language="bash",
    )
    assert bash_section.language == "bash"

    # Module language is nullable (null = inherit its section) but can override.
    inheriting = await repo.create_module(
        module_uid="mod-inherit", course_run_id=run.id, section_id=section.id,
        slug="m-inherit", title="Inherit",
    )
    assert inheriting.language is None

    overriding = await repo.create_module(
        module_uid="mod-override", course_run_id=run.id, section_id=section.id,
        slug="m-override", title="Override", language="bash",
    )
    assert overriding.language == "bash"

    # Updates round-trip and re-fetch confirms persistence.
    updated_section = await repo.update_section(section.id, language="bash")
    assert updated_section.language == "bash"
    updated_module = await repo.update_module(inheriting.id, language="python")
    assert updated_module.language == "python"
    assert (await repo.get_section(section.id)).language == "bash"
    assert (await repo.get_module(inheriting.id)).language == "python"


async def test_create_get_list_materials_and_assignments(repo: CourseRepository) -> None:
    run = await repo.create_run(
        run_uid="run-python",
        template_id=None,
        slug="python-fall",
        title="Python Fall",
    )
    module = await repo.create_module(
        module_uid="mod-lists",
        course_run_id=run.id,
        slug="lists",
        title="Lists",
    )

    material = await repo.create_material(
        material_uid="mat-lists",
        course_run_id=run.id,
        module_id=module.id,
        slug="lists-notes",
        title="Lists Notes",
        content_type="markdown",
        body="# Lists",
        available_from="2026-05-10T11:00:00+00:00",
    )
    assignment = await repo.create_assignment(
        assignment_uid="asn-lists",
        course_run_id=run.id,
        module_id=module.id,
        slug="lists-hw",
        title="Lists HW",
        prompt_body="Practice lists",
        solution_body="Use append",
        solution_visible_from="2026-05-10T13:00:00+00:00",
    )

    assert (await repo.get_material(material.id)).slug == "lists-notes"
    assert [item.slug for item in await repo.list_materials(run.id)] == ["lists-notes"]
    assert (await repo.get_assignment(assignment.id)).slug == "lists-hw"
    assert [item.slug for item in await repo.list_assignments(run.id)] == ["lists-hw"]


async def test_material_visibility_preview_returns_visible_and_hidden_reasons(repo: CourseRepository) -> None:
    run = await repo.create_run(run_uid="run-vis", template_id=None, slug="vis", title="Vis")
    await repo.create_material(
        material_uid="mat-visible",
        course_run_id=run.id,
        module_id=None,
        slug="visible",
        title="Visible",
        content_type="text",
        body="ready",
        available_from="2026-05-10T11:00:00+00:00",
    )
    await repo.create_material(
        material_uid="mat-hidden",
        course_run_id=run.id,
        module_id=None,
        slug="hidden",
        title="Hidden",
        content_type="text",
        body="later",
        available_from="2026-05-10T13:00:00+00:00",
    )

    preview = await repo.preview_visibility(run.id, now=NOW)

    assert [item.record.slug for item in preview.materials if item.visible] == ["visible"]
    hidden = [item for item in preview.materials if not item.visible]
    assert hidden[0].record.slug == "hidden"
    assert hidden[0].reason == "before_available_from"


async def test_assignment_solution_visibility_strips_locked_solution(repo: CourseRepository) -> None:
    run = await repo.create_run(run_uid="run-sol", template_id=None, slug="sol", title="Sol")
    assignment = await repo.create_assignment(
        assignment_uid="asn-sol",
        course_run_id=run.id,
        module_id=None,
        slug="sol-hw",
        title="Sol HW",
        prompt_body="Solve it",
        solution_body="Secret answer",
        solution_visible_from="2026-05-10T13:00:00+00:00",
    )

    locked = await repo.get_assignment_for_student(assignment.id, now=NOW)
    unlocked = await repo.get_assignment_for_student(
        assignment.id,
        now=datetime(2026, 5, 10, 14, 0, tzinfo=timezone.utc),
    )

    assert locked.solution_body is None
    assert unlocked.solution_body == "Secret answer"


async def test_objective_candidate_persists_criteria_as_objects(
    repo: CourseRepository,
) -> None:
    run = await repo.create_run(run_uid="run-c", template_id=None, slug="cand-run", title="Cand")
    module = await repo.create_module(
        module_uid="mod-c", course_run_id=run.id, slug="m1", title="M1"
    )
    criteria = [
        {"label": "First criterion"},
        {"label": "Second criterion"},
    ]
    candidate = await repo.create_objective_candidate(
        candidate_uid="cand-1",
        course_run_id=run.id,
        module_id=module.id,
        slug="obj",
        label="An objective",
        criteria=criteria,
    )

    # Stored candidate criteria are normalized to carry a verb (inferred from the label,
    # defaulting to ``literal`` when the leading verb is unknown).
    expected = [
        {"label": "First criterion", "verb": "literal"},
        {"label": "Second criterion", "verb": "literal"},
    ]
    assert candidate.criteria == expected
    listed = await repo.list_objective_candidates(course_run_id=run.id)
    assert listed[0].criteria == expected


async def test_mastery_criterion_verb_roundtrip(repo: CourseRepository) -> None:
    run = await repo.create_run(run_uid="run-v", template_id=None, slug="verb-run", title="V")
    objective = await repo.create_objective(
        objective_uid="obj-v", course_run_id=run.id, module_id=None, slug="obj", label="Objective"
    )
    # Default verb is the literal fallback.
    default = await repo.create_criterion(objective.id, position=0, label="Some criterion")
    assert default.verb == "literal"
    # Explicit verb round-trips.
    explicit = await repo.create_criterion(
        objective.id, position=1, label="Writes a loop", verb="writes_implements"
    )
    assert explicit.verb == "writes_implements"
    # An unknown verb is coerced to the literal fallback rather than stored raw.
    coerced = await repo.create_criterion(
        objective.id, position=2, label="Does a thing", verb="bogus_verb"
    )
    assert coerced.verb == "literal"
    # update_criterion changes the verb.
    updated = await repo.update_criterion(explicit.id, verb="debugs_corrects")
    assert updated.verb == "debugs_corrects"
    fetched = await repo.get_criterion(explicit.id)
    assert fetched is not None and fetched.verb == "debugs_corrects"


async def test_delete_run_cascades_modules_materials_assignments_objectives(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run, module, material, assignment, objective = await _seed_run_with_module_children(repo)
    exercise = await exercise_repo.create(
        kind="ta_office_hours",
        title="Course exercise",
        course_run_id=run.id,
        module_id=module.id,
        exercise_uid="ex-delete",
        slug="exercise-delete",
    )

    await repo.delete_run(run.id)

    assert await repo.get_run(run.id) is None
    assert await repo.get_module(module.id) is None
    assert await repo.get_material(material.id) is None
    assert await repo.get_assignment(assignment.id) is None
    assert await repo.get_objective(objective.id) is None
    assert await exercise_repo.get(exercise.id) is None
    assert await _count(sqlite_repo, "course_runs", "id = ?", (run.id,)) == 0


async def test_delete_run_cascades_exercises_and_user_exercise_state(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run, module, *_ = await _seed_run_with_module_children(repo, suffix="-state")
    exercise = await exercise_repo.create(
        kind="ta_office_hours",
        title="Exercise with state",
        course_run_id=run.id,
        module_id=module.id,
        exercise_uid="ex-state",
        slug="exercise-state",
    )
    await sqlite_repo._conn.execute(
        "INSERT INTO user_exercise_state"
        " (user_id, exercise_id, topic_uid, status, updated_at)"
        " VALUES (?, ?, ?, ?, ?)",
        (1, exercise.id, "", "in_progress", _now_iso()),
    )
    await sqlite_repo._conn.commit()

    await repo.delete_run(run.id)

    assert await exercise_repo.get(exercise.id) is None
    assert await _count(sqlite_repo, "user_exercise_state", "exercise_id = ?", (exercise.id,)) == 0


async def test_delete_run_clears_learning_evidence_and_objective_states(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run, module, *_material_assignment, objective = await _seed_run_with_module_children(repo, suffix="-evidence")
    exercise = await exercise_repo.create(
        kind="ta_office_hours",
        title="Evidence exercise",
        course_run_id=run.id,
        module_id=module.id,
        exercise_uid="ex-evidence",
        slug="exercise-evidence",
    )
    async with sqlite_repo._conn.execute(
        "INSERT INTO learning_evidence_events"
        " (event_uid, user_id, course_run_id, objective_id, exercise_id, status,"
        " evidence_kind, evidence_excerpt, interpretation, confidence, source_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "evt-run-delete",
            1,
            run.id,
            objective.id,
            exercise.id,
            "observed",
            "answer",
            "excerpt",
            "interpretation",
            "high",
            "{}",
            _now_iso(),
        ),
    ) as cur:
        event_id = cur.lastrowid
    await sqlite_repo._conn.execute(
        "INSERT INTO student_objective_states"
        " (user_id, course_run_id, objective_id, current_status, trend,"
        " latest_evidence_event_id, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (1, run.id, objective.id, "progressing", "up", event_id, _now_iso()),
    )
    await sqlite_repo._conn.commit()

    await repo.delete_run(run.id)

    assert await _count(sqlite_repo, "learning_evidence_events", "course_run_id = ?", (run.id,)) == 0
    assert await _count(sqlite_repo, "learning_evidence_events", "exercise_id = ?", (exercise.id,)) == 0
    assert await _count(sqlite_repo, "student_objective_states", "course_run_id = ?", (run.id,)) == 0


async def test_delete_module_only_affects_its_children(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run = await repo.create_run(run_uid="run-two-mods", template_id=None, slug="two-mods", title="Two Mods")
    module_a = await repo.create_module(module_uid="mod-a", course_run_id=run.id, slug="a", title="A")
    module_b = await repo.create_module(module_uid="mod-b", course_run_id=run.id, slug="b", title="B")
    mat_a = await repo.create_material(
        material_uid="mat-a", course_run_id=run.id, module_id=module_a.id,
        slug="mat-a", title="Mat A", content_type="text", body="A"
    )
    mat_b = await repo.create_material(
        material_uid="mat-b", course_run_id=run.id, module_id=module_b.id,
        slug="mat-b", title="Mat B", content_type="text", body="B"
    )
    asn_a = await repo.create_assignment(
        assignment_uid="asn-a", course_run_id=run.id, module_id=module_a.id,
        slug="asn-a", title="Asn A", prompt_body="A"
    )
    asn_b = await repo.create_assignment(
        assignment_uid="asn-b", course_run_id=run.id, module_id=module_b.id,
        slug="asn-b", title="Asn B", prompt_body="B"
    )
    obj_a = await repo.create_objective(
        objective_uid="obj-a", course_run_id=run.id, module_id=module_a.id,
        slug="obj-a", label="Obj A"
    )
    obj_b = await repo.create_objective(
        objective_uid="obj-b", course_run_id=run.id, module_id=module_b.id,
        slug="obj-b", label="Obj B"
    )
    exercise_a = await exercise_repo.create(
        kind="ta_office_hours", title="Exercise A", course_run_id=run.id,
        module_id=module_a.id, exercise_uid="ex-a", slug="ex-a"
    )
    exercise_b = await exercise_repo.create(
        kind="ta_office_hours", title="Exercise B", course_run_id=run.id,
        module_id=module_b.id, exercise_uid="ex-b", slug="ex-b"
    )

    await repo.delete_module(module_a.id)

    assert await repo.get_run(run.id) is not None
    assert await repo.get_module(module_a.id) is None
    assert await repo.get_material(mat_a.id) is None
    assert await repo.get_assignment(asn_a.id) is None
    assert await repo.get_objective(obj_a.id) is None
    assert await exercise_repo.get(exercise_a.id) is None
    assert await repo.get_module(module_b.id) is not None
    assert await repo.get_material(mat_b.id) is not None
    assert await repo.get_assignment(asn_b.id) is not None
    assert await repo.get_objective(obj_b.id) is not None
    assert await exercise_repo.get(exercise_b.id) is not None
    assert await _count(sqlite_repo, "course_modules", "course_run_id = ?", (run.id,)) == 1


async def test_delete_objective_clears_evidence_and_states(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
) -> None:
    run, module, material, _assignment, objective = await _seed_run_with_module_children(repo, suffix="-objective")
    async with sqlite_repo._conn.execute(
        "INSERT INTO learning_evidence_events"
        " (event_uid, user_id, course_run_id, objective_id, status,"
        " evidence_kind, evidence_excerpt, interpretation, confidence, source_json, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            "evt-objective-delete",
            1,
            run.id,
            objective.id,
            "observed",
            "answer",
            "excerpt",
            "interpretation",
            "medium",
            "{}",
            _now_iso(),
        ),
    ) as cur:
        event_id = cur.lastrowid
    await sqlite_repo._conn.execute(
        "INSERT INTO student_objective_states"
        " (user_id, course_run_id, objective_id, current_status, trend,"
        " latest_evidence_event_id, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (1, run.id, objective.id, "progressing", "flat", event_id, _now_iso()),
    )
    candidate = await repo.create_objective_candidate(
        candidate_uid="cand-objective-delete",
        course_run_id=run.id,
        module_id=module.id,
        material_id=material.id,
        slug="cand-objective-delete",
        label="Candidate",
        approved_objective_id=objective.id,
    )

    await repo.delete_objective(objective.id)

    assert await repo.get_objective(objective.id) is None
    assert await _count(sqlite_repo, "learning_evidence_events", "objective_id = ?", (objective.id,)) == 0
    assert await _count(sqlite_repo, "student_objective_states", "objective_id = ?", (objective.id,)) == 0
    updated = await repo.get_objective_candidate(candidate.id)
    assert updated is not None
    assert updated.approved_objective_id is None


async def test_count_run_children_returns_full_counts(
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run, module, *_ = await _seed_run_with_module_children(repo, suffix="-counts")
    await repo.create_module(module_uid="mod-counts-2", course_run_id=run.id, slug="module-counts-2", title="Module 2")
    await repo.create_material(
        material_uid="mat-counts-2", course_run_id=run.id, module_id=module.id,
        slug="material-counts-2", title="Material 2", content_type="markdown", body="M2"
    )
    await repo.create_material(
        material_uid="mat-counts-3", course_run_id=run.id, module_id=None,
        slug="material-counts-3", title="Material 3", content_type="markdown", body="M3"
    )
    await exercise_repo.create(
        kind="ta_office_hours", title="Exercise Count 1", course_run_id=run.id,
        module_id=module.id, exercise_uid="ex-count-1", slug="ex-count-1"
    )
    await exercise_repo.create(
        kind="ta_office_hours", title="Exercise Count 2", course_run_id=run.id,
        module_id=None, exercise_uid="ex-count-2", slug="ex-count-2"
    )

    assert await repo.count_run_children(run.id) == {
        "modules": 2,
        "materials": 3,
        "assignments": 1,
        "objectives": 1,
        "exercises": 2,
    }


async def test_count_module_children_only_counts_scoped_rows(
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run = await repo.create_run(run_uid="run-module-counts", template_id=None, slug="module-counts", title="Module Counts")
    module_a = await repo.create_module(module_uid="mod-count-a", course_run_id=run.id, slug="a", title="A")
    module_b = await repo.create_module(module_uid="mod-count-b", course_run_id=run.id, slug="b", title="B")
    for idx in range(2):
        await repo.create_material(
            material_uid=f"mat-count-a-{idx}", course_run_id=run.id, module_id=module_a.id,
            slug=f"mat-count-a-{idx}", title=f"Mat A {idx}", content_type="text", body="A"
        )
    await repo.create_material(
        material_uid="mat-count-b", course_run_id=run.id, module_id=module_b.id,
        slug="mat-count-b", title="Mat B", content_type="text", body="B"
    )
    await repo.create_assignment(
        assignment_uid="asn-count-a", course_run_id=run.id, module_id=module_a.id,
        slug="asn-count-a", title="Asn A", prompt_body="A"
    )
    await repo.create_objective(
        objective_uid="obj-count-a", course_run_id=run.id, module_id=module_a.id,
        slug="obj-count-a", label="Obj A"
    )
    await exercise_repo.create(
        kind="ta_office_hours", title="Exercise Count A", course_run_id=run.id,
        module_id=module_a.id, exercise_uid="ex-count-a", slug="ex-count-a"
    )
    await exercise_repo.create(
        kind="ta_office_hours", title="Exercise Count B", course_run_id=run.id,
        module_id=module_b.id, exercise_uid="ex-count-b", slug="ex-count-b"
    )

    assert await repo.count_module_children(module_a.id) == {
        "materials": 2,
        "assignments": 1,
        "objectives": 1,
        "exercises": 1,
    }


# ---------------------------------------------------------------------------
# Objective seeds (manager must-cover LO/MC inputs to extraction)
# ---------------------------------------------------------------------------


async def _seed_run_and_module(repo: CourseRepository, *, suffix: str = ""):
    run = await repo.create_run(
        run_uid=f"seedrun{suffix}", template_id=None,
        slug=f"seed-run{suffix}", title="Seed Run",
    )
    module = await repo.create_module(
        module_uid=f"seedmod{suffix}", course_run_id=run.id,
        slug=f"seed-module{suffix}", title="Module",
    )
    return run, module


async def test_create_and_list_objective_seeds(repo: CourseRepository) -> None:
    run, module = await _seed_run_and_module(repo)
    obj_seed = await repo.create_objective_seed(
        seed_uid="seed-obj-1", course_run_id=run.id, module_id=module.id,
        kind="objective", label="String immutability", description="Why strings can't change",
        position=0,
    )
    # A full-LO child criterion links to its objective seed.
    await repo.create_objective_seed(
        seed_uid="seed-crit-1", course_run_id=run.id, module_id=module.id,
        kind="criterion", label="Student explains why += on a str makes a new object.",
        parent_seed_uid="seed-obj-1", position=0,
    )
    # An unparented MC has no parent.
    await repo.create_objective_seed(
        seed_uid="seed-crit-2", course_run_id=run.id, module_id=module.id,
        kind="criterion", label="Student predicts that frog[6/2] raises a TypeError.",
        position=1,
    )

    seeds = await repo.list_objective_seeds(module_id=module.id)
    assert [s.seed_uid for s in seeds] == ["seed-obj-1", "seed-crit-1", "seed-crit-2"]
    assert obj_seed.kind == "objective"
    assert obj_seed.description == "Why strings can't change"
    child = next(s for s in seeds if s.seed_uid == "seed-crit-1")
    assert child.kind == "criterion"
    assert child.parent_seed_uid == "seed-obj-1"
    unparented = next(s for s in seeds if s.seed_uid == "seed-crit-2")
    assert unparented.parent_seed_uid is None


async def test_list_objective_seeds_is_scoped_to_module(repo: CourseRepository) -> None:
    run, module_a = await _seed_run_and_module(repo, suffix="-a")
    module_b = await repo.create_module(
        module_uid="seedmod-b", course_run_id=run.id, slug="seed-module-b", title="Module B",
    )
    await repo.create_objective_seed(
        seed_uid="seed-a", course_run_id=run.id, module_id=module_a.id,
        kind="objective", label="A",
    )
    await repo.create_objective_seed(
        seed_uid="seed-b", course_run_id=run.id, module_id=module_b.id,
        kind="objective", label="B",
    )
    assert [s.seed_uid for s in await repo.list_objective_seeds(module_id=module_a.id)] == ["seed-a"]
    assert [s.seed_uid for s in await repo.list_objective_seeds(module_id=module_b.id)] == ["seed-b"]


async def test_list_objective_seeds_orders_by_position(repo: CourseRepository) -> None:
    run, module = await _seed_run_and_module(repo)
    await repo.create_objective_seed(
        seed_uid="seed-late", course_run_id=run.id, module_id=module.id,
        kind="criterion", label="late", position=5,
    )
    await repo.create_objective_seed(
        seed_uid="seed-early", course_run_id=run.id, module_id=module.id,
        kind="criterion", label="early", position=1,
    )
    assert [s.seed_uid for s in await repo.list_objective_seeds(module_id=module.id)] == [
        "seed-early", "seed-late",
    ]


async def test_delete_objective_seed(repo: CourseRepository) -> None:
    run, module = await _seed_run_and_module(repo)
    seed = await repo.create_objective_seed(
        seed_uid="seed-del", course_run_id=run.id, module_id=module.id,
        kind="objective", label="Doomed",
    )
    await repo.delete_objective_seed(seed.id)
    assert await repo.list_objective_seeds(module_id=module.id) == []
    assert await repo.get_objective_seed(seed.id) is None


# ---------------------------------------------------------------------------
# Deleting a run that has actually been used
#
# The tests above delete a pristine run. Every table that made `delete_run` fail
# in practice only acquires rows once students have worked in the run, which is
# precisely the run a manager wants to delete at the end of a term.
# ---------------------------------------------------------------------------

async def _seed_used_run(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    *,
    suffix: str,
):
    """A run carrying the full footprint of a term's student activity."""
    conn = sqlite_repo._conn
    now = _now_iso()
    run = await repo.create_run(
        run_uid=f"run{suffix}", template_id=None, slug=f"run{suffix}", title="Run",
    )
    module = await repo.create_module(
        module_uid=f"mod{suffix}", course_run_id=run.id, slug=f"mod{suffix}", title="Mod",
    )
    objective = await repo.create_objective(
        objective_uid=f"obj{suffix}", course_run_id=run.id, module_id=module.id,
        slug=f"obj{suffix}", label="Obj",
    )
    criterion = await repo.create_criterion(objective.id, position=0, label="Crit")
    exercise = await exercise_repo.create(
        exercise_uid=f"ex{suffix}", slug=f"ex{suffix}", course_run_id=run.id,
        module_id=module.id, kind="broken_code", title="Ex",
    )
    # A manager's test draft of that exercise: excluded from list_by_course_run,
    # but still a row the bulk exercise delete removes, so its dependents must be
    # settled too.
    draft = await exercise_repo.create(
        exercise_uid=f"exdraft{suffix}", slug=f"ex{suffix}", course_run_id=run.id,
        module_id=module.id, kind="broken_code", title="Ex draft",
        is_test_draft=True, test_draft_source_id=exercise.id,
    )
    conv = f"broken-code{suffix}"
    mentor_conv = f"mentor{suffix}"
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at, exercise_id)"
        " VALUES (?, ?, ?, ?, ?)", (conv, "broken_code", 1, now, exercise.id),
    )
    # A mentor popup spawned from that session. It carries no exercise_id of its
    # own, so it is only reachable through parent_conv_id — and its self-FK is
    # what makes the parent undeletable if it is missed.
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, parent_conv_id, user_id, created_at)"
        " VALUES (?, ?, ?, ?, ?)", (mentor_conv, "mentor", conv, 1, now),
    )
    for target in (conv, mentor_conv):
        await conn.execute(
            "INSERT INTO messages (conv_id, role, content, ts) VALUES (?, ?, ?, ?)",
            (target, "user", "hello", now),
        )
        await conn.execute(
            "INSERT INTO session_summaries (conv_id, user_id, persona_name, session_id,"
            " summary_text, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (target, 1, "Ada", target, "summary", now),
        )
    await conn.execute(
        "INSERT INTO hidden_test_runs (run_uid, conv_id, exercise_id, user_id,"
        " code_snapshot, test_code, exit_code, status, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (f"htr{suffix}", conv, exercise.id, 1, "code", "test", 0, "passed", now),
    )
    await conn.execute(
        "INSERT INTO probe_runs (run_uid, conv_id, exercise_id, user_id, seq,"
        " script, exit_code, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (f"pr{suffix}", conv, exercise.id, 1, 1, "seqstat f", 0, now),
    )
    await conn.execute(
        "INSERT INTO student_criterion_states (user_id, course_run_id, objective_id,"
        " criterion_id, current_status, trend, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (1, run.id, objective.id, criterion.id, "partial", "flat", now),
    )
    await conn.execute(
        "INSERT INTO student_learning_notes (note_uid, user_id, course_run_id, module_id,"
        " objective_id, criterion_id, kind, body, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (f"note{suffix}", 1, run.id, module.id, objective.id, criterion.id,
         "misconception", "body", now, now),
    )
    await conn.execute(
        "INSERT INTO student_objective_optouts (user_id, objective_id, created_at)"
        " VALUES (?, ?, ?)", (1, objective.id, now),
    )
    # No exercise_id: a report that names one cascades away with it, so this is
    # the case that has to survive its conversation with the link dropped.
    await conn.execute(
        "INSERT INTO issue_reports (user_id, conv_id, title, created_at)"
        " VALUES (?, ?, ?, ?)", (1, conv, "something broke", now),
    )
    await conn.commit()
    return run, exercise, draft, objective, conv, mentor_conv


async def test_delete_run_succeeds_for_a_run_students_have_used(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    """hidden_test_runs, student_learning_notes and student_objective_optouts each
    FK to something the delete removes with no ON DELETE clause, so any one of them
    turned the whole delete into `FOREIGN KEY constraint failed`."""
    run, exercise, draft, objective, conv, mentor_conv = await _seed_used_run(
        sqlite_repo, repo, exercise_repo, suffix="-used"
    )

    await repo.delete_run(run.id)

    assert await repo.get_run(run.id) is None
    assert await exercise_repo.get(exercise.id) is None
    assert await exercise_repo.get(draft.id) is None
    for table, where, params in [
        ("hidden_test_runs", "exercise_id = ?", (exercise.id,)),
        ("probe_runs", "exercise_id = ?", (exercise.id,)),
        ("student_learning_notes", "course_run_id = ?", (run.id,)),
        ("student_objective_optouts", "objective_id = ?", (objective.id,)),
        ("student_criterion_states", "course_run_id = ?", (run.id,)),
        ("sessions", "conv_id IN (?, ?)", (conv, mentor_conv)),
        ("messages", "conv_id IN (?, ?)", (conv, mentor_conv)),
        ("session_summaries", "conv_id IN (?, ?)", (conv, mentor_conv)),
    ]:
        assert await _count(sqlite_repo, table, where, params) == 0, table
    # Issue reports are operational and survive their conversation, link dropped.
    assert await _count(sqlite_repo, "issue_reports", "conv_id IS NULL") == 1


async def test_delete_run_leaves_other_runs_and_deployment_data_intact(
    sqlite_repo: SqliteRepository,
    repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    """The multi-run invariant: deleting one run touches nothing outside it.

    MIRA is heading for several concurrent runs under separate admins, so a delete
    that reaches deployment-level rows (a shared template, a built runner image,
    usage/billing) or another run's student data would be destructive well beyond
    what the manager asked for.
    """
    conn = sqlite_repo._conn
    now = _now_iso()
    template = await repo.create_template(
        template_uid="shared-tmpl", slug="shared", title="Shared template",
    )
    doomed, *_ = await _seed_used_run(sqlite_repo, repo, exercise_repo, suffix="-doomed")
    keeper, keeper_ex, _draft, keeper_obj, keeper_conv, _m = await _seed_used_run(
        sqlite_repo, repo, exercise_repo, suffix="-keeper"
    )
    await repo.update_run(doomed.id, template_id=template.id)
    await repo.update_run(keeper.id, template_id=template.id)
    # Deployment-level rows belonging to no run at all.
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at) VALUES (?, ?, ?, ?)",
        ("mentor-standalone-1", "mentor_standalone", 1, now),
    )
    await conn.execute(
        "INSERT INTO student_learning_notes (note_uid, user_id, kind, body,"
        " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
        ("note-global", 1, "anchor", "Knows Rust", now, now),
    )
    await conn.execute(
        "INSERT INTO llm_usage (user_id, date, model, label, input_tokens)"
        " VALUES (?, ?, ?, ?, ?)", (1, "2026-08-12", "m", "student", 100),
    )
    await conn.commit()
    images_before = await _count(sqlite_repo, "runner_images")

    await repo.delete_run(doomed.id)

    # The other run is untouched, down to its student data.
    assert await repo.get_run(keeper.id) is not None
    assert await exercise_repo.get(keeper_ex.id) is not None
    assert await _count(sqlite_repo, "sessions", "conv_id = ?", (keeper_conv,)) == 1
    assert await _count(sqlite_repo, "hidden_test_runs", "exercise_id = ?", (keeper_ex.id,)) == 1
    assert await _count(sqlite_repo, "student_learning_notes", "course_run_id = ?", (keeper.id,)) == 1
    assert await _count(sqlite_repo, "student_objective_optouts", "objective_id = ?", (keeper_obj.id,)) == 1
    # Deployment-level rows survive: the template is the sharing point between
    # runs, images are expensive to rebuild and reusable, usage is billing.
    assert await repo.get_template(template.id) is not None
    assert await _count(sqlite_repo, "sessions", "conv_id = ?", ("mentor-standalone-1",)) == 1
    assert await _count(sqlite_repo, "student_learning_notes", "note_uid = ?", ("note-global",)) == 1
    assert await _count(sqlite_repo, "llm_usage") == 1
    assert await _count(sqlite_repo, "runner_images") == images_before
