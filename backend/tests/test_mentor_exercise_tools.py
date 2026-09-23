"""Tests for mentor standalone list_student_exercises and get_exercise_summary tools."""

from __future__ import annotations

import json

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.learning.state_service import LearningStateService
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.sqlite import SqliteRepository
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

    async def append_message(self, conv_id, role, content):
        m = Message(role=role, content=content, ts="t")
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
    async def update_conversation_title(self, conv_id, title, user_id): return False
    async def has_any_mentor_messages(self, user_id: str) -> bool: return True
    async def set_pipeline_status(self, conv_id, status): pass
    async def get_pipeline_status(self, conv_id): return None

    async def get_user_running_pipeline(self, user_id): return False
    async def get_code_snapshot_for_exercise(self, user_id, exercise_id): return None


class FakeRunner:
    async def run(self, script, language, args="", **kwargs):
        from mira.execution.types import RunResult
        # Simulate a real successful execution: echo any printed marker so the
        # before_script smoke test (which prints SETUP_SMOKE_MARKER) sees it.
        from mira.orchestration.tools.mentor import SETUP_SMOKE_MARKER
        stdout = f"{SETUP_SMOKE_MARKER}\n" if SETUP_SMOKE_MARKER in script else ""
        return RunResult(stdout=stdout, stderr="", exit_code=0)


class ReferencePassingRunner(FakeRunner):
    """Hidden tests pass only on a script carrying ``marker`` — the reference."""

    def __init__(self, marker: str) -> None:
        self.marker = marker

    async def run(self, script, language, args="", **kwargs):
        import re

        from mira.execution.types import RunResult
        sentinel = re.search(r"__MIRA_HIDDEN_OK_[0-9a-f]+", script)
        if sentinel and self.marker in script:
            return RunResult(stdout=sentinel.group(0) + "\n", stderr="", exit_code=0)
        if sentinel:
            return RunResult(stdout="", stderr="AssertionError", exit_code=1)
        return await super().run(script, language, args, **kwargs)


class SetupFailingRunner:
    """Runner whose sandbox setup (before_script) always fails."""

    async def run(self, script, language, args="", **kwargs):
        from mira.execution.types import RunResult, SETUP_FAILED_MARKER
        if kwargs.get("before_script"):
            return RunResult(
                stdout="",
                stderr=f"mkdir: cannot create directory\n{SETUP_FAILED_MARKER}\n",
                exit_code=1,
            )
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class FakeProfileRepoWithExercises:
    def __init__(
        self,
        exercises: list[dict] | None = None,
        summaries: dict[tuple[str, int], str] | None = None,
    ) -> None:
        self._exercises = exercises or []
        self._summaries: dict[tuple[str, int], str] = summaries or {}

    async def get_profile(self, user_id: str, persona_name: str) -> str | None:
        return None

    async def list_exercises_with_sessions(self, user_id: str) -> list[dict]:
        return self._exercises

    async def get_full_session_summary_for_exercise(
        self, user_id: str, exercise_id: int
    ) -> str | None:
        return self._summaries.get((user_id, exercise_id))


class FakeLLMCapturingToolResult:
    """LLM fake that calls the tool executor and stores the result."""

    def __init__(self, tool_name: str, tool_input: dict) -> None:
        self.tool_name = tool_name
        self.tool_input = tool_input
        self.tool_result: str | None = None
        self.complete = AsyncMock(return_value="ok")

    async def complete_with_tools(self, *, system, messages, tools, tool_executor,
                                   model=None, max_tokens=None, cache=False, **kwargs) -> str:
        self.tool_result = await tool_executor(self.tool_name, self.tool_input)
        return "ok"


def _make_service(profile_repo, llm, repo=None) -> tuple[ChatService, FakeWS]:
    if repo is None:
        repo = FakeRepo()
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
    return service, ws


# ---------------------------------------------------------------------------
# list_student_exercises
# ---------------------------------------------------------------------------


async def test_list_student_exercises_returns_exercises() -> None:
    """Tool result lists both exercises with their IDs and titles."""
    exercises = [
        {"id": 1, "title": "Recursion Deep Dive", "kind": "ta_office_hours", "description": "Explain recursion", "last_session": "2024-02-01"},
        {"id": 2, "title": "Sorting Algorithms", "kind": "pair_coding", "description": "Implement merge sort", "last_session": "2024-01-15"},
    ]
    profile_repo = FakeProfileRepoWithExercises(exercises=exercises)
    llm = FakeLLMCapturingToolResult("list_student_exercises", {})
    service, ws = _make_service(profile_repo, llm)
    service._conns.register("mentor-standalone-list", ws)

    await service.on_join(
        conv_id="mentor-standalone-list",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-list", content="what exercises have I done?")

    result = llm.tool_result
    assert result is not None
    assert "Recursion Deep Dive" in result
    assert "Sorting Algorithms" in result
    assert "ID 1" in result
    assert "ID 2" in result


async def test_list_student_exercises_empty() -> None:
    """Tool result indicates no history when user has no exercise sessions."""
    profile_repo = FakeProfileRepoWithExercises(exercises=[])
    llm = FakeLLMCapturingToolResult("list_student_exercises", {})
    service, ws = _make_service(profile_repo, llm)
    service._conns.register("mentor-standalone-empty", ws)

    await service.on_join(
        conv_id="mentor-standalone-empty",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-empty", content="what exercises have I done?")

    result = llm.tool_result
    assert result is not None
    assert "history" in result.lower() or "not found" in result.lower()


# ---------------------------------------------------------------------------
# get_exercise_summary
# ---------------------------------------------------------------------------


async def test_get_exercise_summary_returns_summary() -> None:
    """Tool result contains the session summary text for the given exercise."""
    summary_text = "Student demonstrated strong understanding of recursion base cases."
    profile_repo = FakeProfileRepoWithExercises(
        summaries={(1, 3): summary_text}
    )
    llm = FakeLLMCapturingToolResult("get_exercise_summary", {"exercise_id": 3})
    service, ws = _make_service(profile_repo, llm)
    service._conns.register("mentor-standalone-summary", ws)

    await service.on_join(
        conv_id="mentor-standalone-summary",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-summary", content="what happened in exercise 3?")

    assert llm.tool_result == summary_text


async def test_get_exercise_summary_fallback_when_no_summary(tmp_path) -> None:
    """With no summary written yet, say so and name the tools that still answer.

    A bare message count is not a summary, and a mentor holding one has nothing
    it can act on — it tends to tell the student it has no record of the session
    when in fact the transcript and the exercise detail are both available."""
    from mira.storage.sqlite import SqliteRepository

    real_repo = SqliteRepository(tmp_path / "t.sqlite")
    await real_repo.connect()
    from .conftest import seed_users
    await seed_users(real_repo._conn, (1, "alice"), (42, "u42"), (99, "u99"))

    # Insert exercise and session with 4 visible messages
    await real_repo._db.execute(
        "INSERT INTO exercises (kind, title, created_at, updated_at)"
        " VALUES ('ta_office_hours', 'Trees', '2024-01-01', '2024-01-01')"
    )
    async with real_repo._db.execute("SELECT last_insert_rowid()") as cur:
        ex_id = (await cur.fetchone())[0]

    await real_repo._db.execute(
        "INSERT INTO sessions (conv_id, kind, user_id, exercise_id, created_at)"
        " VALUES ('office-fallback', 'student', '99', ?, '2024-01-01')",
        (ex_id,),
    )
    for _ in range(4):
        await real_repo._db.execute(
            "INSERT INTO messages (conv_id, role, content, ts, hidden)"
            " VALUES ('office-fallback', 'user', 'msg', '2024-01-01', 0)"
        )
    await real_repo._db.commit()

    # No summary for this exercise
    profile_repo = FakeProfileRepoWithExercises(summaries={})
    llm = FakeLLMCapturingToolResult("get_exercise_summary", {"exercise_id": ex_id})
    service, ws = _make_service(profile_repo, llm, repo=real_repo)
    service._conns.register("mentor-standalone-fallback2", ws)

    await service.on_join(
        conv_id="mentor-standalone-fallback2",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=99, username="99"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-fallback2", content="tell me about the exercise", user=UserRef(id=99, username="99"))

    result = llm.tool_result
    assert result is not None
    assert "4" in result
    assert "No summary" in result
    assert "get_exercise_session_detail" in result
    assert "get_session_transcript" in result

    await real_repo.close()


# ---------------------------------------------------------------------------
# create_exercise tool — field length validation (Issue 12)
# ---------------------------------------------------------------------------


class FakeExerciseRepo:
    """Tracks whether create_user_exercise was called."""

    def __init__(self) -> None:
        self.created: list[dict] = []

    async def create_user_exercise(self, **kwargs):
        from mira.storage.exercise_repository import Exercise
        self.created.append(kwargs)
        return Exercise(
            id=1, kind=kwargs.get("kind", "ta_office_hours"),
            title=kwargs.get("title", ""), description=None, manager_prompt=None,
            topics=None, created_at="t", updated_at="t",
        )


def _make_service_with_exercise_repo(llm, exercise_repo, runner=None) -> tuple[ChatService, FakeWS]:
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=runner or FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
        profile_repo=FakeProfileRepoWithExercises(),
    )
    ws = FakeWS()
    return service, ws


async def test_create_exercise_tool_validates_limits() -> None:
    """Tool executor returns an error and does not persist when manager_prompt exceeds 4000 chars."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "ta_office_hours",
            "title": "Test Exercise",
            "manager_prompt": "x" * 4001,
        },
    )
    service, ws = _make_service_with_exercise_repo(llm, exercise_repo)
    service._conns.register("mentor-standalone-toolval", ws)

    await service.on_join(
        conv_id="mentor-standalone-toolval",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-toolval", content="make me an exercise", user=UserRef(id=42, username="42"))

    assert llm.tool_result is not None
    assert "error" in llm.tool_result.lower()
    assert len(exercise_repo.created) == 0


async def test_create_exercise_tool_forwards_explicit_criteria_fields() -> None:
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Tuple Follow-up",
            "description": "Practice tuple reasoning.",
            "completion_criteria": "Student completes the tuple utility.",
            "objective_references": [
                {"objective_slug": "tuple-mutability"}
            ],
            "hidden_tests": "assert solve() == 42",
            "reference_solution": "def solve():\n    return 42\n",
        },
    )
    service, ws = _make_service_with_exercise_repo(
        llm, exercise_repo, runner=ReferencePassingRunner("return 42")
    )
    service._conns.register("mentor-standalone-toolcriteria", ws)

    await service.on_join(
        conv_id="mentor-standalone-toolcriteria",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="mentor-standalone-toolcriteria",
        content="make me an exercise",
        user=UserRef(id=42, username="42"),
    )

    assert llm.tool_result.startswith("Exercise created with ID 1.")
    assert "#/exercise/1)" in llm.tool_result
    assert exercise_repo.created[0]["completion_criteria"] == "Student completes the tuple utility."
    assert exercise_repo.created[0]["objective_ids_json"] == '["tuple-mutability"]'
    assert exercise_repo.created[0]["hidden_tests"] == "assert solve() == 42"
    assert exercise_repo.created[0]["reference_solution"] == "def solve():\n    return 42\n"
    # hidden_test_language has been retired from the manager-assistant tool.
    assert "hidden_test_language" not in exercise_repo.created[0]


async def test_create_exercise_tool_forwards_before_script() -> None:
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Setup Drill",
            "description": "Practice with seeded input.",
            "before_script": "mkdir data\necho seed > data/in.txt\n",
        },
    )
    service, ws = _make_service_with_exercise_repo(llm, exercise_repo)
    service._conns.register("mentor-standalone-beforescript", ws)

    await service.on_join(
        conv_id="mentor-standalone-beforescript",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="mentor-standalone-beforescript",
        content="make me an exercise",
        user=UserRef(id=42, username="42"),
    )

    assert llm.tool_result.startswith("Exercise created with ID 1.")
    assert "#/exercise/1)" in llm.tool_result
    assert exercise_repo.created[0]["before_script"] == "mkdir data\necho seed > data/in.txt\n"


async def test_create_exercise_blocks_and_reports_when_before_script_fails() -> None:
    """A setup script that fails its smoke test must not create the exercise;
    the tool returns an actionable error instead of a success link."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Broken Setup",
            "description": "Practice with seeded input.",
            "before_script": "mkdir /root/nope\n",
        },
    )
    service, ws = _make_service_with_exercise_repo(
        llm, exercise_repo, runner=SetupFailingRunner()
    )
    service._conns.register("mentor-standalone-badsetup", ws)

    await service.on_join(
        conv_id="mentor-standalone-badsetup",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="mentor-standalone-badsetup",
        content="make me an exercise",
        user=UserRef(id=42, username="42"),
    )

    assert llm.tool_result is not None
    assert "error" in llm.tool_result.lower()
    assert "before_script" in llm.tool_result or "setup script" in llm.tool_result
    # The broken exercise must not be persisted.
    assert len(exercise_repo.created) == 0


async def test_create_exercise_tool_validates_before_script_limit() -> None:
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Too Big",
            "before_script": "x" * 32001,
        },
    )
    service, ws = _make_service_with_exercise_repo(llm, exercise_repo)
    service._conns.register("mentor-standalone-beforelimit", ws)

    await service.on_join(
        conv_id="mentor-standalone-beforelimit",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="mentor-standalone-beforelimit",
        content="make me an exercise",
        user=UserRef(id=42, username="42"),
    )

    assert llm.tool_result is not None
    assert "error" in llm.tool_result.lower()
    assert len(exercise_repo.created) == 0


# ---------------------------------------------------------------------------
# get_exercise_code tool
# ---------------------------------------------------------------------------


class FakeRepoWithCode(FakeRepo):
    def __init__(self, code_by_exercise: dict[int, tuple[str, str]] | None = None) -> None:
        super().__init__()
        self._code_by_exercise = code_by_exercise or {}

    async def get_code_snapshot_for_exercise(self, user_id: str, exercise_id: int):
        return self._code_by_exercise.get(exercise_id)


async def test_get_exercise_code_returns_code() -> None:
    """Tool result contains the language and code when a snapshot exists."""
    repo = FakeRepoWithCode(code_by_exercise={5: ("python", "class FastaParser:\n    pass")})
    llm = FakeLLMCapturingToolResult("get_exercise_code", {"exercise_id": 5})
    service, ws = _make_service(FakeProfileRepoWithExercises(), llm, repo=repo)
    service._conns.register("mentor-standalone-code", ws)

    await service.on_join(
        conv_id="mentor-standalone-code",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-code", content="get code for exercise 5")

    result = llm.tool_result
    assert result is not None
    assert "python" in result.lower()
    assert "class FastaParser" in result


async def test_get_exercise_code_returns_not_found_message() -> None:
    """Tool result reports no code when no pair_coder snapshot exists for the exercise."""
    repo = FakeRepoWithCode(code_by_exercise={})
    llm = FakeLLMCapturingToolResult("get_exercise_code", {"exercise_id": 99})
    service, ws = _make_service(FakeProfileRepoWithExercises(), llm, repo=repo)
    service._conns.register("mentor-standalone-nocode", ws)

    await service.on_join(
        conv_id="mentor-standalone-nocode",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(conv_id="mentor-standalone-nocode", content="get code for exercise 99")

    result = llm.tool_result
    assert result is not None
    assert "99" in result
    assert "no code" in result.lower() or "not found" in result.lower()


class FakeExerciseRepoWithStarter:
    def __init__(self, exercise) -> None:
        self._exercise = exercise

    async def get(self, exercise_id: int):
        return self._exercise if exercise_id == self._exercise.id else None


def _exercise_with_starter(starter: str):
    from mira.storage.exercise_repository import Exercise

    return Exercise(
        id=5, kind="broken_code", title="Off by one", description=None,
        manager_prompt=None, topics=None, created_at="t", updated_at="t",
        starter_code=starter, starter_code_language="python",
    )


async def test_get_exercise_code_includes_the_starter_code() -> None:
    """The student's code alone cannot say what they wrote: without the starting
    point, code they were handed reads exactly like code they authored."""
    repo = FakeRepoWithCode(code_by_exercise={5: ("python", "for i in range(n):")})
    llm = FakeLLMCapturingToolResult("get_exercise_code", {"exercise_id": 5})
    service, ws = _make_service(FakeProfileRepoWithExercises(), llm, repo=repo)
    service._exercise_repo = FakeExerciseRepoWithStarter(
        _exercise_with_starter("for i in range(n + 1):")
    )
    service._conns.register("mentor-standalone-starter", ws)

    await service.on_join(
        conv_id="mentor-standalone-starter",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="mentor-standalone-starter", content="get code for exercise 5"
    )

    result = llm.tool_result
    assert result is not None
    assert "for i in range(n):" in result
    assert "for i in range(n + 1):" in result
    assert "starter" in result.lower()


async def test_get_exercise_code_offers_starter_when_student_saved_nothing() -> None:
    """A student who never saved code still leaves the mentor something concrete
    to talk about."""
    repo = FakeRepoWithCode(code_by_exercise={})
    llm = FakeLLMCapturingToolResult("get_exercise_code", {"exercise_id": 5})
    service, ws = _make_service(FakeProfileRepoWithExercises(), llm, repo=repo)
    service._exercise_repo = FakeExerciseRepoWithStarter(
        _exercise_with_starter("for i in range(n + 1):")
    )
    service._conns.register("mentor-standalone-starter2", ws)

    await service.on_join(
        conv_id="mentor-standalone-starter2",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(
        conv_id="mentor-standalone-starter2", content="get code for exercise 5"
    )

    result = llm.tool_result
    assert result is not None
    assert "for i in range(n + 1):" in result
    assert "no code snapshot" in result.lower()


# ---------------------------------------------------------------------------
# structured learning/course tools
# ---------------------------------------------------------------------------


async def _seed_learning_context(tmp_path):
    real_repo = SqliteRepository(tmp_path / "learning.sqlite")
    await real_repo.connect()
    from .conftest import seed_users
    await seed_users(real_repo._conn, (1, "alice"), (42, "u42"), (99, "u99"))
    course_repo = CourseRepository(real_repo._conn)
    evidence_repo = EvidenceRepository(real_repo._conn)
    state_service = LearningStateService(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
    )
    run = await course_repo.create_run(
        run_uid="run-learning",
        template_id=None,
        slug="cs1-spring",
        title="CS1 Spring",
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-tuples",
        course_run_id=run.id,
        module_id=None,
        slug="tuple-mutability",
        label="Tuple mutability",
    )
    criterion = await course_repo.create_criterion(
        objective.id, position=0, label="States tuples are immutable"
    )
    await evidence_repo.append_event(
        event_uid="ev-mastered",
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        criterion_id=criterion.id,
        exercise_id=None,
        conv_id="pair-learning",
        session_id="session-learning",
        status="mastered",
        evidence_kind="student_statement",
        evidence_excerpt="Tuples cannot be mutated in place.",
        interpretation="Direct positive evidence.",
        confidence="high",
    )
    await state_service.derive_for_student(user_id=1)
    return real_repo, course_repo, evidence_repo, state_service, run, objective


def _make_service_with_learning_tools(real_repo, course_repo, evidence_repo, state_service, llm):
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=real_repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        profile_repo=FakeProfileRepoWithExercises(),
        course_repo=course_repo,
        evidence_repo=evidence_repo,
        learning_state_service=state_service,
    )
    ws = FakeWS()
    return service, ws


async def test_mentor_initial_brief_includes_high_priority_current_state(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, _run, _objective = await _seed_learning_context(tmp_path)
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="auto title")
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    service, ws = _make_service_with_learning_tools(
        real_repo, course_repo, evidence_repo, state_service, llm
    )
    service._conns.register("mentor-standalone-brief", ws)

    try:
        await service.on_join(
            conv_id="mentor-standalone-brief",
            is_popup=False,
            parent_conv_id=None,
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )
        await service.on_chat_message(
            conv_id="mentor-standalone-brief",
            content="where am I doing well?",
            user=UserRef(id=1, username="alice"),
        )

        kwargs = llm.complete_with_tools.call_args.kwargs
        user_turns = [m for m in kwargs["messages"] if m.get("role") == "user"]
        last_user = str(user_turns[-1]["content"])
        assert "<current_learning_brief>" in last_user
        assert "Tuple mutability: mastered" in last_user
        # The brief content must stay out of the system prompt to keep it
        # cacheable (the template may still mention the tag name in prose).
        assert "Tuple mutability: mastered" not in kwargs["system"]
    finally:
        await real_repo.close()


async def test_get_objective_history_tool_returns_ordered_timeline(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, _run, objective = await _seed_learning_context(tmp_path)
    llm = FakeLLMCapturingToolResult(
        "get_objective_history",
        {"objective_id": objective.id},
    )
    service, ws = _make_service_with_learning_tools(
        real_repo, course_repo, evidence_repo, state_service, llm
    )
    service._conns.register("mentor-standalone-history", ws)

    try:
        await service.on_join(
            conv_id="mentor-standalone-history",
            is_popup=False,
            parent_conv_id=None,
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )
        await service.on_chat_message(
            conv_id="mentor-standalone-history",
            content="show objective history",
            user=UserRef(id=1, username="alice"),
        )

        assert llm.tool_result is not None
        assert "ev-mastered" in llm.tool_result
        assert "Direct positive evidence established mastery" in llm.tool_result
    finally:
        await real_repo.close()


# ---------------------------------------------------------------------------
# `at` time-travel gating on student-facing course tools
# ---------------------------------------------------------------------------


def test_student_facing_course_tools_do_not_expose_at_parameter() -> None:
    """The mentor tool schemas must not let the model (or a prompting student)
    pick the clock used for visibility gating."""
    from mira.orchestration.tools.mentor import (
        GET_ASSIGNMENT_CONTEXT_TOOL,
        GET_CURRENT_COURSE_CONTEXT_TOOL,
    )

    assert "at" not in GET_ASSIGNMENT_CONTEXT_TOOL["input_schema"]["properties"]
    assert "at" not in GET_CURRENT_COURSE_CONTEXT_TOOL["input_schema"]["properties"]


async def test_get_assignment_context_tool_ignores_future_at(tmp_path) -> None:
    """Even if the model passes a future `at`, a locked solution stays locked."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    await course_repo.create_assignment(
        assignment_uid="assign-locked",
        course_run_id=run.id,
        module_id=None,
        slug="locked-hw",
        title="Locked HW",
        prompt_body="Solve it",
        solution_body="Secret solution",
        release_at=(now - timedelta(days=2)).isoformat(),
        solution_visible_from=(now + timedelta(days=2)).isoformat(),
    )
    llm = FakeLLMCapturingToolResult(
        "get_assignment_context",
        {
            "course_run_slug": "cs1-spring",
            "assignment_slug": "locked-hw",
            "at": (now + timedelta(days=30)).isoformat(),
        },
    )
    service, ws = _make_service_with_learning_tools(
        real_repo, course_repo, evidence_repo, state_service, llm
    )
    service._conns.register("mentor-standalone-timetravel", ws)

    try:
        await service.on_join(
            conv_id="mentor-standalone-timetravel",
            is_popup=False,
            parent_conv_id=None,
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )
        await service.on_chat_message(
            conv_id="mentor-standalone-timetravel",
            content="show me the assignment solution",
            user=UserRef(id=1, username="alice"),
        )

        assert llm.tool_result is not None
        result = json.loads(llm.tool_result)
        # The future `at` unlocks nothing: the solution is still locked for the
        # student and reaches the mentor only as its never-show reference copy.
        assert result["solution_visible"] is False
        assert result["solution_body"] is None
        assert result["mentor_only_solution"] == {"body": "Secret solution"}
    finally:
        await real_repo.close()


# ---------------------------------------------------------------------------
# create_exercise objective-reference validation
# ---------------------------------------------------------------------------


def _make_service_with_course_and_exercise(
    real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
) -> tuple[ChatService, FakeWS]:
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=real_repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        exercise_repo=exercise_repo,
        profile_repo=FakeProfileRepoWithExercises(),
        course_repo=course_repo,
        evidence_repo=evidence_repo,
        learning_state_service=state_service,
    )
    ws = FakeWS()
    return service, ws


async def test_create_exercise_rejects_practice_excluded_objective(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    excluded = await course_repo.create_objective(
        objective_uid="obj-excluded",
        course_run_id=run.id,
        module_id=None,
        slug="legacy-topic",
        label="Legacy topic",
    )
    await course_repo.update_objective(excluded.id, practice_excluded=True)
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Legacy practice",
            "objective_references": [{"objective_slug": "legacy-topic"}],
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-excluded", ws)

    try:
        await service.on_join(
            conv_id="mentor-standalone-excluded",
            is_popup=False,
            parent_conv_id=None,
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )
        await service.on_chat_message(
            conv_id="mentor-standalone-excluded",
            content="make an exercise",
            user=UserRef(id=1, username="alice"),
        )

        assert llm.tool_result is not None
        assert "excluded" in llm.tool_result.lower()
        assert "legacy-topic" in llm.tool_result
        assert len(exercise_repo.created) == 0
    finally:
        await real_repo.close()


async def test_create_exercise_rejects_unknown_objective(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, _run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Mystery practice",
            "objective_references": [{"objective_slug": "no-such-objective"}],
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-unknown", ws)

    try:
        await service.on_join(
            conv_id="mentor-standalone-unknown",
            is_popup=False,
            parent_conv_id=None,
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )
        await service.on_chat_message(
            conv_id="mentor-standalone-unknown",
            content="make an exercise",
            user=UserRef(id=1, username="alice"),
        )

        assert llm.tool_result is not None
        assert "not" in llm.tool_result.lower() and "found" in llm.tool_result.lower()
        assert "no-such-objective" in llm.tool_result
        assert len(exercise_repo.created) == 0
    finally:
        await real_repo.close()


async def test_create_exercise_allows_valid_non_excluded_objective(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, _run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Tuple practice",
            "objective_references": [{"objective_slug": "tuple-mutability"}],
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-valid", ws)

    try:
        await _suppress_auto_greeting(service, "mentor-standalone-valid")
        await service.on_join(
            conv_id="mentor-standalone-valid",
            is_popup=False,
            parent_conv_id=None,
            user=UserRef(id=1, username="alice"),
            ws=ws,
        )
        await service.on_chat_message(
            conv_id="mentor-standalone-valid",
            content="make an exercise",
            user=UserRef(id=1, username="alice"),
        )

        assert llm.tool_result.startswith("Exercise created with ID 1.")
        assert "#/exercise/1)" in llm.tool_result
        assert len(exercise_repo.created) == 1
        assert exercise_repo.created[0]["objective_ids_json"] == '["tuple-mutability"]'
    finally:
        await real_repo.close()


async def _add_objective_with_verb(course_repo, run, slug, verb):
    objective = await course_repo.create_objective(
        objective_uid=f"obj-{slug}",
        course_run_id=run.id,
        module_id=None,
        slug=slug,
        label=slug.replace("-", " ").title(),
    )
    await course_repo.create_criterion(
        objective.id, position=0, label=f"Criterion for {slug}", verb=verb
    )
    return objective


async def _suppress_auto_greeting(service, conv_id, user_id=1):
    """Seed an assistant reply so on_join's auto first turn is skipped.

    These tests script the LLM to fire a tool on every call; letting the greeting
    also run would double the tool invocation. Seeding an assistant message makes
    the conversation look already-opened, matching the pattern other mentor tests
    use to isolate the typed-message turn."""
    await service._repo.ensure_session(conv_id, "mentor_standalone", user_id=user_id)
    await service._repo.append_message(conv_id, "assistant", "greeted")


async def _run_create_exercise(service, ws, conv_id):
    await _suppress_auto_greeting(service, conv_id)
    await service.on_join(
        conv_id=conv_id,
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await service.on_chat_message(
        conv_id=conv_id,
        content="make an exercise",
        user=UserRef(id=1, username="alice"),
    )


async def test_create_exercise_rejects_navigator_targeting_writes_criterion(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    await _add_objective_with_verb(course_repo, run, "loops-impl", "writes_implements")
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "mode": "navigator",
            "title": "Nav loops",
            "objective_references": [{"objective_slug": "loops-impl"}],
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-nav", ws)
    try:
        await _run_create_exercise(service, ws, "mentor-standalone-nav")
        assert llm.tool_result is not None
        assert "navigator" in llm.tool_result.lower()
        assert len(exercise_repo.created) == 0
    finally:
        await real_repo.close()


async def test_create_exercise_rejects_ta_office_hours_targeting_writes_criterion(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    await _add_objective_with_verb(course_repo, run, "loops-impl", "writes_implements")
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "ta_office_hours",
            "title": "Talk loops",
            "ta_topics": [
                {
                    "uid": "t1",
                    "question": "How do loops work?",
                    "objective_slugs": ["loops-impl"],
                    "expected_answers": ["the loop body"],
                }
            ],
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-ta-writes", ws)
    try:
        await _run_create_exercise(service, ws, "mentor-standalone-ta-writes")
        assert llm.tool_result is not None
        assert "talk-only" in llm.tool_result.lower() or "office-hours" in llm.tool_result.lower()
        assert len(exercise_repo.created) == 0
    finally:
        await real_repo.close()


async def test_create_exercise_warns_predicts_in_ta_office_hours_but_creates(tmp_path) -> None:
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    await _add_objective_with_verb(course_repo, run, "trace-obj", "predicts_traces")
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "ta_office_hours",
            "title": "Predict outputs",
            "ta_topics": [
                {
                    "uid": "t1",
                    "question": "What does this print?",
                    "objective_slugs": ["trace-obj"],
                    "expected_answers": ["the output"],
                }
            ],
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-ta-predict", ws)
    try:
        await _run_create_exercise(service, ws, "mentor-standalone-ta-predict")
        assert llm.tool_result is not None
        assert "Exercise created" in llm.tool_result
        assert "predicts/traces" in llm.tool_result
        assert len(exercise_repo.created) == 1
    finally:
        await real_repo.close()


# ---------------------------------------------------------------------------
# create_exercise — predict_run authoring
#
# The mentor could not create this kind at all until now: it was absent from the
# tool's `kind` enum and there was no path for `prediction_items` to reach
# storage. It matters because `predicts_traces` criteria have no other home —
# `verb_kind_fit` only ever warns about them in a talk-only TA session.
# ---------------------------------------------------------------------------


class SnippetRunner:
    """Runner that answers each snippet from a canned, per-code result.

    Records every call so a test can assert the smoke test ran once per snippet
    with that snippet's own language and setup script. Anything not named in
    ``results`` runs cleanly, and the before_script smoke test keeps working.
    """

    def __init__(self, results: dict[str, tuple[str, str, int]] | None = None) -> None:
        self.results = results or {}
        self.calls: list[dict[str, Any]] = []

    async def run(self, script, language, args="", **kwargs):
        from mira.execution.types import RunResult
        from mira.orchestration.tools.mentor import SETUP_SMOKE_MARKER

        self.calls.append({"script": script, "language": language, **kwargs})
        for needle, (stdout, stderr, code) in self.results.items():
            if needle in script:
                return RunResult(stdout=stdout, stderr=stderr, exit_code=code)
        stdout = f"{SETUP_SMOKE_MARKER}\n" if SETUP_SMOKE_MARKER in script else ""
        return RunResult(stdout=stdout, stderr="", exit_code=0)


def _predict_run_input(items: list[dict], **overrides) -> dict:
    payload = {
        "kind": "predict_run",
        "title": "Predict the output",
        "description": "Work out what each snippet prints before running it.",
        "prediction_items": items,
    }
    payload.update(overrides)
    return payload


async def _run_predict_create(llm, exercise_repo, conv_id, runner=None):
    service, ws = _make_service_with_exercise_repo(llm, exercise_repo, runner=runner)
    service._conns.register(conv_id, ws)
    await service.on_join(
        conv_id=conv_id, is_popup=False, parent_conv_id=None,
        user=UserRef(id=42, username="42"), ws=ws,
    )
    await service.on_chat_message(
        conv_id=conv_id, content="make me a predict-and-run exercise",
        user=UserRef(id=42, username="42"),
    )
    return service


async def test_create_exercise_offers_predict_run_in_its_schema() -> None:
    """The tool advertises the kind and the field that carries its snippets."""
    from mira.orchestration.tools.mentor import CREATE_EXERCISE_TOOL

    props = CREATE_EXERCISE_TOOL["input_schema"]["properties"]
    assert "predict_run" in props["kind"]["enum"]
    assert "prediction_items" in props
    item_props = props["prediction_items"]["items"]["properties"]
    assert set(item_props) >= {"language", "code", "question"}


async def test_create_exercise_predict_run_requires_prediction_items() -> None:
    """A predict_run exercise with no snippets has nothing for a student to do."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult("create_exercise", _predict_run_input([]))
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-empty")

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Error:")
    assert "prediction_items" in llm.tool_result
    assert len(exercise_repo.created) == 0


async def test_create_exercise_predict_run_rejects_blank_code() -> None:
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "python", "code": "print(1)", "question": "What prints?"},
            {"language": "python", "code": "   ", "question": "And this?"},
        ]),
    )
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-blank")

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Error:")
    assert "2" in llm.tool_result  # names the offending item
    assert len(exercise_repo.created) == 0


async def test_create_exercise_predict_run_rejects_unsupported_language() -> None:
    """Sandbox scope is python + bash end to end; anything else cannot run."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "ruby", "code": "puts 1", "question": "What prints?"},
        ]),
    )
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-lang")

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Error:")
    assert "ruby" in llm.tool_result
    assert len(exercise_repo.created) == 0


async def test_create_exercise_predict_run_forwards_items_with_uids() -> None:
    """Snippets reach storage in the shape the student view and grader read,
    each carrying a stable uid the mentor never has to invent."""
    import json as _json

    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "python", "code": "print([1, 2][0])", "question": "What prints?"},
            {"language": "bash", "code": "echo hi", "question": "And this?",
             "before_script": "touch data.txt\n"},
        ]),
    )
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-ok")

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Exercise created with ID 1.")
    assert "#/exercise/1)" in llm.tool_result
    created = exercise_repo.created[0]
    assert created["kind"] == "predict_run"
    # predict_run is a visible-description kind, unlike ta_office_hours.
    assert created["description"] == "Work out what each snippet prints before running it."
    items = _json.loads(created["prediction_items_json"])
    assert [i["language"] for i in items] == ["python", "bash"]
    assert [i["code"] for i in items] == ["print([1, 2][0])", "echo hi"]
    assert items[1]["before_script"] == "touch data.txt\n"
    uids = [i["item_uid"] for i in items]
    assert all(uids) and len(set(uids)) == 2


async def test_create_exercise_predict_run_rejects_snippet_that_cannot_parse() -> None:
    """A snippet the interpreter cannot even parse is never a valid prediction
    item — the student is predicting runtime output, not a syntax error."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "python", "code": "print(1", "question": "What prints?"},
        ]),
    )
    runner = SnippetRunner({
        "print(1": ("", 'File "<stdin>", line 1\n    print(1\nSyntaxError: '
                        "'(' was never closed\n", 1),
    })
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-syntax", runner)

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Error:")
    assert "1" in llm.tool_result
    assert len(exercise_repo.created) == 0


async def test_create_exercise_predict_run_rejects_failing_setup_script() -> None:
    """A per-snippet setup script that fails leaves the student a dead snippet."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "python", "code": "print(open('data.txt').read())",
             "question": "What prints?", "before_script": "mkdir /root/nope\n"},
        ]),
    )
    await _run_predict_create(
        llm, exercise_repo, "mentor-standalone-pr-setup", SetupFailingRunner()
    )

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Error:")
    assert "setup" in llm.tool_result.lower()
    assert len(exercise_repo.created) == 0


async def test_create_exercise_predict_run_allows_a_snippet_that_raises() -> None:
    """Predicting an exception is legitimate practice, so a runtime error must
    not block creation — but the mentor is told, in case it was unintended."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "python", "code": "print([1, 2][5])", "question": "What prints?"},
        ]),
    )
    runner = SnippetRunner({
        "[1, 2][5]": ("", "Traceback (most recent call last):\n"
                          "IndexError: list index out of range\n", 1),
    })
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-raises", runner)

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Exercise created with ID 1.")
    assert "IndexError" in llm.tool_result or "error" in llm.tool_result.lower()
    assert len(exercise_repo.created) == 1


async def test_create_exercise_predict_run_smoke_tests_every_snippet() -> None:
    """Each snippet is run once, in its own language, with its own setup script."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "python", "code": "print('a')", "question": "q1"},
            {"language": "bash", "code": "echo b", "question": "q2",
             "before_script": "touch seed\n"},
        ]),
    )
    runner = SnippetRunner()
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-smoke", runner)

    assert llm.tool_result is not None and llm.tool_result.startswith("Exercise created")
    snippet_calls = [c for c in runner.calls if c["script"] in ("print('a')", "echo b")]
    assert len(snippet_calls) == 2
    assert snippet_calls[0]["language"] == "python"
    assert snippet_calls[0].get("before_script") in (None, "")
    assert snippet_calls[1]["language"] == "bash"
    assert snippet_calls[1]["before_script"] == "touch seed\n"


# ---------------------------------------------------------------------------
# create_exercise — the per-snippet `question` field
#
# UAT (session predict-run-KrItQV1nN4-CBLhorFAZ9Q): the mentor authored a
# snippet whose `code` duplicated the previous item and put the *variation it
# wanted predicted* in `question` — so the student read one command, the sandbox
# ran another, and the coach explained the contradiction away with invented
# runner behaviour. The schema's own `required` list was the pressure behind it:
# it forced a question onto every snippet while the backend, the manager form
# and draft_exercise.md all treat the field as optional.
# ---------------------------------------------------------------------------

async def test_create_exercise_prediction_question_is_optional() -> None:
    """`question` is optional everywhere else; the tool must not require it.

    The student view substitutes "What will this output/do when run?" for a
    blank one, so a mandatory field only pushes the model into writing prose it
    does not need — which is how code ended up in a prompt.
    """
    from mira.orchestration.tools.mentor import CREATE_EXERCISE_TOOL

    item_schema = CREATE_EXERCISE_TOOL["input_schema"]["properties"]["prediction_items"]["items"]
    assert set(item_schema["required"]) == {"language", "code"}
    assert "question" in item_schema["properties"]


async def test_create_exercise_predict_run_accepts_items_without_a_question() -> None:
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "python", "code": "print(2 + 2)"},
            {"language": "python", "code": "print([1, 2, 3][1:])"},
        ]),
    )
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-noq")

    import json as _json

    assert llm.tool_result is not None and llm.tool_result.startswith("Exercise created")
    items = _json.loads(exercise_repo.created[0]["prediction_items_json"])
    assert [it["question"] for it in items] == ["", ""]


async def test_create_exercise_predict_run_rejects_duplicate_snippet_code() -> None:
    """Two items running identical code is never intentional.

    Each item is meant to isolate one idea, so a duplicate means the variation
    the author had in mind lives somewhere that never runs. Blocking it at
    creation is the one precise check for that mistake.
    """
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "bash", "code": "printf 'a\\n'\nprintf 'b\\n' >&2",
             "question": "What appears?"},
            {"language": "bash", "code": "printf 'a\\n'\nprintf 'b\\n' >&2\n",
             "question": "Now suppose it were run as { ...; } > out.txt. What then?"},
        ]),
    )
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-dupe")

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Error:")
    assert "1" in llm.tool_result and "2" in llm.tool_result  # names both items
    assert "code" in llm.tool_result
    assert len(exercise_repo.created) == 0


async def test_create_exercise_predict_run_allows_near_duplicate_snippets() -> None:
    """The guard is exact-match only — a one-token variation is the whole point
    of an escalating snippet list and must still be creatable."""
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        _predict_run_input([
            {"language": "bash", "code": "{ echo a; echo b >&2; } > out.txt 2>&1\ncat out.txt"},
            {"language": "bash", "code": "{ echo a; echo b >&2; } 2>&1 > out.txt\ncat out.txt"},
        ]),
    )
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-pr-near")

    assert llm.tool_result is not None and llm.tool_result.startswith("Exercise created")


# ---------------------------------------------------------------------------
# create_exercise — completion_criteria is not a broken_code field
#
# The manager form nulls it for this kind (the three-part answer key decides the
# diagnosis), but the mentor path stored it and concatenated it into the coach's
# manager block, where it can only compete with the answer key.
# ---------------------------------------------------------------------------

async def test_create_exercise_broken_code_rejects_completion_criteria() -> None:
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "broken_code",
            "title": "Find the off-by-one",
            "starter_code": "def last(xs):\n    return xs[len(xs)]\n",
            "hidden_tests": "assert last([1, 2, 3]) == 3\n",
            "manager_prompt": "## Intended behavior\nReturn the last item.\n\n"
                              "## The bug\nIndexes at len(xs).\n\n## The fix\nUse len(xs) - 1.",
            "completion_criteria": "The student fixes the bug.",
        },
    )
    await _run_predict_create(llm, exercise_repo, "mentor-standalone-bc-criteria")

    assert llm.tool_result is not None
    assert llm.tool_result.startswith("Error:")
    assert "completion_criteria" in llm.tool_result
    assert len(exercise_repo.created) == 0


# ---------------------------------------------------------------------------
# create_exercise course-run / module scoping (defect 2)
# ---------------------------------------------------------------------------


async def _seed_module_objective(course_repo, run, *, slug: str, module_slug: str):
    """An objective that lives in a real module, so a scope has something to resolve."""
    module = await course_repo.create_module(
        module_uid=f"mod-{module_slug}",
        course_run_id=run.id,
        slug=module_slug,
        title=module_slug.replace("-", " ").title(),
    )
    objective = await course_repo.create_objective(
        objective_uid=f"obj-{slug}",
        course_run_id=run.id,
        module_id=module.id,
        slug=slug,
        label=slug.replace("-", " ").title(),
    )
    await course_repo.create_criterion(
        objective.id, position=0, label=f"Criterion for {slug}"
    )
    return module, objective


async def test_mentor_exercise_inherits_the_course_run_and_module(tmp_path) -> None:
    """The chain the mentor exists to serve: student hits trouble -> mentor authors
    targeted practice -> that practice can be scored. It could not be, because the
    exercise landed outside the course run and `_tiered_objectives_for_exercise`
    early-returns on a NULL `course_run_id`."""
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    module, _obj = await _seed_module_objective(
        course_repo, run, slug="stream-redirection", module_slug="bash-1"
    )
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Trace streams and redirections",
            "objective_references": [{"objective_slug": "stream-redirection"}],
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-scope", ws)

    try:
        await _run_create_exercise(service, ws, "mentor-standalone-scope")

        assert len(exercise_repo.created) == 1
        created = exercise_repo.created[0]
        assert created["course_run_id"] == run.id
        assert created["module_id"] == module.id
    finally:
        await real_repo.close()


async def test_mentor_exercise_without_objectives_still_belongs_to_the_run(
    tmp_path,
) -> None:
    """No objectives means no module to inherit, but the exercise still belongs to
    the student's course run. Filing it there costs nothing and keeps it visible to
    every run-scoped query; only the runner-image inheritance is lost."""
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {"kind": "pair_coding", "title": "Freeform practice"},
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-noscope", ws)

    try:
        await _run_create_exercise(service, ws, "mentor-standalone-noscope")

        assert len(exercise_repo.created) == 1
        created = exercise_repo.created[0]
        assert created["course_run_id"] == run.id
        assert created["module_id"] is None
    finally:
        await real_repo.close()


async def test_mentor_exercise_with_an_unresolvable_run_is_still_created(
    tmp_path,
) -> None:
    """Scope resolution is never a failure path.

    An objective always has a module in production (`course_objectives.module_id`
    is NOT NULL), so the only way to get no scope at all is a run that does not
    resolve. When that happens the exercise is still created — unscoreable, but a
    student holding a link to nothing would be worse.
    """
    real_repo, course_repo, evidence_repo, state_service, _run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {
            "kind": "pair_coding",
            "title": "Orphan practice",
            "course_run_slug": "no-such-run",
        },
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-badrun", ws)

    try:
        await _run_create_exercise(service, ws, "mentor-standalone-badrun")

        assert len(exercise_repo.created) == 1
        created = exercise_repo.created[0]
        assert created["course_run_id"] is None
        assert created["module_id"] is None
    finally:
        await real_repo.close()


# ---------------------------------------------------------------------------
# create_exercise without objectives: module_slug and untargeted topics
# ---------------------------------------------------------------------------
#
# A student may reasonably ask for practice no objective describes — a small
# extension of the material. The mentor used to have no way to place such an
# exercise: no objective meant no module, so it landed in the default sandbox
# and, with an empty evidence scope, was scored against nothing in particular.
# `module_slug` names the module directly.


async def _run_tool(tmp_path, tool_input: dict, conv_id: str):
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    module, _obj = await _seed_module_objective(
        course_repo, run, slug="stream-redirection", module_slug="bash-1"
    )
    other, _other_obj = await _seed_module_objective(
        course_repo, run, slug="list-slicing", module_slug="python-1"
    )
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult("create_exercise", tool_input)
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register(conv_id, ws)
    try:
        await _run_create_exercise(service, ws, conv_id)
    finally:
        await real_repo.close()
    return llm.tool_result, exercise_repo, run, module, other, course_repo


async def test_module_slug_places_an_untargeted_exercise(tmp_path) -> None:
    result, exercise_repo, run, module, _other, _repo = await _run_tool(
        tmp_path,
        {"kind": "pair_coding", "title": "Extend the pipeline", "module_slug": "bash-1"},
        "mentor-standalone-modslug",
    )

    assert "Exercise created" in result
    created = exercise_repo.created[0]
    assert created["course_run_id"] == run.id
    assert created["module_id"] == module.id
    assert json.loads(created.get("objective_ids_json", "[]")) == []


async def test_targeted_objectives_still_decide_the_module(tmp_path) -> None:
    """module_slug is the fallback for an exercise with nothing targeted; it must
    not move a targeted exercise out of its objectives' sandbox."""
    result, exercise_repo, _run, module, _other, _repo = await _run_tool(
        tmp_path,
        {
            "kind": "pair_coding",
            "title": "Redirection drill",
            "objective_references": [{"objective_slug": "stream-redirection"}],
            "module_slug": "python-1",
        },
        "mentor-standalone-modslug-targeted",
    )

    assert "Exercise created" in result
    assert exercise_repo.created[0]["module_id"] == module.id


async def test_an_unknown_module_slug_is_rejected(tmp_path) -> None:
    result, exercise_repo, *_ = await _run_tool(
        tmp_path,
        {"kind": "pair_coding", "title": "Nowhere", "module_slug": "no-such-module"},
        "mentor-standalone-modslug-unknown",
    )

    assert result.startswith("Error:")
    assert "no-such-module" in result
    assert exercise_repo.created == []


async def test_a_module_that_has_not_started_is_rejected(tmp_path) -> None:
    """An extension builds on material the student has met; a future module is
    material they have not."""
    from datetime import datetime, timedelta, timezone

    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    await course_repo.create_module(
        module_uid="mod-future",
        course_run_id=run.id,
        slug="future-week",
        title="Future Week",
        starts_at=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
    )
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult(
        "create_exercise",
        {"kind": "pair_coding", "title": "Too early", "module_slug": "future-week"},
    )
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register("mentor-standalone-modslug-future", ws)
    try:
        await _run_create_exercise(service, ws, "mentor-standalone-modslug-future")
    finally:
        await real_repo.close()

    assert llm.tool_result.startswith("Error:")
    assert "not started" in llm.tool_result
    assert exercise_repo.created == []


async def test_a_ta_topic_may_target_no_objective(tmp_path) -> None:
    result, exercise_repo, *_ = await _run_tool(
        tmp_path,
        {
            "kind": "ta_office_hours",
            "title": "Explain here-docs",
            "module_slug": "bash-1",
            "ta_topics": [
                {
                    "uid": "t1",
                    "question": "What even is a here-doc for?",
                    "objective_slugs": [],
                    "expected_answers": ["Feeds literal lines to a command's stdin."],
                }
            ],
        },
        "mentor-standalone-ta-untargeted",
    )

    assert "Exercise created" in result
    topics = json.loads(exercise_repo.created[0]["ta_topics_json"])
    assert topics[0]["objective_references"] == []


def test_ta_topic_objective_slugs_are_not_schema_required() -> None:
    from mira.orchestration.tools.mentor import CREATE_EXERCISE_TOOL

    props = CREATE_EXERCISE_TOOL["input_schema"]["properties"]
    topic = props["ta_topics"]["items"]
    assert "objective_slugs" not in topic["required"]
    assert "module_slug" in props


# ---------------------------------------------------------------------------
# create_exercise language: Bash coding exercises
# ---------------------------------------------------------------------------
#
# The mentor had no language field, so every pair_coding and broken_code exercise
# it built ran as Python — a student asking to practise *Bash* loops got Python
# loops, twice. The language now follows the chain the manager form copies down
# (module override, else section), and the mentor may name it explicitly.


async def _run_language_tool(tmp_path, tool_input: dict, conv_id: str):
    real_repo, course_repo, evidence_repo, state_service, run, _objective = (
        await _seed_learning_context(tmp_path)
    )
    bash = await course_repo.create_section(
        section_uid="sec-bash-lang", course_run_id=run.id, slug="bash-lang",
        title="Bash", language="bash",
    )
    python = await course_repo.create_section(
        section_uid="sec-py-lang", course_run_id=run.id, slug="py-lang",
        title="Python", language="python",
    )
    await course_repo.create_module(
        module_uid="mod-bash-loops", course_run_id=run.id, section_id=bash.id,
        slug="bash-loops", title="Bash loops",
    )
    py_module = await course_repo.create_module(
        module_uid="mod-py-loops", course_run_id=run.id, section_id=python.id,
        slug="py-loops", title="Python loops",
    )
    objective = await course_repo.create_objective(
        objective_uid="obj-py-for", course_run_id=run.id, module_id=py_module.id,
        slug="py-for", label="Python for loops",
    )
    await course_repo.create_criterion(objective.id, position=0, label="Writes a for loop")
    exercise_repo = FakeExerciseRepo()
    llm = FakeLLMCapturingToolResult("create_exercise", tool_input)
    service, ws = _make_service_with_course_and_exercise(
        real_repo, course_repo, evidence_repo, state_service, exercise_repo, llm
    )
    service._conns.register(conv_id, ws)
    try:
        await _run_create_exercise(service, ws, conv_id)
    finally:
        await real_repo.close()
    return llm.tool_result, exercise_repo


def test_create_exercise_offers_a_language() -> None:
    from mira.orchestration.tools.mentor import CREATE_EXERCISE_TOOL

    prop = CREATE_EXERCISE_TOOL["input_schema"]["properties"]["starter_code_language"]
    assert set(prop["enum"]) == {"python", "bash"}


async def test_a_bash_module_makes_a_bash_coding_exercise(tmp_path) -> None:
    result, repo = await _run_language_tool(
        tmp_path,
        {"kind": "pair_coding", "title": "Loop over samples", "module_slug": "bash-loops"},
        "mentor-standalone-lang-bash",
    )

    assert "Exercise created" in result
    assert repo.created[0]["starter_code_language"] == "bash"


async def test_a_python_objective_makes_a_python_coding_exercise(tmp_path) -> None:
    result, repo = await _run_language_tool(
        tmp_path,
        {
            "kind": "pair_coding",
            "title": "Loop over reads",
            "objective_references": [{"objective_slug": "py-for"}],
        },
        "mentor-standalone-lang-python",
    )

    assert "Exercise created" in result
    assert repo.created[0]["starter_code_language"] == "python"


async def test_an_explicit_language_overrides_the_module(tmp_path) -> None:
    result, repo = await _run_language_tool(
        tmp_path,
        {
            "kind": "broken_code",
            "title": "Fix the sample loop",
            "module_slug": "py-loops",
            "starter_code_language": "bash",
            "starter_code": "for s in a b; do echo $x; done\n",
            "hidden_tests": "true\n",
            "manager_prompt": "Intent: echo each sample. Bug: $x. Fix: $s.",
        },
        "mentor-standalone-lang-explicit",
    )

    assert "Exercise created" in result
    assert repo.created[0]["starter_code_language"] == "bash"


async def test_a_kind_without_a_code_language_stores_none(tmp_path) -> None:
    """predict_run snippets declare their own language, and office hours has no code."""
    result, repo = await _run_language_tool(
        tmp_path,
        {
            "kind": "ta_office_hours",
            "title": "Explain loops",
            "module_slug": "bash-loops",
            "starter_code_language": "bash",
            "ta_topics": [
                {"uid": "t1", "question": "Why a for loop?", "expected_answers": ["Iterates a list."]}
            ],
        },
        "mentor-standalone-lang-ta",
    )

    assert "Exercise created" in result
    assert repo.created[0].get("starter_code_language") is None
