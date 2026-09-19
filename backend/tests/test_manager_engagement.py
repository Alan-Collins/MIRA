"""Manager analytics: who started an exercise, who finished, who came back.

The funnel's denominator is deliberately *visibility-aware*: "never started"
counts students who can currently see the exercise, resolved through the same
date gating the student-facing routes use. It therefore moves as availability
windows open and close, which is why the payload stamps the time it was
evaluated at.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from mira.code_change import compose_chat_content


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _seed(client: TestClient) -> dict:
    user_repo = client.app.state.user_repo
    course_repo = client.app.state.course_repo
    exercise_repo = client.app.state.exercise_repo
    repo = client.app.state.repo
    state_repo = client.app.state.user_exercise_state_repo

    async def _setup() -> dict:
        ana = await user_repo.create_user("engage_ana", "securepass12345", "user")
        bo = await user_repo.create_user("engage_bo", "securepass12345", "user")
        cy = await user_repo.create_user("engage_cy", "securepass12345", "user")
        template = await course_repo.create_template(
            template_uid="tmpl-engage", slug="engage-course", title="Engage Course"
        )
        run = await course_repo.create_run(
            run_uid="run-engage",
            template_id=template.id,
            slug="engage-course-2026",
            title="Engage Course 2026",
        )
        module = await course_repo.create_module(
            module_uid="mod-engage", course_run_id=run.id, slug="week-01", title="Week 01"
        )
        # Open to everyone.
        live = await exercise_repo.create(
            kind="pair_coding",
            title="Live Drill",
            slug="live-drill",
            course_run_id=run.id,
            module_id=module.id,
            status="available",
        )
        # Window has closed, so nobody can see it — its denominator must be 0
        # rather than "every student", or the report invents a cohort-wide gap.
        closed = await exercise_repo.create(
            kind="pair_coding",
            title="Closed Drill",
            slug="closed-drill",
            course_run_id=run.id,
            module_id=module.id,
            status="available",
            available_until="2020-01-01T00:00:00+00:00",
        )

        # Ana: two attempts at the live drill, finished, ran code. Run output
        # rides *inside* the turn the student typed — `compose_chat_content` is
        # what builds a stored body, and it never emits a rider on its own — so
        # each attempt is one turn, not two.
        for n, conv in enumerate(("pair-eng-ana-1", "pair-eng-ana-2")):
            await repo.ensure_session(conv, kind="pair_coder", user_id=str(ana.id))
            await repo.set_session_exercise(conv, live.id)
            await repo.append_message(
                conv,
                "user",
                compose_chat_content(f"attempt {n}", terminal_output="ok"),
            )
            await repo.append_message(conv, "assistant", "try this")
        await state_repo.set_status(str(ana.id), live.id, status="finished")

        # Bo: one attempt, still in progress, asked with run output attached.
        await repo.ensure_session("pair-eng-bo-1", kind="pair_coder", user_id=str(bo.id))
        await repo.set_session_exercise("pair-eng-bo-1", live.id)
        await repo.append_message(
            "pair-eng-bo-1",
            "user",
            compose_chat_content("where do I start?", terminal_output="Traceback ..."),
        )
        await state_repo.set_status(str(bo.id), live.id, status="in_progress")

        # Cy: never opened it, though Cy does use MIRA (a mentor chat), so Cy
        # counts as someone the exercise has not reached yet.
        await repo.ensure_session(
            "mentor-standalone-eng-cy", kind="mentor_standalone", user_id=str(cy.id)
        )
        return {
            "module_id": module.id,
            "live_id": live.id,
            "closed_id": closed.id,
            "ana": ana.id,
            "bo": bo.id,
            "cy": cy.id,
        }

    return asyncio.run(_setup())


def _get(client: TestClient, token: str, query: str = "") -> dict:
    resp = client.get(
        f"/manager/analytics/engagement{query}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _row(data: dict, exercise_id: int) -> dict:
    return next(r for r in data["funnel"] if r["exercise_id"] == exercise_id)


def test_funnel_counts_started_in_progress_and_marked_done(client: TestClient) -> None:
    token = _manager_token(client)
    seeded = _seed(client)

    row = _row(_get(client, token), seeded["live_id"])

    assert row["started_count"] == 2
    # The student's own `user_exercise_state` flag, named apart from the
    # pipeline's `completed_count` on the same row.
    assert row["marked_done_count"] == 1
    assert row["in_progress_count"] == 1


def test_not_started_is_the_gap_against_mira_users_who_can_see_it(client: TestClient) -> None:
    token = _manager_token(client)
    seeded = _seed(client)

    row = _row(_get(client, token), seeded["live_id"])

    # Three students can see it; Cy uses MIRA and never opened it.
    assert row["eligible_count"] == 3
    assert row["not_started_count"] == 1
    assert [e["username"] for e in row["rosters"]["not_started"]] == ["engage_cy"]


def test_a_closed_window_has_no_eligible_students_rather_than_all_of_them(
    client: TestClient,
) -> None:
    token = _manager_token(client)
    seeded = _seed(client)

    row = _row(_get(client, token), seeded["closed_id"])

    assert row["visible"] is False
    assert row["eligible_count"] == 0
    # The whole cohort would otherwise read as having skipped it.
    assert row["not_started_count"] == 0


def test_payload_stamps_the_time_the_windows_were_judged_at(client: TestClient) -> None:
    token = _manager_token(client)
    _seed(client)
    # The figure moves as windows open and close, so a reader needs to know when
    # it was true. `at` also drives the answer, so a manager can ask "as of when".
    assert _get(client, token)["at"]


def test_restarts_roll_up_to_the_exercise(client: TestClient) -> None:
    token = _manager_token(client)
    seeded = _seed(client)

    row = _row(_get(client, token), seeded["live_id"])
    restarted = {entry["username"]: entry for entry in row["rosters"]["restarted"]}

    assert row["restarted_count"] == 1
    assert restarted["engage_ana"]["detail"] == "2 attempts"
    # One attempt is not a repeat; listing it would bury the students who restarted.
    assert "engage_bo" not in restarted


def test_not_finished_lists_students_not_sessions(client: TestClient) -> None:
    token = _manager_token(client)
    seeded = _seed(client)

    row = _row(_get(client, token), seeded["live_id"])
    not_finished = {entry["username"]: entry for entry in row["rosters"]["not_finished"]}

    # Bo opened it, typed once and never finished; the detail says how far he got.
    # That one turn carried run output, which used to zero the count: the rider is
    # composed in *front* of the typed text, so a `[TERMINAL OUTPUT]%` exclusion
    # dropped the whole turn.
    assert row["not_finished_count"] == 1
    assert not_finished["engage_bo"]["detail"].startswith("1 turn")
    # Ana marked it done, so she is not listed however many sessions she had.
    assert "engage_ana" not in not_finished


def test_module_filter_scopes_the_funnel(client: TestClient) -> None:
    token = _manager_token(client)
    seeded = _seed(client)

    data = _get(client, token, f"?module_id={seeded['module_id']}")
    assert {r["exercise_id"] for r in data["funnel"]} == {
        seeded["live_id"],
        seeded["closed_id"],
    }

    empty = _get(client, token, "?module_id=999999")
    assert empty["funnel"] == []


def test_reports_nothing_rather_than_failing_on_an_empty_deployment(client: TestClient) -> None:
    token = _manager_token(client)
    data = _get(client, token)
    assert data["funnel"] == []


def test_requires_a_manager(client: TestClient) -> None:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "engagestudent", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    student = client.post(
        "/auth/login", json={"username": "engagestudent", "password": "securepass12345"}
    ).json()["token"]

    resp = client.get(
        "/manager/analytics/engagement", headers={"Authorization": f"Bearer {student}"}
    )
    assert resp.status_code == 403
