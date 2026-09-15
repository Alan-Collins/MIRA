"""GET /manager/analytics/mentor-authoring — what the mentor builds practice for.

Mentor-authored exercises are excluded from `objective_coverage` by design, and
that exclusion is right: coverage answers "what does the *course* offer?", and
it is read by the mentor's own student-facing tools. But it left a manager with
no way to see which objectives students keep asking the mentor for practice on.

Read together with the course's own coverage of the same objective, that demand
signal is actionable: high mentor demand against low course coverage is a gap
the cohort is routing around one student at a time.
"""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from .conftest import app_uid


def _run(coro):
    """Drive a coroutine from a sync test, on the loop the app's connection uses.

    Not `asyncio.run`: that creates a loop and *closes* it on the way out, which
    breaks the shared aiosqlite connection for every later test module. Bare
    `get_event_loop` is no good either — it raises once some other module has
    closed the loop, making the failure depend on collection order. So reuse the
    running loop when there is one, and only install a new one when there is not.
    """
    try:
        loop = asyncio.get_event_loop()
    except RuntimeError:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(coro)


def _manager_token(client: TestClient) -> str:
    return client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    ).json()["token"]


def _user_token(client: TestClient, username: str) -> str:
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


def _course(client: TestClient, token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    course = client.post(
        "/courses",
        json={"slug": "mentor-demand-run", "title": "Mentor Demand"},
        headers=headers,
    ).json()
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers=headers,
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "loops", "title": "Loops", "position": 1},
        headers=headers,
    ).json()
    for slug, label in (("loop-invariants", "Loop invariants"), ("recursion", "Recursion")):
        client.post(
            f"/courses/{course['slug']}/objectives",
            json={
                "module_id": module["id"],
                "slug": slug,
                "label": label,
                "description": f"{label} description.",
                "criteria": [{"label": f"Student demonstrates {label}"}],
            },
            headers=headers,
        )
    return {"course": course, "module": module}


def _make_custom(client: TestClient, username: str, slugs: list[str], **fields) -> int:
    repo = client.app.state.exercise_repo
    uid = _run(app_uid(client, username))
    fields.setdefault("kind", "pair_coding")
    fields.setdefault("title", f"Mentor exercise for {username}")
    import json as _json

    ex = _run(
        repo.create_user_exercise(
            created_by_user_id=str(uid),
            target_user_id=str(uid),
            objective_ids_json=_json.dumps(slugs),
            **fields,
        )
    )
    return ex.id


def _insights(client: TestClient, token: str) -> dict:
    resp = client.get(
        "/manager/analytics/mentor-authoring",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    return resp.json()


def _row(payload: dict, slug: str) -> dict:
    match = [r for r in payload["objectives"] if r["objective_slug"] == slug]
    assert match, f"{slug} missing from the mentor-authoring report"
    return match[0]


def test_counts_mentor_exercises_per_objective(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr)
    run_id = course["course"]["id"]
    _user_token(client, "ada")
    _user_token(client, "grace")
    _make_custom(client, "ada", ["loop-invariants"], course_run_id=run_id, title="A1")
    _make_custom(client, "grace", ["loop-invariants"], course_run_id=run_id, title="A2")
    _make_custom(client, "ada", ["recursion"], course_run_id=run_id, title="A3")

    payload = _insights(client, mgr)
    assert _row(payload, "loop-invariants")["mentor_exercise_count"] == 2
    assert _row(payload, "recursion")["mentor_exercise_count"] == 1


def test_counts_the_students_who_asked_not_just_the_exercises(client: TestClient):
    """Two exercises for one student is one student's difficulty; two exercises
    for two students is a cohort signal. The distinction is the whole point."""
    mgr = _manager_token(client)
    course = _course(client, mgr)
    run_id = course["course"]["id"]
    _user_token(client, "ada")
    _make_custom(client, "ada", ["loop-invariants"], course_run_id=run_id, title="B1")
    _make_custom(client, "ada", ["loop-invariants"], course_run_id=run_id, title="B2")

    row = _row(_insights(client, mgr), "loop-invariants")
    assert row["mentor_exercise_count"] == 2
    assert row["student_count"] == 1


def test_reports_the_courses_own_coverage_alongside(client: TestClient):
    """The actionable cell is high mentor demand against low course coverage."""
    mgr = _manager_token(client)
    course = _course(client, mgr)
    run_id = course["course"]["id"]
    _user_token(client, "ada")
    _make_custom(client, "ada", ["loop-invariants"], course_run_id=run_id, title="C1")
    client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Course recursion drill",
            "course_run_id": run_id,
            "module_id": course["module"]["id"],
            "objective_references": [
                {"objective_slug": "recursion", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )

    payload = _insights(client, mgr)
    invariants = _row(payload, "loop-invariants")
    recursion = _row(payload, "recursion")
    assert invariants["mentor_exercise_count"] == 1
    assert invariants["course_exercise_count"] == 0
    assert recursion["mentor_exercise_count"] == 0
    assert recursion["course_exercise_count"] == 1


def test_breaks_the_demand_down_by_kind(client: TestClient):
    """Which *sort* of practice the mentor reaches for says something different
    from how much: debugging drills on an objective mean something other than
    explanation practice on it."""
    mgr = _manager_token(client)
    course = _course(client, mgr)
    run_id = course["course"]["id"]
    _user_token(client, "ada")
    _make_custom(
        client, "ada", ["loop-invariants"], course_run_id=run_id,
        kind="broken_code", title="D1",
    )
    _make_custom(
        client, "ada", ["loop-invariants"], course_run_id=run_id,
        kind="pair_coding", title="D2",
    )

    row = _row(_insights(client, mgr), "loop-invariants")
    assert row["by_kind"] == {"broken_code": 1, "pair_coding": 1}


def test_lists_every_approved_objective_including_untargeted_ones(client: TestClient):
    """An objective the mentor never builds for is a finding too — it reads as
    either well-taught or never reached."""
    mgr = _manager_token(client)
    _course(client, mgr)

    payload = _insights(client, mgr)
    slugs = {r["objective_slug"] for r in payload["objectives"]}
    assert {"loop-invariants", "recursion"} <= slugs
    assert _row(payload, "recursion")["mentor_exercise_count"] == 0


def test_names_objectives_by_label(client: TestClient):
    mgr = _manager_token(client)
    _course(client, mgr)
    assert _row(_insights(client, mgr), "recursion")["objective_label"] == "Recursion"


def test_ignores_a_mentor_exercise_outside_any_course_run(client: TestClient):
    """Its slugs cannot be resolved to an objective, and it scores nothing — so
    counting it would inflate demand with exercises that never taught anyone."""
    mgr = _manager_token(client)
    _course(client, mgr)
    _user_token(client, "ada")
    _make_custom(client, "ada", ["loop-invariants"], title="Runless")

    assert _row(_insights(client, mgr), "loop-invariants")["mentor_exercise_count"] == 0


def test_requires_a_manager(client: TestClient):
    student = _user_token(client, "nosy")
    resp = client.get(
        "/manager/analytics/mentor-authoring",
        headers={"Authorization": f"Bearer {student}"},
    )
    assert resp.status_code == 403


def test_reports_mentor_practice_that_targets_no_objective(client: TestClient):
    """Practice the mentor built with no objective to target is the purest demand
    signal there is — students asked for something the course has no objective
    for — and a per-objective table has no row to put it in."""
    mgr = _manager_token(client)
    scope = _course(client, mgr)
    run_id = scope["course"]["id"]
    _user_token(client, "ada")
    _user_token(client, "ben")
    _make_custom(
        client, "ada", [], title="Parse a VCF file",
        course_run_id=run_id, module_id=scope["module"]["id"],
    )
    _make_custom(
        client, "ben", [], title="Tee a pipeline", kind="broken_code",
        course_run_id=run_id, module_id=scope["module"]["id"],
    )
    _make_custom(client, "ben", [], title="No module drill", course_run_id=run_id)
    # A targeted mentor exercise belongs to its objective's row, not here.
    _make_custom(client, "ada", ["recursion"], course_run_id=run_id)

    untargeted = _insights(client, mgr)["untargeted"]

    by_module = {row["module_id"]: row for row in untargeted}
    loops = by_module[scope["module"]["id"]]
    assert loops["module_title"] == "Loops"
    assert loops["mentor_exercise_count"] == 2
    assert loops["student_count"] == 2
    assert loops["by_kind"] == {"pair_coding": 1, "broken_code": 1}
    assert sorted(loops["titles"]) == ["Parse a VCF file", "Tee a pipeline"]
    assert by_module[None]["titles"] == ["No module drill"]
