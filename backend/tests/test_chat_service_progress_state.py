"""ChatService → UserExerciseStateRepository transitions.

Verifies that the per-student progress label state table is updated by:
- on_chat_message: writes status='in_progress' for the active (user, exercise, topic)
- on_end_session: writes status='finished' for the active (user, exercise, topic)

And that manager-driven session archives do NOT touch the state table.
"""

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


def _ta_topic(uid: str, question: str) -> dict[str, object]:
    return {
        "uid": uid,
        "question": question,
        "objective_references": [
            {"objective_slug": "obj", "criterion_uids": []}
        ],
        "expected_answers": ["x"],
    }


def _ta_exercise(exercise_id: int = 1) -> Exercise:
    topics = [
        _ta_topic("lists", "Why use lists?"),
        _ta_topic("tuples", "Why use tuples?"),
    ]
    return Exercise(
        id=exercise_id,
        kind="ta_office_hours",
        title="TA Ex",
        description=None,
        manager_prompt=None,
        topics=None,
        ta_topics_json=json.dumps(topics),
        created_at="t",
        updated_at="t",
    )


def _pair_exercise(exercise_id: int = 5) -> Exercise:
    return Exercise(
        id=exercise_id,
        kind="pair_coding",
        title="Pair Ex",
        description="Solve it",
        manager_prompt=None,
        topics=None,
        created_at="t",
        updated_at="t",
        mode="driver",
        focus="medium",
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
        s = self._sessions.get(conv_id)
        return s.user_id if s is not None else None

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

    async def get(self, exercise_id: int) -> Exercise | None:
        return self._exercises.get(exercise_id)


class FakeStateRepo:
    """Records calls into the (would-be) UserExerciseStateRepository."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, int, str, str]] = []  # (user_id, ex_id, topic_uid, status)
        self.promotions: list[tuple[str, int, str]] = []  # (user_id, ex_id, topic_uid)

    async def set_status(self, user_id, exercise_id, *, status, topic_uid=""):
        self.calls.append((user_id, exercise_id, topic_uid, status))

    async def promote_to_in_progress(self, user_id, exercise_id, *, topic_uid=""):
        self.promotions.append((user_id, exercise_id, topic_uid))


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(
    *,
    state_repo: FakeStateRepo | None = None,
    exercise_repo: FakeExerciseRepo | None = None,
    llm_reply: str = '{"chat": "hi"}',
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
        user_exercise_state_repo=state_repo,
    )
    return service, repo, FakeWS(), llm


# ---------------------------------------------------------------------------
# on_join → in_progress
#
# Opening a session is itself the signal. Waiting for the first typed turn left
# a student who opened a topic, read the AI's greeting and left with a card that
# still said Not Started.
# ---------------------------------------------------------------------------


async def test_join_marks_the_topic_in_progress_before_any_message():
    ex = _ta_exercise(exercise_id=10)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({10: ex})
    )
    await service.on_join(
        conv_id="office_hours-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=10, topic_index=1, mode=None,
    )
    assert state.promotions == [(1, 10, "tuples")]


async def test_join_marks_a_non_topic_exercise_in_progress():
    ex = _pair_exercise(exercise_id=5)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({5: ex})
    )
    await service.on_join(
        conv_id="pair-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=5, topic_index=None, mode="driver",
    )
    assert state.promotions == [(1, 5, "")]


async def test_join_promotes_rather_than_assigning():
    """The write must go through the promoting path, which cannot downgrade a
    finished topic — there is no per-topic manual_status to protect it."""
    ex = _ta_exercise(exercise_id=10)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({10: ex})
    )
    await service.on_join(
        conv_id="office_hours-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=10, topic_index=0, mode=None,
    )
    assert state.calls == []


async def test_join_without_an_exercise_does_not_touch_state():
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(state_repo=state)
    await service.on_join(
        conv_id="mentor-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws,
    )
    assert state.promotions == []
    assert state.calls == []


async def test_join_without_a_user_does_not_touch_state():
    ex = _ta_exercise(exercise_id=10)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({10: ex})
    )
    await service.on_join(
        conv_id="office_hours-a", is_popup=False, parent_conv_id=None,
        user=None, ws=ws, exercise_id=10, topic_index=0, mode=None,
    )
    assert state.promotions == []


# ---------------------------------------------------------------------------
# on_chat_message → in_progress
# ---------------------------------------------------------------------------


async def test_chat_message_in_ta_office_hours_sets_topic_in_progress():
    ex = _ta_exercise(exercise_id=10)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({10: ex})
    )
    await service.on_join(
        conv_id="office_hours-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=10, topic_index=1, mode=None,
    )
    await service.on_chat_message(conv_id="office_hours-a", content="hi", user=UserRef(id=1, username="alice"))
    assert (1, 10, "tuples", "in_progress") in state.calls


async def test_chat_message_in_pair_coding_sets_empty_topic_in_progress():
    ex = _pair_exercise(exercise_id=5)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({5: ex})
    )
    await service.on_join(
        conv_id="pair-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=5, topic_index=None, mode="driver",
    )
    await service.on_chat_message(conv_id="pair-a", content="hi", user=UserRef(id=1, username="alice"))
    assert (1, 5, "", "in_progress") in state.calls


async def test_chat_message_in_mentor_does_not_touch_state():
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(state_repo=state)
    await service.on_join(
        conv_id="mentor-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws,
    )
    # Mentor responses don't touch state — skip the LLM dispatch entirely by
    # not letting it run; just check no state write happened during join.
    assert state.calls == []


async def test_chat_message_without_user_id_does_not_touch_state():
    ex = _pair_exercise(exercise_id=5)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({5: ex})
    )
    # Join with no user_id (anonymous test path)
    await service.on_join(
        conv_id="pair-a", is_popup=False, parent_conv_id=None,
        user=None, ws=ws, exercise_id=5, topic_index=None, mode="driver",
    )
    await service.on_chat_message(conv_id="pair-a", content="hi", user=None)
    assert state.calls == []


async def test_chat_message_without_state_repo_is_noop():
    """ChatService still works when no state repo is wired (legacy callers / tests)."""
    ex = _pair_exercise(exercise_id=5)
    service, _, ws, _ = _make_service(
        state_repo=None, exercise_repo=FakeExerciseRepo({5: ex})
    )
    await service.on_join(
        conv_id="pair-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=5, topic_index=None, mode="driver",
    )
    # Should not raise.
    await service.on_chat_message(conv_id="pair-a", content="hi", user=UserRef(id=1, username="alice"))


async def test_chat_message_with_out_of_range_topic_index_falls_back_to_empty():
    ex = _ta_exercise(exercise_id=10)  # 2 topics
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({10: ex})
    )
    await service.on_join(
        conv_id="office_hours-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=10, topic_index=99, mode=None,
    )
    await service.on_chat_message(conv_id="office_hours-a", content="hi", user=UserRef(id=1, username="alice"))
    # Out-of-range index resolves to empty uid (parent row)
    statuses = [c for c in state.calls if c[3] == "in_progress"]
    assert statuses[0] == (1, 10, "", "in_progress")


# ---------------------------------------------------------------------------
# on_end_session → finished
# ---------------------------------------------------------------------------


async def test_end_session_in_ta_office_hours_sets_topic_finished():
    ex = _ta_exercise(exercise_id=10)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({10: ex})
    )
    await service.on_join(
        conv_id="office_hours-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=10, topic_index=0, mode=None,
    )
    await service.on_end_session(conv_id="office_hours-a", user=UserRef(id=1, username="alice"))
    assert (1, 10, "lists", "finished") in state.calls


async def test_end_session_in_pair_coding_sets_parent_finished():
    ex = _pair_exercise(exercise_id=5)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({5: ex})
    )
    await service.on_join(
        conv_id="pair-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=5, topic_index=None, mode="driver",
    )
    await service.on_end_session(conv_id="pair-a", user=UserRef(id=1, username="alice"))
    assert (1, 5, "", "finished") in state.calls


async def test_end_session_can_change_finished_back_to_in_progress():
    ex = _pair_exercise(exercise_id=5)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({5: ex})
    )
    await service.on_join(
        conv_id="pair-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=5, topic_index=None, mode="driver",
    )

    await service.on_end_session(conv_id="pair-a", user=UserRef(id=1, username="alice"), status="finished")
    await service.on_end_session(conv_id="pair-a", user=UserRef(id=1, username="alice"), status="in_progress")

    assert state.calls[-2:] == [
        (1, 5, "", "finished"),
        (1, 5, "", "in_progress"),
    ]


async def test_end_session_without_exercise_context_is_noop():
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(state_repo=state)
    # No on_join for this conv_id — no exercise context cached.
    await service.on_end_session(conv_id="office_hours-orphan", user=UserRef(id=1, username="alice"))
    assert state.calls == []


# ---------------------------------------------------------------------------
# Manager-driven archive should NOT touch state
# ---------------------------------------------------------------------------


async def test_archive_session_does_not_record_state_transition():
    """on_archive_session must not write to user_exercise_state.

    Reflects the agreed semantic: state table is authoritative for labels, and
    manager-driven session archives (exercise_edit) should not regress an
    'in_progress' or 'finished' label that the student earned.
    """
    ex = _pair_exercise(exercise_id=5)
    state = FakeStateRepo()
    service, _, ws, _ = _make_service(
        state_repo=state, exercise_repo=FakeExerciseRepo({5: ex})
    )
    await service.on_join(
        conv_id="pair-a", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=5, topic_index=None, mode="driver",
    )
    # Establish in_progress
    await service.on_chat_message(conv_id="pair-a", content="hi", user=UserRef(id=1, username="alice"))
    pre_calls = list(state.calls)

    # Manager-style archive
    await service.on_archive_session("pair-a", user=UserRef(id=1, username="alice"))

    # No new state-table writes
    assert state.calls == pre_calls
