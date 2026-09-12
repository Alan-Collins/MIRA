"""Manager analytics: mastery the student reached with a mentor's help.

The signal these tests describe is produced per *evidence item*, not per
conversation. The extractor sets `guided` on an item; the summarizer turns that
into `assistance_context` (`mentor_popup` when the session's transcript carried
spliced popup segments, `mentor_standalone` in those chats); and
`LearningStateService` caps an assisted `mastered` item at `partial`, flagging
`pending_unassisted`.

That flag is the whole point of the report: a student who demonstrated a concept
only after the mentor explained it is *not* finished with it, and until now
nothing showed a manager who those students were.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient


def _manager_token(client: TestClient) -> str:
    resp = client.post("/auth/login", json={"username": "admin", "password": "StrongAdminPass1"})
    return resp.json()["token"]


def _seed(client: TestClient) -> dict:
    """One objective, two criteria, two students.

    Ana reaches mastery unassisted. Bo parrots the concept straight after a popup
    explained it, so his item is `guided` and his state is capped.
    """
    user_repo = client.app.state.user_repo
    course_repo = client.app.state.course_repo
    exercise_repo = client.app.state.exercise_repo
    evidence_repo = client.app.state.evidence_repo
    repo = client.app.state.repo

    async def _setup() -> dict:
        ana = await user_repo.create_user("assist-ana", "securepass12345", "user")
        bo = await user_repo.create_user("assist-bo", "securepass12345", "user")
        template = await course_repo.create_template(
            template_uid="tmpl-assist", slug="assist-course", title="Assist Course"
        )
        run = await course_repo.create_run(
            run_uid="run-assist",
            template_id=template.id,
            slug="assist-course-2026",
            title="Assist Course 2026",
        )
        module = await course_repo.create_module(
            module_uid="mod-assist", course_run_id=run.id, slug="week-01", title="Week 01"
        )
        other_module = await course_repo.create_module(
            module_uid="mod-assist-2", course_run_id=run.id, slug="week-02", title="Week 02"
        )
        objective = await course_repo.create_objective(
            objective_uid="obj-scope",
            course_run_id=run.id,
            module_id=module.id,
            slug="variable-scope",
            label="Variable scope",
            description="Reason about name resolution.",
        )
        elsewhere = await course_repo.create_objective(
            objective_uid="obj-elsewhere",
            course_run_id=run.id,
            module_id=other_module.id,
            slug="recursion",
            label="Recursion",
            description="Reason about recursive calls.",
        )
        exercise = await exercise_repo.create(
            kind="pair_coding",
            title="Scope Drills",
            slug="scope-drills",
            course_run_id=run.id,
            module_id=module.id,
            objective_ids_json='["variable-scope"]',
        )

        await repo.ensure_session("pair-assist-ana", kind="pair_coder", user_id=str(ana.id))
        await repo.set_session_exercise("pair-assist-ana", exercise.id)
        await repo.ensure_session("pair-assist-bo", kind="pair_coder", user_id=str(bo.id))
        await repo.set_session_exercise("pair-assist-bo", exercise.id)

        # Ana: unassisted mastery.
        ana_event = await evidence_repo.append_event(
            event_uid="ev-ana-mastered",
            user_id=ana.id,
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=exercise.id,
            conv_id="pair-assist-ana",
            session_id="pair-assist-ana",
            status="mastered",
            evidence_kind="student_statement",
            evidence_excerpt="The inner name shadows the outer one.",
            interpretation="Reasoned to it unprompted.",
            confidence="high",
        )
        await evidence_repo.upsert_objective_state(
            user_id=ana.id,
            course_run_id=run.id,
            objective_id=objective.id,
            current_status="mastered",
            trend="improving",
            latest_evidence_event_id=ana_event.id,
            mastered_at="2026-08-18T10:00:00+00:00",
            pending_unassisted=False,
        )

        # Bo: mastery demonstrated right after a popup explained it. The event
        # keeps status 'mastered' — the ledger records what was shown — while the
        # derived state is capped at partial and flagged.
        bo_event = await evidence_repo.append_event(
            event_uid="ev-bo-guided",
            user_id=bo.id,
            course_run_id=run.id,
            objective_id=objective.id,
            exercise_id=exercise.id,
            conv_id="pair-assist-bo",
            session_id="pair-assist-bo",
            status="mastered",
            evidence_kind="student_statement",
            evidence_excerpt="So the inner name shadows the outer one.",
            interpretation="Restated the mentor's explanation.",
            confidence="medium",
            source_json={"assistance_context": "mentor_popup"},
        )
        await evidence_repo.upsert_objective_state(
            user_id=bo.id,
            course_run_id=run.id,
            objective_id=objective.id,
            current_status="partial",
            trend="improving",
            latest_evidence_event_id=bo_event.id,
            pending_unassisted=True,
        )

        # An objective in another module, so the module filter has something to cut.
        other_event = await evidence_repo.append_event(
            event_uid="ev-bo-elsewhere",
            user_id=bo.id,
            course_run_id=run.id,
            objective_id=elsewhere.id,
            exercise_id=None,
            conv_id="pair-assist-bo",
            session_id="pair-assist-bo",
            status="mastered",
            evidence_kind="student_statement",
            evidence_excerpt="It bottoms out at the base case.",
            interpretation="Restated after a standalone mentor chat.",
            confidence="medium",
            source_json={"assistance_context": "mentor_standalone"},
        )
        await evidence_repo.upsert_objective_state(
            user_id=bo.id,
            course_run_id=run.id,
            objective_id=elsewhere.id,
            current_status="partial",
            trend="improving",
            latest_evidence_event_id=other_event.id,
            pending_unassisted=True,
        )
        return {"module_id": module.id, "ana": ana.id, "bo": bo.id}

    return asyncio.run(_setup())


def _get(client: TestClient, token: str, query: str = "") -> dict:
    resp = client.get(
        f"/manager/analytics/assisted-mastery{query}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_lists_students_capped_pending_an_unassisted_demonstration(client: TestClient) -> None:
    token = _manager_token(client)
    _seed(client)

    data = _get(client, token)
    capped = {(row["objective_slug"], row["username"]) for row in data["capped"]}

    assert ("variable-scope", "assist-bo") in capped
    # Ana got there on her own, so she is not waiting on anything.
    assert ("variable-scope", "assist-ana") not in capped


def test_capped_rows_name_the_kind_of_help_and_link_to_the_evidence(client: TestClient) -> None:
    token = _manager_token(client)
    _seed(client)

    data = _get(client, token)
    by_slug = {row["objective_slug"]: row for row in data["capped"]}

    # A popup mid-exercise and a separate mentor chat are pedagogically different
    # events, and the cap treats them identically — so the report must not.
    assert by_slug["variable-scope"]["assistance_context"] == "mentor_popup"
    assert by_slug["recursion"]["assistance_context"] == "mentor_standalone"
    assert by_slug["variable-scope"]["evidence_link"]


def test_per_objective_shows_the_share_of_students_who_only_showed_mastery_with_help(
    client: TestClient,
) -> None:
    token = _manager_token(client)
    _seed(client)

    data = _get(client, token)
    scope = next(r for r in data["by_objective"] if r["objective_slug"] == "variable-scope")

    # Two students showed mastery; one only ever with a popup's help.
    assert scope["mastery_student_count"] == 2
    assert scope["assisted_student_count"] == 1
    assert scope["assisted_share"] == 0.5
    assert scope["capped_student_count"] == 1


def test_per_student_totals_separate_popup_help_from_standalone_chat(client: TestClient) -> None:
    token = _manager_token(client)
    _seed(client)

    data = _get(client, token)
    by_user = {row["username"]: row for row in data["by_student"]}

    assert by_user["assist-bo"]["capped_objective_count"] == 2
    assert by_user["assist-bo"]["popup_count"] == 1
    assert by_user["assist-bo"]["standalone_count"] == 1
    # Ana appears with zeroes rather than vanishing: "nobody needed help here" and
    # "this student was never assessed" must not look the same.
    assert by_user["assist-ana"]["capped_objective_count"] == 0
    assert by_user["assist-ana"]["mastered_objective_count"] == 1


def test_module_filter_scopes_every_table(client: TestClient) -> None:
    token = _manager_token(client)
    seeded = _seed(client)

    data = _get(client, token, f"?module_id={seeded['module_id']}")

    slugs = {row["objective_slug"] for row in data["capped"]}
    assert slugs == {"variable-scope"}
    assert {row["objective_slug"] for row in data["by_objective"]} == {"variable-scope"}
    # Per-student counts must respect the filter too, or the totals contradict
    # the rows directly above them on the page.
    by_user = {row["username"]: row for row in data["by_student"]}
    assert by_user["assist-bo"]["capped_objective_count"] == 1


def test_reports_nothing_rather_than_failing_on_an_empty_deployment(client: TestClient) -> None:
    token = _manager_token(client)
    data = _get(client, token)
    assert data == {"capped": [], "by_objective": [], "by_student": []}


def test_requires_a_manager(client: TestClient) -> None:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": "assiststudent", "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    student = client.post(
        "/auth/login", json={"username": "assiststudent", "password": "securepass12345"}
    ).json()["token"]

    resp = client.get(
        "/manager/analytics/assisted-mastery",
        headers={"Authorization": f"Bearer {student}"},
    )
    assert resp.status_code == 403
