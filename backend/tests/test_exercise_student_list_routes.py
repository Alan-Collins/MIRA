"""GET /exercises/student-list and POST /exercises/{id}/student-(un)archive."""

from __future__ import annotations

from fastapi.testclient import TestClient


# ---------------------------------------------------------------------------
# helpers (mirroring test_exercise_routes.py conventions)
# ---------------------------------------------------------------------------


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


def _create_course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "intro-python", "title": "Intro Python"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"slug": "lists", "title": "Lists", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "lists-objective",
            "label": "Lists",
            "description": "Lists basics",
            "success_criteria": "Student can describe lists.",
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    return {"course": course, "module": module}


def _ta_topic(uid: str, question: str = "Why?") -> dict:
    return {
        "uid": uid,
        "question": question,
        "expected_components": [
            {"objective_slug": "lists-objective", "component": "x"}
        ],
    }


def _make_pair(
    client: TestClient,
    mgr_token: str,
    *,
    title: str,
    status: str = "available",
    available_until: str | None = None,
) -> int:
    body = {"kind": "pair_coding", "title": title, "status": status}
    if available_until is not None:
        body["available_until"] = available_until
    return client.post(
        "/exercises", json=body, headers={"Authorization": f"Bearer {mgr_token}"}
    ).json()["id"]


def _make_ta(
    client: TestClient,
    mgr_token: str,
    refs: dict,
    *,
    title: str,
    topic_uids: list[str],
    status: str = "available",
) -> int:
    payload = {
        "kind": "ta_office_hours",
        "title": title,
        "course_run_id": refs["course"]["id"],
        "module_id": refs["module"]["id"],
        "status": status,
        "ta_topics": [_ta_topic(uid=uid) for uid in topic_uids],
    }
    return client.post(
        "/exercises", json=payload, headers={"Authorization": f"Bearer {mgr_token}"}
    ).json()["id"]


# ---------------------------------------------------------------------------
# GET /exercises/student-list — basics
# ---------------------------------------------------------------------------


def test_student_list_returns_empty_buckets(client: TestClient):
    user = _user_token(client)
    resp = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    assert resp.json() == {"active": [], "archived": []}


def test_student_list_requires_auth(client: TestClient):
    resp = client.get("/exercises/student-list?kind=pair_coding")
    assert resp.status_code == 401


def test_student_list_visible_exercise_appears_as_active_not_started(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)

    resp = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    )
    data = resp.json()
    assert len(data["active"]) == 1
    item = data["active"][0]
    assert item["exercise"]["id"] == ex_id
    assert item["state"] == "not_started"
    assert item["topic_states"] == []
    assert item["archived_at"] is None
    assert item["manager_archived"] is False
    assert data["archived"] == []


def test_student_state_rename_is_student_local_and_resettable(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Original")
    alice = _user_token(client, username="alice")
    bob = _user_token(client, username="bob")

    resp = client.patch(
        f"/exercises/{ex_id}/student-state",
        json={"display_title": "  Alice Name  "},
        headers={"Authorization": f"Bearer {alice}"},
    )
    assert resp.status_code == 204

    alice_item = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {alice}"},
    ).json()["active"][0]
    assert alice_item["display_title"] == "Alice Name"
    assert alice_item["original_title"] == "Original"
    assert alice_item["exercise"]["title"] == "Original"

    bob_item = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {bob}"},
    ).json()["active"][0]
    assert bob_item["display_title"] == "Original"
    assert bob_item["original_title"] == "Original"

    resp = client.patch(
        f"/exercises/{ex_id}/student-state",
        json={"display_title": None},
        headers={"Authorization": f"Bearer {alice}"},
    )
    assert resp.status_code == 204
    reset_item = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {alice}"},
    ).json()["active"][0]
    assert reset_item["display_title"] == "Original"


def test_student_state_pin_toggles_and_list_response_carries_pinned(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Pin Me")
    user = _user_token(client)

    resp = client.patch(
        f"/exercises/{ex_id}/student-state",
        json={"pinned": True},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204

    item = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()["active"][0]
    assert item["pinned"] is True

    resp = client.patch(
        f"/exercises/{ex_id}/student-state",
        json={"pinned": False},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204

    item = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()["active"][0]
    assert item["pinned"] is False


def test_student_state_rejects_duplicate_display_names_per_kind(client: TestClient):
    mgr = _manager_token(client)
    _make_pair(client, mgr, title="Loops")
    second = _make_pair(client, mgr, title="Recursion")
    ta_refs = _create_course_with_objective(client, mgr)
    ta_id = _make_ta(client, mgr, ta_refs, title="Loops", topic_uids=["a"])
    user = _user_token(client)

    resp = client.patch(
        f"/exercises/{second}/student-state",
        json={"display_title": " loops "},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 409

    resp = client.patch(
        f"/exercises/{ta_id}/student-state",
        json={"display_title": " loops "},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204


def test_student_state_sets_individual_ta_topic_status(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ta_id = _make_ta(client, mgr, refs, title="Office Hours", topic_uids=["lists", "tuples"])
    user = _user_token(client)

    resp = client.patch(
        f"/exercises/{ta_id}/student-state",
        json={"topic_uid": "tuples", "status": "finished"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204

    item = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    ).json()["active"][0]
    assert item["state"] == "in_progress"
    assert item["topic_states"] == [{"topic_uid": "tuples", "status": "finished"}]


def test_student_state_rejects_unknown_ta_topic_status(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ta_id = _make_ta(client, mgr, refs, title="Office Hours", topic_uids=["lists"])
    user = _user_token(client)

    resp = client.patch(
        f"/exercises/{ta_id}/student-state",
        json={"topic_uid": "pair-drill", "status": "finished"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 422


def test_student_list_uses_display_title_for_active_sort(client: TestClient):
    mgr = _manager_token(client)
    bravo = _make_pair(client, mgr, title="Bravo")
    alpha = _make_pair(client, mgr, title="Alpha")
    user = _user_token(client)

    client.patch(
        f"/exercises/{alpha}/student-state",
        json={"display_title": "Zulu"},
        headers={"Authorization": f"Bearer {user}"},
    )

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert [item["exercise"]["id"] for item in data["active"]] == [bravo, alpha]
    assert [item["display_title"] for item in data["active"]] == ["Bravo", "Zulu"]


def test_student_list_sorts_pinned_active_items_before_title_order(client: TestClient):
    mgr = _manager_token(client)
    alpha = _make_pair(client, mgr, title="Alpha")
    zulu = _make_pair(client, mgr, title="Zulu")
    user = _user_token(client)

    client.patch(
        f"/exercises/{zulu}/student-state",
        json={"pinned": True},
        headers={"Authorization": f"Bearer {user}"},
    )

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert [item["exercise"]["id"] for item in data["active"]] == [zulu, alpha]
    assert [item["pinned"] for item in data["active"]] == [True, False]


# ---------------------------------------------------------------------------
# student-archive / student-unarchive
# ---------------------------------------------------------------------------


def test_student_archive_moves_exercise_into_archived_bucket(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)

    resp = client.post(
        f"/exercises/{ex_id}/student-archive",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert data["active"] == []
    assert len(data["archived"]) == 1
    item = data["archived"][0]
    assert item["exercise"]["id"] == ex_id
    assert item["archived_at"] is not None
    assert item["manager_archived"] is False
    assert item["student_archived"] is True


def test_student_list_distinguishes_student_and_manager_archived(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)

    # User interacts but doesn't archive
    repo = client.app.state.user_exercise_state_repo
    import asyncio
    asyncio.get_event_loop().run_until_complete(
        repo.set_status("regular", ex_id, status="in_progress")
    )

    # Manager archives course-wide
    client.put(
        f"/exercises/{ex_id}",
        json={"status": "archived", "archived_at": "2026-05-15T10:00:00+00:00"},
        headers={"Authorization": f"Bearer {mgr}"},
    )

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    item = data["archived"][0]
    assert item["manager_archived"] is True
    assert item["student_archived"] is False


def test_student_unarchive_moves_exercise_back_to_active(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)

    client.post(
        f"/exercises/{ex_id}/student-archive",
        headers={"Authorization": f"Bearer {user}"},
    )
    resp = client.post(
        f"/exercises/{ex_id}/student-unarchive",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert len(data["active"]) == 1
    assert data["archived"] == []


def test_student_archive_is_idempotent(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)
    for _ in range(3):
        resp = client.post(
            f"/exercises/{ex_id}/student-archive",
            headers={"Authorization": f"Bearer {user}"},
        )
        assert resp.status_code == 204


def test_student_archive_404_on_missing_exercise(client: TestClient):
    user = _user_token(client)
    resp = client.post(
        "/exercises/9999/student-archive",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404


def test_student_archive_requires_auth(client: TestClient):
    resp = client.post("/exercises/1/student-archive")
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# State and label aggregation
# ---------------------------------------------------------------------------


def test_student_list_reflects_in_progress_after_chat(client: TestClient):
    """A pair_coding exercise's state should be 'in_progress' once the state
    table records an in_progress row for the user (e.g., after on_chat_message)."""
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)

    # Direct state-table poke to simulate chat lifecycle without WS round-trip.
    repo = client.app.state.user_exercise_state_repo
    import asyncio
    asyncio.get_event_loop().run_until_complete(
        repo.set_status("regular", ex_id, status="in_progress")
    )

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert data["active"][0]["state"] == "in_progress"


def test_student_list_aggregates_topic_states_for_ta_exercise(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a", "b", "c"])
    user = _user_token(client)

    repo = client.app.state.user_exercise_state_repo
    import asyncio
    loop = asyncio.get_event_loop()
    # Two finished, one not started → parent = in_progress
    loop.run_until_complete(
        repo.set_status("regular", ex_id, topic_uid="a", status="finished")
    )
    loop.run_until_complete(
        repo.set_status("regular", ex_id, topic_uid="b", status="finished")
    )

    data = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    item = data["active"][0]
    assert item["state"] == "in_progress"
    states_by_uid = {ts["topic_uid"]: ts["status"] for ts in item["topic_states"]}
    assert states_by_uid["a"] == "finished"
    assert states_by_uid["b"] == "finished"
    # 'c' is absent from state rows → not_started by default
    assert states_by_uid.get("c", "not_started") == "not_started"


def test_student_list_parent_finished_when_all_topics_finished(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a", "b"])
    user = _user_token(client)

    repo = client.app.state.user_exercise_state_repo
    import asyncio
    loop = asyncio.get_event_loop()
    loop.run_until_complete(repo.set_status("regular", ex_id, topic_uid="a", status="finished"))
    loop.run_until_complete(repo.set_status("regular", ex_id, topic_uid="b", status="finished"))

    data = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert data["active"][0]["state"] == "finished"


def test_student_state_manual_status_overrides_ta_parent_without_changing_topics(
    client: TestClient,
):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a", "b"])
    user = _user_token(client)
    repo = client.app.state.user_exercise_state_repo

    import asyncio
    asyncio.get_event_loop().run_until_complete(
        repo.set_status("regular", ex_id, topic_uid="a", status="finished")
    )

    resp = client.patch(
        f"/exercises/{ex_id}/student-state",
        json={"manual_status": "finished"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204

    item = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    ).json()["active"][0]
    assert item["state"] == "finished"
    assert item["manual_status"] == "finished"
    states_by_uid = {ts["topic_uid"]: ts["status"] for ts in item["topic_states"]}
    assert states_by_uid == {"a": "finished"}


# ---------------------------------------------------------------------------
# Manager-archived behaviour
# ---------------------------------------------------------------------------


def test_student_list_manager_archived_with_state_appears_in_archived(client: TestClient):
    """If the manager archives an exercise the student previously interacted
    with, it should show in the archived bucket with manager_archived=true."""
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)

    repo = client.app.state.user_exercise_state_repo
    import asyncio
    asyncio.get_event_loop().run_until_complete(
        repo.set_status("regular", ex_id, status="in_progress")
    )

    # Manager archives course-wide
    client.put(
        f"/exercises/{ex_id}",
        json={"status": "archived", "archived_at": "2026-05-15T10:00:00+00:00"},
        headers={"Authorization": f"Bearer {mgr}"},
    )

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert data["active"] == []
    assert len(data["archived"]) == 1
    item = data["archived"][0]
    assert item["manager_archived"] is True
    assert item["state"] == "in_progress"
    # archived_at falls back to the exercise's archived_at when student didn't archive
    assert item["archived_at"] == "2026-05-15T10:00:00+00:00"


def test_student_list_manager_archived_without_state_is_omitted(client: TestClient):
    """A manager-archived exercise the student never touched should not appear."""
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1", status="archived")
    client.put(
        f"/exercises/{ex_id}",
        json={"archived_at": "2026-05-15T10:00:00+00:00"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    user = _user_token(client)

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    assert data == {"active": [], "archived": []}


def test_student_archive_date_sticky_when_manager_later_archives(client: TestClient):
    """Once a student has archived an exercise, the manager later archiving it
    must not overwrite the student's archive timestamp."""
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Ex1")
    user = _user_token(client)

    client.post(
        f"/exercises/{ex_id}/student-archive",
        headers={"Authorization": f"Bearer {user}"},
    )
    pre = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    student_archived_at = pre["archived"][0]["archived_at"]
    assert student_archived_at is not None

    client.put(
        f"/exercises/{ex_id}",
        json={"status": "archived", "archived_at": "2026-05-20T10:00:00+00:00"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    post = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    item = post["archived"][0]
    assert item["archived_at"] == student_archived_at  # unchanged
    assert item["manager_archived"] is True


# ---------------------------------------------------------------------------
# Sorting
# ---------------------------------------------------------------------------


def test_student_list_archived_sorted_by_archived_at_desc_then_title(client: TestClient):
    mgr = _manager_token(client)
    a_id = _make_pair(client, mgr, title="Apple")
    b_id = _make_pair(client, mgr, title="Banana")
    c_id = _make_pair(client, mgr, title="Cherry")
    user = _user_token(client)

    # Archive in order a, b, c — so c has the latest archived_at.
    client.post(f"/exercises/{a_id}/student-archive", headers={"Authorization": f"Bearer {user}"})
    client.post(f"/exercises/{b_id}/student-archive", headers={"Authorization": f"Bearer {user}"})
    client.post(f"/exercises/{c_id}/student-archive", headers={"Authorization": f"Bearer {user}"})

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    ids_in_order = [item["exercise"]["id"] for item in data["archived"]]
    assert ids_in_order == [c_id, b_id, a_id]


# ---------------------------------------------------------------------------
# Permission on user-scoped exercises (not exposing other users' customs)
# ---------------------------------------------------------------------------


def test_student_archive_rejects_other_users_custom_exercise(client: TestClient):
    """A user-scoped exercise targeting a different user should 404 (not visible
    to this user) on archive attempt."""
    mgr = _manager_token(client)
    # Create alice and bob users
    client.post(
        "/users",
        json={"username": "alice", "password": "pwpwpwpwpwpwpw1", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    client.post(
        "/users",
        json={"username": "bob", "password": "pwpwpwpwpwpwpw2", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    # Manually create a user-scoped exercise via the exercise repo
    repo = client.app.state.exercise_repo
    import asyncio
    ex = asyncio.get_event_loop().run_until_complete(
        repo.create_user_exercise(
            kind="pair_coding",
            title="Alice's custom",
            created_by_user_id="alice",
            target_user_id="alice",
        )
    )
    bob_token = client.post(
        "/auth/login", json={"username": "bob", "password": "pwpwpwpwpwpwpw2"}
    ).json()["token"]

    resp = client.post(
        f"/exercises/{ex.id}/student-archive",
        headers={"Authorization": f"Bearer {bob_token}"},
    )
    assert resp.status_code in (403, 404)
