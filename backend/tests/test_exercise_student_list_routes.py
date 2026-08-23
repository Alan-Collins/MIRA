"""GET /exercises/student-list and POST /exercises/{id}/student-(un)archive."""

from __future__ import annotations

import asyncio
from .conftest import app_uid
from unittest.mock import AsyncMock, patch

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
    """Idempotent: `_make_pair` calls it to scope every exercise it publishes, so
    a test that also builds the course itself must not end up with two runs.

    Reads before writing rather than POSTing and tolerating the failure: a
    duplicate slug raises IntegrityError inside the app and leaves the write
    transaction open, which locks the database for every later test's reset.
    """
    headers = {"Authorization": f"Bearer {token}"}
    existing = client.get("/courses/intro-python", headers=headers)
    if existing.status_code < 400:
        body = existing.json()
        modules = body.get("modules") or [{}]
        return {"course": body["run"], "module": modules[0]}
    course = client.post(
        "/courses",
        json={"slug": "intro-python", "title": "Intro Python"},
        headers=headers,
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


def _make_pair(
    client: TestClient,
    mgr_token: str,
    *,
    title: str,
    status: str = "available",
    available_until: str | None = None,
    allow_student_reset: bool | None = None,
) -> int:
    body = {"kind": "pair_coding", "title": title, "status": status}
    # A student-reachable exercise must carry a course run and an objective.
    if status in ("available", "scheduled"):
        refs = _create_course_with_objective(client, mgr_token)
        body["course_run_id"] = refs["course"]["id"]
        # Deliberately no module_id: the guard does not need one, and setting it
        # makes every save probe the module's sandbox for its file listing.
        body["objective_references"] = [
            {"objective_slug": "lists-objective", "criterion_uids": []}
        ]
    if available_until is not None:
        body["available_until"] = available_until
    if allow_student_reset is not None:
        body["allow_student_reset"] = allow_student_reset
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
    body = resp.json()
    assert body["active"] == [] and body["archived"] == []


def test_student_list_requires_auth(client: TestClient):
    resp = client.get("/exercises/student-list?kind=pair_coding")
    assert resp.status_code == 401


def test_student_list_includes_module_metadata(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Module Ex",
            "status": "available",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "objective_references": [
                {"objective_slug": "lists-objective", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    item = next(i for i in data["active"] if i["exercise"]["id"] == ex_id)
    assert item["module_title"] == "Lists"
    assert item["module_position"] == 1


def test_student_list_custom_exercise_has_no_module(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Plain Pair")  # no module_id
    user = _user_token(client)

    data = client.get(
        "/exercises/student-list?kind=pair_coding",
        headers={"Authorization": f"Bearer {user}"},
    ).json()
    item = next(i for i in data["active"] if i["exercise"]["id"] == ex_id)
    assert item["module_title"] is None
    assert item["module_position"] is None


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
    assert item["topic_states"] == [
        {"topic_uid": "tuples", "status": "finished", "changelog": None}
    ]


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
        repo.set_status(_uid(client, "regular"), ex_id, status="in_progress")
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
# restart
# ---------------------------------------------------------------------------


def _uid(client, username):
    return asyncio.get_event_loop().run_until_complete(app_uid(client, username))


def _seed_session_for_exercise(
    client: TestClient,
    *,
    conv_id: str,
    kind: str,
    user_id: str,
    exercise_id: int,
) -> None:
    repo = client.app.state.conv_repo
    loop = asyncio.get_event_loop()
    uid = loop.run_until_complete(app_uid(client, user_id))
    loop.run_until_complete(repo.ensure_session(conv_id, kind=kind, user_id=uid))
    loop.run_until_complete(repo.set_session_exercise(conv_id, exercise_id))


def test_restart_archives_named_session_and_triggers_pipeline(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Restartable")
    user = _user_token(client)
    _seed_session_for_exercise(
        client,
        conv_id="pair-restart-1",
        kind="pair_coder",
        user_id="regular",
        exercise_id=ex_id,
    )

    with patch.object(
        client.app.state.chat_service, "maybe_run_pipeline", new=AsyncMock()
    ) as pipeline:
        resp = client.post(
            f"/exercises/{ex_id}/restart",
            json={"conv_id": "pair-restart-1"},
            headers={"Authorization": f"Bearer {user}"},
        )

    assert resp.status_code == 204
    session = asyncio.get_event_loop().run_until_complete(
        client.app.state.conv_repo.get_session("pair-restart-1")
    )
    assert session.archived is True
    pipeline.assert_called_once()
    assert pipeline.call_args.args[:3] == (
        "pair-restart-1",
        _uid(client, "regular"),
        client.app.state.summarizer,
    )


def test_restart_rejects_session_owned_by_another_user(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Restartable")
    alice = _user_token(client, username="alice")
    _user_token(client, username="bob")
    _seed_session_for_exercise(
        client,
        conv_id="pair-bob-1",
        kind="pair_coder",
        user_id="bob",
        exercise_id=ex_id,
    )

    resp = client.post(
        f"/exercises/{ex_id}/restart",
        json={"conv_id": "pair-bob-1"},
        headers={"Authorization": f"Bearer {alice}"},
    )

    assert resp.status_code == 404
    session = asyncio.get_event_loop().run_until_complete(
        client.app.state.conv_repo.get_session("pair-bob-1")
    )
    assert session.archived is False


def test_restart_404_on_missing_exercise(client: TestClient):
    user = _user_token(client)
    resp = client.post(
        "/exercises/9999/restart",
        json={"conv_id": "pair-missing-exercise"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404


def test_restart_is_idempotent_for_already_archived_session(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Restartable")
    user = _user_token(client)
    _seed_session_for_exercise(
        client,
        conv_id="pair-restart-archived",
        kind="pair_coder",
        user_id="regular",
        exercise_id=ex_id,
    )
    asyncio.get_event_loop().run_until_complete(
        client.app.state.conv_repo.archive_session("pair-restart-archived")
    )

    resp = client.post(
        f"/exercises/{ex_id}/restart",
        json={"conv_id": "pair-restart-archived"},
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 204


def test_restart_rejects_exercises_that_disable_student_reset(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(
        client, mgr, title="Locked Restart", allow_student_reset=False
    )
    user = _user_token(client)
    _seed_session_for_exercise(
        client,
        conv_id="pair-restart-locked",
        kind="pair_coder",
        user_id="regular",
        exercise_id=ex_id,
    )

    resp = client.post(
        f"/exercises/{ex_id}/restart",
        json={"conv_id": "pair-restart-locked"},
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 403
    session = asyncio.get_event_loop().run_until_complete(
        client.app.state.conv_repo.get_session("pair-restart-locked")
    )
    assert session.archived is False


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
        repo.set_status(_uid(client, "regular"), ex_id, status="in_progress")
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
        repo.set_status(_uid(client, "regular"), ex_id, topic_uid="a", status="finished")
    )
    loop.run_until_complete(
        repo.set_status(_uid(client, "regular"), ex_id, topic_uid="b", status="finished")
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
    loop.run_until_complete(repo.set_status(_uid(client, "regular"), ex_id, topic_uid="a", status="finished"))
    loop.run_until_complete(repo.set_status(_uid(client, "regular"), ex_id, topic_uid="b", status="finished"))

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
        repo.set_status(_uid(client, "regular"), ex_id, topic_uid="a", status="finished")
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
        repo.set_status(_uid(client, "regular"), ex_id, status="in_progress")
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
    assert data["active"] == [] and data["archived"] == []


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
            created_by_user_id=_uid(client, "alice"),
            target_user_id=_uid(client, "alice"),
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


# ---------------------------------------------------------------------------
# GET /exercises/student-list — assessed completion signal
# ---------------------------------------------------------------------------


def _append_evidence(
    client: TestClient,
    *,
    user_id,
    exercise_id: int,
    status: str = "partial",
    criterion_id: int | None = None,
    outcome: str | None = None,
    event_uid: str = "ev_1",
):
    source = {"pipeline": "learning_evidence"}
    if outcome is not None:
        source["exercise_outcome"] = {"status": outcome, "rationale": "r"}
    return asyncio.get_event_loop().run_until_complete(
        client.app.state.evidence_repo.append_event(
            event_uid=event_uid,
            user_id=str(user_id),
            course_run_id=None,
            objective_id=None,
            criterion_id=criterion_id,
            exercise_id=exercise_id,
            conv_id="pair-1",
            session_id="s1",
            status=status,
            evidence_kind="objective_evidence",
            evidence_excerpt="x",
            interpretation="y",
            confidence="high",
            source_json=source,
        )
    )


def _first_active(client: TestClient, token: str, kind: str = "pair_coding") -> dict:
    return client.get(
        f"/exercises/student-list?kind={kind}",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["active"][0]


def test_student_list_reports_not_applicable_without_a_completion_definition(
    client: TestClient,
):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    # An objective with *no* mastery criteria. A published exercise must target
    # an objective, but targeting one that defines nothing to assess still leaves
    # the pipeline with no verdict to give — which is what not_applicable means.
    client.post(
        f"/courses/{refs['course']['slug']}/objectives",
        json={
            "module_id": refs["module"]["id"],
            "slug": "uncriteriaed",
            "label": "Nothing to assess",
            "description": "Targeted, but defines no mastery criteria.",
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Ex1",
            "status": "available",
            "course_run_id": refs["course"]["id"],
            "objective_references": [
                {"objective_slug": "uncriteriaed", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    user = _user_token(client)

    item = _first_active(client, user)
    assert item["completion"]["state"] == "not_applicable"
    assert item["completion"]["total_count"] == 0


def test_student_list_completion_is_independent_of_the_student_state(
    client: TestClient,
):
    """The two axes must not overwrite each other: a student who marks an
    exercise Finished still shows an unmet assessed signal."""
    mgr = _manager_token(client)
    scope = _create_course_with_objective(client, mgr)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tested",
            "status": "available",
            "hidden_tests": "assert True",
            "course_run_id": scope["course"]["id"],
            "objective_references": [
                {"objective_slug": "lists-objective", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)
    client.patch(
        f"/exercises/{ex_id}/student-state",
        json={"manual_status": "finished"},
        headers={"Authorization": f"Bearer {user}"},
    )

    item = _first_active(client, user)
    assert item["state"] == "finished"
    assert item["completion"]["state"] == "none"


def test_student_list_reports_met_when_the_pipeline_recorded_completion(
    client: TestClient,
):
    mgr = _manager_token(client)
    scope = _create_course_with_objective(client, mgr)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tested",
            "status": "available",
            "hidden_tests": "assert True",
            "course_run_id": scope["course"]["id"],
            "objective_references": [
                {"objective_slug": "lists-objective", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)
    _append_evidence(
        client, user_id=_uid(client, "regular"), exercise_id=ex_id, outcome="completed"
    )

    item = _first_active(client, user)
    assert item["completion"]["state"] == "met"


def test_student_list_reports_partial_for_criterion_linked_exercises(
    client: TestClient,
):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    # Two criteria, so the middle 'partial' state is genuinely reachable.
    client.post(
        f"/courses/{refs['course']['slug']}/objectives",
        json={
            "module_id": refs["module"]["id"],
            "slug": "tuples-objective",
            "label": "Tuples",
            "description": "Tuple basics",
            "criteria": [
                {"label": "Student can identify a tuple"},
                {"label": "Student can predict a TypeError"},
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    entry = next(
        e
        for e in client.get(
            f"/courses/{refs['course']['slug']}/coverage",
            headers={"Authorization": f"Bearer {mgr}"},
        ).json()["objectives"]
        if e["objective"]["slug"] == "tuples-objective"
    )
    uids = [c["criterion_uid"] for c in entry["criteria"]]
    assert len(uids) == 2

    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Linked",
            "status": "available",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "objective_references": [
                {"objective_slug": "tuples-objective", "criterion_uids": uids}
            ],
            "completion_criterion_uids": uids,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)

    item = _first_active(client, user)
    assert item["completion"]["state"] == "none"
    assert item["completion"]["total_count"] == len(uids)
    assert item["completion"]["met_count"] == 0

    criterion = asyncio.get_event_loop().run_until_complete(
        client.app.state.course_repo.get_criterion_by_uid(uids[0])
    )
    _append_evidence(
        client,
        user_id=_uid(client, "regular"),
        exercise_id=ex_id,
        criterion_id=criterion.id,
        status="partial",
    )

    item = _first_active(client, user)
    assert item["completion"]["met_count"] == 1
    assert item["completion"]["state"] == "partial"


def test_student_list_completion_ignores_another_students_evidence(
    client: TestClient,
):
    mgr = _manager_token(client)
    scope = _create_course_with_objective(client, mgr)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tested",
            "status": "available",
            "hidden_tests": "assert True",
            "course_run_id": scope["course"]["id"],
            "objective_references": [
                {"objective_slug": "lists-objective", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)
    _append_evidence(
        client, user_id=_uid(client, "someone-else"), exercise_id=ex_id, outcome="completed"
    )

    item = _first_active(client, user)
    assert item["completion"]["state"] == "none"


def test_student_list_falls_back_to_targeted_criteria_when_nothing_else_is_set(
    client: TestClient,
):
    """An exercise that targets criteria but ticks none and has no hidden tests
    must still report progress, not a bare 'not applicable'."""
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    entry = next(
        e
        for e in client.get(
            f"/courses/{refs['course']['slug']}/coverage",
            headers={"Authorization": f"Bearer {mgr}"},
        ).json()["objectives"]
        if e["objective"]["slug"] == "lists-objective"
    )
    uids = [c["criterion_uid"] for c in entry["criteria"]]

    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "No definition",
            "status": "available",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "objective_references": [
                {"objective_slug": "lists-objective", "criterion_uids": uids}
            ],
            # no completion_criterion_uids, no hidden_tests
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)

    item = _first_active(client, user)
    assert item["completion"]["state"] == "none"
    assert item["completion"]["total_count"] == len(uids)

    criterion = asyncio.get_event_loop().run_until_complete(
        client.app.state.course_repo.get_criterion_by_uid(uids[0])
    )
    _append_evidence(
        client,
        user_id=_uid(client, "regular"),
        exercise_id=ex_id,
        criterion_id=criterion.id,
        status="mastered",
        event_uid="ev_fallback",
    )

    item = _first_active(client, user)
    assert item["completion"]["state"] == "met"


def test_student_list_exposes_the_latest_attempt_conversation(client: TestClient):
    mgr = _manager_token(client)
    scope = _create_course_with_objective(client, mgr)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Tested",
            "status": "available",
            "hidden_tests": "assert True",
            "course_run_id": scope["course"]["id"],
            "objective_references": [
                {"objective_slug": "lists-objective", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)
    assert _first_active(client, user)["latest_conv_id"] is None

    _append_evidence(
        client,
        user_id=_uid(client, "regular"),
        exercise_id=ex_id,
        outcome="in_progress",
        event_uid="ev_latest_conv",
    )
    assert _first_active(client, user)["latest_conv_id"] == "pair-1"


# ---------------------------------------------------------------------------
# GET /exercises/{id}/topic-progress — both axes, per topic
#
# The topic cards are reached by router state captured when the exercise was
# launched, so they need a live read of their own: the student's own status
# changes while they are in a session, and the assessed verdict lands afterwards.
# ---------------------------------------------------------------------------


def _append_topic_evidence(
    client: TestClient,
    *,
    user_id,
    exercise_id: int,
    topic_uid: str,
    component: str,
    status: str,
    conv_id: str,
    event_uid: str,
):
    return asyncio.get_event_loop().run_until_complete(
        client.app.state.evidence_repo.append_event(
            event_uid=event_uid,
            user_id=str(user_id),
            course_run_id=None,
            objective_id=None,
            criterion_id=None,
            exercise_id=exercise_id,
            conv_id=conv_id,
            session_id="s1",
            status=status,
            evidence_kind="completion_signal",
            evidence_excerpt="x",
            interpretation="y",
            confidence="high",
            source_json={
                "pipeline": "learning_evidence",
                "ta_topic_uid": topic_uid,
                "ta_topic_status": "complete" if status == "addressed" else "incomplete",
                "expected_component": component,
            },
        )
    )


def _topic_progress(client: TestClient, token: str, exercise_id: int):
    resp = client.get(
        f"/exercises/{exercise_id}/topic-progress",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    return resp.json()


def test_topic_progress_lists_every_topic_in_configuration_order(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a", "b", "c"])
    user = _user_token(client)

    items = _topic_progress(client, user, ex_id)
    assert [i["topic_uid"] for i in items] == ["a", "b", "c"]
    assert all(i["state"] == "not_started" for i in items)
    assert all(i["completion"]["state"] == "none" for i in items)


def test_topic_progress_reports_the_students_own_status(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a", "b"])
    user = _user_token(client)
    client.patch(
        f"/exercises/{ex_id}/student-state",
        json={"topic_uid": "b", "status": "finished"},
        headers={"Authorization": f"Bearer {user}"},
    )

    by_uid = {i["topic_uid"]: i for i in _topic_progress(client, user, ex_id)}
    assert by_uid["a"]["state"] == "not_started"
    assert by_uid["b"]["state"] == "finished"


def test_topic_progress_reports_assessed_completion_per_topic(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a", "b"])
    user = _user_token(client)
    uid = _uid(client, "regular")
    _append_topic_evidence(
        client, user_id=uid, exercise_id=ex_id, topic_uid="a",
        component="one", status="addressed", conv_id="office_hours-a", event_uid="ev_a1",
    )
    _append_topic_evidence(
        client, user_id=uid, exercise_id=ex_id, topic_uid="b",
        component="one", status="addressed", conv_id="office_hours-b", event_uid="ev_b1",
    )
    _append_topic_evidence(
        client, user_id=uid, exercise_id=ex_id, topic_uid="b",
        component="two", status="unresolved", conv_id="office_hours-b", event_uid="ev_b2",
    )

    by_uid = {i["topic_uid"]: i for i in _topic_progress(client, user, ex_id)}
    assert by_uid["a"]["completion"]["state"] == "met"
    assert by_uid["b"]["completion"]["state"] == "partial"
    assert by_uid["b"]["completion"]["met_count"] == 1
    assert by_uid["b"]["completion"]["total_count"] == 2


def test_topic_progress_agrees_with_the_exercise_card(client: TestClient):
    """The exercise dot is a count of the topic dots: one met of two."""
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a", "b"])
    user = _user_token(client)
    uid = _uid(client, "regular")
    _append_topic_evidence(
        client, user_id=uid, exercise_id=ex_id, topic_uid="a",
        component="one", status="addressed", conv_id="office_hours-a", event_uid="ev_x1",
    )

    topics = _topic_progress(client, user, ex_id)
    met = [i for i in topics if i["completion"]["state"] == "met"]
    item = _first_active(client, user, kind="ta_office_hours")
    assert len(met) == item["completion"]["met_count"] == 1
    assert len(topics) == item["completion"]["total_count"] == 2


def test_topic_progress_ignores_another_students_evidence(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta(client, mgr, refs, title="TA", topic_uids=["a"])
    user = _user_token(client)
    other = _user_token(client, "other")
    _append_topic_evidence(
        client, user_id=_uid(client, "other"), exercise_id=ex_id, topic_uid="a",
        component="one", status="addressed", conv_id="office_hours-o", event_uid="ev_o1",
    )

    assert _topic_progress(client, user, ex_id)[0]["completion"]["state"] == "none"
    assert _topic_progress(client, other, ex_id)[0]["completion"]["state"] == "met"


def test_topic_progress_is_empty_for_an_exercise_without_topics(client: TestClient):
    mgr = _manager_token(client)
    ex_id = _make_pair(client, mgr, title="Pair")
    user = _user_token(client)
    assert _topic_progress(client, user, ex_id) == []


def test_topic_progress_404s_for_an_unknown_exercise(client: TestClient):
    user = _user_token(client)
    resp = client.get(
        "/exercises/9999/topic-progress",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404
