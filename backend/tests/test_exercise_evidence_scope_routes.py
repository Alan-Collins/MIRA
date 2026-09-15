"""Exercises that target no objective, and the observed-only evidence scope.

Targeting an objective used to be compulsory for anything students could reach.
That forced an AI-assisted development exercise — assessed on whatever Bash the
student happens to write — to name one arbitrary criterion, and it is now a
choice: an untargeted exercise is scored only on what its sessions show, against
its evidence scope. The publish guard keeps the one job worth keeping, catching
an exercise that lost its targets by accident, by asking for confirmation rather
than refusing.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    ).json()["token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _course(client: TestClient, token: str, slug: str) -> dict:
    """A run with a Bash section (module `bash-1`) and a Python section (`py-1`)."""
    course = client.post(
        "/courses", json={"slug": slug, "title": "Scope Run"}, headers=_headers(token)
    ).json()
    bash = client.post(
        f"/courses/{slug}/sections",
        json={"slug": "bash", "title": "Bash"},
        headers=_headers(token),
    ).json()
    python = client.post(
        f"/courses/{slug}/sections",
        json={"slug": "python", "title": "Python"},
        headers=_headers(token),
    ).json()
    bash_module = client.post(
        f"/courses/{slug}/modules",
        json={"section_id": bash["id"], "slug": "bash-1", "title": "Bash basics", "position": 1},
        headers=_headers(token),
    ).json()
    py_module = client.post(
        f"/courses/{slug}/modules",
        json={"section_id": python["id"], "slug": "py-1", "title": "Python basics", "position": 1},
        headers=_headers(token),
    ).json()
    client.post(
        f"/courses/{slug}/objectives",
        json={
            "module_id": bash_module["id"],
            "slug": "redirection",
            "label": "Redirect streams",
            "criteria": [{"label": "Student redirects stderr"}],
        },
        headers=_headers(token),
    )
    return {"course": course, "bash_module": bash_module, "py_module": py_module}


def _create(client: TestClient, token: str, **fields):
    payload = {"kind": "pair_coding", "title": "Scoped exercise", "status": "draft"}
    payload.update(fields)
    return client.post("/exercises", json=payload, headers=_headers(token))


# --- the confirmable guard --------------------------------------------------


def test_publishing_an_untargeted_exercise_asks_for_confirmation(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "guard-ask")
    created = _create(
        client, mgr, title="Untargeted draft",
        course_run_id=course["course"]["id"], module_id=course["bash_module"]["id"],
    )
    assert created.status_code == 201

    resp = client.put(
        f"/exercises/{created.json()['id']}",
        json={"status": "available"},
        headers=_headers(mgr),
    )

    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["code"] == "untargeted_confirmation_required"
    # Names what the sessions will actually be scored against, so the manager
    # is confirming a consequence rather than a rule.
    assert "Bash" in detail["message"]


def test_confirming_publishes_an_untargeted_exercise(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "guard-confirm")
    created = _create(
        client, mgr, title="Confirmed draft",
        course_run_id=course["course"]["id"], module_id=course["bash_module"]["id"],
    ).json()

    resp = client.put(
        f"/exercises/{created['id']}",
        json={"status": "available", "confirm_untargeted": True},
        headers=_headers(mgr),
    )

    assert resp.status_code == 200
    assert resp.json()["status"] == "available"


def test_an_already_published_untargeted_exercise_is_not_asked_again(client: TestClient):
    """Confirmed once is confirmed: later edits (a typo fix) must not re-ask."""
    mgr = _manager_token(client)
    course = _course(client, mgr, "guard-once")
    created = _create(
        client, mgr, title="Published untargeted", status="available",
        course_run_id=course["course"]["id"], confirm_untargeted=True,
    )
    assert created.status_code == 201

    resp = client.put(
        f"/exercises/{created.json()['id']}",
        json={"description": "Fixed a typo."},
        headers=_headers(mgr),
    )

    assert resp.status_code == 200


def test_creating_an_untargeted_exercise_straight_into_available_asks(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "guard-create")

    resp = _create(
        client, mgr, title="Born untargeted", status="available",
        course_run_id=course["course"]["id"],
    )

    assert resp.status_code == 409
    # No module and no scope: the fallback is the whole active rubric.
    assert "course run" in resp.json()["detail"]["message"]


def test_removing_the_last_target_from_a_published_exercise_asks(client: TestClient):
    """The accident the guard still exists for."""
    mgr = _manager_token(client)
    course = _course(client, mgr, "guard-remove")
    created = _create(
        client, mgr, title="Loses its target", status="available",
        course_run_id=course["course"]["id"],
        objective_references=[{"objective_slug": "redirection", "criterion_uids": []}],
    )
    assert created.status_code == 201

    resp = client.put(
        f"/exercises/{created.json()['id']}",
        json={"objective_references": []},
        headers=_headers(mgr),
    )

    assert resp.status_code == 409


def test_an_untargeted_draft_needs_no_confirmation(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "guard-draft")

    resp = _create(client, mgr, title="Quiet draft", course_run_id=course["course"]["id"])

    assert resp.status_code == 201


def test_publishing_without_a_course_run_is_still_refused_outright(client: TestClient):
    """Confirmation is for a choice. A missing run is not one: nothing resolves."""
    mgr = _manager_token(client)

    resp = _create(
        client, mgr, title="Runless", status="available", confirm_untargeted=True
    )

    assert resp.status_code == 422
    assert "course run" in resp.json()["detail"].lower()


# --- the evidence scope field -----------------------------------------------


def test_evidence_scope_is_saved_and_returned(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "scope-save")

    resp = _create(
        client, mgr, title="Scope saved",
        course_run_id=course["course"]["id"], module_id=course["py_module"]["id"],
        evidence_scope={"sections": ["bash", "bash"], "modules": ["py-1"]},
    )

    assert resp.status_code == 201
    assert resp.json()["evidence_scope"] == {"sections": ["bash"], "modules": ["py-1"]}


def test_exercises_default_to_an_empty_scope(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "scope-default")

    resp = _create(client, mgr, title="No scope", course_run_id=course["course"]["id"])

    assert resp.json()["evidence_scope"] == {"sections": [], "modules": []}


def test_an_unknown_scope_slug_is_refused(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "scope-unknown")

    resp = _create(
        client, mgr, title="Bad scope",
        course_run_id=course["course"]["id"],
        evidence_scope={"sections": ["rust"], "modules": []},
    )

    assert resp.status_code == 422
    assert "rust" in resp.json()["detail"]


def test_a_scope_without_a_course_run_is_refused(client: TestClient):
    mgr = _manager_token(client)

    resp = _create(
        client, mgr, title="Scope no run", evidence_scope={"sections": ["bash"]},
    )

    assert resp.status_code == 422


def test_the_confirmation_names_an_explicit_scope(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "scope-message")

    resp = _create(
        client, mgr, title="Explicit scope message", status="available",
        course_run_id=course["course"]["id"], module_id=course["py_module"]["id"],
        evidence_scope={"sections": ["bash"], "modules": []},
    )

    assert resp.status_code == 409
    message = resp.json()["detail"]["message"]
    assert "Bash" in message
    assert "Python" not in message


def test_updating_the_scope_is_a_divergent_edit(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "scope-update")
    created = _create(
        client, mgr, title="Scope edited", course_run_id=course["course"]["id"],
    ).json()

    impact = client.post(
        f"/exercises/{created['id']}/edit-impact",
        json={"evidence_scope": {"sections": ["python"], "modules": []}},
        headers=_headers(mgr),
    )
    resp = client.put(
        f"/exercises/{created['id']}",
        json={"evidence_scope": {"sections": ["python"], "modules": []}},
        headers=_headers(mgr),
    )

    assert impact.status_code == 200
    fields = {f["field"]: f for f in impact.json()["fields"]}
    assert fields["evidence_scope_json"]["severity"] == "divergent"
    assert resp.status_code == 200
    assert resp.json()["evidence_scope"] == {"sections": ["python"], "modules": []}


def test_resubmitting_an_empty_scope_is_not_an_edit(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "scope-noop")
    created = _create(
        client, mgr, title="Scope untouched", course_run_id=course["course"]["id"],
    ).json()

    impact = client.post(
        f"/exercises/{created['id']}/edit-impact",
        json={"evidence_scope": {"sections": [], "modules": []}},
        headers=_headers(mgr),
    )

    assert "evidence_scope_json" not in {f["field"] for f in impact.json()["fields"]}


# --- TA office hours ----------------------------------------------------------


def test_a_ta_topic_may_target_no_objective(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "ta-untargeted")

    resp = client.post(
        "/exercises",
        json={
            "kind": "ta_office_hours",
            "title": "Explain pipes",
            "status": "draft",
            "course_run_id": course["course"]["id"],
            "ta_topics": [
                {
                    "uid": "t1",
                    "question": "Why does my pipe lose stderr?",
                    "objective_references": [],
                    "expected_answers": ["Pipes carry stdout only."],
                }
            ],
        },
        headers=_headers(mgr),
    )

    assert resp.status_code == 201
    assert resp.json()["objective_references"] == []
