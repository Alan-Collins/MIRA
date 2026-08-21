"""Sandbox file-listing HTTP surface: read, notes, refresh, and save hooks."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from .conftest import publishable_scope

from mira.execution.sandbox_listing import LISTING_MARKER
from mira.execution.types import RunResult


class ProbeRunner:
    """Stands in for the Docker runner, answering the listing probe."""

    def __init__(self, payload: str = "[]") -> None:
        self.runs = 0
        self.payload = payload

    async def run(self, script, language, args="", **kwargs):
        self.runs += 1
        return RunResult(
            stdout=f"{LISTING_MARKER}\n{self.payload}\n", stderr="", exit_code=0
        )


@pytest.fixture
def probe(client: TestClient):
    """Swap the app's runner for a fake, restoring it afterwards."""
    original = client.app.state.runner
    runner = ProbeRunner()
    client.app.state.runner = runner
    yield runner
    client.app.state.runner = original


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]


def _user_token(client: TestClient) -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "sbxstudent", "password": "securepass12345", "role": "user"},
        headers=_auth(mgr),
    )
    return client.post(
        "/auth/login", json={"username": "sbxstudent", "password": "securepass12345"}
    ).json()["token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _create(client: TestClient, token: str, **extra) -> int:
    body = {
        "kind": "pair_coding",
        "title": f"Sandbox files {extra.pop('n', 1)}",
        "status": "available",
    }
    # A student-reachable exercise must carry a course run and an objective.
    body.update(publishable_scope(client, token))
    body.update(extra)
    resp = client.post("/exercises", json=body, headers=_auth(token))
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


# ---- reading the listing -------------------------------------------------


def test_uploaded_files_appear_without_any_container_run(client: TestClient, probe):
    token = _manager_token(client)
    ex_id = _create(client, token, n=1)
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("orders.csv", b"id,total\n1,9\n", "text/csv")},
        headers=_auth(token),
    )
    resp = client.get(f"/exercises/{ex_id}/sandbox-files", headers=_auth(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "ok"
    assert [f["name"] for f in body["files"]] == ["orders.csv"]
    assert body["files"][0]["uploaded"] is True
    assert probe.runs == 0


def test_setup_script_files_are_listed_after_a_save(client: TestClient, probe):
    probe.payload = (
        '[{"name": "readings.csv", "size_bytes": 12, "is_dir": false},'
        ' {"name": "logs", "size_bytes": 0, "is_dir": true}]'
    )
    token = _manager_token(client)
    ex_id = _create(client, token, n=2, before_script="touch readings.csv")
    assert probe.runs == 1
    body = client.get(f"/exercises/{ex_id}/sandbox-files", headers=_auth(token)).json()
    names = [f["name"] for f in body["files"]]
    assert names == ["logs", "readings.csv"]
    # Nothing was uploaded, so every entry is setup-generated.
    assert all(f["uploaded"] is False for f in body["files"])


def test_listing_refreshes_when_the_setup_script_is_edited(client: TestClient, probe):
    token = _manager_token(client)
    ex_id = _create(client, token, n=3, before_script="touch one.txt")
    probe.payload = '[{"name": "two.txt", "size_bytes": 1, "is_dir": false}]'
    put = client.put(
        f"/exercises/{ex_id}",
        json={
            "kind": "pair_coding",
            "title": "Sandbox files 3",
            "before_script": "touch two.txt",
        },
        headers=_auth(token),
    )
    assert put.status_code == 200, put.text
    body = client.get(f"/exercises/{ex_id}/sandbox-files", headers=_auth(token)).json()
    assert [f["name"] for f in body["files"]] == ["two.txt"]


def test_listing_refreshes_when_a_data_file_is_uploaded_or_deleted(
    client: TestClient, probe
):
    token = _manager_token(client)
    ex_id = _create(client, token, n=4)
    up = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("a.csv", b"x", "text/csv")},
        headers=_auth(token),
    )
    file_id = up.json()["id"]
    body = client.get(f"/exercises/{ex_id}/sandbox-files", headers=_auth(token)).json()
    assert [f["name"] for f in body["files"]] == ["a.csv"]

    client.delete(f"/exercises/{ex_id}/files/{file_id}", headers=_auth(token))
    body = client.get(f"/exercises/{ex_id}/sandbox-files", headers=_auth(token)).json()
    assert body["files"] == []


def test_failed_setup_script_reports_unknown_not_empty(client: TestClient):
    class FailingRunner:
        async def run(self, script, language, args="", **kwargs):
            from mira.execution.types import SETUP_FAILED_MARKER
            return RunResult(stdout="", stderr=f"{SETUP_FAILED_MARKER}\nboom", exit_code=1)

    original = client.app.state.runner
    client.app.state.runner = FailingRunner()
    try:
        token = _manager_token(client)
        ex_id = _create(client, token, n=5, before_script="exit 1")
        body = client.get(
            f"/exercises/{ex_id}/sandbox-files", headers=_auth(token)
        ).json()
        assert body["status"] == "unknown"
        assert body["files"] == []
    finally:
        client.app.state.runner = original


def test_save_still_succeeds_when_the_runner_is_broken(client: TestClient):
    class ExplodingRunner:
        async def run(self, *a, **k):
            raise RuntimeError("docker is down")

    original = client.app.state.runner
    client.app.state.runner = ExplodingRunner()
    try:
        token = _manager_token(client)
        ex_id = _create(client, token, n=6, before_script="touch x")
        assert ex_id > 0
        body = client.get(
            f"/exercises/{ex_id}/sandbox-files", headers=_auth(token)
        ).json()
        assert body["status"] == "unknown"
    finally:
        client.app.state.runner = original


# ---- notes ---------------------------------------------------------------


def test_manager_can_annotate_files_and_students_see_the_notes(
    client: TestClient, probe
):
    token = _manager_token(client)
    ex_id = _create(client, token, n=7)
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("orders.csv", b"x", "text/csv")},
        headers=_auth(token),
    )
    put = client.put(
        f"/exercises/{ex_id}/sandbox-files/notes",
        json={"notes": {"orders.csv": "One row per order, header included"}},
        headers=_auth(token),
    )
    assert put.status_code == 200, put.text

    student = _user_token(client)
    body = client.get(
        f"/exercises/{ex_id}/sandbox-files", headers=_auth(student)
    ).json()
    assert body["files"][0]["note"] == "One row per order, header included"


def test_notes_require_manager_role(client: TestClient, probe):
    token = _manager_token(client)
    ex_id = _create(client, token, n=8)
    student = _user_token(client)
    resp = client.put(
        f"/exercises/{ex_id}/sandbox-files/notes",
        json={"notes": {"a": "b"}},
        headers=_auth(student),
    )
    assert resp.status_code == 403


# ---- explicit refresh ----------------------------------------------------


def test_manager_refresh_reruns_the_probe(client: TestClient, probe):
    token = _manager_token(client)
    ex_id = _create(client, token, n=9, before_script="touch one.txt")
    assert probe.runs == 1
    probe.payload = '[{"name": "fresh.txt", "size_bytes": 2, "is_dir": false}]'
    resp = client.post(
        f"/exercises/{ex_id}/sandbox-files/refresh", headers=_auth(token)
    )
    assert resp.status_code == 200, resp.text
    assert probe.runs == 2
    assert [f["name"] for f in resp.json()["files"]] == ["fresh.txt"]


def test_refresh_requires_manager_role(client: TestClient, probe):
    token = _manager_token(client)
    ex_id = _create(client, token, n=10)
    student = _user_token(client)
    resp = client.post(
        f"/exercises/{ex_id}/sandbox-files/refresh", headers=_auth(student)
    )
    assert resp.status_code == 403


# ---- access control ------------------------------------------------------


def test_student_cannot_read_the_listing_of_a_hidden_exercise(
    client: TestClient, probe
):
    token = _manager_token(client)
    ex_id = _create(client, token, n=11, status="draft")
    student = _user_token(client)
    resp = client.get(f"/exercises/{ex_id}/sandbox-files", headers=_auth(student))
    assert resp.status_code == 404


def test_unknown_exercise_is_404(client: TestClient, probe):
    token = _manager_token(client)
    resp = client.get("/exercises/999999/sandbox-files", headers=_auth(token))
    assert resp.status_code == 404
