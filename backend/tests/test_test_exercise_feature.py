"""Manager "test exercise" feature: test-draft upsert, test sessions, cascade."""

from __future__ import annotations

from fastapi.testclient import TestClient

from .conftest import publishable_scope

from mira.storage.sqlite import SqliteRepository


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _pair_draft_payload(**overrides) -> dict:
    body = {"kind": "pair_coding", "title": "My Pair Exercise", "mode": "driver"}
    body.update(overrides)
    return body


# ---------------------------------------------------------------------------
# test-draft upsert
# ---------------------------------------------------------------------------


def test_test_draft_create_then_session_numbering(client: TestClient) -> None:
    token = _manager_token(client)
    draft = client.post("/exercises/test-draft", json=_pair_draft_payload(), headers=_auth(token))
    assert draft.status_code == 200
    draft_id = draft.json()["draft_exercise_id"]

    s1 = client.post(f"/exercises/{draft_id}/test-sessions", json={}, headers=_auth(token)).json()
    s2 = client.post(f"/exercises/{draft_id}/test-sessions", json={}, headers=_auth(token)).json()
    assert s1["seq"] == 1 and s1["name"] == "test_session_1"
    assert s2["seq"] == 2 and s2["name"] == "test_session_2"

    listed = client.get(f"/exercises/{draft_id}/test-sessions", headers=_auth(token)).json()
    assert [item["name"] for item in listed] == ["test_session_1", "test_session_2"]


def test_test_draft_overwrite_reuses_same_row(client: TestClient) -> None:
    token = _manager_token(client)
    first = client.post("/exercises/test-draft", json=_pair_draft_payload(), headers=_auth(token)).json()
    draft_id = first["draft_exercise_id"]
    second = client.post(
        "/exercises/test-draft",
        json=_pair_draft_payload(title="Edited", draft_exercise_id=draft_id),
        headers=_auth(token),
    ).json()
    assert second["draft_exercise_id"] == draft_id

    # Drafts never show in the manager exercise list.
    listed = client.get("/exercises?kind=pair_coding", headers=_auth(token)).json()
    assert all(ex["id"] != draft_id for ex in listed)


def test_numbering_never_collides_with_surviving_sessions(client: TestClient) -> None:
    token = _manager_token(client)
    draft_id = client.post(
        "/exercises/test-draft", json=_pair_draft_payload(), headers=_auth(token)
    ).json()["draft_exercise_id"]
    convs = [
        client.post(f"/exercises/{draft_id}/test-sessions", json={}, headers=_auth(token)).json()
        for _ in range(3)
    ]
    assert [c["seq"] for c in convs] == [1, 2, 3]

    # Delete a middle session (#2); the next new session is max+1 = 4, so it
    # never collides with the surviving #1/#3.
    resp = client.delete(f"/exercises/test-sessions/{convs[1]['conv_id']}", headers=_auth(token))
    assert resp.status_code == 204
    nxt = client.post(f"/exercises/{draft_id}/test-sessions", json={}, headers=_auth(token)).json()
    assert nxt["seq"] == 4
    names = [item["name"] for item in client.get(f"/exercises/{draft_id}/test-sessions", headers=_auth(token)).json()]
    assert names == ["test_session_1", "test_session_3", "test_session_4"]


def test_delete_rejects_non_test_and_unknown(client: TestClient) -> None:
    token = _manager_token(client)
    # A normal (non-test) conversation must not be deletable via this endpoint.
    conv = client.post("/conversations", json={"kind": "pair_coding"}, headers=_auth(token)).json()
    resp = client.delete(f"/exercises/test-sessions/{conv['conv_id']}", headers=_auth(token))
    assert resp.status_code == 404
    assert client.delete("/exercises/test-sessions/nope", headers=_auth(token)).status_code == 404


# ---------------------------------------------------------------------------
# existing exercise: clone draft + listing by the real exercise id
# ---------------------------------------------------------------------------


def test_existing_exercise_uses_clone_and_lists_by_real_id(client: TestClient) -> None:
    token = _manager_token(client)
    real = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "Real Exercise", "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, token),
        },
        headers=_auth(token),
    ).json()
    real_id = real["id"]

    draft = client.post(
        "/exercises/test-draft",
        json=_pair_draft_payload(title="Real Exercise (edited)", source_exercise_id=real_id),
        headers=_auth(token),
    ).json()
    clone_id = draft["draft_exercise_id"]
    assert clone_id != real_id

    # The published row is untouched and the clone is hidden from the list.
    listed = client.get("/exercises?kind=pair_coding", headers=_auth(token)).json()
    ids = [ex["id"] for ex in listed]
    assert real_id in ids and clone_id not in ids

    sess = client.post(f"/exercises/{clone_id}/test-sessions", json={}, headers=_auth(token)).json()
    # Listing by the *real* exercise id resolves the clone's sessions.
    by_real = client.get(f"/exercises/{real_id}/test-sessions", headers=_auth(token)).json()
    assert [item["conv_id"] for item in by_real] == [sess["conv_id"]]


def test_clone_draft_lists_the_source_exercises_data_files(client: TestClient) -> None:
    """The draft's cached listing feeds the student-facing Files panel of a test
    session, so it must show the files the run will actually mount — the source
    exercise's uploads, which the draft does not hold rows of its own for."""
    token = _manager_token(client)
    real_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "With Files", "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, token),
        },
        headers=_auth(token),
    ).json()["id"]
    up = client.post(
        f"/exercises/{real_id}/files",
        files={"file": ("genome.fna", b">c\nACGT\n", "text/plain")},
        headers=_auth(token),
    )
    assert up.status_code == 201, up.text

    clone_id = client.post(
        "/exercises/test-draft",
        json=_pair_draft_payload(title="With Files (edited)", source_exercise_id=real_id),
        headers=_auth(token),
    ).json()["draft_exercise_id"]

    listing = client.get(f"/exercises/{clone_id}/sandbox-files", headers=_auth(token)).json()
    assert listing["status"] == "ok"
    assert [f["name"] for f in listing["files"]] == ["genome.fna"]


def test_adopt_links_presave_sessions_to_new_exercise(client: TestClient) -> None:
    token = _manager_token(client)
    draft_id = client.post(
        "/exercises/test-draft", json=_pair_draft_payload(), headers=_auth(token)
    ).json()["draft_exercise_id"]
    sess = client.post(f"/exercises/{draft_id}/test-sessions", json={}, headers=_auth(token)).json()

    created = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Saved Exercise", "adopt_test_draft_id": draft_id},
        headers=_auth(token),
    ).json()
    by_real = client.get(f"/exercises/{created['id']}/test-sessions", headers=_auth(token)).json()
    assert [item["conv_id"] for item in by_real] == [sess["conv_id"]]


def test_delete_exercise_cascades_test_sessions_and_clone(client: TestClient) -> None:
    token = _manager_token(client)
    real_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "To Delete", "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, token),
        },
        headers=_auth(token),
    ).json()["id"]
    clone_id = client.post(
        "/exercises/test-draft",
        json=_pair_draft_payload(title="To Delete (edited)", source_exercise_id=real_id),
        headers=_auth(token),
    ).json()["draft_exercise_id"]
    sess = client.post(f"/exercises/{clone_id}/test-sessions", json={}, headers=_auth(token)).json()

    assert client.delete(f"/exercises/{real_id}", headers=_auth(token)).status_code == 204

    # Real exercise and its test-draft clone (and thus the test session) are gone.
    assert client.get(f"/exercises/{real_id}/test-sessions", headers=_auth(token)).status_code == 404
    assert client.get(f"/exercises/{clone_id}/test-sessions", headers=_auth(token)).status_code == 404
    # The test session is no longer deletable — it has been hard-removed.
    assert client.delete(f"/exercises/test-sessions/{sess['conv_id']}", headers=_auth(token)).status_code == 404


# ---------------------------------------------------------------------------
# repo-level: hard delete removes messages + session row
# ---------------------------------------------------------------------------


async def test_create_list_and_hard_delete_test_sessions(tmp_path) -> None:
    repo = SqliteRepository(tmp_path / "t.sqlite")
    await repo.connect()
    from .conftest import seed_users, publishable_scope
    await seed_users(repo._conn, (1, "alice"))
    try:
        s1 = await repo.create_test_session("pair-a", kind="pair_coder", user_id=1, exercise_id=7)
        s2 = await repo.create_test_session("pair-b", kind="pair_coder", user_id=1, exercise_id=7)
        assert (s1.test_seq, s2.test_seq) == (1, 2)
        assert s1.is_test_run is True

        await repo.append_message("pair-a", "user", "hello")
        sessions = await repo.list_test_sessions([7])
        assert [s.conv_id for s in sessions] == ["pair-a", "pair-b"]

        await repo.delete_session_hard("pair-a")
        assert await repo.get_session("pair-a") is None
        assert await repo.list_messages("pair-a") == []
        assert [s.conv_id for s in await repo.list_test_sessions([7])] == ["pair-b"]
    finally:
        await repo.close()
