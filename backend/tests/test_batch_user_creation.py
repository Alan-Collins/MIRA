"""POST /users/batch — roster-paste account creation.

A manager pastes one username per line at the start of term; the server
generates each password and returns them once. Partial success is the point:
one bad or duplicate line must not reject the whole roster, because the manager
will fix it and re-paste the same list.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def manager_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return {"Authorization": f"Bearer {resp.json()['token']}"}


def post_batch(client: TestClient, entries: list[dict], **extra) -> dict:
    resp = client.post(
        "/users/batch",
        json={"entries": entries, **extra},
        headers=manager_headers(client),
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def by_username(body: dict) -> dict:
    return {r["username"]: r for r in body["results"]}


def test_batch_creates_accounts_that_can_log_in(client: TestClient):
    body = post_batch(client, [{"username": "alice"}, {"username": "bob"}])
    results = by_username(body)
    assert results["alice"]["status"] == "created"
    assert results["bob"]["status"] == "created"

    for name in ("alice", "bob"):
        login = client.post(
            "/auth/login", json={"username": name, "password": results[name]["password"]}
        )
        assert login.status_code == 200, name


def test_batch_generates_a_distinct_password_per_account(client: TestClient):
    body = post_batch(client, [{"username": f"user{i}"} for i in range(5)])
    passwords = [r["password"] for r in body["results"]]
    assert len(set(passwords)) == 5
    assert all(len(p) >= 12 for p in passwords)


def test_batch_skips_existing_username_but_creates_the_rest(client: TestClient):
    post_batch(client, [{"username": "alice"}])

    body = post_batch(client, [{"username": "alice"}, {"username": "carol"}])
    results = by_username(body)
    assert results["alice"]["status"] == "skipped"
    assert results["alice"]["password"] is None
    assert results["carol"]["status"] == "created"
    assert results["carol"]["password"]


def test_batch_reports_invalid_username_without_blocking_others(client: TestClient):
    body = post_batch(client, [{"username": "no"}, {"username": "bad name!"}, {"username": "dave"}])
    results = by_username(body)
    assert results["no"]["status"] == "invalid"
    assert results["bad name!"]["status"] == "invalid"
    assert results["dave"]["status"] == "created"

    # The valid one really landed.
    login = client.post(
        "/auth/login", json={"username": "dave", "password": results["dave"]["password"]}
    )
    assert login.status_code == 200


def test_batch_duplicate_within_one_submission_creates_once(client: TestClient):
    body = post_batch(client, [{"username": "erin"}, {"username": "erin"}])
    statuses = [r["status"] for r in body["results"]]
    assert statuses.count("created") == 1
    assert statuses.count("skipped") == 1


def test_batch_applies_preferred_name(client: TestClient):
    post_batch(client, [{"username": "frank", "preferred_name": "Frankie"}])
    users = client.get("/manager/users", headers=manager_headers(client)).json()
    frank = next(u for u in users if u["username"] == "frank")
    assert frank["preferred_name"] == "Frankie"


def test_batch_defaults_role_to_user(client: TestClient):
    post_batch(client, [{"username": "grace"}])
    users = client.get("/manager/users", headers=manager_headers(client)).json()
    assert next(u for u in users if u["username"] == "grace")["role"] == "user"


def test_batch_can_create_managers(client: TestClient):
    post_batch(client, [{"username": "heidi"}], role="manager")
    users = client.get("/manager/users", headers=manager_headers(client)).json()
    assert next(u for u in users if u["username"] == "heidi")["role"] == "manager"


def test_batch_rejects_empty_entry_list(client: TestClient):
    resp = client.post("/users/batch", json={"entries": []}, headers=manager_headers(client))
    assert resp.status_code == 422


def test_batch_rejects_oversized_roster(client: TestClient):
    entries = [{"username": f"bulk{i:04d}"} for i in range(201)]
    resp = client.post(
        "/users/batch", json={"entries": entries}, headers=manager_headers(client)
    )
    assert resp.status_code == 422


def test_batch_requires_manager_role(client: TestClient):
    client.post(
        "/users",
        json={"username": "plain", "password": "securepass12345", "role": "user"},
        headers=manager_headers(client),
    )
    token = client.post(
        "/auth/login", json={"username": "plain", "password": "securepass12345"}
    ).json()["token"]

    resp = client.post(
        "/users/batch",
        json={"entries": [{"username": "sneaky"}]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_batch_requires_auth(client: TestClient):
    resp = client.post("/users/batch", json={"entries": [{"username": "nobody"}]})
    assert resp.status_code == 401
