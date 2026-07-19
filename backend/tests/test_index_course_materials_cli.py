from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository


class FakeLLM:
    """Returns one summary response per objective the service queries for."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def complete(self, *, system, messages, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        # Pull the objective slug from the user prompt or from the rendered system blocks.
        # Easiest: hard-code the expected slug here; tests below seed exactly one objective.
        return json.dumps(
            {
                "objective_slug": "tuple-mutability",
                "summaries": [
                    {
                        "criterion_position": None,
                        "summary_body": "Material covers tuples directly.",
                        "source_material_slug": "week-03-data-structures-notes",
                        "source_anchor": "tuples",
                        "support_status": "supported",
                    },
                    {
                        "criterion_position": 0,
                        "summary_body": "Criterion 0 evidence.",
                        "source_material_slug": "week-03-data-structures-notes",
                        "source_anchor": "tuples",
                        "support_status": "supported",
                    },
                    {
                        "criterion_position": 1,
                        "summary_body": "Criterion 1 evidence.",
                        "source_material_slug": "week-03-data-structures-notes",
                        "source_anchor": "tuples",
                        "support_status": "supported",
                    },
                ],
            }
        )

    async def current_model(self) -> str:
        return "tier-model"


def _load_script():
    path = Path(__file__).resolve().parents[1] / "scripts" / "index_course_materials.py"
    spec = importlib.util.spec_from_file_location("index_course_materials", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


async def test_cli_triggers_indexing(tmp_path: Path) -> None:
    db_path = tmp_path / "test.sqlite"
    repo = SqliteRepository(db_path)
    await repo.connect()
    try:
        course_repo = CourseRepository(repo._conn)
        run = await course_repo.create_run(
            run_uid="run-cs1",
            template_id=None,
            slug="cs1-spring",
            title="CS1 Spring",
        )
        module = await course_repo.create_module(
            module_uid="mod-week-03",
            course_run_id=run.id,
            slug="week-03",
            title="Week 3",
        )
        await course_repo.create_material(
            material_uid="mat-tuples",
            course_run_id=run.id,
            module_id=module.id,
            slug="week-03-data-structures-notes",
            title="Data Structures Notes",
            content_type="markdown",
            body="Tuples cannot be modified by item assignment.",
        )
        objective = await course_repo.create_objective(
            objective_uid="obj-tuple-mutability",
            course_run_id=run.id,
            module_id=module.id,
            slug="tuple-mutability",
            label="Tuple mutability",
            description=None,
            source="manual",
            status="approved",
        )
        await course_repo.create_criterion(
            objective.id, position=0, label="Crit 0"
        )
        await course_repo.create_criterion(
            objective.id, position=1, label="Crit 1"
        )
    finally:
        await repo.close()

    os.environ["MIRA_DB_PATH"] = str(db_path)
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    from mira.config import get_settings
    get_settings.cache_clear()
    try:
        script = _load_script()
        result = await script.run(
            ["--course-run", "cs1-spring", "--module", "week-03"],
            llm=FakeLLM(),
        )
    finally:
        get_settings.cache_clear()
        del os.environ["MIRA_DB_PATH"]
        del os.environ["ANTHROPIC_API_KEY"]
        del os.environ["MIRA_JWT_SECRET"]

    repo = SqliteRepository(db_path)
    await repo.connect()
    try:
        rows = await CourseRepository(repo._conn).list_summaries_for_objective(objective.id)
    finally:
        await repo.close()

    assert result == 0
    assert len(rows) == 3
