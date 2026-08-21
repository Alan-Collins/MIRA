"""Student transcript markdown export."""

from __future__ import annotations

import asyncio
import json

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


def _create_course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "transcript-course", "title": "Transcript Course"},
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


def _ta_topic(uid: str, question: str) -> dict:
    return {
        "uid": uid,
        "question": question,
        "objective_references": [
            {"objective_slug": "lists-objective", "criterion_uids": []}
        ],
        "expected_answers": ["x"],
    }


def test_pair_transcript_renders_visible_messages_and_code_without_terminal_output(
    client: TestClient,
):
    mgr = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "Pair Drill", "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)

    repo = client.app.state.repo

    async def seed() -> None:
        await repo.ensure_session("pair-transcript-1", "pair_coder", user_id=(await client.app.state.user_repo.get_by_username("regular")).id)
        await repo.set_session_exercise("pair-transcript-1", ex_id)
        await repo.append_message(
            "pair-transcript-1",
            "user",
            "[TERMINAL OUTPUT]\n```\nsecret terminal output\n```\n\n"
            "[CODE CHANGE]\nI tried this version.\n\n```python\nprint('student')\n```",
        )
        await repo.append_message(
            "pair-transcript-1",
            "assistant",
            json.dumps(
                {
                    "response_message": "Nice start.",
                    "code": {"language": "python", "content": "print('assistant')"},
                }
            ),
        )
        await repo.append_message("pair-transcript-1", "tool", "private tool output")
        await repo.append_message("pair-transcript-1", "assistant", "hidden note", hidden=True)

    asyncio.run(seed())

    resp = client.get(
        f"/exercises/{ex_id}/student-transcript.md",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    text = resp.text
    assert "# Pair Drill" in text
    assert "### Student" in text
    assert "I tried this version." in text
    assert "```python\nprint('student')\n```" in text
    assert "### Pair Coder" in text
    assert "Nice start." in text
    assert "```python\nprint('assistant')\n```" in text
    assert "secret terminal output" not in text
    assert "private tool output" not in text
    assert "hidden note" not in text


def test_ta_transcript_groups_sessions_by_topic(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "ta_office_hours",
            "title": "Office Hours",
            "course_run_id": refs["course"]["id"],
            "module_id": refs["module"]["id"],
            "status": "available",
            "ta_topics": [
                _ta_topic("arrays", "How do arrays work?"),
                _ta_topic("loops", "How do loops work?"),
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)
    repo = client.app.state.repo

    async def seed() -> None:
        await repo.ensure_session("office-topic-a", "student", user_id=(await client.app.state.user_repo.get_by_username("regular")).id)
        await repo.set_session_exercise("office-topic-a", ex_id)
        await repo.set_session_topic("office-topic-a", "arrays")
        await repo.append_message("office-topic-a", "user", "Question about arrays.")
        await repo.append_message("office-topic-a", "assistant", '{"response_message": "Array answer."}')
        await repo.ensure_session("office-topic-b", "student", user_id=(await client.app.state.user_repo.get_by_username("regular")).id)
        await repo.set_session_exercise("office-topic-b", ex_id)
        await repo.set_session_topic("office-topic-b", "loops")
        await repo.append_message("office-topic-b", "user", "Question about loops.")
        await repo.append_message("office-topic-b", "assistant", '{"response_message": "Loop answer."}')

    asyncio.run(seed())

    resp = client.get(
        f"/exercises/{ex_id}/student-transcript.md",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    text = resp.text
    assert "## How do arrays work?" in text
    assert "Question about arrays." in text
    assert "Array answer." in text
    assert "## How do loops work?" in text
    assert "Question about loops." in text
    assert "Loop answer." in text


def test_transcript_returns_empty_markdown_when_no_session_exists(client: TestClient):
    mgr = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding", "title": "Empty Drill", "status": "available",
            # A student-reachable exercise must carry a course run and objective.
            **publishable_scope(client, mgr),
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    user = _user_token(client)

    resp = client.get(
        f"/exercises/{ex_id}/student-transcript.md",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    assert "# Empty Drill" in resp.text
    assert "_No transcript available._" in resp.text
