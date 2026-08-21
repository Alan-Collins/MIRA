"""Code-playground scratch files: the per-user store and its HTTP endpoints.

The playground is the one session with no exercise, so it has nowhere to inherit
mounted files from. These files are a manager's own scratch area — keyed by user
id rather than by conversation, because the playground conv_id is re-minted
whenever the stored one goes missing and that would orphan the bytes.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from .conftest import publishable_scope


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _second_manager_token(client: TestClient) -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "manager2", "password": "securepass12345", "role": "manager"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": "manager2", "password": "securepass12345"}
    ).json()["token"]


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


def _scratch_bytes(client: TestClient, filename: str) -> bytes:
    """Read a scratch file off disk without knowing the uploader's user id."""
    store = client.app.state.playground_file_store
    matches = list(store.base_dir.rglob(filename))
    assert len(matches) == 1, matches
    return matches[0].read_bytes()


@pytest.fixture(autouse=True)
def _clear_playground_files(client: TestClient):
    """Wipe the scratch area between tests.

    The per-test DB reset truncates tables, but these files are on disk with no
    row to cascade from — and the admin user is re-seeded with the same id every
    time, so one test's uploads would otherwise be the next test's starting state.
    """
    import shutil

    store = client.app.state.playground_file_store
    shutil.rmtree(store.base_dir, ignore_errors=True)
    yield
    shutil.rmtree(store.base_dir, ignore_errors=True)


def test_upload_and_list(client: TestClient):
    token = _manager_token(client)
    up = client.post(
        "/manager/playground/files",
        files={"file": ("data.csv", b"a,b,c\n1,2,3\n", "text/csv")},
        headers=_auth(token),
    )
    assert up.status_code == 201, up.text
    assert up.json() == {"filename": "data.csv", "size_bytes": len(b"a,b,c\n1,2,3\n")}

    listed = client.get("/manager/playground/files", headers=_auth(token))
    assert listed.status_code == 200
    assert [f["filename"] for f in listed.json()] == ["data.csv"]


def test_upload_replaces_same_filename(client: TestClient):
    token = _manager_token(client)
    for body in (b"old", b"newer-content"):
        client.post(
            "/manager/playground/files",
            files={"file": ("data.csv", body, "text/csv")},
            headers=_auth(token),
        )
    listed = client.get("/manager/playground/files", headers=_auth(token)).json()
    assert len(listed) == 1
    assert listed[0]["size_bytes"] == len(b"newer-content")


def test_upload_rejects_path_traversal_filename(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/manager/playground/files",
        files={"file": ("../escape.csv", b"x", "text/csv")},
        headers=_auth(token),
    )
    assert resp.status_code == 422


def test_upload_rejects_oversize_single_file(client: TestClient, monkeypatch):
    token = _manager_token(client)
    monkeypatch.setattr(client.app.state.settings, "max_single_file_bytes", 4)
    resp = client.post(
        "/manager/playground/files",
        files={"file": ("big.csv", b"123456789", "text/csv")},
        headers=_auth(token),
    )
    assert resp.status_code == 413


def test_upload_rejects_exceeding_total_budget(client: TestClient, monkeypatch):
    token = _manager_token(client)
    monkeypatch.setattr(client.app.state.settings, "max_exercise_files_bytes", 10)
    client.post(
        "/manager/playground/files",
        files={"file": ("a.csv", b"123456", "text/csv")},
        headers=_auth(token),
    )
    resp = client.post(
        "/manager/playground/files",
        files={"file": ("b.csv", b"123456", "text/csv")},
        headers=_auth(token),
    )
    assert resp.status_code == 413


def test_delete_removes_the_file(client: TestClient):
    token = _manager_token(client)
    client.post(
        "/manager/playground/files",
        files={"file": ("data.csv", b"x", "text/csv")},
        headers=_auth(token),
    )
    resp = client.delete("/manager/playground/files/data.csv", headers=_auth(token))
    assert resp.status_code == 204
    assert client.get("/manager/playground/files", headers=_auth(token)).json() == []


def test_delete_unknown_file_is_404(client: TestClient):
    token = _manager_token(client)
    resp = client.delete("/manager/playground/files/nope.csv", headers=_auth(token))
    assert resp.status_code == 404


def test_files_are_scoped_to_one_manager(client: TestClient):
    first = _manager_token(client)
    second = _second_manager_token(client)
    client.post(
        "/manager/playground/files",
        files={"file": ("mine.csv", b"x", "text/csv")},
        headers=_auth(first),
    )
    assert client.get("/manager/playground/files", headers=_auth(second)).json() == []


def test_endpoints_require_manager_role(client: TestClient):
    student = _user_token(client)
    assert client.get("/manager/playground/files", headers=_auth(student)).status_code == 403
    upload = client.post(
        "/manager/playground/files",
        files={"file": ("a.csv", b"x", "text/csv")},
        headers=_auth(student),
    )
    assert upload.status_code == 403


def test_load_from_exercise_copies_files_and_returns_setup_script(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Data exercise",
            "status": "available",
            "before_script": "echo seeded > seed.txt",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, token),
        },
        headers=_auth(token),
    ).json()["id"]
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")},
        headers=_auth(token),
    )

    resp = client.post(f"/manager/playground/load-from-exercise/{ex_id}", headers=_auth(token))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["before_script"] == "echo seeded > seed.txt"
    assert [f["filename"] for f in body["files"]] == ["data.csv"]
    assert _scratch_bytes(client, "data.csv") == b"a,b\n1,2\n"


def test_load_from_exercise_overwrites_a_same_named_scratch_file(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "Data exercise", "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, token),
        },
        headers=_auth(token),
    ).json()["id"]
    client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"from-exercise", "text/csv")},
        headers=_auth(token),
    )
    client.post(
        "/manager/playground/files",
        files={"file": ("data.csv", b"scratch", "text/csv")},
        headers=_auth(token),
    )

    client.post(f"/manager/playground/load-from-exercise/{ex_id}", headers=_auth(token))

    assert _scratch_bytes(client, "data.csv") == b"from-exercise"


def test_load_from_unknown_exercise_is_404(client: TestClient):
    token = _manager_token(client)
    resp = client.post("/manager/playground/load-from-exercise/9999", headers=_auth(token))
    assert resp.status_code == 404


def test_files_for_run_pairs_names_with_paths(tmp_path):
    from mira.playground.file_service import PlaygroundFileStore

    store = PlaygroundFileStore(tmp_path)
    store.add(user_id=7, filename="data.csv", data=b"x")

    assert store.files_for_run(7) == [("data.csv", str(store.path_for(7, "data.csv")))]
    assert store.files_for_run(8) == []


def test_store_listing_is_sorted_and_reports_sizes(tmp_path):
    from mira.playground.file_service import PlaygroundFileStore

    store = PlaygroundFileStore(tmp_path)
    store.add(user_id=7, filename="b.txt", data=b"12345")
    store.add(user_id=7, filename="a.txt", data=b"1")

    assert [(f.filename, f.size_bytes) for f in store.list(7)] == [("a.txt", 1), ("b.txt", 5)]
    assert store.total_bytes(7) == 6


def test_store_ignores_subdirectories(tmp_path):
    """A stray directory in the scratch area must not surface as a mountable file.

    ``data_files`` pairs are handed to the runner as file reads; a directory
    entry there would fail the run rather than the listing.
    """
    from mira.playground.file_service import PlaygroundFileStore

    store = PlaygroundFileStore(tmp_path)
    store.add(user_id=7, filename="a.txt", data=b"1")
    (store.dir_for(7) / "nested").mkdir()

    assert [f.filename for f in store.list(7)] == ["a.txt"]
    assert store.files_for_run(7) == [("a.txt", str(store.path_for(7, "a.txt")))]
