from __future__ import annotations

import os
from pathlib import Path

from .conftest import seed_users
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.sqlite import SqliteRepository


async def test_cli_derives_state_for_one_student(tmp_path: Path, capsys) -> None:
    db_path = tmp_path / "state.sqlite"
    os.environ["MIRA_DB_PATH"] = str(db_path)
    from mira.config import get_settings

    get_settings.cache_clear()
    repo = SqliteRepository(db_path)
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        course_repo = CourseRepository(repo._conn)
        evidence_repo = EvidenceRepository(repo._conn)
        run = await course_repo.create_run(
            run_uid="run-cli",
            template_id=None,
            slug="cli-run",
            title="CLI Run",
        )
        objective = await course_repo.create_objective(
            objective_uid="obj-cli",
            course_run_id=run.id,
            module_id=None,
            slug="tuple-mutability",
            label="Tuple mutability",
        )
        criterion = await course_repo.create_criterion(
            objective.id, position=0, label="States tuples are immutable"
        )
        await evidence_repo.append_event(
            event_uid="ev-cli",
            user_id=1,
            course_run_id=run.id,
            objective_id=objective.id,
            criterion_id=criterion.id,
            exercise_id=None,
            conv_id=None,
            session_id=None,
            status="mastered",
            evidence_kind="student_statement",
            evidence_excerpt="Tuples cannot be changed in place.",
            interpretation="Direct positive evidence.",
            confidence="high",
        )
    finally:
        await repo.close()

    from scripts.derive_student_state import run as cli_run

    code = await cli_run(["--user-id", "alice", "--course-run", "cli-run"])
    captured = capsys.readouterr()

    assert code == 0
    assert "derived 1 objective state" in captured.out
    assert "tuple-mutability: mastered" in captured.out

    repo = SqliteRepository(db_path)
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"))
    try:
        state = await EvidenceRepository(repo._conn).get_objective_state(
            user_id=1,
            course_run_id=run.id,
            objective_id=objective.id,
        )
        assert state is not None
        assert state.current_status == "mastered"
    finally:
        await repo.close()
        get_settings.cache_clear()
        del os.environ["MIRA_DB_PATH"]
