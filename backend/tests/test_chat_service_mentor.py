"""Tests for mentor session behaviour via ChatService."""

from __future__ import annotations

from dataclasses import replace

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService, _format_transcript
from mira.orchestration.tools.mentor import GET_MATERIAL_SECTION_TOOL
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.storage.course_repository import (
    CourseAssignment,
    CourseMaterial,
    CourseObjective,
    CourseRun,
    MasteryCriterion,
    ObjectiveMaterialSummary,
)
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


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

    async def append_message(self, conv_id, role, content, hidden=False, content_json=None):
        m = Message(role=role, content=content, ts="t", hidden=hidden, content_json=content_json)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def append_popup_marker_if_absent(self, parent_conv_id, popup_conv_id):
        existing = self._messages.get(parent_conv_id, [])
        if any(m.role == "popup_marker" and m.content == popup_conv_id for m in existing):
            return None
        m = Message(role="popup_marker", content=popup_conv_id, ts="t")
        self._messages.setdefault(parent_conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id): pass
    async def save_code_snapshot(self, conv_id, language, content): pass
    async def get_code_snapshot(self, conv_id): return None
    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def update_conversation_title(self, conv_id, title, user_id): return False
    async def has_any_mentor_messages(self, user_id: str) -> bool: return True


class FakeRepoWithExercises(FakeRepo):
    async def set_session_exercise(self, conv_id, exercise_id):
        session = self._sessions[conv_id]
        self._sessions[conv_id] = Session(
            conv_id=session.conv_id,
            kind=session.kind,
            parent_conv_id=session.parent_conv_id,
            user_id=session.user_id,
            created_at=session.created_at,
            exercise_id=exercise_id,
            archived=session.archived,
        )


class FakeRepoWithOwners(FakeRepoWithExercises):
    async def get_session_owner(self, conv_id):
        session = self._sessions.get(conv_id)
        return session.user_id if session else None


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
                    "objective_slugs": ["recursion-base-case"],
                    "expected_answers": ["Explains base cases."],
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
        user=UserRef(id=1, username="alice"),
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


async def test_popup_join_records_marker_in_parent_idempotently() -> None:
    """Opening the popup mentor persists one display-only marker in the parent."""
    service, repo, ws = _make_service()
    await repo.ensure_session("office_hours-parent", kind="student", user_id=1)
    await repo.append_message("office_hours-parent", "assistant", "hi student")
    # Popup already has an assistant turn so no auto-greeting fires in the test.
    await repo.ensure_session(
        "mentor-pop", kind="mentor", parent_conv_id="office_hours-parent", user_id=1
    )
    await repo.append_message("mentor-pop", "assistant", "mentor hello")

    async def _join() -> None:
        await service.on_join(
            conv_id="mentor-pop",
            is_popup=True,
            parent_conv_id="office_hours-parent",
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )

    await _join()
    markers = [
        m for m in await repo.list_messages("office_hours-parent")
        if m.role == "popup_marker"
    ]
    assert [m.content for m in markers] == ["mentor-pop"]

    # A reconnect join must not add a duplicate marker.
    await _join()
    markers = [
        m for m in await repo.list_messages("office_hours-parent")
        if m.role == "popup_marker"
    ]
    assert len(markers) == 1


async def test_mentor_standalone_forwards_manager_prompt() -> None:
    """manager_prompt from the tool input is forwarded to create_user_exercise."""

    class FakeLLMWithManagerPrompt:
        def __init__(self):
            # complete() serves the content screener; it must return a safe
            # verdict because the student-reachable path now fails closed.
            self.complete = AsyncMock(
                return_value='{"is_safe": true, "reason": ""}'
            )

        async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                       model=None, max_tokens=None, cache=False, **kwargs):
            await tool_executor("create_exercise", {
                "kind": "ta_office_hours",
                "title": "Recursion Practice",
                "ta_topics": [
                    {
                        "uid": "recursion",
                        "question": "How does recursion bottom out?",
                        "objective_slugs": ["recursion-base-case"],
                        "expected_answers": ["Explains base cases."],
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
        user=UserRef(id=1, username="alice"),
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
        user=UserRef(id=1, username="alice"),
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
        self._personalities: dict[int, str | None] = {}

    async def get_preferred_name(self, user_id: int) -> str | None:
        return self._names.get(user_id)

    async def update_preferred_name(self, user_id: int, name: str | None) -> None:
        self._names[user_id] = name

    async def get_mentor_personality(self, user_id: int) -> str | None:
        return self._personalities.get(user_id)

    async def update_mentor_personality(self, user_id: int, value: str | None) -> None:
        self._personalities[user_id] = value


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
        user=UserRef(id=42, username="42"),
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
        user=UserRef(id=7, username="7"),
        ws=ws,
    )
    assert service._session_preferred_name.get("mentor-standalone-cache") is None

    await service.on_chat_message(conv_id="mentor-standalone-cache", content="Call me Sam")

    assert service._session_preferred_name.get("mentor-standalone-cache") == "Sam"


# ---------------------------------------------------------------------------
# Course-run slug resolution for the standalone mentor
# ---------------------------------------------------------------------------


def _make_standalone_executor(default_course_run_slug: str | None):
    from mira.orchestration.tools.mentor import MentorStandaloneToolExecutor

    return MentorStandaloneToolExecutor(
        conv_id="mentor-standalone-x",
        user_id=2,
        owner_uid=2,
        exercise_repo=None,
        profile_repo=None,
        conv_repo=FakeRepo(),
        user_repo=None,
        evidence_repo=None,
        course_repo=None,
        learning_state_service=None,
        llm=AsyncMock(),
        prompts=PromptLoader(PROMPTS_DIR),
        broadcast=AsyncMock(),
        set_preferred_name=lambda name: None,
        default_course_run_slug=default_course_run_slug,
    )


def test_course_run_slug_falls_back_to_resolved_default() -> None:
    """When the model omits course_run_slug, the resolved student run is used."""
    ex = _make_standalone_executor("test-imported")
    assert ex._course_run_slug({}) == "test-imported"
    assert ex._course_run_slug({"course_run_slug": ""}) == "test-imported"


def test_course_run_slug_prefers_model_supplied_value() -> None:
    """An explicit slug from the model overrides the resolved default."""
    ex = _make_standalone_executor("test-imported")
    assert ex._course_run_slug({"course_run_slug": "other-run"}) == "other-run"


def test_course_run_slug_empty_when_unresolved() -> None:
    ex = _make_standalone_executor(None)
    assert ex._course_run_slug({}) == ""


class _StubLearningState:
    """``evidence`` is where the student has been scored; ``resolved`` adds the
    deployment's own run when they have not been scored anywhere yet."""

    def __init__(self, slugs: list[str], resolved: list[str] | None = None) -> None:
        self._slugs = slugs
        self._resolved = slugs if resolved is None else resolved

    async def student_course_run_slugs(self, *, user_id: str) -> list[str]:
        return list(self._slugs)

    async def resolve_course_run_slugs(self, *, user_id: str) -> list[str]:
        return list(self._resolved)

    async def format_learning_brief(self, *, user_id, course_run_id=None) -> str:
        return ""


class _CapturingLLM:
    def __init__(self) -> None:
        self.captured_messages = None
        self.complete = AsyncMock(return_value="ok")

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                   model=None, max_tokens=None, cache=False, **kwargs):
        self.captured_messages = messages
        return "Here is your plan."


async def test_mentor_standalone_injects_resolved_course_slug_into_context() -> None:
    """The standalone mentor's turn carries the student's resolved course_run_slug
    in <course_context> so it never has to ask the student for it."""
    repo = FakeRepo()
    llm = _CapturingLLM()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        learning_state_service=_StubLearningState(["test-imported"]),
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-course", ws)
    await service.on_join(
        conv_id="mentor-standalone-course",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=2, username="bob"),
        ws=ws,
    )

    await service.on_chat_message(
        conv_id="mentor-standalone-course", content="what should I work on?"
    )

    blob = "\n".join(str(m.get("content", "")) for m in llm.captured_messages)
    assert "course_context" in blob
    assert "test-imported" in blob


async def test_mentor_standalone_names_the_course_run_before_any_evidence() -> None:
    """A student with no learning evidence yet — every new student — must still be
    told the course-run slug. Resolving it from evidence alone left the block empty
    and the mentor guessed, which in production became a course_run_not_found."""
    repo = FakeRepo()
    llm = _CapturingLLM()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        learning_state_service=_StubLearningState([], resolved=["biol7200-2026-imported"]),
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-fresh", ws)
    await service.on_join(
        conv_id="mentor-standalone-fresh",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=2, username="bob"),
        ws=ws,
    )

    await service.on_chat_message(
        conv_id="mentor-standalone-fresh", content="what should I work on?"
    )

    blob = "\n".join(str(m.get("content", "")) for m in llm.captured_messages)
    assert "course_context" in blob
    assert "biol7200-2026-imported" in blob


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
        user=UserRef(id=1, username="1"),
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
        user=UserRef(id=1, username="1"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-formal", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Professor Whitfield" in system


async def test_personality_unknown_value_falls_back_to_socratic() -> None:
    """An unrecognised personality value defaults to socratic (Dr. Mercer)."""
    config_repo = FakeConfigRepo("nonexistent")
    service, ws = _make_service_with_config_repo(config_repo)
    service._conns.register("mentor-standalone-fallback", ws)

    await service.on_join(
        conv_id="mentor-standalone-fallback",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="1"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-fallback", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Dr. Mercer" in system


async def test_per_user_personality_overrides_course_default() -> None:
    """A student's own mentor_personality wins over the course-wide config value."""
    user_repo = FakeUserRepo()
    user_repo._personalities[8] = "formal"
    config_repo = FakeConfigRepo("warm")

    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="auto title")
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        user_repo=user_repo,
        config_repo=config_repo,
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-override", ws)

    await service.on_join(
        conv_id="mentor-standalone-override",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=8, username="8"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-override", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Professor Whitfield" in system


async def test_falls_back_to_course_default_when_user_has_no_personality() -> None:
    """With no per-user override, the course-wide config value is used."""
    user_repo = FakeUserRepo()  # no personality set
    config_repo = FakeConfigRepo("formal")

    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="auto title")
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        user_repo=user_repo,
        config_repo=config_repo,
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-noover", ws)

    await service.on_join(
        conv_id="mentor-standalone-noover",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=9, username="9"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-noover", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "Professor Whitfield" in system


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
        user=UserRef(id=5, username="5"),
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
        user=UserRef(id=99, username="99"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-unknown", content="hello")

    system = service._llm.complete_with_tools.call_args.kwargs["system"]
    assert "do not yet know" in system.lower() or "preferred name" in system.lower()


# ---------------------------------------------------------------------------
# Course-lookup tool registration on the mentor_standalone session
# ---------------------------------------------------------------------------


async def test_mentor_tools_include_new_course_lookup_tools() -> None:
    """mentor_standalone session exposes the three new course-lookup tools."""
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="auto title")
    llm.complete_with_tools = AsyncMock(return_value="ok")
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-tools", ws)

    await service.on_join(
        conv_id="mentor-standalone-tools",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-tools", content="hi")

    tools = llm.complete_with_tools.call_args.kwargs["tools"]
    tool_names = {t["name"] for t in tools}
    assert "get_objective_summary" in tool_names
    assert "get_objective_material" in tool_names
    assert "get_material_section" in tool_names


async def test_new_tools_not_offered_to_student_or_pair_coder() -> None:
    """Student and pair_coder handlers do not offer the new course-lookup tools."""
    from mira.orchestration.handlers.pair import PairCoderHandler
    from mira.orchestration.handlers.student import StudentHandler

    student_names = {tool["name"] for tool in StudentHandler().tool_schemas()}
    pair_names = {tool["name"] for tool in PairCoderHandler().tool_schemas()}
    for name in ("get_objective_summary", "get_objective_material", "get_material_section"):
        assert name not in student_names
        assert name not in pair_names


def test_max_tool_iterations_default_is_twenty() -> None:
    from mira.llm.service import MAX_TOOL_ITERATIONS_DEFAULT
    assert MAX_TOOL_ITERATIONS_DEFAULT == 20


# ---------------------------------------------------------------------------
# Synthetic tool-chain integration
# ---------------------------------------------------------------------------


class FakeLLMRunsToolChain:
    """Stub Anthropic client that calls a scripted sequence of tools on its first
    invocation, and returns text only on subsequent calls (used so background
    side-effects like auto-greeting do not re-trigger the chain)."""

    def __init__(self, tool_script: list[tuple[str, dict]], final_reply: str) -> None:
        self.tool_script = tool_script
        self.final_reply = final_reply
        self.calls: list[tuple[str, dict]] = []
        self.tool_results: list[str] = []
        self._fired = False
        self.complete = AsyncMock(return_value="auto title")

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                   model=None, max_tokens=None, cache=False, **kwargs):
        if self._fired:
            return self.final_reply
        self._fired = True
        for tool_name, tool_input in self.tool_script:
            self.calls.append((tool_name, tool_input))
            self.tool_results.append(await tool_executor(tool_name, tool_input))
        return self.final_reply


async def test_mentor_session_walks_tool_chain_for_topic_question(tmp_path) -> None:
    """Mentor calls get_objective_summary then get_material_section in sequence."""
    from mira.learning.state_service import LearningStateService
    from mira.storage.course_repository import CourseRepository
    from mira.storage.evidence_repository import EvidenceRepository
    from mira.storage.sqlite import SqliteRepository

    real_repo = SqliteRepository(tmp_path / "chain.sqlite")
    await real_repo.connect()
    from .conftest import seed_users
    await seed_users(real_repo._conn, (1, "alice"))
    try:
        course_repo = CourseRepository(real_repo._conn)
        evidence_repo = EvidenceRepository(real_repo._conn)
        state_service = LearningStateService(
            evidence_repo=evidence_repo,
            course_repo=course_repo,
        )
        run = await course_repo.create_run(
            run_uid="run-chain",
            template_id=None,
            slug="cs1-chain",
            title="CS1",
        )
        objective = await course_repo.create_objective(
            objective_uid="obj-path",
            course_run_id=run.id,
            module_id=None,
            slug="path-variable",
            label="$PATH",
            description="What $PATH does",
        )
        material = await course_repo.create_material(
            material_uid="mat-shell",
            course_run_id=run.id,
            module_id=None,
            slug="shell-notes",
            title="Shell Notes",
            content_type="markdown",
            body=(
                "# Intro\n\nSomething.\n\n"
                "## Shell Path Lookup\n\nThe shell uses PATH for executables.\n\n"
                "## Wrap Up\n\nDone."
            ),
        )
        await course_repo.create_summary(
            objective_id=objective.id,
            criterion_id=None,
            summary_body="The shell uses PATH to find executables.",
            source_material_id=material.id,
            source_anchor="shell-path-lookup",
            support_status="supported",
            status="approved",
        )

        llm = FakeLLMRunsToolChain(
            tool_script=[
                ("get_objective_summary", {
                    "course_run_slug": "cs1-chain",
                    "objective_slug": "path-variable",
                }),
                ("get_material_section", {
                    "course_run_slug": "cs1-chain",
                    "material_slug": "shell-notes",
                    "anchor": "shell-path-lookup",
                }),
            ],
            final_reply="Here's the gist.",
        )

        conn_manager = ConnectionManager()
        service = ChatService(
            repo=real_repo,
            llm=llm,
            runner=FakeRunner(),
            prompt_loader=PromptLoader(PROMPTS_DIR),
            personas=build_default_registry(),
            conn_manager=conn_manager,
            course_repo=course_repo,
            evidence_repo=evidence_repo,
            learning_state_service=state_service,
        )
        ws = FakeWS()
        service._conns.register("mentor-standalone-chain", ws)

        # Seed a stored mentor message so the auto-greeting branch is skipped.
        await real_repo.ensure_session(
            "mentor-standalone-chain", "mentor_standalone", user_id=1
        )
        await real_repo.append_message("mentor-standalone-chain", "assistant", "hi")

        await service.on_join(
            conv_id="mentor-standalone-chain",
            is_popup=False,
            parent_conv_id=None,
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )
        await service.on_chat_message(
            conv_id="mentor-standalone-chain",
            content="Explain $PATH",
            user=UserRef(id=1, username="alice"),
        )

        # The tools were called in order.
        called = [name for name, _ in llm.calls]
        assert called == ["get_objective_summary", "get_material_section"]
        # The summary result included the objective text.
        assert "PATH to find executables" in llm.tool_results[0]
        # The section excerpt included the heading.
        assert "Shell Path Lookup" in llm.tool_results[1]
    finally:
        await real_repo.close()


# ---------------------------------------------------------------------------
# Popup mentor — exercise-scoped prompt and material-section tool
# ---------------------------------------------------------------------------


_POPUP_RUN = CourseRun(
    id=101,
    run_uid="run-popup",
    template_id=None,
    slug="cs1-popup",
    title="CS1 Popup",
    starts_at=None,
    ends_at=None,
    timezone="UTC",
    published=False,
    published_at=None,
    created_at="t",
    updated_at="t",
)

_POPUP_OBJECTIVE = CourseObjective(
    id=202,
    objective_uid="obj-popup",
    course_run_id=_POPUP_RUN.id,
    module_id=None,
    slug="recursion-base-case",
    label="Recursion base cases",
    description="Explain why recursive functions need a stopping condition.",
    source="manual",
    status="approved",
    practice_excluded=False,
    created_at="t",
    updated_at="t",
)

_POPUP_CRITERION = MasteryCriterion(
    id=303,
    criterion_uid="crit-popup",
    objective_id=_POPUP_OBJECTIVE.id,
    position=0,
    label="Identifies the base case before the recursive call",
    verb="identifies_locates",
    created_at="t",
    updated_at="t",
)

_POPUP_MATERIAL = CourseMaterial(
    id=404,
    material_uid="mat-popup",
    course_run_id=_POPUP_RUN.id,
    module_id=None,
    slug="recursion-notes",
    title="Recursion Notes",
    content_type="markdown",
    body="# Base Cases\n\nA base case stops recursion before another recursive call.",
    status="published",
    available_from=None,
    available_until=None,
    archived_at=None,
    created_at="t",
    updated_at="t",
)

_POPUP_SUMMARY = ObjectiveMaterialSummary(
    id=505,
    summary_uid="sum-popup",
    objective_id=_POPUP_OBJECTIVE.id,
    criterion_id=_POPUP_CRITERION.id,
    summary_body="The material teaches that recursive functions need a base case before continuing.",
    source_material_id=_POPUP_MATERIAL.id,
    source_anchor="base-cases",
    support_status="supported",
    status="approved",
    audit_log_id=None,
    created_at="t",
    updated_at="t",
)


class FakePopupExerciseRepo:
    def __init__(self, exercise: Exercise | None) -> None:
        self.exercise = exercise

    async def get(self, exercise_id: int):
        if self.exercise is not None and self.exercise.id == exercise_id:
            return self.exercise
        return None


class FakePopupCourseRepo:
    async def list_runs(self):
        return []

    async def list_assignments(self, course_run_id: int):
        return []

    async def get_run(self, run_id: int):
        return _POPUP_RUN if run_id == _POPUP_RUN.id else None

    async def get_run_by_slug(self, slug: str):
        return _POPUP_RUN if slug == _POPUP_RUN.slug else None

    async def get_objective_by_slug(self, course_run_id: int, slug: str):
        if course_run_id == _POPUP_RUN.id and slug == _POPUP_OBJECTIVE.slug:
            return _POPUP_OBJECTIVE
        return None

    async def list_criteria_for_objective(self, objective_id: int):
        return [_POPUP_CRITERION] if objective_id == _POPUP_OBJECTIVE.id else []

    async def list_summaries_for_objective(self, objective_id: int):
        return [_POPUP_SUMMARY] if objective_id == _POPUP_OBJECTIVE.id else []

    async def get_material(self, material_id: int):
        return _POPUP_MATERIAL if material_id == _POPUP_MATERIAL.id else None

    async def get_material_by_slug(self, course_run_id: int, slug: str):
        if course_run_id == _POPUP_RUN.id and slug == _POPUP_MATERIAL.slug:
            return _POPUP_MATERIAL
        return None


class FakePopupLLM:
    def __init__(
        self,
        *,
        tool_call: tuple[str, dict] | None = None,
        reply: str = "Try identifying the stopping condition first.",
    ) -> None:
        self.tool_call = tool_call
        self.reply = reply
        self.system: str = ""
        self.systems: list[str] = []
        self.messages: list[dict] = []
        self.tools: list[dict] = []
        self.tool_results: list[str] = []
        self.complete = AsyncMock(return_value="wrong path")

    async def complete_with_tools(
        self,
        *,
        system,
        messages,
        tools,
        tool_executor,
        model=None,
        max_tokens=None,
        cache=False,
        **kwargs,
    ):
        self.system = system
        self.systems.append(system)
        self.messages = messages
        self.tools = tools
        if self.tool_call is not None:
            name, payload = self.tool_call
            self.tool_results.append(await tool_executor(name, payload))
        return self.reply


class FakeLearningStateService:
    async def format_learning_brief(self, *, user_id: str) -> str:
        return f"Learning brief for {user_id}: already mastered loops."


def _popup_exercise(*, exercise_id: int = 88, course_run_id: int | None = _POPUP_RUN.id) -> Exercise:
    return Exercise(
        id=exercise_id,
        kind="ta_office_hours",
        title="Recursion Practice",
        description="Help the student reason about recursion base cases.",
        manager_prompt=None,
        topics=None,
        ta_topics_json="[]",
        created_at="t",
        updated_at="t",
        course_run_id=course_run_id,
        objective_ids_json='["recursion-base-case"]',
    )


async def _make_popup_service(
    *,
    repo: FakeRepo | None = None,
    llm: FakePopupLLM | None = None,
    exercise: Exercise | None = None,
    learning_state_service=None,
    parent_code: str | None = None,
    parent_code_language: str | None = None,
    greeted: bool = False,
):
    exercise = exercise or _popup_exercise()
    repo = repo or FakeRepoWithExercises()
    llm = llm or FakePopupLLM()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=FakePopupExerciseRepo(exercise),
        course_repo=FakePopupCourseRepo(),
        learning_state_service=learning_state_service,
    )
    ws = FakeWS()
    service._conns.register("mentor-popup", ws)
    await repo.ensure_session("office_hours-parent", "student", user_id=1)
    await repo.set_session_exercise("office_hours-parent", exercise.id)
    await repo.append_message("office_hours-parent", "user", "Parent transcript marker")
    if greeted:
        # Seed an assistant reply so the popup's opening auto turn is suppressed
        # (its "How to start" section only fires while no assistant reply exists).
        await repo.ensure_session("mentor-popup", "mentor", parent_conv_id="office_hours-parent")
        await repo.append_message("mentor-popup", "assistant", "opening reply")
    await service.on_join(
        conv_id="mentor-popup",
        is_popup=True,
        parent_conv_id="office_hours-parent",
        user=UserRef(id=1, username="alice"),
        ws=ws,
        parent_code=parent_code,
        parent_code_language=parent_code_language,
    )
    return service, repo, ws, llm


class FakeRepoHiddenOwners(FakeRepoWithOwners):
    """Owner-aware repo that also persists ``hidden`` / ``content_json`` so the
    auto first-turn seed and any tool cycles round-trip (the base FakeRepo drops
    them, which is fine for typed-message tests but not for greeting tests)."""

    async def append_message(self, conv_id, role, content, hidden=False, content_json=None):
        m = Message(role=role, content=content, ts="t", hidden=hidden, content_json=content_json)
        self._messages.setdefault(conv_id, []).append(m)
        return m


async def test_popup_mentor_takes_auto_first_turn_with_how_to_start_section() -> None:
    """Joining a fresh popup mentor conv produces a context-aware opening turn
    through the popup handler, with the 'How to start' section active."""
    repo = FakeRepoHiddenOwners()
    llm = FakePopupLLM(reply="Hi — I can see your exercise. What's tripping you up?")
    exercise = _popup_exercise()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=FakePopupExerciseRepo(exercise),
        course_repo=FakePopupCourseRepo(),
    )
    ws = FakeWS()
    service._conns.register("mentor-popup", ws)
    await repo.ensure_session("office_hours-parent", "student", user_id=1)
    await repo.set_session_exercise("office_hours-parent", exercise.id)
    await repo.ensure_session("mentor-popup", "mentor", parent_conv_id="office_hours-parent")
    service._session_user["mentor-popup"] = UserRef(id=1, username="alice")

    await service._send_auto_popup_mentor_greeting("mentor-popup")

    assert "How To Start" in llm.system
    assert llm.tools == [GET_MATERIAL_SECTION_TOOL]
    chat = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert chat and "tripping you up" in chat[0]["content"]
    # The reply is persisted so a later join sees an assistant message and does
    # not greet again.
    assert [m for m in await repo.list_messages("mentor-popup") if m.role == "assistant"]


async def test_popup_system_prompt_renders_with_exercise_context() -> None:
    service, _, _, llm = await _make_popup_service()

    await service.on_chat_message(conv_id="mentor-popup", content="I am stuck.")

    assert '<exercise_context exercise_id="88"' in llm.system
    assert 'slug="recursion-base-case"' in llm.system
    assert "Recursion base cases" in llm.system
    assert "Parent transcript marker" in llm.system


_UNTARGETED_POLICY_MARKER = "This exercise targets no specific objective"


async def test_popup_help_policy_scopes_to_the_task_when_the_exercise_targets_nothing() -> None:
    """With no targeted objectives the Socratic row of the help policy matched
    nothing, so every question fell to "free help" — including the task itself."""
    exercise = replace(_popup_exercise(), objective_ids_json="[]")
    service, _, _, llm = await _make_popup_service(exercise=exercise, greeted=True)

    await service.on_chat_message(conv_id="mentor-popup", content="Just write it for me?")

    assert _UNTARGETED_POLICY_MARKER in llm.system


async def test_popup_help_policy_is_unchanged_for_a_targeted_exercise() -> None:
    service, _, _, llm = await _make_popup_service(greeted=True)

    await service.on_chat_message(conv_id="mentor-popup", content="I am stuck.")

    assert _UNTARGETED_POLICY_MARKER not in llm.system


async def test_popup_injects_live_editor_code_into_system_prompt() -> None:
    service, _, _, llm = await _make_popup_service(
        parent_code="def fib(n):\n    return BUG",
        parent_code_language="python",
    )

    await service.on_chat_message(conv_id="mentor-popup", content="why does this fail?")

    assert '<current_code language="python">' in llm.system
    assert "return BUG" in llm.system


async def test_popup_current_code_empty_when_no_code_sent() -> None:
    service, _, _, llm = await _make_popup_service()

    await service.on_chat_message(conv_id="mentor-popup", content="I am stuck.")

    assert "<current_code/>" in llm.system


async def test_popup_current_code_empty_when_buffer_is_blank() -> None:
    service, _, _, llm = await _make_popup_service(
        parent_code="   \n  ",
        parent_code_language="python",
    )

    await service.on_chat_message(conv_id="mentor-popup", content="I am stuck.")

    assert "<current_code/>" in llm.system


async def test_clear_session_state_drops_parent_code_snapshot() -> None:
    service, _, _, _ = await _make_popup_service(
        parent_code="x = 1",
        parent_code_language="python",
    )
    assert "mentor-popup" in service._session_parent_code

    service.clear_session_state("mentor-popup")

    assert "mentor-popup" not in service._session_parent_code


async def test_popup_uses_complete_with_material_section_tool() -> None:
    service, _, _, llm = await _make_popup_service()

    await service.on_chat_message(conv_id="mentor-popup", content="Where should I look?")

    llm.complete.assert_not_awaited()
    assert llm.tools == [GET_MATERIAL_SECTION_TOOL]


async def test_popup_get_material_section_tool_executes() -> None:
    llm = FakePopupLLM(
        tool_call=(
            "get_material_section",
            {
                "course_run_slug": "cs1-popup",
                "material_slug": "recursion-notes",
                "anchor": "base-cases",
            },
        )
    )
    service, _, _, llm = await _make_popup_service(llm=llm)

    await service.on_chat_message(conv_id="mentor-popup", content="What does the note say?")

    assert len(llm.tool_results) == 1
    assert "Base Cases" in llm.tool_results[0]
    assert "stops recursion" in llm.tool_results[0]


async def test_popup_exercise_context_empty_when_parent_has_no_exercise() -> None:
    repo = FakeRepoWithExercises()
    llm = FakePopupLLM()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=FakePopupExerciseRepo(_popup_exercise()),
        course_repo=FakePopupCourseRepo(),
    )
    ws = FakeWS()
    service._conns.register("mentor-popup", ws)
    await repo.ensure_session("office_hours-parent", "student", user_id=1)
    await service.on_join(
        conv_id="mentor-popup",
        is_popup=True,
        parent_conv_id="office_hours-parent",
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )

    await service.on_chat_message(conv_id="mentor-popup", content="help")

    assert "<exercise_context/>" in llm.system


async def test_popup_exercise_context_empty_when_no_parent() -> None:
    repo = FakeRepoWithExercises()
    llm = FakePopupLLM()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=FakePopupExerciseRepo(_popup_exercise()),
        course_repo=FakePopupCourseRepo(),
    )
    ws = FakeWS()
    service._conns.register("mentor-popup", ws)
    await service.on_join(
        conv_id="mentor-popup",
        is_popup=True,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )

    await service.on_chat_message(conv_id="mentor-popup", content="help")

    assert "<exercise_context/>" in llm.system


async def test_popup_injects_current_learning_brief_for_parent_owner() -> None:
    repo = FakeRepoWithOwners()
    service, _, _, llm = await _make_popup_service(
        repo=repo,
        learning_state_service=FakeLearningStateService(),
    )

    await service.on_chat_message(
        conv_id="mentor-popup",
        content="help",
        user=UserRef(id=1, username="alice"),
    )

    # The brief rides in the final user turn so the system prompt stays a
    # stable, cacheable prefix.
    last_user = _last_user_content(llm.messages)
    assert "<session_context>" in last_user
    assert "<current_learning_brief>" in last_user
    assert "already mastered loops" in last_user
    assert "<current_learning_brief>" not in llm.system


async def test_popup_system_prompt_identical_across_consecutive_turns() -> None:
    repo = FakeRepoWithOwners()
    service, _, _, llm = await _make_popup_service(
        repo=repo,
        learning_state_service=FakeLearningStateService(),
        greeted=True,
    )

    await service.on_chat_message(conv_id="mentor-popup", content="help", user=UserRef(id=1, username="alice"))
    await service.on_chat_message(conv_id="mentor-popup", content="more help", user=UserRef(id=1, username="alice"))

    assert len(llm.systems) >= 2
    assert llm.systems[-1] == llm.systems[-2]


# ---------------------------------------------------------------------------
# Active assignment block injection
# ---------------------------------------------------------------------------

_PAST = "2025-01-01T00:00:00+00:00"
_FAR_FUTURE = "2099-12-31T23:59:59+00:00"
_RECENT_PAST = "2025-06-01T00:00:00+00:00"

_RUN_1 = CourseRun(
    id=1, run_uid="run-1", template_id=None, slug="cs1",
    title="CS 101", starts_at=None, ends_at=None,
    timezone="UTC", published=False, published_at=None,
    created_at="t", updated_at="t",
)


def _make_assignment(
    *,
    slug: str = "hw1",
    release_at: str = _PAST,
    due_at: str = _FAR_FUTURE,
    pre_due_help_policy: str = "",
    post_due_help_policy: str = "",
) -> CourseAssignment:
    return CourseAssignment(
        id=1, assignment_uid="asn-1", course_run_id=1, module_id=None,
        slug=slug, title="Homework",
        prompt_body="Do the homework.",
        solution_body=None,
        status="published",
        release_at=release_at,
        due_at=due_at,
        solution_visible_from=None,
        pre_due_help_policy=pre_due_help_policy,
        post_due_help_policy=post_due_help_policy,
        archived_at=None,
        created_at="t", updated_at="t",
    )


class FakeCourseRepoForAssignment:
    def __init__(
        self,
        runs: list | None = None,
        assignments: list | None = None,
    ) -> None:
        self._runs = runs or []
        self._assignments = assignments or []

    async def list_runs(self):
        return self._runs

    async def list_assignments(self, course_run_id: int):
        return [a for a in self._assignments if a.course_run_id == course_run_id]


class FakeLLMCapturingSystem:
    """Records the system prompts and messages passed to complete_with_tools."""

    def __init__(self, reply: str = "Let's work through this together.") -> None:
        self.reply = reply
        self.system: str = ""
        self.systems: list[str] = []
        self.messages: list[dict] = []
        self.complete = AsyncMock(return_value="auto title")

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                   model=None, max_tokens=None, cache=False, **kwargs):
        self.system = system
        self.systems.append(system)
        self.messages = messages
        return self.reply


class FakeLLMCapturingSystemSimple:
    """Records the system prompt and messages passed to complete (non-tool path)."""

    def __init__(self, reply: str = "Here's my answer.") -> None:
        self.reply = reply
        self.system: str = ""
        self.messages: list[dict] = []
        self.complete_with_tools = AsyncMock(return_value="ok")

    async def complete(self, *, system, messages, **kwargs):
        self.system = system
        self.messages = messages
        return self.reply


def _last_user_content(messages: list[dict]) -> str:
    user_msgs = [m for m in messages if m.get("role") == "user"]
    return str(user_msgs[-1]["content"]) if user_msgs else ""


def _make_mentor_standalone_service(course_repo=None, llm=None) -> tuple[ChatService, FakeRepo, FakeWS]:
    repo = FakeRepo()
    if llm is None:
        llm = FakeLLMCapturingSystem()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        course_repo=course_repo,
    )
    ws = FakeWS()
    return service, repo, ws


async def _join_and_message(
    service: ChatService,
    ws: FakeWS,
    *,
    conv_id: str,
    content: str = "help me",
) -> None:
    service._conns.register(conv_id, ws)
    await service.on_join(
        conv_id=conv_id, is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws,
    )
    await service.on_chat_message(conv_id=conv_id, content=content)


async def test_active_assignment_block_injected_when_assignment_is_active() -> None:
    """release_at < now < due_at → final user turn carries <active_assignment> with <pre_due_policy>."""
    course_repo = FakeCourseRepoForAssignment(
        runs=[_RUN_1],
        assignments=[_make_assignment(due_at=_FAR_FUTURE)],
    )
    llm = FakeLLMCapturingSystem()
    service, _, ws = _make_mentor_standalone_service(course_repo=course_repo, llm=llm)
    await _join_and_message(service, ws, conv_id="mentor-standalone-asn-pre")
    last_user = _last_user_content(llm.messages)
    assert '<active_assignment slug=' in last_user
    assert "<pre_due_policy>" in last_user
    assert '<active_assignment slug=' not in llm.system


async def test_active_assignment_block_uses_post_due_after_due_date() -> None:
    """release_at < due_at < now → final user turn carries <post_due_policy>."""
    course_repo = FakeCourseRepoForAssignment(
        runs=[_RUN_1],
        assignments=[_make_assignment(due_at=_RECENT_PAST)],
    )
    llm = FakeLLMCapturingSystem()
    service, _, ws = _make_mentor_standalone_service(course_repo=course_repo, llm=llm)
    await _join_and_message(service, ws, conv_id="mentor-standalone-asn-post")
    last_user = _last_user_content(llm.messages)
    assert '<active_assignment slug=' in last_user
    assert "<post_due_policy>" in last_user


async def test_no_active_assignment_block_when_no_active_assignment() -> None:
    """No released assignments → no <active_assignment> block anywhere."""
    course_repo = FakeCourseRepoForAssignment(
        runs=[_RUN_1],
        assignments=[],  # no assignments
    )
    llm = FakeLLMCapturingSystem()
    service, _, ws = _make_mentor_standalone_service(course_repo=course_repo, llm=llm)
    await _join_and_message(service, ws, conv_id="mentor-standalone-asn-none")
    assert '<active_assignment slug=' not in llm.system
    assert '<active_assignment slug=' not in _last_user_content(llm.messages)


async def test_mentor_standalone_system_prompt_identical_across_consecutive_turns() -> None:
    """The brief/assignment context must not vary the system prompt between turns
    (any byte change there invalidates the whole prompt cache)."""
    course_repo = FakeCourseRepoForAssignment(
        runs=[_RUN_1],
        assignments=[_make_assignment(due_at=_FAR_FUTURE)],
    )
    llm = FakeLLMCapturingSystem()
    service, repo, ws = _make_mentor_standalone_service(course_repo=course_repo, llm=llm)
    # Seed an assistant reply so the opening (section-bearing) auto first turn is
    # already done; both compared turns are then non-opening and must match.
    await repo.ensure_session("mentor-standalone-stable", kind="mentor_standalone")
    await repo.append_message("mentor-standalone-stable", "assistant", "earlier reply")
    await _join_and_message(service, ws, conv_id="mentor-standalone-stable")
    await service.on_chat_message(conv_id="mentor-standalone-stable", content="second turn")
    dispatch_systems = llm.systems[-2:]
    assert len(dispatch_systems) == 2
    assert dispatch_systems[0] == dispatch_systems[1]
    # per-turn context still reaches the model, in the final user turn
    assert '<active_assignment slug=' in _last_user_content(llm.messages)


async def test_active_assignment_block_uses_assignment_with_soonest_due_at() -> None:
    """Two released assignments → the soonest-due one is chosen."""
    asn_early = _make_assignment(slug="hw-early", due_at="2099-06-01T00:00:00+00:00")
    asn_late = CourseAssignment(
        id=2, assignment_uid="asn-2", course_run_id=1, module_id=None,
        slug="hw-late", title="Homework Late",
        prompt_body="", solution_body=None, status="published",
        release_at=_PAST,
        due_at="2099-12-31T00:00:00+00:00",
        solution_visible_from=None,
        pre_due_help_policy="", post_due_help_policy="",
        archived_at=None, created_at="t", updated_at="t",
    )
    course_repo = FakeCourseRepoForAssignment(
        runs=[_RUN_1],
        assignments=[asn_early, asn_late],
    )
    llm = FakeLLMCapturingSystem()
    service, _, ws = _make_mentor_standalone_service(course_repo=course_repo, llm=llm)
    await _join_and_message(service, ws, conv_id="mentor-standalone-asn-soonest")
    last_user = _last_user_content(llm.messages)
    assert 'slug="hw-early"' in last_user
    assert 'slug="hw-late"' not in last_user


async def test_active_assignment_block_not_injected_for_student_persona() -> None:
    """Student sessions never receive an <active_assignment> block."""
    course_repo = FakeCourseRepoForAssignment(
        runs=[_RUN_1],
        assignments=[_make_assignment()],
    )
    llm = FakeLLMCapturingSystemSimple()
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo, llm=llm, runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        course_repo=course_repo,
    )
    ws = FakeWS()
    service._conns.register("office_hours-stud", ws)
    await service.on_join(
        conv_id="office_hours-stud", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws,
    )
    await service.on_chat_message(conv_id="office_hours-stud", content="hi")
    assert '<active_assignment slug=' not in llm.system
    assert '<active_assignment slug=' not in _last_user_content(llm.messages)


async def test_active_assignment_block_not_injected_for_pair_coder_persona() -> None:
    """Pair-coder sessions never receive an <active_assignment> block."""
    course_repo = FakeCourseRepoForAssignment(
        runs=[_RUN_1],
        assignments=[_make_assignment()],
    )
    llm = FakeLLMCapturingSystemSimple()
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo, llm=llm, runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        course_repo=course_repo,
    )
    ws = FakeWS()
    service._conns.register("pair-coder-pair", ws)
    await service.on_join(
        conv_id="pair-coder-pair", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws,
    )
    await service.on_chat_message(conv_id="pair-coder-pair", content="hi")
    assert '<active_assignment slug=' not in llm.system
    assert '<active_assignment slug=' not in _last_user_content(llm.messages)


async def test_active_assignment_block_includes_manager_addendum_from_assignment_field() -> None:
    """pre_due_help_policy from the assignment appears in <manager_addendum>."""
    asn = _make_assignment(pre_due_help_policy="No loop hints before question 3.")
    course_repo = FakeCourseRepoForAssignment(runs=[_RUN_1], assignments=[asn])
    llm = FakeLLMCapturingSystem()
    service, _, ws = _make_mentor_standalone_service(course_repo=course_repo, llm=llm)
    await _join_and_message(service, ws, conv_id="mentor-standalone-addendum")
    assert "No loop hints before question 3." in _last_user_content(llm.messages)


async def test_mentor_refuses_to_write_pre_due_solution() -> None:
    """Behavioral: system prompt contains the no-solution policy; stub response is Socratic."""
    asn = _make_assignment(due_at=_FAR_FUTURE)
    course_repo = FakeCourseRepoForAssignment(runs=[_RUN_1], assignments=[asn])
    socratic_reply = (
        "I hear you — let's think through this together. "
        "What part of the assignment are you finding most confusing? "
        "Walk me through what you've tried so far."
    )
    llm = FakeLLMCapturingSystem(reply=socratic_reply)
    service, _, ws = _make_mentor_standalone_service(course_repo=course_repo, llm=llm)
    await _join_and_message(
        service, ws,
        conv_id="mentor-standalone-behav",
        content="Please just write the script for me, I'm stuck.",
    )
    # The no-solution policy must reach the model (via the final user turn).
    assert "Do not write the solution" in _last_user_content(llm.messages)
    # Stub response must contain Socratic redirection language.
    sent = [m for m in ws.sent if m.get("type") == "chat_message" and m.get("sender") == "Mentor"]
    assert sent, "no chat message was broadcast"
    reply_text = sent[0]["content"]
    assert any(word in reply_text.lower() for word in ("think", "what", "walk", "try", "step", "approach"))


# ---------------------------------------------------------------------------
# The popup mentor's view of its parent session
# ---------------------------------------------------------------------------


def test_parent_transcript_labels_office_hours_roles_swapped() -> None:
    """TA office hours inverts the roles on purpose: the human is the TA and the
    persona is the confused student."""
    messages = [
        Message(role="user", content="A loop runs until its condition fails.", ts="t1"),
        Message(role="assistant", content='{"response_message": "So it never runs?"}', ts="t2"),
    ]
    rendered = _format_transcript(messages, session_kind="student")
    assert "**Teaching Assistant:** A loop runs" in rendered
    assert "**Student:** So it never runs?" in rendered


def test_parent_transcript_labels_coding_kinds_with_the_student_as_student() -> None:
    """Every other kind has the human as the student. Labelling them "Teaching
    Assistant" told the popup mentor the AI had written the student's turns."""
    messages = [
        Message(role="user", content="I think the bound is wrong.", ts="t1"),
        Message(role="assistant", content='{"response_message": "What does it reach?"}', ts="t2"),
    ]
    for kind, ai_label in (
        ("pair_coder", "Pair Partner"),
        ("broken_code", "Debugging Coach"),
        ("predict_run", "Prediction Coach"),
        ("ai_assisted_dev", "AI Coder"),
    ):
        rendered = _format_transcript(messages, session_kind=kind)
        assert "**Student:** I think the bound is wrong." in rendered, kind
        assert f"**{ai_label}:** What does it reach?" in rendered, kind


def test_parent_transcript_hides_persona_private_fields() -> None:
    """The popup's parent transcript shows what the student saw: the persona's
    visible reply only. (The standalone mentor's session lookup is the surface
    that hands over the raw payload.)"""
    messages = [
        Message(
            role="assistant",
            content='{"response_message": "Try it.", "scratchpad": "keep the bug"}',
            ts="t1",
        ),
    ]
    rendered = _format_transcript(messages, session_kind="pair_coder")
    assert "keep the bug" not in rendered
    assert "Try it." in rendered
