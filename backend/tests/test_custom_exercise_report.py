"""GET /exercises/custom-report — the manager's view of mentor-authored exercises.

The report is the only surface on which a manager meets an exercise the mentor
built for one student, and it is what the promote flow prefills from. So it
carries the *whole* authoring payload, not a summary of it: anything missing
here is a field the manager cannot review before adopting the exercise, and
cannot carry across when they do.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from .conftest import app_uid


def _run(coro):
    """Drive a coroutine from a sync test, on the loop the app's connection uses.

    Not `asyncio.run`: that creates a loop and *closes* it on the way out, which
    breaks the shared aiosqlite connection for every later test module. Bare
    `get_event_loop` is no good either — it raises once some other module has
    closed the loop, making the failure depend on collection order. So reuse the
    running loop when there is one, and only install a new one when there is not.
    """
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    ).json()["token"]


def _user_token(client: TestClient, username: str = "regular") -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login",
        json={"username": username, "password": "securepass12345"},
    ).json()["token"]


def _course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "custom-report-run", "title": "Custom Report Run"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "loops", "title": "Loops", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "loop-invariants",
            "label": "Loop invariants",
            "description": "Reason about what holds each iteration.",
            "criteria": [{"label": "Student states the invariant before the loop runs"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    return {"course": course, "module": module, "objective": objective}


def _make_custom(client: TestClient, username: str, **fields) -> tuple[int, int]:
    """Create a user-scoped exercise for ``username``; returns (exercise_id, uid)."""
    repo = client.app.state.exercise_repo
    uid = _run(app_uid(client, username))
    fields.setdefault("kind", "pair_coding")
    fields.setdefault("title", "Mentor exercise")
    ex = _run(
        repo.create_user_exercise(
            created_by_user_id=str(uid),
            target_user_id=str(uid),
            **fields,
        )
    )
    return ex.id, uid


def _report(client: TestClient, token: str) -> list[dict]:
    resp = client.get(
        "/exercises/custom-report",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    return resp.json()


def _row_for(rows: list[dict], exercise_id: int) -> dict:
    match = [row for row in rows if row["exercise_id"] == exercise_id]
    assert match, f"exercise {exercise_id} missing from the custom report"
    return match[0]


def test_custom_report_carries_the_whole_authoring_payload(client: TestClient):
    """The grading half — hidden tests, completion criteria, setup script — is
    exactly what a manager must read before adopting an exercise, and none of it
    reached them before."""
    mgr = _manager_token(client)
    _user_token(client, "payload_student")
    course = _course_with_objective(client, mgr)
    ex_id, _ = _make_custom(
        client,
        "payload_student",
        title="Invariant drill",
        description="Work out what holds each time round.",
        course_run_id=course["course"]["id"],
        module_id=course["module"]["id"],
        objective_ids_json='["loop-invariants"]',
        completion_criteria="The student states the invariant unprompted.",
        hidden_tests="def test_ok():\n    assert True\n",
        before_script="echo seed > data.txt",
        starter_code="def total(xs):\n    ...\n",
        manager_prompt="Nudge toward the invariant; never state it.",
    )

    row = _row_for(_report(client, mgr), ex_id)
    exercise = row["exercise"]
    assert exercise["completion_criteria"] == "The student states the invariant unprompted."
    assert exercise["hidden_tests"] == "def test_ok():\n    assert True\n"
    assert exercise["before_script"] == "echo seed > data.txt"
    assert exercise["starter_code"] == "def total(xs):\n    ...\n"
    assert exercise["manager_prompt"] == "Nudge toward the invariant; never state it."
    assert [ref["objective_slug"] for ref in exercise["objective_references"]] == [
        "loop-invariants"
    ]


def test_custom_report_carries_prediction_snippets(client: TestClient):
    """A predict_run exercise *is* its snippets. The report used to send only
    `description`, so this kind showed a manager nothing at all."""
    mgr = _manager_token(client)
    _user_token(client, "predict_student")
    ex_id, _ = _make_custom(
        client,
        "predict_student",
        kind="predict_run",
        title="Trace these",
        prediction_items_json=(
            '[{"item_uid":"a","language":"python","code":"print(1 + 1)"}]'
        ),
    )

    row = _row_for(_report(client, mgr), ex_id)
    items = row["exercise"]["prediction_items"]
    assert len(items) == 1
    assert items[0]["code"] == "print(1 + 1)"


def test_custom_report_carries_structured_ta_topics(client: TestClient):
    """Per-topic objectives and expected answers, not just the questions the
    `details` column flattens together."""
    mgr = _manager_token(client)
    _user_token(client, "ta_student")
    ex_id, _ = _make_custom(
        client,
        "ta_student",
        kind="ta_office_hours",
        title="Invariant office hours",
        ta_topics_json=(
            '[{"uid":"t1","question":"What holds each iteration?",'
            '"objective_references":[{"objective_slug":"loop-invariants","criterion_uids":[]}],'
            '"expected_answers":["The accumulator holds the running total."]}]'
        ),
    )

    row = _row_for(_report(client, mgr), ex_id)
    topics = row["exercise"]["ta_topics"]
    assert len(topics) == 1
    assert topics[0]["expected_answers"] == ["The accumulator holds the running total."]
    assert topics[0]["objective_references"][0]["objective_slug"] == "loop-invariants"


def test_custom_report_resolves_objective_labels(client: TestClient):
    """Slugs are the storage key; a manager reads labels."""
    mgr = _manager_token(client)
    _user_token(client, "label_student")
    course = _course_with_objective(client, mgr)
    ex_id, _ = _make_custom(
        client,
        "label_student",
        title="Labelled drill",
        course_run_id=course["course"]["id"],
        objective_ids_json='["loop-invariants"]',
    )

    row = _row_for(_report(client, mgr), ex_id)
    assert row["objective_labels"] == {"loop-invariants": "Loop invariants"}


def test_custom_report_flags_an_exercise_with_no_course_run_as_unscoreable(
    client: TestClient,
):
    """A NULL course_run_id means every criterion resolution early-returns, so the
    exercise banks no evidence at all. That is the one defect which makes a
    mentor exercise worthless as a promotion source, so the report names it."""
    mgr = _manager_token(client)
    _user_token(client, "unscoped_student")
    ex_id, _ = _make_custom(client, "unscoped_student", title="Unscoped drill")

    row = _row_for(_report(client, mgr), ex_id)
    assert row["scoreable"] is False


def test_custom_report_marks_a_run_scoped_exercise_scoreable(client: TestClient):
    mgr = _manager_token(client)
    _user_token(client, "scoped_student")
    course = _course_with_objective(client, mgr)
    ex_id, _ = _make_custom(
        client,
        "scoped_student",
        title="Scoped drill",
        course_run_id=course["course"]["id"],
        objective_ids_json='["loop-invariants"]',
    )

    row = _row_for(_report(client, mgr), ex_id)
    assert row["scoreable"] is True


def test_custom_report_names_the_student(client: TestClient):
    """The User column showed a bare numeric id; deciding whether to promote
    starts with knowing whose exercise it is."""
    mgr = _manager_token(client)
    _user_token(client, "named_student")
    ex_id, uid = _make_custom(client, "named_student", title="Named drill")

    row = _row_for(_report(client, mgr), ex_id)
    assert row["username"] == "named_student"
    assert row["user_id"] == str(uid)


def test_custom_report_excludes_manager_authored_exercises(client: TestClient):
    mgr = _manager_token(client)
    course_ex = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Course-wide exercise"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    rows = _report(client, mgr)
    assert all(row["exercise_id"] != course_ex for row in rows)


def test_custom_report_requires_a_manager(client: TestClient):
    student = _user_token(client, "nosy_student")
    resp = client.get(
        "/exercises/custom-report",
        headers={"Authorization": f"Bearer {student}"},
    )
    assert resp.status_code == 403
