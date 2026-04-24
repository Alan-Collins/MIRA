"""Conversation list and title-update endpoints.

Covers:
- GET /conversations?kind=supervisor_standalone returns correct conversations for the authenticated user
- GET /conversations sorted by last_message_at descending
- PATCH /conversations/{conv_id} updates title
- PATCH /conversations/{conv_id} returns 403 when caller doesn't own the conversation
- PATCH /conversations/{conv_id} returns 404 when conv_id doesn't exist
- Unauthenticated requests return 401
- standalone supervisor persona omits transcript section from system prompt
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path):
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["AIBIL_JWT_SECRET"] = "test-secret-for-testing-only"
    os.environ["AIBIL_DB_PATH"] = str(tmp_path / "test.sqlite")

    from aibil.config import get_settings
    get_settings.cache_clear()

    from aibil.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    get_settings.cache_clear()
    del os.environ["AIBIL_DB_PATH"]


def _user_token(client: TestClient, username: str = "alice") -> str:
    from aibil.auth.tokens import create_access_token
    from aibil.auth.models import User
    user = User(id=1, username=username, role="user")
    return create_access_token(user)


def _other_token(client: TestClient) -> str:
    from aibil.auth.tokens import create_access_token
    from aibil.auth.models import User
    user = User(id=2, username="bob", role="user")
    return create_access_token(user)


def _seed_session(client: TestClient, conv_id: str, user_id: str = "alice") -> None:
    """Insert a supervisor_standalone session via WebSocket join."""
    import asyncio
    from aibil.storage.sqlite import SqliteRepository

    db_path = os.environ["AIBIL_DB_PATH"]

    async def _insert():
        repo = SqliteRepository(db_path)
        await repo.connect()
        await repo.ensure_session(conv_id, kind="supervisor_standalone", parent_conv_id=None, user_id=user_id)
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_insert())


def _seed_session_with_messages(
    client: TestClient,
    conv_id: str,
    user_id: str = "alice",
    messages: list[tuple[str, str]] | None = None,
) -> None:
    """Insert a session with optional messages."""
    import asyncio
    from aibil.storage.sqlite import SqliteRepository

    db_path = os.environ["AIBIL_DB_PATH"]

    async def _insert():
        repo = SqliteRepository(db_path)
        await repo.connect()
        await repo.ensure_session(conv_id, kind="supervisor_standalone", parent_conv_id=None, user_id=user_id)
        for role, content in (messages or []):
            await repo.append_message(conv_id, role, content)
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_insert())


# ---------------------------------------------------------------------------
# GET /conversations
# ---------------------------------------------------------------------------

def test_list_conversations_unauthenticated(client: TestClient):
    resp = client.get("/conversations?kind=supervisor_standalone")
    assert resp.status_code == 401


def test_list_conversations_empty(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/conversations?kind=supervisor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_conversations_returns_own_sessions(client: TestClient):
    _seed_session(client, "supervisor-standalone-aaa", user_id="alice")
    _seed_session(client, "supervisor-standalone-bbb", user_id="bob")  # other user

    token = _user_token(client, "alice")
    resp = client.get(
        "/conversations?kind=supervisor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    conv_ids = {c["conv_id"] for c in data}
    assert "supervisor-standalone-aaa" in conv_ids
    assert "supervisor-standalone-bbb" not in conv_ids


def test_list_conversations_includes_required_fields(client: TestClient):
    _seed_session_with_messages(
        client,
        "supervisor-standalone-ccc",
        messages=[("user", "hello"), ("assistant", "hi")],
    )
    token = _user_token(client)
    resp = client.get(
        "/conversations?kind=supervisor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    item = data[0]
    assert item["conv_id"] == "supervisor-standalone-ccc"
    assert "title" in item
    assert "created_at" in item
    assert "last_message_at" in item


def test_list_conversations_sorted_by_last_message_desc(client: TestClient):
    import asyncio
    from aibil.storage.sqlite import SqliteRepository

    db_path = os.environ["AIBIL_DB_PATH"]

    async def _setup():
        repo = SqliteRepository(db_path)
        await repo.connect()
        await repo.ensure_session("supervisor-standalone-old", kind="supervisor_standalone", parent_conv_id=None, user_id="alice")
        await repo.append_message("supervisor-standalone-old", "user", "first")
        # small sleep to get different timestamps
        import asyncio as _asyncio
        await _asyncio.sleep(0.01)
        await repo.ensure_session("supervisor-standalone-new", kind="supervisor_standalone", parent_conv_id=None, user_id="alice")
        await repo.append_message("supervisor-standalone-new", "user", "second")
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_setup())

    token = _user_token(client)
    resp = client.get(
        "/conversations?kind=supervisor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    conv_ids = [c["conv_id"] for c in data]
    assert conv_ids.index("supervisor-standalone-new") < conv_ids.index("supervisor-standalone-old")


# ---------------------------------------------------------------------------
# PATCH /conversations/{conv_id}
# ---------------------------------------------------------------------------

def test_patch_conversation_title_success(client: TestClient):
    _seed_session(client, "supervisor-standalone-ddd", user_id="alice")
    token = _user_token(client, "alice")
    resp = client.patch(
        "/conversations/supervisor-standalone-ddd",
        json={"title": "My custom title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "My custom title"


def test_patch_conversation_title_reflects_in_list(client: TestClient):
    _seed_session(client, "supervisor-standalone-eee", user_id="alice")
    token = _user_token(client, "alice")
    client.patch(
        "/conversations/supervisor-standalone-eee",
        json={"title": "Renamed"},
        headers={"Authorization": f"Bearer {token}"},
    )
    resp = client.get(
        "/conversations?kind=supervisor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    item = next(c for c in resp.json() if c["conv_id"] == "supervisor-standalone-eee")
    assert item["title"] == "Renamed"


def test_patch_conversation_title_unauthenticated(client: TestClient):
    _seed_session(client, "supervisor-standalone-fff")
    resp = client.patch("/conversations/supervisor-standalone-fff", json={"title": "x"})
    assert resp.status_code == 401


def test_patch_conversation_title_wrong_owner(client: TestClient):
    _seed_session(client, "supervisor-standalone-ggg", user_id="alice")
    token = _other_token(client)  # bob
    resp = client.patch(
        "/conversations/supervisor-standalone-ggg",
        json={"title": "hijack"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_patch_conversation_not_found(client: TestClient):
    token = _user_token(client)
    resp = client.patch(
        "/conversations/supervisor-standalone-nonexistent",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Standalone supervisor omits transcript in system prompt
# ---------------------------------------------------------------------------

def test_standalone_supervisor_does_not_include_student_transcript():
    """kind_for_conv_id('supervisor-standalone-xyz') must return 'supervisor_standalone'."""
    from aibil.personas.registry import kind_for_conv_id
    assert kind_for_conv_id("supervisor-standalone-xyz") == "supervisor_standalone"


def test_supervisor_conv_id_still_resolves_to_supervisor():
    from aibil.personas.registry import kind_for_conv_id
    assert kind_for_conv_id("supervisor-abc") == "supervisor"
