"""Student banner endpoints: GET /banner, PUT /manager/banner."""

from __future__ import annotations

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]


def _student_token(client: TestClient) -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "stu", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": "stu", "password": "securepass12345"}
    ).json()["token"]


def test_get_banner_requires_auth(client: TestClient):
    assert client.get("/banner").status_code == 401


def test_banner_empty_by_default(client: TestClient):
    token = _student_token(client)
    resp = client.get("/banner", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"text": "", "updated_at": ""}


def test_set_banner_requires_manager(client: TestClient):
    token = _student_token(client)
    resp = client.put(
        "/manager/banner",
        json={"text": "Heads up"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_manager_sets_and_student_reads_banner(client: TestClient):
    mgr = _manager_token(client)
    student = _student_token(client)

    put = client.put(
        "/manager/banner",
        json={"text": "  Maintenance at 5pm  "},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert put.status_code == 200
    body = put.json()
    assert body["text"] == "Maintenance at 5pm"  # trimmed
    assert body["updated_at"]  # version stamped

    got = client.get("/banner", headers={"Authorization": f"Bearer {student}"})
    assert got.json()["text"] == "Maintenance at 5pm"
    assert got.json()["updated_at"] == body["updated_at"]


def test_updated_at_bumps_only_when_text_changes(client: TestClient):
    mgr = _manager_token(client)
    headers = {"Authorization": f"Bearer {mgr}"}

    first = client.put("/manager/banner", json={"text": "v1"}, headers=headers).json()
    same = client.put("/manager/banner", json={"text": "v1"}, headers=headers).json()
    assert same["updated_at"] == first["updated_at"]  # unchanged text → same version

    changed = client.put("/manager/banner", json={"text": "v2"}, headers=headers).json()
    assert changed["updated_at"] != first["updated_at"]  # new text → new version


def test_clear_banner(client: TestClient):
    mgr = _manager_token(client)
    headers = {"Authorization": f"Bearer {mgr}"}
    client.put("/manager/banner", json={"text": "something"}, headers=headers)
    cleared = client.put("/manager/banner", json={"text": ""}, headers=headers).json()
    assert cleared["text"] == ""
