"""Student issue reports and manager notifications."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from .conftest import publishable_scope


def _manager_token(client: TestClient) -> str:
    resp = client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    )
    return resp.json()["token"]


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


async def _uid(repo, username: str) -> int:
    async with repo._conn.execute("SELECT id FROM users WHERE username = ?", (username,)) as cur:
        return (await cur.fetchone())[0]


def _make_pair(client: TestClient, mgr: str, title: str = "Pair Drill") -> int:
    return client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": title, "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]


def _create_course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "issue-report-course", "title": "Issue Report Course"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "lists", "title": "Lists", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "lists-objective",
            "label": "Lists",
            "description": "Lists basics",
            "criteria": [{"label": "Student can describe lists"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    return {"course": course, "module": module}


def _ta_topic(uid: str, question: str = "Why?") -> dict:
    return {
        "uid": uid,
        "question": question,
        "objective_references": [
            {"objective_slug": "lists-objective", "criterion_uids": []}
        ],
        "expected_answers": ["x"],
    }


def _make_ta(client: TestClient, mgr: str, title: str = "Office Hours") -> int:
    refs = _create_course_with_objective(client, mgr)
    return client.post(
        "/exercises",
        json={
            "kind": "ta_office_hours",
            "title": title,
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "status": "available",
            "ta_topics": [_ta_topic("lists"), _ta_topic("tuples")],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]


def test_student_can_create_issue_report_without_session_and_manager_can_mark_read(
    client: TestClient,
):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr)
    user = _user_token(client)

    resp = client.post(
        f"/exercises/{ex_id}/issue-reports",
        json={"title": "The prompt is confusing", "description": "I was not sure what to do."},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 201
    report_id = resp.json()["id"]

    count = client.get(
        "/manager/issue-reports/unread-count",
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert count.json() == {"unread_count": 1}

    inbox = client.get(
        "/manager/issue-reports",
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert inbox.status_code == 200
    reports = inbox.json()
    assert len(reports) == 1
    report = reports[0]
    assert report["id"] == report_id
    assert report["title"] == "The prompt is confusing"
    assert report["description"] == "I was not sure what to do."
    assert report["username"] == "regular"
    assert report["exercise_id"] == ex_id
    assert report["exercise_title"] == "Pair Drill"
    assert report["conv_id"] is None
    assert report["read_at"] is None

    read = client.patch(
        f"/manager/issue-reports/{report_id}",
        json={"read": True},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert read.status_code == 200
    assert read.json()["read_at"] is not None
    assert client.get(
        "/manager/issue-reports/unread-count",
        headers={"Authorization": f"Bearer {mgr}"},
    ).json() == {"unread_count": 0}

    unread = client.patch(
        f"/manager/issue-reports/{report_id}",
        json={"read": False},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert unread.status_code == 200
    assert unread.json()["read_at"] is None


def test_issue_report_can_link_owned_session_and_evidence_falls_back_to_raw_messages(
    client: TestClient,
):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr)
    user = _user_token(client)
    repo = client.app.state.repo

    async def seed() -> None:
        uid = await _uid(repo, "regular")
        await repo.ensure_session("pair-issue-1", "pair_coder", user_id=uid)
        await repo.set_session_exercise("pair-issue-1", ex_id)
        await repo.append_message("pair-issue-1", "user", "I hit an error.")
        await repo.append_message("pair-issue-1", "assistant", "Tell me what happened.")

    asyncio.run(seed())

    created = client.post(
        f"/exercises/{ex_id}/issue-reports",
        json={"title": "Runtime error", "conv_id": "pair-issue-1"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert created.status_code == 201
    assert created.json()["conv_id"] == "pair-issue-1"

    evidence = client.get(
        "/manager/analytics/evidence/pair-issue-1",
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert evidence.status_code == 200
    payload = evidence.json()
    assert payload["conv_id"] == "pair-issue-1"
    assert payload["user_id"] == "regular"
    assert payload["exercise"]["title"] == "Pair Drill"
    assert payload["summary_text"] is None
    assert payload["transcript_messages"] == [
        {"role": "user", "content": "I hit an error.", "ts": payload["transcript_messages"][0]["ts"]},
        {
            "role": "assistant",
            "content": "Tell me what happened.",
            "ts": payload["transcript_messages"][1]["ts"],
        },
    ]


def test_issue_report_rejects_other_students_session(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr)
    alice = _user_token(client, username="alice")
    bob = _user_token(client, username="bob")
    repo = client.app.state.repo

    async def seed() -> None:
        uid = await _uid(repo, "alice")
        await repo.ensure_session("pair-alice-1", "pair_coder", user_id=uid)
        await repo.set_session_exercise("pair-alice-1", ex_id)

    asyncio.run(seed())

    resp = client.post(
        f"/exercises/{ex_id}/issue-reports",
        json={"title": "Wrong link", "conv_id": "pair-alice-1"},
        headers={"Authorization": f"Bearer {bob}"},
    )
    assert resp.status_code == 404
    assert alice


def test_issue_report_rejects_topic_uid_outside_exercise(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_ta(client, mgr)
    user = _user_token(client)

    resp = client.post(
        f"/exercises/{ex_id}/issue-reports",
        json={"title": "Wrong topic", "topic_uid": "pair-drill"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 422


def test_issue_report_rejects_topic_uid_that_mismatches_session(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_ta(client, mgr)
    user = _user_token(client)
    repo = client.app.state.repo

    async def seed() -> None:
        uid = await _uid(repo, "regular")
        await repo.ensure_session("office-topic-lists", "student", user_id=uid)
        await repo.set_session_exercise("office-topic-lists", ex_id)
        await repo.set_session_topic("office-topic-lists", "lists")

    asyncio.run(seed())

    resp = client.post(
        f"/exercises/{ex_id}/issue-reports",
        json={"title": "Wrong topic", "conv_id": "office-topic-lists", "topic_uid": "tuples"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 422


def test_conversation_scoped_issue_report_for_mentor_chat(client: TestClient):
    """A mentor conversation (no exercise) can be reported; inbox shows exercise_id None."""
    mgr = _manager_token(client)
    user = _user_token(client)
    repo = client.app.state.repo

    async def seed() -> None:
        uid = await _uid(repo, "regular")
        await repo.ensure_session("mentor-standalone-rep", "mentor_standalone", user_id=uid)
        await repo.append_message("mentor-standalone-rep", "user", "Hi mentor")

    asyncio.run(seed())

    resp = client.post(
        "/conversations/mentor-standalone-rep/issue-reports",
        json={"title": "Mentor gave a wrong hint", "description": "It said X."},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 201
    assert resp.json()["conv_id"] == "mentor-standalone-rep"
    assert resp.json()["exercise_id"] is None

    inbox = client.get(
        "/manager/issue-reports",
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()
    report = next(r for r in inbox if r["conv_id"] == "mentor-standalone-rep")
    assert report["exercise_id"] is None
    assert report["exercise_title"] is None
    assert report["title"] == "Mentor gave a wrong hint"


def test_conversation_scoped_issue_report_rejects_foreign_conv(client: TestClient):
    _manager_token(client)
    alice = _user_token(client, username="alice")
    bob = _user_token(client, username="bob")
    repo = client.app.state.repo

    async def seed() -> None:
        uid = await _uid(repo, "alice")
        await repo.ensure_session("mentor-standalone-alice", "mentor_standalone", user_id=uid)

    asyncio.run(seed())

    resp = client.post(
        "/conversations/mentor-standalone-alice/issue-reports",
        json={"title": "hijack"},
        headers={"Authorization": f"Bearer {bob}"},
    )
    assert resp.status_code == 404
    assert alice


def test_conversation_scoped_issue_report_requires_auth(client: TestClient):
    resp = client.post(
        "/conversations/whatever/issue-reports",
        json={"title": "no auth"},
    )
    assert resp.status_code == 401


def test_issue_report_requires_student_auth_and_manager_auth(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr)
    user = _user_token(client)

    assert client.post(
        f"/exercises/{ex_id}/issue-reports",
        json={"title": "No auth"},
    ).status_code == 401
    assert client.get(
        "/manager/issue-reports",
        headers={"Authorization": f"Bearer {user}"},
    ).status_code == 403
