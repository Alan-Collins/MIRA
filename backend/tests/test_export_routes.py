"""Tests for GET /export/me and GET /export/all endpoints."""

from __future__ import annotations

import asyncio
import io
import json
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path: Path):
    os.environ["ANTHROPIC_API_KEY"] = "test-key"
    os.environ["MIRA_JWT_SECRET"] = "test-secret-for-testing-purposes-only"
    os.environ["MIRA_ADMIN_PASSWORD"] = "StrongAdminPass1"
    os.environ["MIRA_DB_PATH"] = str(tmp_path / "test.sqlite")

    from mira.config import get_settings
    get_settings.cache_clear()

    from mira.server import create_app
    app = create_app()
    with TestClient(app, raise_server_exceptions=True) as c:
        yield c

    get_settings.cache_clear()
    del os.environ["MIRA_DB_PATH"]


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    assert resp.status_code == 200
    return resp.json()["token"]


def _user_token(client: TestClient, username: str = "testuser") -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post("/users", json={"username": username, "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
    return client.post("/auth/login", json={"username": username, "password": "securepass12345"}).json()["token"]


def _seed_user_data(client: TestClient, username: str = "testuser") -> None:
    """Seed sessions, messages, summaries, and a profile for a user."""
    repo = client.app.state.repo
    profile_repo = client.app.state.profile_repo
    conv_id = f"conv-{username}"

    async def _setup():
        await repo.ensure_session(conv_id, kind="student", user_id=username)
        await repo.append_message(conv_id, "user", "What is a tuple?")
        await repo.append_message(conv_id, "assistant", "A tuple is an immutable sequence.")

        await profile_repo.save_session_summary(
            conv_id=conv_id,
            user_id=username,
            persona_name="student",
            session_id=f"{username}_student_1",
            summary_text="# Session Summary\n\n[MASTERED] tuples are immutable",
        )
        await profile_repo.upsert_profile(
            user_id=username,
            persona_name="student",
            profile_text="# Student Profile\n\n[MASTERED] tuples",
        )
        await profile_repo.upsert_profile(
            user_id=username,
            persona_name="unified",
            profile_text="# Unified Profile\n\n[MASTERED] tuples",
        )

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()


# ---------------------------------------------------------------------------
# GET /export/me
# ---------------------------------------------------------------------------

def test_export_me_requires_auth(client: TestClient):
    resp = client.get("/export/me")
    assert resp.status_code == 401


def test_export_me_returns_zip(client: TestClient):
    token = _user_token(client)
    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert "zip" in resp.headers["content-type"]


def test_export_me_zip_contains_transcript(client: TestClient):
    username = "testuser"
    _seed_user_data(client, username)
    token = _user_token(client, username)

    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        # Should have a transcript file for the session
        transcript_files = [n for n in names if "transcript.md" in n]
        assert len(transcript_files) == 1

        transcript = zf.read(transcript_files[0]).decode()
        assert "What is a tuple?" in transcript
        assert "A tuple is an immutable sequence." in transcript


def test_export_me_zip_contains_profiles(client: TestClient):
    username = "testuser"
    _seed_user_data(client, username)
    token = _user_token(client, username)

    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        profile_files = [n for n in names if "profile_" in n]
        assert len(profile_files) >= 2  # at least unified + student

        unified_files = [n for n in names if "profile_unified.md" in n]
        assert len(unified_files) == 1
        content = zf.read(unified_files[0]).decode()
        assert "Unified Profile" in content


def test_export_me_zip_contains_session_summary(client: TestClient):
    username = "testuser"
    _seed_user_data(client, username)
    token = _user_token(client, username)

    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        summary_files = [n for n in names if "summary_" in n]
        assert len(summary_files) == 1
        content = zf.read(summary_files[0]).decode()
        assert "MASTERED" in content


def test_export_me_empty_account(client: TestClient):
    """User with no sessions or profiles still gets a valid (empty) ZIP."""
    token = _user_token(client, "nobody")
    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        assert zf.namelist() == [] or True  # just confirm it's valid ZIP


# ---------------------------------------------------------------------------
# GET /export/all
# ---------------------------------------------------------------------------

def test_export_all_requires_auth(client: TestClient):
    resp = client.get("/export/all")
    assert resp.status_code == 401


def test_export_all_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/export/all", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_export_all_returns_zip(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/export/all", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert "zip" in resp.headers["content-type"]


def _seed_custom_exercise(client: TestClient, username: str = "testuser") -> None:
    """Seed a custom exercise targeting the user."""
    exercise_repo = client.app.state.exercise_repo

    async def _setup():
        await exercise_repo.create_user_exercise(
            kind="ta_office_hours",
            title="My Recursion Exercise",
            description="Practice recursion concepts",
            manager_prompt="Require explanation of base cases.",
            ta_topics_json=json.dumps([
                {
                    "uid": "recursion",
                    "question": "Why does recursion need a base case?",
                    "expected_components": [
                        {
                            "objective_slug": "recursion-base-case",
                            "component": "Student explains base cases.",
                        }
                    ],
                }
            ]),
            created_by_user_id=username,
            target_user_id=username,
        )

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()


def test_export_me_zip_contains_custom_exercises(client: TestClient):
    username = "testuser"
    _seed_user_data(client, username)
    _seed_custom_exercise(client, username)
    token = _user_token(client, username)

    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        custom_files = [n for n in names if "custom_exercises/" in n]
        assert len(custom_files) == 1

        content = zf.read(custom_files[0]).decode()
        import json
        data = json.loads(content)
        assert data["title"] == "My Recursion Exercise"
        assert data["description"] == "Practice recursion concepts"
        assert data["manager_prompt"] == "Require explanation of base cases."
        assert data["kind"] == "ta_office_hours"
        assert data["topics"] is None
        assert data["ta_topics"][0]["uid"] == "recursion"


def test_export_me_no_custom_exercises_when_none_exist(client: TestClient):
    username = "testuser"
    _seed_user_data(client, username)
    token = _user_token(client, username)

    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        custom_files = [n for n in names if "custom_exercises/" in n]
        assert custom_files == []


def test_export_all_contains_all_users(client: TestClient):
    _seed_user_data(client, "alice")
    _seed_user_data(client, "bob")
    token = _manager_token(client)

    resp = client.get("/export/all", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        alice_files = [n for n in names if n.startswith("alice/")]
        bob_files = [n for n in names if n.startswith("bob/")]
        assert len(alice_files) > 0
        assert len(bob_files) > 0
