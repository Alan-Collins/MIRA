"""Tests for mentor session profile injection via ChatService."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.ws.connection_manager import ConnectionManager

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

    async def get_session_owner(self, conv_id):
        return None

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
    async def has_any_mentor_messages(self, user_id: str) -> bool: return True


class FakeProfileRepo:
    def __init__(self, profiles: dict[tuple[str, str], str] | None = None) -> None:
        self._profiles: dict[tuple[str, str], str] = profiles or {}

    async def get_profile(self, user_id: str, persona_name: str) -> str | None:
        return self._profiles.get((user_id, persona_name))


class FakeRunner:
    async def run(self, script, language, args=""):
        from mira.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(profile_repo=None) -> tuple[ChatService, FakeRepo, FakeWS]:
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="LLM response")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        profile_repo=profile_repo,
    )
    ws = FakeWS()
    return service, repo, ws


# ---------------------------------------------------------------------------
# Test 4 — Mentor on_join injects unified profile into subsequent chat
# ---------------------------------------------------------------------------


async def test_mentor_on_join_injects_unified_profile_into_system_prompt() -> None:
    """When a unified profile exists, on_chat_message wraps it in <student_profile> tags."""
    profile_text = "CONCEPT MAP\nrecursion: [MASTERED]"
    profile_repo = FakeProfileRepo({("alice", "unified"): profile_text})
    service, repo, ws = _make_service(profile_repo=profile_repo)
    service._conns.register("mentor-abc", ws)

    await service.on_join(
        conv_id="mentor-abc",
        is_popup=True,
        parent_conv_id="office_hours-abc",
        user_id="alice",
        ws=ws,
    )

    await service.on_chat_message(conv_id="mentor-abc", content="hello")

    system = service._llm.complete.call_args.kwargs["system"]
    assert "<student_profile>" in system
    assert "</student_profile>" in system
    assert profile_text in system


# ---------------------------------------------------------------------------
# Test 5 — Mentor on_join does not inject when no profile exists
# ---------------------------------------------------------------------------


async def test_mentor_on_join_no_injection_when_profile_missing() -> None:
    """When no unified profile exists, the system prompt does not contain [CONVERSATION MEMORY]."""
    profile_repo = FakeProfileRepo({})
    service, repo, ws = _make_service(profile_repo=profile_repo)
    service._conns.register("mentor-abc", ws)

    await service.on_join(
        conv_id="mentor-abc",
        is_popup=True,
        parent_conv_id="office_hours-abc",
        user_id="alice",
        ws=ws,
    )

    await service.on_chat_message(conv_id="mentor-abc", content="hello")

    system = service._llm.complete.call_args.kwargs["system"]
    assert "[CONVERSATION MEMORY]" not in system


# ---------------------------------------------------------------------------
# Profile injection — delimited wrapping (Issue 10)
# ---------------------------------------------------------------------------


async def test_system_prompt_wraps_profile_in_delimited_block() -> None:
    """Mentor system prompt wraps the unified profile in <student_profile> tags."""
    profile_text = "recursion: [MASTERED]"
    profile_repo = FakeProfileRepo({("alice", "unified"): profile_text})
    service, repo, ws = _make_service(profile_repo=profile_repo)
    service._conns.register("mentor-wrap", ws)

    await service.on_join(
        conv_id="mentor-wrap",
        is_popup=True,
        parent_conv_id="office_hours-wrap",
        user_id="alice",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-wrap", content="hello")

    system = service._llm.complete.call_args.kwargs["system"]
    assert "<student_profile>" in system
    assert "</student_profile>" in system
    idx_open = system.index("<student_profile>")
    idx_close = system.index("</student_profile>")
    assert profile_text in system[idx_open : idx_close + len("</student_profile>")]


async def test_system_prompt_no_profile_no_block() -> None:
    """When no unified profile exists, the mentor system prompt has no <student_profile> block."""
    profile_repo = FakeProfileRepo({})
    service, repo, ws = _make_service(profile_repo=profile_repo)
    service._conns.register("mentor-noblock", ws)

    await service.on_join(
        conv_id="mentor-noblock",
        is_popup=True,
        parent_conv_id="office_hours-noblock",
        user_id="alice",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-noblock", content="hello")

    system = service._llm.complete.call_args.kwargs["system"]
    assert "<student_profile>" not in system


# ---------------------------------------------------------------------------
# Mentor standalone — exercise creation via tool_use
# ---------------------------------------------------------------------------


class FakeExerciseRepo:
    def __init__(self) -> None:
        self.created: list[dict] = []
        self._next_id = 1

    async def create_user_exercise(self, *, kind, title, description=None, topics=None,
                                    ta_topics_json="[]",
                                    manager_prompt=None, mode=None, focus=None,
                                    starter_code=None, starter_code_language=None,
                                    created_by_user_id, target_user_id, **kwargs):
        from mira.storage.exercise_repository import Exercise
        ex = Exercise(
            id=self._next_id,
            kind=kind,
            title=title,
            description=description,
            manager_prompt=manager_prompt,
            topics=topics,
            ta_topics_json=ta_topics_json,
            is_active=True,
            created_at="t",
            updated_at="t",
            mode=mode,
            focus=focus,
            starter_code=starter_code,
            created_by_user_id=created_by_user_id,
            target_user_id=target_user_id,
        )
        self._next_id += 1
        self.created.append({
            "kind": kind,
            "title": title,
            "id": ex.id,
            "manager_prompt": manager_prompt,
            "ta_topics_json": ta_topics_json,
        })
        return ex


class FakeLLMWithToolCall:
    """LLM fake that invokes the tool_executor then returns a fixed reply."""

    def __init__(self, tool_name: str, tool_input: dict, reply: str = "Exercise created!"):
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.reply = reply
        self.complete = AsyncMock(return_value=reply)

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                   model=None, max_tokens=None, cache=False, **kwargs):
        await tool_executor(self.tool_name, self.tool_input)
        return self.reply


def _make_service_with_exercise_repo(exercise_repo):
    repo = FakeRepo()
    llm = FakeLLMWithToolCall(
        tool_name="create_exercise",
        tool_input={
            "kind": "ta_office_hours",
            "title": "Recursion Practice",
            "ta_topics": [
                {
                    "uid": "recursion",
                    "question": "How does recursion bottom out?",
                    "expected_components": [
                        {"objective_slug": "recursion-base-case", "component": "Explains base cases."}
                    ],
                }
            ],
        },
    )
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
    )
    ws = FakeWS()
    return service, repo, ws, llm


async def test_mentor_standalone_creates_exercise_via_tool() -> None:
    """Mentor standalone calls create_user_exercise and broadcasts ExerciseCreated."""
    exercise_repo = FakeExerciseRepo()
    service, repo, ws, llm = _make_service_with_exercise_repo(exercise_repo)
    service._conns.register("mentor-standalone-abc", ws)

    await service.on_join(
        conv_id="mentor-standalone-abc",
        is_popup=False,
        parent_conv_id=None,
        user_id="alice",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-abc", content="make me an exercise")

    # Exercise was created in the repo
    assert len(exercise_repo.created) == 1
    assert exercise_repo.created[0]["kind"] == "ta_office_hours"
    assert exercise_repo.created[0]["title"] == "Recursion Practice"

    # ExerciseCreated message was broadcast
    exercise_created_msgs = [m for m in ws.sent if m.get("type") == "exercise_created"]
    assert len(exercise_created_msgs) == 1
    assert exercise_created_msgs[0]["title"] == "Recursion Practice"
    assert exercise_created_msgs[0]["kind"] == "ta_office_hours"


async def test_mentor_standalone_forwards_manager_prompt() -> None:
    """manager_prompt from the tool input is forwarded to create_user_exercise."""

    class FakeLLMWithManagerPrompt:
        def __init__(self):
            self.complete = AsyncMock(return_value="done")

        async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                       model=None, max_tokens=None, cache=False, **kwargs):
            await tool_executor("create_exercise", {
                "kind": "ta_office_hours",
                "title": "Recursion Practice",
                "ta_topics": [
                    {
                        "uid": "recursion",
                        "question": "How does recursion bottom out?",
                        "expected_components": [
                            {"objective_slug": "recursion-base-case", "component": "Explains base cases."}
                        ],
                    }
                ],
                "manager_prompt": "Require the student to explain base cases before completing.",
            })
            return "Exercise created!"

    exercise_repo = FakeExerciseRepo()
    repo = FakeRepo()
    llm = FakeLLMWithManagerPrompt()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-mp", ws)

    await service.on_join(
        conv_id="mentor-standalone-mp",
        is_popup=False,
        parent_conv_id=None,
        user_id="alice",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-mp", content="make me an exercise")

    assert len(exercise_repo.created) == 1
    assert exercise_repo.created[0]["manager_prompt"] == "Require the student to explain base cases before completing."


async def test_mentor_standalone_tool_error_returns_gracefully() -> None:
    """When exercise creation fails, the tool_executor returns an error string without raising."""

    class FailingExerciseRepo:
        async def create_user_exercise(self, **kwargs):
            raise RuntimeError("DB error")

    class FakeLLMCapturingToolResult:
        def __init__(self):
            self.tool_result: str | None = None
            self.complete = AsyncMock(return_value="fallback")

        async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                       model=None, max_tokens=None, cache=False, **kwargs):
            self.tool_result = await tool_executor("create_exercise", {"kind": "ta_office_hours", "title": "Fail"})
            return "I couldn't create the exercise due to an error."

    exercise_repo = FailingExerciseRepo()
    repo = FakeRepo()
    llm = FakeLLMCapturingToolResult()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-err", ws)

    await service.on_join(
        conv_id="mentor-standalone-err",
        is_popup=False,
        parent_conv_id=None,
        user_id="alice",
        ws=ws,
    )
    # Should not raise
    await service.on_chat_message(conv_id="mentor-standalone-err", content="make exercise")

    # Error was captured in the tool result
    assert llm.tool_result is not None
    assert "error" in llm.tool_result.lower() or "failed" in llm.tool_result.lower()


# ---------------------------------------------------------------------------
# set_student_name tool
# ---------------------------------------------------------------------------


class FakeUserRepo:
    def __init__(self) -> None:
        self._names: dict[int, str | None] = {}

    async def get_preferred_name(self, user_id: int) -> str | None:
        return self._names.get(user_id)

    async def update_preferred_name(self, user_id: int, name: str | None) -> None:
        self._names[user_id] = name


class FakeLLMCallingSetStudentName:
    def __init__(self, name: str):
        self.name = name
        self.complete = AsyncMock(return_value="Got it!")

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                   model=None, max_tokens=None, cache=False, **kwargs):
        await tool_executor("set_student_name", {"name": self.name})
        return "Got it!"


def _make_service_with_user_repo(user_repo, llm=None):
    repo = FakeRepo()
    if llm is None:
        llm = AsyncMock()
        llm.complete = AsyncMock(return_value="LLM response")
        llm.complete_with_tools = AsyncMock(return_value="LLM response")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        user_repo=user_repo,
    )
    ws = FakeWS()
    return service, repo, ws


async def test_set_student_name_persists_to_user_repo() -> None:
    """set_student_name tool call writes preferred_name to user_repo for the session user."""
    user_repo = FakeUserRepo()
    llm = FakeLLMCallingSetStudentName("Jordan")
    service, repo, ws = _make_service_with_user_repo(user_repo, llm=llm)
    service._conns.register("mentor-standalone-name", ws)

    await service.on_join(
        conv_id="mentor-standalone-name",
        is_popup=False,
        parent_conv_id=None,
        user_id="42",
        numeric_user_id=42,
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-name", content="My name is Jordan")

    assert user_repo._names.get(42) == "Jordan"
    assert service._session_preferred_name.get("mentor-standalone-name") == "Jordan"


async def test_set_student_name_updates_session_cache() -> None:
    """After set_student_name, the in-memory session cache is updated immediately."""
    user_repo = FakeUserRepo()
    llm = FakeLLMCallingSetStudentName("Sam")
    service, repo, ws = _make_service_with_user_repo(user_repo, llm=llm)
    service._conns.register("mentor-standalone-cache", ws)

    await service.on_join(
        conv_id="mentor-standalone-cache",
        is_popup=False,
        parent_conv_id=None,
        user_id="7",
        numeric_user_id=7,
        ws=ws,
    )
    assert service._session_preferred_name.get("mentor-standalone-cache") is None

    await service.on_chat_message(conv_id="mentor-standalone-cache", content="Call me Sam")

    assert service._session_preferred_name.get("mentor-standalone-cache") == "Sam"


# ---------------------------------------------------------------------------
# Personality loading
# ---------------------------------------------------------------------------


class FakeConfigRepo:
    def __init__(self, personality: str = "warm") -> None:
        self._personality = personality

    async def get(self, key: str) -> str | None:
        if key == "mentor_personality":
            return self._personality
        return None


def _make_service_with_config_repo(config_repo) -> tuple[ChatService, FakeWS]:
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="auto title")
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        config_repo=config_repo,
    )
    ws = FakeWS()
    return service, ws


async def test_personality_warm_injects_dr_avery_name() -> None:
    """When mentor_personality=warm, the system prompt contains Dr. Avery."""
    config_repo = FakeConfigRepo("warm")
    service, ws = _make_service_with_config_repo(config_repo)
    service._conns.register("mentor-standalone-warm", ws)

    await service.on_join(
        conv_id="mentor-standalone-warm",
        is_popup=False,
        parent_conv_id=None,
        user_id="1",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-warm", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Dr. Avery" in system


async def test_personality_formal_injects_professor_whitfield_name() -> None:
    """When mentor_personality=formal, the system prompt contains Professor Whitfield."""
    config_repo = FakeConfigRepo("formal")
    service, ws = _make_service_with_config_repo(config_repo)
    service._conns.register("mentor-standalone-formal", ws)

    await service.on_join(
        conv_id="mentor-standalone-formal",
        is_popup=False,
        parent_conv_id=None,
        user_id="1",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-formal", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Professor Whitfield" in system


async def test_personality_unknown_value_falls_back_to_warm() -> None:
    """An unrecognised personality value defaults to warm (Dr. Avery)."""
    config_repo = FakeConfigRepo("nonexistent")
    service, ws = _make_service_with_config_repo(config_repo)
    service._conns.register("mentor-standalone-fallback", ws)

    await service.on_join(
        conv_id="mentor-standalone-fallback",
        is_popup=False,
        parent_conv_id=None,
        user_id="1",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-fallback", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Dr. Avery" in system


async def test_known_preferred_name_injected_into_system_prompt() -> None:
    """When the user has a preferred_name, it appears in the mentor standalone system prompt."""
    user_repo = FakeUserRepo()
    user_repo._names[5] = "Jordan"
    config_repo = FakeConfigRepo("warm")

    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="auto title")
    llm.complete_with_tools = AsyncMock(return_value="Hi Jordan!")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        user_repo=user_repo,
        config_repo=config_repo,
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-named", ws)

    await service.on_join(
        conv_id="mentor-standalone-named",
        is_popup=False,
        parent_conv_id=None,
        user_id="5",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-named", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Jordan" in system


async def test_unknown_preferred_name_prompts_mentor_to_ask() -> None:
    """When preferred_name is None, the prompt tells the mentor to ask for the name."""
    user_repo = FakeUserRepo()  # no names set
    config_repo = FakeConfigRepo("warm")

    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="auto title")
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        user_repo=user_repo,
        config_repo=config_repo,
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-unknown", ws)

    await service.on_join(
        conv_id="mentor-standalone-unknown",
        is_popup=False,
        parent_conv_id=None,
        user_id="99",
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-unknown", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "do not yet know" in system.lower() or "preferred name" in system.lower()
