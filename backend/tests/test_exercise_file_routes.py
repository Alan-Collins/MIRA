"""Exercise data-file HTTP endpoints: upload, list, delete, limits, auth."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from .conftest import publishable_scope


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "regular", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": "regular", "password": "securepass12345"}
    ).json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create_exercise(client: TestClient, token: str, *, status: str = "available") -> int:
    body = {"kind": "pair_coding", "title": "Data exercise", "status": status}
    # A student-reachable exercise must carry a course run and an objective.
    body.update(publishable_scope(client, token))
    resp = client.post("/exercises", json=body, headers=_auth(token))
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_upload_and_list(client: TestClient):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    up = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"a,b,c\n1,2,3\n", "text/csv")},
        headers=_auth(token),
    )
    assert up.status_code == 201, up.text
    body = up.json()
    assert body["filename"] == "data.csv"
    assert body["size_bytes"] == len(b"a,b,c\n1,2,3\n")

    listed = client.get(f"/exercises/{ex_id}/files", headers=_auth(token))
    assert listed.status_code == 200
    assert [f["filename"] for f in listed.json()] == ["data.csv"]

    # Bytes are on disk under the configured data dir.
    store = client.app.state.exercise_file_store
    assert store.path_for(ex_id, "data.csv").read_bytes() == b"a,b,c\n1,2,3\n"


def test_upload_replaces_same_filename(client: TestClient):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"old", "text/csv")},
        headers=_auth(token),
    )
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"newer-content", "text/csv")},
        headers=_auth(token),
    )
    listed = client.get(f"/exercises/{ex_id}/files", headers=_auth(token)).json()
    assert len(listed) == 1
    assert listed[0]["size_bytes"] == len(b"newer-content")


def test_upload_rejects_path_traversal_filename(client: TestClient):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    resp = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("../escape.csv", b"x", "text/csv")},
        headers=_auth(token),
    )
    assert resp.status_code == 422


def test_upload_rejects_oversize_single_file(client: TestClient, monkeypatch):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    monkeypatch.setattr(client.app.state.settings, "max_single_file_bytes", 4)
    resp = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("big.csv", b"123456789", "text/csv")},
        headers=_auth(token),
    )
    assert resp.status_code == 413


def test_upload_rejects_exceeding_total_budget(client: TestClient, monkeypatch):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    monkeypatch.setattr(client.app.state.settings, "max_exercise_files_bytes", 10)
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("a.csv", b"123456", "text/csv")},
        headers=_auth(token),
    )
    resp = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("b.csv", b"123456", "text/csv")},
        headers=_auth(token),
    )
    assert resp.status_code == 413


def test_upload_requires_manager(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _create_exercise(client, mgr)
    student = _user_token(client)
    resp = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("a.csv", b"x", "text/csv")},
        headers=_auth(student),
    )
    assert resp.status_code == 403


def test_student_can_list_visible_exercise_files(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _create_exercise(client, mgr, status="available")
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"x", "text/csv")},
        headers=_auth(mgr),
    )
    student = _user_token(client)
    listed = client.get(f"/exercises/{ex_id}/files", headers=_auth(student))
    assert listed.status_code == 200
    assert [f["filename"] for f in listed.json()] == ["data.csv"]


def test_delete_removes_row_and_disk_file(client: TestClient):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    file_id = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"x", "text/csv")},
        headers=_auth(token),
    ).json()["id"]
    store = client.app.state.exercise_file_store
    assert store.path_for(ex_id, "data.csv").exists()

    resp = client.delete(f"/exercises/{ex_id}/files/{file_id}", headers=_auth(token))
    assert resp.status_code == 204
    assert not store.path_for(ex_id, "data.csv").exists()
    assert client.get(f"/exercises/{ex_id}/files", headers=_auth(token)).json() == []


def test_delete_unknown_file_returns_404(client: TestClient):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    resp = client.delete(f"/exercises/{ex_id}/files/99999", headers=_auth(token))
    assert resp.status_code == 404


def test_deleting_exercise_removes_data_dir(client: TestClient):
    token = _manager_token(client)
    ex_id = _create_exercise(client, token)
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"x", "text/csv")},
        headers=_auth(token),
    )
    store = client.app.state.exercise_file_store
    assert store.dir_for(ex_id).exists()
    resp = client.delete(f"/exercises/{ex_id}", headers=_auth(token))
    assert resp.status_code == 204
    assert not store.dir_for(ex_id).exists()


def test_resource_overrides_round_trip(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Heavy exercise",
            "run_mem_limit_mb": 512,
            "run_timeout_s": 30,
        },
        headers=_auth(token),
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["run_mem_limit_mb"] == 512
    assert body["run_timeout_s"] == 30
    # Update path persists changes too.
    updated = client.put(
        f"/exercises/{body['id']}",
        json={"run_mem_limit_mb": 256},
        headers=_auth(token),
    )
    assert updated.json()["run_mem_limit_mb"] == 256


# ---------------------------------------------------------------------------
# Files staged on a draft, before the exercise exists
# ---------------------------------------------------------------------------
#
# Uploads need an exercise id, so authoring a data-driven exercise used to mean
# saving a deliberately minimal version first, reopening it, and only then
# attaching the files the setup script and checks were written against. The
# test-draft row already exists for "Test exercise"; staging files on it and
# adopting them at save removes the detour.


def _draft_with_file(client: TestClient, token: str, data: bytes = b"seq\n") -> int:
    draft = client.post(
        "/exercises/test-draft",
        json={"kind": "pair_coding", "title": "Draft"},
        headers=_auth(token),
    )
    assert draft.status_code == 200, draft.text
    draft_id = draft.json()["draft_exercise_id"]
    up = client.post(
        f"/exercises/{draft_id}/files",
        files={"file": ("input.fa", data, "text/plain")},
        headers=_auth(token),
    )
    assert up.status_code == 201, up.text
    return draft_id


def test_saving_adopts_files_staged_on_a_draft(client: TestClient):
    token = _manager_token(client)
    draft_id = _draft_with_file(client, token)

    created = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "Adopted", "adopt_test_draft_id": draft_id,
        },
        headers=_auth(token),
    )
    assert created.status_code == 201, created.text
    ex_id = created.json()["id"]

    listed = client.get(f"/exercises/{ex_id}/files", headers=_auth(token))
    assert [f["filename"] for f in listed.json()] == ["input.fa"]
    store = client.app.state.exercise_file_store
    assert store.path_for(ex_id, "input.fa").read_bytes() == b"seq\n"


def test_adoption_leaves_the_draft_runnable(client: TestClient):
    """The draft survives a save as the exercise's test-draft clone, so its own
    copy has to survive too — a test session run after saving would otherwise
    lose the files it was just run against."""
    token = _manager_token(client)
    draft_id = _draft_with_file(client, token)
    client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Adopted", "adopt_test_draft_id": draft_id},
        headers=_auth(token),
    )
    listed = client.get(f"/exercises/{draft_id}/files", headers=_auth(token))
    assert [f["filename"] for f in listed.json()] == ["input.fa"]


def test_adoption_does_not_overwrite_a_file_the_new_exercise_already_has(
    client: TestClient,
):
    """Belt and braces: a create cannot carry files of its own today, but the
    adopted copy must never silently replace one if that changes."""
    token = _manager_token(client)
    draft_id = _draft_with_file(client, token, b"from-draft\n")
    created = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Adopted", "adopt_test_draft_id": draft_id},
        headers=_auth(token),
    )
    ex_id = created.json()["id"]
    store = client.app.state.exercise_file_store
    assert store.path_for(ex_id, "input.fa").read_bytes() == b"from-draft\n"


def test_deleting_a_draft_removes_its_staged_files(client: TestClient):
    """Cancelling an unsaved exercise must not leave its bytes on disk."""
    token = _manager_token(client)
    draft_id = _draft_with_file(client, token)
    store = client.app.state.exercise_file_store
    assert store.path_for(draft_id, "input.fa").is_file()

    resp = client.delete(f"/exercises/{draft_id}", headers=_auth(token))
    assert resp.status_code in (200, 204), resp.text
    assert not store.dir_for(draft_id).exists()
