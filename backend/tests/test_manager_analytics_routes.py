"""Manager analytics endpoints."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient
from .conftest import app_uid
from mira.execution.types import RunResult
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.manager_analytics_repository import ManagerConcernEventInput, ManagerConcernFlagInput
from mira.storage.pipeline_audit_repository import PipelineAuditRepository


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []

    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        self.calls.append((script, language, args))
        return RunResult(stdout="ran\n", stderr="", exit_code=0)


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _user_token(client: TestClient) -> str:
    mgr_token = _manager_token(client)
    client.post(
        "/users",
        json={"username": "regular", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr_token}"},
    )
    return client.post(
        "/auth/login", json={"username": "regular", "password": "securepass12345"}
    ).json()["token"]


def test_extraction_debug_endpoint_returns_audit_and_events(client: TestClient) -> None:
    token = _manager_token(client)

    async def _setup() -> None:
        repo = client.app.state.repo
        await repo.ensure_session("pair-debug-1", kind="pair_coder", user_id=await app_uid(client, "alice"))
        await repo.append_message("pair-debug-1", "user", "I think tuples are mutable.")
        audit = await PipelineAuditRepository(repo._conn).create_log(
            audit_uid="aud-debug",
            pipeline_name="learning_evidence_extraction",
            status="succeeded",
            entity_type="session",
            entity_id="pair-debug-1",
            conv_id="pair-debug-1",
            user_id=await app_uid(client, "alice"),
            rendered_prompt="prompt text",
            input_json={"transcript": "HUMAN USER: I think tuples are mutable."},
            output_config_json={"format": {"type": "json_schema"}},
            raw_output='{"ok": true}',
            parsed_output_json={"ok": True},
        )
        await EvidenceRepository(repo._conn).append_event(
            event_uid="ev-debug",
            user_id=await app_uid(client, "alice"),
            course_run_id=None,
            objective_id=None,
            exercise_id=None,
            conv_id="pair-debug-1",
            session_id="alice_pair_1",
            status="misconception",
            evidence_kind="student_statement",
            evidence_excerpt="I think tuples are mutable.",
            interpretation="Student described tuples as mutable.",
            confidence="high",
            source_json={"audit_log_id": audit.id, "objective_slug": "tuple-mutability"},
        )
        await client.app.state.profile_repo.save_session_summary(
            conv_id="pair-debug-1",
            user_id=await app_uid(client, "alice"),
            persona_name="pair_coder",
            session_id="alice_pair_1",
            summary_text="# Learning Evidence Debug Summary",
        )

    asyncio.run(_setup())

    resp = client.get(
        "/manager/analytics/evidence/pair-debug-1/extraction-debug",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    payload = resp.json()
    assert payload["transcript"] == "HUMAN USER: I think tuples are mutable."
    assert payload["rendered_prompt"] == "prompt text"
    assert payload["parsed_output"] == {"ok": True}
    assert payload["evidence_events"][0]["event_uid"] == "ev-debug"
    assert payload["rendered_markdown_debug_summary"].startswith("# Learning Evidence")


def _seed_manager_analytics_fixture(client: TestClient) -> dict[str, int]:
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    exercise_repo = client.app.state.exercise_repo
    manager_repo = client.app.state.manager_analytics_repo

    async def _setup() -> dict[str, int]:
        alice = await user_repo.create_user("alice", "securepass12345", "user")
        bob = await user_repo.create_user("bob", "securepass12345", "user")

        loops = await exercise_repo.create(
            kind="python",
            title="Loops Drill",
            description="Practice loops.",
            topics="loops\niteration",
        )
        recursion = await exercise_repo.create(
            kind="python",
            title="Recursion Lab",
            description="Practice recursion.",
            topics="recursion\nbase cases",
        )

        await repo.ensure_session("student-complete-1", kind="student", user_id=str(alice.id))
        await repo.set_session_exercise("student-complete-1", loops.id)
        await repo.append_message("student-complete-1", "user", "I finished it but loops still confuse me.")
        await repo.append_message(
            "student-complete-1",
            "assistant",
            (
                '{"response_message":"You reached the expected output.",'
                '"code":{"language":"python","content":"print(\\"ran\\")","args":"--demo"}}'
            ),
        )

        await repo.ensure_session("student-abandon-1", kind="student", user_id=str(bob.id))
        await repo.set_session_exercise("student-abandon-1", recursion.id)
        await repo.append_message("student-abandon-1", "user", "I am giving up on recursion.")

        await repo.ensure_session("student-insufficient-1", kind="student", user_id=str(alice.id))
        await repo.set_session_exercise("student-insufficient-1", recursion.id)
        await repo.append_message("student-insufficient-1", "user", "We only started.")

        await repo.ensure_session("mentor-repeat-1", kind="mentor_standalone", user_id=str(alice.id))
        await repo.append_message("mentor-repeat-1", "user", "Can we review loops again?")

        await repo.ensure_session("mentor-repeat-2", kind="mentor_standalone", user_id=str(alice.id))
        await repo.append_message("mentor-repeat-2", "user", "I still need another loops review.")

        await repo.ensure_session("mentor-repeat-3", kind="mentor_standalone", user_id=str(alice.id))
        await repo.append_message("mentor-repeat-3", "user", "One more pass on loops please.")

        await manager_repo.upsert_session_insight(
            conv_id="student-complete-1",
            user_id=str(alice.id),
            session_kind="student",
            exercise_id=loops.id,
            summary_text="Completed the loops drill, but the student still sounded unsure about loop tracing.",
            exercise_outcome={
                "status": "completed",
                "rationale": "The student reached the expected result.",
            },
            effectiveness={
                "rating": "mixed",
                "rationale": "The exercise ended in completion, but confusion remained.",
            },
            difficulty_topics=[
                {
                    "topic": "loops",
                    "evidence_excerpt": "loops still confuse me",
                }
            ],
            concerns=[
                {
                    "category": "self_doubt",
                    "severity": "medium",
                    "description": "The student completed the work but still doubted their understanding.",
                    "evidence_excerpt": "loops still confuse me",
                }
            ],
            engagement_signals={"level": "mixed", "rationale": "Completed with hesitation."},
        )
        await manager_repo.replace_concern_flags(
            "student-complete-1",
            [],
        )

        await manager_repo.upsert_session_insight(
            conv_id="student-abandon-1",
            user_id=str(bob.id),
            session_kind="student",
            exercise_id=recursion.id,
            summary_text="The student abandoned the recursion exercise after repeated confusion.",
            exercise_outcome={
                "status": "abandoned",
                "rationale": "The student explicitly stopped working on the exercise.",
            },
            effectiveness={
                "rating": "ineffective",
                "rationale": "The exercise did not move the student forward.",
            },
            difficulty_topics=[
                {
                    "topic": "recursion",
                    "evidence_excerpt": "I am giving up on recursion.",
                }
            ],
            concerns=[
                {
                    "category": "stress",
                    "severity": "high",
                    "description": "The student sounded overwhelmed by recursion.",
                    "evidence_excerpt": "I am giving up on recursion.",
                }
            ],
            engagement_signals={"level": "low", "rationale": "The student disengaged."},
        )
        await manager_repo.replace_concern_flags(
            "student-abandon-1",
            [
                ManagerConcernFlagInput(
                    user_id=str(bob.id),
                    conv_id="student-abandon-1",
                    exercise_id=recursion.id,
                    category="stress",
                    severity="high",
                    description="The student sounded overwhelmed by recursion.",
                    evidence_excerpt="I am giving up on recursion.",
                )
            ],
        )
        await manager_repo.apply_concern_events(
            user_id=str(bob.id),
            conv_id="student-abandon-1",
            exercise_id=recursion.id,
            events=[
                ManagerConcernEventInput(
                    event_type="opened",
                    category="stress",
                    severity="high",
                    description="The student sounded overwhelmed by recursion.",
                    evidence_excerpt="I am giving up on recursion.",
                    topic="recursion",
                )
            ],
        )

        await manager_repo.upsert_session_insight(
            conv_id="student-insufficient-1",
            user_id=str(alice.id),
            session_kind="student",
            exercise_id=recursion.id,
            summary_text="There was not enough work completed to judge the recursion exercise yet.",
            exercise_outcome={
                "status": "insufficient_evidence",
                "rationale": "The session ended before enough work was attempted.",
            },
            effectiveness={
                "rating": "insufficient_evidence",
                "rationale": "Not enough interaction to evaluate effectiveness.",
            },
            difficulty_topics=[],
            concerns=[],
            engagement_signals={"level": "unknown", "rationale": "Too little evidence."},
        )
        await manager_repo.replace_concern_flags("student-insufficient-1", [])

        for conv_id, summary_text in [
            (
                "mentor-repeat-1",
                "The student returned to mentor support for loops review.",
            ),
            (
                "mentor-repeat-2",
                "The student needed another loops review session.",
            ),
            (
                "mentor-repeat-3",
                "The student requested one more loops walkthrough.",
            ),
        ]:
            await manager_repo.upsert_session_insight(
                conv_id=conv_id,
                user_id=str(alice.id),
                session_kind="mentor_standalone",
                exercise_id=None,
                summary_text=summary_text,
                exercise_outcome={
                    "status": "not_applicable",
                    "rationale": "Standalone mentor support session.",
                },
                effectiveness={
                    "rating": "mixed",
                    "rationale": "The student still needed repeated mentor help.",
                },
                difficulty_topics=[
                    {
                        "topic": "loops",
                        "evidence_excerpt": "review loops again",
                    }
                ],
                concerns=[],
                engagement_signals={"level": "high", "rationale": "The student kept asking for help."},
            )
            await manager_repo.replace_concern_flags(conv_id, [])

        return {
            "alice_id": alice.id,
            "bob_id": bob.id,
            "loops_id": loops.id,
            "recursion_id": recursion.id,
        }

    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_setup())
    finally:
        loop.close()


def test_overview_requires_auth(client: TestClient):
    resp = client.get("/manager/analytics/overview")
    assert resp.status_code == 401


def test_overview_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 403


def test_mastery_grid_requires_manager(client: TestClient):
    token = _user_token(client)
    resp = client.get(
        "/manager/analytics/mastery-grid", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 403


def test_mastery_grid_returns_modules_shape(client: TestClient):
    token = _manager_token(client)
    resp = client.get(
        "/manager/analytics/mastery-grid", headers={"Authorization": f"Bearer {token}"}
    )
    assert resp.status_code == 200
    assert resp.json() == {"modules": []}


def test_overview_returns_aggregate_signals_from_persisted_analytics(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    assert data["totals"]["session_count"] == 6
    assert data["totals"]["student_count"] == 2
    assert data["totals"]["exercise_count"] == 2
    assert data["totals"]["concern_count"] == 1

    loops_topic = next(item for item in data["most_missed_topics"] if item["topic"] == "loops")
    assert loops_topic["session_count"] == 4
    assert loops_topic["user_count"] == 1
    assert loops_topic["evidence_link"].startswith("mira://evidence?conv_id=student-complete-1")
    assert "tab=summary" in loops_topic["evidence_link"]

    repeat_user = data["high_repeat_mentor_users"][0]
    assert repeat_user["user_id"] == "alice"
    assert repeat_user["mentor_session_count"] == 3
    assert repeat_user["evidence_link"].startswith("mira://evidence?conv_id=mentor-repeat-3")

    abandonment = data["high_abandonment_exercises"][0]
    assert abandonment["exercise_id"] == ids["recursion_id"]
    assert abandonment["abandoned_count"] == 1
    assert abandonment["insufficient_evidence_count"] == 1

    confusion = data["completed_followed_by_persistent_confusion"][0]
    assert confusion["user_id"] == "alice"
    assert confusion["exercise_id"] == ids["loops_id"]
    assert confusion["topics"] == ["loops"]
    assert confusion["summary_link"] == (
        f"mira://evidence?conv_id=student-complete-1&user_id={ids['alice_id']}&tab=summary"
    )
    assert "profile_link" not in confusion


def test_review_concern_hides_from_inbox_and_404s_when_missing(client: TestClient):
    token = _manager_token(client)
    headers = {"Authorization": f"Bearer {token}"}
    _seed_manager_analytics_fixture(client)

    concern_id = client.get("/manager/analytics/concerns", headers=headers).json()["items"][0]["id"]

    # Review it -> disappears from the manager inbox.
    review = client.patch(f"/manager/analytics/concerns/{concern_id}/review", headers=headers)
    assert review.status_code == 200
    assert client.get("/manager/analytics/concerns", headers=headers).json()["items"] == []

    # Reviewing a non-existent concern 404s.
    assert client.patch("/manager/analytics/concerns/999999/review", headers=headers).status_code == 404


def test_review_concern_requires_manager(client: TestClient):
    user_token = _user_token(client)
    resp = client.patch(
        "/manager/analytics/concerns/1/review",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 403


def test_concerns_returns_flagged_items_with_evidence_links(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)

    resp = client.get("/manager/analytics/concerns", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()

    assert len(data["items"]) == 1
    item = data["items"][0]
    assert item["user_id"] == "bob"
    assert item["exercise_id"] == ids["recursion_id"]
    assert item["category"] == "stress"
    assert item["severity"] == "high"
    assert item["evidence_link"] == (
        f"mira://evidence?conv_id=student-abandon-1&user_id={ids['bob_id']}&tab=transcript"
    )


def test_exercise_detail_distinguishes_completed_abandoned_and_insufficient(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)

    resp = client.get(
        f"/manager/analytics/exercises/{ids['recursion_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["exercise_id"] == ids["recursion_id"]
    assert data["outcome_counts"]["completed"] == 0
    assert data["outcome_counts"]["abandoned"] == 1
    assert data["outcome_counts"]["insufficient_evidence"] == 1
    assert data["outcome_counts"]["in_progress"] == 0

    assert data["most_missed_topics"][0]["topic"] == "recursion"
    student_map = {item["user_id"]: item for item in data["students"]}
    assert student_map["bob"]["latest_status"] == "abandoned"
    assert student_map["bob"]["evidence_link"] == (
        f"mira://evidence?conv_id=student-abandon-1&user_id={ids['bob_id']}&tab=summary"
    )
    assert student_map["alice"]["latest_status"] == "insufficient_evidence"


def test_student_detail_uses_persisted_structured_analytics(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)

    resp = client.get(
        f"/manager/analytics/students/{ids['alice_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["user_id"] == "alice"
    username_resp = client.get(
        "/manager/analytics/students/alice",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert username_resp.status_code == 200
    assert username_resp.json()["user_id"] == data["user_id"]
    assert "profile_text" not in data
    assert data["high_repeat_mentor"] is True
    assert data["mentor_session_count"] == 3
    assert data["most_missed_topics"][0]["topic"] == "loops"
    assert data["completed_followed_by_persistent_confusion"][0]["exercise_id"] == ids["loops_id"]

    exercise_map = {item["exercise_id"]: item for item in data["exercises"]}
    assert exercise_map[ids["loops_id"]]["latest_status"] == "completed"
    assert exercise_map[ids["loops_id"]]["persistent_confusion"] is True
    assert exercise_map[ids["recursion_id"]]["latest_status"] == "insufficient_evidence"


def test_evidence_returns_transcript_and_summary_without_ws_access(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)

    resp = client.get(
        "/manager/analytics/evidence/student-complete-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["conv_id"] == "student-complete-1"
    assert data["user_id"] == "alice"
    assert data["session_kind"] == "student"
    assert data["summary_text"].startswith("Completed the loops drill")
    assert "profile_text" not in data
    assert [message["role"] for message in data["transcript_messages"]] == ["user", "assistant"]
    assert data["transcript_messages"][1]["content"] == "You reached the expected output."
    assert data["code_history"] == [
        {
            "language": "python",
            "content": 'print("ran")',
            "ts": data["code_history"][0]["ts"],
            "args": "--demo",
        }
    ]
    assert "loops still confuse me" in data["highlight_candidates"]
    assert data["exercise"] == {"id": ids["loops_id"], "title": "Loops Drill"}
    assert data["links"] == {
        "transcript": f"mira://evidence?conv_id=student-complete-1&user_id={ids['alice_id']}&tab=transcript",
        "summary": f"mira://evidence?conv_id=student-complete-1&user_id={ids['alice_id']}&tab=summary",
    }


def _seed_broken_code_evidence(client: TestClient) -> int:
    """Seed a resolved broken-code session: an opening coach message (no code yet)
    followed by a single student code-change. Returns the exercise id."""
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    exercise_repo = client.app.state.exercise_repo
    manager_repo = client.app.state.manager_analytics_repo

    async def _setup() -> int:
        carol = await user_repo.create_user("carol", "securepass12345", "user")
        exercise = await exercise_repo.create(
            kind="broken_code",
            title="Fix the Bug",
            description="Diagnose the buggy program.",
            topics="debugging",
            starter_code="def sum_to(n):\n    return sum(range(n))\n",
            starter_code_language="python",
        )
        await repo.ensure_session("broken-evidence-1", kind="broken_code", user_id=str(carol.id))
        await repo.set_session_exercise("broken-evidence-1", exercise.id)
        await repo.append_message("broken-evidence-1", "assistant", "Read the code first.")
        await repo.append_message(
            "broken-evidence-1",
            "user",
            "[CODE CHANGE]\nfixed it\n\n```python\ndef sum_to(n):\n    return sum(range(n + 1))\n```",
        )
        await manager_repo.upsert_session_insight(
            conv_id="broken-evidence-1",
            user_id=str(carol.id),
            session_kind="broken_code",
            exercise_id=exercise.id,
            summary_text="The student found and fixed the off-by-one bug.",
            exercise_outcome={"status": "completed", "rationale": "Bug fixed."},
            effectiveness={"rating": "effective", "rationale": "Student diagnosed it."},
            difficulty_topics=[],
            concerns=[],
            engagement_signals={"level": "high", "rationale": "Engaged."},
        )
        return exercise.id

    return asyncio.run(_setup())


def test_evidence_prepends_buggy_starter_for_broken_code(client: TestClient):
    token = _manager_token(client)
    _seed_broken_code_evidence(client)

    resp = client.get(
        "/manager/analytics/evidence/broken-evidence-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    contents = [snap["content"] for snap in data["code_history"]]
    # The buggy starter is snapshot 0; the student's fix follows it.
    assert contents == [
        "def sum_to(n):\n    return sum(range(n))\n",
        "def sum_to(n):\n    return sum(range(n + 1))\n",
    ]
    # The starter's ts matches the earliest (opening) message, so clicking the
    # pre-change message rewinds the read-only view to the buggy code.
    assert data["code_history"][0]["ts"] == data["transcript_messages"][0]["ts"]


def test_evidence_run_code_runs_prepended_starter_for_broken_code(client: TestClient):
    token = _manager_token(client)
    _seed_broken_code_evidence(client)
    runner = FakeRunner()
    client.app.state.manager_analytics_service._runner = runner

    resp = client.post(
        "/manager/analytics/evidence/broken-evidence-1/run-code",
        json={"snapshot_index": 0},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    # Snapshot 0 is the prepended buggy starter, so that is what runs.
    assert runner.calls == [("def sum_to(n):\n    return sum(range(n))\n", "python", "")]


def test_evidence_returns_learning_events_with_assistance_context(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)
    evidence_repo = client.app.state.evidence_repo

    async def _setup() -> None:
        await evidence_repo.append_event(
            event_uid="ev-parent",
            user_id=str(ids["alice_id"]),
            course_run_id=None,
            objective_id=None,
            exercise_id=ids["loops_id"],
            conv_id="student-complete-1",
            session_id="alice-session-1",
            status="partial",
            evidence_kind="student_explanation",
            evidence_excerpt="I used a loop to count the values.",
            interpretation="Parent transcript showed partial loop reasoning.",
            confidence="medium",
            source_json={},
        )
        await evidence_repo.append_event(
            event_uid="ev-popup",
            user_id=str(ids["alice_id"]),
            course_run_id=None,
            objective_id=None,
            exercise_id=ids["loops_id"],
            conv_id="student-complete-1",
            session_id="alice-session-1",
            status="mastered",
            evidence_kind="student_explanation",
            evidence_excerpt="The popup helped me trace the accumulator.",
            interpretation="Popup-assisted reasoning was captured for provenance.",
            confidence="high",
            source_json={"assistance_context": "mentor_popup"},
        )

    asyncio.run(_setup())

    resp = client.get(
        "/manager/analytics/evidence/student-complete-1",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    events = resp.json()["evidence_events"]
    assert [event["event_uid"] for event in events] == ["ev-parent", "ev-popup"]
    assert events[0]["assistance_context"] is None
    assert events[1]["assistance_context"] == "mentor_popup"


def test_exercise_effectiveness_includes_popup_session_count(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)
    repo = client.app.state.repo

    async def _setup() -> None:
        await repo.ensure_session(
            "mentor-popup-bob",
            kind="mentor",
            parent_conv_id="student-abandon-1",
            user_id=str(ids["bob_id"]),
        )

    asyncio.run(_setup())

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    rows = {item["exercise_id"]: item for item in resp.json()["exercise_effectiveness"]}
    assert rows[ids["recursion_id"]]["popup_session_count"] == 1

    detail = client.get(
        f"/manager/analytics/exercises/{ids['recursion_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert detail.status_code == 200
    assert detail.json()["popup_session_count"] == 1


def test_exercise_effectiveness_counts_distinct_popup_users(client: TestClient):
    token = _manager_token(client)
    ids = _seed_manager_analytics_fixture(client)
    repo = client.app.state.repo

    async def _setup() -> None:
        await repo.ensure_session(
            "mentor-popup-bob",
            kind="mentor",
            parent_conv_id="student-abandon-1",
            user_id=str(ids["bob_id"]),
        )
        await repo.ensure_session(
            "mentor-popup-alice",
            kind="mentor",
            parent_conv_id="student-insufficient-1",
            user_id=str(ids["alice_id"]),
        )

    asyncio.run(_setup())

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    rows = {item["exercise_id"]: item for item in resp.json()["exercise_effectiveness"]}
    assert rows[ids["recursion_id"]]["popup_user_count"] == 2


def test_overview_module_filter_scopes_exercise_effectiveness(client: TestClient):
    """?module_id=N restricts the overview to insights for exercises in that module."""
    token = _manager_token(client)
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    exercise_repo = client.app.state.exercise_repo
    manager_repo = client.app.state.manager_analytics_repo

    async def _setup() -> dict[str, int]:
        alice = await user_repo.create_user("alice", "securepass12345", "user")
        ex_a = await exercise_repo.create(kind="python", title="Module A drill", topics="a", module_id=10)
        ex_b = await exercise_repo.create(kind="python", title="Module B drill", topics="b", module_id=20)
        for conv, ex in (("conv-a", ex_a), ("conv-b", ex_b)):
            await repo.ensure_session(conv, kind="student", user_id=str(alice.id))
            await repo.set_session_exercise(conv, ex.id)
            await manager_repo.upsert_session_insight(
                conv_id=conv,
                user_id=str(alice.id),
                session_kind="student",
                exercise_id=ex.id,
                summary_text="x",
                exercise_outcome={"status": "completed"},
                effectiveness={"rating": "effective"},
                difficulty_topics=[],
                concerns=[],
                engagement_signals={},
            )
        return {"a": ex_a.id, "b": ex_b.id}

    ids = asyncio.run(_setup())

    all_resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})
    all_ids = {row["exercise_id"] for row in all_resp.json()["exercise_effectiveness"]}
    assert {ids["a"], ids["b"]} <= all_ids

    filtered = client.get(
        "/manager/analytics/overview?module_id=10",
        headers={"Authorization": f"Bearer {token}"},
    )
    filtered_ids = {row["exercise_id"] for row in filtered.json()["exercise_effectiveness"]}
    assert filtered_ids == {ids["a"]}


def test_evidence_run_code_requires_manager(client: TestClient):
    user_token = _user_token(client)
    _seed_manager_analytics_fixture(client)

    resp = client.post(
        "/manager/analytics/evidence/student-complete-1/run-code",
        json={"snapshot_index": 0},
        headers={"Authorization": f"Bearer {user_token}"},
    )

    assert resp.status_code == 403


def test_evidence_run_code_uses_stored_snapshot_and_args(client: TestClient):
    token = _manager_token(client)
    _seed_manager_analytics_fixture(client)
    runner = FakeRunner()
    client.app.state.manager_analytics_service._runner = runner

    resp = client.post(
        "/manager/analytics/evidence/student-complete-1/run-code",
        json={"snapshot_index": 0},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    assert runner.calls == [('print("ran")', "python", "--demo")]
    assert resp.json() == {
        "exit_code": 0,
        "lines": [
            {"stream": "stdin", "text": "python3 solution.py --demo"},
            {"stream": "stdout", "text": "ran\n"},
        ],
    }


def test_evidence_run_code_rejects_invalid_snapshot_index(client: TestClient):
    token = _manager_token(client)
    _seed_manager_analytics_fixture(client)
    client.app.state.manager_analytics_service._runner = FakeRunner()

    resp = client.post(
        "/manager/analytics/evidence/student-complete-1/run-code",
        json={"snapshot_index": 99},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 400


def test_hidden_test_runs_require_manager(client: TestClient):
    user_token = _user_token(client)
    resp = client.get(
        "/manager/analytics/evidence/pair-hidden-1/hidden-test-runs",
        headers={"Authorization": f"Bearer {user_token}"},
    )
    assert resp.status_code == 403


def test_hidden_test_runs_endpoint_returns_debug_artifacts(client: TestClient):
    token = _manager_token(client)
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    exercise_repo = client.app.state.exercise_repo
    evidence_repo = client.app.state.evidence_repo

    async def _setup() -> None:
        alice = await user_repo.create_user("alice-hidden", "securepass12345", "user")
        exercise = await exercise_repo.create(
            kind="pair_coding",
            title="Split Words",
            slug="split-words",
            hidden_tests='assert split_words("a  b") == ["a", "b"]',
        )
        await repo.ensure_session(
            "pair-hidden-1",
            kind="pair_coder",
            parent_conv_id=None,
            user_id=str(alice.id),
        )
        await repo.set_session_exercise("pair-hidden-1", exercise.id)
        await evidence_repo.create_hidden_test_run(
            run_uid="htr-debug-1",
            conv_id="pair-hidden-1",
            exercise_id=exercise.id,
            user_id=str(alice.id),
            code_snapshot="def split_words(text):\n    return text.split()",
            test_code='assert split_words("a  b") == ["a", "b"]',
            stdout="",
            stderr="",
            exit_code=0,
            status="passed",
        )

    asyncio.run(_setup())

    resp = client.get(
        "/manager/analytics/evidence/pair-hidden-1/hidden-test-runs",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["conv_id"] == "pair-hidden-1"
    assert data["runs"][0]["exercise"]["id"] > 0
    assert data["runs"][0]["exercise"]["slug"] == "split-words"
    assert data["runs"][0]["code_snapshot"].startswith("def split_words")
    assert data["runs"][0]["test_code"].startswith("assert split_words")
    assert data["runs"][0]["exit_code"] == 0
    assert data["runs"][0]["created_at"]


def _seed_structured_objective_fixture(client: TestClient) -> dict[str, int]:
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    course_repo = client.app.state.course_repo
    exercise_repo = client.app.state.exercise_repo
    evidence_repo = client.app.state.evidence_repo
    manager_repo = client.app.state.manager_analytics_repo
    state_service = client.app.state.learning_state_service

    async def _setup() -> dict[str, int]:
        alice = await user_repo.create_user("objective-alice", "securepass12345", "user")
        bob = await user_repo.create_user("objective-bob", "securepass12345", "user")
        template = await course_repo.create_template(
            template_uid="tmpl-structured",
            slug="intro-python",
            title="Intro Python",
        )
        run = await course_repo.create_run(
            run_uid="run-structured",
            template_id=template.id,
            slug="intro-python-spring-2027",
            title="Intro Python Spring 2027",
        )
        module = await course_repo.create_module(
            module_uid="mod-tuples",
            course_run_id=run.id,
            slug="week-03",
            title="Week 03",
        )
        objective = await course_repo.create_objective(
            objective_uid="obj-tuple-mutability",
            course_run_id=run.id,
            module_id=module.id,
            slug="tuple-mutability",
            label="Tuple mutability",
            description="Distinguish mutable and immutable sequence types.",
            success_criteria='["Explains tuples are immutable"]',
        )
        exercise = await exercise_repo.create(
            kind="pair_coding",
            title="Tuple Sorter",
            slug="tuple-sorter",
            course_run_id=run.id,
            module_id=module.id,
            objective_ids_json='["tuple-mutability"]',
            completion_criteria="Return sorted tuple data.",
            hidden_tests='assert normalize((2, 1)) == (1, 2)',
        )
        await course_repo.create_assignment(
            assignment_uid="assign-tuples",
            course_run_id=run.id,
            module_id=module.id,
            slug="tuple-homework",
            title="Tuple Homework",
            prompt_body="Explain tuple immutability.",
            release_at="2027-02-01T00:00:00+00:00",
            due_at="2027-02-10T00:00:00+00:00",
        )

        await repo.ensure_session("pair-structured-a1", kind="pair_coder", user_id=str(alice.id))
        await repo.set_session_exercise("pair-structured-a1", exercise.id)
        await repo.ensure_session("pair-structured-a2", kind="pair_coder", user_id=str(alice.id))
        await repo.set_session_exercise("pair-structured-a2", exercise.id)
        await repo.ensure_session("pair-structured-b1", kind="pair_coder", user_id=str(bob.id))
        await repo.set_session_exercise("pair-structured-b1", exercise.id)

        await manager_repo.upsert_session_insight(
            conv_id="pair-structured-a1",
            user_id=str(alice.id),
            session_kind="pair_coder",
            exercise_id=exercise.id,
            summary_text="Completed functionally but with a misconception.",
            exercise_outcome={"status": "completed"},
            effectiveness={"rating": "mixed"},
            difficulty_topics=[{"topic": "Tuples are immutable"}],
            concerns=[],
            engagement_signals={},
        )
        await manager_repo.upsert_session_insight(
            conv_id="pair-structured-b1",
            user_id=str(bob.id),
            session_kind="pair_coder",
            exercise_id=exercise.id,
            summary_text="Completed with mastery evidence.",
            exercise_outcome={"status": "completed"},
            effectiveness={"rating": "effective"},
            difficulty_topics=[{"topic": "tuple mutation"}],
            concerns=[],
            engagement_signals={},
        )

        await evidence_repo.create_hidden_test_run(
            run_uid="htr-pass-a1",
            conv_id="pair-structured-a1",
            exercise_id=exercise.id,
            user_id=str(alice.id),
            code_snapshot="def normalize(value): return tuple(sorted(value))",
            test_code="assert normalize((2, 1)) == (1, 2)",
            exit_code=0,
            status="passed",
        )
        await evidence_repo.append_event(
            event_uid="ev-alice-mastered",
            user_id=str(alice.id),
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=exercise.id,
            conv_id="pair-structured-a1",
            session_id="alice-session-1",
            status="mastered",
            evidence_kind="student_explanation",
            evidence_excerpt="A tuple cannot be changed in place.",
            interpretation="Student correctly explained immutability.",
            confidence="high",
            source_json={"message_index": 2},
        )
        await evidence_repo.append_event(
            event_uid="ev-alice-regressed",
            user_id=str(alice.id),
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=exercise.id,
            conv_id="pair-structured-a2",
            session_id="alice-session-2",
            status="misconception",
            evidence_kind="student_statement",
            evidence_excerpt="We can append to the tuple later.",
            interpretation="Student contradicted prior mastery.",
            confidence="high",
            source_json={"message_index": 4, "assistance_context": "mentor_popup"},
        )
        await evidence_repo.append_event(
            event_uid="ev-bob-mastered",
            user_id=str(bob.id),
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=exercise.id,
            conv_id="pair-structured-b1",
            session_id="bob-session-1",
            status="mastered",
            evidence_kind="student_explanation",
            evidence_excerpt="Tuples are immutable, lists are mutable.",
            interpretation="Student contrasted tuples and lists correctly.",
            confidence="high",
            source_json={"message_index": 3},
        )
        await state_service.derive_for_student(user_id=str(alice.id), course_run_id=run.id)
        await state_service.derive_for_student(user_id=str(bob.id), course_run_id=run.id)
        return {
            "run_id": run.id,
            "module_id": module.id,
            "objective_id": objective.id,
            "exercise_id": exercise.id,
            "alice_id": alice.id,
            "bob_id": bob.id,
        }

    return asyncio.run(_setup())


def test_overview_returns_objective_structured_analytics_with_evidence_links(client: TestClient):
    token = _manager_token(client)
    ids = _seed_structured_objective_fixture(client)

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    data = resp.json()
    objective = data["objectives"]["status_by_student"][0]
    assert objective["objective_id"] == ids["objective_id"]
    assert objective["objective_slug"] == "tuple-mutability"
    assert objective["user_id"] == "objective-alice"
    assert objective["current_status"] == "misconception"
    assert objective["trend"] == "regression"
    assert objective["assistance_context"] == "mentor_popup"
    assert objective["evidence_events"][0]["event_uid"] == "ev-alice-regressed"
    assert objective["evidence_events"][0]["assistance_context"] == "mentor_popup"
    assert objective["evidence_link"] == (
        f"mira://evidence?conv_id=pair-structured-a2&user_id={ids['alice_id']}&tab=transcript"
    )

    distribution = data["objectives"]["mastery_distribution"][0]
    assert distribution["objective_slug"] == "tuple-mutability"
    assert distribution["mastered_count"] == 1
    assert distribution["misconception_count"] == 1

    misconception = data["objectives"]["misconception_frequency"][0]
    assert misconception["objective_slug"] == "tuple-mutability"
    assert misconception["event_count"] == 1


def test_overview_module_filter_scopes_objective_sections_including_hidden_tests(client: TestClient):
    """The module filter must scope the objective-analytics block (hidden tests,
    completion-vs-mastery, status) the same way it scopes the rest of the overview."""
    token = _manager_token(client)
    ids = _seed_structured_objective_fixture(client)
    headers = {"Authorization": f"Bearer {token}"}

    # Selecting the module that owns the exercise keeps the objective sections populated.
    in_module = client.get(
        f"/manager/analytics/overview?module_id={ids['module_id']}", headers=headers
    ).json()
    assert len(in_module["objectives"]["hidden_test_results"]) == 1
    assert in_module["objectives"]["hidden_test_results"][0]["exercise_id"] == ids["exercise_id"]
    assert len(in_module["objectives"]["exercise_completion_vs_mastery"]) == 1
    assert len(in_module["objectives"]["status_by_student"]) > 0

    # A different module scopes every objective section — including hidden tests — to empty.
    other = client.get(
        f"/manager/analytics/overview?module_id={ids['module_id'] + 1000}", headers=headers
    ).json()
    assert other["objectives"]["hidden_test_results"] == []
    assert other["objectives"]["exercise_completion_vs_mastery"] == []
    assert other["objectives"]["status_by_student"] == []
    assert other["objectives"]["mastery_distribution"] == []
    assert other["objectives"]["assignment_gaps"] == []


def test_structured_analytics_keep_completion_hidden_tests_and_mastery_separate(client: TestClient):
    token = _manager_token(client)
    ids = _seed_structured_objective_fixture(client)

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    data = resp.json()
    exercise_row = data["objectives"]["exercise_completion_vs_mastery"][0]
    assert exercise_row["exercise_id"] == ids["exercise_id"]
    assert exercise_row["completed_count"] == 2
    assert exercise_row["mastered_student_count"] == 1
    assert exercise_row["students_completed_without_mastery"][0]["user_id"] == "objective-alice"

    hidden_row = data["objectives"]["hidden_test_results"][0]
    assert hidden_row["exercise_id"] == ids["exercise_id"]
    assert hidden_row["passed_count"] == 1
    assert hidden_row["passed_without_mastery_count"] == 1


def test_assignment_gaps_respect_due_date_gate(client: TestClient):
    token = _manager_token(client)
    _seed_structured_objective_fixture(client)

    before_due = client.get(
        "/manager/analytics/overview?at=2027-02-09T00:00:00+00:00",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    after_due = client.get(
        "/manager/analytics/overview?at=2027-02-11T00:00:00+00:00",
        headers={"Authorization": f"Bearer {token}"},
    ).json()

    assert before_due["objectives"]["assignment_gaps"] == []
    assert after_due["objectives"]["assignment_gaps"][0]["assignment_slug"] == "tuple-homework"
    assert after_due["objectives"]["assignment_gaps"][0]["objective_slug"] == "tuple-mutability"


def test_objective_debug_endpoint_returns_row_sources(client: TestClient):
    token = _manager_token(client)
    ids = _seed_structured_objective_fixture(client)

    resp = client.get(
        f"/manager/analytics/debug/objectives/{ids['objective_id']}?user_id={ids['alice_id']}&exercise_id={ids['exercise_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["objective"]["slug"] == "tuple-mutability"
    assert data["state"]["trend"] == "regression"
    assert [event["event_uid"] for event in data["evidence_events"]] == [
        "ev-alice-mastered",
        "ev-alice-regressed",
    ]
    assert [event["assistance_context"] for event in data["evidence_events"]] == [
        None,
        "mentor_popup",
    ]
    assert data["hidden_test_runs"][0]["status"] == "passed"
    assert data["assignment_gate_explanations"][0]["assignment_slug"] == "tuple-homework"
