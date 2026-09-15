"""Exercise HTTP endpoints: CRUD, activate, get_active."""

from __future__ import annotations

import os
import json

from fastapi.testclient import TestClient

from .conftest import publishable_scope


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post("/users", json={"username": "regular", "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
    return client.post("/auth/login", json={"username": "regular", "password": "securepass12345"}).json()["token"]


def _create_course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "intro-python-spring-2027", "title": "Intro Python"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "tuples", "title": "Tuples", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "tuple-mutability",
            "label": "Tuple mutability",
            "description": "Explain tuple immutability.",
            "criteria": [{"label": "Student predicts tuple assignment raises TypeError"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    return {"course": course, "module": module, "objective": objective}


def _ta_topic(uid: str = "tuple-mutability-topic", question: str | None = None) -> dict:
    return {
        "uid": uid,
        "question": question or "Why are tuples immutable?",
        "objective_references": [
            {"objective_slug": "tuple-mutability", "criterion_uids": []}
        ],
        "expected_answers": ["Tuples cannot be reassigned after creation."],
    }


def _ta_exercise_payload(
    refs: dict,
    *,
    title: str = "TA Exercise",
    uid: str = "tuple-mutability-topic",
    status: str = "draft",
) -> dict:
    return {
        "kind": "ta_office_hours",
        "title": title,
        "course_run_id": refs["course"]["id"],
        "module_id": refs["module"]["id"],
        "status": status,
        "ta_topics": [_ta_topic(uid=uid)],
    }


# ---------------------------------------------------------------------------
# POST /exercises — create (manager only)
# ---------------------------------------------------------------------------

def test_create_exercise_success(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    resp = client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Intro Python"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["title"] == "Intro Python"
    assert data["kind"] == "ta_office_hours"
    assert data["topics"] is None
    assert data["ta_topics"][0]["question"] == "Why are tuples immutable?"
    assert data["objective_references"] == [
        {
            "objective_slug": "tuple-mutability",
            "criterion_uids": [],
        }
    ]


def test_create_ta_exercise_per_topic_criteria_round_trip(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    coverage = client.get(
        f"/courses/{refs['course']['slug']}/coverage",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    crit_uid = coverage["objectives"][0]["criteria"][0]["criterion_uid"]

    payload = _ta_exercise_payload(refs, title="Per Topic Criteria")
    payload["ta_topics"][0]["objective_references"] = [
        {"objective_slug": "tuple-mutability", "criterion_uids": [crit_uid]}
    ]
    resp = client.post(
        "/exercises", json=payload, headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    # Exercise-level references are the union of the per-topic references, so a
    # topic that narrows to a criterion subset keeps that subset at exercise level.
    assert data["objective_references"] == [
        {"objective_slug": "tuple-mutability", "criterion_uids": [crit_uid]}
    ]
    # Per-topic references + expected answers round-trip in the manager view.
    topic = data["ta_topics"][0]
    assert topic["objective_references"] == [
        {"objective_slug": "tuple-mutability", "criterion_uids": [crit_uid]}
    ]
    assert topic["expected_answers"] == ["Tuples cannot be reassigned after creation."]


def test_create_ta_exercise_requires_a_topic_answer(client: TestClient):
    """A topic may target no objective (see test_exercise_evidence_scope_routes),
    but without an expected answer the AI student never has grounds to be done."""
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)

    no_answer = _ta_exercise_payload(refs)
    no_answer["ta_topics"][0]["expected_answers"] = []
    resp = client.post(
        "/exercises", json=no_answer, headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 422
    assert "expected answer" in resp.json()["detail"]


def test_create_ta_exercise_rejects_legacy_topics(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Intro Python", "topics": "Lists\nTuples"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "ta_topics" in resp.json()["detail"]


def test_create_ta_exercise_requires_approved_objective_links(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    missing_link = _ta_exercise_payload(refs)
    missing_link["ta_topics"][0]["objective_references"][0]["objective_slug"] = "missing-objective"
    resp = client.post(
        "/exercises",
        json=missing_link,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "Unknown objective_slug" in resp.json()["detail"]

    pending = client.post(
        f"/courses/{refs['course']['slug']}/objectives",
        json={
            "module_id": refs["module"]["id"],
            "slug": "candidate-objective",
            "label": "Candidate objective",
            "status": "candidate",
            "criteria": [{"label": "Student demonstrates the candidate objective"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert pending["status"] == "candidate"
    unapproved_link = _ta_exercise_payload(refs)
    unapproved_link["ta_topics"][0]["objective_references"][0]["objective_slug"] = "candidate-objective"
    resp = client.post(
        "/exercises",
        json=unapproved_link,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "approved" in resp.json()["detail"]


def test_create_exercise_accepts_schedule_objectives_and_private_hidden_tests(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tuple Drill",
            "slug": "tuple-drill",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "status": "scheduled",
            "available_from": "2026-05-10T11:00:00+00:00",
            "available_until": "2026-05-11T11:00:00+00:00",
            "objective_references": [
                {"objective_slug": "tuple-mutability"},
            ],
            "completion_criteria": "Student completes the tuple mutation explanation.",
            "hidden_tests": "assert solve() == 42",
            "starter_code_language": "python",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["slug"] == "tuple-drill"
    assert data["course_run_id"] == refs["course"]["id"]
    assert data["module_id"] == refs["module"]["id"]
    assert data["status"] == "scheduled"
    assert data["objective_references"] == [
        {
            "objective_slug": "tuple-mutability",
            "criterion_uids": [],
        },
    ]
    assert data["completion_criteria"] == "Student completes the tuple mutation explanation."
    assert data["hidden_tests"] == "assert solve() == 42"
    # hidden_test_language has been retired; the runtime derives it from starter_code_language.
    assert "hidden_test_language" not in data


def test_create_and_update_exercise_round_trips_before_script(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Setup Drill",
            "starter_code_language": "python",
            "before_script": "mkdir -p data\necho seed > data/in.txt\n",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    ex_id = resp.json()["id"]
    assert resp.json()["before_script"] == "mkdir -p data\necho seed > data/in.txt\n"

    updated = client.put(
        f"/exercises/{ex_id}",
        json={"before_script": "touch ready\n"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert updated.status_code == 200
    assert updated.json()["before_script"] == "touch ready\n"


def test_student_active_list_never_exposes_before_script(client: TestClient):
    token = _manager_token(client)
    student = _user_token(client)
    client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Hidden Setup",
            "status": "available",
            "starter_code_language": "python",
            "before_script": "echo SECRET-SETUP\n",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, token),
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    resp = client.get(
        "/exercises/active-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {student}"},
    )
    assert resp.status_code == 200
    assert "before_script" not in resp.text
    assert "SECRET-SETUP" not in resp.text


def test_create_exercise_rejects_duplicate_title_within_kind(client: TestClient):
    token = _manager_token(client)
    first = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Tuple Drill"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": " tuple drill "},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert duplicate.status_code == 409
    assert "title" in duplicate.json()["detail"].lower()

    refs = _create_course_with_objective(client, token)
    other_kind = client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Tuple Drill"),
        headers={"Authorization": f"Bearer {token}"},
    )
    assert other_kind.status_code == 201


def test_create_exercise_rejects_duplicate_slug_within_course_run(client: TestClient):
    """Slug is the identity a course package exports under, so two exercises sharing
    one in a run make the whole run un-importable. The slug field is hand-editable,
    so a unique title does not imply a unique slug."""
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    run_id = refs["course"]["id"]
    first = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tuple Drill",
            "slug": "tuple-drill",
            "course_run_id": run_id,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/exercises",
        json={
            "kind": "broken_code",
            "title": "A Different Title",
            "slug": "tuple-drill",
            "course_run_id": run_id,
            "starter_code": "print(1)",
            "hidden_tests": "assert True",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == (
        "Exercise slug already exists in this course run. Rename to a unique slug."
    )


def test_create_exercise_allows_same_slug_in_a_different_course_run(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    other = client.post(
        "/courses",
        json={"slug": "intro-python-fall-2027", "title": "Intro Python Fall"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()

    for run_id in (refs["course"]["id"], other["id"]):
        resp = client.post(
            "/exercises",
            json={
                "kind": "pair_coding",
                "title": f"Tuple Drill {run_id}",
                "slug": "tuple-drill",
                "course_run_id": run_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        assert resp.status_code == 201, resp.text


def test_test_draft_may_reuse_its_source_exercise_slug(client: TestClient):
    """A test draft is a scratch copy of the exercise being edited — it carries the
    same slug on purpose, so slug uniqueness must not block test-driving."""
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    source = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tuple Drill",
            "slug": "tuple-drill",
            "course_run_id": refs["course"]["id"],
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()

    draft = client.post(
        "/exercises/test-draft",
        json={
            "kind": "pair_coding",
            "title": "Tuple Drill",
            "slug": "tuple-drill",
            "course_run_id": refs["course"]["id"],
            "source_exercise_id": source["id"],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert draft.status_code == 200, draft.text


def test_update_exercise_rejects_duplicate_slug_within_course_run(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    run_id = refs["course"]["id"]
    first = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "First",
            "slug": "first-drill",
            "course_run_id": run_id,
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    second = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Second",
            "slug": "second-drill",
            "course_run_id": run_id,
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()

    unchanged = client.put(
        f"/exercises/{first['id']}",
        json={"slug": "first-drill"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert unchanged.status_code == 200

    duplicate = client.put(
        f"/exercises/{second['id']}",
        json={"slug": "first-drill"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert duplicate.status_code == 409
    assert "slug" in duplicate.json()["detail"].lower()


def test_create_exercise_unauthenticated(client: TestClient):
    resp = client.post("/exercises", json={"kind": "ta_office_hours", "title": "T"})
    assert resp.status_code == 401


def test_create_exercise_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# GET /exercises?kind=... — list (manager only)
# ---------------------------------------------------------------------------

def test_list_exercises_success(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Ex1", uid="ex1-topic"),
        headers={"Authorization": f"Bearer {token}"},
    )
    client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Ex2", uid="ex2-topic"),
        headers={"Authorization": f"Bearer {token}"},
    )
    resp = client.get(
        "/exercises?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    titles = {e["title"] for e in resp.json()}
    assert "Ex1" in titles
    assert "Ex2" in titles


def test_list_exercises_unauthenticated(client: TestClient):
    resp = client.get("/exercises?kind=ta_office_hours")
    assert resp.status_code == 401


def test_list_exercises_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/exercises?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# PUT /exercises/{id} — update (manager only)
# ---------------------------------------------------------------------------

def test_update_exercise_success(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    create_resp = client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Old"),
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = create_resp.json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "New Title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["title"] == "New Title"


def test_update_exercise_rejects_duplicate_title_within_kind(client: TestClient):
    token = _manager_token(client)
    first = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "First"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    second = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Second"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()

    same_title = client.put(
        f"/exercises/{first['id']}",
        json={"title": " First "},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert same_title.status_code == 200

    duplicate = client.put(
        f"/exercises/{second['id']}",
        json={"title": "first"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert duplicate.status_code == 409


def test_update_exercise_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.put(
        "/exercises/9999",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_update_exercise_unauthenticated(client: TestClient):
    resp = client.put("/exercises/1", json={"title": "x"})
    assert resp.status_code == 401


def test_update_exercise_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.put(
        "/exercises/1",
        json={"title": "x"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_active_list_uses_scheduled_availability_and_hides_private_fields(client: TestClient):
    mgr = _manager_token(client)
    user = _user_token(client)
    visible_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Visible",
            "status": "available",
            "hidden_tests": "assert secret()",
            "starter_code_language": "python",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    from datetime import datetime, timedelta, timezone
    now = datetime.now(timezone.utc)
    future_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Future",
            "status": "scheduled",
            "available_from": (now + timedelta(days=1)).isoformat(),
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    draft_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Draft", "status": "draft"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    expired_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Expired",
            "status": "available",
            "available_until": (now - timedelta(days=1)).isoformat(),
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    archived_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Archived",
            "status": "archived",
            "archived_at": "2026-05-10T10:00:00+00:00",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    resp = client.get(
        "/exercises/active-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert [item["id"] for item in data] == [visible_id]
    assert all("hidden_tests" not in item for item in data)
    assert all("hidden_test_language" not in item for item in data)
    assert {future_id, draft_id, expired_id, archived_id}.isdisjoint({item["id"] for item in data})

    # A student passing a future `at` must not preview scheduled exercises.
    time_travel = client.get(
        f"/exercises/active-list?kind=pair_coding&at={(now + timedelta(days=2)).isoformat()}",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert time_travel.status_code == 200
    assert future_id not in {item["id"] for item in time_travel.json()}


def test_student_ta_exercise_response_omits_answer_key(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    client.post(
        "/exercises",
        json=_ta_exercise_payload(refs, title="Visible TA", status="available"),
        headers={"Authorization": f"Bearer {mgr}"},
    )

    user = _user_token(client)
    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    item = resp.json()[0]
    assert item["ta_topics"] == [
        {"uid": "tuple-mutability-topic", "question": "Why are tuples immutable?"}
    ]
    assert item["objective_references"] == []
    assert item["completion_criteria"] is None
    blob = json.dumps(item)
    assert "expected_components" not in blob
    assert "expected_answers" not in blob
    assert "Tuples cannot be reassigned" not in blob


def test_completion_criterion_uids_subset_validation(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    coverage = client.get(
        f"/courses/{refs['course']['slug']}/coverage",
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()
    crit_uid = coverage["objectives"][0]["criteria"][0]["criterion_uid"]

    # A completion criterion that IS among the targeted (whole-rubric) criteria saves.
    ok = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Linked Completion",
            "status": "available",
            "course_run_id": refs["course"]["id"],
            "objective_references": [
                {"objective_slug": "tuple-mutability", "criterion_uids": []}
            ],
            "completion_criterion_uids": [crit_uid],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["completion_criterion_uids"] == [crit_uid]

    # A completion criterion outside the targeted set is rejected.
    bad = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Bad Completion",
            "status": "available",
            "course_run_id": refs["course"]["id"],
            "objective_references": [
                {"objective_slug": "tuple-mutability", "criterion_uids": []}
            ],
            "completion_criterion_uids": ["not-a-real-uid"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert bad.status_code == 422, bad.text


def test_student_pair_coding_response_omits_grading_rubric(client: TestClient):
    """pair_coding student payloads must not expose the grading rubric
    (objective success criteria / completion criteria) — consistent with the
    ta_office_hours and broken_code treatment."""
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    create = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Rubric Hidden",
            "status": "available",
            "course_run_id": refs["course"]["id"],
            "objective_references": [
                {"objective_slug": "tuple-mutability"}
            ],
            "completion_criteria": "All visible checks pass",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert create.status_code == 201, create.text
    # Managers still see the rubric.
    assert create.json()["completion_criteria"] == "All visible checks pass"
    assert create.json()["objective_references"] != []

    user = _user_token(client)
    resp = client.get(
        "/exercises/active-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    item = resp.json()[0]
    assert item["objective_references"] == []
    assert item["completion_criteria"] is None


# ---------------------------------------------------------------------------
# POST /exercises/{id}/debug/hidden-tests (manager only)
# ---------------------------------------------------------------------------


class _StubRunner:
    def __init__(self, result):
        self.result = result
        self.calls: list[tuple[str, str, str]] = []
        self.kwargs: list[dict] = []

    async def run(self, script: str, language: str, args: str = "", **kwargs):
        self.calls.append((script, language, args))
        self.kwargs.append(kwargs)
        if self.result.exit_code == 0:
            from mira.execution.types import RunResult
            return RunResult(
                stdout=_echo_sentinel(script, self.result.stdout),
                stderr=self.result.stderr,
                exit_code=0,
                # Carried through so a test can stage measured usage on the
                # canned result and assert what the endpoint reports.
                duration_ms=self.result.duration_ms,
                peak_mem_mb=self.result.peak_mem_mb,
                oom_killed=self.result.oom_killed,
            )
        return self.result

def _echo_sentinel(script: str, stdout: str) -> str:
    """Simulate a successful hidden-test run: append the script's sentinel line."""
    for line in script.splitlines():
        if "__MIRA_HIDDEN_OK_" in line:
            tail = line.split("__MIRA_HIDDEN_OK_")[-1]
            token = tail.split("'")[0].split('"')[0]
            return f"{stdout}__MIRA_HIDDEN_OK_{token}\n"
    return stdout



def _install_runner(client: TestClient, result):
    from mira.execution.types import RunResult
    if not isinstance(result, RunResult):
        result = RunResult(**result)
    stub = _StubRunner(result)
    original = client.app.state.runner
    client.app.state.runner = stub
    return stub, original


def _create_pair_with_hidden_tests(client: TestClient, token: str, **overrides) -> int:
    payload = {
        "kind": "pair_coding",
        "title": overrides.pop("title", "Tuple Drill"),
        "hidden_tests": overrides.pop("hidden_tests", "assert solve() == 42"),
        "starter_code_language": overrides.pop("starter_code_language", "python"),
        **overrides,
    }
    resp = client.post(
        "/exercises", json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_debug_hidden_tests_runs_candidate_solution_and_reports_passed(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(
        client, token, hidden_tests="assert solve() == 42",
    )
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            f"/exercises/{ex_id}/debug/hidden-tests",
            json={"candidate_solution": "def solve():\n    return 42\n"},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "passed"
    assert body["exit_code"] == 0
    assert body["language"] == "python"
    # Stub received the concatenated script and the configured language.
    assert len(stub.calls) == 1
    script, language, _args = stub.calls[0]
    assert language == "python"
    assert "def solve():" in script
    assert "assert solve() == 42" in script


def test_debug_hidden_tests_runs_the_stored_before_script(client: TestClient):
    """The saved-exercise diagnostic must run the exercise's setup script so it
    exercises the same before-script -> student path a real session does."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(
        client, token, before_script="touch a.txt b.txt\n",
    )
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            f"/exercises/{ex_id}/debug/hidden-tests",
            json={"candidate_solution": "def solve():\n    return 42\n"},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert stub.kwargs[0].get("before_script") == "touch a.txt b.txt\n"


def test_debug_hidden_tests_reports_failed_with_stderr(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(client, token)
    _install_runner(
        client,
        RunResult(stdout="", stderr="AssertionError: 41 != 42", exit_code=1),
    )
    resp = client.post(
        f"/exercises/{ex_id}/debug/hidden-tests",
        json={"candidate_solution": "def solve():\n    return 41\n"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "failed"
    assert body["exit_code"] == 1
    assert "AssertionError" in body["stderr"]


def test_debug_hidden_tests_rejects_empty_candidate_solution(client: TestClient):
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(client, token)
    resp = client.post(
        f"/exercises/{ex_id}/debug/hidden-tests",
        json={"candidate_solution": "   \n  "},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "candidate_solution" in resp.text


def test_debug_hidden_tests_404_when_exercise_missing(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/9999/debug/hidden-tests",
        json={"candidate_solution": "print('ok')"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_debug_hidden_tests_400_when_no_hidden_tests_configured(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "No Tests"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.post(
        f"/exercises/{ex_id}/debug/hidden-tests",
        json={"candidate_solution": "print('ok')"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400
    assert "hidden tests" in resp.text.lower()


def test_debug_hidden_tests_requires_manager(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(client, mgr)
    user = _user_token(client)
    resp = client.post(
        f"/exercises/{ex_id}/debug/hidden-tests",
        json={"candidate_solution": "print('ok')"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 403


def test_debug_hidden_tests_unauthenticated(client: TestClient):
    resp = client.post(
        "/exercises/1/debug/hidden-tests",
        json={"candidate_solution": "print('ok')"},
    )
    assert resp.status_code == 401


def test_debug_hidden_tests_uses_starter_code_language(client: TestClient):
    """With hidden_test_language retired, runtime must derive language from
    starter_code_language (or default to python)."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(
        client, token, starter_code_language="bash",
        hidden_tests='[ "$RESULT" = "ok" ]',
    )
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            f"/exercises/{ex_id}/debug/hidden-tests",
            json={"candidate_solution": "RESULT=ok\n"},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert resp.json()["language"] == "bash"
    assert stub.calls[0][1] == "bash"


# ---------------------------------------------------------------------------
# POST /exercises/debug/hidden-tests (ad-hoc; no saved exercise required)
# ---------------------------------------------------------------------------


def test_adhoc_debug_hidden_tests_runs_supplied_tests_and_reports_passed(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            "/exercises/debug/hidden-tests",
            json={
                "hidden_tests": "assert solve() == 42",
                "candidate_solution": "def solve():\n    return 42\n",
                "language": "python",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "passed"
    assert body["language"] == "python"
    script, language, _args = stub.calls[0]
    assert language == "python"
    assert "def solve():" in script
    assert "assert solve() == 42" in script


def test_adhoc_debug_hidden_tests_defaults_language_to_python(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            "/exercises/debug/hidden-tests",
            json={
                "hidden_tests": "assert solve() == 42",
                "candidate_solution": "def solve():\n    return 42\n",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert resp.json()["language"] == "python"
    assert stub.calls[0][1] == "python"


def test_adhoc_debug_hidden_tests_forwards_before_script(client: TestClient):
    """The ad-hoc diagnostic forwards the editor's (possibly unsaved) setup
    script so a manager can iterate on before_script + tests together."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            "/exercises/debug/hidden-tests",
            json={
                "hidden_tests": "assert solve() == 42",
                "candidate_solution": "def solve():\n    return 42\n",
                "before_script": "touch a.txt b.txt\n",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert stub.kwargs[0].get("before_script") == "touch a.txt b.txt\n"


def test_adhoc_debug_hidden_tests_omits_before_script_when_absent(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            "/exercises/debug/hidden-tests",
            json={
                "hidden_tests": "assert solve() == 42",
                "candidate_solution": "def solve():\n    return 42\n",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert "before_script" not in stub.kwargs[0]


def test_adhoc_debug_hidden_tests_rejects_blank_hidden_tests(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/hidden-tests",
        json={"hidden_tests": "   ", "candidate_solution": "print('ok')"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_adhoc_debug_hidden_tests_rejects_unsupported_language(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/hidden-tests",
        json={
            "hidden_tests": "assert True",
            "candidate_solution": "print('ok')",
            "language": "ruby",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400
    assert "language" in resp.text.lower()


def test_adhoc_debug_hidden_tests_requires_manager(client: TestClient):
    user = _user_token(client)
    resp = client.post(
        "/exercises/debug/hidden-tests",
        json={"hidden_tests": "assert True", "candidate_solution": "print('ok')"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 403


def test_adhoc_debug_hidden_tests_mounts_saved_exercise_data_files(client: TestClient):
    """When editing a saved exercise, the ad-hoc hidden-tests diagnostic mounts
    its uploaded data files so a setup script (or test) that reads them can be
    exercised end to end — mirroring the predict-run-snippet path."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    created = client.post(
        "/exercises",
        json={
            "kind": "pair",
            "title": "Reads data",
            "hidden_tests": "assert True",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = created.json()["id"]
    up = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"a,b,c\n", "text/csv")},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert up.status_code == 201, up.text

    stub, original = _install_runner(client, RunResult(stdout="", stderr="", exit_code=0))
    try:
        resp = client.post(
            "/exercises/debug/hidden-tests",
            json={
                "hidden_tests": "assert True",
                "candidate_solution": "print(open('data.csv').read())",
                "language": "python",
                "exercise_id": ex_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    data_files = stub.kwargs[0].get("data_files") or []
    assert any(name == "data.csv" for name, _path in data_files)


def test_adhoc_debug_hidden_tests_without_exercise_id_mounts_no_data_files(client: TestClient):
    """Without an exercise_id (creating a brand-new exercise), there is no saved
    exercise to source files from, so none are mounted."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(client, RunResult(stdout="", stderr="", exit_code=0))
    try:
        resp = client.post(
            "/exercises/debug/hidden-tests",
            json={
                "hidden_tests": "assert True",
                "candidate_solution": "print('ok')",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert "data_files" not in stub.kwargs[0]


def test_adhoc_debug_hidden_tests_unknown_exercise_id_404(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/hidden-tests",
        json={
            "hidden_tests": "assert True",
            "candidate_solution": "print('ok')",
            "exercise_id": 999999,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Resource reporting on the authoring diagnostics
# ---------------------------------------------------------------------------

def test_adhoc_debug_hidden_tests_asks_the_runner_to_measure_resources(client: TestClient):
    """The author's own test run is the only place the real cost is observable."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(client, RunResult(stdout="", stderr="", exit_code=0))
    try:
        client.post(
            "/exercises/debug/hidden-tests",
            json={
                "hidden_tests": "assert solve() == 42",
                "candidate_solution": "def solve():\n    return 42\n",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert stub.kwargs[0]["collect_metrics"] is True


def test_adhoc_debug_hidden_tests_reports_usage_against_the_default_limits(client: TestClient):
    from mira.execution.types import DEFAULT_MEM_LIMIT_MB, RunResult
    token = _manager_token(client)
    _install_runner(
        client,
        RunResult(stdout="", stderr="", exit_code=0, duration_ms=1200, peak_mem_mb=32.0),
    )
    resp = client.post(
        "/exercises/debug/hidden-tests",
        json={
            "hidden_tests": "assert solve() == 42",
            "candidate_solution": "def solve():\n    return 42\n",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    resources = resp.json()["resources"]
    assert resources["peak_mem_mb"] == 32.0
    assert resources["duration_ms"] == 1200
    assert resources["mem_limit_mb"] == DEFAULT_MEM_LIMIT_MB
    assert resources["warnings"] == []


def test_debug_hidden_tests_reports_usage_against_the_exercises_own_limits(client: TestClient):
    """Percentages must be against the limits this exercise really runs at."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(
        client, token, run_mem_limit_mb=512, run_timeout_s=30,
    )
    _install_runner(
        client,
        RunResult(stdout="", stderr="", exit_code=0, duration_ms=3000, peak_mem_mb=256.0),
    )
    resp = client.post(
        f"/exercises/{ex_id}/debug/hidden-tests",
        json={"candidate_solution": "def solve():\n    return 42\n"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    resources = resp.json()["resources"]
    assert resources["mem_limit_mb"] == 512
    assert resources["timeout_s"] == 30
    assert resources["mem_pct"] == 50.0
    assert resources["time_pct"] == 10.0
    assert resources["warnings"] == []


def test_debug_hidden_tests_warns_when_the_run_nearly_exhausts_the_memory_limit(
    client: TestClient,
):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(client, token, run_mem_limit_mb=512)
    _install_runner(
        client,
        RunResult(stdout="", stderr="", exit_code=0, duration_ms=1000, peak_mem_mb=500.0),
    )
    resp = client.post(
        f"/exercises/{ex_id}/debug/hidden-tests",
        json={"candidate_solution": "def solve():\n    return 42\n"},
        headers={"Authorization": f"Bearer {token}"},
    )
    warnings = resp.json()["resources"]["warnings"]
    assert len(warnings) == 1
    assert "memory" in warnings[0].lower()


def test_debug_predict_run_snippet_reports_resource_usage(client: TestClient):
    """Predict-run snippets run student-visible code too, so they cost the same."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client,
        RunResult(stdout="ok\n", stderr="", exit_code=0, duration_ms=800, peak_mem_mb=48.0),
    )
    try:
        resp = client.post(
            "/exercises/debug/predict-run-snippet",
            json={"code": "print('ok')", "language": "python"},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert stub.kwargs[0]["collect_metrics"] is True
    assert resp.json()["resources"]["peak_mem_mb"] == 48.0


def test_debug_predict_run_snippet_runs_code_and_returns_output(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client, RunResult(stdout="hello\n", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            "/exercises/debug/predict-run-snippet",
            json={"code": "print('hello')", "language": "python"},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["stdout"] == "hello\n"
    assert data["exit_code"] == 0
    assert data["language"] == "python"
    assert data["setup_failed"] is False
    # The stored snippet itself is what runs (not any wrapper).
    assert stub.calls[0][0] == "print('hello')"
    assert stub.calls[0][1] == "python"


def test_debug_predict_run_snippet_forwards_before_script(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client, RunResult(stdout="seed\n", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            "/exercises/debug/predict-run-snippet",
            json={
                "code": "print(open('in.txt').read())",
                "language": "python",
                "before_script": "echo seed > in.txt",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert stub.kwargs[0].get("before_script") == "echo seed > in.txt"


def test_debug_predict_run_snippet_omits_before_script_when_absent(client: TestClient):
    from mira.execution.types import RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client, RunResult(stdout="", stderr="", exit_code=0),
    )
    try:
        resp = client.post(
            "/exercises/debug/predict-run-snippet",
            json={"code": "print(1)", "language": "python"},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert "before_script" not in stub.kwargs[0]


def test_debug_predict_run_snippet_reports_setup_failure(client: TestClient):
    from mira.execution.types import SETUP_FAILED_MARKER, RunResult
    token = _manager_token(client)
    stub, original = _install_runner(
        client,
        RunResult(stdout="", stderr=f"boom\n{SETUP_FAILED_MARKER}\n", exit_code=1),
    )
    try:
        resp = client.post(
            "/exercises/debug/predict-run-snippet",
            json={
                "code": "print(1)",
                "language": "python",
                "before_script": "exit 1",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["setup_failed"] is True
    # The internal marker never leaks into the surfaced output.
    assert SETUP_FAILED_MARKER not in data["stderr"]


def test_debug_predict_run_snippet_mounts_saved_exercise_data_files(client: TestClient):
    """When editing a saved exercise, the diagnostic mounts its uploaded data
    files so a snippet that reads them can actually be tested."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    created = client.post(
        "/exercises",
        json={
            "kind": "predict_run",
            "title": "Reads data",
            "prediction_items": [{"language": "python", "code": "print(open('data.csv').read())"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = created.json()["id"]
    up = client.post(
        f"/exercises/{ex_id}/files",
        files={"file": ("data.csv", b"a,b,c\n", "text/csv")},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert up.status_code == 201, up.text

    stub, original = _install_runner(client, RunResult(stdout="a,b,c\n", stderr="", exit_code=0))
    try:
        resp = client.post(
            "/exercises/debug/predict-run-snippet",
            json={
                "code": "print(open('data.csv').read())",
                "language": "python",
                "exercise_id": ex_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    data_files = stub.kwargs[0].get("data_files") or []
    assert any(name == "data.csv" for name, _path in data_files)


def test_debug_predict_run_snippet_overrides_stored_before_script(client: TestClient):
    """With exercise_id, the editor's current setup text wins over any stored one
    (so the author iterates on unsaved changes, not the persisted value)."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    created = client.post(
        "/exercises",
        json={
            "kind": "predict_run",
            "title": "Setup edit",
            "prediction_items": [
                {"language": "python", "code": "print(1)", "before_script": "echo stored > f"},
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    ex_id = created.json()["id"]
    stub, original = _install_runner(client, RunResult(stdout="", stderr="", exit_code=0))
    try:
        resp = client.post(
            "/exercises/debug/predict-run-snippet",
            json={
                "code": "print(1)",
                "language": "python",
                "before_script": "echo edited > f",
                "exercise_id": ex_id,
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.runner = original
    assert resp.status_code == 200, resp.text
    assert stub.kwargs[0].get("before_script") == "echo edited > f"


def test_debug_predict_run_snippet_unknown_exercise_id_404(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/predict-run-snippet",
        json={"code": "print(1)", "language": "python", "exercise_id": 999999},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_debug_predict_run_snippet_rejects_blank_code(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/predict-run-snippet",
        json={"code": "   ", "language": "python"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_debug_predict_run_snippet_rejects_unsupported_language(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/debug/predict-run-snippet",
        json={"code": "print(1)", "language": "ruby"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 400


def test_debug_predict_run_snippet_requires_manager(client: TestClient):
    user = _user_token(client)
    resp = client.post(
        "/exercises/debug/predict-run-snippet",
        json={"code": "print(1)", "language": "python"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 403


def test_create_exercise_does_not_expose_hidden_test_language(client: TestClient):
    """Response payloads no longer carry hidden_test_language."""
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Has Tests",
            "hidden_tests": "assert solve()",
            "starter_code_language": "python",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert "hidden_test_language" not in resp.json()


def test_create_exercise_ignores_legacy_hidden_test_language_payload(client: TestClient):
    """Clients that still send hidden_test_language must not 422 (back-compat)."""
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Legacy Body",
            "hidden_tests": "assert solve()",
            "hidden_test_language": "python",  # ignored, not rejected
            "starter_code_language": "python",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    assert "hidden_test_language" not in resp.json()


def test_debug_hidden_tests_does_not_persist_run(client: TestClient):
    """Debug runs must not leak into the hidden_test_runs evidence table."""
    from mira.execution.types import RunResult
    token = _manager_token(client)
    ex_id = _create_pair_with_hidden_tests(client, token)
    _install_runner(client, RunResult(stdout="", stderr="", exit_code=0))
    resp = client.post(
        f"/exercises/{ex_id}/debug/hidden-tests",
        json={"candidate_solution": "def solve():\n    return 42\n"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200

    # No HiddenTestRun should have been written.
    import sqlite3
    db_path = client._mira_db_path  # type: ignore[attr-defined]
    con = sqlite3.connect(db_path)
    try:
        count = con.execute(
            "SELECT COUNT(*) FROM hidden_test_runs WHERE exercise_id = ?",
            (ex_id,),
        ).fetchone()[0]
    finally:
        con.close()
    assert count == 0


def test_debug_availability_returns_reason_and_private_summary(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Future",
            "status": "scheduled",
            "available_from": "2026-05-10T13:00:00+00:00",
            # A student-reachable exercise must name the run its objective is in.
            "course_run_id": refs["course"]["id"],
            "objective_references": [
                {"objective_slug": "tuple-mutability"}
            ],
            "completion_criteria": "Student completes the explanation.",
            "hidden_tests": "assert solve() == 42",
            "starter_code_language": "python",
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.get(
        f"/exercises/{ex_id}/debug/availability?at=2026-05-10T12:00:00+00:00",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["visible"] is False
    assert data["reason"] == "before_available_from"
    assert data["hidden_tests_present"] is True
    assert "hidden_test_language" not in data
    assert "hidden_tests" not in data
    assert data["objective_references"][0]["objective_slug"] == "tuple-mutability"
    assert data["completion_criteria"] == "Student completes the explanation."


# ---------------------------------------------------------------------------
# DELETE /exercises/{id} (manager only)
# ---------------------------------------------------------------------------

def test_delete_exercise_success(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "To Delete"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.delete(
        f"/exercises/{ex_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204
    list_resp = client.get(
        "/exercises?kind=pair_coding",
        headers={"Authorization": f"Bearer {token}"},
    )
    ids = [e["id"] for e in list_resp.json()]
    assert ex_id not in ids


async def _seed_reference_rows(client: TestClient, exercise_id: int) -> None:
    """A hidden-test run and a learning-evidence event against this exercise.

    Both tables reference ``exercises`` without ON DELETE CASCADE, which is the
    ordinary state of any exercise students have actually worked through.
    """
    from mira.storage.evidence_repository import EvidenceRepository

    repo = EvidenceRepository(client.app.state.repo._conn)
    await repo.create_hidden_test_run(
        run_uid="htr-del", conv_id="pair-del", exercise_id=exercise_id, user_id=None,
        code_snapshot="x = 1", test_code="assert x == 1", stdout="", stderr="",
        exit_code=0, status="passed",
    )
    await repo.append_event(
        event_uid="ev-del", user_id=1, course_run_id=None, objective_id=None,
        criterion_id=None, exercise_id=exercise_id, conv_id="pair-del",
        session_id="s-del", status="partial", evidence_kind="student_statement",
        evidence_excerpt="x", interpretation="y", confidence="high", source_json={},
    )


def test_delete_exercise_that_students_have_worked_through(client: TestClient):
    """Delete used to 500 with a FOREIGN KEY failure on any exercise carrying a
    hidden-test run — which is to say, on most exercises worth deleting."""
    import asyncio

    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Worked Through"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    asyncio.get_event_loop().run_until_complete(_seed_reference_rows(client, ex_id))

    resp = client.delete(
        f"/exercises/{ex_id}", headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 204, resp.text

    conn = client.app.state.repo._conn

    async def _check():
        async with conn.execute(
            "SELECT COUNT(*) FROM hidden_test_runs WHERE exercise_id = ?", (ex_id,)
        ) as cur:
            assert (await cur.fetchone())[0] == 0
        # The student's evidence survives the exercise: it is scored against
        # objectives, which are still there.
        async with conn.execute(
            "SELECT exercise_id FROM learning_evidence_events WHERE event_uid = 'ev-del'"
        ) as cur:
            row = await cur.fetchone()
        assert row is not None and row[0] is None

    asyncio.get_event_loop().run_until_complete(_check())


def test_delete_exercise_not_found(client: TestClient):
    token = _manager_token(client)
    resp = client.delete(
        "/exercises/9999",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_delete_exercise_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.delete(
        "/exercises/1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# GET /exercises/active-list?kind=... (any authenticated user)
# ---------------------------------------------------------------------------

def test_active_list_returns_all_available_exercises(client: TestClient):
    token = _manager_token(client)
    ids = []
    for i in range(3):
        resp = client.post(
            "/exercises",
            json={
                "kind": "pair_coding", "title": f"Ex{i}",
                "status": "available" if i < 2 else "draft",
                # A student-reachable exercise must carry a run and objective.
                **publishable_scope(client, token),
            },
            headers={"Authorization": f"Bearer {token}"},
        )
        ids.append(resp.json()["id"])

    resp = client.get(
        "/exercises/active-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    active_ids = {e["id"] for e in resp.json()}
    assert ids[0] in active_ids
    assert ids[1] in active_ids
    assert ids[2] not in active_ids


def test_active_list_accessible_by_regular_user(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200


def test_active_list_requires_auth(client: TestClient):
    resp = client.get("/exercises/active-list?kind=ta_office_hours")
    assert resp.status_code == 401


def test_active_list_empty_when_none_active(client: TestClient):
    token = _manager_token(client)
    resp = client.get(
        "/exercises/active-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json() == []


# ---------------------------------------------------------------------------
# persona_names auto-assignment — NEW
# ---------------------------------------------------------------------------

def test_create_exercise_assigns_persona_names_when_ta_topics_given(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="lists", question="Why use lists?"),
        _ta_topic(uid="tuples", question="Why use tuples?"),
        _ta_topic(uid="dicts", question="Why use dicts?"),
    ]
    resp = client.post(
        "/exercises",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["persona_names"] is not None
    names = [n.strip() for n in data["persona_names"].split("\n") if n.strip()]
    assert len(names) == 3


def test_create_ta_exercise_rejects_missing_ta_topics(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "Ex"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "at least one topic" in resp.json()["detail"]


def test_update_ta_topics_reassigns_persona_names(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="lists", question="Why use lists?"),
        _ta_topic(uid="tuples", question="Why use tuples?"),
    ]
    ex_id = client.post(
        "/exercises",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={
            "ta_topics": [
                _ta_topic(uid="lists", question="Why use lists?"),
                _ta_topic(uid="tuples", question="Why use tuples?"),
                _ta_topic(uid="dicts", question="Why use dicts?"),
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["persona_names"] is not None
    names = [n.strip() for n in data["persona_names"].split("\n") if n.strip()]
    assert len(names) == 3


def test_update_without_ta_topics_preserves_persona_names(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="lists", question="Why use lists?"),
        _ta_topic(uid="tuples", question="Why use tuples?"),
    ]
    ex_id = client.post(
        "/exercises",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    original_names = client.get(
        "/exercises?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {token}"},
    ).json()[0]["persona_names"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "Updated Title"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.json()["persona_names"] == original_names


def test_persona_names_from_pool(client: TestClient):
    """Names assigned are from the defined name pool."""
    _NAME_POOL = {
        "Alistair", "Kai", "Jaideep", "Hailan", "Claire", "Aisha", "Taira", "Bairu",
        "Maiko", "Abigail", "Rosaida", "Jaime", "Jaira", "Jairo", "Raid", "Naim",
        "Jai", "Jaimal", "Zain", "Baicheng", "Kaijun", "Daiki", "Naito", "Mailo",
        "Shai", "Nairi",
    }
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    payload = _ta_exercise_payload(refs, title="Ex")
    payload["ta_topics"] = [
        _ta_topic(uid="a", question="A?"),
        _ta_topic(uid="b", question="B?"),
        _ta_topic(uid="c", question="C?"),
    ]
    resp = client.post(
        "/exercises",
        json=payload,
        headers={"Authorization": f"Bearer {token}"},
    )
    names = [n.strip() for n in resp.json()["persona_names"].split("\n") if n.strip()]
    for name in names:
        assert name in _NAME_POOL


def test_partial_update_does_not_erase_unset_fields(client: TestClient):
    token = _manager_token(client)
    refs = _create_course_with_objective(client, token)
    ex_id = client.post(
        "/exercises",
        json={
            **_ta_exercise_payload(refs, title="T"),
            "description": "keep me",
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    # Send a partial update with only title — description and TA topics must survive
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "Updated"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["title"] == "Updated"
    assert data["description"] == "keep me"
    assert data["topics"] is None
    assert data["ta_topics"][0]["uid"] == "tuple-mutability-topic"


def test_update_exercise_can_clear_manager_prompt(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "T", "manager_prompt": "hint"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "T", "description": None, "topics": None, "manager_prompt": None},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["manager_prompt"] is None


# ---------------------------------------------------------------------------
# Field length validation — Issue 12
# ---------------------------------------------------------------------------

def test_create_exercise_title_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "x" * 201},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_create_exercise_manager_prompt_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T", "manager_prompt": "x" * 4001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_create_exercise_topics_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T", "topics": "x" * 8001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_create_exercise_starter_code_too_long(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "T", "starter_code": "x" * 32001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_update_exercise_limits_enforced(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "T"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]
    resp = client.put(
        f"/exercises/{ex_id}",
        json={"manager_prompt": "x" * 4001},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# GET /exercises/counts — count of active exercises per kind visible to user
# ---------------------------------------------------------------------------

def test_counts_no_exercises(client: TestClient):
    """Returns empty dict when no exercises exist."""
    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json() == {"counts": {}}


def test_counts_inactive_exercise_not_counted(client: TestClient):
    """Returns 0 for a kind where an exercise exists but is not active."""
    mgr = _manager_token(client)
    client.post("/exercises", json={"kind": "pair_coding", "title": "Ex"}, headers={"Authorization": f"Bearer {mgr}"})
    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("pair_coding", 0) == 0


def test_counts_active_exercise_no_sessions_needed(client: TestClient):
    """Returns count=1 for an available exercise even if the student has no sessions."""
    mgr = _manager_token(client)
    client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "Ex", "status": "available",
            # A student-reachable exercise must carry a run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )

    token = _user_token(client)
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("pair_coding", 0) == 1


def test_counts_user_scoped_exercise_excluded_for_other_user(client: TestClient):
    """An active exercise targeted at another user is not counted for the requesting user."""
    import asyncio
    from mira.storage.exercise_repository import ExerciseRepository

    db_path = os.environ["MIRA_DB_PATH"]

    async def _seed():
        from mira.storage.sqlite import SqliteRepository
        repo = SqliteRepository(db_path)
        await repo.connect()
        from .conftest import seed_users, publishable_scope
        await seed_users(repo._conn, (900, "ex-manager"), (901, "ex-other"))
        ex_repo = ExerciseRepository(repo._conn)
        await ex_repo.create_user_exercise(
            kind="ta_office_hours",
            title="Custom",
            description=None,
            manager_prompt=None,
            topics=None,
            mode=None,
            focus=None,
            starter_code=None,
            starter_code_language=None,
            persona_names=None,
            created_by_user_id=900,
            target_user_id=901,
        )
        await repo.close()

    asyncio.get_event_loop().run_until_complete(_seed())

    token = _user_token(client)  # authenticated as "regular", not "other_user"
    resp = client.get("/exercises/counts", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["counts"].get("ta_office_hours", 0) == 0


# --- POST /exercises/draft (AI drafting) -------------------------------------


class _FakeDrafter:
    def __init__(self, result):
        self.result = result
        self.calls: list[dict] = []

    async def draft(self, **kwargs):
        self.calls.append(kwargs)
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


def _install_drafter(client: TestClient, result):
    stub = _FakeDrafter(result)
    original = client.app.state.exercise_drafter
    client.app.state.exercise_drafter = stub
    return stub, original


def test_draft_exercise_non_manager(client: TestClient):
    token = _user_token(client)
    resp = client.post(
        "/exercises/draft",
        json={"kind": "pair_coding", "course_run_id": 1, "objective_slugs": ["x"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_draft_exercise_unknown_kind(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/draft",
        json={"kind": "nonsense", "course_run_id": 1, "objective_slugs": ["x"]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_draft_exercise_requires_an_objective_or_a_subject(client: TestClient):
    """With neither there is nothing to draft from."""
    token = _manager_token(client)
    resp = client.post(
        "/exercises/draft",
        json={"kind": "pair_coding", "course_run_id": 1, "objective_slugs": [], "subject": "  "},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_draft_exercise_from_a_subject_alone(client: TestClient):
    """An exercise may target no objective, so a draft need not either."""
    token = _manager_token(client)
    stub, original = _install_drafter(client, {"title": "Probe a CLI tool"})
    try:
        resp = client.post(
            "/exercises/draft",
            json={
                "kind": "pair_coding",
                "course_run_id": 7,
                "objective_slugs": [],
                "subject": "parse a FASTA file",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.exercise_drafter = original
    assert resp.status_code == 200
    assert stub.calls[0]["objective_slugs"] == []
    assert stub.calls[0]["subject"] == "parse a FASTA file"


def test_draft_exercise_returns_drafted_fields(client: TestClient):
    token = _manager_token(client)
    draft = {
        "title": "Build a frequency counter",
        "description": "Count occurrences.",
        "mode": "driver",
        "focus": "medium",
        "starter_code": "def count(x):\n    pass\n",
        "starter_code_language": "python",
        "manager_prompt": "Watch dict.get misuse.",
        "completion_criteria": "Correct counts.",
        "hidden_tests": None,
    }
    stub, original = _install_drafter(client, draft)
    try:
        resp = client.post(
            "/exercises/draft",
            json={
                "kind": "pair_coding",
                "course_run_id": 7,
                "objective_slugs": ["tuple-mutability"],
                "criterion_uids": {"tuple-mutability": ["crit_1"]},
                "subject": "bioinformatics",
            },
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.exercise_drafter = original
    assert resp.status_code == 200
    assert resp.json() == draft
    assert stub.calls[0]["kind"] == "pair_coding"
    assert stub.calls[0]["course_run_id"] == 7
    assert stub.calls[0]["objective_slugs"] == ["tuple-mutability"]
    assert stub.calls[0]["criterion_uids"] == {"tuple-mutability": ["crit_1"]}
    assert stub.calls[0]["subject"] == "bioinformatics"


def test_draft_exercise_propagates_draft_error(client: TestClient):
    from mira.exercise.drafter import DraftError

    token = _manager_token(client)
    stub, original = _install_drafter(client, DraftError("boom"))
    try:
        resp = client.post(
            "/exercises/draft",
            json={"kind": "broken_code", "course_run_id": 1, "objective_slugs": ["x"]},
            headers={"Authorization": f"Bearer {token}"},
        )
    finally:
        client.app.state.exercise_drafter = original
    assert resp.status_code == 502


# ---------------------------------------------------------------------------
# predict_run — prediction items round-trip and validation
# ---------------------------------------------------------------------------

def test_create_predict_run_exercise_assigns_item_uids(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "predict_run",
            "title": "Trace These",
            "description": "Predict each snippet.",
            "prediction_items": [
                {"language": "python", "code": "print(2 + 2)", "question": "What prints?"},
                {"language": "python", "code": "print([1, 2][0])"},
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    items = data["prediction_items"]
    assert len(items) == 2
    assert all(it["item_uid"] for it in items)
    assert items[0]["item_uid"] != items[1]["item_uid"]
    assert items[0]["code"] == "print(2 + 2)"


def test_create_predict_run_rejects_duplicate_snippet_code(client: TestClient):
    """Two items running identical code is never intentional.

    Each snippet is meant to isolate one idea, so a duplicate means the
    variation the author had in mind lives somewhere that never runs — in the
    prompt, typically, which the sandbox does not execute.
    """
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "predict_run",
            "title": "Streams",
            "prediction_items": [
                {"language": "bash", "code": "echo a\necho b >&2"},
                {"language": "bash", "code": "echo a\necho b >&2\n",
                 "question": "Now suppose it were run as { ...; } > out.txt."},
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422
    assert "1" in resp.json()["detail"] and "2" in resp.json()["detail"]


def test_create_predict_run_allows_near_duplicate_snippet_code(client: TestClient):
    """Exact-match only: a one-token variation is the point of an escalating list."""
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "predict_run",
            "title": "Streams",
            "prediction_items": [
                {"language": "bash", "code": "{ echo a; } > out.txt 2>&1"},
                {"language": "bash", "code": "{ echo a; } 2>&1 > out.txt"},
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 201, resp.text


def test_create_predict_run_rejects_no_items(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "predict_run", "title": "Empty", "prediction_items": []},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 422


def test_predict_run_items_round_trip_per_item_before_script(client: TestClient):
    token = _manager_token(client)
    created = client.post(
        "/exercises",
        json={
            "kind": "predict_run",
            "title": "Contrived setups",
            "prediction_items": [
                {
                    "language": "python",
                    "code": "print(open('in.txt').read())",
                    "before_script": "echo hello > in.txt",
                },
                {"language": "python", "code": "print(1)"},
            ],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert created.status_code == 201, created.text
    items = created.json()["prediction_items"]
    assert items[0]["before_script"] == "echo hello > in.txt"
    assert items[1]["before_script"] is None

    # Round-trips on read via the manager list.
    listing = client.get(
        "/exercises?kind=predict_run",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    fetched = next(e for e in listing if e["id"] == created.json()["id"])
    assert fetched["prediction_items"][0]["before_script"] == "echo hello > in.txt"


def test_update_predict_run_items_round_trip(client: TestClient):
    token = _manager_token(client)
    created = client.post(
        "/exercises",
        json={
            "kind": "predict_run",
            "title": "Trace v1",
            "prediction_items": [{"language": "python", "code": "print(1)"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    resp = client.put(
        f"/exercises/{created['id']}",
        json={"prediction_items": [
            {"language": "bash", "code": "echo hi", "question": "output?"},
            {"language": "python", "code": "print(9)"},
        ]},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    items = resp.json()["prediction_items"]
    assert [it["language"] for it in items] == ["bash", "python"]
    assert all(it["item_uid"] for it in items)
