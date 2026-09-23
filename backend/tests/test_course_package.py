from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from .conftest import seed_users
from mira.course.package_export import CoursePackageExporter
from mira.course.package_import import CoursePackageImporter, ImportOptions
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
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
    objective = await course_repo.create_objective(
        objective_uid="obj-tuple-mutability",
        course_run_id=run.id,
        module_id=module.id,
        slug="tuple-mutability",
        label="Tuple mutability",
    )
    # Every objective must carry >=1 mastery criterion (enforced on import too).
    await course_repo.create_criterion(
        objective.id, position=0, label="Predicts that a tuple is immutable"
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
        completion_criteria="Pass conceptual check.",
        hidden_tests="assert solve() == 42",
        before_script="mkdir data\necho seed > data/in.txt\n",
    )
    await course_repo._conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at, exercise_id)"
        " VALUES ('student-session', 'student', 1, '2027-01-01T00:00:00+00:00', 1)"
    )
    await course_repo._conn.execute(
        "INSERT INTO learning_evidence_events"
        " (event_uid, user_id, course_run_id, objective_id, exercise_id, conv_id,"
        "  session_id, status, evidence_kind, evidence_excerpt, interpretation, confidence, source_json, created_at)"
        " VALUES ('ev-1', 1, ?, 1, 1, 'student-session', 's1', 'mastered',"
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
    assert "exercises/tuple-drill.before.sh" in names
    assert manifest["exercises"][0]["before_script_path"] == "exercises/tuple-drill.before.sh"
    serialized = package.decode("latin1")
    assert "student-session" not in serialized
    assert "ev-1" not in serialized
    assert "alice" not in serialized


async def test_round_trip_import_preserves_course_content_hidden_tests_and_date_shift(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    tmp_path: Path,
) -> None:
    run = await _seed_course(course_repo, exercise_repo)
    exporter = CoursePackageExporter(course_repo=course_repo, exercise_repo=exercise_repo)
    package = await exporter.build_package(run.slug)

    # Import into a fresh instance — the real cross-instance transfer scenario.
    # (Criterion uids are preserved on import, so a same-DB re-import would collide.)
    from mira.storage.sqlite import SqliteRepository as FreshSqliteRepo
    fresh_sqlite = FreshSqliteRepo(tmp_path / "fresh.sqlite")
    await fresh_sqlite.connect()
    await seed_users(fresh_sqlite._conn, (1, "alice"))
    try:
        fresh_course_repo = CourseRepository(fresh_sqlite._conn)
        fresh_exercise_repo = type(exercise_repo)(fresh_sqlite._conn)
        importer = CoursePackageImporter(
            course_repo=fresh_course_repo, exercise_repo=fresh_exercise_repo
        )

        preview = await importer.preview(
            package,
            ImportOptions(target_slug="intro-python-fall", target_title="Intro Python Fall", date_shift_days=7),
        )
        result = await importer.execute(
            package,
            ImportOptions(target_slug="intro-python-fall", target_title="Intro Python Fall", date_shift_days=7),
        )

        imported = await fresh_course_repo.get_run_by_slug("intro-python-fall")
        assert imported is not None
        modules = await fresh_course_repo.list_modules(imported.id)
        assignments = await fresh_course_repo.list_assignments(imported.id)
        exercises = await fresh_exercise_repo.list_by_course_run(imported.id)
        assert preview["valid"] is True
        assert {"kind": "module", "slug": "week-03"} in preview["creates"]
        assert result["conflicts"] == []
        assert modules[0].starts_at == "2027-01-31T00:00:00+00:00"
        assert assignments[0].solution_body == "Secret solution"
        assert assignments[0].due_at == "2027-02-08T00:00:00+00:00"
        assert assignments[0].pre_due_help_policy == "hints_only"
        assert exercises[0].starter_code == "def solve():\n    pass"
        assert exercises[0].hidden_tests == "assert solve() == 42"
        assert exercises[0].before_script == "mkdir data\necho seed > data/in.txt\n"
        assert exercises[0].objective_ids_json == '["tuple-mutability"]'
    finally:
        await fresh_sqlite.close()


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


async def test_export_omits_test_drafts_that_share_a_real_exercise_slug(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    """A test draft is a scratch copy of an exercise, slug included — exporting it
    puts two records with one slug in the manifest, which the validator rejects, so
    the whole course becomes un-importable because a manager test-drove an exercise."""
    run = await _seed_course(course_repo, exercise_repo)
    real = (await exercise_repo.list_by_course_run(run.id))[0]
    await exercise_repo.create(
        exercise_uid="ex-tuple-drill-draft",
        slug=real.slug,
        course_run_id=run.id,
        module_id=real.module_id,
        kind="pair_coding",
        title="Tuple Drill",
        status="draft",
        is_test_draft=True,
        test_draft_source_id=real.id,
    )

    package = await CoursePackageExporter(
        course_repo=course_repo,
        exercise_repo=exercise_repo,
    ).build_package(run.slug)

    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))
    assert [e["slug"] for e in manifest["exercises"]] == ["tuple-drill"]

    importer = CoursePackageImporter(course_repo=course_repo, exercise_repo=exercise_repo)
    preview = await importer.preview(package, ImportOptions(target_slug="fresh-run"))
    assert preview["errors"] == []
    assert preview["valid"] is True


async def test_bad_package_returns_useful_validation_errors(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    importer = CoursePackageImporter(course_repo=course_repo, exercise_repo=exercise_repo)

    result = await importer.preview(b"not a zip", ImportOptions())

    assert result["valid"] is False
    assert result["errors"] == [{"path": "package", "message": "Package must be a valid ZIP file"}]


async def test_import_rejects_objective_with_no_criteria(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    """A package whose objective carries no mastery criterion is invalid — the
    rubric-less objective can never be assessed, so import refuses it."""
    run = await _seed_course(course_repo, exercise_repo)
    exporter = CoursePackageExporter(course_repo=course_repo, exercise_repo=exercise_repo)
    importer = CoursePackageImporter(course_repo=course_repo, exercise_repo=exercise_repo)
    package = await exporter.build_package(run.slug)

    # Strip the criteria from the exported objective and re-zip.
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.namelist():
            data = src.read(item)
            if item == "course.json":
                manifest = json.loads(data)
                for obj in manifest["objectives"]:
                    obj["criteria"] = []
                data = json.dumps(manifest).encode("utf-8")
            dst.writestr(item, data)

    result = await importer.preview(buf.getvalue(), ImportOptions(target_slug="x"))

    assert result["valid"] is False
    assert any(
        e["message"] == "Objective must define at least one mastery criterion"
        for e in result["errors"]
    )


# ---------------------------------------------------------------------------
# Criteria and summaries round-trip tests
# ---------------------------------------------------------------------------

async def _seed_course_with_criteria(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository
):
    """Seed a minimal course run with one objective that has criteria and summaries."""
    run = await course_repo.create_run(
        run_uid="run-criteria-test",
        template_id=None,
        slug="criteria-test",
        title="Criteria Test Course",
    )
    mat = await course_repo.create_material(
        material_uid="mat-criteria",
        course_run_id=run.id,
        module_id=None,
        slug="lecture-notes",
        title="Lecture Notes",
        content_type="markdown",
        body="# Notes",
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-loops",
        course_run_id=run.id,
        module_id=None,
        slug="loops",
        label="Understands loops",
    )
    c0 = await course_repo.create_criterion(
        obj.id, position=0, label="Can write a for loop", verb="writes_implements"
    )
    c1 = await course_repo.create_criterion(
        obj.id, position=1, label="Can write a while loop", verb="writes_implements"
    )
    await course_repo.create_summary(
        objective_id=obj.id,
        criterion_id=c0.id,
        summary_body="Notes cover for-loops in section 2",
        source_material_id=mat.id,
        source_anchor="section-2",
        support_status="supported",
        status="approved",
    )
    await course_repo.create_summary(
        objective_id=obj.id,
        criterion_id=None,
        summary_body="Overall coverage is good",
        source_material_id=mat.id,
        support_status="weak",
        status="draft",
    )
    return run, obj, [c0, c1], mat


async def test_export_includes_criteria_and_summaries(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run, obj, criteria, mat = await _seed_course_with_criteria(course_repo, exercise_repo)
    package = await CoursePackageExporter(
        course_repo=course_repo,
        exercise_repo=exercise_repo,
    ).build_package(run.slug)

    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))

    exported_obj = next(o for o in manifest["objectives"] if o["slug"] == obj.slug)
    assert len(exported_obj["criteria"]) == 2
    assert exported_obj["criteria"][0]["label"] == "Can write a for loop"
    assert exported_obj["criteria"][0]["verb"] == "writes_implements"
    assert exported_obj["criteria"][1]["label"] == "Can write a while loop"

    assert len(exported_obj["summaries"]) == 2
    criterion_summary = next(s for s in exported_obj["summaries"] if s["criterion_position"] == 0)
    assert criterion_summary["summary_body"] == "Notes cover for-loops in section 2"
    assert criterion_summary["source_material_slug"] == mat.slug
    assert criterion_summary["source_anchor"] == "section-2"
    assert criterion_summary["support_status"] == "supported"
    assert criterion_summary["status"] == "approved"

    overall_summary = next(s for s in exported_obj["summaries"] if s["criterion_position"] is None)
    assert overall_summary["summary_body"] == "Overall coverage is good"


async def test_import_round_trips_criteria_and_summaries(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    tmp_path: Path,
) -> None:
    run, obj, criteria, mat = await _seed_course_with_criteria(course_repo, exercise_repo)
    exporter = CoursePackageExporter(course_repo=course_repo, exercise_repo=exercise_repo)
    package = await exporter.build_package(run.slug)

    # Import to a fresh DB
    from mira.storage.sqlite import SqliteRepository as FreshSqliteRepo
    fresh_sqlite = FreshSqliteRepo(tmp_path / "fresh.sqlite")
    await fresh_sqlite.connect()
    await seed_users(fresh_sqlite._conn, (1, "alice"))
    try:
        fresh_course_repo = CourseRepository(fresh_sqlite._conn)
        fresh_exercise_repo = type(exercise_repo)(fresh_sqlite._conn)
        importer = CoursePackageImporter(
            course_repo=fresh_course_repo,
            exercise_repo=fresh_exercise_repo,
        )
        result = await importer.execute(package, ImportOptions(target_slug="criteria-test-imported"))
        assert result["valid"] is True
        assert result["errors"] == []

        imported_run = await fresh_course_repo.get_run_by_slug("criteria-test-imported")
        assert imported_run is not None
        imported_objectives = await fresh_course_repo.list_objectives(imported_run.id)
        assert len(imported_objectives) == 1
        imported_obj = imported_objectives[0]

        imported_criteria = await fresh_course_repo.list_criteria_for_objective(imported_obj.id)
        assert len(imported_criteria) == 2
        assert imported_criteria[0].label == "Can write a for loop"
        assert imported_criteria[1].label == "Can write a while loop"
        assert imported_criteria[0].criterion_uid == criteria[0].criterion_uid
        assert imported_criteria[1].criterion_uid == criteria[1].criterion_uid
        assert imported_criteria[0].verb == "writes_implements"
        assert imported_criteria[1].verb == "writes_implements"

        imported_summaries = await fresh_course_repo.list_summaries_for_objective(imported_obj.id)
        assert len(imported_summaries) == 2
        criterion_specific = next(
            s for s in imported_summaries if s.criterion_id is not None
        )
        assert criterion_specific.summary_body == "Notes cover for-loops in section 2"
        assert criterion_specific.source_anchor == "section-2"
        # criterion_uid is preserved so linkage is intact
        linked_crit = await fresh_course_repo.get_criterion(criterion_specific.criterion_id)
        assert linked_crit.criterion_uid == criteria[0].criterion_uid
    finally:
        await fresh_sqlite.close()


async def test_import_defaults_verb_by_inference_for_old_package(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    tmp_path: Path,
) -> None:
    """A package exported before the verb field (no ``verb`` on criteria) imports with a
    verb inferred from the label rather than failing."""
    run, obj, _criteria, _mat = await _seed_course_with_criteria(course_repo, exercise_repo)
    exporter = CoursePackageExporter(course_repo=course_repo, exercise_repo=exercise_repo)
    package = await exporter.build_package(run.slug)

    # Simulate an old export: drop the verb field from every criterion.
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.namelist():
            data = src.read(item)
            if item == "course.json":
                manifest = json.loads(data)
                for o in manifest["objectives"]:
                    for crit in o["criteria"]:
                        crit.pop("verb", None)
                data = json.dumps(manifest).encode("utf-8")
            dst.writestr(item, data)

    from mira.storage.sqlite import SqliteRepository as FreshSqliteRepo
    fresh_sqlite = FreshSqliteRepo(tmp_path / "old-pkg.sqlite")
    await fresh_sqlite.connect()
    await seed_users(fresh_sqlite._conn, (1, "alice"))
    try:
        fresh_course_repo = CourseRepository(fresh_sqlite._conn)
        fresh_exercise_repo = type(exercise_repo)(fresh_sqlite._conn)
        importer = CoursePackageImporter(
            course_repo=fresh_course_repo, exercise_repo=fresh_exercise_repo
        )
        result = await importer.execute(buf.getvalue(), ImportOptions(target_slug="old-pkg-imported"))
        assert result["valid"] is True
        imported_run = await fresh_course_repo.get_run_by_slug("old-pkg-imported")
        imported_obj = (await fresh_course_repo.list_objectives(imported_run.id))[0]
        imported_criteria = await fresh_course_repo.list_criteria_for_objective(imported_obj.id)
        # "Can write a for loop" → inferred writes_implements.
        assert imported_criteria[0].verb == "writes_implements"
    finally:
        await fresh_sqlite.close()


async def test_import_ignores_legacy_visible_to_persona_field(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    tmp_path: Path,
) -> None:
    """The ``visible_to_persona`` flag was retired. A package exported while it still
    existed must import cleanly, with the field ignored rather than 500ing."""
    run, obj, _criteria, _mat = await _seed_course_with_criteria(course_repo, exercise_repo)
    exporter = CoursePackageExporter(course_repo=course_repo, exercise_repo=exercise_repo)
    package = await exporter.build_package(run.slug)

    # Simulate an old export: re-add the retired visible_to_persona field to criteria.
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package)) as src, zipfile.ZipFile(buf, "w") as dst:
        for item in src.namelist():
            data = src.read(item)
            if item == "course.json":
                manifest = json.loads(data)
                for o in manifest["objectives"]:
                    for i, crit in enumerate(o["criteria"]):
                        crit["visible_to_persona"] = i % 2 == 0
                data = json.dumps(manifest).encode("utf-8")
            dst.writestr(item, data)

    from mira.storage.sqlite import SqliteRepository as FreshSqliteRepo
    fresh_sqlite = FreshSqliteRepo(tmp_path / "legacy-vis.sqlite")
    await fresh_sqlite.connect()
    await seed_users(fresh_sqlite._conn, (1, "alice"))
    try:
        fresh_course_repo = CourseRepository(fresh_sqlite._conn)
        fresh_exercise_repo = type(exercise_repo)(fresh_sqlite._conn)
        importer = CoursePackageImporter(
            course_repo=fresh_course_repo, exercise_repo=fresh_exercise_repo
        )
        result = await importer.execute(
            buf.getvalue(), ImportOptions(target_slug="legacy-vis-imported")
        )
        assert result["valid"] is True
        assert result["errors"] == []
        imported_run = await fresh_course_repo.get_run_by_slug("legacy-vis-imported")
        imported_obj = (await fresh_course_repo.list_objectives(imported_run.id))[0]
        imported_criteria = await fresh_course_repo.list_criteria_for_objective(imported_obj.id)
        # Both criteria import; the legacy visibility flag has no effect and is not stored.
        assert len(imported_criteria) == 2
        assert not any(hasattr(c, "visible_to_persona") for c in imported_criteria)
    finally:
        await fresh_sqlite.close()


async def test_import_handles_missing_source_material_slug(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run, obj, criteria, mat = await _seed_course_with_criteria(course_repo, exercise_repo)
    exporter = CoursePackageExporter(course_repo=course_repo, exercise_repo=exercise_repo)
    package_bytes = await exporter.build_package(run.slug)

    # Tamper: replace the material slug in summaries with a nonexistent one
    with zipfile.ZipFile(io.BytesIO(package_bytes)) as zf:
        manifest = json.loads(zf.read("course.json"))
    for o in manifest["objectives"]:
        for s in o.get("summaries", []):
            s["source_material_slug"] = "does-not-exist"
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(package_bytes)) as src_zf:
        with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as dst_zf:
            for name in src_zf.namelist():
                if name == "course.json":
                    dst_zf.writestr("course.json", json.dumps(manifest).encode())
                else:
                    dst_zf.writestr(name, src_zf.read(name))
    tampered = buf.getvalue()

    importer = CoursePackageImporter(course_repo=course_repo, exercise_repo=exercise_repo)
    result = await importer.execute(tampered, ImportOptions(target_slug="bad-import"))
    assert result["valid"] is False
    assert any("does-not-exist" in e["message"] or "source_material_slug" in e["path"]
               for e in result["errors"])


async def test_course_package_round_trips_exercise_data_files_and_overrides(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    tmp_path: Path,
) -> None:
    from mira.exercise.file_service import ExerciseFileStore
    from mira.storage.exercise_file_repository import ExerciseFileRepository
    from mira.storage.sqlite import SqliteRepository as FreshSqliteRepo

    run = await _seed_course(course_repo, exercise_repo)
    # Attach a binary data file + resource overrides to the seeded exercise.
    ex = next(
        e for e in await exercise_repo.list_by_course_run(run.id) if e.slug == "tuple-drill"
    )
    await exercise_repo.update(ex.id, run_mem_limit_mb=512, run_timeout_s=30)
    src_store = ExerciseFileStore(
        ExerciseFileRepository(course_repo._conn), tmp_path / "src_files"
    )
    blob = bytes(range(256))  # non-UTF-8 to prove binary handling
    await src_store.add(exercise_id=ex.id, filename="data.bin", data=blob)

    exporter = CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo, file_store=src_store
    )
    package = await exporter.build_package(run.slug)

    # The manifest references the data file and the ZIP carries its bytes.
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))
        assert "data_files/tuple-drill/data.bin" in zf.namelist()
        assert zf.read("data_files/tuple-drill/data.bin") == blob
    ex_manifest = next(e for e in manifest["exercises"] if e["slug"] == "tuple-drill")
    assert ex_manifest["data_files"] == [
        {"filename": "data.bin", "path": "data_files/tuple-drill/data.bin"}
    ]
    assert ex_manifest["run_mem_limit_mb"] == 512
    assert ex_manifest["run_timeout_s"] == 30

    # Import into a fresh DB + store and confirm the bytes and overrides survive.
    fresh_sqlite = FreshSqliteRepo(tmp_path / "fresh.sqlite")
    await fresh_sqlite.connect()
    await seed_users(fresh_sqlite._conn, (1, "alice"))
    try:
        fresh_course_repo = CourseRepository(fresh_sqlite._conn)
        fresh_exercise_repo = ExerciseRepository(fresh_sqlite._conn)
        dst_store = ExerciseFileStore(
            ExerciseFileRepository(fresh_sqlite._conn), tmp_path / "dst_files"
        )
        importer = CoursePackageImporter(
            course_repo=fresh_course_repo,
            exercise_repo=fresh_exercise_repo,
            file_store=dst_store,
        )
        result = await importer.execute(package, ImportOptions(target_slug="df-imported"))
        assert result["valid"] is True and result["errors"] == []

        imported_run = await fresh_course_repo.get_run_by_slug("df-imported")
        imported_ex = next(
            e for e in await fresh_exercise_repo.list_by_course_run(imported_run.id)
            if e.slug == "tuple-drill"
        )
        assert imported_ex.run_mem_limit_mb == 512
        assert imported_ex.run_timeout_s == 30
        files = await dst_store.list(imported_ex.id)
        assert [f.filename for f in files] == ["data.bin"]
        assert dst_store.path_for(imported_ex.id, "data.bin").read_bytes() == blob
    finally:
        await fresh_sqlite.close()


# ---------------------------------------------------------------------------
# Spans, assignment digests, and practice_excluded round-trip
# ---------------------------------------------------------------------------


async def _seed_course_with_derived_rows(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository
):
    """A run with a span on a summary, an assignment digest, and an excluded objective."""
    run = await course_repo.create_run(
        run_uid="run-derived", template_id=None, slug="derived", title="Derived Course",
    )
    mat = await course_repo.create_material(
        material_uid="mat-d", course_run_id=run.id, module_id=None,
        slug="notes", title="Notes", content_type="markdown",
        body="Tuples cannot be modified by item assignment. Lists can.",
    )
    obj = await course_repo.create_objective(
        objective_uid="obj-d", course_run_id=run.id, module_id=None,
        slug="immutability", label="Immutability",
    )
    await course_repo.create_criterion(obj.id, position=0, label="Knows tuples are immutable")
    summary = await course_repo.create_summary(
        objective_id=obj.id, criterion_id=None, summary_body="Covers immutability",
        source_material_id=mat.id, support_status="supported", status="approved",
    )
    start = mat.body.index("Tuples")
    end = mat.body.index("assignment.") + len("assignment")
    await course_repo.create_span(
        summary_id=summary.id, source_material_id=mat.id,
        start_quote="Tuples cannot be modified", end_quote="by item assignment",
        span_start=start, span_end=end, method="exact", score=1.0,
    )
    # A second, practice-excluded objective.
    excluded = await course_repo.create_objective(
        objective_uid="obj-x", course_run_id=run.id, module_id=None,
        slug="terminal-workflow", label="Interactive terminal workflow",
    )
    await course_repo.create_criterion(excluded.id, position=0, label="Uses an interactive REPL")
    await course_repo.update_objective(excluded.id, practice_excluded=True)
    # An assignment with a prompt digest.
    assignment = await course_repo.create_assignment(
        assignment_uid="asg-d", course_run_id=run.id, module_id=None,
        slug="hw1", title="HW1", prompt_body="Background. Task: do X.",
        solution_body="Solution prose.",
        synopsis="Do X to the tuples", aliases=("Homework 1",),
    )
    await course_repo.create_assignment_digest(
        assignment_id=assignment.id, target="prompt",
        overview="Do X.", assessed_objective_slugs=["immutability"],
        sections=[
            {"heading": "Background", "treatment": "summarize", "content": "Topics named."},
            {"heading": "Task", "treatment": "verbatim", "content": "Task: do X."},
        ],
        status="approved",
    )
    return run, obj, mat, summary, assignment


async def test_export_includes_spans_digests_and_practice_excluded(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository,
) -> None:
    run, obj, mat, summary, assignment = await _seed_course_with_derived_rows(
        course_repo, exercise_repo
    )
    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo,
    ).build_package(run.slug)
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))

    exported_obj = next(o for o in manifest["objectives"] if o["slug"] == "immutability")
    exported_summary = exported_obj["summaries"][0]
    assert len(exported_summary["spans"]) == 1
    span = exported_summary["spans"][0]
    assert span["start_quote"] == "Tuples cannot be modified"
    assert span["source_material_slug"] == "notes"
    assert span["method"] == "exact"

    excluded = next(o for o in manifest["objectives"] if o["slug"] == "terminal-workflow")
    assert excluded["practice_excluded"] is True

    exported_asg = next(a for a in manifest["assignments"] if a["slug"] == "hw1")
    assert len(exported_asg["digests"]) == 1
    digest = exported_asg["digests"][0]
    assert digest["target"] == "prompt"
    assert digest["assessed_objective_slugs"] == ["immutability"]
    assert digest["sections"][1]["treatment"] == "verbatim"
    assert digest["status"] == "approved"


async def test_round_trip_restores_spans_digests_and_practice_excluded(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository, tmp_path: Path,
) -> None:
    run, obj, mat, summary, assignment = await _seed_course_with_derived_rows(
        course_repo, exercise_repo
    )
    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo,
    ).build_package(run.slug)

    fresh = SqliteRepository(tmp_path / "fresh.sqlite")
    await fresh.connect()
    await seed_users(fresh._conn, (1, "alice"))
    try:
        fresh_course = CourseRepository(fresh._conn)
        fresh_exercise = ExerciseRepository(fresh._conn)
        result = await CoursePackageImporter(
            course_repo=fresh_course, exercise_repo=fresh_exercise,
        ).execute(package, ImportOptions(target_slug="derived-imported"))
        assert result["valid"] is True
        assert result["errors"] == []

        imported_run = await fresh_course.get_run_by_slug("derived-imported")
        objectives = {o.slug: o for o in await fresh_course.list_objectives(imported_run.id)}

        # practice_excluded restored
        assert objectives["terminal-workflow"].practice_excluded is True
        assert objectives["immutability"].practice_excluded is False

        # spans restored, pointing at the same verbatim slice
        summaries = await fresh_course.list_summaries_for_objective(objectives["immutability"].id)
        spans = await fresh_course.list_spans_for_summary(summaries[0].id)
        assert len(spans) == 1
        imported_mat = await fresh_course.get_material_by_slug(imported_run.id, "notes")
        assert imported_mat.body[spans[0].span_start : spans[0].span_end] == "Tuples cannot be modified by item assignment"

        # digest restored
        imported_asg = await fresh_course.get_assignment_by_slug(imported_run.id, "hw1")
        assert imported_asg.synopsis == "Do X to the tuples"
        assert imported_asg.aliases == ("Homework 1",)
        digest = await fresh_course.get_assignment_digest(imported_asg.id, "prompt")
        assert digest is not None
        assert digest.overview == "Do X."
        assert digest.assessed_objective_slugs == ["immutability"]
        assert digest.sections[1]["content"] == "Task: do X."
        assert digest.status == "approved"
    finally:
        await fresh.close()


# ---------------------------------------------------------------------------
# Kind-specific authoring data (predict_run / ai_assisted_dev)
#
# These columns are the whole substance of their kinds: a predict_run with no
# snippets has nothing to run, and an ai_assisted_dev with no checks can never
# be completed (`all_checks_passed` needs a non-zero total). They were absent
# from the manifest, so both kinds imported as empty shells.
# ---------------------------------------------------------------------------

PREDICTION_ITEMS = [
    {
        "item_uid": "item-aa11",
        "language": "python",
        "code": "xs = [1, 2, 3]\nprint(xs[1:])",
        "question": "What does this print?",
    },
    {
        "item_uid": "item-bb22",
        "language": "bash",
        "code": "wc -l < data/in.txt",
        "question": "How many lines?",
        "before_script": "mkdir -p data\nprintf 'a\\nb\\n' > data/in.txt\n",
    },
]

DECISION_POINTS = [
    {"point_uid": "dp-01", "text": "What happens on an empty input file?"},
    {"point_uid": "dp-02", "text": "Is the count inclusive of the header row?"},
]

HIDDEN_CHECKS = [
    {"check_uid": "chk-01", "label": "Counts a two-line file", "code": "test \"$(mytool f)\" = 2"},
    {"check_uid": "chk-02", "label": "Handles an empty file", "code": "test \"$(mytool e)\" = 0"},
]


async def _seed_kind_specific_course(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository
):
    run = await course_repo.create_run(
        run_uid="run-kinds", template_id=None, slug="kinds-run", title="Kinds Run"
    )
    module = await course_repo.create_module(
        module_uid="mod-kinds", course_run_id=run.id, slug="kinds-week", title="Kinds Week"
    )
    await exercise_repo.create(
        exercise_uid="ex-predict",
        slug="predict-slicing",
        course_run_id=run.id,
        module_id=module.id,
        kind="predict_run",
        title="Predict Slicing",
        prediction_items_json=json.dumps(PREDICTION_ITEMS, separators=(",", ":")),
        reference_solution="print('reference')",
    )
    await exercise_repo.create(
        exercise_uid="ex-aidev",
        slug="build-counter",
        course_run_id=run.id,
        module_id=module.id,
        kind="ai_assisted_dev",
        title="Build A Counter",
        starter_code_language="bash",
        invocation_contract="mytool <file>  # prints the line count",
        decision_points_json=json.dumps(DECISION_POINTS, separators=(",", ":")),
        hidden_checks_json=json.dumps(HIDDEN_CHECKS, separators=(",", ":")),
        submission_limit=7,
        reference_solution="#!/usr/bin/env bash\nwc -l < \"$1\"\n",
        evidence_scope_json=json.dumps({"sections": [], "modules": ["kinds-week"]}),
    )
    return run


async def test_export_includes_predict_run_and_ai_dev_authoring_data(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run = await _seed_kind_specific_course(course_repo, exercise_repo)

    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug)

    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))
        by_slug = {e["slug"]: e for e in manifest["exercises"]}
        predict = by_slug["predict-slicing"]
        aidev = by_slug["build-counter"]

        assert predict["prediction_items"] == PREDICTION_ITEMS
        assert aidev["invocation_contract"] == "mytool <file>  # prints the line count"
        assert aidev["decision_points"] == DECISION_POINTS
        assert aidev["hidden_checks"] == HIDDEN_CHECKS
        assert aidev["submission_limit"] == 7
        assert zf.read(aidev["reference_solution_path"]).decode() == (
            "#!/usr/bin/env bash\nwc -l < \"$1\"\n"
        )


async def test_round_trip_preserves_predict_run_and_ai_dev_authoring_data(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
    tmp_path: Path,
) -> None:
    """Every uid survives verbatim. Transcript breadcrumbs and the check-reveal
    mechanism reference items and checks by uid, so re-minting them would break an
    imported course's grading only once a student was mid-session."""
    run = await _seed_kind_specific_course(course_repo, exercise_repo)
    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug)

    fresh = SqliteRepository(tmp_path / "fresh.sqlite")
    await fresh.connect()
    try:
        fresh_course = CourseRepository(fresh._conn)
        fresh_exercise = ExerciseRepository(fresh._conn)
        result = await CoursePackageImporter(
            course_repo=fresh_course, exercise_repo=fresh_exercise
        ).execute(package, ImportOptions(target_slug="kinds-imported"))
        assert result["errors"] == []

        imported_run = await fresh_course.get_run_by_slug("kinds-imported")
        by_slug = {e.slug: e for e in await fresh_exercise.list_by_course_run(imported_run.id)}

        predict = by_slug["predict-slicing"]
        assert json.loads(predict.prediction_items_json) == PREDICTION_ITEMS
        assert predict.reference_solution == "print('reference')"

        aidev = by_slug["build-counter"]
        assert aidev.invocation_contract == "mytool <file>  # prints the line count"
        assert json.loads(aidev.decision_points_json) == DECISION_POINTS
        assert json.loads(aidev.hidden_checks_json) == HIDDEN_CHECKS
        assert aidev.submission_limit == 7
        assert aidev.reference_solution == "#!/usr/bin/env bash\nwc -l < \"$1\"\n"
        # The whole course travels, so section and module slugs match verbatim.
        assert json.loads(aidev.evidence_scope_json) == {
            "sections": [], "modules": ["kinds-week"]
        }
    finally:
        await fresh.close()


async def test_import_rejects_predict_run_with_no_snippets(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    """An empty predict_run is not a degraded exercise, it is an unusable one — and
    it is exactly what every package written before the fields were exported holds."""
    run = await course_repo.create_run(
        run_uid="run-empty-pr", template_id=None, slug="empty-pr", title="Empty PR"
    )
    module = await course_repo.create_module(
        module_uid="mod-empty-pr", course_run_id=run.id, slug="wk", title="Wk"
    )
    await exercise_repo.create(
        exercise_uid="ex-empty-pr",
        slug="empty-predict",
        course_run_id=run.id,
        module_id=module.id,
        kind="predict_run",
        title="Empty Predict",
    )
    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug)

    result = await CoursePackageImporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).preview(package, ImportOptions(target_slug="somewhere-else"))

    assert result["valid"] is False
    assert any(
        "at least one prediction item" in e["message"] for e in result["errors"]
    )


async def test_import_rejects_ai_dev_without_contract_or_checks(
    course_repo: CourseRepository,
    exercise_repo: ExerciseRepository,
) -> None:
    run = await course_repo.create_run(
        run_uid="run-empty-ad", template_id=None, slug="empty-ad", title="Empty AD"
    )
    module = await course_repo.create_module(
        module_uid="mod-empty-ad", course_run_id=run.id, slug="wk", title="Wk"
    )
    await exercise_repo.create(
        exercise_uid="ex-empty-ad",
        slug="empty-aidev",
        course_run_id=run.id,
        module_id=module.id,
        kind="ai_assisted_dev",
        title="Empty AiDev",
    )
    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug)

    result = await CoursePackageImporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).preview(package, ImportOptions(target_slug="somewhere-else"))

    assert result["valid"] is False
    messages = " ".join(e["message"] for e in result["errors"])
    assert "invocation contract" in messages
    assert "completion check" in messages



# --- mentor-authored exercises travelling with a course ---------------------


async def _mentor_exercise(
    exercise_repo: ExerciseRepository, run_id: int, *, title: str
):
    """An exercise the mentor built for one student, scoped to this run."""
    return await exercise_repo.create_user_exercise(
        kind="pair_coding",
        title=title,
        course_run_id=run_id,
        starter_code="def f():\n    ...\n",
        hidden_tests="assert True",
        created_by_user_id="1",
        target_user_id="1",
    )


async def test_course_package_omits_mentor_exercises_by_default(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository
) -> None:
    """A course package is the course. A mentor exercise belongs to one student,
    so carrying it is a deliberate choice, not the default."""
    run = await _seed_course(course_repo, exercise_repo)
    await _mentor_exercise(exercise_repo, run.id, title="Mentor extra")

    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug)
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))

    assert "Mentor extra" not in {e["title"] for e in manifest["exercises"]}


async def test_course_package_can_carry_mentor_exercises(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository
) -> None:
    run = await _seed_course(course_repo, exercise_repo)
    await _mentor_exercise(exercise_repo, run.id, title="Mentor extra")

    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug, include_mentor_exercises=True)
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))

    match = [e for e in manifest["exercises"] if e["title"] == "Mentor extra"]
    assert len(match) == 1
    # It has no slug of its own — one is synthesised, or it could not travel at
    # all: the whole manifest addresses exercises by slug.
    assert match[0]["slug"]
    # Arrives as a draft: the receiving manager did not author it.
    assert match[0]["status"] == "draft"
    assert match[0]["mentor_authored"] is True


async def test_carried_mentor_exercise_never_names_the_student(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository
) -> None:
    run = await _seed_course(course_repo, exercise_repo)
    await _mentor_exercise(exercise_repo, run.id, title="Private extra")

    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug, include_mentor_exercises=True)
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        manifest = json.loads(zf.read("course.json"))

    match = [e for e in manifest["exercises"] if e["title"] == "Private extra"][0]
    assert "target_user_id" not in match
    assert "alice" not in json.dumps(match)


async def test_carried_mentor_exercise_round_trips_as_a_course_exercise(
    course_repo: CourseRepository, exercise_repo: ExerciseRepository, tmp_path: Path
) -> None:
    """Imported it is an ordinary course exercise: no student owns it, and its
    design survived the trip."""
    run = await _seed_course(course_repo, exercise_repo)
    await _mentor_exercise(exercise_repo, run.id, title="Adopted extra")
    package = await CoursePackageExporter(
        course_repo=course_repo, exercise_repo=exercise_repo
    ).build_package(run.slug, include_mentor_exercises=True)

    target = SqliteRepository(tmp_path / "target.sqlite")
    await target.connect()
    try:
        await seed_users(target._conn, (1, "alice"))
        target_course = CourseRepository(target._conn)
        target_exercises = ExerciseRepository(target._conn)
        result = await CoursePackageImporter(
            course_repo=target_course, exercise_repo=target_exercises
        ).execute(package, ImportOptions(mode="fresh_run", target_slug="adopted-run"))
        assert not result.get("errors")

        imported_run = await target_course.get_run_by_slug("adopted-run")
        exercises = await target_exercises.list_by_course_run(imported_run.id)
        match = [e for e in exercises if e.title == "Adopted extra"]
        assert len(match) == 1
        assert match[0].target_user_id is None
        assert match[0].status == "draft"
        assert match[0].hidden_tests == "assert True"
    finally:
        await target.close()
