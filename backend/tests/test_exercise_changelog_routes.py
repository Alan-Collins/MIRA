"""Reading and withdrawing a changelog: manager view, student view, gating.

Entries are created the only way they ever are in production — by saving an
exercise with a changelog note — so the gating is exercised against rows the
real path wrote.
"""

from __future__ import annotations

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
    """Create the run/section/module/objective an exercise needs to be publishable,
    reusing them when a test builds more than one exercise."""
    existing = client.get("/courses/run-a", headers=_headers(token))
    if existing.status_code == 200:
        detail = existing.json()
        return {"course": detail["run"], "module": detail["modules"][0]}
    course = client.post(
        "/courses", json={"slug": "run-a", "title": "Run A"}, headers=_headers(token)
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


def _make_pair(client: TestClient, token: str, title: str = "Pairing") -> int:
    """A *published* pair-coding exercise — an unpublished one is invisible to
    students, so no badge could ever reach the list."""
    refs = _course(client, token)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": title,
            "description": "Original",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "slug": title.lower().replace(" ", "-"),
            "status": "available",
            "objective_references": [
                {"objective_slug": "obj-1", "criterion_uids": []}
            ],
        },
        headers=_headers(token),
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def _topics(lists_q: str = "Why lists?", tuples_q: str = "Why tuples?") -> list[dict]:
    return [
        {
            "uid": "lists",
            "question": lists_q,
            "objective_references": [{"objective_slug": "obj-1", "criterion_uids": []}],
            "expected_answers": ["Because mutable."],
        },
        {
            "uid": "tuples",
            "question": tuples_q,
            "objective_references": [{"objective_slug": "obj-1", "criterion_uids": []}],
            "expected_answers": ["Because immutable."],
        },
    ]


def _make_ta(client: TestClient, token: str) -> int:
    refs = _course(client, token)
    return client.post(
        "/exercises",
        json={
            "kind": "ta_office_hours",
            "title": "Office Hours",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "slug": "office-hours",
            "status": "available",
            "ta_topics": _topics(),
        },
        headers=_headers(token),
    ).json()["id"]


def _save(client: TestClient, token: str, exercise_id: int, **payload) -> None:
    resp = client.put(
        f"/exercises/{exercise_id}", json=payload, headers=_headers(token)
    )
    assert resp.status_code == 200, resp.text


def _join(
    client: TestClient,
    conv_id: str,
    token: str,
    exercise_id: int,
    topic_uid: str | None = None,
) -> None:
    """Open a session, which is what marks the student as having started."""
    ticket = client.post("/auth/ws-ticket", headers=_headers(token)).json()["ticket"]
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


def _manager_log(client: TestClient, token: str, exercise_id: int) -> list:
    return client.get(
        f"/exercises/{exercise_id}/changelog", headers=_headers(token)
    ).json()["entries"]


def _student_log(client: TestClient, token: str, exercise_id: int) -> dict:
    return client.get(
        f"/exercises/{exercise_id}/changelog/student", headers=_headers(token)
    ).json()


# ---------------------------------------------------------------------------
# Manager view
# ---------------------------------------------------------------------------


def test_manager_sees_both_notes(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)
    _save(
        client, token, ex_id,
        completion_criteria="Explains it clearly",
        changelog_student_note="Broadened what counts as complete.",
        changelog_internal_note="A student's answer should have counted.",
    )

    body = _manager_log(client, token, ex_id)
    assert len(body) == 1
    assert body[0]["student_note"] == "Broadened what counts as complete."
    assert body[0]["internal_note"] == "A student's answer should have counted."


def test_manager_changelog_is_newest_first(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)
    _save(client, token, ex_id, description="One", changelog_student_note="First")
    _save(client, token, ex_id, description="Two", changelog_student_note="Second")

    assert [e["student_note"] for e in _manager_log(client, token, ex_id)] == [
        "Second", "First"
    ]


def test_manager_changelog_requires_a_manager(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)
    resp = client.get(
        f"/exercises/{ex_id}/changelog", headers=_headers(_user_token(client))
    )
    assert resp.status_code == 403


def test_manager_changelog_404s_for_an_unknown_exercise(client: TestClient):
    resp = client.get("/exercises/9999/changelog", headers=_headers(_manager_token(client)))
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Redaction
# ---------------------------------------------------------------------------


def test_redaction_blanks_the_student_note_and_keeps_the_entry(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)
    _save(
        client, token, ex_id, description="New",
        changelog_student_note="The answer is 42",
        changelog_internal_note="Oops.",
    )
    entry_id = _manager_log(client, token, ex_id)[0]["id"]

    resp = client.post(
        f"/exercises/{ex_id}/changelog/{entry_id}/redact", headers=_headers(token)
    )

    assert resp.status_code == 200
    assert resp.json()["student_note"] == ""
    assert resp.json()["redacted"] is True
    assert resp.json()["internal_note"] == "Oops."
    assert len(_manager_log(client, token, ex_id)) == 1


def test_a_redacted_entry_disappears_from_the_student_view(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-redact", user, ex_id)
    _save(
        client, token, ex_id, description="New",
        changelog_student_note="The answer is 42",
    )
    entry_id = _manager_log(client, token, ex_id)[0]["id"]
    assert _student_log(client, user, ex_id)["entries"]

    client.post(f"/exercises/{ex_id}/changelog/{entry_id}/redact", headers=_headers(token))

    assert _student_log(client, user, ex_id)["entries"] == []


def test_redacting_an_entry_from_another_exercise_404s(client: TestClient):
    token = _manager_token(client)
    a, b = _make_pair(client, token, "A"), _make_pair(client, token, "B")
    _save(client, token, a, description="New", changelog_student_note="For A")
    entry_id = _manager_log(client, token, a)[0]["id"]

    resp = client.post(
        f"/exercises/{b}/changelog/{entry_id}/redact", headers=_headers(token)
    )
    assert resp.status_code == 404


def test_redaction_requires_a_manager(client: TestClient):
    token = _manager_token(client)
    ex_id = _make_pair(client, token)
    _save(client, token, ex_id, description="New", changelog_student_note="x")
    entry_id = _manager_log(client, token, ex_id)[0]["id"]

    resp = client.post(
        f"/exercises/{ex_id}/changelog/{entry_id}/redact",
        headers=_headers(_user_token(client)),
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Student view — gated on what they have actually worked in
# ---------------------------------------------------------------------------


def test_student_who_has_not_started_sees_nothing(client: TestClient):
    """A changelog they have no context for is noise, and for TA office hours it
    would give away the question."""
    token = _manager_token(client)
    ex_id = _make_pair(client, token)
    _save(client, token, ex_id, description="New", changelog_student_note="Reworded.")

    body = _student_log(client, _user_token(client), ex_id)
    assert body["entries"] == []
    assert body["unread_count"] == 0


def test_student_who_has_started_sees_the_entries(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-started", user, ex_id)
    _save(client, token, ex_id, description="New", changelog_student_note="Reworded.")

    body = _student_log(client, user, ex_id)
    assert [e["student_note"] for e in body["entries"]] == ["Reworded."]
    assert body["unread_count"] == 1


def test_student_never_sees_the_internal_note(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-internal", user, ex_id)
    _save(
        client, token, ex_id, description="New",
        changelog_student_note="Broadened the criteria.",
        changelog_internal_note="The rubric demanded the phrase 'time complexity'.",
    )

    raw = client.get(
        f"/exercises/{ex_id}/changelog/student", headers=_headers(user)
    ).text
    assert "time complexity" not in raw
    assert "internal_note" not in raw


def test_an_entry_with_no_student_note_is_not_shown(client: TestClient):
    """A silent fix logged for the manager's own benefit says nothing to anyone."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-quiet", user, ex_id)
    _save(
        client, token, ex_id, reference_solution="print(1)",
        changelog_internal_note="Tidied the worked solution.",
    )

    assert _student_log(client, user, ex_id)["entries"] == []


def test_a_topic_the_student_has_not_started_is_withheld(client: TestClient):
    """The core TA rule: an entry about a topic they have not opened would both
    mislead them and pre-empt the question."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _save(
        client, token, ex_id,
        ta_topics=_topics(lists_q="Why lists, really?", tuples_q="Why tuples, really?"),
        changelog_student_note="Reworded the question.",
    )

    body = _student_log(client, user, ex_id)
    assert [e["topic_uid"] for e in body["entries"]] == ["lists"]


def test_starting_a_topic_also_admits_exercise_wide_entries(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _save(
        client, token, ex_id, manager_prompt="Be brief.",
        changelog_student_note="Changed how the TA answers.",
    )

    body = _student_log(client, user, ex_id)
    assert [e["topic_uid"] for e in body["entries"]] == [""]


# ---------------------------------------------------------------------------
# Read watermark
# ---------------------------------------------------------------------------


def test_marking_read_clears_the_unread_count(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-read", user, ex_id)
    _save(client, token, ex_id, description="New", changelog_student_note="One")

    client.post(f"/exercises/{ex_id}/changelog/mark-read", headers=_headers(user))

    body = _student_log(client, user, ex_id)
    assert body["unread_count"] == 0
    assert len(body["entries"]) == 1  # the entry stays readable


def test_a_later_entry_makes_the_badge_return(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-again", user, ex_id)
    _save(client, token, ex_id, description="One", changelog_student_note="One")
    client.post(f"/exercises/{ex_id}/changelog/mark-read", headers=_headers(user))

    _save(client, token, ex_id, description="Two", changelog_student_note="Two")

    assert _student_log(client, user, ex_id)["unread_count"] == 1


def test_marking_read_does_not_silence_an_unstarted_topic(client: TestClient):
    """Marking read past an entry the student was never shown would clear a badge
    they have yet to receive."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _save(
        client, token, ex_id,
        ta_topics=_topics(lists_q="Why lists, really?", tuples_q="Why tuples, really?"),
        changelog_student_note="Reworded the question.",
    )
    client.post(f"/exercises/{ex_id}/changelog/mark-read", headers=_headers(user))
    assert _student_log(client, user, ex_id)["unread_count"] == 0

    # The student later opens the tuples topic and meets its entry for the first time.
    _join(client, "office_hours-tuples", user, ex_id, topic_uid="tuples")

    body = _student_log(client, user, ex_id)
    assert body["unread_count"] == 1
    assert {e["topic_uid"] for e in body["entries"]} == {"lists", "tuples"}


def test_marking_read_requires_a_known_exercise(client: TestClient):
    resp = client.post(
        "/exercises/9999/changelog/mark-read", headers=_headers(_user_token(client))
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Badge data on the student list
# ---------------------------------------------------------------------------


def _list_item(client: TestClient, token: str, kind: str, exercise_id: int) -> dict:
    body = client.get(
        f"/exercises/student-list?kind={kind}", headers=_headers(token)
    ).json()
    for item in body["active"] + body["archived"]:
        if item["exercise"]["id"] == exercise_id:
            return item
    raise AssertionError(f"exercise {exercise_id} not in the student list")


def test_no_badge_before_a_student_has_started(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _save(client, token, ex_id, description="New", changelog_student_note="Reworded.")

    assert _list_item(client, user, "pair_coding", ex_id)["changelog"] is None


def test_badge_appears_once_the_student_has_started(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-badge", user, ex_id)
    _save(client, token, ex_id, description="New", changelog_student_note="Reworded.")

    badge = _list_item(client, user, "pair_coding", ex_id)["changelog"]
    assert badge["unread_count"] == 1
    assert badge["latest_at"]
    assert badge["sessions_reset"] is False


def test_badge_says_when_the_newest_entry_reset_sessions(client: TestClient):
    """A reset badge is a different message with a different urgency."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-reset-badge", user, ex_id)
    _save(
        client, token, ex_id, before_script="echo hi", reset_sessions=True,
        changelog_student_note="The sandbox changed — please start again.",
    )

    badge = _list_item(client, user, "pair_coding", ex_id)["changelog"]
    assert badge["sessions_reset"] is True


def test_badge_clears_once_read(client: TestClient):
    """The badge *is* the unread signal — there is no read/unread styling."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-clear", user, ex_id)
    _save(client, token, ex_id, description="New", changelog_student_note="Reworded.")

    client.post(f"/exercises/{ex_id}/changelog/mark-read", headers=_headers(user))

    assert _list_item(client, user, "pair_coding", ex_id)["changelog"] is None


def test_an_entry_with_no_student_note_raises_no_badge(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-silent", user, ex_id)
    _save(
        client, token, ex_id, reference_solution="print(1)",
        changelog_internal_note="For my own notes.",
    )

    assert _list_item(client, user, "pair_coding", ex_id)["changelog"] is None


def test_ta_badge_counts_only_topics_the_student_started(client: TestClient):
    """The parent card must say "1 topic updated", not a bare "Updated" that
    only one of two topics would bear out."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _save(
        client, token, ex_id,
        ta_topics=_topics(lists_q="Why lists, really?", tuples_q="Why tuples, really?"),
        changelog_student_note="Reworded the question.",
    )

    item = _list_item(client, user, "ta_office_hours", ex_id)
    assert item["changelog"]["unread_count"] == 1
    assert item["changelog_topic_count"] == 1


def test_ta_topic_badge_lands_only_on_the_changed_topic(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _join(client, "office_hours-tuples", user, ex_id, topic_uid="tuples")
    _save(
        client, token, ex_id,
        ta_topics=_topics(tuples_q="Why tuples, really?"),
        changelog_student_note="Reworded the tuples question.",
    )

    item = _list_item(client, user, "ta_office_hours", ex_id)
    by_uid = {t["topic_uid"]: t["changelog"] for t in item["topic_states"]}
    assert by_uid["tuples"] is not None
    assert by_uid["lists"] is None
    assert item["changelog_topic_count"] == 1


def test_an_exercise_wide_ta_edit_raises_no_topic_badges(client: TestClient):
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_ta(client, token)
    _join(client, "office_hours-lists", user, ex_id, topic_uid="lists")
    _save(
        client, token, ex_id, manager_prompt="Be brief.",
        changelog_student_note="Changed how the TA answers.",
    )

    item = _list_item(client, user, "ta_office_hours", ex_id)
    assert item["changelog"] is not None
    assert item["changelog_topic_count"] == 0
    assert all(t["changelog"] is None for t in item["topic_states"])


def test_changelog_payloads_carry_the_course_timezone(client: TestClient):
    """Both sides must date an entry the same way — a viewer-local rendering
    would get "since I last worked on it" wrong for anyone outside the course's
    own zone."""
    token = _manager_token(client)
    user = _user_token(client)
    ex_id = _make_pair(client, token)
    _join(client, "pair-tz", user, ex_id)
    _save(client, token, ex_id, description="New", changelog_student_note="Reworded.")

    manager = client.get(f"/exercises/{ex_id}/changelog", headers=_headers(token)).json()
    student = _student_log(client, user, ex_id)
    listing = client.get(
        "/exercises/student-list?kind=pair_coding", headers=_headers(user)
    ).json()

    assert manager["timezone"]
    assert student["timezone"] == manager["timezone"]
    assert listing["timezone"] == manager["timezone"]
