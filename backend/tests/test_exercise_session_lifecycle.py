"""Tests for exercise-session lifecycle features.

Covers:
- GET /exercises/{id}/session-count returns active session count
- GET /exercises/{id}/session-count excludes archived sessions
- PUT /exercises/{id} archives active sessions after saving
- ChatService.notify_exercise_reset sends exercise_reset to matching sessions
- ChatService.notify_exercise_reset does NOT send to sessions for a different exercise
"""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from mira.execution.types import RunResult
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import ConversationRepository, Message, Session
from mira.storage.exercise_repository import Exercise
from mira.ws.connection_manager import ConnectionManager


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post("/users", json={"username": "regular", "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
    return client.post("/auth/login", json={"username": "regular", "password": "securepass12345"}).json()["token"]


def _create_course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "intro-python-spring-2027", "title": "Intro Python"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "recursion", "title": "Recursion", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "recursion-base-case",
            "label": "Recursion base case",
            "criteria": [{"label": "Student explains base cases"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    return {"course": course, "module": module}


def _ta_payload(client: TestClient, token: str) -> dict:
    refs = _create_course_with_objective(client, token)
    return {
        "kind": "ta_office_hours",
        "title": "Test Exercise",
        "course_run_id": refs["course"]["id"],
        "module_id": refs["module"]["id"],
        "ta_topics": [
            {
                "uid": "recursion",
                "question": "Why does recursion need a base case?",
                "objective_references": [
                    {"objective_slug": "recursion-base-case", "criterion_uids": []}
                ],
                "expected_answers": ["Student explains base cases."],
            }
        ],
    }


def _create_exercise(client: TestClient, token: str, kind: str = "ta_office_hours") -> dict:
    body = _ta_payload(client, token) if kind == "ta_office_hours" else {"kind": kind, "title": "Test Exercise"}
    resp = client.post(
        "/exercises",
        json=body,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    return resp.json()


def _ws_ticket(client: TestClient, user_token: str) -> str:
    """Exchange a JWT for a single-use WebSocket ticket (Issue 14)."""
    resp = client.post("/auth/ws-ticket", headers={"Authorization": f"Bearer {user_token}"})
    assert resp.status_code == 200
    return resp.json()["ticket"]


def _join_ws(client: TestClient, conv_id: str, user_token: str, exercise_id: int) -> None:
    """Join via WebSocket, which creates a session bound to the given exercise_id."""
    ticket = _ws_ticket(client, user_token)
    with client.websocket_connect(f"/ws?ticket={ticket}", headers={"Origin": "http://localhost:5173"}) as ws:
        ws.send_json({
            "type": "join", "conv_id": conv_id, "is_popup": False,
            "exercise_id": exercise_id,
        })
        # Read the history_snapshot response to confirm session was created
        data = ws.receive_json()
        assert data["type"] == "history_snapshot"


# ---------------------------------------------------------------------------
# GET /exercises/{id}/session-count
# ---------------------------------------------------------------------------


def test_session_count_returns_zero_when_no_sessions(client: TestClient):
    token = _manager_token(client)
    ex = _create_exercise(client, token)
    resp = client.get(
        f"/exercises/{ex['id']}/session-count",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["active_count"] == 0


def test_session_count_returns_count_for_active_sessions(client: TestClient):
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)

    # Two students join
    _join_ws(client, "office_hours-student1", user_token, ex["id"])
    _join_ws(client, "office_hours-student2", user_token, ex["id"])

    resp = client.get(
        f"/exercises/{ex['id']}/session-count",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["active_count"] == 2


def test_session_count_excludes_archived_sessions(client: TestClient):
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)

    _join_ws(client, "office_hours-archived", user_token, ex["id"])

    # Archive the session directly via WS
    with client.websocket_connect(f"/ws?ticket={_ws_ticket(client, user_token)}", headers={"Origin": "http://localhost:5173"}) as ws:
        ws.send_json({"type": "join", "conv_id": "office_hours-archived", "is_popup": False, "exercise_id": ex["id"]})
        ws.receive_json()  # history_snapshot
        ws.send_json({"type": "archive_session", "conv_id": "office_hours-archived"})
        # Re-join to flush the event loop: the server processes messages in order,
        # so when history_snapshot arrives the archive DB write has already committed.
        ws.send_json({"type": "join", "conv_id": "office_hours-archived", "is_popup": False, "exercise_id": ex["id"]})
        ws.receive_json()  # history_snapshot — synchronisation point

    resp = client.get(
        f"/exercises/{ex['id']}/session-count",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["active_count"] == 0


def test_session_count_requires_manager(client: TestClient):
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)
    resp = client.get(
        f"/exercises/{ex['id']}/session-count",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 403


def test_session_count_returns_404_for_unknown_exercise(client: TestClient):
    token = _manager_token(client)
    resp = client.get(
        "/exercises/9999/session-count",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# PUT /exercises/{id} — sessions are kept by default, reset on request
# ---------------------------------------------------------------------------


def _active_count(client: TestClient, token: str, exercise_id: int) -> int:
    return client.get(
        f"/exercises/{exercise_id}/session-count",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["active_count"]


def test_put_exercise_keeps_active_sessions_by_default(client: TestClient):
    """The whole point of the changelog work: fixing a typo must not cost every
    student their conversation."""
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)

    _join_ws(client, "office_hours-kept", user_token, ex["id"])
    assert _active_count(client, token, ex["id"]) == 1

    resp = client.put(
        f"/exercises/{ex['id']}",
        json={"title": "Updated Title"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    assert _active_count(client, token, ex["id"]) == 1


def test_put_exercise_archives_active_sessions_when_asked(client: TestClient):
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)

    _join_ws(client, "office_hours-will-be-archived", user_token, ex["id"])
    assert _active_count(client, token, ex["id"]) == 1

    resp = client.put(
        f"/exercises/{ex['id']}",
        json={
            "title": "Updated Title",
            "reset_sessions": True,
            "changelog_student_note": "Reworded the brief — please start again.",
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    assert _active_count(client, token, ex["id"]) == 0


def test_put_exercise_summarises_sessions_it_archives(client: TestClient):
    """A manager edit must not silently destroy a session's learning evidence.

    Archiving removes the session from the backstop sweep's window
    (`list_sessions_with_unsummarised_messages` filters on `archived = 0`), so
    whatever the pipeline had not yet extracted is unreachable for good. The
    student's own restart already summarises before archiving; the manager's
    edit must do the same.
    """
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)

    _join_ws(client, "office_hours-needs-summary", user_token, ex["id"])

    with patch.object(
        client.app.state.chat_service, "maybe_run_pipeline", new=AsyncMock()
    ) as pipeline:
        resp = client.put(
            f"/exercises/{ex['id']}",
            json={
                "title": "Updated Title",
                "reset_sessions": True,
                "changelog_student_note": "Please start again.",
            },
            headers={"Authorization": f"Bearer {token}"},
        )

    assert resp.status_code == 200
    pipeline.assert_called_once()
    assert pipeline.call_args.args[0] == "office_hours-needs-summary"
    assert pipeline.call_args.args[2] is client.app.state.summarizer


def test_put_exercise_that_keeps_sessions_runs_no_pipeline(client: TestClient):
    """Nothing is archived, so nothing needs saving from the sweep — and
    summarising every kept session on every save would bill for nothing."""
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)
    _join_ws(client, "office_hours-kept", user_token, ex["id"])

    with patch.object(
        client.app.state.chat_service, "maybe_run_pipeline", new=AsyncMock()
    ) as pipeline:
        resp = client.put(
            f"/exercises/{ex['id']}",
            json={"title": "Updated Title"},
            headers={"Authorization": f"Bearer {token}"},
        )

    assert resp.status_code == 200
    pipeline.assert_not_called()


def test_put_exercise_with_no_active_sessions_runs_no_pipeline(client: TestClient):
    token = _manager_token(client)
    ex = _create_exercise(client, token)

    with patch.object(
        client.app.state.chat_service, "maybe_run_pipeline", new=AsyncMock()
    ) as pipeline:
        resp = client.put(
            f"/exercises/{ex['id']}",
            json={"title": "Updated Title", "reset_sessions": True},
            headers={"Authorization": f"Bearer {token}"},
        )

    assert resp.status_code == 200
    pipeline.assert_not_called()


def test_reset_without_a_student_note_is_rejected(client: TestClient):
    """A forced reset with no explanation leaves the student staring at a blank
    transcript with nothing to read."""
    token = _manager_token(client)
    user_token = _user_token(client)
    ex = _create_exercise(client, token)
    _join_ws(client, "office_hours-needs-note", user_token, ex["id"])

    resp = client.put(
        f"/exercises/{ex['id']}",
        json={"title": "Updated Title", "reset_sessions": True},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 422
    assert "note to students" in resp.json()["detail"].lower()
    # The save is refused whole — no half-applied edit.
    assert _active_count(client, token, ex["id"]) == 1


def test_reset_with_no_sessions_to_reset_needs_no_note(client: TestClient):
    """Nobody is losing anything, so there is nothing to explain."""
    token = _manager_token(client)
    ex = _create_exercise(client, token)

    resp = client.put(
        f"/exercises/{ex['id']}",
        json={"title": "Updated Title", "reset_sessions": True},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# ChatService.notify_exercise_reset (unit-level)
# ---------------------------------------------------------------------------


def _make_exercise(exercise_id: int = 1) -> Exercise:
    return Exercise(
        id=exercise_id,
        kind="ta_office_hours",
        title="Test",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2024-01-01T00:00:00",
        updated_at="2024-01-01T00:00:00",
        mode=None,
        focus=None,
        starter_code=None,
        starter_code_language=None,
    )


class FakeRepo(ConversationRepository):
    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}
        self._snapshots: dict[str, tuple[str, str]] = {}
        self._archived: dict[str, bool] = {}

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        if conv_id not in self._sessions:
            self._sessions[conv_id] = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id,
                user_id=user_id, created_at="2024-01-01T00:00:00"
            )
        return self._sessions[conv_id]

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content):
        m = Message(role=role, content=content, ts="2024-01-01T00:00:00")
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id):
        self._messages.pop(conv_id, None)

    async def save_code_snapshot(self, conv_id, language, content):
        self._snapshots[conv_id] = (language, content)

    async def get_code_snapshot(self, conv_id):
        return self._snapshots.get(conv_id)

    async def set_session_exercise(self, conv_id, exercise_id):
        pass

    async def archive_session(self, conv_id):
        self._archived[conv_id] = True

    async def get_active_sessions_for_exercise(self, exercise_id):
        return []


class FakeRunner:
    async def run(self, script, language, args=""):
        return RunResult(stdout="ok", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service() -> tuple[ChatService, FakeRepo, ConnectionManager]:
    prompts_dir = Path(__file__).resolve().parents[1] / "prompts"
    repo = FakeRepo()
    conn_manager = ConnectionManager()
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value="{}")

    service = ChatService(
        repo=repo,
        llm=llm,
        runner=FakeRunner(),
        prompt_loader=PromptLoader(prompts_dir),
        personas=build_default_registry(),
        conn_manager=conn_manager,
    )
    return service, repo, conn_manager


async def test_notify_exercise_reset_sends_to_the_named_sessions() -> None:
    service, repo, conn_manager = _make_service()
    ws = FakeWS()
    conn_manager.register("office_hours-abc", ws)

    await service.notify_exercise_reset(["office_hours-abc"])

    types = [m["type"] for m in ws.sent]
    assert "exercise_reset" in types


async def test_notify_exercise_reset_message_has_expected_content() -> None:
    service, repo, conn_manager = _make_service()
    ws = FakeWS()
    conn_manager.register("office_hours-abc", ws)

    await service.notify_exercise_reset(["office_hours-abc"])

    reset_msgs = [m for m in ws.sent if m["type"] == "exercise_reset"]
    assert len(reset_msgs) == 1
    assert reset_msgs[0]["message"]  # non-empty


async def test_notify_exercise_reset_leaves_unnamed_sessions_alone() -> None:
    """The caller scopes the notice: a TA edit reaches one topic's sessions and
    must say nothing at all to the rest."""
    service, repo, conn_manager = _make_service()
    told, untold = FakeWS(), FakeWS()
    conn_manager.register("office_hours-told", told)
    conn_manager.register("office_hours-untold", untold)

    await service.notify_exercise_reset(["office_hours-told"])

    assert any(m["type"] == "exercise_reset" for m in told.sent)
    assert not any(m["type"] == "exercise_reset" for m in untold.sent)


async def test_notify_exercise_reset_sends_to_every_named_session() -> None:
    service, repo, conn_manager = _make_service()
    ws1, ws2, ws3 = FakeWS(), FakeWS(), FakeWS()
    conn_manager.register("office_hours-s1", ws1)
    conn_manager.register("office_hours-s2", ws2)
    conn_manager.register("office_hours-s3", ws3)

    await service.notify_exercise_reset(["office_hours-s1", "office_hours-s2"])

    assert any(m["type"] == "exercise_reset" for m in ws1.sent)
    assert any(m["type"] == "exercise_reset" for m in ws2.sent)
    assert not any(m["type"] == "exercise_reset" for m in ws3.sent)


async def test_notify_exercise_updated_carries_the_severity() -> None:
    """The kept-session counterpart: a notice, not an eviction."""
    service, repo, conn_manager = _make_service()
    ws = FakeWS()
    conn_manager.register("office_hours-kept", ws)

    await service.notify_exercise_updated(["office_hours-kept"], severity="cosmetic")

    updated = [m for m in ws.sent if m["type"] == "exercise_updated"]
    assert len(updated) == 1
    assert updated[0]["severity"] == "cosmetic"


async def test_notify_exercise_updated_sends_nothing_for_an_empty_list() -> None:
    service, repo, conn_manager = _make_service()
    ws = FakeWS()
    conn_manager.register("office_hours-kept", ws)

    await service.notify_exercise_updated([])

    assert ws.sent == []
