"""Issue 8 (backend): a daily-cap-rejected turn must not leave a persisted user
message, so a later retry of the same text doesn't duplicate the turn."""

from __future__ import annotations

from pathlib import Path

import pytest

from mira.llm.anthropic_client import DailyCapExceededError
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


class CappedLLM:
    """Every completion is rejected pre-flight as over the daily cap."""

    async def complete(self, **kwargs):
        raise DailyCapExceededError()

    async def complete_with_tools(self, **kwargs):
        raise DailyCapExceededError()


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
        llm=CappedLLM(),
        runner=None,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        profile_repo=ProfileRepository(repo._conn),
        evidence_repo=EvidenceRepository(repo._conn),
    )


async def test_capped_turn_leaves_no_persisted_user_message(repo: SqliteRepository) -> None:
    conv_id = "office_hours-cap-rollback"
    await repo.ensure_session(conv_id, kind="student", user_id=None)  # unowned: local/test path

    svc = _chat_service(repo)
    await svc.on_chat_message(conv_id=conv_id, content="Why is i undefined?", user=None)

    messages = await repo.list_messages(conv_id)
    # The rejected turn was rolled back: no user (or assistant) message remains.
    assert [m for m in messages if m.role == "user"] == []
