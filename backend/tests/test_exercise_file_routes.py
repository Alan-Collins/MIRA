"""Exercise data-file HTTP endpoints: upload, list, delete, limits, auth."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient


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
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Data exercise", "status": status},
        headers=_auth(token),
    )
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
