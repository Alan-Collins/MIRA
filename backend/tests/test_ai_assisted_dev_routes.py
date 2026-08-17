"""Authoring an ``ai_assisted_dev`` exercise over HTTP.

The validation floor is the point of these tests. All three required pieces are
load-bearing: without a contract the checks cannot name the tool they invoke,
without decision points a capable model just writes correct code and the
exercise collapses, and without checks there is no completion.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _payload(**overrides) -> dict:
    body = {
        "kind": "ai_assisted_dev",
        "title": "Sequence stats",
        "description": "Count sequences longer than the threshold.",
        "mode": "cli",
        "invocation_contract": "seqstat <file> [--min-length N]",
        "decision_points": [
            {"text": "What happens when a line is blank?"},
            {"text": "Are lowercase bases counted?"},
        ],
        "hidden_checks": [
            {"label": "empty file", "code": "seqstat empty.fa"},
        ],
        "submission_limit": 3,
    }
    body.update(overrides)
    return body


def _create(client: TestClient, token: str, **overrides):
    return client.post(
        "/exercises", json=_payload(**overrides),
        headers={"Authorization": f"Bearer {token}"},
    )


def test_create_round_trips_the_new_fields(client: TestClient):
    token = _manager_token(client)
    resp = _create(client, token)
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["invocation_contract"] == "seqstat <file> [--min-length N]"
    assert [p["text"] for p in data["decision_points"]] == [
        "What happens when a line is blank?",
        "Are lowercase bases counted?",
    ]
    assert data["hidden_checks"][0]["label"] == "empty file"
    assert data["submission_limit"] == 3


def test_a_decision_points_hint_round_trips(client: TestClient):
    """The hint is what a stuck student can buy mid-session. It is stored beside
    the point's own text, which stays private until the debrief."""
    token = _manager_token(client)
    resp = _create(client, token, decision_points=[
        {"text": "Is lowercase sequence counted?", "hint": "Files disagree about case."},
    ])
    assert resp.status_code == 201, resp.text
    assert resp.json()["decision_points"][0]["hint"] == "Files disagree about case."


def test_a_decision_point_without_a_hint_is_still_valid(client: TestClient):
    """Hints are optional — exercises authored before them must keep saving."""
    token = _manager_token(client)
    resp = _create(client, token, decision_points=[{"text": "Blank lines?"}])
    assert resp.status_code == 201, resp.text
    assert resp.json()["decision_points"][0]["hint"] == ""


def test_uids_are_assigned_and_stable_across_an_edit(client: TestClient):
    """The debrief names a decision point by uid and a reveal names a check by
    uid, so a uid that changed on every save would break both."""
    token = _manager_token(client)
    created = _create(client, token).json()
    original = [p["point_uid"] for p in created["decision_points"]]
    assert all(original)

    resp = client.put(
        f"/exercises/{created['id']}",
        json={"decision_points": created["decision_points"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    assert [p["point_uid"] for p in resp.json()["decision_points"]] == original


def test_submission_limit_zero_is_accepted(client: TestClient):
    """0 means unlimited — a real value, not a missing one."""
    token = _manager_token(client)
    resp = _create(client, token, submission_limit=0)
    assert resp.status_code == 201, resp.text
    assert resp.json()["submission_limit"] == 0


def test_contract_is_required(client: TestClient):
    token = _manager_token(client)
    resp = _create(client, token, invocation_contract=None)
    assert resp.status_code == 422
    assert "invocation contract" in resp.json()["detail"].lower()


def test_contract_may_not_start_with_an_interpreter(client: TestClient):
    """MIRA installs the tool under the contract's first token and runs it for
    the student, so `python3 seqstat.py <file>` would shim `python3` itself. The
    author has to hear that at save time — the alternative is an exercise whose
    every run times out."""
    resp = _create(client, token=_manager_token(client),
                   invocation_contract="python3 seqstat.py <file>")
    assert resp.status_code == 422
    detail = resp.json()["detail"].lower()
    assert "interpreter" in detail


def test_decision_points_are_required(client: TestClient):
    token = _manager_token(client)
    resp = _create(client, token, decision_points=[])
    assert resp.status_code == 422
    assert "decision point" in resp.json()["detail"].lower()


def test_checks_are_required(client: TestClient):
    token = _manager_token(client)
    resp = _create(client, token, hidden_checks=[])
    assert resp.status_code == 422
    assert "check" in resp.json()["detail"].lower()


def test_check_must_invoke_the_contracted_tool(client: TestClient):
    """A check that never runs the tool would fail for the wrong reason, and the
    student — who cannot see the code — could never tell why."""
    token = _manager_token(client)
    resp = _create(client, token, hidden_checks=[{"label": "wrong", "code": "wordcount x.fa"}])
    assert resp.status_code == 422
    assert "seqstat" in resp.json()["detail"]


def test_renaming_the_tool_revalidates_saved_checks(client: TestClient):
    """Editing only the contract must not silently orphan checks saved against
    the old tool name."""
    token = _manager_token(client)
    created = _create(client, token).json()
    resp = client.put(
        f"/exercises/{created['id']}",
        json={"invocation_contract": "seqcount <file>"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "seqcount" in resp.json()["detail"]


def test_other_kinds_are_unaffected_by_the_new_validation(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Pair one", "mode": "driver", "focus": "medium"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["invocation_contract"] is None
    assert resp.json()["decision_points"] == []


# ---- Language: bash only ---------------------------------------------------
#
# The student's probe editor is bash and only bash, but the run resolves its
# language from the exercise row, so a python row runs a bash probe through
# python3 and every probe dies on a syntax error. Until a library mode exists
# there is nothing to choose, so the row is pinned rather than trusted.


def test_language_is_pinned_to_bash_on_create(client: TestClient):
    token = _manager_token(client)
    resp = _create(client, token, starter_code_language="python")
    assert resp.status_code == 201, resp.text
    assert resp.json()["starter_code_language"] == "bash"


def test_language_is_pinned_to_bash_on_update(client: TestClient):
    """An exercise saved as python before the pin is repaired by its next save."""
    token = _manager_token(client)
    created = _create(client, token).json()
    resp = client.put(
        f"/exercises/{created['id']}",
        json={"starter_code_language": "python"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["starter_code_language"] == "bash"


def test_language_pin_does_not_touch_other_kinds(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "Pair python", "mode": "driver",
            "focus": "medium", "starter_code_language": "python",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["starter_code_language"] == "python"


# ---- Completion is the checks, and only the checks -------------------------
#
# Ticked completion criteria are an LLM-judged definition that *replaces* the
# deterministic one (see summarizer._apply_criterion_linked_completion). For this
# kind the checks are the completion definition, so the fields are refused
# storage rather than silently outranking them.


def test_completion_criteria_are_stripped_on_create(client: TestClient):
    token = _manager_token(client)
    resp = _create(
        client, token,
        completion_criterion_uids=["crit-1"],
        completion_criteria="Student explains the tool's behaviour.",
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["completion_criterion_uids"] == []
    assert resp.json()["completion_criteria"] is None


def test_completion_criteria_are_stripped_on_update(client: TestClient):
    """Repairs a row saved with ticks before the checks became the sole signal."""
    token = _manager_token(client)
    created = _create(client, token).json()
    resp = client.put(
        f"/exercises/{created['id']}",
        json={"completion_criteria": "Anything at all"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["completion_criteria"] is None
    assert resp.json()["completion_criterion_uids"] == []


def test_an_exercise_with_no_objectives_saves(client: TestClient):
    """This kind need not sit in the course's objective structure at all: the
    checks define completion without help from a rubric."""
    token = _manager_token(client)
    resp = _create(client, token, objective_references=[])
    assert resp.status_code == 201, resp.text
    assert resp.json()["objective_references"] == []
