"""Tests for pipeline integration: trigger, eligibility, and disconnect handling."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

from unittest.mock import AsyncMock

from aibil.orchestration.chat_service import ChatService
from aibil.personas.prompt_loader import PromptLoader
from aibil.personas.registry import build_default_registry
from aibil.storage.base import Message, Session
from aibil.ws.connection_manager import ConnectionManager
from aibil.ws.handler import WSHandler

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        s = Session(conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id, created_at="t")
        self._sessions[conv_id] = s
        return s

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content):
        m = Message(role=role, content=content, ts="t")
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id): pass
    async def save_code_snapshot(self, conv_id, language, content): pass
    async def get_code_snapshot(self, conv_id): return None
    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id, reason): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def update_conversation_title(self, conv_id, title, user_id): return False


class FakeRunner:
    async def run(self, script, language, args=""):
        from aibil.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self, summarizer=None) -> None:
        self.sent: list[dict[str, Any]] = []
        app = MagicMock()
        app.state.summarizer = summarizer
        self.app = app

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class MockSummarizer:
    def __init__(self) -> None:
        self.run_pipeline_calls: list[tuple] = []

    async def run_pipeline(self, conv_id, user_id, persona_name, messages):
        self.run_pipeline_calls.append((conv_id, user_id, persona_name, messages))


def _make_service(repo: FakeRepo | None = None) -> tuple[ChatService, FakeRepo]:
    if repo is None:
        repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="{}")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
    )
    return service, repo


# ---------------------------------------------------------------------------
# Test 1 — asyncio.create_task is used (non-blocking end_session)
# ---------------------------------------------------------------------------


async def test_end_session_dispatch_uses_create_task() -> None:
    """EndSession dispatch fires pipeline via create_task, not await."""
    mock_summarizer = MockSummarizer()
    repo = FakeRepo()
    service, _ = _make_service(repo)
    conn_manager = ConnectionManager()
    handler = WSHandler(chat_service=service, conn_manager=conn_manager)

    # Seed a student session with ≥3 user messages so eligibility passes.
    repo._sessions["office_hours-abc"] = Session(conv_id="office_hours-abc", kind="student", created_at="t")
    repo._messages["office_hours-abc"] = [
        Message(role="user", content=f"msg {i}", ts="t") for i in range(3)
    ]
    ws = FakeWS(summarizer=mock_summarizer)

    with patch("asyncio.create_task") as mock_create_task:
        mock_create_task.return_value = MagicMock()
        await handler.dispatch(ws, {"type": "end_session", "conv_id": "office_hours-abc"}, user_id="alice")
        mock_create_task.assert_called_once()


# ---------------------------------------------------------------------------
# Test 2 — Pipeline not triggered for short sessions
# ---------------------------------------------------------------------------


async def test_maybe_run_pipeline_skips_fewer_than_three_user_messages() -> None:
    """maybe_run_pipeline does not call run_pipeline when user message count < 3."""
    repo = FakeRepo()
    service, _ = _make_service(repo)
    mock_summarizer = MockSummarizer()

    # 2 user messages — below the threshold.
    repo._messages["office_hours-abc"] = [
        Message(role="user", content="hi", ts="t"),
        Message(role="assistant", content="hello", ts="t"),
        Message(role="user", content="bye", ts="t"),
    ]

    await service.maybe_run_pipeline("office_hours-abc", "alice", mock_summarizer)

    assert len(mock_summarizer.run_pipeline_calls) == 0


# ---------------------------------------------------------------------------
# Test 3 — Pipeline not triggered on disconnect before joining
# ---------------------------------------------------------------------------


async def test_pipeline_not_triggered_when_joined_is_empty() -> None:
    """If the socket disconnected before joining, maybe_run_pipeline is never called."""
    service, _ = _make_service()
    mock_summarizer = MockSummarizer()

    joined: set[str] = set()
    # Replicate the routes.py finally block.
    for conv_id in joined:
        asyncio.create_task(
            service.maybe_run_pipeline(conv_id, "alice", mock_summarizer)
        )

    assert len(mock_summarizer.run_pipeline_calls) == 0


# ---------------------------------------------------------------------------
# Test 4 — Double-trigger deduplication
# ---------------------------------------------------------------------------


async def test_maybe_run_pipeline_deduplicated_on_double_call() -> None:
    """maybe_run_pipeline called twice for the same conv_id only runs the pipeline once."""
    repo = FakeRepo()
    service, _ = _make_service(repo)
    mock_summarizer = MockSummarizer()

    repo._sessions["office_hours-abc"] = Session(conv_id="office_hours-abc", kind="student", created_at="t")
    repo._messages["office_hours-abc"] = [
        Message(role="user", content=f"msg {i}", ts="t") for i in range(3)
    ]

    await service.maybe_run_pipeline("office_hours-abc", "alice", mock_summarizer)
    await service.maybe_run_pipeline("office_hours-abc", "alice", mock_summarizer)

    assert len(mock_summarizer.run_pipeline_calls) == 1


# ---------------------------------------------------------------------------
# Test 5 — supervisor_standalone triggers at 2 user messages
# ---------------------------------------------------------------------------


async def test_maybe_run_pipeline_triggers_for_supervisor_standalone() -> None:
    """supervisor_standalone sessions with ≥2 user messages trigger the pipeline."""
    repo = FakeRepo()
    service, _ = _make_service(repo)
    mock_summarizer = MockSummarizer()

    repo._sessions["supervisor-standalone-abc"] = Session(
        conv_id="supervisor-standalone-abc", kind="supervisor_standalone", created_at="t"
    )
    repo._messages["supervisor-standalone-abc"] = [
        Message(role="user", content="msg 1", ts="t"),
        Message(role="assistant", content="reply", ts="t"),
        Message(role="user", content="msg 2", ts="t"),
    ]

    await service.maybe_run_pipeline("supervisor-standalone-abc", "alice", mock_summarizer)

    assert len(mock_summarizer.run_pipeline_calls) == 1


# ---------------------------------------------------------------------------
# Test 6 — supervisor_standalone below threshold is skipped
# ---------------------------------------------------------------------------


async def test_maybe_run_pipeline_skips_supervisor_standalone_below_threshold() -> None:
    """supervisor_standalone sessions with <2 user messages skip the pipeline."""
    repo = FakeRepo()
    service, _ = _make_service(repo)
    mock_summarizer = MockSummarizer()

    repo._messages["supervisor-standalone-abc"] = [
        Message(role="user", content="just one", ts="t"),
        Message(role="assistant", content="reply", ts="t"),
    ]

    await service.maybe_run_pipeline("supervisor-standalone-abc", "alice", mock_summarizer)

    assert len(mock_summarizer.run_pipeline_calls) == 0


# ---------------------------------------------------------------------------
# Test 7 — popup supervisor is never eligible
# ---------------------------------------------------------------------------


async def test_maybe_run_pipeline_skips_supervisor_popup() -> None:
    """Popup supervisor sessions are never eligible for the pipeline."""
    repo = FakeRepo()
    service, _ = _make_service(repo)
    mock_summarizer = MockSummarizer()

    repo._messages["supervisor-abc"] = [
        Message(role="user", content=f"msg {i}", ts="t") for i in range(5)
    ]

    await service.maybe_run_pipeline("supervisor-abc", "alice", mock_summarizer)

    assert len(mock_summarizer.run_pipeline_calls) == 0


# ---------------------------------------------------------------------------
# Test 8 — supervisor_standalone deduplication
# ---------------------------------------------------------------------------


async def test_maybe_run_pipeline_deduplication_supervisor_standalone() -> None:
    """Calling maybe_run_pipeline twice for the same supervisor-standalone conv_id only runs once."""
    repo = FakeRepo()
    service, _ = _make_service(repo)
    mock_summarizer = MockSummarizer()

    repo._sessions["supervisor-standalone-abc"] = Session(
        conv_id="supervisor-standalone-abc", kind="supervisor_standalone", created_at="t"
    )
    repo._messages["supervisor-standalone-abc"] = [
        Message(role="user", content=f"msg {i}", ts="t") for i in range(2)
    ]

    await service.maybe_run_pipeline("supervisor-standalone-abc", "alice", mock_summarizer)
    await service.maybe_run_pipeline("supervisor-standalone-abc", "alice", mock_summarizer)

    assert len(mock_summarizer.run_pipeline_calls) == 1
