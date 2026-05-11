from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from mira.course.package_export import CoursePackageExporter
from mira.course.package_import import CoursePackageImporter, ImportOptions
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def exercise_repo(sqlite_repo: SqliteRepository) -> ExerciseRepository:
    return ExerciseRepository(sqlite_repo._conn)


async def _seed_course(course_repo: CourseRepository, exercise_repo: ExerciseRepository):
    template = await course_repo.create_template(
        template_uid="tmpl-intro-python",
        slug="intro-python",
        title="Intro Python",
        description="Reusable",
    )
    run = await course_repo.create_run(
        run_uid="run-intro-python-spring",
        template_id=template.id,
        slug="intro-python-spring",
        title="Intro Python Spring",
        starts_at="2027-01-10T00:00:00+00:00",
        ends_at="2027-05-10T00:00:00+00:00",
    )
    module = await course_repo.create_module(
        module_uid="mod-week-03",
        course_run_id=run.id,
        slug="week-03",
        title="Week 3",
        position=3,
        starts_at="2027-01-24T00:00:00+00:00",
    )
    await course_repo.create_material(
        material_uid="mat-tuples",
        course_run_id=run.id,
        module_id=module.id,
        slug="tuples-notes",
        title="Tuples Notes",
        content_type="markdown",
        body="# Tuples",
    )
    await course_repo.create_assignment(
        assignment_uid="asn-tuples",
        course_run_id=run.id,
        module_id=module.id,
        slug="tuples-hw",
        title="Tuples HW",
        prompt_body="Solve tuple tasks",
        solution_body="Secret solution",
        release_at="2027-01-25T00:00:00+00:00",
        due_at="2027-02-01T00:00:00+00:00",
        solution_visible_from="2027-02-02T00:00:00+00:00",
        pre_due_help_policy="hints_only",
        post_due_help_policy="worked_examples",
    )
    await course_repo.create_objective(
        objective_uid="obj-tuple-mutability",
        course_run_id=run.id,
        module_id=module.id,
        slug="tuple-mutability",
        label="Tuple mutability",
        success_criteria="Predict TypeError.",
    )
    await exercise_repo.create(
        exercise_uid="ex-tuple-drill",
        slug="tuple-drill",
        course_run_id=run.id,
        module_id=module.id,
        kind="pair_coding",
        title="Tuple Drill",
        starter_code="def solve():\n    pass",
        starter_code_language="python",
        objective_ids_json='["tuple-mutability"]',
        objective_success_criteria_json='{"tuple-mutability":["Predict TypeError."]}',
        completion_criteria="Pass conceptual check.",
        hidden_tests="assert solve() == 42",
        hidden_test_language="python",
    )
    await course_repo._conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at, exercise_id)"
        " VALUES ('student-session', 'student', 'alice', '2027-01-01T00:00:00+00:00', 1)"
    )
    await course_repo._conn.execute(
        "INSERT INTO learning_evidence_events"
        " (event_uid, user_id, course_run_id, objective_id, exercise_id, conv_id,"
        "  session_id, status, evidence_kind, evidence_excerpt, interpretation, confidence, source_json, created_at)"
        " VALUES ('ev-1', 'alice', ?, 1, 1, 'student-session', 's1', 'mastered',"
        " 'student_statement', 'I know this', 'Mastered', 'high', '{}', '2027-01-01T00:00:00+00:00')",
        (run.id,),
    )
    await course_repo._conn.commit()
    return run


async def test_export_package_includes_expected_files_and_excludes_student_data(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run = await _seed_course(course_repo, exercise_repo)
    package = await CoursePackageExporter(
        course_repo=course_repo,
        exercise_repo=exercise_repo,
    ).build_package(run.slug)

    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        names = set(zf.namelist())
        manifest = json.loads(zf.read("course.json"))

    assert {"course.json", "materials/tuples-notes.md", "assignments/tuples-hw.md"}.issubset(names)
    assert "assignments/tuples-hw.solution.md" in names
    assert "tests/tuple-drill.hidden.python" in names
    assert manifest["exercises"][0]["hidden_tests_path"] == "tests/tuple-drill.hidden.python"
    serialized = package.decode("latin1")
    assert "student-session" not in serialized
    assert "ev-1" not in serialized
    assert "alice" not in serialized


async def test_round_trip_import_preserves_course_content_hidden_tests_and_date_shift(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run = await _seed_course(course_repo, exercise_repo)
    exporter = CoursePackageExporter(course_repo=course_repo, exercise_repo=exercise_repo)
    importer = CoursePackageImporter(course_repo=course_repo, exercise_repo=exercise_repo)
    package = await exporter.build_package(run.slug)

    preview = await importer.preview(
        package,
        ImportOptions(target_slug="intro-python-fall", target_title="Intro Python Fall", date_shift_days=7),
    )
    result = await importer.execute(
        package,
        ImportOptions(target_slug="intro-python-fall", target_title="Intro Python Fall", date_shift_days=7),
    )

    imported = await course_repo.get_run_by_slug("intro-python-fall")
    assert imported is not None
    modules = await course_repo.list_modules(imported.id)
    assignments = await course_repo.list_assignments(imported.id)
    exercises = await exercise_repo.list_by_course_run(imported.id)
    assert preview["valid"] is True
    assert {"kind": "module", "slug": "week-03"} in preview["creates"]
    assert result["conflicts"] == []
    assert modules[0].starts_at == "2027-01-31T00:00:00+00:00"
    assert assignments[0].solution_body == "Secret solution"
    assert assignments[0].due_at == "2027-02-08T00:00:00+00:00"
    assert assignments[0].pre_due_help_policy == "hints_only"
    assert exercises[0].starter_code == "def solve():\n    pass"
    assert exercises[0].hidden_tests == "assert solve() == 42"
    assert exercises[0].objective_ids_json == '["tuple-mutability"]'


async def test_partial_module_import_and_conflict_preview(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run = await _seed_course(course_repo, exercise_repo)
    package = await CoursePackageExporter(
        course_repo=course_repo,
        exercise_repo=exercise_repo,
    ).build_package(run.slug)
    importer = CoursePackageImporter(course_repo=course_repo, exercise_repo=exercise_repo)

    same_slug = await importer.preview(package, ImportOptions(target_slug=run.slug))
    partial = await importer.preview(
        package,
        ImportOptions(target_slug="partial-run", selected_modules=["missing-module"]),
    )

    assert same_slug["conflicts"][0]["reason"] == "target_run_slug_exists"
    assert {"kind": "module", "slug": "week-03", "reason": "not_selected"} in partial["skips"]
    assert {"kind": "exercise", "slug": "tuple-drill", "reason": "module_not_selected"} in partial["skips"]


async def test_bad_package_returns_useful_validation_errors(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    importer = CoursePackageImporter(course_repo=course_repo, exercise_repo=exercise_repo)

    result = await importer.preview(b"not a zip", ImportOptions())

    assert result["valid"] is False
    assert result["errors"] == [{"path": "package", "message": "Package must be a valid ZIP file"}]
