"""Exercise history: repo filtering/ordering/star + student & manager routes."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from .conftest import seed_users
from mira.storage.sqlite import SqliteRepository


# ---------------------------------------------------------------------------
# Repository: list_exercise_history + set_session_starred
# ---------------------------------------------------------------------------


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, "alice"), (2, "bob"))
    await r._conn.execute(
        "INSERT INTO exercises (id, kind, title, created_at, updated_at)"
        " VALUES (7, 'ta_office_hours', 'Recursion drills', 'now', 'now')",
    )
    await r._conn.commit()
    try:
        yield r
    finally:
        await r.close()


async def _processed_session(
    repo: SqliteRepository,
    conv_id: str,
    *,
    user_id: int = 1,
    kind: str = "student",
    exercise_id: int | None = 7,
    created_at: str | None = None,
) -> None:
    """Seed a session in the exact shape the summariser leaves on success:
    the watermark advanced past 0 and pipeline_status = 'complete'."""
    await repo.ensure_session(conv_id, kind=kind, parent_conv_id=None, user_id=user_id)
    if exercise_id is not None:
        await repo.set_session_exercise(conv_id, exercise_id)
    await repo.append_message(conv_id, "user", "hi")
    await repo.set_last_summarized_message_id(conv_id, 1)
    await repo.set_pipeline_status(conv_id, "complete")
    if created_at is not None:
        await repo._conn.execute(
            "UPDATE sessions SET created_at = ? WHERE conv_id = ?",
            (created_at, conv_id),
        )
        await repo._conn.commit()


async def test_history_includes_processed_session(repo: SqliteRepository) -> None:
    await _processed_session(repo, "office_hours-a")
    entries = await repo.list_exercise_history("1")
    assert [e.conv_id for e in entries] == ["office_hours-a"]
    assert entries[0].exercise_title == "Recursion drills"
    assert entries[0].title == "Recursion drills"
    assert entries[0].starred is False
    assert entries[0].archived is False


async def test_history_excludes_unprocessed_session(repo: SqliteRepository) -> None:
    await repo.ensure_session("office_hours-b", kind="student", parent_conv_id=None, user_id=1)
    await repo.append_message("office_hours-b", "user", "hi")
    # last_summarized_message_id stays 0 -> not processed
    assert await repo.list_exercise_history("1") == []


async def test_history_includes_completed_status(repo: SqliteRepository) -> None:
    # The real success path leaves pipeline_status='complete' (NOT NULL); make
    # sure that is treated as processed.
    await _processed_session(repo, "office_hours-complete")
    entries = await repo.list_exercise_history("1")
    assert [e.conv_id for e in entries] == ["office_hours-complete"]


async def test_history_excludes_first_run_in_flight(repo: SqliteRepository) -> None:
    # A session being summarised for the first time hasn't advanced the
    # watermark yet, so it must not appear until it has been processed once.
    await repo.ensure_session("office_hours-c", kind="student", parent_conv_id=None, user_id=1)
    await repo.append_message("office_hours-c", "user", "hi")
    await repo.set_pipeline_status("office_hours-c", "running")
    assert await repo.list_exercise_history("1") == []


async def test_history_includes_rerun_of_processed_session(repo: SqliteRepository) -> None:
    # An already-processed session that is currently re-running (new messages)
    # still has valid prior evidence, so it stays visible.
    await _processed_session(repo, "office_hours-rerun")
    await repo.set_pipeline_status("office_hours-rerun", "running")
    entries = await repo.list_exercise_history("1")
    assert [e.conv_id for e in entries] == ["office_hours-rerun"]


async def test_history_excludes_mentor_popup_and_other_users(repo: SqliteRepository) -> None:
    await _processed_session(repo, "mentor-d", kind="mentor", exercise_id=None)
    await _processed_session(repo, "office_hours-e", user_id=2)  # bob
    assert await repo.list_exercise_history("1") == []


async def test_history_includes_archived(repo: SqliteRepository) -> None:
    await _processed_session(repo, "office_hours-f")
    await repo.archive_session("office_hours-f", "user_deleted")
    entries = await repo.list_exercise_history("1")
    assert [e.conv_id for e in entries] == ["office_hours-f"]
    assert entries[0].archived is True


async def test_history_ordered_newest_first(repo: SqliteRepository) -> None:
    await _processed_session(repo, "office_hours-old", created_at="2026-01-01T00:00:00+00:00")
    await _processed_session(repo, "office_hours-new", created_at="2026-06-01T00:00:00+00:00")
    entries = await repo.list_exercise_history("1")
    assert [e.conv_id for e in entries] == ["office_hours-new", "office_hours-old"]


async def test_set_session_starred_round_trip(repo: SqliteRepository) -> None:
    await _processed_session(repo, "office_hours-g")
    assert await repo.set_session_starred("office_hours-g", 1, True) is True
    assert (await repo.list_exercise_history("1"))[0].starred is True
    await repo.set_session_starred("office_hours-g", 1, False)
    assert (await repo.list_exercise_history("1"))[0].starred is False


async def test_set_session_starred_missing(repo: SqliteRepository) -> None:
    assert await repo.set_session_starred("nope", 1, True) is False


async def test_set_session_starred_wrong_owner(repo: SqliteRepository) -> None:
    await _processed_session(repo, "office_hours-h")
    with pytest.raises(PermissionError):
        await repo.set_session_starred("office_hours-h", 2, True)


# ---------------------------------------------------------------------------
# Routes — student GET /me/exercise-history + PUT star, manager GET
# ---------------------------------------------------------------------------


def _user_token(client: TestClient, username: str = "alice") -> str:
    mgr = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post("/auth/login", json={"username": username, "password": "securepass12345"}).json()["token"]


def _admin_token(client: TestClient) -> str:
    return client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]


async def _uid(repo, username: str) -> int:
    async with repo._conn.execute("SELECT id FROM users WHERE username = ?", (username,)) as cur:
        return (await cur.fetchone())[0]


def _seed_processed(client: TestClient, conv_id: str, username: str = "alice") -> None:
    import asyncio

    _user_token(client, username)
    db_path = os.environ["MIRA_DB_PATH"]

    async def _insert():
        repo = SqliteRepository(db_path)
        await repo.connect()
        uid = await _uid(repo, username)
        await repo.ensure_session(conv_id, kind="student", parent_conv_id=None, user_id=uid)
        await repo.append_message(conv_id, "user", "hi")
        await repo.set_last_summarized_message_id(conv_id, 1)
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_insert())


def test_me_exercise_history_lists_own(client: TestClient) -> None:
    _seed_processed(client, "office_hours-r1", "alice")
    _seed_processed(client, "office_hours-r2", "bob")
    token = _user_token(client, "alice")
    resp = client.get("/me/exercise-history", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    conv_ids = {e["conv_id"] for e in resp.json()}
    assert conv_ids == {"office_hours-r1"}
    assert "starred" in resp.json()[0]


def test_me_exercise_history_unauthenticated(client: TestClient) -> None:
    assert client.get("/me/exercise-history").status_code == 401


def test_star_toggle_round_trip(client: TestClient) -> None:
    _seed_processed(client, "office_hours-r3", "alice")
    token = _user_token(client, "alice")
    resp = client.put(
        "/conversations/office_hours-r3/starred",
        json={"starred": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200 and resp.json()["starred"] is True
    listed = client.get("/me/exercise-history", headers={"Authorization": f"Bearer {token}"}).json()
    assert listed[0]["starred"] is True


def test_star_wrong_owner(client: TestClient) -> None:
    _seed_processed(client, "office_hours-r4", "alice")
    token = _user_token(client, "bob")
    resp = client.put(
        "/conversations/office_hours-r4/starred",
        json={"starred": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_star_not_found(client: TestClient) -> None:
    token = _user_token(client, "alice")
    resp = client.put(
        "/conversations/office_hours-missing/starred",
        json={"starred": True},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_manager_student_history_omits_starred(client: TestClient) -> None:
    import asyncio

    _seed_processed(client, "office_hours-r5", "alice")
    token = _user_token(client, "alice")
    client.put(
        "/conversations/office_hours-r5/starred",
        json={"starred": True},
        headers={"Authorization": f"Bearer {token}"},
    )

    db_path = os.environ["MIRA_DB_PATH"]

    async def _alice_id():
        repo = SqliteRepository(db_path)
        await repo.connect()
        uid = await _uid(repo, "alice")
        await repo.close()
        return uid

    alice_id = asyncio.get_event_loop().run_until_complete(_alice_id())

    mgr = _admin_token(client)
    resp = client.get(
        f"/manager/students/{alice_id}/exercise-history",
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 200
    entry = next(e for e in resp.json() if e["conv_id"] == "office_hours-r5")
    assert "starred" not in entry  # manager view never reflects student stars


def test_manager_student_history_requires_manager(client: TestClient) -> None:
    token = _user_token(client, "alice")
    resp = client.get("/manager/students/1/exercise-history", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Self read-only session viewer — GET /me/conversations/{conv_id}/evidence
# ---------------------------------------------------------------------------


def test_self_evidence_returns_own_transcript(client: TestClient) -> None:
    _seed_processed(client, "office_hours-ev1", "alice")
    token = _user_token(client, "alice")
    resp = client.get(
        "/me/conversations/office_hours-ev1/evidence",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["conv_id"] == "office_hours-ev1"
    assert "transcript_messages" in body


def test_self_evidence_wrong_owner(client: TestClient) -> None:
    _seed_processed(client, "office_hours-ev2", "alice")
    token = _user_token(client, "bob")
    resp = client.get(
        "/me/conversations/office_hours-ev2/evidence",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_self_evidence_not_found(client: TestClient) -> None:
    token = _user_token(client, "alice")
    resp = client.get(
        "/me/conversations/office_hours-missing/evidence",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404
