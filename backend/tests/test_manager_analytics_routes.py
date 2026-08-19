"""Manager analytics endpoints (evidence-derived, post manager-pipeline removal)."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
from .conftest import app_uid
from mira.execution.types import RunResult
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository


class FakeRunner:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.run_kwargs: list[dict] = []

    async def run(
        self, script: str, language: str, args: str = "", **kwargs
    ) -> RunResult:
        # Replays go through build_run_kwargs so they land in the exercise's own
        # image; capture the extras rather than rejecting them.
        self.calls.append((script, language, args))
        self.run_kwargs.append(kwargs)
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


def _seed_evidence_fixture(client: TestClient) -> dict[str, int]:
    """A lightweight evidence fixture: sessions + transcript messages + a code
    snapshot. No manager-insight pipeline rows — the analytics surface is now
    derived from sessions, messages, and learning-evidence events only."""
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    exercise_repo = client.app.state.exercise_repo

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


def test_overview_totals_count_distinct_sessions_students_exercises(client: TestClient):
    """Totals are recomputed from evidence events, not manager insights."""
    token = _manager_token(client)
    ids = _seed_evidence_fixture(client)
    evidence_repo = client.app.state.evidence_repo

    async def _setup() -> None:
        await evidence_repo.append_event(
            event_uid="ev-alice-loops",
            user_id=str(ids["alice_id"]),
            course_run_id=None,
            objective_id=None,
            exercise_id=ids["loops_id"],
            conv_id="student-complete-1",
            session_id="alice-session-1",
            status="partial",
            evidence_kind="student_explanation",
            evidence_excerpt="I used a loop.",
            interpretation="Partial loop reasoning.",
            confidence="medium",
            source_json={},
        )
        await evidence_repo.append_event(
            event_uid="ev-bob-recursion",
            user_id=str(ids["bob_id"]),
            course_run_id=None,
            objective_id=None,
            exercise_id=ids["recursion_id"],
            conv_id="student-abandon-1",
            session_id="bob-session-1",
            status="struggling",
            evidence_kind="student_statement",
            evidence_excerpt="I gave up.",
            interpretation="Disengaged.",
            confidence="medium",
            source_json={},
        )

    asyncio.run(_setup())

    data = client.get(
        "/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"}
    ).json()
    assert data["totals"]["session_count"] == 2
    assert data["totals"]["student_count"] == 2
    assert data["totals"]["exercise_count"] == 2
    # Insight-derived keys are gone.
    assert "most_missed_topics" not in data
    assert "high_repeat_mentor_users" not in data
    assert "exercise_effectiveness" not in data
    assert "active_concerns_by_category" not in data


def test_authoring_insights_requires_manager_and_returns_sections(client: TestClient):
    user_token = _user_token(client)
    assert client.get(
        "/manager/analytics/authoring-insights",
        headers={"Authorization": f"Bearer {user_token}"},
    ).status_code == 403

    token = _manager_token(client)
    data = client.get(
        "/manager/analytics/authoring-insights",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert set(data) == {"per_exercise_criteria", "criterion_bottlenecks", "coverage_gaps"}


def test_exercise_history_route_404_for_unknown_exercise(client: TestClient):
    token = _manager_token(client)
    resp = client.get(
        "/manager/analytics/exercises/999999/exercise-history",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_concerns_route_is_removed(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/analytics/concerns", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 404


def test_student_detail_route_is_removed(client: TestClient):
    token = _manager_token(client)
    resp = client.get("/manager/analytics/students/1", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 404


def test_evidence_transcript_unwraps_an_aidev_reply(client: TestClient):
    """The manager reviewing a session should read the conversation, not the
    payload it was stored as — for every JSON persona, not a fixed list of kinds."""
    token = _manager_token(client)
    repo = client.app.state.repo
    reply = json.dumps({
        "response_message": "Built it — try `--help`.",
        "code": {"language": "python", "content": "SECRET_IMPLEMENTATION = 1"},
        "decision_log": [{"point_uid": "dp_1", "reading": "partial matches count"}],
    })

    async def _setup() -> None:
        user = await client.app.state.user_repo.create_user("carol", "securepass12345", "user")
        await repo.ensure_session("aidev-1", kind="ai_assisted_dev", user_id=str(user.id))
        await repo.append_message("aidev-1", "user", "Build the tool.")
        await repo.append_message("aidev-1", "assistant", reply)

    asyncio.run(_setup())

    resp = client.get(
        "/manager/analytics/evidence/aidev-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    messages = resp.json()["transcript_messages"]
    assert messages[1]["content"] == "Built it — try `--help`."


def test_evidence_carries_the_probe_runs_for_an_aidev_session(client: TestClient):
    """Most of this exercise happens in the probe editor, not the chat: a
    history view showing only the transcript shows almost none of the work."""
    token = _manager_token(client)
    repo = client.app.state.repo

    async def _setup() -> None:
        user = await client.app.state.user_repo.create_user("dave", "securepass12345", "user")
        exercise = await client.app.state.exercise_repo.create(
            kind="ai_assisted_dev", title="Seq stats", description="",
        )
        await repo.ensure_session(
            "aidev-probes-1", kind="ai_assisted_dev", user_id=str(user.id)
        )
        await repo.set_session_exercise("aidev-probes-1", exercise.id)
        await repo.append_message("aidev-probes-1", "user", "Build it.")
        for script, out in (("seqstat a.fa", "4"), ("seqstat empty.fa", "boom")):
            await client.app.state.evidence_repo.create_probe_run(
                conv_id="aidev-probes-1", exercise_id=exercise.id,
                user_id=str(user.id), script=script, exit_code=0, stdout=out,
            )

    asyncio.run(_setup())

    resp = client.get(
        "/manager/analytics/evidence/aidev-probes-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    runs = resp.json()["probe_runs"]
    assert [r["script"] for r in runs] == ["seqstat a.fa", "seqstat empty.fa"]
    assert [r["stdout"] for r in runs] == ["4", "boom"]
    assert [r["seq"] for r in runs] == [1, 2]


def test_evidence_resolves_a_repeated_probe_forward(client: TestClient):
    """A re-run stores NULL rather than a copy. A reader wanting plain rows has
    to have the chain filled in, or the second probe reads as an empty script."""
    token = _manager_token(client)
    repo = client.app.state.repo

    async def _setup() -> None:
        user = await client.app.state.user_repo.create_user("erin", "securepass12345", "user")
        exercise = await client.app.state.exercise_repo.create(
            kind="ai_assisted_dev", title="Seq stats", description="",
        )
        await repo.ensure_session(
            "aidev-probes-2", kind="ai_assisted_dev", user_id=str(user.id)
        )
        await repo.set_session_exercise("aidev-probes-2", exercise.id)
        for _ in range(2):
            await client.app.state.evidence_repo.create_probe_run(
                conv_id="aidev-probes-2", exercise_id=exercise.id,
                user_id=str(user.id), script="seqstat a.fa", exit_code=0, stdout="4",
            )

    asyncio.run(_setup())

    resp = client.get(
        "/manager/analytics/evidence/aidev-probes-2",
        headers={"Authorization": f"Bearer {token}"},
    )
    runs = resp.json()["probe_runs"]
    assert [r["script"] for r in runs] == ["seqstat a.fa", "seqstat a.fa"]


def test_evidence_has_no_probe_runs_for_other_kinds(client: TestClient):
    token = _manager_token(client)
    ids = _seed_evidence_fixture(client)
    assert ids is not None
    resp = client.get(
        "/manager/analytics/evidence/student-complete-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.json()["probe_runs"] == []


def _seed_aidev_audit_session(client: TestClient, conv_id: str) -> None:
    repo = client.app.state.repo

    async def _setup() -> None:
        user = await client.app.state.user_repo.create_user("frank", "securepass12345", "user")
        await repo.ensure_session(conv_id, kind="ai_assisted_dev", user_id=str(user.id))
        await repo.append_message(conv_id, "user", "Build it.")
        await repo.append_message(conv_id, "assistant", json.dumps({
            "response_message": "Built it.",
            "code": {"language": "python", "content": "SECRET_IMPLEMENTATION = 1"},
            "decision_log": [
                {"point_uid": "dp_1", "reading": "cheapest", "pinned_by_student": False},
            ],
        }))
        await repo.append_message(conv_id, "assistant", json.dumps({
            "response_message": "Updated.",
            "code": {"language": "python", "content": "SECRET_IMPLEMENTATION = 2"},
            "decision_log": [
                {"point_uid": "dp_1", "reading": "counts partial", "pinned_by_student": True},
            ],
        }))

    asyncio.run(_setup())


def test_manager_evidence_carries_the_tool_source_and_decision_timeline(client: TestClient):
    """Auditing one of these sessions is largely a question of what the tool
    actually did, and when the student's words finally pinned each choice."""
    token = _manager_token(client)
    _seed_aidev_audit_session(client, "aidev-audit-1")

    resp = client.get(
        "/manager/analytics/evidence/aidev-audit-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert [v["content"] for v in data["tool_versions"]] == [
        "SECRET_IMPLEMENTATION = 1", "SECRET_IMPLEMENTATION = 2",
    ]
    assert [t["open_uids"] for t in data["decision_timeline"]] == [["dp_1"], []]


def test_student_evidence_never_carries_the_tool_source(client: TestClient):
    """The student can re-attempt the exercise, and reading the source is the
    one thing the whole mechanism exists to prevent."""
    _seed_aidev_audit_session(client, "aidev-audit-2")
    login = client.post(
        "/auth/login", json={"username": "frank", "password": "securepass12345"}
    )
    token = login.json()["token"]

    resp = client.get(
        "/me/conversations/aidev-audit-2/evidence",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["tool_versions"] == []
    assert data["decision_timeline"] == []
    assert "SECRET_IMPLEMENTATION" not in json.dumps(data)


def test_evidence_returns_transcript_and_code_without_ws_access(client: TestClient):
    token = _manager_token(client)
    ids = _seed_evidence_fixture(client)

    async def _seed_summary() -> None:
        await client.app.state.profile_repo.save_session_summary(
            conv_id="student-complete-1",
            user_id=str(ids["alice_id"]),
            persona_name="student",
            session_id=f"{ids['alice_id']}_student_1",
            summary_text="# Learning Evidence Debug Summary: alice",
        )

    asyncio.run(_seed_summary())

    resp = client.get(
        "/manager/analytics/evidence/student-complete-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert data["conv_id"] == "student-complete-1"
    assert data["user_id"] == "alice"
    assert data["session_kind"] == "student"
    # The stored session summary is surfaced on the evidence payload.
    assert data["summary_text"] == "# Learning Evidence Debug Summary: alice"
    assert data["highlight_candidates"] == []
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
        return exercise.id

    return asyncio.run(_setup())


def _seed_predict_run_evidence(client: TestClient) -> int:
    """Seed a predict-run session that got through one snippet and into a second:
    predict, reveal, coach, Next, predict. Returns the exercise id."""
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    exercise_repo = client.app.state.exercise_repo

    async def _setup() -> int:
        dave = await user_repo.create_user("dave", "securepass12345", "user")
        exercise = await exercise_repo.create(
            kind="predict_run",
            title="Trace the output",
            description="Predict before you run.",
            topics="tracing",
            prediction_items_json=json.dumps([
                {
                    "item_uid": "aaa1",
                    "language": "python",
                    "code": "print(2 + 2)",
                    "question": "What does this print?",
                },
                {
                    "item_uid": "bbb2",
                    "language": "bash",
                    "code": "echo hi",
                    "question": "And this one?",
                },
                {
                    "item_uid": "ccc3",
                    "language": "python",
                    "code": "print('never reached')",
                    "question": "Never got here",
                },
            ]),
        )
        await repo.ensure_session("predict-evidence-1", kind="predict_run", user_id=str(dave.id))
        await repo.set_session_exercise("predict-evidence-1", exercise.id)
        await repo.append_message("predict-evidence-1", "user", "[PREDICTION item-aaa1] it prints 4")
        await repo.append_message("predict-evidence-1", "user", "[RUN OUTPUT item-aaa1]\n4")
        await repo.append_message("predict-evidence-1", "assistant", "Right — and why?")
        await repo.append_message(
            "predict-evidence-1",
            "user",
            "[NEXT item-aaa1] The student has finished with this snippet and "
            "moved on to the next one.",
        )
        await repo.append_message("predict-evidence-1", "user", "[PREDICTION item-bbb2] prints hi")
        return exercise.id

    return asyncio.run(_setup())


def test_evidence_transcript_shows_only_what_the_predict_run_student_saw(client: TestClient):
    token = _manager_token(client)
    _seed_predict_run_evidence(client)

    resp = client.get(
        "/manager/analytics/evidence/predict-evidence-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    messages = resp.json()["transcript_messages"]

    # The prediction keeps the student's words without its marker; the reveal and
    # the Next breadcrumb were never chat turns for the student and are gone.
    assert [m["content"] for m in messages] == [
        "it prints 4",
        "Right — and why?",
        "prints hi",
    ]


def test_evidence_replays_predict_run_snippets_with_their_recorded_output(client: TestClient):
    token = _manager_token(client)
    _seed_predict_run_evidence(client)

    resp = client.get(
        "/manager/analytics/evidence/predict-evidence-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    items = resp.json()["predict_run_items"]

    # Only the snippets the student reached — the third was never opened.
    assert [item["item_uid"] for item in items] == ["aaa1", "bbb2"]
    assert items[0]["language"] == "python"
    assert items[0]["code"] == "print(2 + 2)"
    assert items[0]["question"] == "What does this print?"
    assert items[0]["output"] == "4"
    # Reached but never run: the pane shows the snippet with an empty terminal.
    assert items[1]["code"] == "echo hi"
    assert items[1]["output"] is None
    # Each snippet is stamped with the turn that opened it, so clicking a
    # message in the transcript rewinds the pane to the right snippet.
    assert items[0]["ts"] == resp.json()["transcript_messages"][0]["ts"]


def test_evidence_omits_predict_run_items_for_other_kinds(client: TestClient):
    token = _manager_token(client)
    _seed_broken_code_evidence(client)

    resp = client.get(
        "/manager/analytics/evidence/broken-evidence-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["predict_run_items"] == []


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


def test_evidence_transcript_strips_code_change_and_terminal_riders(client: TestClient):
    """The transcript body is prose only: the code fence a ``[CODE CHANGE]`` rides
    on, and any ``[TERMINAL OUTPUT]`` block, are already in the replay panes."""
    token = _manager_token(client)
    _seed_broken_code_evidence(client)
    repo = client.app.state.repo

    asyncio.run(repo.append_message(
        "broken-evidence-1",
        "user",
        "[TERMINAL OUTPUT]\n```\nTraceback: boom\n```\n\n"
        "[CODE CHANGE]\nthis run still fails\n\n```python\nx = 1\n```",
    ))

    resp = client.get(
        "/manager/analytics/evidence/broken-evidence-1",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    bodies = [m["content"] for m in resp.json()["transcript_messages"]]

    assert bodies == [
        "Read the code first.",
        "fixed it",
        "this run still fails",
    ]
    assert not any("[CODE CHANGE]" in body for body in bodies)
    assert not any("```" in body for body in bodies)
    assert not any("Traceback: boom" in body for body in bodies)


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
    ids = _seed_evidence_fixture(client)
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


def test_evidence_run_code_requires_manager(client: TestClient):
    user_token = _user_token(client)
    _seed_evidence_fixture(client)

    resp = client.post(
        "/manager/analytics/evidence/student-complete-1/run-code",
        json={"snapshot_index": 0},
        headers={"Authorization": f"Bearer {user_token}"},
    )

    assert resp.status_code == 403


def test_evidence_run_code_uses_stored_snapshot_and_args(client: TestClient):
    token = _manager_token(client)
    _seed_evidence_fixture(client)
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
    _seed_evidence_fixture(client)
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
    """Seed an objective + criteria + evidence events. Exercise completion is now
    derived from the student pipeline's own ``exercise_outcome`` recorded on each
    evidence event's source_json (not a separate manager-insight row)."""
    repo = client.app.state.repo
    user_repo = client.app.state.user_repo
    course_repo = client.app.state.course_repo
    exercise_repo = client.app.state.exercise_repo
    evidence_repo = client.app.state.evidence_repo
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
        )
        criterion = await course_repo.create_criterion(
            objective.id, position=0, label="Explains tuple immutability"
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
        # alice completed the exercise (outcome on her first event) but regressed
        # to a misconception -> completed_without_mastery.
        await evidence_repo.append_event(
            event_uid="ev-alice-mastered",
            user_id=str(alice.id),
            course_run_id=run.id,
            objective_id=objective.id,
            criterion_id=criterion.id,
            exercise_id=exercise.id,
            conv_id="pair-structured-a1",
            session_id="alice-session-1",
            status="mastered",
            evidence_kind="student_explanation",
            evidence_excerpt="A tuple cannot be changed in place.",
            interpretation="Student correctly explained immutability.",
            confidence="high",
            source_json={"message_index": 2, "exercise_outcome": {"status": "completed"}},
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
        # bob completed and mastered.
        await evidence_repo.append_event(
            event_uid="ev-bob-mastered",
            user_id=str(bob.id),
            course_run_id=run.id,
            objective_id=objective.id,
            criterion_id=criterion.id,
            exercise_id=exercise.id,
            conv_id="pair-structured-b1",
            session_id="bob-session-1",
            status="mastered",
            evidence_kind="student_explanation",
            evidence_excerpt="Tuples are immutable, lists are mutable.",
            interpretation="Student contrasted tuples and lists correctly.",
            confidence="high",
            source_json={"message_index": 3, "exercise_outcome": {"status": "completed"}},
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
    # The lone misconception is unresolved -> open, not yet worked through.
    assert misconception["open_count"] == 1
    assert misconception["resolved_count"] == 0


def test_misconception_frequency_splits_open_vs_resolved(client: TestClient):
    """A misconception cleared by a later ``misconception_resolved`` event counts
    as resolved; one still referenced by no resolver stays open. event_count is
    their sum so a manager can tell a lingering cohort gap from a worked-through one."""
    token = _manager_token(client)
    ids = _seed_structured_objective_fixture(client)

    async def _resolve_and_add_open() -> None:
        repo = client.app.state.repo
        evidence_repo = EvidenceRepository(repo._conn)
        # bob now voices a misconception that no one resolves -> stays open.
        await evidence_repo.append_event(
            event_uid="ev-bob-open-misconception",
            user_id=str(ids["bob_id"]),
            course_run_id=ids["run_id"],
            objective_id=ids["objective_id"],
            exercise_id=ids["exercise_id"],
            conv_id="pair-structured-b1",
            session_id="bob-session-2",
            status="misconception",
            evidence_kind="student_statement",
            evidence_excerpt="Maybe tuples can grow.",
            interpretation="Student doubted immutability.",
            confidence="medium",
            source_json={"message_index": 6},
        )
        # alice's earlier misconception (ev-alice-regressed) is later resolved.
        await evidence_repo.append_event(
            event_uid="ev-alice-resolved",
            user_id=str(ids["alice_id"]),
            course_run_id=ids["run_id"],
            objective_id=ids["objective_id"],
            exercise_id=ids["exercise_id"],
            conv_id="pair-structured-a2",
            session_id="alice-session-3",
            status="misconception_resolved",
            evidence_kind="student_explanation",
            evidence_excerpt="I was wrong — tuples can't be appended to.",
            interpretation="Student corrected the earlier misconception.",
            confidence="high",
            source_json={"message_index": 8},
            resolves_event_uid="ev-alice-regressed",
        )

    asyncio.run(_resolve_and_add_open())

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    misconception = resp.json()["objectives"]["misconception_frequency"][0]
    assert misconception["objective_slug"] == "tuple-mutability"
    # Two misconception events on the objective: alice's (resolved) + bob's (open).
    assert misconception["event_count"] == 2
    assert misconception["open_count"] == 1
    assert misconception["resolved_count"] == 1


def test_unparented_misconceptions_are_counted_separately(client: TestClient):
    """A misconception the extractor could not attach to an in-scope objective is
    stored with a NULL `objective_id`. `misconception_frequency` walks events by
    objective, so those were counted nowhere — a real belief gap invisible to the
    only table that reports belief gaps."""
    token = _manager_token(client)
    ids = _seed_structured_objective_fixture(client)

    async def _add_unparented() -> None:
        repo = client.app.state.repo
        evidence_repo = EvidenceRepository(repo._conn)
        for uid, user_id, resolves in (
            ("ev-free-open", ids["alice_id"], None),
            ("ev-free-resolved", ids["bob_id"], None),
        ):
            await evidence_repo.append_event(
                event_uid=uid,
                user_id=str(user_id),
                course_run_id=ids["run_id"],
                objective_id=None,
                exercise_id=ids["exercise_id"],
                conv_id="pair-structured-a2",
                session_id="free-session",
                status="misconception",
                evidence_kind="student_statement",
                evidence_excerpt="2>&1 >file sends stderr to the file",
                interpretation=f"Believed redirection order does not matter ({uid}).",
                confidence="high",
                source_json={"message_index": 9},
            )
        await evidence_repo.append_event(
            event_uid="ev-free-resolver",
            user_id=str(ids["bob_id"]),
            course_run_id=ids["run_id"],
            objective_id=None,
            exercise_id=ids["exercise_id"],
            conv_id="pair-structured-a2",
            session_id="free-session",
            status="misconception_resolved",
            evidence_kind="student_statement",
            evidence_excerpt="Order matters — the dup happens left to right.",
            interpretation="Corrected the redirection-order belief.",
            confidence="high",
            source_json={"message_index": 11},
            resolves_event_uid="ev-free-resolved",
        )

    asyncio.run(_add_unparented())

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    objectives = resp.json()["objectives"]

    # The objective-linked table is untouched by the free-floating pair.
    assert [row["objective_slug"] for row in objectives["misconception_frequency"]] == [
        "tuple-mutability"
    ]
    assert objectives["misconception_frequency"][0]["event_count"] == 1

    unparented = objectives["unparented_misconceptions"]
    assert unparented["event_count"] == 2
    assert unparented["open_count"] == 1
    assert unparented["resolved_count"] == 1
    assert unparented["student_count"] == 2
    # The bucket used to ship one link standing for every event in it. Each
    # count now carries its own students, so "1 open" opens that one.
    rosters = unparented["rosters"]
    assert len(rosters["events"]) == 2
    assert len(rosters["open"]) == 1
    assert len(rosters["resolved"]) == 1
    assert all(entry["evidence_link"] for entry in rosters["events"])
    # One entry per student, each pointing at that student's own transcript —
    # which is what the single row-level link could not do.
    assert len(rosters["students"]) == unparented["student_count"]
    assert len({entry["user_id"] for entry in rosters["students"]}) == 2


def test_unparented_misconceptions_is_null_when_there_are_none(client: TestClient):
    token = _manager_token(client)
    _seed_structured_objective_fixture(client)

    resp = client.get("/manager/analytics/overview", headers={"Authorization": f"Bearer {token}"})

    assert resp.status_code == 200
    assert resp.json()["objectives"]["unparented_misconceptions"] is None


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
    assert len(in_module["objectives"]["status_by_student"]) > 0

    # Completion and mastery moved onto the engagement funnel row, and the
    # module filter has to reach them there instead.
    in_module_funnel = client.get(
        f"/manager/analytics/engagement?module_id={ids['module_id']}", headers=headers
    ).json()["funnel"]
    assert [row["exercise_id"] for row in in_module_funnel] == [ids["exercise_id"]]
    assert in_module_funnel[0]["completed_count"] == 2

    # A different module scopes every objective section — including hidden tests — to empty.
    other = client.get(
        f"/manager/analytics/overview?module_id={ids['module_id'] + 1000}", headers=headers
    ).json()
    assert other["objectives"]["hidden_test_results"] == []
    assert other["objectives"]["status_by_student"] == []
    assert other["objectives"]["mastery_distribution"] == []
    assert other["objectives"]["assignment_gaps"] == []


def test_structured_analytics_keep_completion_hidden_tests_and_mastery_separate(client: TestClient):
    token = _manager_token(client)
    ids = _seed_structured_objective_fixture(client)

    headers = {"Authorization": f"Bearer {token}"}
    resp = client.get("/manager/analytics/overview", headers=headers)

    assert resp.status_code == 200
    data = resp.json()

    # Completion and mastery are columns on the per-exercise funnel row now.
    funnel = client.get("/manager/analytics/engagement", headers=headers).json()["funnel"]
    exercise_row = next(
        row for row in funnel if row["exercise_id"] == ids["exercise_id"]
    )
    assert exercise_row["completed_count"] == 2
    assert exercise_row["mastered_student_count"] == 1
    # The name-only list is gone: the roster carries the same students with a
    # link to each one's session.
    assert [e["user_id"] for e in exercise_row["rosters"]["without_mastery"]] == [
        "objective-alice"
    ]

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
