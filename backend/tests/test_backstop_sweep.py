"""Tests for the backstop sweep that catches sessions with unsummarised messages.

The sweep complements ``on_chat_message``-driven and ``WebSocket disconnect``-
driven triggers: if the in-process trigger ever misses (process restart,
unhandled exception, scheduler hiccup, etc.) the sweep finds sessions with
``last_summarized_message_id`` below their newest message id and re-fires the
pipeline.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from mira.orchestration.chat_service import ChatService
from mira.orchestration.sweep import run_retention_purge, sweep_unsummarised_sessions
from mira.storage.config_repository import ConfigRepository
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from .conftest import seed_users
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


class RecordingSummarizer:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def run_pipeline(self, conv_id, user_id, persona_name, messages, **kwargs):
        self.calls.append({"conv_id": conv_id, "user_id": user_id})


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, "alice"), (2, "bob"))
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


async def _seed_messages(repo: SqliteRepository, conv_id: str, n: int) -> int:
    last_id = 0
    for i in range(n):
        u = await repo.append_message(conv_id, "user", f"u{i}")
        a = await repo.append_message(conv_id, "assistant", f"a{i}")
        last_id = max(last_id, u.id, a.id)
    return last_id


# ---------------------------------------------------------------------------
# list_sessions_with_unsummarised_messages
# ---------------------------------------------------------------------------


async def test_list_sessions_with_unsummarised_messages_returns_lagging_sessions(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    await _seed_messages(repo, "office_hours-a", n=3)
    # Watermark is 0 — should appear.
    rows = await repo.list_sessions_with_unsummarised_messages(limit=10)
    conv_ids = {r[0] for r in rows}
    assert "office_hours-a" in conv_ids


async def test_list_sessions_with_unsummarised_messages_excludes_caught_up(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    last_id = await _seed_messages(repo, "office_hours-a", n=3)
    await repo.set_last_summarized_message_id("office_hours-a", last_id)
    rows = await repo.list_sessions_with_unsummarised_messages(limit=10)
    assert all(r[0] != "office_hours-a" for r in rows)


async def test_list_sessions_with_unsummarised_messages_excludes_empty_sessions(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-empty", kind="student", user_id=1)
    rows = await repo.list_sessions_with_unsummarised_messages(limit=10)
    assert all(r[0] != "office_hours-empty" for r in rows)


async def test_list_sessions_with_unsummarised_messages_excludes_archived(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    await _seed_messages(repo, "office_hours-a", n=3)
    await repo.archive_session("office_hours-a", "student_reset")
    rows = await repo.list_sessions_with_unsummarised_messages(limit=10)
    assert all(r[0] != "office_hours-a" for r in rows)


# ---------------------------------------------------------------------------
# sweep_unsummarised_sessions
# ---------------------------------------------------------------------------


async def test_sweep_dispatches_maybe_run_pipeline_for_each_lagging_session(
    repo: SqliteRepository,
) -> None:
    await repo.ensure_session("office_hours-a", kind="student", user_id=1)
    await repo.ensure_session("office_hours-b", kind="student", user_id=2)
    await _seed_messages(repo, "office_hours-a", n=3)
    await _seed_messages(repo, "office_hours-b", n=3)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()

    dispatched = await sweep_unsummarised_sessions(
        repo=repo, chat_service=service, summarizer=summarizer, limit=10,
    )

    assert dispatched == 2
    conv_ids = {c["conv_id"] for c in summarizer.calls}
    assert conv_ids == {"office_hours-a", "office_hours-b"}


async def test_sweep_skips_sessions_without_user_id(
    repo: SqliteRepository,
) -> None:
    """Sessions whose user_id was never set are skipped (the dispatch needs a user)."""
    await repo.ensure_session("office_hours-ghost", kind="student", user_id=None)
    await _seed_messages(repo, "office_hours-ghost", n=3)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()

    dispatched = await sweep_unsummarised_sessions(
        repo=repo, chat_service=service, summarizer=summarizer, limit=10,
    )

    assert dispatched == 0
    assert summarizer.calls == []


async def test_sweep_respects_limit(
    repo: SqliteRepository,
) -> None:
    for i in range(5):
        await repo.ensure_session(f"office_hours-{i}", kind="student", user_id=1)
        await _seed_messages(repo, f"office_hours-{i}", n=3)

    service = _make_chat_service(repo)
    summarizer = RecordingSummarizer()
    dispatched = await sweep_unsummarised_sessions(
        repo=repo, chat_service=service, summarizer=summarizer, limit=2,
    )
    assert dispatched == 2
    assert len(summarizer.calls) == 2


# ---------------------------------------------------------------------------
# run_retention_purge (config-driven)
# ---------------------------------------------------------------------------


async def test_run_retention_purge_noop_when_unset(repo: SqliteRepository) -> None:
    """Default config (retention_days = '') purges nothing."""
    config_repo = ConfigRepository(repo._conn)
    await config_repo.set("retention_days", "")
    await repo.ensure_session("office_hours-old", kind="student", user_id=1)
    await _seed_messages(repo, "office_hours-old", n=2)

    purged = await run_retention_purge(repo=repo, config_repo=config_repo)
    assert purged == 0


async def test_run_retention_purge_uses_configured_window(
    repo: SqliteRepository,
) -> None:
    """With a 30-day window, a session created 100 days ago is purged."""
    config_repo = ConfigRepository(repo._conn)
    await config_repo.set("retention_days", "30")

    old = "2000-01-01T00:00:00+00:00"
    await repo.ensure_session("office_hours-old", kind="student", user_id=1)
    await _seed_messages(repo, "office_hours-old", n=2)
    # Backdate the session well past the window
    await repo._conn.execute(
        "UPDATE sessions SET created_at = ? WHERE conv_id = 'office_hours-old'",
        (old,),
    )
    await repo._conn.commit()

    purged = await run_retention_purge(repo=repo, config_repo=config_repo)
    assert purged == 1

    async with repo._conn.execute(
        "SELECT COUNT(*) FROM sessions WHERE conv_id = 'office_hours-old'"
    ) as cur:
        (n,) = await cur.fetchone()
    assert n == 0
