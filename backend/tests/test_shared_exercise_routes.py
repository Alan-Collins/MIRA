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


def test_start_shared_discussion_creates_mentor_session_and_hidden_markers(client: TestClient):
    user = _user_token(client)
    ex_id = _create_pair(client, title="Original Pair")
    _run(
        client.app.state.user_exercise_state_repo.set_student_state(
            _uid(client, "regular"), ex_id, display_title="Renamed Pair"
        )
    )
    repo = client.app.state.shared_exercise_repo
    _run(repo.record_share(user_id=_uid(client, "regular"), exercise_id=ex_id, topic_uid=None, conv_id="pair-1"))

    resp = client.post(
        "/mentor/start-shared-discussion",
        headers={"Authorization": f"Bearer {user}"},
    )

    assert resp.status_code == 200
    conv_id = resp.json()["conv_id"]
    session = _run(client.app.state.conv_repo.get_session(conv_id))
    assert session.kind == "mentor_standalone"
    assert session.user_id == _uid(client, "regular")
    conversations = _run(client.app.state.conv_repo.list_conversations("mentor_standalone", _uid(client, "regular")))
    assert conversations[0].title == "Discussing Renamed Pair"
    messages = _run(client.app.state.conv_repo.list_messages(conv_id))
    assert len(messages) == 1
    assert messages[0].hidden is True
    assert "[SHARED EXERCISE]" in messages[0].content
    assert "Related conversation: pair-1" in messages[0].content
    assert _run(repo.list_pending_for_user(_uid(client, "regular"))) == []


def test_shared_marker_omits_optional_topic_and_related_lines(client: TestClient):
    user = _user_token(client)
    ex_id = _create_pair(client)
    _run(
        client.app.state.shared_exercise_repo.record_share(
            user_id=_uid(client, "regular"), exercise_id=ex_id, topic_uid=None, conv_id=None
        )
    )

    resp = client.post(
        "/mentor/start-shared-discussion",
        headers={"Authorization": f"Bearer {user}"},
    )

    messages = _run(client.app.state.conv_repo.list_messages(resp.json()["conv_id"]))
    assert "Topic:" not in messages[0].content
    assert "Related conversation:" not in messages[0].content


def test_start_shared_discussion_with_no_pending_shares_returns_409(client: TestClient):
    user = _user_token(client)
    resp = client.post(
        "/mentor/start-shared-discussion",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 409
