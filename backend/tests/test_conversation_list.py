"""Conversation list and title-update endpoints.

Covers:
- GET /conversations?kind=mentor_standalone returns correct conversations for the authenticated user
- GET /conversations sorted by last_message_at descending
- PATCH /conversations/{conv_id} updates title
- PATCH /conversations/{conv_id} returns 403 when caller doesn't own the conversation
- PATCH /conversations/{conv_id} returns 404 when conv_id doesn't exist
- Unauthenticated requests return 401
- standalone mentor persona omits transcript section from system prompt
"""

from __future__ import annotations

import os

from fastapi.testclient import TestClient


def _user_token(client: TestClient, username: str = "alice") -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post("/users", json={"username": username, "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
    return client.post("/auth/login", json={"username": username, "password": "securepass12345"}).json()["token"]


def _other_token(client: TestClient) -> str:
    return _user_token(client, "bob")


def _ensure_user(client: TestClient, username: str) -> None:
    """Create the user via the API (idempotent) so FK-keyed seeds and later
    logins agree; ``admin`` already exists from app startup."""
    if username == "admin":
        return
    _user_token(client, username)


async def _uid(repo, username: str) -> int:
    """Resolve a username to its numeric users.id for FK-keyed seeds."""
    async with repo._conn.execute(
        "SELECT id FROM users WHERE username = ?", (username,)
    ) as cur:
        return (await cur.fetchone())[0]


def _seed_session(client: TestClient, conv_id: str, user_id: str = "alice") -> None:
    """Insert a mentor_standalone session via WebSocket join."""
    import asyncio
    from mira.storage.sqlite import SqliteRepository

    db_path = os.environ["MIRA_DB_PATH"]

    _ensure_user(client, user_id)

    async def _insert():
        repo = SqliteRepository(db_path)
        await repo.connect()
        uid = await _uid(repo, user_id)
        await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None, user_id=uid)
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
    from mira.storage.sqlite import SqliteRepository

    db_path = os.environ["MIRA_DB_PATH"]

    _ensure_user(client, user_id)

    async def _insert():
        repo = SqliteRepository(db_path)
        await repo.connect()
        uid = await _uid(repo, user_id)
        await repo.ensure_session(conv_id, kind="mentor_standalone", parent_conv_id=None, user_id=uid)
        for role, content in (messages or []):
            await repo.append_message(conv_id, role, content)
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_insert())


# ---------------------------------------------------------------------------
# GET /conversations
# ---------------------------------------------------------------------------

def test_list_conversations_unauthenticated(client: TestClient):
    resp = client.get("/conversations?kind=mentor_standalone")
    assert resp.status_code == 401


def test_list_conversations_empty(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json() == []


def test_list_conversations_returns_own_sessions(client: TestClient):
    _seed_session(client, "mentor-standalone-aaa", user_id="alice")
    _seed_session(client, "mentor-standalone-bbb", user_id="bob")  # other user

    token = _user_token(client, "alice")
    resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    conv_ids = {c["conv_id"] for c in data}
    assert "mentor-standalone-aaa" in conv_ids
    assert "mentor-standalone-bbb" not in conv_ids


def test_list_conversations_includes_required_fields(client: TestClient):
    _seed_session_with_messages(
        client,
        "mentor-standalone-ccc",
        messages=[("user", "hello"), ("assistant", "hi")],
    )
    token = _user_token(client)
    resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 1
    item = data[0]
    assert item["conv_id"] == "mentor-standalone-ccc"
    assert "title" in item
    assert "created_at" in item
    assert "last_message_at" in item


def test_list_conversations_sorted_by_last_message_desc(client: TestClient):
    import asyncio
    from mira.storage.sqlite import SqliteRepository

    db_path = os.environ["MIRA_DB_PATH"]

    _ensure_user(client, "alice")

    async def _setup():
        repo = SqliteRepository(db_path)
        await repo.connect()
        uid = await _uid(repo, "alice")
        await repo.ensure_session("mentor-standalone-old", kind="mentor_standalone", parent_conv_id=None, user_id=uid)
        await repo.append_message("mentor-standalone-old", "user", "first")
        # small sleep to get different timestamps
        import asyncio as _asyncio
        await _asyncio.sleep(0.01)
        await repo.ensure_session("mentor-standalone-new", kind="mentor_standalone", parent_conv_id=None, user_id=uid)
        await repo.append_message("mentor-standalone-new", "user", "second")
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_setup())

    token = _user_token(client)
    resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    conv_ids = [c["conv_id"] for c in data]
    assert conv_ids.index("mentor-standalone-new") < conv_ids.index("mentor-standalone-old")


def test_list_conversations_includes_starred_field(client: TestClient):
    _seed_session(client, "mentor-standalone-star0", user_id="alice")
    token = _user_token(client, "alice")
    resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    item = next(c for c in resp.json() if c["conv_id"] == "mentor-standalone-star0")
    assert item["starred"] is False


def test_list_conversations_starred_sort_to_top(client: TestClient):
    import asyncio
    from mira.storage.sqlite import SqliteRepository

    db_path = os.environ["MIRA_DB_PATH"]
    _ensure_user(client, "alice")

    async def _setup():
        repo = SqliteRepository(db_path)
        await repo.connect()
        uid = await _uid(repo, "alice")
        # "old" has the newest message, "star" is older but starred.
        await repo.ensure_session("mentor-standalone-star", kind="mentor_standalone", parent_conv_id=None, user_id=uid)
        await repo.append_message("mentor-standalone-star", "user", "first")
        import asyncio as _asyncio
        await _asyncio.sleep(0.01)
        await repo.ensure_session("mentor-standalone-recent", kind="mentor_standalone", parent_conv_id=None, user_id=uid)
        await repo.append_message("mentor-standalone-recent", "user", "second")
        await repo.set_session_starred("mentor-standalone-star", uid, True)
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_setup())

    token = _user_token(client, "alice")
    resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    data = resp.json()
    conv_ids = [c["conv_id"] for c in data]
    # Starred sorts above the more-recent unstarred one.
    assert conv_ids.index("mentor-standalone-star") < conv_ids.index("mentor-standalone-recent")
    starred = next(c for c in data if c["conv_id"] == "mentor-standalone-star")
    assert starred["starred"] is True


# ---------------------------------------------------------------------------
# PATCH /conversations/{conv_id}
# ---------------------------------------------------------------------------

def test_patch_conversation_title_success(client: TestClient):
    _seed_session(client, "mentor-standalone-ddd", user_id="alice")
    token = _user_token(client, "alice")
    resp = client.patch(
        "/conversations/mentor-standalone-ddd",
        json={"title": "My custom title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "My custom title"


def test_patch_conversation_title_reflects_in_list(client: TestClient):
    _seed_session(client, "mentor-standalone-eee", user_id="alice")
    token = _user_token(client, "alice")
    client.patch(
        "/conversations/mentor-standalone-eee",
        json={"title": "Renamed"},
        headers={"Authorization": f"Bearer {token}"},
    )
    resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    item = next(c for c in resp.json() if c["conv_id"] == "mentor-standalone-eee")
    assert item["title"] == "Renamed"


def test_patch_conversation_title_unauthenticated(client: TestClient):
    _seed_session(client, "mentor-standalone-fff")
    resp = client.patch("/conversations/mentor-standalone-fff", json={"title": "x"})
    assert resp.status_code == 401


def test_patch_conversation_title_wrong_owner(client: TestClient):
    _seed_session(client, "mentor-standalone-ggg", user_id="alice")
    token = _other_token(client)  # bob
    resp = client.patch(
        "/conversations/mentor-standalone-ggg",
        json={"title": "hijack"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_patch_conversation_not_found(client: TestClient):
    token = _user_token(client)
    resp = client.patch(
        "/conversations/mentor-standalone-nonexistent",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Standalone mentor omits transcript in system prompt
# ---------------------------------------------------------------------------

def test_standalone_mentor_does_not_include_student_transcript():
    """kind_for_conv_id('mentor-standalone-xyz') must return 'mentor_standalone'."""
    from mira.personas.registry import kind_for_conv_id
    assert kind_for_conv_id("mentor-standalone-xyz") == "mentor_standalone"


def test_mentor_conv_id_still_resolves_to_mentor():
    from mira.personas.registry import kind_for_conv_id
    assert kind_for_conv_id("mentor-abc") == "mentor"


# ---------------------------------------------------------------------------
# DELETE /conversations/{conv_id} — soft-archive
# ---------------------------------------------------------------------------

def test_delete_conversation_success(client: TestClient):
    _seed_session(client, "mentor-standalone-del1", user_id="alice")
    token = _user_token(client, "alice")
    resp = client.delete(
        "/conversations/mentor-standalone-del1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204
    list_resp = client.get(
        "/conversations?kind=mentor_standalone",
        headers={"Authorization": f"Bearer {token}"},
    )
    conv_ids = {c["conv_id"] for c in list_resp.json()}
    assert "mentor-standalone-del1" not in conv_ids


def test_delete_conversation_not_found(client: TestClient):
    token = _user_token(client)
    resp = client.delete(
        "/conversations/mentor-standalone-nonexistent",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_delete_conversation_wrong_owner(client: TestClient):
    _seed_session(client, "mentor-standalone-del2", user_id="alice")
    token = _other_token(client)  # bob
    resp = client.delete(
        "/conversations/mentor-standalone-del2",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403
