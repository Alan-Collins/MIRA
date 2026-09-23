"""Tests for auto-greeting on new student session start."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._has_mentor_messages: bool = False

    async def get_session_owner(self, conv_id):
        session = self._sessions.get(conv_id)
        return session.user_id if session else None

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        s = Session(conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id, user_id=user_id, created_at="t")
        self._sessions[conv_id] = s
        return s

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content, hidden=False):
        m = Message(role=role, content=content, ts="t", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def has_any_mentor_messages(self, user_id: str) -> bool:
        return self._has_mentor_messages

    async def clear_messages(self, conv_id): pass
    async def save_code_snapshot(self, conv_id, language, content): pass
    async def get_code_snapshot(self, conv_id): return None
    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def update_conversation_title(self, conv_id, title, user_id): return False


class FakeRunner:
    async def run(self, script, language, args=""):
        from mira.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(llm_response: str = '{"response_message": "Hi! I need help with recursion."}') -> tuple[ChatService, FakeRepo, FakeWS, AsyncMock]:
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=llm_response)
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
    return service, repo, ws, llm


def _make_mentor_service(
    greeting_reply: str = "Hello! I'm your mentor.",
    preferred_name: str | None = None,
    has_prior_messages: bool = False,
) -> tuple[ChatService, FakeRepo, FakeWS, AsyncMock]:
    repo = FakeRepo()
    repo._has_mentor_messages = has_prior_messages
    llm = AsyncMock()
    llm.complete_with_tools = AsyncMock(return_value=greeting_reply)
    conn_manager = ConnectionManager()

    class FakeUserRepo:
        async def get_preferred_name(self, user_id: int) -> str | None:
            return preferred_name
        async def update_preferred_name(self, user_id: int, name: str) -> None:
            pass

    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        user_repo=FakeUserRepo(),
    )
    ws = FakeWS()
    return service, repo, ws, llm


def _final_user_content(call_kwargs: dict) -> str:
    users = [m for m in call_kwargs["messages"] if m.get("role") == "user"]
    return str(users[-1]["content"]) if users else ""


async def _flush_tasks() -> None:
    """Yield control until all pending background tasks finish."""
    for _ in range(10):
        await asyncio.sleep(0)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_auto_greeting_sent_on_new_student_session() -> None:
    """on_join() for a brand-new student session triggers auto-greeting to the LLM."""
    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await _flush_tasks()

    msgs = await repo.list_messages("office_hours-abc")
    assert len(msgs) == 2  # hidden user greeting + visible assistant reply
    assert msgs[0].role == "user"
    assert msgs[0].content == "Hi, how can I help?"
    assert msgs[0].hidden is True
    assert msgs[1].role == "assistant"
    assert msgs[1].hidden is False
    llm.complete.assert_called_once()


async def test_auto_greeting_not_sent_on_reconnect() -> None:
    """on_join() for a session that already has messages does NOT send another greeting."""
    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    # Seed the repo with an existing message to simulate reconnect
    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "user", "Hi, how can I help?", hidden=True)
    await repo.append_message("office_hours-abc", "assistant", '{"response_message": "I need help."}')

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )
    await _flush_tasks()

    # Still 2 messages — no new greeting appended
    msgs = await repo.list_messages("office_hours-abc")
    assert len(msgs) == 2
    llm.complete.assert_not_called()


async def test_auto_greeting_uses_topic_uid_in_system_prompt() -> None:
    """Auto-greeting must use the session's topic so only one appears in the prompt."""
    from mira.storage.exercise_repository import Exercise

    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    ex = Exercise(
        id=1, kind="ta_office_hours", title="T", description=None,
        manager_prompt=None, topics=None,
        ta_topics_json=json.dumps([
            {
                "uid": "lists",
                "question": "Why use lists?",
                "objective_references": [
                    {"objective_slug": "tuple-mutability", "criterion_uids": []}
                ],
                "expected_answers": ["Lists are mutable."],
            },
            {
                "uid": "tuples",
                "question": "Why use tuples?",
                "objective_references": [
                    {"objective_slug": "tuple-mutability", "criterion_uids": []}
                ],
                "expected_answers": ["Tuples are immutable."],
            },
            {
                "uid": "dicts",
                "question": "Why use dicts?",
                "objective_references": [
                    {"objective_slug": "tuple-mutability", "criterion_uids": []}
                ],
                "expected_answers": ["Dicts map keys to values."],
            },
        ]),
        created_at="t", updated_at="t",
    )
    service._session_exercise["office_hours-abc"] = ex
    service._session_topic_uid["office_hours-abc"] = "tuples"

    await repo.ensure_session("office_hours-abc", kind="student")
    await service._send_auto_greeting("office_hours-abc")

    system_prompt = llm.complete.call_args.kwargs["system"]
    assert "Why use tuples?" in system_prompt
    assert "Tuples are immutable." in system_prompt
    assert "Why use lists?" not in system_prompt
    assert "Why use dicts?" not in system_prompt


async def test_history_snapshot_excludes_hidden_messages() -> None:
    """HistorySnapshot sent to client omits hidden messages."""
    service, repo, ws, llm = _make_service()
    service._conns.register("office_hours-abc", ws)

    # Seed session with a hidden greeting + visible assistant reply
    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "user", "Hi, how can I help?", hidden=True)
    await repo.append_message("office_hours-abc", "assistant", '{"response_message": "I need help with recursion."}')

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=1, username="alice"),
        ws=ws,
    )

    snapshot = next(m for m in ws.sent if m.get("type") == "history_snapshot")
    assert len(snapshot["messages"]) == 1  # only the visible assistant message
    assert snapshot["messages"][0]["role"] == "assistant"


# ---------------------------------------------------------------------------
# Mentor auto-greeting tests
# ---------------------------------------------------------------------------


async def test_mentor_auto_greeting_fires_on_first_contact() -> None:
    """First-ever mentor session for a user triggers a hidden greeting and broadcasts a reply."""
    service, repo, ws, llm = _make_mentor_service(
        greeting_reply="Hello! I'm your academic mentor.",
        has_prior_messages=False,
    )
    service._conns.register("mentor-standalone-abc", ws)

    await service.on_join(
        conv_id="mentor-standalone-abc",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await _flush_tasks()

    msgs = await repo.list_messages("mentor-standalone-abc")
    assert len(msgs) == 2
    assert msgs[0].role == "user"
    assert msgs[0].hidden is True
    assert msgs[1].role == "assistant"
    assert msgs[1].content == "Hello! I'm your academic mentor."
    # Verify the reply was broadcast
    chat_msgs = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert len(chat_msgs) == 1
    assert chat_msgs[0]["content"] == "Hello! I'm your academic mentor."


async def test_mentor_auto_greeting_fires_for_returning_user_with_welcome_back() -> None:
    """A returning user (prior mentor history) now also gets an auto first turn,
    opened with the 'returning' section rather than a first-meeting intro."""
    service, repo, ws, llm = _make_mentor_service(has_prior_messages=True)
    service._conns.register("mentor-standalone-abc", ws)

    await service.on_join(
        conv_id="mentor-standalone-abc",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=42, username="42"),
        ws=ws,
    )
    await _flush_tasks()

    msgs = await repo.list_messages("mentor-standalone-abc")
    assert [m for m in msgs if m.role == "assistant"], "returning user should still be greeted"
    llm.complete_with_tools.assert_called_once()
    opening = _final_user_content(llm.complete_with_tools.call_args.kwargs)
    assert "met this student before" in opening
    assert "first-ever meeting" not in opening


async def test_mentor_auto_greeting_name_unknown_asks_for_name() -> None:
    """When preferred_name is None (first meeting), the system prompt drives the
    mentor to ask for the student's name (name block + first-meeting section)."""
    service, repo, ws, llm = _make_mentor_service(preferred_name=None, has_prior_messages=False)
    service._conns.register("mentor-standalone-abc", ws)
    service._session_user["mentor-standalone-abc"] = UserRef(id=42, username="42")

    await repo.ensure_session("mentor-standalone-abc", kind="mentor_standalone")
    await service._send_auto_mentor_greeting("mentor-standalone-abc")

    kwargs = llm.complete_with_tools.call_args.kwargs
    assert "do not yet know" in kwargs["system"].lower()
    assert "first-ever meeting" in _final_user_content(kwargs)


async def test_mentor_auto_greeting_name_known_does_not_ask() -> None:
    """When preferred_name is already set, the name block tells the mentor the name
    and does not instruct it to ask for one."""
    service, repo, ws, llm = _make_mentor_service(preferred_name="Alice", has_prior_messages=False)
    service._conns.register("mentor-standalone-abc", ws)
    # Simulate that on_join already populated the preferred name
    service._session_preferred_name["mentor-standalone-abc"] = "Alice"
    service._session_user["mentor-standalone-abc"] = UserRef(id=42, username="42")

    await repo.ensure_session("mentor-standalone-abc", kind="mentor_standalone")
    await service._send_auto_mentor_greeting("mentor-standalone-abc")

    system = llm.complete_with_tools.call_args.kwargs["system"]
    assert "You are speaking with Alice" in system
    # The name block's "unknown name" variant must not be present.
    assert "You do not yet know this student's preferred name" not in system


async def test_mentor_standalone_section_keys_match_declared() -> None:
    """The section flags the handler can emit must match the prompt files exactly
    (no orphaned block, no stale flag). The opening moves live in their own file,
    rendered into the greeting turn; the persona itself declares none, so its
    system prompt cannot differ between the greeting and the next turn."""
    from mira.orchestration.handlers.mentor import (
        MENTOR_POPUP_SECTION_KEYS,
        MENTOR_STANDALONE_OPENING_KEYS,
    )

    loader = PromptLoader(PROMPTS_DIR)
    assert loader.declared_sections("mentor_standalone_persona") == set()
    assert MENTOR_STANDALONE_OPENING_KEYS == loader.declared_sections(
        "mentor_standalone_opening"
    )
    assert MENTOR_POPUP_SECTION_KEYS == loader.declared_sections("mentor_persona")


async def test_mentor_greeting_and_first_turn_share_one_system_prompt() -> None:
    """The opening guidance used to be a system-prompt section dropped after the
    greeting, so turn 1 could never reuse the greeting's cache (a full re-write of
    ~8.5k tokens in every conversation). It now rides in the greeting turn only."""
    service, repo, ws, llm = _make_mentor_service(has_prior_messages=False)
    service._conns.register("mentor-standalone-abc", ws)
    await service.on_join(
        conv_id="mentor-standalone-abc", is_popup=False, parent_conv_id=None,
        user=UserRef(id=42, username="42"), ws=ws,
    )
    await _flush_tasks()
    await service.on_chat_message(
        conv_id="mentor-standalone-abc", content="hi", user=UserRef(id=42, username="42")
    )

    greeting, turn1 = llm.complete_with_tools.call_args_list[-2:]
    assert greeting.kwargs["system"] == turn1.kwargs["system"]
    assert "<opening_guidance>" in _final_user_content(greeting.kwargs)
    assert "<opening_guidance>" not in _final_user_content(turn1.kwargs)


async def test_mentor_shared_exercise_conv_takes_tool_using_first_turn() -> None:
    """A mentor conv seeded from a share opens with the shared-exercise section and
    the exercise-summary tool available, and the marker reaches the model."""
    service, repo, ws, llm = _make_mentor_service(has_prior_messages=False)
    service._conns.register("mentor-standalone-shared", ws)
    await repo.ensure_session("mentor-standalone-shared", kind="mentor_standalone", user_id=7)
    marker = "[SHARED EXERCISE]\nThe student would like help with: Recursion\nExercise ID: 12"
    await repo.append_message("mentor-standalone-shared", "user", marker, hidden=True)

    await service.on_join(
        conv_id="mentor-standalone-shared",
        is_popup=False,
        parent_conv_id=None,
        user=UserRef(id=7, username="7"),
        ws=ws,
    )
    await _flush_tasks()

    # Greeting fired through the handler (tool-capable), not a stripped call.
    llm.complete_with_tools.assert_called_once()
    kwargs = llm.complete_with_tools.call_args.kwargs
    assert "review that specific exercise" in _final_user_content(kwargs)
    tool_names = {t["name"] for t in kwargs["tools"]}
    assert "get_exercise_summary" in tool_names
    # The marker rides into the model's context (hidden rows are sent to the LLM).
    blob = "\n".join(str(m.get("content", "")) for m in kwargs["messages"])
    assert "[SHARED EXERCISE]" in blob
    # An assistant reply was produced and broadcast.
    assert [m for m in await repo.list_messages("mentor-standalone-shared") if m.role == "assistant"]


async def test_set_student_name_tool_uses_numeric_user_id() -> None:
    """set_student_name tool must call update_preferred_name with the integer user id,
    not int(username). Regression test for the 'invalid literal for int()' error."""
    saved_calls: list[tuple[int, str]] = []

    class TrackingUserRepo:
        async def get_preferred_name(self, user_id: int) -> str | None:
            return None

        async def update_preferred_name(self, user_id: int, name: str) -> None:
            saved_calls.append((user_id, name))

    repo = FakeRepo()
    repo._has_mentor_messages = False
    llm = AsyncMock()
    conn_manager = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conn_manager,
        user_repo=TrackingUserRepo(),
    )
    ws = FakeWS()
    service._conns.register("mentor-standalone-xyz", ws)

    # Provide the numeric id (99) separately from the string username ("student").
    service._session_user["mentor-standalone-xyz"] = UserRef(id=99, username="student")
    service._session_preferred_name["mentor-standalone-xyz"] = None

    await repo.ensure_session("mentor-standalone-xyz", kind="mentor_standalone")

    # Simulate the tool executor being called with set_student_name.
    numeric_uid = service._session_uid("mentor-standalone-xyz")
    assert numeric_uid is not None
    await service._user_repo.update_preferred_name(numeric_uid, "Big A")  # type: ignore[union-attr]

    assert saved_calls == [(99, "Big A")]
    assert saved_calls[0][0] == 99  # integer, not int("student")


# ---------------------------------------------------------------------------
# Greeting dedupe: double-fire (two tabs joining a fresh conv) sends one greeting
# ---------------------------------------------------------------------------


async def test_auto_greeting_not_duplicated_when_fired_twice(tmp_path):
    from mira.storage.sqlite import SqliteRepository

    repo = SqliteRepository(tmp_path / "greet.sqlite")
    await repo.connect()
    from .conftest import seed_users
    await seed_users(repo._conn, (1, "alice"), (7, "u7"), (42, "u42"))
    try:
        await repo.ensure_session("office_hours-double", "student", user_id=1)
        llm = AsyncMock()
        llm.complete = AsyncMock(
            return_value='{"response_message": "Hi!", "code": {"language": "none", "content": "", "args": ""}}'
        )
        service = ChatService(
            repo=repo,
            llm=llm,
            runner=FakeRunner(),
            prompt_loader=PromptLoader(PROMPTS_DIR),
            personas=build_default_registry(),
            conn_manager=ConnectionManager(),
        )

        await service._send_auto_greeting("office_hours-double")
        await service._send_auto_greeting("office_hours-double")

        stored = await repo.list_messages("office_hours-double")
        hidden_greetings = [m for m in stored if m.role == "user" and m.hidden]
        assistant_replies = [m for m in stored if m.role == "assistant"]
        assert len(hidden_greetings) == 1, "second greeting fire must be a no-op"
        assert len(assistant_replies) == 1
        assert llm.complete.await_count == 1
    finally:
        await repo.close()


async def test_auto_greeting_llm_call_attributed_to_user(tmp_path):
    """Greeting LLM spend must count against the joining user's daily cap."""
    from mira.storage.sqlite import SqliteRepository

    repo = SqliteRepository(tmp_path / "attrib.sqlite")
    await repo.connect()
    from .conftest import seed_users
    await seed_users(repo._conn, (1, "alice"), (7, "u7"), (42, "u42"))
    try:
        llm = AsyncMock()
        llm.complete = AsyncMock(
            return_value='{"response_message": "Hi!", "code": {"language": "none", "content": "", "args": ""}}'
        )
        service = ChatService(
            repo=repo,
            llm=llm,
            runner=FakeRunner(),
            prompt_loader=PromptLoader(PROMPTS_DIR),
            personas=build_default_registry(),
            conn_manager=ConnectionManager(),
        )
        ws = FakeWS()

        await service.on_join(
            conv_id="office_hours-attrib", is_popup=False, parent_conv_id=None,
            user=UserRef(id=7, username="alice"), ws=ws,
        )
        # The greeting fires as a background task; aiosqlite hops threads, so
        # poll with real (tiny) sleeps rather than bare loop yields.
        import asyncio
        for _ in range(200):
            await asyncio.sleep(0.01)
            if llm.complete.await_count:
                break

        assert llm.complete.await_count == 1
        assert llm.complete.call_args.kwargs.get("user_id") == 7
    finally:
        await repo.close()
