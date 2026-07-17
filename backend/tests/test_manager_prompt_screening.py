"""Tests for manager_prompt handling.

Manager prompts are wrapped at runtime (Part A) so the persona's core
instructions take precedence, but they are **not** content-screened before
save: the manager_prompt field exists precisely to steer AI behaviour, and
LLM screening produced false positives on legitimate authoring guidance. The
old save-time screener has been removed — Part B here guards against it being
reintroduced.
"""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"

# A manager_prompt phrased as behavioural guidance to the AI — the exact shape
# the old screener flagged as "a command to an AI". It is legitimate authoring.
COMMAND_LIKE_PROMPT = (
    "Push the user towards stating the functional significance of what they are "
    "describing, but be careful not to reveal the answer."
)

TA_TOPICS = [
    {
        "uid": "recursion",
        "question": "Why does recursion need a base case?",
        "objective_slugs": ["recursion-base-case"],
        "expected_answers": ["Student explains base cases."],
    }
]


# ---------------------------------------------------------------------------
# Shared fakes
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

    async def get_session_owner(self, conv_id):
        return None

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content, hidden=False):
        m = Message(role=role, content=content, ts="t", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id): pass
    async def save_code_snapshot(self, conv_id, language, content): pass
    async def get_code_snapshot(self, conv_id): return None
    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def has_any_mentor_messages(self, user_id): return True


class FakeRunner:
    async def run(self, script, language, args=""):
        from mira.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class FakeExerciseRepo:
    def __init__(self) -> None:
        self.created: list[dict] = []

    async def create_user_exercise(self, **kwargs):
        self.created.append(kwargs)
        return Exercise(
            id=1, kind=kwargs.get("kind", "ta_office_hours"),
            title=kwargs.get("title", ""), description=None,
            manager_prompt=kwargs.get("manager_prompt"),
            topics=None, created_at="t", updated_at="t",
        )


class FakeProfileRepo:
    async def get_profile(self, user_id, persona_name):
        return None

    async def list_exercises_with_sessions(self, user_id):
        return []

    async def get_latest_session_summary_for_exercise(self, user_id, exercise_id):
        return None


class FakeLLMCapturingSystem:
    """LLM fake that records system prompts passed to complete()."""

    def __init__(self, response: str = "ok") -> None:
        self._response = response
        self.captured_systems: list[str | None] = []

    async def complete(self, *, system, messages, **kwargs) -> str:
        self.captured_systems.append(system)
        return self._response

    async def complete_with_tools(self, *, system, messages, **kwargs) -> str:
        return self._response


class FakeLLMToolNoScreen:
    """Drives the tool executor. `complete` returns a plain (non-JSON) string:
    incidental callers like auto-title tolerate it, but the removed screener
    would choke on it and (fail-closed) block the save — so a successful save
    proves no screening ran."""

    def __init__(self, tool_name: str, tool_input: dict) -> None:
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.tool_result: str | None = None

    async def complete(self, *, system, messages, **kwargs) -> str:
        return "Auto Title"

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                   model=None, max_tokens=None, cache=False, **kwargs) -> str:
        self.tool_result = await tool_executor(self.tool_name, self.tool_input)
        return "ok"


_STUDENT_CONV = "office_hours-test"


def _make_student_service(llm, exercise: Exercise | None = None) -> tuple[ChatService, FakeWS]:
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
    )
    if exercise:
        service._session_exercise[_STUDENT_CONV] = exercise
    ws = FakeWS()
    return service, ws


def _make_mentor_standalone_service(llm, exercise_repo=None) -> tuple[ChatService, FakeWS]:
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
        profile_repo=FakeProfileRepo(),
    )
    ws = FakeWS()
    return service, ws


# ---------------------------------------------------------------------------
# Part A — system prompt wrapping tests (retained containment layer)
# ---------------------------------------------------------------------------


def _make_exercise(manager_prompt: str | None) -> Exercise:
    return Exercise(
        id=1, kind="ta_office_hours", title="Test",
        description=None, manager_prompt=manager_prompt,
        topics="recursion",
        created_at="t", updated_at="t",
    )


async def test_system_prompt_student_wraps_manager_prompt() -> None:
    """Student system prompt wraps manager_prompt in <exercise_instructions> tags."""
    exercise = _make_exercise("Focus only on lists.")
    llm = FakeLLMCapturingSystem(response=json.dumps({
        "response_message": "hi", "code": {"language": "none", "content": "", "args": ""}
    }))
    service, ws = _make_student_service(llm, exercise)
    service._conns.register(_STUDENT_CONV, ws)

    await service.on_chat_message(conv_id=_STUDENT_CONV, content="hello")

    assert llm.captured_systems, "LLM was never called"
    system = llm.captured_systems[0]
    assert system is not None
    assert "<exercise_instructions>" in system
    assert "</exercise_instructions>" in system
    assert "Focus only on lists." in system


async def test_system_prompt_student_no_manager_prompt_no_block() -> None:
    """When manager_prompt is None, no <exercise_instructions> block is appended."""
    exercise = _make_exercise(None)
    llm = FakeLLMCapturingSystem(response=json.dumps({
        "response_message": "hi", "code": {"language": "none", "content": "", "args": ""}
    }))
    service, ws = _make_student_service(llm, exercise)
    service._conns.register(_STUDENT_CONV, ws)

    await service.on_chat_message(conv_id=_STUDENT_CONV, content="hello")

    assert llm.captured_systems
    system = llm.captured_systems[0]
    assert "<exercise_instructions>" not in (system or "")


# ---------------------------------------------------------------------------
# Part B — screening removed
# ---------------------------------------------------------------------------


def test_screen_exercise_content_module_removed() -> None:
    """The save-time screener module has been removed entirely."""
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("mira.exercise.service")


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def test_create_exercise_http_command_like_prompt_saves(client: TestClient) -> None:
    """POST /exercises with a behavioural-guidance manager_prompt is accepted (no screening)."""
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Guided Exercise", "manager_prompt": COMMAND_LIKE_PROMPT},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert resp.json()["manager_prompt"] == COMMAND_LIKE_PROMPT


def test_update_exercise_http_command_like_prompt_saves(client: TestClient) -> None:
    """PUT /exercises/{id} with a behavioural-guidance manager_prompt is accepted (no screening)."""
    token = _manager_token(client)
    create_resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Exercise"},
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = create_resp.json()["id"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={"manager_prompt": COMMAND_LIKE_PROMPT},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["manager_prompt"] == COMMAND_LIKE_PROMPT


async def test_mentor_tool_saves_command_like_prompt_without_screening() -> None:
    """The mentor create_exercise tool persists a behavioural-guidance manager_prompt
    without making any screening LLM call."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMToolNoScreen(
        tool_name="create_exercise",
        tool_input={
            "kind": "ta_office_hours",
            "title": "Guided",
            "manager_prompt": COMMAND_LIKE_PROMPT,
            "ta_topics": TA_TOPICS,
        },
    )
    service, ws = _make_mentor_standalone_service(llm, exercise_repo)
    conv_id = "mentor-standalone-noscreen"
    service._conns.register(conv_id, ws)

    await service.on_join(
        conv_id=conv_id,
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await service.on_chat_message(conv_id=conv_id, content="make me an exercise", user=UserRef(id=42, username="42"))

    assert llm.tool_result is not None
    assert "error" not in llm.tool_result.lower()
    assert len(exercise_repo.created) == 1
    assert exercise_repo.created[0]["manager_prompt"] == COMMAND_LIKE_PROMPT
