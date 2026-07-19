from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository


class FakeLLM:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def complete(self, *, system: str, messages: list, **kwargs) -> str:
        self.calls.append({"system": system, "messages": messages, "kwargs": kwargs})
        return json.dumps(
            {
                "objectives": [
                    {
                        "slug": "tuple-mutability",
                        "label": "Tuple mutability",
                        "description": "Explain tuple immutability.",
                        "criteria": [
                            {
                                "label": "Predict tuple item assignment raises TypeError.",
                                "description": None,
                            },
                            {
                                "label": "Distinguish tuples from lists by mutability.",
                                "description": None,
                            },
                        ],
                        "source_material_slugs": ["week-03-data-structures-notes"],
                        "rationale": "The notes contrast mutable and immutable sequence types.",
                    }
                ]
            }
        )

    async def current_model(self) -> str:
        return "tier-model"


def _load_script():
    path = Path(__file__).resolve().parents[1] / "scripts" / "extract_objectives.py"
    spec = importlib.util.spec_from_file_location("extract_objectives", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


async def test_cli_triggers_extraction_and_writes_candidates(tmp_path: Path) -> None:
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
        candidates = await CourseRepository(repo._conn).list_objective_candidates(
            course_run_id=run.id
        )
    finally:
        await repo.close()

    assert result == 0
    assert [candidate.slug for candidate in candidates] == ["tuple-mutability"]
