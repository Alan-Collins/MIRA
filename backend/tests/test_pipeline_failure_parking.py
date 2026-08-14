"""A failed summarisation is parked for a manager, not retried on a loop.

The sweep re-fires off the watermark every 30 seconds and nothing used to gate
that on the failure history, so a session that failed *deterministically* — a
conversation over the context window, a response the evidence extractor cannot
parse — re-ran forever. Where the failure came after a successful LLM response,
every one of those attempts was billed, to the student, against their own spend
limit, until it emptied and locked them out of MIRA for the rest of the period.

The provider SDKs already retry transient transport failures internally, so a
failure that reaches this layer has had its retries. It is recorded with its
reason and left alone until a manager asks for another attempt.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from mira.llm.base import SpendLimitExceededError
from mira.orchestration.chat_service import ChatService
from mira.orchestration.sweep import sweep_unsummarised_sessions
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager
from .conftest import seed_users

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


class ExplodingSummarizer:
    """Fails every time, the way a context-overflow or parse error does."""

    def __init__(self, exc: Exception | None = None) -> None:
        self.calls = 0
        self._exc = exc or RuntimeError("context length exceeded")

    async def run_pipeline(self, *args: Any, **kwargs: Any) -> None:
        self.calls += 1
        raise self._exc


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, "alice"))
    try:
        yield r
    finally:
        await r.close()


def _make_chat_service(repo: SqliteRepository) -> ChatService:
    return ChatService(
        repo=repo,
        llm=AsyncMock(),
        runner=None,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        profile_repo=ProfileRepository(repo._conn),
        evidence_repo=EvidenceRepository(repo._conn),
    )


async def _seed(repo: SqliteRepository, conv_id: str, turns: int = 3) -> None:
    await repo.ensure_session(conv_id, kind="student", user_id=1)
    for i in range(turns):
        await repo.append_message(conv_id, "user", f"u{i}")
        await repo.append_message(conv_id, "assistant", f"a{i}")


# ---------------------------------------------------------------------------
# Recording a failure
# ---------------------------------------------------------------------------


async def test_failure_records_reason_and_attempt_count(repo: SqliteRepository) -> None:
    await _seed(repo, "office_hours-a")
    service = _make_chat_service(repo)

    await service.maybe_run_pipeline("office_hours-a", 1, ExplodingSummarizer())

    failure = await repo.get_pipeline_failure("office_hours-a")
    assert failure is not None
    assert failure.attempts == 1
    assert "context length exceeded" in failure.error
    assert await repo.get_pipeline_status("office_hours-a") == "failed"


async def test_parked_session_is_not_retried_by_the_sweep(
    repo: SqliteRepository,
) -> None:
    """The whole point: one attempt, then nothing until a human asks."""
    await _seed(repo, "office_hours-a")
    service = _make_chat_service(repo)
    summarizer = ExplodingSummarizer()

    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)
    assert summarizer.calls == 1

    for _ in range(3):
        await sweep_unsummarised_sessions(
            repo=repo, chat_service=service, summarizer=summarizer, limit=10
        )
    assert summarizer.calls == 1


async def test_retry_runs_once_more_and_counts_the_second_failure(
    repo: SqliteRepository,
) -> None:
    await _seed(repo, "office_hours-a")
    service = _make_chat_service(repo)
    summarizer = ExplodingSummarizer()
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    await repo.clear_pipeline_failure("office_hours-a")
    assert await repo.get_pipeline_status("office_hours-a") is None

    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    assert summarizer.calls == 2
    failure = await repo.get_pipeline_failure("office_hours-a")
    assert failure is not None and failure.attempts == 2


async def test_successful_retry_clears_the_failure(repo: SqliteRepository) -> None:
    """A session that finally summarises leaves no parked failure behind."""

    class OnceThenFine:
        def __init__(self) -> None:
            self.calls = 0

        async def run_pipeline(self, *args: Any, **kwargs: Any) -> None:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("transient")

    await _seed(repo, "office_hours-a")
    service = _make_chat_service(repo)
    summarizer = OnceThenFine()

    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)
    await repo.clear_pipeline_failure("office_hours-a")
    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    assert await repo.get_pipeline_status("office_hours-a") == "complete"
    assert await repo.get_pipeline_failure("office_hours-a") is None


# ---------------------------------------------------------------------------
# The deferred_cap carve-out
# ---------------------------------------------------------------------------


async def test_spend_limit_defers_without_parking(repo: SqliteRepository) -> None:
    """`deferred_cap` is not a failure: the call was refused pre-flight at no
    cost and clears itself at the next period rollover, so it must keep its
    place on the automatic path and never reach a manager's queue."""
    await _seed(repo, "office_hours-a")
    service = _make_chat_service(repo)
    summarizer = ExplodingSummarizer(SpendLimitExceededError("over limit"))

    await service.maybe_run_pipeline("office_hours-a", 1, summarizer)

    assert await repo.get_pipeline_status("office_hours-a") == "deferred_cap"
    assert await repo.get_pipeline_failure("office_hours-a") is None

    rows = await repo.list_sessions_with_unsummarised_messages(limit=10)
    assert any(r[0] == "office_hours-a" for r in rows)


# ---------------------------------------------------------------------------
# Listing for the manager
# ---------------------------------------------------------------------------


async def test_list_parked_failures_reports_what_a_manager_needs(
    repo: SqliteRepository,
) -> None:
    await _seed(repo, "office_hours-a")
    await _seed(repo, "office_hours-b")
    service = _make_chat_service(repo)
    await service.maybe_run_pipeline("office_hours-a", 1, ExplodingSummarizer())

    parked = await repo.list_parked_pipeline_failures()

    assert [p.conv_id for p in parked] == ["office_hours-a"]
    assert parked[0].kind == "student"
    assert parked[0].username == "alice"
    assert parked[0].attempts == 1
    assert "context length exceeded" in parked[0].error


async def test_list_parked_failures_excludes_test_runs(repo: SqliteRepository) -> None:
    """A manager's own test-drive of a draft never reaches the pipeline at all,
    so it can never be parked — but the query must not surface one either."""
    await repo.create_test_session(
        "office_hours-test", kind="student", user_id=1, exercise_id=99
    )
    await repo.append_message("office_hours-test", "user", "hello")
    await repo.record_pipeline_failure("office_hours-test", "boom")

    assert await repo.list_parked_pipeline_failures() == []


# ---------------------------------------------------------------------------
# Restart interaction
# ---------------------------------------------------------------------------


async def test_restart_releases_running_sessions_rather_than_parking_them(
    tmp_path: Path,
) -> None:
    """A server restart mid-summarisation is not a summarisation failure.

    The startup reset used to write 'failed', which under parking would strand
    every in-flight session behind a manual retry. It clears the status instead,
    so the sweep picks the session up on its next pass.
    """
    db = tmp_path / "restart.sqlite"
    r = SqliteRepository(db)
    await r.connect()
    await seed_users(r._conn, (1, "alice"))
    await r.ensure_session("office_hours-a", kind="student", user_id=1)
    await r.append_message("office_hours-a", "user", "hi")
    await r.set_pipeline_status("office_hours-a", "running")
    await r.close()

    r2 = SqliteRepository(db)
    await r2.connect()
    try:
        assert await r2.get_pipeline_status("office_hours-a") is None
        rows = await r2.list_sessions_with_unsummarised_messages(limit=10)
        assert any(row[0] == "office_hours-a" for row in rows)
    finally:
        await r2.close()
