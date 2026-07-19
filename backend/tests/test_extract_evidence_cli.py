from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

from .conftest import seed_users
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


class FakeLLM:
    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        return json.dumps(
            {
                "exercise_outcome": {
                    "status": "completed",
                    "rationale": "Hidden tests passed and the student completed the task.",
                },
                "objective_evidence": [
                    {
                        "objective_slug": "tuple-mutability",
                        "status": "misconception",
                        "evidence_kind": "student_statement",
                        "evidence_excerpt": "I guess they are equivalent.",
                        "interpretation": "Student did not identify immutability as the difference.",
                        "confidence": "high",
                    }
                ],
                "freeform_observations": [],
                "anchors": [],
                "open_threads": [],
            }
        )

    async def current_model(self) -> str:
        return "tier-model"


def _load_script():
    path = Path(__file__).resolve().parents[1] / "scripts" / "extract_evidence.py"
    spec = importlib.util.spec_from_file_location("extract_evidence", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


async def test_cli_triggers_session_evidence_extraction(tmp_path: Path) -> None:
    db_path = tmp_path / "test.sqlite"
    repo = SqliteRepository(db_path)
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        course_repo = CourseRepository(repo._conn)
        run = await course_repo.create_run(
            run_uid="run-cs1",
            template_id=None,
            slug="cs1-spring",
            title="CS1 Spring",
        )
        objective = await course_repo.create_objective(
            objective_uid="obj-tuples",
            course_run_id=run.id,
            module_id=None,
            slug="tuple-mutability",
            label="Tuple mutability",
        )
        exercise = await ExerciseRepository(repo._conn).create(
            kind="pair_coding",
            title="Tuple Practice",
            course_run_id=run.id,
            objective_ids_json='["tuple-mutability"]',
            completion_criteria="Pass hidden tests.",
        )
        await repo.ensure_session("pair-1", kind="pair_coder", user_id=1)
        await repo.set_session_exercise("pair-1", exercise.id)
        await repo.append_message("pair-1", "user", "I guess they are equivalent.")
        await repo.append_message("pair-1", "assistant", "Let's compare mutability.")
    finally:
        await repo.close()

    os.environ["MIRA_DB_PATH"] = str(db_path)
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    from mira.config import get_settings
    get_settings.cache_clear()
    try:
        result = await _load_script().run(["--conv-id", "pair-1"], llm=FakeLLM())
    finally:
        get_settings.cache_clear()
        del os.environ["MIRA_DB_PATH"]
        del os.environ["ANTHROPIC_API_KEY"]
        del os.environ["MIRA_JWT_SECRET"]

    repo = SqliteRepository(db_path)
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        events = await EvidenceRepository(repo._conn).list_events(conv_id="pair-1")
    finally:
        await repo.close()

    assert result == 0
    assert len(events) == 1
    assert events[0].objective_id == objective.id
