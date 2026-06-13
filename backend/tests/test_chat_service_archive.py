"""Chat service — session archiving scenarios.

Tests cover:
- on_chat_cleared archives the session instead of deleting messages
- on_chat_cleared marks session with reason 'student_reset'
- on_join sets exercise_id on the session when an active exercise exists
- on_archive_session archives the session and removes it from in-memory state
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.execution.types import RunResult
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import ConversationRepository, Message, Session
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager


# ---------------------------------------------------------------------------
# Helpers / stubs
# ---------------------------------------------------------------------------


def _make_exercise(kind: str = "ta_office_hours", exercise_id: int = 1) -> Exercise:
    return Exercise(
        id=exercise_id,
        kind=kind,
        title="Test Exercise",
        description="Test",
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode="driver",
        focus="medium",
        starter_code=None,
        starter_code_language=None,
    )


class FakeRepo(ConversationRepository):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}
        self._exercise_ids: dict[str, int] = {}
        self._archived: dict[str, str] = {}  # conv_id -> reason

    async def ensure_session(self, conv_id: str, kind: str, parent_conv_id=None, user_id=None) -> Session:
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id,
                user_id=user_id, created_at="2024-01-01T00:00:00"
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id: str) -> Session | None:
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id: str) -> list[Message]:
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id: str, role: str, content: str) -> Message:
        m = Message(role=role, content=content, ts="2024-01-01T00:00:00")
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id: str) -> None:
        self._messages.pop(conv_id, None)

    async def save_code_snapshot(self, conv_id: str, language: str, content: str) -> None:
        self._snapshots[conv_id] = (language, content)

    async def get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None:
        return self._snapshots.get(conv_id)

    async def set_session_exercise(self, conv_id: str, exercise_id: int) -> None:
        self._exercise_ids[conv_id] = exercise_id

    async def archive_session(self, conv_id: str, reason: str) -> None:
        self._archived[conv_id] = reason


class FakeExerciseRepo:
    def __init__(self, exercises: dict[int, Exercise | None] | None = None) -> None:
        self._exercises: dict[int, Exercise | None] = exercises or {}

    async def get(self, exercise_id: int) -> Exercise | None:
        return self._exercises.get(exercise_id)


class FakeRunner:
    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        return RunResult(stdout="ok", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(
    exercises: dict[str, Exercise | None] | None = None,
    llm_reply: str = "{}",
) -> tuple[ChatService, FakeRepo, FakeWS]:
    prompts_dir = Path(__file__).resolve().parents[2] / "docs" / "prompts"
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=llm_reply)
    exercise_repo = FakeExerciseRepo(exercises or {})

    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
    )
    ws = FakeWS()
    return service, repo, ws


# ---------------------------------------------------------------------------
# on_chat_cleared — archives instead of deleting
# ---------------------------------------------------------------------------


async def test_on_chat_cleared_does_not_delete_messages() -> None:
    service, repo, ws = _make_service()
    service._conns.register("office_hours-abc", ws)
    # Pre-load a message
    await repo.append_message("office_hours-abc", "user", "hello")

    await service.on_chat_cleared(conv_id="office_hours-abc")

    # Messages must still be in the DB (not deleted)
    msgs = await repo.list_messages("office_hours-abc")
    assert len(msgs) == 1
    assert msgs[0].content == "hello"


async def test_on_chat_cleared_archives_with_student_reset_reason() -> None:
    service, repo, ws = _make_service()
    service._conns.register("office_hours-abc", ws)

    await service.on_chat_cleared(conv_id="office_hours-abc")

    assert repo._archived.get("office_hours-abc") == "student_reset"


async def test_on_chat_cleared_still_emits_terminal_clear() -> None:
    service, repo, ws = _make_service()
    service._conns.register("office_hours-abc", ws)

    await service.on_chat_cleared(conv_id="office_hours-abc")

    types = [m["type"] for m in ws.sent]
    assert "terminal_clear" in types


async def test_on_chat_cleared_still_emits_code_clear() -> None:
    service, repo, ws = _make_service()
    service._conns.register("office_hours-abc", ws)

    await service.on_chat_cleared(conv_id="office_hours-abc")

    types = [m["type"] for m in ws.sent]
    assert "code_clear" in types


# ---------------------------------------------------------------------------
# on_join — records exercise_id when exercise is active
# ---------------------------------------------------------------------------


async def test_on_join_sets_exercise_id_for_student_session() -> None:
    ex = _make_exercise(kind="ta_office_hours", exercise_id=3)
    service, repo, ws = _make_service(exercises={3: ex})

    await service.on_join(
        conv_id="office_hours-abc", is_popup=False, parent_conv_id=None,
        user=None, ws=ws, exercise_id=3,
    )

    assert repo._exercise_ids.get("office_hours-abc") == 3


async def test_on_join_sets_exercise_id_for_pair_coder_session() -> None:
    ex = _make_exercise(kind="pair_coding", exercise_id=7)
    service, repo, ws = _make_service(exercises={7: ex})

    await service.on_join(
        conv_id="pair-abc", is_popup=False, parent_conv_id=None,
        user=None, ws=ws, exercise_id=7,
    )

    assert repo._exercise_ids.get("pair-abc") == 7


async def test_on_join_does_not_set_exercise_id_when_no_exercise_id() -> None:
    service, repo, ws = _make_service(exercises={})

    await service.on_join(conv_id="office_hours-abc", is_popup=False, parent_conv_id=None, user=None, ws=ws)

    assert "office_hours-abc" not in repo._exercise_ids


# ---------------------------------------------------------------------------
# on_archive_session
# ---------------------------------------------------------------------------


async def test_on_archive_session_archives_the_session() -> None:
    service, repo, ws = _make_service()
    # Pre-populate in-memory state
    service._code_state["office_hours-abc"] = ("python", "x = 1")
    service._session_exercise["office_hours-abc"] = None

    await service.on_archive_session(conv_id="office_hours-abc", reason="exercise_reset")

    assert repo._archived.get("office_hours-abc") == "exercise_reset"


async def test_on_archive_session_removes_code_state() -> None:
    service, repo, ws = _make_service()
    service._code_state["office_hours-abc"] = ("python", "x = 1")
    service._session_exercise["office_hours-abc"] = None

    await service.on_archive_session(conv_id="office_hours-abc", reason="exercise_reset")

    assert "office_hours-abc" not in service._code_state


async def test_on_archive_session_removes_session_exercise() -> None:
    service, repo, ws = _make_service()
    service._code_state["office_hours-abc"] = ("python", "x = 1")
    service._session_exercise["office_hours-abc"] = None

    await service.on_archive_session(conv_id="office_hours-abc", reason="exercise_reset")

    assert "office_hours-abc" not in service._session_exercise


async def test_on_archive_session_safe_when_no_in_memory_state() -> None:
    service, repo, ws = _make_service()
    # No prior state for this conv_id — should not raise
    await service.on_archive_session(conv_id="office_hours-xyz", reason="student_reset")
    assert repo._archived.get("office_hours-xyz") == "student_reset"
