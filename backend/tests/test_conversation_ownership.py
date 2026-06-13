"""Tests for WebSocket conv_id ownership enforcement and POST /conversations endpoint.

Covers:
- POST /conversations returns a server-generated conv_id with correct prefix
- POST /conversations requires authentication
- chat_message on a foreign conv_id is silently dropped (no message appended)
- run_code on a foreign conv_id is silently dropped (no execution)
- Mentor popup with a foreign parent_conv_id is rejected
- get_session_owner returns the stored username
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient

from mira.auth.models import UserRef
from mira.orchestration.chat_service import ChatService
from mira.personas.prompt_loader import PromptLoader
from mira.personas.registry import build_default_registry
from mira.storage.base import Message, Session
from mira.storage.sqlite import SqliteRepository
from mira.ws.connection_manager import ConnectionManager

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


# ---------------------------------------------------------------------------
# Shared fakes for unit tests
# ---------------------------------------------------------------------------


class FakeRepo:
    """In-memory repository with ownership tracking."""

    def __init__(self) -> None:
        self._sessions: dict[str, Session] = {}
        self._messages: dict[str, list[Message]] = {}

    def seed_session(self, conv_id: str, kind: str, user_id: str | None) -> None:
        self._sessions[conv_id] = Session(
            conv_id=conv_id, kind=kind, user_id=user_id, created_at="t"
        )

    async def ensure_session(self, conv_id, kind, parent_conv_id=None, user_id=None):
        if conv_id not in self._sessions:
            s = Session(
                conv_id=conv_id, kind=kind, parent_conv_id=parent_conv_id,
                user_id=user_id, created_at="t",
            )
            self._sessions[conv_id] = s
        return self._sessions[conv_id]

    async def get_session(self, conv_id):
        return self._sessions.get(conv_id)

    async def get_session_owner(self, conv_id: str) -> str | None:
        session = self._sessions.get(conv_id)
        return session.user_id if session else None

    async def list_messages(self, conv_id):
        return list(self._messages.get(conv_id, []))

    async def append_message(self, conv_id, role, content, hidden=False):
        m = Message(role=role, content=content, ts="t", hidden=hidden)
        self._messages.setdefault(conv_id, []).append(m)
        return m

    async def clear_messages(self, conv_id):
        self._messages.pop(conv_id, None)

    async def save_code_snapshot(self, conv_id, language, content): pass
    async def get_code_snapshot(self, conv_id): return None
    async def set_session_exercise(self, conv_id, exercise_id): pass
    async def archive_session(self, conv_id, reason): pass
    async def get_active_sessions_for_exercise(self, exercise_id): return []
    async def list_conversations(self, kind, user_id): return []
    async def set_conversation_title(self, conv_id, title): pass
    async def update_conversation_title(self, conv_id, title, user_id): return False
    async def has_any_mentor_messages(self, user_id): return False


class FakeRunner:
    def __init__(self) -> None:
        self.run_calls: list[tuple] = []

    async def run(self, script, language, args=""):
        from mira.execution.types import RunResult
        self.run_calls.append((script, language))
        return RunResult(stdout="ok", stderr="", exit_code=0)


class FakeWS:
    def __init__(self) -> None:
        self.sent: list[dict[str, Any]] = []
        from unittest.mock import MagicMock
        self.app = MagicMock()
        self.app.state.summarizer = None

    async def send_json(self, data: dict[str, Any]) -> None:
        self.sent.append(data)


def _make_service(repo: FakeRepo) -> ChatService:
    llm = AsyncMock()
    llm.complete = AsyncMock(return_value='{"response_message": "hi", "code": {}}')
    llm.complete_with_tools = AsyncMock(return_value="Hello!")
    runner = FakeRunner()
    return ChatService(
        repo=repo,
        llm=llm,
        runner=runner,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
    )


# ---------------------------------------------------------------------------
# Unit tests: ownership enforcement in ChatService
# ---------------------------------------------------------------------------


async def test_chat_message_blocked_for_non_owner():
    """on_chat_message must silently drop the frame if the caller is not the owner."""
    repo = FakeRepo()
    repo.seed_session("mentor-standalone-alice", "mentor_standalone", user_id=1)
    svc = _make_service(repo)

    # Bob tries to chat on alice's session
    await svc.on_chat_message(conv_id="mentor-standalone-alice", content="hi", user=UserRef(id=2, username="bob"))

    messages = await repo.list_messages("mentor-standalone-alice")
    assert messages == [], "no message should be appended when ownership check fails"


async def test_chat_message_allowed_for_owner():
    """on_chat_message must proceed when the caller is the owner."""
    repo = FakeRepo()
    repo.seed_session("mentor-standalone-alice", "mentor_standalone", user_id=1)
    svc = _make_service(repo)

    await svc.on_chat_message(conv_id="mentor-standalone-alice", content="hello", user=UserRef(id=1, username="alice"))

    messages = await repo.list_messages("mentor-standalone-alice")
    user_msgs = [m for m in messages if m.role == "user"]
    assert len(user_msgs) == 1
    assert user_msgs[0].content == "hello"


async def test_run_code_blocked_for_non_owner():
    """on_run_code must silently drop the frame if the caller is not the owner."""
    repo = FakeRepo()
    repo.seed_session("pair-alice", "pair_coder", user_id=1)
    runner = FakeRunner()
    svc = ChatService(
        repo=repo,
        llm=AsyncMock(),
        runner=runner,
        prompt_loader=PromptLoader(PROMPTS_DIR),
        personas=build_default_registry(),
        conn_manager=ConnectionManager(),
    )

    await svc.on_run_code(conv_id="pair-alice", language="python", content="print(1)", user=UserRef(id=2, username="bob"))

    assert runner.run_calls == [], "code runner must not be invoked when ownership check fails"


async def test_ownership_check_mentor_popup_blocked_on_foreign_parent():
    """on_chat_message on a mentor popup whose parent is owned by another user must be blocked."""
    repo = FakeRepo()
    # alice's student session
    repo.seed_session("office_hours-alice", "student", user_id=1)
    # bob creates a mentor popup whose parent is alice's student session
    repo.seed_session("mentor-bob", "mentor", user_id=2)
    repo._sessions["mentor-bob"] = Session(
        conv_id="mentor-bob", kind="mentor", parent_conv_id="office_hours-alice",
        user_id=2, created_at="t",
    )
    svc = _make_service(repo)

    # Bob sends a chat message on his mentor popup, but the parent belongs to alice
    await svc.on_chat_message(conv_id="mentor-bob", content="hi", user=UserRef(id=2, username="bob"))

    messages = await repo.list_messages("mentor-bob")
    assert messages == [], "message should be blocked when parent is owned by a different user"


# ---------------------------------------------------------------------------
# Unit tests: ownership enforcement in on_join
# ---------------------------------------------------------------------------


async def test_join_blocked_for_non_owner():
    """on_join must not send history (and must return False) for a foreign conv_id."""
    repo = FakeRepo()
    repo.seed_session("mentor-standalone-alice", "mentor_standalone", user_id=1)
    await repo.append_message("mentor-standalone-alice", "user", "private question")
    svc = _make_service(repo)
    ws = FakeWS()

    joined = await svc.on_join(
        conv_id="mentor-standalone-alice", is_popup=False, parent_conv_id=None,
        user=UserRef(id=2, username="bob"), ws=ws,
    )

    assert joined is False
    snapshot_types = [m.get("type") for m in ws.sent]
    assert "history_snapshot" not in snapshot_types, "history must not leak to non-owner"


async def test_join_allowed_for_owner():
    repo = FakeRepo()
    repo.seed_session("mentor-standalone-alice", "mentor_standalone", user_id=1)
    await repo.append_message("mentor-standalone-alice", "user", "hello")
    svc = _make_service(repo)
    ws = FakeWS()

    joined = await svc.on_join(
        conv_id="mentor-standalone-alice", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws,
    )

    assert joined is True
    assert any(m.get("type") == "history_snapshot" for m in ws.sent)


async def test_join_allowed_for_unowned_legacy_session():
    """Sessions without a recorded owner stay joinable (legacy/test paths)."""
    repo = FakeRepo()
    repo.seed_session("pair-legacy", "pair_coder", user_id=None)
    await repo.append_message("pair-legacy", "user", "hi")
    svc = _make_service(repo)
    ws = FakeWS()

    joined = await svc.on_join(
        conv_id="pair-legacy", is_popup=False, parent_conv_id=None,
        user=UserRef(id=2, username="bob"), ws=ws,
    )

    assert joined is True


async def test_join_new_session_succeeds_and_records_owner():
    repo = FakeRepo()
    svc = _make_service(repo)
    ws = FakeWS()

    joined = await svc.on_join(
        conv_id="pair-fresh", is_popup=False, parent_conv_id=None,
        user=UserRef(id=1, username="alice"), ws=ws,
    )

    assert joined is True
    assert await repo.get_session_owner("pair-fresh") == 1


async def test_join_popup_blocked_for_foreign_parent():
    """Joining a popup whose parent belongs to another user must be rejected."""
    repo = FakeRepo()
    repo.seed_session("office_hours-alice", "student", user_id=1)
    svc = _make_service(repo)
    ws = FakeWS()

    joined = await svc.on_join(
        conv_id="mentor-bobpopup", is_popup=True, parent_conv_id="office_hours-alice",
        user=UserRef(id=2, username="bob"), ws=ws,
    )

    assert joined is False
    assert not any(m.get("type") == "history_snapshot" for m in ws.sent)


async def test_handler_join_does_not_register_socket_for_non_owner():
    """The WS handler must not register the socket (no live broadcasts) on a failed join."""
    from mira.ws.handler import WSHandler

    repo = FakeRepo()
    repo.seed_session("mentor-standalone-alice", "mentor_standalone", user_id=1)
    svc = _make_service(repo)
    conns = ConnectionManager()
    handler = WSHandler(chat_service=svc, conn_manager=conns)
    ws = FakeWS()

    result = await handler.dispatch(
        ws,
        {"type": "join", "conv_id": "mentor-standalone-alice"},
        user=UserRef(id=2, username="bob"),
    )

    assert result is None, "dispatch must not report the conv as joined"
    assert conns.connections("mentor-standalone-alice") == set()
    assert any(m.get("type") == "system" for m in ws.sent), "user should see an access notice"


async def test_handler_join_registers_socket_for_owner():
    from mira.ws.handler import WSHandler

    repo = FakeRepo()
    repo.seed_session("mentor-standalone-alice", "mentor_standalone", user_id=1)
    await repo.append_message("mentor-standalone-alice", "user", "hi")
    svc = _make_service(repo)
    conns = ConnectionManager()
    handler = WSHandler(chat_service=svc, conn_manager=conns)
    ws = FakeWS()

    result = await handler.dispatch(
        ws,
        {"type": "join", "conv_id": "mentor-standalone-alice"},
        user=UserRef(id=1, username="alice"),
    )

    assert result == "mentor-standalone-alice"
    assert ws in conns.connections("mentor-standalone-alice")


# ---------------------------------------------------------------------------
# Unit test: preferred name uses the numeric user id (not int(username))
# ---------------------------------------------------------------------------


class FakeUserRepo:
    def __init__(self) -> None:
        self.calls: list[int] = []

    async def get_preferred_name(self, user_id: int) -> str | None:
        self.calls.append(user_id)
        return "Ali" if user_id == 7 else None


async def test_mentor_join_fetches_preferred_name_with_numeric_user_id():
    """Non-numeric usernames must not break preferred-name loading on join."""
    repo = FakeRepo()
    repo.seed_session("mentor-standalone-x", "mentor_standalone", user_id=7)
    await repo.append_message("mentor-standalone-x", "user", "hi")
    svc = _make_service(repo)
    user_repo = FakeUserRepo()
    svc._user_repo = user_repo
    ws = FakeWS()

    await svc.on_join(
        conv_id="mentor-standalone-x", is_popup=False, parent_conv_id=None,
        user=UserRef(id=7, username="alice"), ws=ws,
    )

    assert user_repo.calls == [7], "lookup must use the numeric DB id, not int(username)"
    assert svc._session_preferred_name["mentor-standalone-x"] == "Ali"


# ---------------------------------------------------------------------------
# Unit test: SqliteRepository.get_session_owner
# ---------------------------------------------------------------------------


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    from .conftest import seed_users
    await seed_users(r._conn, (1, "alice"))
    try:
        yield r
    finally:
        await r.close()


async def test_get_session_owner_returns_stored_user_id(repo: SqliteRepository):
    await repo.ensure_session("mentor-standalone-x", "mentor_standalone", user_id=1)
    owner = await repo.get_session_owner("mentor-standalone-x")
    assert owner == 1


async def test_get_session_owner_returns_none_for_missing_session(repo: SqliteRepository):
    owner = await repo.get_session_owner("nonexistent-conv")
    assert owner is None


async def test_get_session_owner_returns_none_when_no_user_id(repo: SqliteRepository):
    await repo.ensure_session("office_hours-noowner", "student")
    owner = await repo.get_session_owner("office_hours-noowner")
    assert owner is None


# ---------------------------------------------------------------------------
# Integration test: POST /conversations endpoint
# ---------------------------------------------------------------------------


def _token(client: TestClient, username: str = "alice", role: str = "user") -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    if role == "user":
        client.post("/users", json={"username": username, "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
        return client.post("/auth/login", json={"username": username, "password": "securepass12345"}).json()["token"]
    return mgr_token


def test_create_conversation_unauthenticated(client: TestClient):
    resp = client.post("/conversations", json={"kind": "mentor_standalone"})
    assert resp.status_code == 401


def test_create_conversation_returns_conv_id(client: TestClient):
    token = _token(client)
    resp = client.post(
        "/conversations",
        json={"kind": "mentor_standalone"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "conv_id" in data
    assert data["conv_id"].startswith("mentor-standalone-")


def test_create_conversation_ta_office_hours(client: TestClient):
    token = _token(client)
    resp = client.post(
        "/conversations",
        json={"kind": "ta_office_hours"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["conv_id"].startswith("office_hours-")


def test_create_conversation_pair_coding(client: TestClient):
    token = _token(client)
    resp = client.post(
        "/conversations",
        json={"kind": "pair_coding"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["conv_id"].startswith("pair-")


def test_create_conversation_conv_id_has_entropy(client: TestClient):
    """Two calls must produce different conv_ids (server-generated randomness)."""
    token = _token(client)
    headers = {"Authorization": f"Bearer {token}"}
    id1 = client.post("/conversations", json={"kind": "mentor_standalone"}, headers=headers).json()["conv_id"]
    id2 = client.post("/conversations", json={"kind": "mentor_standalone"}, headers=headers).json()["conv_id"]
    assert id1 != id2


def test_create_conversation_invalid_kind(client: TestClient):
    token = _token(client)
    resp = client.post(
        "/conversations",
        json={"kind": "unknown_kind"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_create_conversation_seeds_session_in_db(client: TestClient):
    """The created conv_id should correspond to a session row owned by the caller."""
    db_path = os.environ["MIRA_DB_PATH"]
    token = _token(client, "alice")
    resp = client.post(
        "/conversations",
        json={"kind": "mentor_standalone"},
        headers={"Authorization": f"Bearer {token}"},
    )
    conv_id = resp.json()["conv_id"]

    async def _check():
        r = SqliteRepository(db_path)
        await r.connect()
        owner = await r.get_session_owner(conv_id)
        async with r._conn.execute(
            "SELECT id FROM users WHERE username = 'alice'"
        ) as cur:
            alice_id = (await cur.fetchone())[0]
        await r.close()
        return owner, alice_id

    owner, alice_id = asyncio.get_event_loop().run_until_complete(_check())
    assert owner == alice_id


def test_manager_assistant_create_requires_manager_role(client: TestClient):
    token = _token(client, "alice", role="user")
    resp = client.post(
        "/conversations",
        json={"kind": "manager_assistant"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_manager_assistant_create_allowed_for_manager(client: TestClient):
    token = _token(client, role="manager")
    resp = client.post(
        "/conversations",
        json={"kind": "manager_assistant"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["conv_id"].startswith("manager-assistant-")


def test_manager_assistant_list_requires_manager_role(client: TestClient):
    token = _token(client, "alice", role="user")
    resp = client.get(
        "/conversations?kind=manager_assistant",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_manager_assistant_list_allowed_for_manager(client: TestClient):
    token = _token(client, role="manager")
    create = client.post(
        "/conversations",
        json={"kind": "manager_assistant"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert create.status_code == 200

    resp = client.get(
        "/conversations?kind=manager_assistant",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    conv_ids = {item["conv_id"] for item in resp.json()}
    assert create.json()["conv_id"] in conv_ids
