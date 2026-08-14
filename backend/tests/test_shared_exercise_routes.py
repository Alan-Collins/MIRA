"""Share-with-mentor route contracts."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient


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


def _run(coro):
    return asyncio.run(coro)


from .conftest import app_uid


def _uid(client, username):
    return _run(app_uid(client, username))


def _create_pair(client: TestClient, title: str = "Pair Drill") -> int:
    ex = _run(client.app.state.exercise_repo.create(kind="pair_coding", title=title))
    return ex.id


def _create_ta(client: TestClient, title: str = "Office Hours") -> int:
    topics = [{"uid": "lists", "question": "Can you explain lists?"}]
    ex = _run(
        client.app.state.exercise_repo.create(
            kind="ta_office_hours",
            title=title,
            ta_topics_json=json.dumps(topics),
        )
    )
    return ex.id


def test_share_with_mentor_inserts_pending_row(client: TestClient):
    user = _user_token(client)
    ex_id = _create_pair(client)

    resp = client.post(
        f"/exercises/{ex_id}/share-with-mentor",
        json={"conv_id": "pair-1"},
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 204
    pending = _run(client.app.state.shared_exercise_repo.list_pending_for_user(_uid(client, "regular")))
    assert len(pending) == 1
    assert pending[0].exercise_id == ex_id
    assert pending[0].conv_id == "pair-1"


def test_share_with_mentor_kicks_off_summarization(client: TestClient, monkeypatch):
    """Sharing is the moment a summary starts to matter.

    Nothing else forces one: the pipeline fires when a session ends or the
    backstop sweep reaches it, so a student who shared and opened the review
    straight away could meet a mentor with nothing to ground itself in."""
    calls: list[str] = []

    async def _fake_pipeline(conv_id, user_id, summarizer):
        calls.append(conv_id)

    monkeypatch.setattr(
        client.app.state.chat_service, "maybe_run_pipeline", _fake_pipeline
    )

    user = _user_token(client)
    ex_id = _create_pair(client)
    resp = client.post(
        f"/exercises/{ex_id}/share-with-mentor",
        json={"conv_id": "pair-1"},
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 204
    assert calls == ["pair-1"]


def test_share_with_mentor_without_a_conv_id_summarizes_nothing(client: TestClient, monkeypatch):
    """A share from the library names no session, so there is nothing to run."""
    calls: list[str] = []

    async def _fake_pipeline(conv_id, user_id, summarizer):
        calls.append(conv_id)

    monkeypatch.setattr(
        client.app.state.chat_service, "maybe_run_pipeline", _fake_pipeline
    )

    user = _user_token(client)
    ex_id = _create_pair(client)
    resp = client.post(
        f"/exercises/{ex_id}/share-with-mentor",
        json={},
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 204
    assert calls == []


def test_share_with_mentor_rejects_unknown_topic_uid(client: TestClient):
    user = _user_token(client)
    ex_id = _create_ta(client)

    resp = client.post(
        f"/exercises/{ex_id}/share-with-mentor",
        json={"topic_uid": "missing-topic"},
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 422


def test_share_with_mentor_rejects_other_users_custom_exercise(client: TestClient):
    _user_token(client, username="alice")
    bob = _user_token(client, username="bob")
    ex = _run(
        client.app.state.exercise_repo.create_user_exercise(
            kind="pair_coding",
            title="Alice custom",
            created_by_user_id=_uid(client, "alice"),
            target_user_id=_uid(client, "alice"),
        )
    )

    resp = client.post(
        f"/exercises/{ex.id}/share-with-mentor",
        json={},
        headers={"Authorization": f"Bearer {bob}"},
    )

    assert resp.status_code == 404


def test_pending_shares_returns_only_unconsumed_for_calling_user(client: TestClient):
    alice = _user_token(client, username="alice")
    _user_token(client, username="bob")
    ex_id = _create_pair(client)
    repo = client.app.state.shared_exercise_repo
    _run(repo.record_share(user_id=_uid(client, "alice"), exercise_id=ex_id, topic_uid=None, conv_id=None))
    bob_share = _run(
        repo.record_share(user_id=_uid(client, "bob"), exercise_id=ex_id, topic_uid=None, conv_id=None)
    )
    _run(repo.consume_pending_for_user(_uid(client, "bob"), "mentor-standalone-bob"))

    resp = client.get(
        "/mentor/pending-shares",
        headers={"Authorization": f"Bearer {alice}"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 1
    assert data["items"][0]["exercise_id"] == ex_id
    assert _run(repo.get(bob_share.id)).consumed_at is not None


def test_start_review_marker_omits_optional_topic_and_related_lines(client: TestClient):
    user = _user_token(client)
    ex_id = _create_pair(client)
    share = _run(
        client.app.state.shared_exercise_repo.record_share(
            user_id=_uid(client, "regular"), exercise_id=ex_id, topic_uid=None, conv_id=None
        )
    )

    resp = client.post(
        "/mentor/start-review",
        json={"id": share.id},
        headers={"Authorization": f"Bearer {user}"},
    )

    messages = _run(client.app.state.conv_repo.list_messages(resp.json()["conv_id"]))
    assert "Topic:" not in messages[0].content
    assert "Related conversation:" not in messages[0].content


def _save_summary(client: TestClient, conv_id: str, user_id: str, text: str) -> None:
    async def _do() -> None:
        # A session row must exist first (session_summaries.conv_id FK).
        await client.app.state.conv_repo.ensure_session(
            conv_id, kind="pair_coder", user_id=user_id
        )
        await client.app.state.profile_repo.save_session_summary(
            conv_id=conv_id,
            user_id=user_id,
            persona_name="pair_coder",
            session_id=conv_id,
            summary_text=text,
        )

    _run(_do())


def test_pending_shares_reports_summary_availability(client: TestClient):
    user = _user_token(client)
    uid = _uid(client, "regular")
    with_summary = _create_pair(client, title="Has Summary")
    without_summary = _create_pair(client, title="No Summary")
    repo = client.app.state.shared_exercise_repo
    _run(repo.record_share(user_id=uid, exercise_id=with_summary, topic_uid=None, conv_id="pair-sum"))
    _run(repo.record_share(user_id=uid, exercise_id=without_summary, topic_uid=None, conv_id="pair-none"))
    _save_summary(client, "pair-sum", uid, "You did well on lists.")

    resp = client.get("/mentor/pending-shares", headers={"Authorization": f"Bearer {user}"})

    assert resp.status_code == 200
    by_ex = {item["exercise_id"]: item for item in resp.json()["items"]}
    assert by_ex[with_summary]["has_summary"] is True
    assert by_ex[without_summary]["has_summary"] is False


def test_start_review_creates_scoped_session_and_consumes_only_that_share(client: TestClient):
    user = _user_token(client)
    uid = _uid(client, "regular")
    ex_a = _create_pair(client, title="Original Pair")
    ex_b = _create_pair(client, title="Second Pair")
    _run(
        client.app.state.user_exercise_state_repo.set_student_state(
            uid, ex_a, display_title="Renamed Pair"
        )
    )
    repo = client.app.state.shared_exercise_repo
    share_a = _run(repo.record_share(user_id=uid, exercise_id=ex_a, topic_uid=None, conv_id="pair-1"))
    _run(repo.record_share(user_id=uid, exercise_id=ex_b, topic_uid=None, conv_id="pair-2"))

    resp = client.post(
        "/mentor/start-review",
        json={"id": share_a.id},
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 200
    conv_id = resp.json()["conv_id"]
    session = _run(client.app.state.conv_repo.get_session(conv_id))
    assert session.kind == "mentor_standalone"
    assert session.user_id == uid
    conversations = _run(client.app.state.conv_repo.list_conversations("mentor_standalone", uid))
    assert conversations[0].title == "Reviewing Renamed Pair"
    messages = _run(client.app.state.conv_repo.list_messages(conv_id))
    assert len(messages) == 1
    assert messages[0].hidden is True
    assert "[SHARED EXERCISE]" in messages[0].content
    assert "Related conversation: pair-1" in messages[0].content
    # Only share_a consumed; the second share stays in the queue.
    remaining = _run(repo.list_pending_for_user(uid))
    assert [row.exercise_id for row in remaining] == [ex_b]


def test_start_review_foreign_share_returns_403(client: TestClient):
    _user_token(client, username="alice")
    bob = _user_token(client, username="bob")
    ex_id = _create_pair(client)
    repo = client.app.state.shared_exercise_repo
    alice_share = _run(
        repo.record_share(user_id=_uid(client, "alice"), exercise_id=ex_id, topic_uid=None, conv_id=None)
    )

    resp = client.post(
        "/mentor/start-review",
        json={"id": alice_share.id},
        headers={"Authorization": f"Bearer {bob}"},
    )

    assert resp.status_code == 403
    assert _run(repo.get(alice_share.id)).consumed_at is None


def test_start_review_unknown_share_returns_404(client: TestClient):
    user = _user_token(client)
    resp = client.post(
        "/mentor/start-review",
        json={"id": 987654},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404


def test_start_review_already_consumed_returns_409(client: TestClient):
    user = _user_token(client)
    uid = _uid(client, "regular")
    ex_id = _create_pair(client)
    repo = client.app.state.shared_exercise_repo
    share = _run(repo.record_share(user_id=uid, exercise_id=ex_id, topic_uid=None, conv_id=None))
    _run(repo.consume_share(share.id, uid, "mentor-standalone-old"))

    resp = client.post(
        "/mentor/start-review",
        json={"id": share.id},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 409


def test_share_summary_returns_text_for_owner(client: TestClient):
    user = _user_token(client)
    uid = _uid(client, "regular")
    ex_id = _create_pair(client)
    share = _run(
        client.app.state.shared_exercise_repo.record_share(
            user_id=uid, exercise_id=ex_id, topic_uid=None, conv_id="pair-sum"
        )
    )
    _save_summary(client, "pair-sum", uid, "Solid grasp of tuples.")

    resp = client.get(
        f"/mentor/shares/{share.id}/summary",
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 200
    assert resp.json()["summary"] == "Solid grasp of tuples."


def test_share_summary_rejects_foreign_share_403(client: TestClient):
    _user_token(client, username="alice")
    bob = _user_token(client, username="bob")
    ex_id = _create_pair(client)
    alice_share = _run(
        client.app.state.shared_exercise_repo.record_share(
            user_id=_uid(client, "alice"), exercise_id=ex_id, topic_uid=None, conv_id=None
        )
    )

    resp = client.get(
        f"/mentor/shares/{alice_share.id}/summary",
        headers={"Authorization": f"Bearer {bob}"},
    )

    assert resp.status_code == 403
