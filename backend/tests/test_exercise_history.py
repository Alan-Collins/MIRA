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
    await repo.archive_session("office_hours-f")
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


# ---------------------------------------------------------------------------
# Repository: search_exercise_history — the manager's multi-field search
# ---------------------------------------------------------------------------


@pytest.fixture
async def search_repo(tmp_path: Path):
    """Two students, two modules, three exercises across them."""
    r = SqliteRepository(tmp_path / "s.sqlite")
    await r.connect()
    await seed_users(r._conn, (1, "alice"), (2, "bob"))
    await r._conn.execute(
        "UPDATE users SET preferred_name = 'Alice A' WHERE id = 1",
    )
    await r._conn.execute(
        "INSERT INTO course_runs (id, run_uid, slug, title, created_at, updated_at)"
        " VALUES (1, 'run-1', 'run-1', 'Run 1', 'now', 'now')",
    )
    await r._conn.execute(
        "INSERT INTO course_sections (id, section_uid, course_run_id, slug, title, created_at, updated_at)"
        " VALUES (1, 'sec-1', 1, 'sec-1', 'Section 1', 'now', 'now')",
    )
    for mid, slug, title in ((10, 'mod-loops', 'Loops'), (11, 'mod-files', 'Files')):
        await r._conn.execute(
            "INSERT INTO course_modules (id, module_uid, course_run_id, section_id, slug, title,"
            " created_at, updated_at) VALUES (?, ?, 1, 1, ?, ?, 'now', 'now')",
            (mid, slug, slug, title),
        )
    for eid, mod, kind, title in (
        (7, 10, "ta_office_hours", "Recursion drills"),
        (8, 11, "pair_coding", "File parsing lab"),
        (9, None, "broken_code", "Stray semicolons"),
    ):
        await r._conn.execute(
            "INSERT INTO exercises (id, module_id, kind, title, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, 'now', 'now')",
            (eid, mod, kind, title),
        )
    await r._conn.commit()
    try:
        yield r
    finally:
        await r.close()


async def _raw_session(
    repo: SqliteRepository,
    conv_id: str,
    *,
    user_id: int = 1,
    kind: str = "student",
    exercise_id: int | None = None,
    created_at: str | None = None,
    processed: bool = True,
    is_test_run: bool = False,
    conversation_title: str | None = None,
) -> None:
    """Seed a session in any state — processed or not, test run or not."""
    await repo.ensure_session(conv_id, kind=kind, parent_conv_id=None, user_id=user_id)
    if exercise_id is not None:
        await repo.set_session_exercise(conv_id, exercise_id)
    await repo.append_message(conv_id, "user", "hi")
    if processed:
        await repo.set_last_summarized_message_id(conv_id, 1)
        await repo.set_pipeline_status(conv_id, "complete")
    sets, params = [], []
    if created_at is not None:
        sets.append("created_at = ?")
        params.append(created_at)
    if is_test_run:
        sets.append("is_test_run = 1")
    if conversation_title is not None:
        sets.append("conversation_title = ?")
        params.append(conversation_title)
    if sets:
        params.append(conv_id)
        await repo._conn.execute(
            f"UPDATE sessions SET {', '.join(sets)} WHERE conv_id = ?", tuple(params)
        )
        await repo._conn.commit()


async def test_search_unfiltered_spans_students_newest_first(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", user_id=1, exercise_id=7,
                       created_at="2026-01-01T09:00:00+00:00")
    await _raw_session(search_repo, "pair-b", user_id=2, kind="pair_coder", exercise_id=8,
                       created_at="2026-03-01T09:00:00+00:00")
    page = await search_repo.search_exercise_history()
    assert [i.conv_id for i in page.items] == ["pair-b", "office_hours-a"]
    assert page.total == 2


async def test_search_rows_carry_student_and_module_identity(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", user_id=1, exercise_id=7)
    row = (await search_repo.search_exercise_history()).items[0]
    assert row.user_id == 1
    assert row.username == "alice"
    assert row.preferred_name == "Alice A"
    assert row.exercise_title == "Recursion drills"
    assert row.module_id == 10
    assert row.module_title == "Loops"
    assert row.processed is True
    assert row.is_test_run is False


async def test_search_by_user_id(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", user_id=1, exercise_id=7)
    await _raw_session(search_repo, "office_hours-b", user_id=2, exercise_id=7)
    page = await search_repo.search_exercise_history(user_id=2)
    assert [i.conv_id for i in page.items] == ["office_hours-b"]


async def test_search_by_kind(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7)
    await _raw_session(search_repo, "pair-b", kind="pair_coder", exercise_id=8)
    page = await search_repo.search_exercise_history(kind="pair_coder")
    assert [i.conv_id for i in page.items] == ["pair-b"]


async def test_search_by_exercise_id(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7)
    await _raw_session(search_repo, "pair-b", kind="pair_coder", exercise_id=8)
    page = await search_repo.search_exercise_history(exercise_id=8)
    assert [i.conv_id for i in page.items] == ["pair-b"]


async def test_search_by_module_drops_sessions_with_no_exercise(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7)  # module 10
    await _raw_session(search_repo, "pair-b", kind="pair_coder", exercise_id=8)  # module 11
    await _raw_session(search_repo, "broken-code-c", kind="broken_code", exercise_id=9)  # no module
    await _raw_session(search_repo, "mentor-standalone-d", kind="mentor_standalone")  # no exercise
    page = await search_repo.search_exercise_history(module_id=10)
    assert [i.conv_id for i in page.items] == ["office_hours-a"]


async def test_search_q_matches_exercise_title(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7)  # Recursion drills
    await _raw_session(search_repo, "pair-b", kind="pair_coder", exercise_id=8)
    page = await search_repo.search_exercise_history(q="recursion")
    assert [i.conv_id for i in page.items] == ["office_hours-a"]


async def test_search_q_matches_conversation_title(search_repo) -> None:
    await _raw_session(search_repo, "mentor-standalone-a", kind="mentor_standalone",
                       conversation_title="Why is my loop off by one?")
    await _raw_session(search_repo, "pair-b", kind="pair_coder", exercise_id=8)
    page = await search_repo.search_exercise_history(q="OFF BY ONE")
    assert [i.conv_id for i in page.items] == ["mentor-standalone-a"]


async def test_search_q_treats_wildcards_literally(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7,
                       conversation_title="100% done")
    await _raw_session(search_repo, "pair-b", kind="pair_coder", exercise_id=8)
    page = await search_repo.search_exercise_history(q="100%")
    assert [i.conv_id for i in page.items] == ["office_hours-a"]


async def test_search_date_range_is_inclusive(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-early", exercise_id=7,
                       created_at="2026-01-01T09:00:00+00:00")
    await _raw_session(search_repo, "office_hours-mid", exercise_id=7,
                       created_at="2026-02-15T23:30:00+00:00")
    await _raw_session(search_repo, "office_hours-late", exercise_id=7,
                       created_at="2026-03-20T09:00:00+00:00")
    page = await search_repo.search_exercise_history(
        created_from="2026-01-01", created_to="2026-02-15"
    )
    assert [i.conv_id for i in page.items] == ["office_hours-mid", "office_hours-early"]


async def test_search_hides_unprocessed_test_runs_and_mentor_popups(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-ok", exercise_id=7)
    await _raw_session(search_repo, "office_hours-raw", exercise_id=7, processed=False)
    await _raw_session(search_repo, "office_hours-test", exercise_id=7, is_test_run=True)
    await _raw_session(search_repo, "mentor-popup", kind="mentor")
    page = await search_repo.search_exercise_history()
    assert [i.conv_id for i in page.items] == ["office_hours-ok"]
    assert page.total == 1


async def test_search_include_unprocessed_shows_them_all(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-ok", exercise_id=7)
    await _raw_session(search_repo, "office_hours-raw", exercise_id=7, processed=False)
    await _raw_session(search_repo, "office_hours-test", exercise_id=7, is_test_run=True)
    await _raw_session(search_repo, "mentor-popup", kind="mentor")
    page = await search_repo.search_exercise_history(include_unprocessed=True)
    assert len(page.items) == 4
    by_id = {i.conv_id: i for i in page.items}
    assert by_id["office_hours-raw"].processed is False
    assert by_id["office_hours-test"].is_test_run is True


async def test_search_filters_combine_with_and(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", user_id=1, exercise_id=7)
    await _raw_session(search_repo, "office_hours-b", user_id=2, exercise_id=7)
    await _raw_session(search_repo, "pair-c", user_id=1, kind="pair_coder", exercise_id=8)
    page = await search_repo.search_exercise_history(user_id=1, module_id=10)
    assert [i.conv_id for i in page.items] == ["office_hours-a"]


async def test_search_conv_id_finds_unprocessed_test_run(search_repo) -> None:
    # The case the ID search exists for: a session that every baseline filter hides.
    await _raw_session(search_repo, "office_hours-broken", exercise_id=7,
                       processed=False, is_test_run=True)
    page = await search_repo.search_exercise_history(conv_id="office_hours-broken")
    assert [i.conv_id for i in page.items] == ["office_hours-broken"]
    assert page.items[0].processed is False
    assert page.items[0].is_test_run is True


async def test_search_conv_id_ignores_every_other_filter(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", user_id=1, exercise_id=7)
    page = await search_repo.search_exercise_history(
        conv_id="office_hours-a", user_id=2, kind="pair_coder", module_id=11, q="nonsense"
    )
    assert [i.conv_id for i in page.items] == ["office_hours-a"]


async def test_search_conv_id_unknown_is_empty(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7)
    page = await search_repo.search_exercise_history(conv_id="office_hours-nope")
    assert page.items == [] and page.total == 0


async def test_search_conv_id_is_trimmed(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7)
    page = await search_repo.search_exercise_history(conv_id="  office_hours-a\n")
    assert [i.conv_id for i in page.items] == ["office_hours-a"]


async def test_search_paginates_and_reports_full_total(search_repo) -> None:
    for n in range(5):
        await _raw_session(search_repo, f"office_hours-{n}", exercise_id=7,
                           created_at=f"2026-01-0{n + 1}T09:00:00+00:00")
    page = await search_repo.search_exercise_history(limit=2, offset=2)
    assert [i.conv_id for i in page.items] == ["office_hours-2", "office_hours-1"]
    assert page.total == 5


async def test_search_reports_last_message_at(search_repo) -> None:
    await _raw_session(search_repo, "office_hours-a", exercise_id=7)
    await search_repo.append_message("office_hours-a", "assistant", "hello back")
    row = (await search_repo.search_exercise_history()).items[0]
    assert row.last_message_at is not None


# ---------------------------------------------------------------------------
# Route: GET /manager/exercise-history
# ---------------------------------------------------------------------------


def test_manager_search_requires_manager(client: TestClient) -> None:
    token = _user_token(client, "alice")
    resp = client.get("/manager/exercise-history", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_manager_search_returns_items_and_total(client: TestClient) -> None:
    _seed_processed(client, "office_hours-s1", "alice")
    _seed_processed(client, "office_hours-s2", "bob")
    mgr = _admin_token(client)
    body = client.get(
        "/manager/exercise-history", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    assert body["total"] == 2
    assert {i["conv_id"] for i in body["items"]} == {"office_hours-s1", "office_hours-s2"}
    assert {i["username"] for i in body["items"]} == {"alice", "bob"}


def test_manager_search_by_conv_id(client: TestClient) -> None:
    _seed_processed(client, "office_hours-s3", "alice")
    _seed_processed(client, "office_hours-s4", "bob")
    mgr = _admin_token(client)
    body = client.get(
        "/manager/exercise-history?conv_id=office_hours-s4",
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()
    assert [i["conv_id"] for i in body["items"]] == ["office_hours-s4"]


def test_manager_search_by_kind_and_q(client: TestClient) -> None:
    _seed_processed(client, "office_hours-s5", "alice")
    mgr = _admin_token(client)
    hit = client.get(
        "/manager/exercise-history?kind=student",
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()
    assert [i["conv_id"] for i in hit["items"]] == ["office_hours-s5"]
    miss = client.get(
        "/manager/exercise-history?kind=pair_coder",
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()
    assert miss["items"] == [] and miss["total"] == 0


def test_manager_search_rejects_oversized_limit(client: TestClient) -> None:
    mgr = _admin_token(client)
    resp = client.get(
        "/manager/exercise-history?limit=5000", headers={"Authorization": f"Bearer {mgr}"}
    )
    assert resp.status_code == 422
