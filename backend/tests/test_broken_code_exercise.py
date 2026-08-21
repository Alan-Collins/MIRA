"""Broken-code exercise type: registry, routes, chat branch, pipeline eligibility.

Students get buggy starter code plus a goal description. They must submit a
structured diagnosis ([DIAGNOSIS] chat block: intent / bug / fix plan) before
editing; the AI coach withholds confirmation until then and uses private
hidden tests as ground truth.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

from fastapi.testclient import TestClient

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry, kind_for_conv_id
from mira.storage.base import Message, Session

from .conftest import publishable_scope
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


def _broken_exercise(**overrides) -> Exercise:
    defaults = dict(
        id=11,
        kind="broken_code",
        title="Off By One",
        description="sum_to(n) should return the sum of 1..n inclusive.",
        manager_prompt="The planted bug: range(n) excludes n. Expected fix: range(1, n + 1).",
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        starter_code="def sum_to(n):\n    return sum(range(n))\n",
        starter_code_language="python",
        hidden_tests="assert sum_to(3) == 6\nassert sum_to(1) == 1",
    )
    defaults.update(overrides)
    return Exercise(**defaults)


# ---------------------------------------------------------------------------
# Registry / conv-id routing
# ---------------------------------------------------------------------------


def test_kind_for_conv_id_routes_broken_code():
    assert kind_for_conv_id("broken-code-abc123") == "broken_code"


def test_registry_resolves_broken_code_persona():
    registry = build_default_registry()
    persona = registry.resolve("broken-code-abc123")
    assert persona.prompt_template == "broken_code_persona"


def test_broken_code_prompt_template_exists_and_covers_protocol():
    text = next(PROMPTS_DIR.glob("**/broken_code_persona.md")).read_text(encoding="utf-8")
    assert "[DIAGNOSIS]" in text
    for placeholder in ("{exercise_description}", "{starter_code}", "{manager_prompt}", "{language}"):
        assert placeholder in text, f"missing placeholder {placeholder}"


# ---------------------------------------------------------------------------
# ChatService fakes
# ---------------------------------------------------------------------------


class FakeRepo:
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id,
                user_id=user_id, created_at="t",
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def get_session_owner(self, conv_id):
        session = self._sessions.get(conv_id)
        return session.user_id if session else None

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content, hidden=False):
        m = Message(id=len(self._messages.get(conv_id, [])) + 1, role=role,
                    content=content, ts="t", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def append_message_if_absent(self, conv_id, role, content, hidden=False):
        if self._messages.get(conv_id):
            return None
        return await self.append_message(conv_id, role, content, hidden=hidden)

    async def save_code_snapshot(self, conv_id, language, content):
        self._snapshots[conv_id] = (language, content)

    async def get_code_snapshot(self, conv_id):
        return self._snapshots.get(conv_id)

    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id): pass
    async def clear_messages(self, conv_id): pass
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def has_any_mentor_messages(self, user_id): return False


class FakeExerciseRepo:
    def __init__(self, exercise: Exercise) -> None:
        self._exercise = exercise

    async def get(self, exercise_id):
        return self._exercise if exercise_id == self._exercise.id else None


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []
        self.kwargs: list[dict] = []

    async def run(self, script, language, args="", **kwargs):
        from mira.execution.types import RunResult
        self.calls.append((script, language))
        self.kwargs.append(kwargs)
        return RunResult(stdout="ok", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


class RecordingWS(FakeWS):
    pass


def _make_service(exercise: Exercise, llm=None):
    repo = FakeRepo()
    if llm is None:
        llm = AsyncMock()
        llm.complete = AsyncMock(return_value="Welcome — read the code first.")
        llm.complete_with_tools = AsyncMock(return_value="Interesting diagnosis — what does range(n) produce?")
    conns = ConnectionManager()
    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=conns,
        exercise_repo=FakeExerciseRepo(exercise),
        evidence_repo=AsyncMock(),
    )
    return service, repo, conns, llm


async def _drain_background_tasks():
    for _ in range(50):
        await asyncio.sleep(0)


# ---------------------------------------------------------------------------
# on_join: starter (buggy) code sent to the editor
# ---------------------------------------------------------------------------


async def test_on_join_sends_buggy_starter_code():
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    # Seed history so the auto-greeting does not fire in this test.
    await repo.ensure_session("broken-code-j", "broken_code", user_id=1)
    await repo.append_message("broken-code-j", "user", "hi")

    await service.on_join(
        conv_id="broken-code-j", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )

    code_updates = [m for m in ws.sent if m.get("type") == "code_update"]
    assert code_updates, f"expected starter code update, got {ws.sent}"
    assert "sum(range(n))" in code_updates[0]["content"]
    assert code_updates[0]["language"] == "python"


# ---------------------------------------------------------------------------
# Chat turn: system prompt content, hidden-test tool, plain-text reply
# ---------------------------------------------------------------------------


async def test_chat_turn_uses_broken_code_persona_with_hidden_test_tool():
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("broken-code-c", ws)
    await repo.ensure_session("broken-code-c", "broken_code", user_id=1)
    await repo.append_message("broken-code-c", "user", "seed")
    await service.on_join(
        conv_id="broken-code-c", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )

    await service.on_chat_message(
        conv_id="broken-code-c",
        content="[DIAGNOSIS]\nIntended: sum 1..n\nBug: range(n) stops at n-1\nFix: range(1, n+1)",
        user=UserRef(id=1, username="alice"),
    )

    assert llm.complete_with_tools.await_count == 1
    kwargs = llm.complete_with_tools.call_args.kwargs
    system = kwargs["system"]
    assert "sum(range(n))" in system, "buggy code must be in the persona prompt"
    assert "sum_to(n) should return" in system
    assert "range(1, n + 1)" in system, "manager bug notes must be available to the coach"
    tool_names = [t["name"] for t in kwargs["tools"]]
    assert tool_names == ["run_hidden_tests", "unlock_editor"]

    chat_frames = [m for m in ws.sent if m.get("type") == "chat_message"]
    assert chat_frames, "reply must be broadcast"
    assert chat_frames[-1]["sender"] == "Debugging Coach"


async def test_chat_turn_without_hidden_tests_still_offers_unlock_editor():
    """A broken-code exercise with no hidden tests must still be completable.

    The two tools were bundled and gated on one predicate, so an exercise
    authored without hidden tests took a plain `complete()` path carrying no
    tools at all. `unlock_editor` is the ONLY unlock path in the codebase
    (`chat_service._unlock_broken_code_editor`), so the student diagnosed
    correctly, was told to go ahead, and the editor stayed locked for the rest
    of the session with no recovery. Only `run_hidden_tests` needs the tests.
    """
    exercise = _broken_exercise(hidden_tests=None)
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("broken-code-p", ws)
    await repo.ensure_session("broken-code-p", "broken_code", user_id=1)
    await repo.append_message("broken-code-p", "user", "seed")
    await service.on_join(
        conv_id="broken-code-p", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )

    await service.on_chat_message(conv_id="broken-code-p", content="what now?", user=UserRef(id=1, username="alice"))

    assert llm.complete_with_tools.await_count == 1
    tool_names = [t["name"] for t in llm.complete_with_tools.call_args.kwargs["tools"]]
    assert tool_names == ["unlock_editor"], (
        "unlock_editor is unrelated to hidden tests and must always be offered"
    )


async def test_chat_turn_with_blank_hidden_tests_still_offers_unlock_editor():
    """`hidden_tests=""` is what the exercise form actually stores for 'none'."""
    exercise = _broken_exercise(hidden_tests="")
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("broken-code-b", ws)
    await repo.ensure_session("broken-code-b", "broken_code", user_id=1)
    await repo.append_message("broken-code-b", "user", "seed")
    await service.on_join(
        conv_id="broken-code-b", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )

    await service.on_chat_message(
        conv_id="broken-code-b",
        content="[DIAGNOSIS]\nIntended: sum 1..n\nBug: range(n) stops early\nFix: range(1, n+1)",
        user=UserRef(id=1, username="alice"),
    )

    assert llm.complete_with_tools.await_count == 1
    tool_names = [t["name"] for t in llm.complete_with_tools.call_args.kwargs["tools"]]
    assert tool_names == ["unlock_editor"]
    assert "run_hidden_tests" not in tool_names, (
        "the tests tool needs tests to run — it stays gated"
    )


async def test_broken_code_turn_delegates_model_to_service_tier():
    """The handler no longer selects a per-persona model — model choice is the
    deployment-wide tier resolved inside LLMService, so no `model` is passed."""
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("broken-code-m", ws)
    await repo.ensure_session("broken-code-m", "broken_code", user_id=1)
    await repo.append_message("broken-code-m", "user", "seed")
    await service.on_join(
        conv_id="broken-code-m", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )

    await service.on_chat_message(conv_id="broken-code-m", content="diagnosis?", user=UserRef(id=1, username="alice"))

    assert "model" not in llm.complete_with_tools.call_args.kwargs


async def test_broken_code_greeting_delegates_model_to_service_tier():
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("broken-code-mg", ws)

    await service.on_join(
        conv_id="broken-code-mg", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )
    await _drain_background_tasks()

    assert llm.complete.await_count == 1
    assert "model" not in llm.complete.call_args.kwargs


async def test_auto_greeting_fires_for_fresh_broken_code_session():
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("broken-code-g", ws)

    await service.on_join(
        conv_id="broken-code-g", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )
    await _drain_background_tasks()

    assert llm.complete.await_count == 1, "fresh session must trigger the coach greeting"
    stored = await repo.list_messages("broken-code-g")
    assert any(m.hidden for m in stored), "greeting seed turn must be hidden"


# ---------------------------------------------------------------------------
# run_code gate: locked until the coach unlocks the editor
# ---------------------------------------------------------------------------


def _run_code_frame(conv_id: str) -> dict:
    return {
        "type": "run_code",
        "conv_id": conv_id,
        "code": {"language": "python", "content": "print(1)", "args": ""},
    }


async def test_run_code_rejected_while_broken_code_editor_locked():
    from mira.ws.handler import WSHandler

    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    handler = WSHandler(chat_service=service, conn_manager=conns)
    ws = FakeWS()
    conns.register("broken-code-r", ws)
    await repo.ensure_session("broken-code-r", "broken_code", user_id=1)

    await handler.dispatch(ws, _run_code_frame("broken-code-r"), user=UserRef(id=1, username="alice"))

    assert not service._runner.calls, "locked broken_code session must not run code"
    system_msgs = [m for m in ws.sent if m.get("type") == "system"]
    assert any("diagnosis" in m["content"].lower() for m in system_msgs)


async def test_run_code_allowed_after_broken_code_editor_unlocked():
    from mira.ws.handler import WSHandler

    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    handler = WSHandler(chat_service=service, conn_manager=conns)
    ws = FakeWS()
    conns.register("broken-code-u", ws)
    await repo.ensure_session("broken-code-u", "broken_code", user_id=1)
    # Coach unlocks the editor.
    await service._unlock_broken_code_editor("broken-code-u")

    await handler.dispatch(ws, _run_code_frame("broken-code-u"), user=UserRef(id=1, username="alice"))

    assert service._runner.calls, "unlocked broken_code session must be able to run code"


async def test_unlock_editor_persists_marker_and_broadcasts():
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    ws = FakeWS()
    conns.register("broken-code-unlock", ws)
    await repo.ensure_session("broken-code-unlock", "broken_code", user_id=1)

    result = await service._unlock_broken_code_editor("broken-code-unlock")

    assert "unlocked" in result.lower()
    stored = await repo.list_messages("broken-code-unlock")
    markers = [m for m in stored if m.content == "[EDITOR UNLOCKED]"]
    assert len(markers) == 1 and markers[0].hidden, "unlock must persist one hidden marker"
    assert any(m.get("type") == "editor_unlocked" for m in ws.sent), "client must be notified"

    # Idempotent: a second unlock does not append a duplicate marker.
    await service._unlock_broken_code_editor("broken-code-unlock")
    stored = await repo.list_messages("broken-code-unlock")
    assert sum(1 for m in stored if m.content == "[EDITOR UNLOCKED]") == 1


async def test_unlock_via_tool_executor_dispatch():
    """The bound tool executor routes unlock_editor to the unlock path."""
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    conns.register("broken-code-tool", FakeWS())
    await repo.ensure_session("broken-code-tool", "broken_code", user_id=1)

    run = service._pair_tool_call(conv_id="broken-code-tool", user_id=1, exercise=exercise)
    result = await run("unlock_editor", {})

    assert "unlocked" in result.lower()
    assert await service._is_editor_unlocked("broken-code-tool")


async def test_history_snapshot_reflects_unlocked_state_on_rejoin():
    exercise = _broken_exercise()
    service, repo, conns, llm = _make_service(exercise)
    await repo.ensure_session("broken-code-snap", "broken_code", user_id=1)
    await repo.append_message("broken-code-snap", "user", "seed")
    await service._unlock_broken_code_editor("broken-code-snap")

    ws = FakeWS()
    await service.on_join(
        conv_id="broken-code-snap", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws, exercise_id=exercise.id,
    )

    snapshots = [m for m in ws.sent if m.get("type") == "history_snapshot"]
    assert snapshots and snapshots[0]["editor_unlocked"] is True
    # The hidden marker must not surface in the displayed transcript.
    assert all("[EDITOR UNLOCKED]" not in msg["content"] for msg in snapshots[0]["messages"])


# ---------------------------------------------------------------------------
# Pipeline eligibility
# ---------------------------------------------------------------------------


async def test_maybe_run_pipeline_accepts_broken_code(tmp_path):
    from mira.storage.sqlite import SqliteRepository

    repo = SqliteRepository(tmp_path / "bc.sqlite")
    await repo.connect()
    from .conftest import seed_users, publishable_scope
    await seed_users(repo._conn, (1, "alice"), (42, "u42"))
    try:
        conv_id = "broken-code-pipe"
        await repo.ensure_session(conv_id, kind="broken_code", user_id=1)
        for i in range(3):
            await repo.append_message(conv_id, "user", f"u{i}")
            await repo.append_message(conv_id, "assistant", f"a{i}")
        service = ChatService(
            repo=repo,
            llm=AsyncMock(),
            runner=FakeRunner(),
            prompt_loader=PromptLoader(PROMPTS_DIR),
            personas=build_default_registry(),
            conn_manager=ConnectionManager(),
        )

        calls: list[str] = []

        class Summ:
            async def run_pipeline(self, conv_id, user_id, persona_name, messages, *,
                                   numeric_user=None, prior_events=None):
                calls.append(persona_name)

        await service.maybe_run_pipeline(conv_id, "alice", Summ())
        assert calls == ["broken_code"]
    finally:
        await repo.close()


def test_summarizer_has_broken_code_scenario():
    from mira.summarization.summarizer import _SCENARIO_DESCRIPTIONS

    assert "broken_code" in _SCENARIO_DESCRIPTIONS


# ---------------------------------------------------------------------------
# HTTP routes
# ---------------------------------------------------------------------------


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _user_token(client: TestClient, username: str = "bcstudent") -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": username, "password": "securepass12345"}
    ).json()["token"]


_BROKEN_PAYLOAD = {
    "kind": "broken_code",
    "status": "available",
    "title": "Off By One",
    "description": "sum_to(n) should return the sum of 1..n.",
    "manager_prompt": "Planted bug: range(n).",
    "starter_code": "def sum_to(n):\n    return sum(range(n))\n",
    "starter_code_language": "python",
    "hidden_tests": "assert sum_to(3) == 6",
    "completion_criteria": "Correct diagnosis of the exclusive range bound.",
}


def _broken_payload(client: TestClient, token: str, **extra) -> dict:
    """`_BROKEN_PAYLOAD` plus the scope a student-reachable exercise must carry.

    Merged at the call site rather than baked into the constant: the course run
    and objective have to be created against a live client, which a module-level
    dict has no access to.
    """
    return {**_BROKEN_PAYLOAD, **publishable_scope(client, token), **extra}


def test_create_broken_code_requires_starter_code_and_hidden_tests(client: TestClient):
    token = _manager_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    missing_code = _broken_payload(client, token, starter_code=None)
    resp = client.post("/exercises", json=missing_code, headers=headers)
    assert resp.status_code == 422

    missing_tests = _broken_payload(client, token, hidden_tests=None, title="Other")
    resp = client.post("/exercises", json=missing_tests, headers=headers)
    assert resp.status_code == 422


def test_create_broken_code_succeeds_with_required_fields(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises", json=_broken_payload(client, token),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["kind"] == "broken_code"


def test_student_view_hides_diagnosis_rubric_fields(client: TestClient):
    mgr = _manager_token(client)
    client.post("/exercises", json=_broken_payload(client, mgr), headers={"Authorization": f"Bearer {mgr}"})
    user = _user_token(client)

    resp = client.get(
        "/exercises/active-list?kind=broken_code",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    item = resp.json()[0]
    assert "hidden_tests" not in item
    assert "manager_prompt" not in item
    assert item["completion_criteria"] is None
    assert item["objective_references"] == []
    assert "sum(range(n))" in item["starter_code"], "students must see the buggy code"


def test_create_conversation_broken_code_kind(client: TestClient):
    user = _user_token(client, "bcconv")
    resp = client.post(
        "/conversations",
        json={"kind": "broken_code"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    assert resp.json()["conv_id"].startswith("broken-code-")


def test_update_broken_code_cannot_blank_required_fields(client: TestClient):
    token = _manager_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    ex_id = client.post("/exercises", json=_broken_payload(client, token), headers=headers).json()["id"]

    resp = client.put(f"/exercises/{ex_id}", json={"starter_code": ""}, headers=headers)
    assert resp.status_code == 422

    resp = client.put(f"/exercises/{ex_id}", json={"hidden_tests": "  "}, headers=headers)
    assert resp.status_code == 422

    resp = client.put(f"/exercises/{ex_id}", json={"title": "Renamed"}, headers=headers)
    assert resp.status_code == 200
