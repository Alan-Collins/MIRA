"""A fresh test-out session seeds a hidden opening turn so the assessor introduces
the assessment before the student types — matching the other session kinds."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

from mira.execution.types import RunResult
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.course_repository import CourseRepository
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager

from .conftest import seed_users

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


class FakeRunner:
    async def run(self, script, language, args=""):
        return RunResult(stdout="", stderr="", exit_code=0)


async def _make_service(repo: SqliteRepository, reply: str):
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=reply)
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        course_repo=CourseRepository(repo._conn),
    )
    return service, llm


async def _seed(repo: SqliteRepository) -> None:
    course_repo = CourseRepository(repo._conn)
    run = await course_repo.create_run(
        run_uid="run-t", template_id=None, slug="t-run", title="T Run"
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-files", course_run_id=run.id, module_id=None,
        slug="files-io", label="File IO", description="Read and write files",
        success_criteria="Open, read, and close files safely.",
    )
    await repo.ensure_session("testout-1", kind="testout", user_id="1")
    await repo.set_session_testout_objective("testout-1", objective.id)


async def test_assessor_greeting_seeds_hidden_turn_and_opening(tmp_path: Path) -> None:
    repo = SqliteRepository(tmp_path / "t.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "student-1"))
    try:
        await _seed(repo)
        service, llm = await _make_service(repo, "Welcome. I'll assess your understanding.")

        await service._send_auto_assessor_greeting("testout-1")

        msgs = await repo.list_messages("testout-1")
        assert len(msgs) == 2
        assert msgs[0].role == "user" and msgs[0].hidden is True and msgs[0].content == "Hi."
        assert msgs[1].role == "assistant" and msgs[1].hidden is False
        assert msgs[1].content == "Welcome. I'll assess your understanding."
        # The opening uses the assessor system prompt with the target objective.
        system = llm.complete.call_args.kwargs["system"]
        assert "File IO" in system
        assert "assessor" in system.lower()
    finally:
        await repo.close()


async def test_assessor_greeting_not_duplicated_on_refire(tmp_path: Path) -> None:
    repo = SqliteRepository(tmp_path / "t2.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "student-1"))
    try:
        await _seed(repo)
        service, llm = await _make_service(repo, "Welcome.")

        await service._send_auto_assessor_greeting("testout-1")
        await service._send_auto_assessor_greeting("testout-1")

        msgs = await repo.list_messages("testout-1")
        hidden = [m for m in msgs if m.role == "user" and m.hidden]
        assistant = [m for m in msgs if m.role == "assistant"]
        assert len(hidden) == 1
        assert len(assistant) == 1
        assert llm.complete.await_count == 1
    finally:
        await repo.close()
