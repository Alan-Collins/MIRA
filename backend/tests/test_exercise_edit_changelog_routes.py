"""Routes for editing a live exercise: impact preview, scoped reset, changelog."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    ).json()["token"]


def _user_token(client: TestClient, username: str = "regular") -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login", json={"username": username, "password": "securepass12345"}
    ).json()["token"]


def _headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _course(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "run-a", "title": "Run A"},
        headers=_headers(token),
    ).json()
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "s1", "title": "S1"},
        headers=_headers(token),
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "m1", "title": "M1", "position": 1},
        headers=_headers(token),
    ).json()
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "obj-1",
            "label": "Objective 1",
            "criteria": [{"label": "Explains it"}],
        },
        headers=_headers(token),
    )
    return {"course": course, "module": module}


def _make_pair(client: TestClient, token: str) -> int:
    resp = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Pairing", "description": "Original"},
        headers=_headers(token),
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def _ta_topics() -> list[dict]:
    return [
        {
            "uid": "lists",
            "question": "Why lists?",
            "objective_references": [{"objective_slug": "obj-1", "criterion_uids": []}],
            "expected_answers": ["Because mutable."],
        },
        {
            "uid": "tuples",
            "question": "Why tuples?",
            "objective_references": [{"objective_slug": "obj-1", "criterion_uids": []}],
            "expected_answers": ["Because immutable."],
        },
    ]


def _make_ta(client: TestClient, token: str) -> int:
    refs = _course(client, token)
    resp = client.post(
        "/exercises",
        json={
            "kind": "ta_office_hours",
            "title": "Office Hours",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "ta_topics": _ta_topics(),
        },
        headers=_headers(token),
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def _ws_ticket(client: TestClient, token: str) -> str:
    return client.post("/auth/ws-ticket", headers=_headers(token)).json()["ticket"]


def _join(
    client: TestClient,
    conv_id: str,
    token: str,
    exercise_id: int,
    topic_uid: str | None = None,
) -> None:
    ticket = _ws_ticket(client, token)
    with client.websocket_connect(
        f"/ws?ticket={ticket}", headers={"Origin": "http://localhost:5173"}
    ) as ws:
        ws.send_json({
            "type": "join",
            "conv_id": conv_id,
            "is_popup": False,
            "exercise_id": exercise_id,
            **({"topic_uid": topic_uid} if topic_uid else {}),
        })
        assert ws.receive_json()["type"] == "history_snapshot"


def _changelog(client: TestClient, exercise_id: int) -> list:
    return asyncio.get_event_loop().run_until_complete(
        client.app.state.exercise_changelog_repo.list_for_exercise(exercise_id)
    )


# ---------------------------------------------------------------------------
# POST /exercises/{id}/edit-impact
# ---------------------------------------------------------------------------


def test_impact_preview_reports_a_cosmetic_edit(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    resp = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"description": "A clearer description"},
        headers=_headers(token),
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["severity"] == "cosmetic"
    assert [f["field"] for f in body["fields"]] == ["description"]
    assert body["fields"][0]["label"]
    assert body["fields"][0]["reason"]


def test_impact_preview_reports_a_breaking_edit(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    resp = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"before_script": "mkdir /sandbox/data/new"},
        headers=_headers(token),
    )

    assert resp.json()["severity"] == "breaking"


def test_impact_preview_counts_active_sessions(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-one", user, ex_id)
    _join(client, "pair-two", user, ex_id)

    body = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"description": "New"},
        headers=_headers(token),
    ).json()

    assert body["active_session_count"] == 2
    assert body["affected_session_count"] == 2
    assert body["students_touched"] is True


def test_impact_preview_says_no_students_have_touched_a_fresh_exercise(client: TestClient):
    """Pre-release iteration should write no history, so the form needs to know
    there is nobody to tell."""
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    body = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"description": "New"},
        headers=_headers(token),
    ).json()

    assert body["students_touched"] is False


def test_impact_preview_ignores_unchanged_fields(client: TestClient):
    """The form submits everything on every save."""
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    body = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"title": "Pairing", "description": "Original"},
        headers=_headers(token),
    ).json()

    assert body["severity"] == "silent"
    assert body["fields"] == []


def test_impact_preview_flags_concealed_content(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    body = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"hidden_tests": "assert f(1) == 2"},
        headers=_headers(token),
    ).json()

    assert body["conceals_content"] is True


def test_impact_preview_scopes_a_ta_edit_to_the_changed_topic(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_ta(client, token)
    topics = _ta_topics()
    topics[1]["question"] = "Why tuples, really?"

    body = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"ta_topics": topics},
        headers=_headers(token),
    ).json()

    assert body["topic_uids"] == ["tuples"]
    assert body["exercise_scoped"] is False


def test_impact_preview_requires_a_manager(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)
    user = _user_token(client)

    resp = client.post(
        f"/exercises/{ex_id}/edit-impact",
        json={"description": "New"},
        headers=_headers(user),
    )
    assert resp.status_code == 403


def test_impact_preview_404s_for_an_unknown_exercise(client: TestClient):
    token = _manager_token(client)
    resp = client.post(
        "/exercises/9999/edit-impact", json={"description": "x"}, headers=_headers(token)
    )
    assert resp.status_code == 404


def test_impact_preview_rejects_a_payload_the_save_would_reject(client: TestClient):
    """Better to fail here than after the manager has written a changelog note
    for a save that was never going to land."""
    token = _manager_token(client)
    _make_pair(client, token)
    other = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Taken"},
        headers=_headers(token),
    ).json()["id"]

    resp = client.post(
        f"/exercises/{other}/edit-impact",
        json={"title": "Pairing"},
        headers=_headers(token),
    )
    assert resp.status_code == 409


# ---------------------------------------------------------------------------
# Scoped resets (TA office hours)
# ---------------------------------------------------------------------------


def test_reset_only_archives_sessions_in_the_changed_topic(client: TestClient):
    """A rewrite of one topic must leave the other topics' sessions alone —
    resetting them would destroy work over a change that never touched it."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _join(client, "office_hours-tuples", user, ex_id, topic_uid="tuples")

    topics = _ta_topics()
    topics[1]["question"] = "Why tuples, really?"
    resp = client.put(
        f"/exercises/{ex_id}",
        json={
            "ta_topics": topics,
            "reset_sessions": True,
            "changelog_student_note": "Reworded the tuples question.",
        },
        headers=_headers(token),
    )
    assert resp.status_code == 200

    conv_repo = client.app.state.conv_repo
    loop = asyncio.get_event_loop()
    lists = loop.run_until_complete(conv_repo.get_session("office_hours-lists"))
    tuples = loop.run_until_complete(conv_repo.get_session("office_hours-tuples"))
    assert lists.archived is False
    assert tuples.archived is True


def test_an_exercise_wide_ta_edit_reaches_every_topic(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _join(client, "office_hours-tuples", user, ex_id, topic_uid="tuples")

    resp = client.put(
        f"/exercises/{ex_id}",
        json={
            "manager_prompt": "Be brief with everyone.",
            "reset_sessions": True,
            "changelog_student_note": "Changed how the TA answers.",
        },
        headers=_headers(token),
    )
    assert resp.status_code == 200

    conv_repo = client.app.state.conv_repo
    loop = asyncio.get_event_loop()
    for conv_id in ("office_hours-lists", "office_hours-tuples"):
        assert loop.run_until_complete(conv_repo.get_session(conv_id)).archived is True


# ---------------------------------------------------------------------------
# Changelog entries written by the save
# ---------------------------------------------------------------------------


def test_save_records_the_managers_notes(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    client.put(
        f"/exercises/{ex_id}",
        json={
            "description": "A clearer description",
            "changelog_student_note": "Reworded the brief.",
            "changelog_internal_note": "It read as if the tests were provided.",
        },
        headers=_headers(token),
    )

    entries = _changelog(client, ex_id)
    assert len(entries) == 1
    assert entries[0].student_note == "Reworded the brief."
    assert entries[0].internal_note == "It read as if the tests were provided."
    assert entries[0].severity == "cosmetic"
    assert entries[0].topic_uid == ""


def test_a_silent_save_with_no_notes_records_nothing(client: TestClient):
    """Pre-release iteration must not accumulate history."""
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    client.put(
        f"/exercises/{ex_id}",
        json={"reference_solution": "print(1)"},
        headers=_headers(token),
    )

    assert _changelog(client, ex_id) == []


def test_a_silent_save_with_an_internal_note_is_still_recorded(client: TestClient):
    """The manager asked for it to be remembered, so remember it."""
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    client.put(
        f"/exercises/{ex_id}",
        json={
            "reference_solution": "print(1)",
            "changelog_internal_note": "Worked solution now matches the new tests.",
        },
        headers=_headers(token),
    )

    entries = _changelog(client, ex_id)
    assert len(entries) == 1
    assert entries[0].student_note == ""
    assert entries[0].internal_note


def test_a_ta_edit_records_one_entry_per_changed_topic(client: TestClient):
    """Per-topic entries are what let a topic card carry its own changelog
    without naming the topics a student has not opened."""
    token = _manager_token(client)
    ex_id = _make_ta(client, token)
    topics = _ta_topics()
    topics[0]["question"] = "Why lists, really?"
    topics[1]["question"] = "Why tuples, really?"

    client.put(
        f"/exercises/{ex_id}",
        json={"ta_topics": topics, "changelog_student_note": "Reworded both questions."},
        headers=_headers(token),
    )

    entries = _changelog(client, ex_id)
    assert {e.topic_uid for e in entries} == {"lists", "tuples"}
    assert all(e.student_note == "Reworded both questions." for e in entries)


def test_a_reset_is_recorded_on_the_entry(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-reset-me", user, ex_id)

    client.put(
        f"/exercises/{ex_id}",
        json={
            "before_script": "echo hi",
            "reset_sessions": True,
            "changelog_student_note": "The sandbox changed — please start again.",
        },
        headers=_headers(token),
    )

    entries = _changelog(client, ex_id)
    assert entries[0].sessions_reset is True
    assert entries[0].severity == "breaking"


def test_keeping_sessions_records_an_entry_that_says_so(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-keep-me", user, ex_id)

    client.put(
        f"/exercises/{ex_id}",
        json={"description": "Clearer", "changelog_student_note": "Typo fix."},
        headers=_headers(token),
    )

    entries = _changelog(client, ex_id)
    assert entries[0].sessions_reset is False


def test_entries_accumulate_rather_than_replace(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)

    for note in ("First fix.", "Second fix.", "Third fix."):
        client.put(
            f"/exercises/{ex_id}",
            json={"description": note, "changelog_student_note": note},
            headers=_headers(token),
        )

    assert [e.student_note for e in _changelog(client, ex_id)] == [
        "Third fix.",
        "Second fix.",
        "First fix.",
    ]


# ---------------------------------------------------------------------------
# Rejoining a session the manager reset while the student was away
# ---------------------------------------------------------------------------


def _drain_until_rejoin(ws, conv_id: str, exercise_id: int) -> list[str]:
    """Frame types pending on the socket, using a second join as the sync point.

    A websocket read blocks, so "read N frames" hangs whenever fewer than N are
    waiting — which is exactly the case a test asserting *absence* is in. A join
    always answers with a history_snapshot, so re-joining gives a terminator to
    read up to.
    """
    ws.send_json({
        "type": "join",
        "conv_id": conv_id,
        "is_popup": False,
        "exercise_id": exercise_id,
    })
    types: list[str] = []
    for _ in range(20):
        frame = ws.receive_json()
        if frame["type"] == "history_snapshot":
            break
        types.append(frame["type"])
    return types


def _join_reading_frames(
    client: TestClient, conv_id: str, token: str, exercise_id: int
) -> list[str]:
    ticket = _ws_ticket(client, token)
    with client.websocket_connect(
        f"/ws?ticket={ticket}", headers={"Origin": "http://localhost:5173"}
    ) as ws:
        ws.send_json({
            "type": "join",
            "conv_id": conv_id,
            "is_popup": False,
            "exercise_id": exercise_id,
        })
        assert ws.receive_json()["type"] == "history_snapshot"
        return _drain_until_rejoin(ws, conv_id, exercise_id)


def _seed_message(client: TestClient, conv_id: str) -> None:
    asyncio.get_event_loop().run_until_complete(
        client.app.state.conv_repo.append_message(conv_id, "user", "Hello")
    )


def test_rejoining_a_reset_session_is_told_it_was_reset(client: TestClient):
    """The common case: the edit lands while the student is away, so nothing
    reaches them live. Without this they return to a session that has quietly
    left the world and are told nothing."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-away", user, ex_id)
    _seed_message(client, "pair-away")

    client.put(
        f"/exercises/{ex_id}",
        json={
            "before_script": "echo hi",
            "reset_sessions": True,
            "changelog_student_note": "The sandbox changed — please start again.",
        },
        headers=_headers(token),
    )

    assert "exercise_reset" in _join_reading_frames(client, "pair-away", user, ex_id)


def test_rejoining_an_empty_reset_session_says_nothing(client: TestClient):
    """A student who opened the exercise and left lost nothing, and should not
    be told they did."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-empty", user, ex_id)

    client.put(
        f"/exercises/{ex_id}",
        json={
            "before_script": "echo hi",
            "reset_sessions": True,
            "changelog_student_note": "Please start again.",
        },
        headers=_headers(token),
    )

    assert "exercise_reset" not in _join_reading_frames(client, "pair-empty", user, ex_id)


def test_rejoining_a_kept_session_says_nothing(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-kept", user, ex_id)
    _seed_message(client, "pair-kept")

    client.put(
        f"/exercises/{ex_id}",
        json={"description": "Clearer", "changelog_student_note": "Typo fix."},
        headers=_headers(token),
    )

    assert "exercise_reset" not in _join_reading_frames(client, "pair-kept", user, ex_id)


def test_a_kept_session_is_told_live_that_the_exercise_changed(client: TestClient):
    """The counterpart to a reset: a notice, not an eviction."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    ticket = _ws_ticket(client, user)

    with client.websocket_connect(
        f"/ws?ticket={ticket}", headers={"Origin": "http://localhost:5173"}
    ) as ws:
        ws.send_json({
            "type": "join",
            "conv_id": "pair-live",
            "is_popup": False,
            "exercise_id": ex_id,
        })
        assert ws.receive_json()["type"] == "history_snapshot"

        client.put(
            f"/exercises/{ex_id}",
            json={"description": "Clearer", "changelog_student_note": "Typo fix."},
            headers=_headers(token),
        )

        types = _drain_until_rejoin(ws, "pair-live", ex_id)

    assert "exercise_updated" in types
