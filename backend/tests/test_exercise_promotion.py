"""Promoting a mentor-authored exercise into a course exercise.

Promotion is a *copy*, not a change of ownership. The student's sessions,
evidence events and exercise state all key on their exercise's id, so nulling
its ``target_user_id`` would retroactively pull their private practice into the
cohort's denominators and let a later manager edit rewrite the artifact under a
transcript already recorded against it. The copy leaves all of that alone.

Nothing is created until the manager's ordinary Save passes ordinary
validation: the promote flow prefills the authoring form, so an incomplete
promotion is an unsaved form rather than a half-formed row.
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


def _user_token(client: TestClient, username: str) -> str:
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


def _course_with_objective(client: TestClient, token: str, slug: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": slug, "title": "Promotion Run"},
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
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "loop-invariants",
            "label": "Loop invariants",
            "description": "Reason about what holds each iteration.",
            "criteria": [{"label": "Student states the invariant before the loop runs"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    return {"course": course, "module": module}


def _make_custom(client: TestClient, username: str, **fields) -> tuple[int, int]:
    repo = client.app.state.exercise_repo
    uid = _run(app_uid(client, username))
    fields.setdefault("kind", "pair_coding")
    fields.setdefault("title", "Mentor exercise")
    ex = _run(
        repo.create_user_exercise(
            created_by_user_id=str(uid), target_user_id=str(uid), **fields
        )
    )
    return ex.id, uid


def _state_rows(client: TestClient, user_id: int, exercise_id: int):
    repo = client.app.state.user_exercise_state_repo
    return _run(repo.list_states_for_exercise(str(user_id), exercise_id))


# --- the promoted_from link ------------------------------------------------


def test_promoted_exercise_records_the_source_it_came_from(client: TestClient):
    mgr = _manager_token(client)
    _user_token(client, "link_student")
    source_id, _ = _make_custom(client, "link_student", title="Source drill")

    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Promoted drill",
            "promoted_from_exercise_id": source_id,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 201
    assert resp.json()["promoted_from_exercise_id"] == source_id


def test_custom_report_marks_an_exercise_that_has_been_promoted(client: TestClient):
    """So a manager does not adopt the same exercise twice."""
    mgr = _manager_token(client)
    _user_token(client, "twice_student")
    source_id, _ = _make_custom(client, "twice_student", title="Adopt once")

    promoted = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Adopted once",
            "promoted_from_exercise_id": source_id,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    rows = client.get(
        "/exercises/custom-report", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    row = next(r for r in rows if r["exercise_id"] == source_id)
    assert row["promoted_to_exercise_id"] == promoted


def test_promotion_leaves_the_students_own_exercise_untouched(client: TestClient):
    """The copy is a new row; the source keeps its student and its status."""
    mgr = _manager_token(client)
    _user_token(client, "untouched_student")
    source_id, uid = _make_custom(client, "untouched_student", title="Untouched drill")

    promoted = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Copy of untouched drill",
            "promoted_from_exercise_id": source_id,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()

    assert promoted["id"] != source_id
    assert promoted["target_user_id"] is None

    repo = client.app.state.exercise_repo
    source = _run(repo.get(source_id))
    assert source.target_user_id == uid
    assert source.status == "available"


# --- hiding the promoted copy from the student it came from ----------------


def test_promoted_copy_is_archived_for_the_student_it_came_from(client: TestClient):
    """That student already has this exercise, with their progress on it. A second
    copy reading `not_started` is noise, and would double-count practice against
    the same criteria, so the course copy is archived for them alone."""
    mgr = _manager_token(client)
    _user_token(client, "source_student")
    source_id, uid = _make_custom(client, "source_student", title="Already mine")

    promoted = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Already mine (course)",
            "promoted_from_exercise_id": source_id,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    rows = _state_rows(client, uid, promoted)
    parent = next((r for r in rows if not r.topic_uid), None)
    assert parent is not None
    assert parent.archived_at is not None


def test_promoted_copy_is_not_archived_for_anybody_else(client: TestClient):
    mgr = _manager_token(client)
    _user_token(client, "owner_student")
    _user_token(client, "other_student")
    source_id, _ = _make_custom(client, "owner_student", title="Only mine hidden")
    other_uid = _run(
        app_uid(client, "other_student")
    )

    promoted = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Only mine hidden (course)",
            "promoted_from_exercise_id": source_id,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    rows = _state_rows(client, other_uid, promoted)
    assert all(r.archived_at is None for r in rows)


def test_an_ordinary_exercise_archives_for_nobody(client: TestClient):
    """No promoted_from link ⇒ no archiving side effect at all."""
    mgr = _manager_token(client)
    _user_token(client, "plain_student")
    uid = _run(app_uid(client, "plain_student"))

    created = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Plain course exercise"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    assert _state_rows(client, uid, created) == []


# --- the publish guard -----------------------------------------------------


def test_publishing_without_a_course_run_is_refused(client: TestClient):
    """A NULL course_run_id makes every criterion resolution early-return, so the
    exercise banks no evidence at all. Draft is fine; reaching students is not."""
    mgr = _manager_token(client)
    created = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Runless draft", "status": "draft"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert created.status_code == 201

    resp = client.put(
        f"/exercises/{created.json()['id']}",
        json={"status": "available"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 422
    assert "course run" in resp.json()["detail"].lower()


def test_publishing_without_targeted_objectives_is_refused(client: TestClient):
    mgr = _manager_token(client)
    course = _course_with_objective(client, mgr, "publish-guard-objectives")
    created = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Objectiveless draft",
            "status": "draft",
            "course_run_id": course["course"]["id"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert created.status_code == 201

    resp = client.put(
        f"/exercises/{created.json()['id']}",
        json={"status": "available"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 422
    assert "objective" in resp.json()["detail"].lower()


def test_publishing_a_fully_scoped_exercise_is_allowed(client: TestClient):
    mgr = _manager_token(client)
    course = _course_with_objective(client, mgr, "publish-guard-ok")
    created = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Publishable draft",
            "status": "draft",
            "course_run_id": course["course"]["id"],
            "module_id": course["module"]["id"],
            "objective_references": [
                {"objective_slug": "loop-invariants", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert created.status_code == 201

    resp = client.put(
        f"/exercises/{created.json()['id']}",
        json={"status": "available"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "available"


def test_creating_an_exercise_already_published_is_guarded_too(client: TestClient):
    """The guard is about what students can reach, not about the draft
    transition — an exercise created straight into `available` never passes
    through that transition, and the authoring form's Status select offers
    exactly that on a brand-new exercise."""
    mgr = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Born published",
            "status": "available",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 422
    assert "course run" in resp.json()["detail"].lower()


def test_creating_a_draft_without_a_run_is_still_allowed(client: TestClient):
    """A draft is exactly where an unfinished exercise belongs."""
    mgr = _manager_token(client)
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Unfinished", "status": "draft"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 201


def test_editing_a_draft_that_lacks_a_run_is_still_allowed(client: TestClient):
    """The guard must not trap a half-finished draft: a manager has to be able to
    keep saving one while they fill in what it needs."""
    mgr = _manager_token(client)
    created = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Work in progress", "status": "draft"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{created}",
        json={"description": "Still working on this one."},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 200


def test_archiving_an_unscoped_exercise_is_still_allowed(client: TestClient):
    """Archiving takes an exercise *away* from students, so the guard has nothing
    to protect — and refusing it would strand an exercise that predates the rule."""
    mgr = _manager_token(client)
    created = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Retire me", "status": "draft"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{created}",
        json={"status": "archived"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 200
