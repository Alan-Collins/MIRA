"""Part B: popup-mentor "you consulted your mentor here" marker.

Covers the storage idempotency, the LLM-history exclusion invariant, the popup
join persisting + broadcasting a marker into the parent, and the read-only
popup-transcript fetch route.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from .conftest import seed_users
from mira.orchestration.chat_service import _to_llm_history
from mira.storage.base import POPUP_MARKER_ROLE, Message
from mira.storage.sqlite import SqliteRepository
from mira.orchestration.tools.pair import EDITOR_UNLOCKED_MARKER


def _run(coro):
    """Run a coroutine on a usable loop.

    Other test files call ``asyncio.run()``, which leaves ``get_event_loop()``
    with no current loop for later files (this one sorts after them). Recreate a
    loop when that has happened, and set it current so subsequent async tests in
    the run also have one.
    """
    try:
        loop = asyncio.get_event_loop()
        if loop.is_closed():
            raise RuntimeError
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


# ---------------------------------------------------------------------------
# Storage: append_popup_marker_if_absent
# ---------------------------------------------------------------------------


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, "alice"))
    try:
        yield r
    finally:
        await r.close()


async def test_append_popup_marker_is_idempotent_per_popup(repo: SqliteRepository):
    await repo.ensure_session("office_hours-parent", kind="student", parent_conv_id=None, user_id=1)
    await repo.append_message("office_hours-parent", "assistant", "hello")

    first = await repo.append_popup_marker_if_absent("office_hours-parent", "mentor-pop1")
    assert first is not None
    assert first.role == POPUP_MARKER_ROLE
    assert first.content == "mentor-pop1"

    # Same popup again → no second marker.
    again = await repo.append_popup_marker_if_absent("office_hours-parent", "mentor-pop1")
    assert again is None

    # A different popup → a new marker.
    second = await repo.append_popup_marker_if_absent("office_hours-parent", "mentor-pop2")
    assert second is not None

    markers = [
        m for m in await repo.list_messages("office_hours-parent")
        if m.role == POPUP_MARKER_ROLE
    ]
    assert {m.content for m in markers} == {"mentor-pop1", "mentor-pop2"}


# ---------------------------------------------------------------------------
# LLM history exclusion invariant
# ---------------------------------------------------------------------------


def test_to_llm_history_drops_popup_marker_and_editor_unlocked():
    messages = [
        Message(role="user", content="hi", ts="1", id=1),
        Message(role=POPUP_MARKER_ROLE, content="mentor-pop1", ts="2", id=2),
        Message(role="assistant", content=EDITOR_UNLOCKED_MARKER, ts="3", id=3),
        Message(role="assistant", content="reply", ts="4", id=4),
    ]
    history = _to_llm_history(messages)
    assert history == [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": "reply"},
    ]


def test_to_llm_history_replays_json_row_with_scratchpad_verbatim():
    """A JSON persona's stored reply — including its private scratchpad note —
    must return to the LLM unchanged so the persona remembers its own plan."""
    raw = (
        '{"response_message": "Hmm, looks right to me.",'
        ' "code": {"language": "none", "content": "", "args": ""},'
        ' "scratchpad": "Planted bug in line 3; do not fix it yet."}'
    )
    messages = [
        Message(role="user", content="hi", ts="1", id=1),
        Message(role="assistant", content=raw, ts="2", id=2),
    ]
    history = _to_llm_history(messages)
    assert history[1] == {"role": "assistant", "content": raw}


# ---------------------------------------------------------------------------
# Route: read-only popup transcript
# ---------------------------------------------------------------------------


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]


def _user_token(client: TestClient, username: str = "regular") -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": username, "password": "securepass12345"}
    ).json()["token"]


async def _uid(repo, username: str) -> int:
    async with repo._conn.execute("SELECT id FROM users WHERE username = ?", (username,)) as cur:
        return (await cur.fetchone())[0]


def test_popup_transcript_returns_visible_turns_for_owner(client: TestClient):
    user = _user_token(client)
    repo = client.app.state.repo

    async def seed() -> None:
        uid = await _uid(repo, "regular")
        await repo.ensure_session("mentor-pop-owned", "mentor", parent_conv_id=None, user_id=uid)
        await repo.append_message("mentor-pop-owned", "user", "What is recursion?")
        await repo.append_message("mentor-pop-owned", "assistant", "It calls itself.")
        await repo.append_message("mentor-pop-owned", "assistant", "seed", hidden=True)

    _run(seed())

    resp = client.get(
        "/me/conversations/mentor-pop-owned/messages",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert [(m["role"], m["content"]) for m in data] == [
        ("user", "What is recursion?"),
        ("assistant", "It calls itself."),
    ]


def test_popup_transcript_rejects_non_owner(client: TestClient):
    alice = _user_token(client, "alice")
    bob = _user_token(client, "bob")
    repo = client.app.state.repo

    async def seed() -> None:
        uid = await _uid(repo, "alice")
        await repo.ensure_session("mentor-pop-alice", "mentor", parent_conv_id=None, user_id=uid)

    _run(seed())

    resp = client.get(
        "/me/conversations/mentor-pop-alice/messages",
        headers={"Authorization": f"Bearer {bob}"},
    )
    assert resp.status_code == 403
    assert alice
