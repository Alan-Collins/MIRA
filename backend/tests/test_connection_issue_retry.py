"""A chat turn whose LLM call fails with a transient connection issue (APIError)
must be rolled back like a daily-cap rejection — no persisted user message left
behind — and the client must be told the failure is retryable so it can offer a
Retry button that resends the same text once the API recovers."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
from anthropic import APIError

from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager
from mira.ws.protocol import SystemMessage

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


class FlakyLLM:
    """Every completion fails with a transient Anthropic API connection error."""

    def _boom(self) -> APIError:
        return APIError(
            "overloaded",
            request=httpx.Request("POST", "https://api.anthropic.com"),
            body=None,
        )

    async def complete(self, **kwargs):
        raise self._boom()

    async def complete_with_tools(self, **kwargs):
        raise self._boom()


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    try:
        yield r
    finally:
        await r.close()


def _chat_service(repo: SqliteRepository) -> ChatService:
    return ChatService(
        repo=repo,
        llm=FlakyLLM(),
        runner=None,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        profile_repo=ProfileRepository(repo._conn),
        evidence_repo=EvidenceRepository(repo._conn),
    )


async def test_connection_issue_leaves_no_persisted_user_message(repo: SqliteRepository) -> None:
    conv_id = "office_hours-conn-rollback"
    await repo.ensure_session(conv_id, kind="student", user_id=None)

    svc = _chat_service(repo)
    await svc.on_chat_message(conv_id=conv_id, content="Why is i undefined?", user=None)

    messages = await repo.list_messages(conv_id)
    # The failed turn was rolled back so a later Retry of the same text does not
    # leave a duplicate user turn in the transcript.
    assert [m for m in messages if m.role == "user"] == []


async def test_connection_issue_broadcasts_retryable_system_message(repo: SqliteRepository) -> None:
    conv_id = "office_hours-conn-notice"
    await repo.ensure_session(conv_id, kind="student", user_id=None)

    svc = _chat_service(repo)
    broadcasts: list[object] = []

    async def _record(_conv_id: str, msg: object) -> None:
        broadcasts.append(msg)

    svc._broadcast = _record  # type: ignore[assignment]

    await svc.on_chat_message(conv_id=conv_id, content="hello", user=None)

    retryable = [
        m for m in broadcasts if isinstance(m, SystemMessage) and m.retryable
    ]
    assert retryable, f"expected a retryable system notice, got: {broadcasts}"
