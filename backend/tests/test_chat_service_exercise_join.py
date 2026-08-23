"""Chat service — exercise_id/topic routing in on_join and on_chat_message."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _topic(uid: str, question: str, component: str) -> dict[str, object]:
    return {
        "uid": uid,
        "question": question,
        "objective_references": [
            {"objective_slug": "tuple-mutability", "criterion_uids": []}
        ],
        "expected_answers": [component],
    }


def _ta_exercise(exercise_id: int = 1, ta_topics: list[dict[str, object]] | None = None) -> Exercise:
    if ta_topics is None:
        ta_topics = [
            _topic("lists", "Why use lists?", "Lists are mutable."),
            _topic("tuples", "Why use tuples?", "Tuples are immutable."),
            _topic("dicts", "Why use dicts?", "Dicts map keys to values."),
        ]
    return Exercise(
        id=exercise_id,
        kind="ta_office_hours",
        title="Test TA Exercise",
        description=None,
        manager_prompt=None,
        topics=None,
        ta_topics_json=json.dumps(ta_topics),
        created_at="t",
        updated_at="t",
    )


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None, topic_uid=None):
        s = Session(
            conv_id=conv_id,
            kind=kind,
            parent_conv_id=parent_conv_id,
            user_id=user_id,
            created_at="t",
            topic_uid=topic_uid,
        )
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
    async def set_session_topic(self, conv_id, topic_uid):
        if conv_id in self._sessions:
            self._sessions[conv_id] = replace(self._sessions[conv_id], topic_uid=topic_uid)
    async def archive_session(self, conv_id): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def update_conversation_title(self, conv_id, title, user_id): return False


class FakeExerciseRepo:
    def __init__(self, exercises: dict[int, Exercise]) -> None:
        self._exercises = exercises
        self.get_calls: list[int] = []

    async def get(self, exercise_id: int) -> Exercise | None:
        self.get_calls.append(exercise_id)
        return self._exercises.get(exercise_id)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(
    exercise_repo: FakeExerciseRepo | None = None,
    llm_reply: str = "{}",
) -> tuple[ChatService, FakeRepo, FakeWS, AsyncMock]:
    repo = FakeRepo()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value=llm_reply)
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=None,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
        exercise_repo=exercise_repo,
    )
    ws = FakeWS()
    return service, repo, ws, llm


# ---------------------------------------------------------------------------
# on_join: exercise_id routing
# ---------------------------------------------------------------------------


async def test_on_join_uses_exercise_id_from_join_message():
    """When exercise_id is given, the matching exercise is cached."""
    ex = _ta_exercise(exercise_id=42)
    exercise_repo = FakeExerciseRepo({42: ex})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=42,
        topic_index=None,
        mode=None,
    )

    assert 42 in exercise_repo.get_calls
    assert service._session_exercise["office_hours-abc"] is ex


async def test_on_join_without_exercise_id_caches_no_exercise():
    """When exercise_id is None, no exercise is cached (legacy fallback removed)."""
    exercise_repo = FakeExerciseRepo({})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=None,
        topic_index=None,
        mode=None,
    )

    assert service._session_exercise["office_hours-abc"] is None


async def test_on_join_stores_topic_uid():
    """topic_uid from the join message is stored for subsequent chat messages."""
    ex = _ta_exercise(exercise_id=1)
    exercise_repo = FakeExerciseRepo({1: ex})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=1,
        topic_uid="dicts",
        mode=None,
    )

    assert service._session_topic_uid["office_hours-abc"] == "dicts"


async def test_on_join_resolves_legacy_topic_index_to_a_uid():
    """A tab that joined before uids shipped still sends an index."""
    ex = _ta_exercise(exercise_id=1)
    exercise_repo = FakeExerciseRepo({1: ex})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=1,
        topic_index=2,
        mode=None,
    )

    assert service._session_topic_uid["office_hours-abc"] == "dicts"


async def test_on_join_drops_a_topic_uid_the_exercise_no_longer_has():
    """A topic deleted under a live session must not bind it to a neighbour."""
    ex = _ta_exercise(exercise_id=1)
    exercise_repo = FakeExerciseRepo({1: ex})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=1,
        topic_uid="deleted-topic",
        mode=None,
    )

    assert service._session_topic_uid.get("office_hours-abc") is None


async def test_on_join_stores_none_topic_uid_when_not_given():
    exercise_repo = FakeExerciseRepo({})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="office_hours-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=None,
        topic_uid=None,
        mode=None,
    )

    assert service._session_topic_uid.get("office_hours-abc") is None


# ---------------------------------------------------------------------------
# on_join: mode stored for pair_coder
# ---------------------------------------------------------------------------


async def test_on_join_stores_mode_for_pair_coder():
    """mode from join message is stored for pair coder sessions."""
    exercise_repo = FakeExerciseRepo({})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="pair-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=None,
        topic_index=None,
        mode="navigator",
    )

    assert service._session_mode.get("pair-abc") == "navigator"


async def test_on_join_mode_none_when_not_given():
    exercise_repo = FakeExerciseRepo({})
    service, _, ws, _ = _make_service(exercise_repo)

    await service.on_join(
        conv_id="pair-abc",
        is_popup=False,
        parent_conv_id=None,
        user=None,
        ws=ws,
        exercise_id=None,
        topic_index=None,
        mode=None,
    )

    assert service._session_mode.get("pair-abc") is None


# ---------------------------------------------------------------------------
# on_chat_message: topic_uid used in system prompt
# ---------------------------------------------------------------------------


async def test_on_chat_message_student_uses_topic_uid():
    """Student prompt contains only the named topic, not all topics."""
    ex = _ta_exercise(exercise_id=1)
    exercise_repo = FakeExerciseRepo({1: ex})
    llm_reply = '{"response_message": "I need help", "code": {"language": "none", "content": "", "args": ""}}'
    service, repo, ws, llm = _make_service(exercise_repo, llm_reply)
    service._conns.register("office_hours-abc", ws)

    # Seed messages so auto-greeting is not triggered
    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "user", "Hi, how can I help?", hidden=True)
    await repo.append_message("office_hours-abc", "assistant", llm_reply)

    # Set session state as if on_join was already called for the tuples topic
    service._session_exercise["office_hours-abc"] = ex
    service._session_topic_uid["office_hours-abc"] = "tuples"

    await service.on_chat_message(conv_id="office_hours-abc", content="Hello")

    system_prompt = llm.complete.call_args.kwargs["system"]
    assert "Why use tuples?" in system_prompt
    assert "Tuples are immutable." in system_prompt
    assert "Why use lists?" not in system_prompt
    assert "Why use dicts?" not in system_prompt
    assert "Never reveal" in system_prompt


async def test_on_chat_message_student_no_topic_uid_uses_all_topics():
    """Without a topic, the student prompt includes all of them."""
    ex = _ta_exercise(exercise_id=1)
    exercise_repo = FakeExerciseRepo({1: ex})
    llm_reply = '{"response_message": "Hi", "code": {"language": "none", "content": "", "args": ""}}'
    service, repo, ws, llm = _make_service(exercise_repo, llm_reply)
    service._conns.register("office_hours-abc", ws)

    await repo.ensure_session("office_hours-abc", kind="student")
    await repo.append_message("office_hours-abc", "user", "Hi, how can I help?", hidden=True)
    await repo.append_message("office_hours-abc", "assistant", llm_reply)

    service._session_exercise["office_hours-abc"] = ex
    service._session_topic_uid["office_hours-abc"] = None

    await service.on_chat_message(conv_id="office_hours-abc", content="Hello")

    system_prompt = llm.complete.call_args.kwargs["system"]
    assert "Why use lists?" in system_prompt
    assert "Why use tuples?" in system_prompt
    assert "Why use dicts?" in system_prompt
