"""Defect 4 — an extracted identifier that fails to resolve must leave a trace.

`_resolve_criterion_id` returns None for a uid it does not know and for one
belonging to a different objective. Refusing to fail the batch over it is right;
being silent about it is not. Sixteen events in the UAT corpus named a criterion
that did not resolve — one of them a fabricated uid carrying `mastered` — and
nothing recorded that it had happened.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

import aiosqlite
import pytest

from mira.storage.base import Message
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH, SqliteRepository
from mira.summarization.summarizer import (
    LEARNING_EVIDENCE_PIPELINE_NAME,
    ExtractedExerciseOutcome,
    ExtractedLearningEvidence,
    ExtractedObjectiveEvidence,
    Summarizer,
)

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

_MESSAGES = [
    Message(role="user", content="I used cat to show the file.", ts="t1"),
    Message(role="assistant", content="Good.", ts="t2"),
]


class MockLLM:
    def __init__(self, responses: list[str]) -> None:
        self._responses = list(responses)
        self._index = 0

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        response = self._responses[self._index]
        self._index += 1
        return response

    async def current_model(self) -> str:
        return "tier-model"


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "unresolved.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await db.execute(
            "INSERT INTO sessions (conv_id, kind, user_id, created_at)"
            " VALUES ('conv-1', 'pair_coder', 'alice', '2024-01-01T00:00:00')"
        )
        await db.commit()
        yield db


def _summarizer(conn, responses: list[str]) -> Summarizer:
    return Summarizer(
        llm=MockLLM(responses),
        profile_repo=ProfileRepository(conn),
        prompts_dir=PROMPTS_DIR,
        evidence_repo=EvidenceRepository(conn),
        exercise_repo=ExerciseRepository(conn),
        course_repo=CourseRepository(conn),
        audit_repo=PipelineAuditRepository(conn),
        model="test-model",
    )


async def _seed(conn) -> tuple[str, str]:
    """One exercise targeting two objectives, each with one criterion."""
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_1", template_id=None, slug="biol7200", title="BIOL 7200"
    )
    section = await course_repo.create_section(
        section_uid="sec_1", course_run_id=run.id, slug="bash", title="Bash", position=0
    )
    module = await course_repo.create_module(
        module_uid="mod_1", course_run_id=run.id, section_id=section.id,
        slug="bash-1", title="Bash 1",
    )
    scored = await course_repo.create_objective(
        objective_uid="obj_1", course_run_id=run.id, module_id=module.id,
        slug="file-display", label="Display file contents",
    )
    # A different section, so the tiered scope never pulls this in as a secondary
    # objective — otherwise "out of scope" is not out of scope at all.
    other_section = await course_repo.create_section(
        section_uid="sec_2", course_run_id=run.id, slug="python", title="Python",
        position=1,
    )
    other_module = await course_repo.create_module(
        module_uid="mod_2", course_run_id=run.id, section_id=other_section.id,
        slug="python-1", title="Python 1",
    )
    other = await course_repo.create_objective(
        objective_uid="obj_2", course_run_id=run.id, module_id=other_module.id,
        slug="pipe-operator", label="Chain commands with pipes",
    )
    scored_crit = await course_repo.create_criterion(
        scored.id, position=0, label="Student writes a `cat` command."
    )
    other_crit = await course_repo.create_criterion(
        other.id, position=0, label="Student writes a pipeline."
    )
    exercise = await ExerciseRepository(conn).create(
        kind="pair_coding", title="Files", course_run_id=run.id, module_id=module.id,
        objective_ids_json=json.dumps(["file-display", "pipe-operator"]),
    )
    await conn.execute(
        "UPDATE sessions SET exercise_id = ? WHERE conv_id = 'conv-1'", (exercise.id,)
    )
    await conn.commit()
    return scored_crit.criterion_uid, other_crit.criterion_uid


def _response(*criterion_uids: str | None) -> str:
    return json.dumps({
        "exercise_outcome": {"status": "completed", "rationale": "done"},
        "objective_evidence": [
            {
                "objective_slug": "file-display",
                "criterion_uid": uid,
                "status": "mastered",
                "evidence_kind": "student_statement",
                "evidence_excerpt": "cat notes.txt",
                "interpretation": "Wrote the command.",
                "confidence": "high",
            }
            for uid in criterion_uids
        ],
        "freeform_observations": [], "anchors": [], "open_threads": [],
    })


async def _audit(conn):
    logs = await PipelineAuditRepository(conn).list_logs(
        pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME
    )
    return logs[0]


async def test_a_fabricated_criterion_uid_is_counted(conn) -> None:
    """A uid matching no criterion at all — the shape that carried a silent
    `mastered` in the corpus."""
    await _seed(conn)
    summarizer = _summarizer(conn, [_response("crit_d65c3e48b2a415bb3f3fd962cb188ab")])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    tally = (await _audit(conn)).unresolved_ids_json
    assert tally["unknown_criterion_uids"] == ["crit_d65c3e48b2a415bb3f3fd962cb188ab"]
    assert tally["cross_objective_criterion_uids"] == []


async def test_a_cross_objective_criterion_uid_is_counted_separately(conn) -> None:
    """A real uid belonging to another objective. Dropping it is correct; the two
    must not be collapsed, because only the first indicates a real bug."""
    _scored, other = await _seed(conn)
    summarizer = _summarizer(conn, [_response(other)])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    tally = (await _audit(conn)).unresolved_ids_json
    assert tally["cross_objective_criterion_uids"] == [other]
    assert tally["unknown_criterion_uids"] == []


async def test_an_unresolved_objective_slug_is_counted(conn) -> None:
    """Zero in this corpus, because `_validate_objective_slugs` already fails the
    whole extraction on a slug the extractor was never shown.

    It is still reachable, and only on the path where it would hurt most: the batch
    pipeline validates against the context built hours earlier and then resolves
    against *current* state, so an objective that has since left scope passes the
    gate and lands NULL at write-back. Exercised here by driving the persister
    directly with an extraction naming an out-of-scope objective.
    """
    await _seed(conn)
    # The drift: the exercise no longer targets `pipe-operator`, and it lives in
    # another section so the secondary tier does not pull it back in.
    await conn.execute(
        "UPDATE exercises SET objective_ids_json = ?", (json.dumps(["file-display"]),)
    )
    await conn.commit()
    summarizer = _summarizer(conn, [])
    extracted = ExtractedLearningEvidence(
        exercise_outcome=ExtractedExerciseOutcome(status="completed", rationale="done"),
        objective_evidence=[
            ExtractedObjectiveEvidence(
                objective_slug="pipe-operator",
                criterion_uid=None,
                status="partial",
                evidence_kind="student_statement",
                evidence_excerpt="then piped it",
                interpretation="Mentioned a pipe.",
                confidence="low",
            )
        ],
    )
    audit = await PipelineAuditRepository(conn).create_log(
        audit_uid="aud_drift",
        pipeline_name=LEARNING_EVIDENCE_PIPELINE_NAME,
        status="succeeded",
        conv_id="conv-1",
        user_id="alice",
    )

    await summarizer._persist_learning_evidence(
        conv_id="conv-1",
        user_id="alice",
        persona_name="pair_coder",
        session_id="alice_pair_coder_1",
        extracted=extracted,
        audit_id=audit.id,
    )

    tally = (await _audit(conn)).unresolved_ids_json
    assert tally["unknown_objective_slugs"] == ["pipe-operator"]


async def test_a_clean_extraction_records_a_zeroed_tally(conn) -> None:
    """Present and empty, not absent. A NULL would be indistinguishable from a
    run that predates the counting."""
    scored, _other = await _seed(conn)
    summarizer = _summarizer(conn, [_response(scored)])

    await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    tally = (await _audit(conn)).unresolved_ids_json
    assert tally == {
        "unknown_criterion_uids": [],
        "cross_objective_criterion_uids": [],
        "unknown_objective_slugs": [],
    }


async def test_an_unresolved_uid_is_logged_with_the_conv_id(conn, caplog) -> None:
    """The tally answers "how often"; the log answers "which session"."""
    await _seed(conn)
    summarizer = _summarizer(conn, [_response("crit_bogus")])

    with caplog.at_level(logging.WARNING, logger="mira.summarization.summarizer"):
        await summarizer.run_pipeline("conv-1", "alice", "pair_coder", _MESSAGES)

    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("crit_bogus" in m and "conv-1" in m for m in warnings)


async def test_the_audit_column_is_added_to_an_existing_database(tmp_path) -> None:
    """`schema.sql` runs with CREATE TABLE IF NOT EXISTS, so a table an earlier
    release created never picks up a new column."""
    db_path = tmp_path / "legacy.sqlite"
    async with aiosqlite.connect(db_path) as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await db.execute(
            "ALTER TABLE pipeline_audit_logs DROP COLUMN unresolved_ids_json"
        )
        await db.commit()

    repo = SqliteRepository(db_path)
    await repo.connect()
    try:
        async with repo._conn.execute(
            "PRAGMA table_info(pipeline_audit_logs)"
        ) as cur:
            columns = {row[1] for row in await cur.fetchall()}
        assert "unresolved_ids_json" in columns
    finally:
        await repo.close()
