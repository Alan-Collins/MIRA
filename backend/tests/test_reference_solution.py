"""The manager's example solution, stored with the exercise.

An exercise's checks are only as good as the run that proved them, and that run
needs a solution to run against — the `ai_assisted_dev` candidate tool, or the
candidate the hidden tests are tried on. Both were form-local, so reopening a
saved exercise to add one check meant pasting the whole solution back in from
somewhere outside MIRA.

`reference_solution` is authoring scaffolding in the same trust class as
`hidden_checks_json`: stored, manager-only, and never reaching the student or
the persona. These tests pin both halves — that it round-trips, and that the
student-facing listing does not carry it.
"""

from __future__ import annotations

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


def _aidev_payload(**overrides) -> dict:
    body = {
        "kind": "ai_assisted_dev",
        "title": "Sequence stats",
        "mode": "cli",
        "invocation_contract": "seqstat <file> [--min-length N]",
        "decision_points": [{"text": "What happens when a line is blank?"}],
        "hidden_checks": [{"label": "empty file", "code": "seqstat empty.fa"}],
    }
    body.update(overrides)
    return body


SOLUTION = "import sys\nprint(len(open(sys.argv[1]).read().split()))\n"


# ---------------------------------------------------------------------------
# Round-tripping
# ---------------------------------------------------------------------------

def test_create_round_trips_the_reference_solution(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json=_aidev_payload(reference_solution=SOLUTION),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["reference_solution"] == SOLUTION


def test_reference_solution_defaults_to_none(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json=_aidev_payload(),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["reference_solution"] is None


def test_reference_solution_survives_a_reopen(client: TestClient):
    """The whole point: list the exercises back the way the authoring form loads
    them, and the solution is there — so a manager adding a check later can
    rerun it as-is instead of pasting it in from outside MIRA."""
    token = _manager_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/exercises", json=_aidev_payload(reference_solution=SOLUTION), headers=headers
    ).json()

    resp = client.get("/exercises?kind=ai_assisted_dev", headers=headers)
    assert resp.status_code == 200, resp.text
    saved = [ex for ex in resp.json() if ex["id"] == created["id"]]
    assert len(saved) == 1
    assert saved[0]["reference_solution"] == SOLUTION


def test_update_replaces_the_reference_solution(client: TestClient):
    token = _manager_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/exercises", json=_aidev_payload(reference_solution=SOLUTION), headers=headers
    ).json()

    resp = client.put(
        f"/exercises/{created['id']}",
        json={"reference_solution": "print('v2')\n"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["reference_solution"] == "print('v2')\n"


def test_an_unrelated_update_leaves_the_reference_solution_alone(client: TestClient):
    """`None` on the update model means "not sent", as it does for every other
    optional field — editing the title must not wipe the solution."""
    token = _manager_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post(
        "/exercises", json=_aidev_payload(reference_solution=SOLUTION), headers=headers
    ).json()

    resp = client.put(
        f"/exercises/{created['id']}", json={"title": "Renamed"}, headers=headers
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["reference_solution"] == SOLUTION


def test_hidden_tests_kinds_store_a_reference_solution_too(client: TestClient):
    """One column serves both: the hidden-tests candidate has the same problem,
    and no kind uses both fields."""
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Two sum",
            "hidden_tests": "assert two_sum([1, 2], 3) == [0, 1]",
            "reference_solution": "def two_sum(nums, target): ...",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["reference_solution"] == "def two_sum(nums, target): ..."


# ---------------------------------------------------------------------------
# Never reaches the student
# ---------------------------------------------------------------------------

def test_active_list_never_carries_the_reference_solution(client: TestClient):
    token = _manager_token(client)
    client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Live",
            "status": "available",
            "hidden_tests": "assert True",
            "reference_solution": SOLUTION,
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, token),
        },
        headers={"Authorization": f"Bearer {token}"},
    )

    resp = client.get(
        "/exercises/active-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {_user_token(client)}"},
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()
    assert len(items) == 1
    assert "reference_solution" not in items[0]
    assert SOLUTION not in resp.text
