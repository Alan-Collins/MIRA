"""Integration tests for CalibrationService (real SQLite + repos)."""

from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path

import aiosqlite

from mira.learning.calibration_service import CalibrationService
from mira.storage.calibration_repository import CalibrationLabelRepository
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.summarization.summarizer import LEARNING_EVIDENCE_PIPELINE_NAME


async def _conn(tmp_path: Path) -> aiosqlite.Connection:
    conn = await aiosqlite.connect(tmp_path / "calib.sqlite")
    schema = (
        Path(__file__).resolve().parents[1]
        / "src" / "mira" / "storage" / "schema.sql"
    ).read_text()
    await conn.executescript(schema)
    await conn.commit()
    await conn.execute(
        "INSERT INTO users (id, username, hashed_password, role, created_at)"
        " VALUES (1, 'stu', 'x', 'user', '2026-01-01T00:00:00+00:00')"
    )
    await conn.commit()
    return conn


def _service(conn: aiosqlite.Connection) -> CalibrationService:
    return CalibrationService(
        conn=conn,
        audit_repo=PipelineAuditRepository(conn),
        evidence_repo=EvidenceRepository(conn),
        exercise_repo=ExerciseRepository(conn),
        course_repo=CourseRepository(conn),
        calibration_repo=CalibrationLabelRepository(conn),
    )


async def _seed_session(conn, conv_id: str, kind: str, exercise_id=None) -> None:
    await conn.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, created_at, exercise_id)"
        " VALUES (?, ?, 1, '2026-01-01T00:00:00+00:00', ?)",
        (conv_id, kind, exercise_id),
    )
    await conn.commit()


async def _seed_audit(conn, conv_id: str, transcript: str, objectives=None) -> None:
    await PipelineAuditRepository(conn).create_log(
        audit_uid=f"aud-{conv_id}",
        pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME,
        status="succeeded",
        conv_id=conv_id,
        user_id=1,
        input_json={
            "transcript": transcript,
            "exercise": {"title": "T", "kind": "pair_coder"},
            "objectives": objectives or [],
        },
    )


async def _seed_event(conn, conv_id: str, slug: str, status: str, confidence: str, objective_id=None) -> None:
    await EvidenceRepository(conn).append_event(
        event_uid=f"ev-{conv_id}-{slug}-{status}",
        user_id=1,
        course_run_id=None,
        objective_id=objective_id,
        exercise_id=None,
        conv_id=conv_id,
        session_id="s1",
        status=status,
        evidence_kind="student_statement",
        evidence_excerpt=f"excerpt for {slug}",
        interpretation="interp",
        confidence=confidence,
        source_json={"objective_slug": slug},
    )


async def test_sample_zip_contains_blind_sheet_and_answers(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    await _seed_session(conn, "pair-1", "pair_coder")
    await _seed_audit(conn, "pair-1", "HUMAN USER: loops are easy")
    await _seed_event(conn, "pair-1", "loops", "mastered", "high")

    data = await _service(conn).build_sample_zip(n=10)
    zf = zipfile.ZipFile(io.BytesIO(data))
    names = zf.namelist()
    assert "labels.csv" in names
    assert "answers.json" in names
    assert "README.md" in names
    assert "conversations/pair_coder__pair-1/transcript.md" in names
    assert "conversations/pair_coder__pair-1/context.md" in names

    # labels.csv withholds the verdict (blind)
    rows = list(csv.DictReader(io.StringIO(zf.read("labels.csv").decode())))
    assert rows[0]["objective_slug"] == "loops"
    assert rows[0]["human_status"] == ""

    # answers.json carries the extractor verdict separately
    answers = json.loads(zf.read("answers.json").decode())
    assert answers[0]["extractor_status"] == "mastered"
    assert answers[0]["extractor_confidence"] == "high"

    # transcript is what the extractor saw
    assert "loops are easy" in zf.read("conversations/pair_coder__pair-1/transcript.md").decode()
    await conn.close()


async def test_sample_includes_silent_targeted_objective(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    course = CourseRepository(conn)
    run = await course.create_run(run_uid="r1", template_id=None, slug="run1", title="Run 1")
    await course.create_objective(
        objective_uid="o-loops", course_run_id=run.id, module_id=None,
        slug="loops", label="Loops",
    )
    await course.create_objective(
        objective_uid="o-recursion", course_run_id=run.id, module_id=None,
        slug="recursion", label="Recursion",
    )
    exercise = await ExerciseRepository(conn).create(
        kind="pair_coder", title="Ex",
        course_run_id=run.id,
        objective_ids_json=json.dumps(["loops", "recursion"]),
    )
    await _seed_session(conn, "pair-1", "pair_coder", exercise_id=exercise.id)
    await _seed_audit(conn, "pair-1", "transcript")
    # extractor only emitted for loops; recursion was targeted but stayed silent
    await _seed_event(conn, "pair-1", "loops", "mastered", "high")

    data = await _service(conn).build_sample_zip(n=10)
    answers = json.loads(zipfile.ZipFile(io.BytesIO(data)).read("answers.json").decode())
    by_slug = {a["objective_slug"]: a for a in answers}
    assert by_slug["loops"]["extractor_status"] == "mastered"
    assert by_slug["recursion"]["extractor_status"] == "no_evidence"
    assert by_slug["recursion"]["extractor_confidence"] is None
    await conn.close()


async def test_sample_stratifies_across_kinds(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    # 3 pair convs, 1 student conv; n=2 must pick one of each kind, not two pairs
    for i in range(3):
        await _seed_session(conn, f"pair-{i}", "pair_coder")
        await _seed_audit(conn, f"pair-{i}", "t")
        await _seed_event(conn, f"pair-{i}", "loops", "mastered", "high")
    await _seed_session(conn, "stu-0", "student")
    await _seed_audit(conn, "stu-0", "t")
    await _seed_event(conn, "stu-0", "loops", "partial", "low")

    convs = await _service(conn)._sample_convs(2)
    kinds = {c.kind for c in convs}
    assert kinds == {"pair_coder", "student"}
    await conn.close()


async def test_import_labels_validates_and_skips_blanks(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    csv_text = (
        "conv_id,objective_id,objective_slug,kind,human_status\n"
        "pair-1,1,loops,pair_coder,mastered\n"
        "pair-1,2,recursion,pair_coder,\n"          # blank -> skipped
        "pair-1,3,closures,pair_coder,bogus\n"      # invalid -> error
        ",,,,mastered\n"                             # missing keys -> error
    )
    result = await _service(conn).import_labels_csv(csv_text=csv_text, labeller="alan")
    assert result["imported"] == 1
    assert result["skipped"] == 1
    assert len(result["errors"]) == 2

    rows = await CalibrationLabelRepository(conn).list_for_labeller("alan")
    assert len(rows) == 1
    assert rows[0].human_status == "mastered"
    await conn.close()


async def test_report_joins_labels_to_live_verdicts(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    await _seed_session(conn, "pair-1", "pair_coder")
    await _seed_audit(conn, "pair-1", "t")
    await _seed_event(conn, "pair-1", "loops", "mastered", "high")
    await _seed_event(conn, "pair-1", "recursion", "struggling", "low")
    repo = CalibrationLabelRepository(conn)
    # human agrees on loops, disagrees on recursion, and labels a silent objective
    await repo.upsert(conv_id="pair-1", objective_id=1, objective_slug="loops", labeller="alan", human_status="mastered")
    await repo.upsert(conv_id="pair-1", objective_id=2, objective_slug="recursion", labeller="alan", human_status="mastered")
    await repo.upsert(conv_id="pair-1", objective_id=None, objective_slug="ghost", labeller="alan", human_status="no_evidence")

    md = await _service(conn).build_report_markdown(labeller="alan")
    assert "Evidence Calibration Report — alan" in md
    assert "Cohen" in md
    # 3 units, 2 agreements (loops, ghost) -> 66.7%
    assert "66.7%" in md
    assert "Strongest Disagreements" in md
    assert "recursion" in md
    await conn.close()


async def test_report_reduces_multiple_events_to_latest(tmp_path: Path) -> None:
    conn = await _conn(tmp_path)
    await _seed_session(conn, "pair-1", "pair_coder")
    await _seed_audit(conn, "pair-1", "t")
    await _seed_event(conn, "pair-1", "loops", "struggling", "low")
    await _seed_event(conn, "pair-1", "loops", "mastered", "high")  # later event wins
    status, confidence, _ = await _service(conn)._extractor_verdict("pair-1", "loops")
    assert status == "mastered"
    assert confidence == "high"
    await conn.close()
