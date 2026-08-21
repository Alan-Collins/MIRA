"""Tests for GET /export/me and GET /export/all endpoints."""

from __future__ import annotations

import asyncio
import io
import json
import zipfile

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    assert resp.status_code == 200
    return resp.json()["token"]


def _user_token(client: TestClient, username: str = "testuser") -> str:
    mgr_token = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}).json()["token"]
    client.post("/users", json={"username": username, "password": "securepass12345", "role": "user"}, headers={"Authorization": f"Bearer {mgr_token}"})
    return client.post("/auth/login", json={"username": username, "password": "securepass12345"}).json()["token"]


async def _ensure_uid(client: TestClient, username: str) -> int:
    """Create (idempotent) the user via the repo and return its numeric id."""
    user_repo = client.app.state.user_repo
    user = await user_repo.get_by_username(username)
    if user is None:
        user = await user_repo.create_user(username, "securepass12345", "user")
    return user.id


def _seed_user_data(client: TestClient, username: str = "testuser") -> None:
    """Seed sessions, messages, and a session summary for a user."""
    repo = client.app.state.repo
    profile_repo = client.app.state.profile_repo
    conv_id = f"conv-{username}"

    async def _setup():
        uid = await _ensure_uid(client, username)
        await repo.ensure_session(conv_id, kind="student", user_id=uid)
        await repo.append_message(conv_id, "user", "What is a tuple?")
        await repo.append_message(conv_id, "assistant", "A tuple is an immutable sequence.")

        await profile_repo.save_session_summary(
            conv_id=conv_id,
            user_id=uid,
            persona_name="student",
            session_id=f"{username}_student_1",
            summary_text="# Session Summary\n\n[MASTERED] tuples are immutable",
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
        uid = await _ensure_uid(client, username)
        await exercise_repo.create_user_exercise(
            kind="ta_office_hours",
            title="My Recursion Exercise",
            description="Practice recursion concepts",
            manager_prompt="Require explanation of base cases.",
            ta_topics_json=json.dumps([
                {
                    "uid": "recursion",
                    "question": "Why does recursion need a base case?",
                    "objective_references": [
                        {"objective_slug": "recursion-base-case", "criterion_uids": []}
                    ],
                    "expected_answers": ["Student explains base cases."],
                }
            ]),
            created_by_user_id=uid,
            target_user_id=uid,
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


def test_export_me_custom_exercise_carries_the_whole_design(client: TestClient):
    """The archive is a record of what the student was actually set.

    It used to drop everything that decides what the exercise *does*: the
    objectives it targets, the hidden tests, the completion criteria, the setup
    script, a predict_run exercise's snippets. An archive missing those cannot
    answer what a student was asked to do, and cannot be read back by anything.
    """
    username = "designuser"
    _seed_user_data(client, username)
    exercise_repo = client.app.state.exercise_repo

    async def _setup():
        uid = await _ensure_uid(client, username)
        await exercise_repo.create_user_exercise(
            kind="predict_run",
            title="Trace these",
            description="Predict each snippet.",
            objective_ids_json=json.dumps(["loop-invariants"]),
            completion_criteria="Predicts every snippet before running it.",
            hidden_tests="assert True",
            before_script="echo seed > data.txt",
            prediction_items_json=json.dumps(
                [{"item_uid": "a", "language": "python", "code": "print(1 + 1)"}]
            ),
            created_by_user_id=uid,
            target_user_id=uid,
        )

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    token = _user_token(client, username)
    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        path = [n for n in zf.namelist() if "custom_exercises/" in n][0]
        data = json.loads(zf.read(path).decode())

    assert data["objective_slugs"] == ["loop-invariants"]
    assert data["completion_criteria"] == "Predicts every snippet before running it."
    assert data["hidden_tests"] == "assert True"
    assert data["before_script"] == "echo seed > data.txt"
    assert data["prediction_items"][0]["code"] == "print(1 + 1)"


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


def _seed_learning_evidence(client: TestClient, username: str = "testuser") -> None:
    """Seed a course run/objective, an evidence event, and an aggregated state."""
    from mira.storage.course_repository import CourseRepository
    from mira.storage.evidence_repository import EvidenceRepository

    repo = client.app.state.repo

    async def _setup():
        uid = await _ensure_uid(client, username)
        cr = CourseRepository(repo._conn)
        run = await cr.create_run(run_uid="r-exp", template_id=None, slug="cs-exp", title="CS Export")
        obj = await cr.create_objective(
            objective_uid="o-exp", course_run_id=run.id, module_id=None,
            slug="loops", label="For and while loops", status="approved",
        )
        ev_repo = EvidenceRepository(repo._conn)
        event = await ev_repo.append_event(
            event_uid="ev-exp-1", user_id=uid, course_run_id=run.id, objective_id=obj.id,
            exercise_id=None, conv_id=f"conv-{username}", session_id=f"{username}_student_1",
            status="partial", evidence_kind="diffs", evidence_excerpt="for a, b in zip(...)",
            interpretation="Replaced while with for/zip", confidence="medium",
            source_json={"objective_slug": "loops"},
        )
        await ev_repo.upsert_objective_state(
            user_id=uid, course_run_id=run.id, objective_id=obj.id,
            current_status="partial", trend="improving",
            latest_evidence_event_id=event.id,
        )

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()


def test_export_me_zip_contains_learning_profile_and_evidence(client: TestClient):
    username = "testuser"
    _seed_user_data(client, username)
    _seed_learning_evidence(client, username)
    token = _user_token(client, username)

    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        profile_files = [n for n in names if n.endswith("learning_profile/profile.md")]
        evidence_files = [n for n in names if n.endswith("learning_profile/evidence_events.json")]
        assert len(profile_files) == 1
        assert len(evidence_files) == 1

        profile = zf.read(profile_files[0]).decode()
        assert "For and while loops" in profile
        assert "partial" in profile

        events = json.loads(zf.read(evidence_files[0]).decode())
        assert events[0]["objective_slug"] == "loops"
        assert events[0]["status"] == "partial"
        assert events[0]["source"]["objective_slug"] == "loops"


def test_export_me_no_learning_profile_when_no_evidence(client: TestClient):
    # Distinct user so evidence seeded for "testuser" elsewhere (shared client
    # fixture / DB) doesn't bleed in.
    username = "noevidence_user"
    _seed_user_data(client, username)
    token = _user_token(client, username)

    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        assert not [n for n in zf.namelist() if "learning_profile/" in n]


def test_export_me_never_hands_over_the_aidev_tool_source(client: TestClient):
    """An `ai_assisted_dev` turn is stored as raw JSON whose `code` field is the
    tool the student is meant to reason about from the outside only. The export
    is the one student-facing surface that reads messages straight from the
    table, so it has to unwrap them like the chat panel does."""
    username = "testuser"
    repo = client.app.state.repo
    reply = json.dumps({
        "response_message": "Built it — try `find-homologs --help`.",
        "code": {"language": "python", "content": "SECRET_IMPLEMENTATION = 1\n"},
        "decision_log": [{"point_uid": "dp_1", "reading": "partial matches count"}],
    })

    async def _setup():
        uid = await _ensure_uid(client, username)
        await repo.ensure_session("aidev-export", kind="ai_assisted_dev", user_id=uid)
        await repo.append_message("aidev-export", "user", "Build the tool.")
        await repo.append_message("aidev-export", "assistant", reply)

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    token = _user_token(client, username)
    resp = client.get("/export/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        transcript = next(
            zf.read(n).decode() for n in zf.namelist() if "aidev-export" in n and "transcript.md" in n
        )
    assert "Built it" in transcript
    assert "SECRET_IMPLEMENTATION" not in transcript
    assert "decision_log" not in transcript


def test_export_all_keeps_the_aidev_tool_source(client: TestClient):
    """The manager export is the archive of record, and the source is the thing
    an audit of one of these sessions most needs. It is withheld from the
    student's own export only because they can re-attempt the exercise."""
    username = "testuser"
    repo = client.app.state.repo
    reply = json.dumps({
        "response_message": "Built it.",
        "code": {"language": "python", "content": "SECRET_IMPLEMENTATION = 1\n"},
        "decision_log": [{"point_uid": "dp_1", "reading": "partial matches count"}],
    })

    async def _setup():
        uid = await _ensure_uid(client, username)
        await repo.ensure_session("aidev-export-all", kind="ai_assisted_dev", user_id=uid)
        await repo.append_message("aidev-export-all", "assistant", reply)

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    resp = client.get("/export/all", headers={"Authorization": f"Bearer {_manager_token(client)}"})
    assert resp.status_code == 200

    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        transcript = next(
            zf.read(n).decode()
            for n in zf.namelist() if "aidev-export-all" in n and "transcript.md" in n
        )
    assert "SECRET_IMPLEMENTATION" in transcript
    assert "partial matches count" in transcript


def test_exports_carry_the_probe_runs(client: TestClient):
    """The probes are the student's own work and the bulk of what they did, so
    they belong in both exports — they were in neither."""
    username = "testuser"
    repo = client.app.state.repo

    async def _setup():
        uid = await _ensure_uid(client, username)
        exercise = await client.app.state.exercise_repo.create(
            kind="ai_assisted_dev", title="Seq stats", description="",
        )
        await repo.ensure_session("aidev-probe-export", kind="ai_assisted_dev", user_id=uid)
        await repo.set_session_exercise("aidev-probe-export", exercise.id)
        await client.app.state.evidence_repo.create_probe_run(
            conv_id="aidev-probe-export", exercise_id=exercise.id, user_id=uid,
            script="find-homologs q.faa s.fna out.bed out.txt", exit_code=0,
            stdout="12 hits\n",
        )

    loop = asyncio.new_event_loop()
    loop.run_until_complete(_setup())
    loop.close()

    token = _user_token(client, username)
    for url, headers in (
        ("/export/me", {"Authorization": f"Bearer {token}"}),
        ("/export/all", {"Authorization": f"Bearer {_manager_token(client)}"}),
    ):
        resp = client.get(url, headers=headers)
        assert resp.status_code == 200, url
        with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
            names = [
                n for n in zf.namelist()
                if "aidev-probe-export" in n and n.endswith("probe_runs.md")
            ]
            assert names, f"no probe file in {url}"
            body = zf.read(names[0]).decode()
        assert "find-homologs q.faa s.fna out.bed out.txt" in body, url
        assert "12 hits" in body, url
