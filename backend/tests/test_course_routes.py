"""Manager course routes and student-safe assignment context."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4
import zipfile

from fastapi.testclient import TestClient

from mira.course.material_indexing_service import MaterialIndexingAlreadyRunning
from mira.course.module_review_service import ModuleReviewAlreadyRunning
from mira.course.objective_extraction_service import ObjectiveExtractionAlreadyRunning


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _manager_headers(client: TestClient) -> dict[str, str]:
    token = client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    ).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _user_headers(client: TestClient) -> dict[str, str]:
    mgr = _manager_headers(client)
    client.post(
        "/users",
        json={"username": "regular", "password": "securepass12345", "role": "user"},
        headers=mgr,
    )
    token = client.post(
        "/auth/login",
        json={"username": "regular", "password": "securepass12345"},
    ).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def _create_course(client: TestClient, headers: dict[str, str]) -> dict:
    return _create_course_with_slug(client, headers, slug="cs1-spring", title="CS1 Spring")


def _create_course_with_slug(
    client: TestClient,
    headers: dict[str, str],
    *,
    slug: str,
    title: str,
) -> dict:
    resp = client.post(
        "/courses",
        json={"slug": slug, "title": title, "timezone": "America/New_York"},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def _create_section(
    client: TestClient,
    headers: dict[str, str],
    course: dict,
    *,
    slug: str = "unit-1",
    title: str = "Unit 1",
    position: int = 0,
) -> dict:
    resp = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": slug, "title": title, "position": position},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def _create_module_with_material(client: TestClient, headers: dict[str, str], course: dict) -> dict:
    section = _create_section(client, headers, course, slug="sec-week-03", title="Unit")
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "week-03", "title": "Week 3", "position": 3},
        headers=headers,
    ).json()
    client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "module_id": module["id"],
            "slug": "week-03-data-structures-notes",
            "title": "Data Structures Notes",
            "content_type": "markdown",
            "body": "Tuples cannot be modified by item assignment.",
        },
        headers=headers,
    )
    return module


def _create_module(
    client: TestClient,
    headers: dict[str, str],
    course: dict,
    *,
    slug: str,
    title: str,
    position: int = 1,
    section_id: int | None = None,
) -> dict:
    if section_id is None:
        section_id = _create_section(
            client, headers, course, slug=f"sec-{slug}", title=f"Section for {slug}"
        )["id"]
    resp = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section_id, "slug": slug, "title": title, "position": position},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def _create_material(
    client: TestClient,
    headers: dict[str, str],
    course: dict,
    *,
    module_id: int | None,
    slug: str,
) -> dict:
    resp = client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "module_id": module_id,
            "slug": slug,
            "title": slug.replace("-", " ").title(),
            "content_type": "markdown",
            "body": "# Material",
        },
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def _create_assignment(
    client: TestClient,
    headers: dict[str, str],
    course: dict,
    *,
    module_id: int | None,
    slug: str,
) -> dict:
    resp = client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "module_id": module_id,
            "slug": slug,
            "title": slug.replace("-", " ").title(),
            "prompt_body": "Prompt",
        },
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def _create_objective(
    client: TestClient,
    headers: dict[str, str],
    course: dict,
    *,
    module_id: int | None,
    slug: str,
    criteria: list[str] | None = None,
) -> dict:
    # Every objective must carry >=1 mastery criterion; default one so callers that
    # don't care about criteria still create a valid objective.
    if criteria is None:
        criteria = ["Student demonstrates the objective"]
    if module_id is None:
        module_id = _create_module(
            client, headers, course, slug=f"mod-{slug}", title=f"Module for {slug}"
        )["id"]
    body: dict = {
        "module_id": module_id,
        "slug": slug,
        "label": slug.replace("-", " ").title(),
        "criteria": [{"label": label} for label in criteria],
    }
    resp = client.post(
        f"/courses/{course['slug']}/objectives",
        json=body,
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def _insert_exercise(client: TestClient, *, course_run_id: int, module_id: int | None, slug: str) -> None:
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        now = _now_iso()
        con.execute(
            "INSERT INTO exercises"
            " (exercise_uid, slug, course_run_id, module_id, kind, title,"
            " ta_topics_json, objective_ids_json,"
            " created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                f"ex-{slug}",
                slug,
                course_run_id,
                module_id,
                "ta_office_hours",
                slug.replace("-", " ").title(),
                "[]",
                "[]",
                now,
                now,
            ),
        )
        con.commit()
    finally:
        con.close()


def _insert_targeting_exercise(
    client: TestClient,
    *,
    course_run_id: int,
    slug: str,
    objective_slugs: list[str],
    status: str = "available",
    criteria_uids_by_slug: dict[str, list[str]] | None = None,
) -> None:
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        now = _now_iso()
        con.execute(
            "INSERT INTO exercises"
            " (exercise_uid, slug, course_run_id, module_id, kind, title,"
            " ta_topics_json, status, objective_ids_json, objective_criteria_uids_json,"
            " created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                f"ex-{slug}", slug, course_run_id, None, "pair_coding",
                slug.replace("-", " ").title(), "[]", status,
                json.dumps(objective_slugs), json.dumps(criteria_uids_by_slug or {}),
                now, now,
            ),
        )
        con.commit()
    finally:
        con.close()


def test_publish_blocked_until_objectives_covered_or_excluded(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    _create_objective(client, headers, course, module_id=None, slug="covered")
    gap = _create_objective(client, headers, course, module_id=None, slug="gap")

    # No exercise targets either objective yet → publish blocked, lists both.
    resp = client.post(f"/courses/{course['slug']}/publish", headers=headers)
    assert resp.status_code == 409
    blocked = {o["slug"] for o in resp.json()["detail"]["objectives"]}
    assert blocked == {"covered", "gap"}
    assert client.get(f"/courses/{course['slug']}", headers=headers).json()["run"]["published"] is False

    # Cover one objective with an exercise, exclude the other from practice.
    _insert_targeting_exercise(
        client, course_run_id=course["id"], slug="ex-covered", objective_slugs=["covered"]
    )
    client.put(
        f"/courses/{course['slug']}/objectives/{gap['id']}",
        json={"practice_excluded": True},
        headers=headers,
    )

    resp = client.post(f"/courses/{course['slug']}/publish", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["published"] is True
    assert body["published_at"]


def test_create_objective_requires_at_least_one_criterion(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    # An objective with no rubric is narrative only and is rejected at authoring time.
    for criteria in ([], [{"label": "   "}]):
        resp = client.post(
            f"/courses/{course['slug']}/objectives",
            json={"module_id": None, "slug": "no-rubric", "label": "No rubric", "criteria": criteria},
            headers=headers,
        )
        assert resp.status_code == 422
    # Omitting the field entirely is also rejected (not silently zero-criteria).
    resp = client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": None, "slug": "no-rubric", "label": "No rubric"},
        headers=headers,
    )
    assert resp.status_code == 422


def test_update_objective_rejects_emptying_criteria(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(client, headers, course, module_id=None, slug="obj")

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": []},
        headers=headers,
    )
    assert resp.status_code == 422
    # The existing criterion is untouched.
    crits = client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria", headers=headers
    ).json()
    assert len(crits) == 1

    # An update that does not touch criteria still succeeds.
    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"description": "Updated scope"},
        headers=headers,
    )
    assert resp.status_code == 200


def _criteria_of(client: TestClient, headers: dict, course: dict, objective_id: int) -> list[dict]:
    resp = client.get(
        f"/courses/{course['slug']}/objectives/{objective_id}/criteria", headers=headers
    )
    assert resp.status_code == 200
    return resp.json()


def test_editing_one_criterion_leaves_the_others_uids_untouched(client: TestClient) -> None:
    """Rewording one criterion must not re-mint its siblings' uids.

    Exercises target criteria by ``criterion_uid``, so churning an untouched
    criterion's uid silently unlinks it from every exercise that targets it."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="conditionals",
        criteria=["Writes an if check", "Writes if/elif/else", "Explains truthiness"],
    )
    before = _criteria_of(client, headers, course, objective["id"])

    payload = [
        {"criterion_uid": before[0]["criterion_uid"], "label": before[0]["label"]},
        {"criterion_uid": before[1]["criterion_uid"], "label": "Writes any well-formed if check"},
        {"criterion_uid": before[2]["criterion_uid"], "label": before[2]["label"]},
    ]
    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": payload},
        headers=headers,
    )
    assert resp.status_code == 200

    after = _criteria_of(client, headers, course, objective["id"])
    assert [c["criterion_uid"] for c in after] == [c["criterion_uid"] for c in before]
    assert [c["label"] for c in after] == [
        "Writes an if check", "Writes any well-formed if check", "Explains truthiness",
    ]


def test_adding_a_criterion_leaves_the_existing_uids_untouched(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="loops",
        criteria=["Writes a for loop", "Writes a while loop"],
    )
    before = _criteria_of(client, headers, course, objective["id"])

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"criterion_uid": before[0]["criterion_uid"], "label": before[0]["label"]},
                {"criterion_uid": before[1]["criterion_uid"], "label": before[1]["label"]},
                {"label": "Chooses the right loop for the job"},
            ]
        },
        headers=headers,
    )
    assert resp.status_code == 200

    after = _criteria_of(client, headers, course, objective["id"])
    assert [c["criterion_uid"] for c in after[:2]] == [c["criterion_uid"] for c in before]
    assert after[2]["label"] == "Chooses the right loop for the job"
    assert after[2]["criterion_uid"] not in {c["criterion_uid"] for c in before}
    assert [c["position"] for c in after] == [0, 1, 2]


def test_removing_a_criterion_leaves_the_survivors_uids_untouched(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="strings",
        criteria=["Slices a string", "Uses an f-string", "Explains immutability"],
    )
    before = _criteria_of(client, headers, course, objective["id"])

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"criterion_uid": before[0]["criterion_uid"], "label": before[0]["label"]},
                {"criterion_uid": before[2]["criterion_uid"], "label": before[2]["label"]},
            ]
        },
        headers=headers,
    )
    assert resp.status_code == 200

    after = _criteria_of(client, headers, course, objective["id"])
    assert [c["criterion_uid"] for c in after] == [
        before[0]["criterion_uid"], before[2]["criterion_uid"]
    ]
    assert [c["position"] for c in after] == [0, 1]


def test_reordering_by_uid_keeps_uids_and_applies_the_new_order(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="dicts",
        criteria=["Reads a key", "Writes a key"],
    )
    before = _criteria_of(client, headers, course, objective["id"])

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"criterion_uid": before[1]["criterion_uid"], "label": before[1]["label"]},
                {"criterion_uid": before[0]["criterion_uid"], "label": before[0]["label"]},
            ]
        },
        headers=headers,
    )
    assert resp.status_code == 200

    after = _criteria_of(client, headers, course, objective["id"])
    assert [c["criterion_uid"] for c in after] == [
        before[1]["criterion_uid"], before[0]["criterion_uid"]
    ]
    assert [c["label"] for c in after] == ["Writes a key", "Reads a key"]


def test_criteria_payload_without_uids_still_matches_by_label(client: TestClient) -> None:
    """Back-compat: an older client (or a payload built from labels alone) must not
    churn uids just because it omits them."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="legacy",
        criteria=["Alpha", "Beta"],
    )
    before = _criteria_of(client, headers, course, objective["id"])

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": [{"label": "Alpha"}, {"label": "Beta"}, {"label": "Gamma"}]},
        headers=headers,
    )
    assert resp.status_code == 200

    after = _criteria_of(client, headers, course, objective["id"])
    assert [c["criterion_uid"] for c in after[:2]] == [c["criterion_uid"] for c in before]
    assert after[2]["label"] == "Gamma"


def test_unknown_criterion_uid_in_payload_is_treated_as_new(client: TestClient) -> None:
    """A uid from another objective (or a stale one) must never re-key someone
    else's criterion — it creates a fresh row instead."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="sets", criteria=["Builds a set"],
    )
    other = _create_objective(
        client, headers, course, module_id=None, slug="tuples", criteria=["Builds a tuple"],
    )
    foreign_uid = _criteria_of(client, headers, course, other["id"])[0]["criterion_uid"]
    before = _criteria_of(client, headers, course, objective["id"])

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"criterion_uid": before[0]["criterion_uid"], "label": "Builds a set"},
                {"criterion_uid": foreign_uid, "label": "Smuggled in"},
            ]
        },
        headers=headers,
    )
    assert resp.status_code == 200

    after = _criteria_of(client, headers, course, objective["id"])
    assert after[1]["criterion_uid"] != foreign_uid
    # The other objective's criterion is untouched.
    assert _criteria_of(client, headers, course, other["id"])[0]["criterion_uid"] == foreign_uid


def test_editing_a_criterion_keeps_exercise_targeting_intact(client: TestClient) -> None:
    """The whole point: an exercise targeting a criterion subset still targets it
    after an unrelated criterion on the same objective is reworded."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="m1", title="M1")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    before = _criteria_of(client, headers, course, objective["id"])
    targeted_uid = before[0]["criterion_uid"]

    ex = client.post(
        "/exercises",
        json={
            "title": "Branching drill",
            "kind": "pair_coding",
            "course_run_id": course["id"],
            "module_id": module["id"],
            "status": "available",
            "objective_references": [
                {"objective_slug": "branching", "criterion_uids": [targeted_uid]},
            ],
        },
        headers=headers,
    )
    assert ex.status_code == 201, ex.text

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"criterion_uid": before[0]["criterion_uid"], "label": before[0]["label"]},
                {"criterion_uid": before[1]["criterion_uid"], "label": "Writes any if check"},
            ]
        },
        headers=headers,
    )
    assert resp.status_code == 200

    listed = client.get("/exercises?kind=pair_coding", headers=headers).json()
    stored = next(e for e in listed if e["id"] == ex.json()["id"])
    assert stored["objective_references"] == [
        {"objective_slug": "branching", "criterion_uids": [targeted_uid]}
    ]
    # And coverage still sees the second criterion as the only untargeted one.
    coverage = client.get(f"/courses/{course['slug']}/coverage", headers=headers).json()
    entry = next(e for e in coverage["objectives"] if e["objective"]["slug"] == "branching")
    assert [u["criterion_uid"] for u in entry["untargeted_criteria"]] == [
        before[1]["criterion_uid"]
    ]


def _pair_exercise(
    client: TestClient, headers: dict, course: dict, module: dict, **extra
) -> dict:
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": extra.pop("title", "Drill"),
            "course_run_id": course["id"],
            "module_id": module["id"],
            "status": "available",
            **extra,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _reload_exercise(client: TestClient, headers: dict, exercise_id: int) -> dict:
    listed = client.get("/exercises?kind=pair_coding", headers=headers).json()
    return next(e for e in listed if e["id"] == exercise_id)


def test_deleting_a_criterion_prunes_it_from_exercise_targeting(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="m1", title="M1")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    crits = _criteria_of(client, headers, course, objective["id"])
    ex = _pair_exercise(
        client, headers, course, module,
        objective_references=[{
            "objective_slug": "branching",
            "criterion_uids": [crits[0]["criterion_uid"], crits[1]["criterion_uid"]],
        }],
        completion_criterion_uids=[crits[1]["criterion_uid"]],
    )

    # Drop the second criterion entirely.
    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": [
            {"criterion_uid": crits[0]["criterion_uid"], "label": crits[0]["label"]},
        ]},
        headers=headers,
    )
    assert resp.status_code == 200

    stored = _reload_exercise(client, headers, ex["id"])
    assert stored["objective_references"] == [
        {"objective_slug": "branching", "criterion_uids": [crits[0]["criterion_uid"]]}
    ]
    assert stored["completion_criterion_uids"] == []


def test_deleting_the_only_targeted_criterion_unlinks_the_objective(
    client: TestClient,
) -> None:
    """Pruning to an empty subset would mean 'targets every criterion' — a silent
    widening onto criteria the exercise was never built for. It unlinks instead."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="m1", title="M1")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    crits = _criteria_of(client, headers, course, objective["id"])
    ex = _pair_exercise(
        client, headers, course, module,
        objective_references=[{
            "objective_slug": "branching",
            "criterion_uids": [crits[1]["criterion_uid"]],
        }],
    )

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": [
            {"criterion_uid": crits[0]["criterion_uid"], "label": crits[0]["label"]},
        ]},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["pruned_exercises"] == [
        {"id": ex["id"], "title": "Drill", "unlinked_objective_slugs": ["branching"]}
    ]

    stored = _reload_exercise(client, headers, ex["id"])
    assert stored["objective_references"] == []
    # Coverage now reports the gap rather than quietly counting the exercise.
    coverage = client.get(f"/courses/{course['slug']}/coverage", headers=headers).json()
    entry = next(e for e in coverage["objectives"] if e["objective"]["slug"] == "branching")
    assert entry["status"] == "needs_attention"


def test_rewording_a_criterion_prunes_nothing(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="m1", title="M1")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    crits = _criteria_of(client, headers, course, objective["id"])
    ex = _pair_exercise(
        client, headers, course, module,
        objective_references=[{
            "objective_slug": "branching",
            "criterion_uids": [crits[1]["criterion_uid"]],
        }],
    )

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": [
            {"criterion_uid": crits[0]["criterion_uid"], "label": crits[0]["label"]},
            {"criterion_uid": crits[1]["criterion_uid"], "label": "Writes any if check"},
        ]},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["pruned_exercises"] == []

    stored = _reload_exercise(client, headers, ex["id"])
    assert stored["objective_references"] == [
        {"objective_slug": "branching", "criterion_uids": [crits[1]["criterion_uid"]]}
    ]


def test_pruning_does_not_touch_exercises_in_another_course_run(
    client: TestClient,
) -> None:
    """Criterion uids are globally unique, but the sweep is still scoped to the run —
    a cross-run write would be a surprise the manager never asked for."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    other = _create_course_with_slug(client, headers, slug="cs2-fall", title="CS2 Fall")
    module = _create_module(client, headers, course, slug="m1", title="M1")
    other_module = _create_module(client, headers, other, slug="m2", title="M2")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    crits = _criteria_of(client, headers, course, objective["id"])
    # An exercise in the other run that (wrongly, but harmlessly) names the same uid.
    _create_objective(
        client, headers, other, module_id=other_module["id"], slug="branching",
        criteria=["Something else"],
    )
    stray = _pair_exercise(
        client, headers, other, other_module, title="Stray",
        objective_references=[{
            "objective_slug": "branching",
            "criterion_uids": [crits[1]["criterion_uid"]],
        }],
    )

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": [
            {"criterion_uid": crits[0]["criterion_uid"], "label": crits[0]["label"]},
        ]},
        headers=headers,
    )
    assert resp.status_code == 200

    stored = _reload_exercise(client, headers, stray["id"])
    assert stored["objective_references"] == [
        {"objective_slug": "branching", "criterion_uids": [crits[1]["criterion_uid"]]}
    ]


def test_deleting_a_criterion_prunes_ta_topic_scopes(client: TestClient) -> None:
    """TA office hours keep a per-topic scope and derive the exercise-level aggregate
    from it, so the prune has to reach into the topics and re-derive."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="m1", title="M1")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    crits = _criteria_of(client, headers, course, objective["id"])

    def _topic(uid: str, uids: list[str]) -> dict:
        return {
            "uid": uid,
            "question": f"Question for {uid}",
            "objective_references": [
                {"objective_slug": "branching", "criterion_uids": uids}
            ],
            "expected_answers": ["An answer."],
        }

    resp = client.post(
        "/exercises",
        json={
            "kind": "ta_office_hours",
            "title": "Branching hours",
            "course_run_id": course["id"],
            "module_id": module["id"],
            "status": "available",
            "ta_topics": [
                _topic("both", [crits[0]["criterion_uid"], crits[1]["criterion_uid"]]),
                _topic("second-only", [crits[1]["criterion_uid"]]),
            ],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    ex_id = resp.json()["id"]

    put = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": [
            {"criterion_uid": crits[0]["criterion_uid"], "label": crits[0]["label"]},
        ]},
        headers=headers,
    )
    assert put.status_code == 200

    listed = client.get("/exercises?kind=ta_office_hours", headers=headers).json()
    stored = next(e for e in listed if e["id"] == ex_id)
    topics = stored["ta_topics"]
    assert topics[0]["objective_references"] == [
        {"objective_slug": "branching", "criterion_uids": [crits[0]["criterion_uid"]]}
    ]
    # The second topic targeted only the deleted criterion. Its reference goes rather
    # than collapsing to "the whole objective", but the question survives.
    assert topics[1]["objective_references"] == []
    assert topics[1]["question"] == "Question for second-only"
    # The aggregate is re-derived from the pruned topics, not patched independently.
    assert stored["objective_references"] == [
        {"objective_slug": "branching", "criterion_uids": [crits[0]["criterion_uid"]]}
    ]


def test_deleting_a_criterion_unsticks_a_students_objective(client: TestClient) -> None:
    """End to end: the manager drops the criterion a student was stuck on, and the
    student's objective settles to mastered instead of sitting at partial forever."""
    headers = _manager_headers(client)
    _user_headers(client)  # creates the student
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="m1", title="M1")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    crits = _criteria_of(client, headers, course, objective["id"])

    evidence_repo = client.app.state.evidence_repo
    state_service = client.app.state.learning_state_service
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        student_id = con.execute(
            "SELECT id FROM users WHERE username = 'regular'"
        ).fetchone()[0]
    finally:
        con.close()

    async def _seed_and_derive() -> str:
        for uid, crit, status in (
            ("ev-mastered", crits[0], "mastered"),
            ("ev-stuck", crits[1], "partial"),
        ):
            await evidence_repo.append_event(
                event_uid=uid,
                user_id=str(student_id),
                course_run_id=course["id"],
                objective_id=objective["id"],
                criterion_id=None if crit is None else _criterion_row_id(
                    client, crit["criterion_uid"]
                ),
                exercise_id=None,
                conv_id=f"conv-{uid}",
                session_id=f"session-{uid}",
                status=status,
                evidence_kind="student_statement",
                evidence_excerpt="excerpt",
                interpretation="interpretation",
                confidence="high",
            )
        await state_service.derive_for_student(
            user_id=str(student_id), course_run_id=course["id"]
        )
        state = await evidence_repo.get_objective_state(
            user_id=str(student_id),
            course_run_id=course["id"],
            objective_id=objective["id"],
        )
        return state.current_status

    assert _run(_seed_and_derive()) == "partial"

    resp = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": [
            {"criterion_uid": crits[0]["criterion_uid"], "label": crits[0]["label"]},
        ]},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    # The manager is told their edit reached a student's record.
    assert resp.json()["resettled_students"] == 1

    async def _read_state():
        return await evidence_repo.get_objective_state(
            user_id=str(student_id),
            course_run_id=course["id"],
            objective_id=objective["id"],
        )

    assert _run(_read_state()).current_status == "mastered"


def _run(coro):
    """Drive a coroutine on the *existing* loop.

    ``asyncio.run`` would create and then close a fresh loop, orphaning the aiosqlite
    connections the test app opened on the current one — which breaks every later test
    in the session, not this one.
    """
    return asyncio.get_event_loop().run_until_complete(coro)


def _criterion_row_id(client: TestClient, criterion_uid: str) -> int:
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        return con.execute(
            "SELECT id FROM objective_mastery_criteria WHERE criterion_uid = ?",
            (criterion_uid,),
        ).fetchone()[0]
    finally:
        con.close()


def test_criteria_delete_impact_counts_students_and_exercises(client: TestClient) -> None:
    """The preview behind the confirmation step. It must report the same thing the save
    would do — and change nothing itself."""
    headers = _manager_headers(client)
    _user_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="m1", title="M1")
    objective = _create_objective(
        client, headers, course, module_id=module["id"], slug="branching",
        criteria=["Writes an if check", "Writes if/elif/else"],
    )
    crits = _criteria_of(client, headers, course, objective["id"])
    doomed = crits[1]["criterion_uid"]
    # One exercise loses its only targeted criterion, one merely gets tidied.
    _pair_exercise(
        client, headers, course, module, title="Elif drill",
        objective_references=[{"objective_slug": "branching", "criterion_uids": [doomed]}],
    )
    _pair_exercise(
        client, headers, course, module, title="Both drill",
        objective_references=[{
            "objective_slug": "branching",
            "criterion_uids": [crits[0]["criterion_uid"], doomed],
        }],
    )

    evidence_repo = client.app.state.evidence_repo
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        student_id = con.execute(
            "SELECT id FROM users WHERE username = 'regular'"
        ).fetchone()[0]
    finally:
        con.close()

    async def _seed():
        await evidence_repo.append_event(
            event_uid="ev-1", user_id=str(student_id), course_run_id=course["id"],
            objective_id=objective["id"],
            criterion_id=_criterion_row_id(client, doomed), exercise_id=None,
            conv_id="conv-1", session_id="session-1", status="partial",
            evidence_kind="student_statement", evidence_excerpt="x",
            interpretation="y", confidence="high",
        )
    _run(_seed())

    resp = client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria-delete-impact",
        params={"criterion_uids": [doomed]},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json() == {
        "students": 1,
        "exercises": 2,
        "unlinked_exercises": 1,
        "unlinked_exercise_titles": ["Elif drill"],
    }

    # Purely a preview: the criterion, its evidence and the exercises are all intact.
    assert len(_criteria_of(client, headers, course, objective["id"])) == 2

    async def _still_there():
        return await evidence_repo.list_events(user_id=str(student_id))
    assert len(_run(_still_there())) == 1


def test_criteria_delete_impact_is_zero_when_nothing_is_removed(
    client: TestClient,
) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="branching", criteria=["A"],
    )
    resp = client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria-delete-impact",
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json() == {
        "students": 0, "exercises": 0, "unlinked_exercises": 0,
        "unlinked_exercise_titles": [],
    }


def test_criteria_delete_impact_ignores_a_uid_from_another_objective(
    client: TestClient,
) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    objective = _create_objective(
        client, headers, course, module_id=None, slug="branching", criteria=["A"],
    )
    other = _create_objective(
        client, headers, course, module_id=None, slug="loops", criteria=["B"],
    )
    foreign = _criteria_of(client, headers, course, other["id"])[0]["criterion_uid"]

    resp = client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria-delete-impact",
        params={"criterion_uids": [foreign]},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["students"] == 0


def test_coverage_endpoint_reports_per_objective_status(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    _create_objective(client, headers, course, module_id=None, slug="covered")
    _create_objective(client, headers, course, module_id=None, slug="gap")
    excluded = _create_objective(client, headers, course, module_id=None, slug="excluded")
    _insert_targeting_exercise(
        client, course_run_id=course["id"], slug="ex-covered", objective_slugs=["covered"]
    )
    client.put(
        f"/courses/{course['slug']}/objectives/{excluded['id']}",
        json={"practice_excluded": True},
        headers=headers,
    )

    resp = client.get(f"/courses/{course['slug']}/coverage", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    status_by_slug = {e["objective"]["slug"]: e["status"] for e in body["objectives"]}
    assert status_by_slug == {
        "covered": "covered",
        "gap": "needs_attention",
        "excluded": "excluded",
    }
    assert body["ready"] is False  # the "gap" objective still needs attention


def test_coverage_endpoint_includes_objective_criteria(client: TestClient) -> None:
    headers = _manager_headers(client)
    criteria = [
        {"label": "Identify tuple type"},
        {"label": "Predict TypeError"},
    ]
    course, _module, candidate = _seed_candidate_with_criteria(client, headers, criteria)
    client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/approve",
        headers=headers,
    )

    resp = client.get(f"/courses/{course['slug']}/coverage", headers=headers)
    assert resp.status_code == 200
    entry = next(
        e for e in resp.json()["objectives"] if e["objective"]["slug"] == "tuple-mutability"
    )
    assert [c["label"] for c in entry["criteria"]] == [
        "Identify tuple type",
        "Predict TypeError",
    ]
    assert [c["position"] for c in entry["criteria"]] == [0, 1]
    assert "criterion_uid" in entry["criteria"][0]
    # visible_to_persona was removed — it must not surface in the criterion payload.
    assert "visible_to_persona" not in entry["criteria"][0]


def _approve_tuple_candidate(client: TestClient, headers: dict[str, str]):
    """Seed + approve the two-criterion tuple candidate; return (course, criterion_uids)."""
    criteria = [
        {"label": "Identify tuple type"},
        {"label": "Predict TypeError"},
    ]
    course, _module, candidate = _seed_candidate_with_criteria(client, headers, criteria)
    client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/approve",
        headers=headers,
    )
    entry = next(
        e
        for e in client.get(f"/courses/{course['slug']}/coverage", headers=headers).json()[
            "objectives"
        ]
        if e["objective"]["slug"] == "tuple-mutability"
    )
    uids = [c["criterion_uid"] for c in entry["criteria"]]
    return course, uids


def test_coverage_flags_criteria_targeted_by_no_exercise(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, uids = _approve_tuple_candidate(client, headers)
    # An exercise that targets only the first criterion leaves the second untargeted.
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-partial",
        objective_slugs=["tuple-mutability"],
        criteria_uids_by_slug={"tuple-mutability": [uids[0]]},
    )

    body = client.get(f"/courses/{course['slug']}/coverage", headers=headers).json()
    entry = next(e for e in body["objectives"] if e["objective"]["slug"] == "tuple-mutability")
    # An untargeted criterion can never be mastered, so the objective is only
    # partly covered — a publish blocker, not a warning.
    assert entry["status"] == "partly_covered"
    assert entry["untargeted_criteria"] == [
        {"criterion_uid": uids[1], "label": "Predict TypeError"}
    ]
    assert body["criteria_gap_count"] == 1
    assert body["ready"] is False


def test_coverage_no_criteria_gap_when_exercise_targets_whole_objective(
    client: TestClient,
) -> None:
    headers = _manager_headers(client)
    course, _uids = _approve_tuple_candidate(client, headers)
    # No criteria subset ⇒ the exercise targets every criterion; no gap reported.
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-whole",
        objective_slugs=["tuple-mutability"],
    )

    body = client.get(f"/courses/{course['slug']}/coverage", headers=headers).json()
    entry = next(e for e in body["objectives"] if e["objective"]["slug"] == "tuple-mutability")
    assert entry["untargeted_criteria"] == []
    assert body["criteria_gap_count"] == 0


def test_coverage_criteria_gap_ignores_archived_exercises(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, uids = _approve_tuple_candidate(client, headers)
    # Active exercise targets the first criterion; an archived one targets the second.
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-active",
        objective_slugs=["tuple-mutability"],
        criteria_uids_by_slug={"tuple-mutability": [uids[0]]},
    )
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-archived",
        objective_slugs=["tuple-mutability"],
        status="archived",
        criteria_uids_by_slug={"tuple-mutability": [uids[1]]},
    )

    body = client.get(f"/courses/{course['slug']}/coverage", headers=headers).json()
    entry = next(e for e in body["objectives"] if e["objective"]["slug"] == "tuple-mutability")
    # The archived exercise's coverage of the second criterion does not count.
    assert entry["untargeted_criteria"] == [
        {"criterion_uid": uids[1], "label": "Predict TypeError"}
    ]


def test_publish_blocked_by_criterion_no_exercise_targets(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, uids = _approve_tuple_candidate(client, headers)
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-partial",
        objective_slugs=["tuple-mutability"],
        criteria_uids_by_slug={"tuple-mutability": [uids[0]]},
    )
    # The objective has an exercise, but one criterion is targeted by none of them —
    # a permanent mastery blocker, so publish is refused just as for no exercise at all.
    resp = client.post(f"/courses/{course['slug']}/publish", headers=headers)
    assert resp.status_code == 409
    blocked = resp.json()["detail"]["objectives"]
    assert [o["slug"] for o in blocked] == ["tuple-mutability"]
    assert blocked[0]["reason"] == "untargeted_criteria"
    assert client.get(f"/courses/{course['slug']}", headers=headers).json()["run"][
        "published"
    ] is False

    # Targeting the remaining criterion clears the block.
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-rest",
        objective_slugs=["tuple-mutability"],
        criteria_uids_by_slug={"tuple-mutability": [uids[1]]},
    )
    resp = client.post(f"/courses/{course['slug']}/publish", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["published"] is True


def test_publish_block_reason_distinguishes_uncovered_from_partly_covered(
    client: TestClient,
) -> None:
    headers = _manager_headers(client)
    course, uids = _approve_tuple_candidate(client, headers)
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-partial",
        objective_slugs=["tuple-mutability"],
        criteria_uids_by_slug={"tuple-mutability": [uids[0]]},
    )
    _create_objective(client, headers, course, module_id=None, slug="gap")

    resp = client.post(f"/courses/{course['slug']}/publish", headers=headers)
    assert resp.status_code == 409
    reason_by_slug = {o["slug"]: o["reason"] for o in resp.json()["detail"]["objectives"]}
    assert reason_by_slug == {
        "tuple-mutability": "untargeted_criteria",
        "gap": "no_exercises",
    }


def test_excluded_objective_with_untargeted_criteria_does_not_block_publish(
    client: TestClient,
) -> None:
    """Exclusion is the manager's explicit "no exercise needed here" — it outranks
    the criterion-level check, which otherwise re-blocks the objective forever."""
    headers = _manager_headers(client)
    course, uids = _approve_tuple_candidate(client, headers)
    objective = next(
        o
        for o in client.get(f"/courses/{course['slug']}/objectives", headers=headers).json()
        if o["slug"] == "tuple-mutability"
    )
    _insert_targeting_exercise(
        client,
        course_run_id=course["id"],
        slug="ex-partial",
        objective_slugs=["tuple-mutability"],
        criteria_uids_by_slug={"tuple-mutability": [uids[0]]},
    )
    client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"practice_excluded": True},
        headers=headers,
    )

    body = client.get(f"/courses/{course['slug']}/coverage", headers=headers).json()
    entry = next(e for e in body["objectives"] if e["objective"]["slug"] == "tuple-mutability")
    assert entry["status"] == "excluded"
    assert body["ready"] is True
    assert client.post(f"/courses/{course['slug']}/publish", headers=headers).status_code == 200


def test_update_objective_sets_practice_excluded(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    obj = _create_objective(client, headers, course, module_id=None, slug="not-suited")

    updated = client.put(
        f"/courses/{course['slug']}/objectives/{obj['id']}",
        json={"practice_excluded": True},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["practice_excluded"] is True


def test_course_routes_require_manager_role(client: TestClient) -> None:
    headers = _user_headers(client)

    resp = client.get("/courses", headers=headers)

    assert resp.status_code == 403


def test_manager_can_create_update_and_read_course_records(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    section = _create_section(client, headers, course)
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "week-01", "title": "Week 1", "position": 1},
        headers=headers,
    ).json()
    material = client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "module_id": module["id"],
            "slug": "lists-notes",
            "title": "Lists Notes",
            "content_type": "markdown",
            "body": "# Lists\nPreserve this body.",
            "available_from": "2026-05-10T11:00:00+00:00",
        },
        headers=headers,
    ).json()
    assignment = client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "module_id": module["id"],
            "slug": "lists-hw",
            "title": "Lists HW",
            "prompt_body": "Practice lists",
            "solution_body": "Use append.",
            "release_at": "2026-05-10T11:00:00+00:00",
            "due_at": "2026-05-12T12:00:00+00:00",
            "solution_visible_from": "2026-05-13T12:00:00+00:00",
            "pre_due_help_policy": "hints_only",
            "post_due_help_policy": "worked_examples",
        },
        headers=headers,
    ).json()
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "list-mutation",
            "label": "List mutation",
            "criteria": [{"label": "Explains append side effects"}],
        },
        headers=headers,
    ).json()

    update = client.put(
        f"/courses/{course['slug']}/materials/{material['id']}",
        json={"title": "Lists Notes Updated"},
        headers=headers,
    )
    detail = client.get(f"/courses/{course['slug']}", headers=headers)

    assert update.status_code == 200
    assert detail.status_code == 200
    data = detail.json()
    assert data["run"]["title"] == "CS1 Spring"
    assert data["materials"][0]["body"] == "# Lists\nPreserve this body."
    assert data["materials"][0]["title"] == "Lists Notes Updated"
    assert data["assignments"][0]["due_at"] == "2026-05-12T12:00:00+00:00"
    assert data["assignments"][0]["pre_due_help_policy"] == "hints_only"
    assert data["objectives"][0]["slug"] == objective["slug"]
    assert assignment["solution_body"] == "Use append."


def test_material_content_type_must_be_supported(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    resp = client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "slug": "pdf-notes",
            "title": "PDF Notes",
            "content_type": "pdf",
            "body": "not supported",
        },
        headers=headers,
    )

    assert resp.status_code == 422


def test_delete_course_run_returns_204(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="week-01", title="Week 1")
    _create_material(client, headers, course, module_id=module["id"], slug="week-01-notes")
    _create_assignment(client, headers, course, module_id=module["id"], slug="week-01-hw")
    _create_objective(client, headers, course, module_id=module["id"], slug="week-01-objective")
    _insert_exercise(
        client,
        course_run_id=course["id"],
        module_id=module["id"],
        slug="week-01-exercise",
    )

    resp = client.delete(f"/courses/{course['slug']}", headers=headers)
    detail = client.get(f"/courses/{course['slug']}", headers=headers)

    assert resp.status_code == 204
    assert detail.status_code == 404


def test_delete_course_run_removes_exercise_data_files_from_disk(client: TestClient) -> None:
    """Data-file bytes live on disk, not in SQLite, so nothing in the SQL cascade
    can reach them. Left behind they are unreferenced forever — the exercise id
    that named their directory is gone."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="week-01", title="Week 1")
    _insert_exercise(client, course_run_id=course["id"], module_id=module["id"], slug="ex-files")

    store = client.app.state.exercise_file_store
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        exercise_id = con.execute(
            "SELECT id FROM exercises WHERE slug = 'ex-files'"
        ).fetchone()[0]
    finally:
        con.close()
    data_dir = store.dir_for(exercise_id)
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "input.csv").write_text("a,b\n1,2\n")

    resp = client.delete(f"/courses/{course['slug']}", headers=headers)

    assert resp.status_code == 204
    assert not data_dir.exists()


def test_delete_course_run_404_for_unknown_slug(client: TestClient) -> None:
    headers = _manager_headers(client)

    resp = client.delete("/courses/does-not-exist", headers=headers)

    assert resp.status_code == 404


def test_delete_course_run_requires_manager(client: TestClient) -> None:
    manager_headers = _manager_headers(client)
    user_headers = _user_headers(client)
    course = _create_course(client, manager_headers)

    resp = client.delete(f"/courses/{course['slug']}", headers=user_headers)

    assert resp.status_code == 403


def test_delete_module_404_when_module_in_other_run(client: TestClient) -> None:
    headers = _manager_headers(client)
    course_a = _create_course_with_slug(client, headers, slug="course-a", title="Course A")
    course_b = _create_course_with_slug(client, headers, slug="course-b", title="Course B")
    module_a = _create_module(client, headers, course_a, slug="week-a", title="Week A")

    resp = client.delete(
        f"/courses/{course_b['slug']}/modules/{module_a['id']}",
        headers=headers,
    )

    assert resp.status_code == 404


def test_delete_module_returns_204_and_leaves_sibling_module(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module_a = _create_module(client, headers, course, slug="week-a", title="Week A")
    module_b = _create_module(client, headers, course, slug="week-b", title="Week B", position=2)
    _create_material(client, headers, course, module_id=module_a["id"], slug="notes-a")
    _create_material(client, headers, course, module_id=module_b["id"], slug="notes-b")

    resp = client.delete(
        f"/courses/{course['slug']}/modules/{module_a['id']}",
        headers=headers,
    )
    detail = client.get(f"/courses/{course['slug']}", headers=headers)

    assert resp.status_code == 204
    assert detail.status_code == 200
    assert [m["slug"] for m in detail.json()["modules"]] == ["week-b"]
    assert [m["slug"] for m in detail.json()["materials"]] == ["notes-b"]


def test_section_and_module_language_round_trip(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    # Section language defaults to python when omitted.
    default_section = _create_section(client, headers, course, slug="sec-default", title="Default")
    assert default_section["language"] == "python"

    # Section can be created with an explicit language.
    bash_section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "sec-bash", "title": "Shell", "language": "bash"},
        headers=headers,
    )
    assert bash_section.status_code == 201
    assert bash_section.json()["language"] == "bash"

    # Module language defaults to None (inherit section) and can override.
    inheriting = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": bash_section.json()["id"], "slug": "m-inherit", "title": "Inherit"},
        headers=headers,
    )
    assert inheriting.json()["language"] is None

    override = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": bash_section.json()["id"], "slug": "m-py", "title": "Py", "language": "python"},
        headers=headers,
    )
    assert override.json()["language"] == "python"

    # Updates round-trip.
    upd_section = client.put(
        f"/courses/{course['slug']}/sections/{default_section['id']}",
        json={"language": "bash"},
        headers=headers,
    )
    assert upd_section.json()["language"] == "bash"

    upd_module = client.put(
        f"/courses/{course['slug']}/modules/{inheriting.json()['id']}",
        json={"language": "bash"},
        headers=headers,
    )
    assert upd_module.json()["language"] == "bash"


def test_section_language_rejects_unsupported_value(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    resp = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "sec-x", "title": "X", "language": "ruby"},
        headers=headers,
    )
    assert resp.status_code == 422


def test_update_module_renames_title_and_slug(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="week-a", title="Week A")

    resp = client.put(
        f"/courses/{course['slug']}/modules/{module['id']}",
        json={"slug": "intro-to-tuples", "title": "Intro to Tuples"},
        headers=headers,
    )

    assert resp.status_code == 200
    assert resp.json()["slug"] == "intro-to-tuples"
    assert resp.json()["title"] == "Intro to Tuples"


def test_update_module_duplicate_slug_returns_409_with_guidance(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    _create_module(client, headers, course, slug="week-a", title="Week A")
    module_b = _create_module(client, headers, course, slug="week-b", title="Week B", position=2)

    resp = client.put(
        f"/courses/{course['slug']}/modules/{module_b['id']}",
        json={"slug": "week-a"},
        headers=headers,
    )

    assert resp.status_code == 409
    assert resp.json()["detail"] == (
        "Module slug already exists. Rename to a unique slug."
    )


def test_delete_impact_returns_child_counts(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module_a = _create_module(client, headers, course, slug="week-a", title="Week A")
    module_b = _create_module(client, headers, course, slug="week-b", title="Week B", position=2)
    _create_material(client, headers, course, module_id=module_a["id"], slug="notes-a")
    _create_material(client, headers, course, module_id=module_b["id"], slug="notes-b")
    _create_material(client, headers, course, module_id=None, slug="notes-run")
    _create_assignment(client, headers, course, module_id=module_a["id"], slug="hw-a")
    _create_objective(client, headers, course, module_id=module_a["id"], slug="objective-a")
    _insert_exercise(client, course_run_id=course["id"], module_id=module_a["id"], slug="exercise-a")
    _insert_exercise(client, course_run_id=course["id"], module_id=None, slug="exercise-run")

    resp = client.get(f"/courses/{course['slug']}/delete-impact", headers=headers)

    assert resp.status_code == 200
    assert resp.json() == {
        "modules": 2,
        "materials": 3,
        "assignments": 1,
        "objectives": 1,
        "exercises": 2,
    }


def test_module_delete_impact_returns_scoped_child_counts(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module_a = _create_module(client, headers, course, slug="week-a", title="Week A")
    module_b = _create_module(client, headers, course, slug="week-b", title="Week B", position=2)
    _create_material(client, headers, course, module_id=module_a["id"], slug="notes-a-1")
    _create_material(client, headers, course, module_id=module_a["id"], slug="notes-a-2")
    _create_material(client, headers, course, module_id=module_b["id"], slug="notes-b")
    _create_assignment(client, headers, course, module_id=module_a["id"], slug="hw-a")
    _create_objective(client, headers, course, module_id=module_a["id"], slug="objective-a")
    _insert_exercise(client, course_run_id=course["id"], module_id=module_a["id"], slug="exercise-a")
    _insert_exercise(client, course_run_id=course["id"], module_id=module_b["id"], slug="exercise-b")

    resp = client.get(
        f"/courses/{course['slug']}/modules/{module_a['id']}/delete-impact",
        headers=headers,
    )

    assert resp.status_code == 200
    assert resp.json() == {
        "materials": 2,
        "assignments": 1,
        "objectives": 1,
        "exercises": 1,
    }


def test_debug_visibility_returns_hidden_reasons_and_locked_solution(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "slug": "future-notes",
            "title": "Future Notes",
            "content_type": "text",
            "body": "later",
            "available_from": "2026-05-11T12:00:00+00:00",
        },
        headers=headers,
    )
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "future-hw",
            "title": "Future HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret",
            "release_at": "2026-05-11T12:00:00+00:00",
            "solution_visible_from": "2026-05-12T12:00:00+00:00",
        },
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/debug/visibility?at=2026-05-10T12:00:00+00:00",
        headers=headers,
    )

    assert resp.status_code == 200
    data = resp.json()
    assert data["materials"][0]["visible"] is False
    assert data["materials"][0]["reason"] == "before_available_from"
    assert data["assignments"][0]["visible"] is False
    assert data["assignments"][0]["solution_visible"] is False
    assert data["assignments"][0]["solution_body"] == "Secret"


def test_locked_assignment_solution_withheld_from_student_context(client: TestClient) -> None:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    manager_headers = _manager_headers(client)
    user_headers = _user_headers(client)
    course = _create_course(client, manager_headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "locked-hw",
            "title": "Locked HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret solution",
            "release_at": (now - timedelta(days=2)).isoformat(),
            "solution_visible_from": (now + timedelta(days=2)).isoformat(),
        },
        headers=manager_headers,
    )

    locked = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/context",
        headers=user_headers,
    )
    debug = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/debug",
        headers=manager_headers,
    )

    assert locked.status_code == 200
    assert locked.json()["solution_body"] is None
    assert locked.json()["solution_locked_reason"] == "before_solution_visible_from"
    assert debug.status_code == 200
    assert debug.json()["solution_body"] == "Secret solution"
    assert debug.json()["solution_visible"] is False


def test_student_cannot_time_travel_to_locked_solution(client: TestClient) -> None:
    """A non-manager passing a future ``at`` must not unlock the solution."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    manager_headers = _manager_headers(client)
    user_headers = _user_headers(client)
    course = _create_course(client, manager_headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "locked-hw",
            "title": "Locked HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret solution",
            "release_at": (now - timedelta(days=2)).isoformat(),
            "solution_visible_from": (now + timedelta(days=2)).isoformat(),
        },
        headers=manager_headers,
    )

    future = (now + timedelta(days=30)).isoformat()
    resp = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/context?at={future}",
        headers=user_headers,
    )

    assert resp.status_code == 200
    assert resp.json()["solution_body"] is None
    assert resp.json()["solution_visible"] is False


def test_manager_at_param_still_previews_future_solution(client: TestClient) -> None:
    """Managers keep the ``at`` preview on the context route."""
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    manager_headers = _manager_headers(client)
    course = _create_course(client, manager_headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "locked-hw",
            "title": "Locked HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret solution",
            "release_at": (now - timedelta(days=2)).isoformat(),
            "solution_visible_from": (now + timedelta(days=2)).isoformat(),
        },
        headers=manager_headers,
    )

    future = (now + timedelta(days=30)).isoformat()
    resp = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/context?at={future}",
        headers=manager_headers,
    )

    assert resp.status_code == 200
    assert resp.json()["solution_visible"] is True
    assert resp.json()["solution_body"] == "Secret solution"


def test_assignment_context_includes_solution_after_visible_from(client: TestClient) -> None:
    from datetime import datetime, timedelta, timezone

    now = datetime.now(timezone.utc)
    manager_headers = _manager_headers(client)
    user_headers = _user_headers(client)
    course = _create_course(client, manager_headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "released-hw",
            "title": "Released HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret solution",
            "release_at": (now - timedelta(days=2)).isoformat(),
            "solution_visible_from": (now - timedelta(days=1)).isoformat(),
        },
        headers=manager_headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/assignments/released-hw/context",
        headers=user_headers,
    )

    assert resp.status_code == 200
    assert resp.json()["solution_visible"] is True
    assert resp.json()["solution_body"] == "Secret solution"


def test_debug_mentor_tool_preview_explains_withheld_assignment_content(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "locked-hw",
            "title": "Locked HW",
            "prompt_body": "Solve it",
            "solution_body": "Do the secret thing",
            "release_at": "2026-05-09T12:00:00+00:00",
            "solution_visible_from": "2026-05-12T12:00:00+00:00",
        },
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/debug/mentor-tools"
        "?user_id=alice&assignment_slug=locked-hw&at=2026-05-10T12:00:00+00:00",
        headers=headers,
    )

    assert resp.status_code == 200
    assignment = resp.json()["assignment_context"]
    # The preview shows what the mentor receives: the locked solution is withheld
    # from what the student may see, but the mentor reads it to guide them.
    assert assignment["solution_body"] is None
    assert assignment["solution_locked_reason"] == "before_solution_visible_from"
    assert {
        "field": "solution_body",
        "reason": "before_solution_visible_from",
    } in assignment["withheld_content"]
    assert assignment["mentor_only_solution"] == {"body": "Do the secret thing"}


def test_debug_mentor_course_context_returns_only_date_visible_material(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "slug": "visible-notes",
            "title": "Visible Notes",
            "content_type": "text",
            "body": "Visible body",
            "available_from": "2026-05-09T12:00:00+00:00",
        },
        headers=headers,
    )
    client.post(
        f"/courses/{course['slug']}/materials",
        json={
            "slug": "future-notes",
            "title": "Future Notes",
            "content_type": "text",
            "body": "Future body",
            "available_from": "2026-05-12T12:00:00+00:00",
        },
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/debug/mentor-tools?at=2026-05-10T12:00:00+00:00",
        headers=headers,
    )

    assert resp.status_code == 200
    context = resp.json()["course_context"]
    assert [item["slug"] for item in context["materials"]] == ["visible-notes"]
    # Material bodies are deliberately omitted from the mentor-facing payload.
    assert "Visible body" not in resp.text
    assert "Future body" not in resp.text
    assert "get_objective_summary" in context["withheld_content_summary"]


def test_manager_can_export_preview_and_import_course_package(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    section = _create_section(client, headers, course, slug="unit-pkg", title="Unit Pkg")
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "week-03", "title": "Week 3", "position": 3},
        headers=headers,
    ).json()
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "module_id": module["id"],
            "slug": "tuples-hw",
            "title": "Tuples HW",
            "prompt_body": "Solve",
            "solution_body": "Secret",
            "pre_due_help_policy": "hints_only",
            "post_due_help_policy": "worked_examples",
        },
        headers=headers,
    )

    export = client.get(f"/courses/{course['slug']}/package", headers=headers)
    assert export.status_code == 200
    with zipfile.ZipFile(io.BytesIO(export.content)) as zf:
        assert "course.json" in zf.namelist()
        assert "assignments/tuples-hw.solution.md" in zf.namelist()

    payload = {
        "package_base64": base64.b64encode(export.content).decode("ascii"),
        "target_slug": "cs1-fall",
        "target_title": "CS1 Fall",
    }
    preview = client.post("/courses/packages/preview", json=payload, headers=headers)
    imported = client.post("/courses/packages/import", json=payload, headers=headers)

    assert preview.status_code == 200
    assert preview.json()["valid"] is True
    assert {"kind": "module", "slug": "week-03"} in preview.json()["creates"]
    assert imported.status_code == 200
    detail = client.get("/courses/cs1-fall", headers=headers).json()
    assert detail["assignments"][0]["solution_body"] == "Secret"
    assert detail["assignments"][0]["pre_due_help_policy"] == "hints_only"


def test_manager_can_trigger_and_review_objective_candidates(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    class FakeExtractionService:
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str, triggered_by_user_id: int | None = None):
            assert course_run_slug == course["slug"]
            assert module_slug == module["slug"]
            repo = client.app.state.course_repo
            run = await repo.get_run_by_slug(course_run_slug)
            audit = await client.app.state.pipeline_audit_repo.create_log(
                audit_uid="aud-objectives",
                pipeline_name="course_objective_extraction",
                entity_type="course_module",
                entity_id=f"{course_run_slug}/{module_slug}",
                model="claude-test",
                label="course_objective_extraction",
                rendered_prompt="Rendered extraction prompt",
                input_json={"module": {"slug": module_slug}},
                output_config_json={"format": {"type": "json_schema"}},
                raw_output='{"objectives":[]}',
                parsed_output_json={"objectives": []},
                status="succeeded",
                duration_ms=12,
            )
            return [
                await repo.create_objective_candidate(
                    candidate_uid="cand-tuple-mutability",
                    course_run_id=run.id,
                    module_id=module["id"],
                    slug="tuple-mutability",
                    label="Tuple mutability",
                    description="Explain tuple immutability.",
                    criteria=[
                        {"label": "Predict tuple item assignment raises TypeError."}
                    ],
                    source_material_slugs=["week-03-data-structures-notes"],
                    rationale="The notes contrast mutable and immutable sequence types.",
                    audit_log_id=audit.id,
                )
            ]

    client.app.state.objective_extraction_service = FakeExtractionService()

    triggered = client.post(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-extraction",
        headers=headers,
    )
    listed = client.get(
        f"/courses/{course['slug']}/objective-candidates?module_id={module['id']}",
        headers=headers,
    )
    debug = client.get(
        f"/courses/{course['slug']}/objective-candidates/{triggered.json()[0]['id']}/debug",
        headers=headers,
    )

    assert triggered.status_code == 201
    assert triggered.json()[0]["label"] == "Tuple mutability"
    assert listed.status_code == 200
    assert listed.json()[0]["source_material_slugs"] == ["week-03-data-structures-notes"]
    assert debug.status_code == 200
    assert debug.json()["audit_log"]["rendered_prompt"] == "Rendered extraction prompt"
    assert debug.json()["candidate"]["status"] == "pending"


def test_subsumed_reconciliation_findings_hidden_from_manager(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    reconciliation = [
        {
            "kind": "instructor_objective_unsupported",
            "instructor_label": "List comprehensions",
            "unified_slug": "tuple-mutability",
            "note": "Mentioned in a heading only.",
        },
        {
            "kind": "instructor_objective_subsumed",
            "instructor_label": "Understand how to interact with a terminal",
            "unified_slug": "tuple-mutability",
            "note": "Adequately covered; folded into the terminal objective.",
        },
    ]

    class FakeExtractionService:
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str, triggered_by_user_id: int | None = None):
            repo = client.app.state.course_repo
            run = await repo.get_run_by_slug(course_run_slug)
            audit = await client.app.state.pipeline_audit_repo.create_log(
                audit_uid="aud-recon",
                pipeline_name="course_objective_extraction",
                entity_type="course_module",
                entity_id=f"{course_run_slug}/{module_slug}",
                model="claude-test",
                label="course_objective_extraction",
                rendered_prompt="prompt",
                input_json={},
                output_config_json={},
                raw_output="{}",
                parsed_output_json={"objectives": [], "reconciliation": reconciliation},
                status="succeeded",
                duration_ms=1,
            )
            return [
                await repo.create_objective_candidate(
                    candidate_uid="cand-tuple-mutability",
                    course_run_id=run.id,
                    module_id=module["id"],
                    slug="tuple-mutability",
                    label="Tuple mutability",
                    description="Explain tuple immutability.",
                    criteria=[{"label": "Predict tuple item assignment raises TypeError."}],
                    source_material_slugs=[],
                    rationale="rationale",
                    audit_log_id=audit.id,
                )
            ]

    client.app.state.objective_extraction_service = FakeExtractionService()
    client.post(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-extraction",
        headers=headers,
    )

    findings = client.get(
        f"/courses/{course['slug']}/objective-candidates/findings?module_id={module['id']}",
        headers=headers,
    )

    assert findings.status_code == 200
    kinds = [f["kind"] for f in findings.json()]
    assert "instructor_objective_unsupported" in kinds
    assert "instructor_objective_subsumed" not in kinds


def test_objective_extraction_route_returns_conflict_when_module_pipeline_running(
    client: TestClient,
) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    class FakeExtractionService:
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str, triggered_by_user_id: int | None = None):
            raise ObjectiveExtractionAlreadyRunning(
                "Objective extraction is already running for this module."
            )

    client.app.state.objective_extraction_service = FakeExtractionService()

    response = client.post(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-extraction",
        headers=headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Objective extraction is already running for this module."


def test_manager_can_approve_and_reject_objective_candidates(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    class FakeExtractionService:
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str, triggered_by_user_id: int | None = None):
            repo = client.app.state.course_repo
            run = await repo.get_run_by_slug(course_run_slug)
            return [
                await repo.create_objective_candidate(
                    candidate_uid=f"cand-{slug}",
                    course_run_id=run.id,
                    module_id=module["id"],
                    slug=slug,
                    label=label,
                    description=label,
                    criteria=[
                        {"label": f"{label} criterion A"},
                        {"label": f"{label} criterion B"},
                    ],
                    source_material_slugs=["week-03-data-structures-notes"],
                    rationale=f"{label} rationale",
                )
                for slug, label in [
                    ("tuple-mutability", "Tuple mutability"),
                    ("tuple-indexing", "Tuple indexing"),
                    ("sequence-types", "Sequence types"),
                ]
            ]

    client.app.state.objective_extraction_service = FakeExtractionService()
    candidates = client.post(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-extraction",
        headers=headers,
    ).json()

    approved = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidates[0]['id']}/approve",
        headers=headers,
    )
    rejected = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidates[1]['id']}/reject",
        headers=headers,
    )
    client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": module["id"], "slug": "sequence-model", "label": "Sequence model",
              "criteria": [{"label": "Seed criterion"}]},
        headers=headers,
    )
    detail = client.get(f"/courses/{course['slug']}", headers=headers).json()

    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_objective_id"] is not None
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert sorted(item["slug"] for item in detail["objectives"]) == [
        "sequence-model",
        "tuple-mutability",
    ]


def test_manager_can_edit_pending_objective_candidate_before_approval(client: TestClient) -> None:
    headers = _manager_headers(client)
    criteria = [
        {"label": "Original criterion"},
    ]
    course, _module, candidate = _seed_candidate_with_criteria(client, headers, criteria)

    updated = client.put(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}",
        json={
            "slug": "tuple-concepts",
            "label": "Tuple concepts",
            "description": "Use tuple syntax and immutability rules.",
            "rationale": "The revised material emphasizes tuple syntax.",
            "source_material_slugs": ["tuples-notes", "sequence-lab"],
            "criteria": [
                {"label": "Create tuple literals"},
                {"label": "Predict tuple assignment failure"},
            ],
        },
        headers=headers,
    )
    listed = client.get(
        f"/courses/{course['slug']}/objective-candidates",
        headers=headers,
    )
    debug = client.get(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/debug",
        headers=headers,
    )
    approved = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/approve",
        headers=headers,
    )

    assert updated.status_code == 200
    assert updated.json()["slug"] == "tuple-concepts"
    assert updated.json()["label"] == "Tuple concepts"
    assert updated.json()["description"] == "Use tuple syntax and immutability rules."
    assert updated.json()["rationale"] == "The revised material emphasizes tuple syntax."
    assert updated.json()["source_material_slugs"] == ["tuples-notes", "sequence-lab"]
    # Verb is inferred from the label when the payload omits it.
    assert updated.json()["criteria"] == [
        {"label": "Create tuple literals", "verb": "writes_implements"},
        {"label": "Predict tuple assignment failure", "verb": "predicts_traces"},
    ]
    assert listed.json()[0]["label"] == "Tuple concepts"
    assert debug.json()["candidate"]["criteria"][0]["label"] == "Create tuple literals"
    assert approved.status_code == 200
    approved_id = approved.json()["approved_objective_id"]
    objective = client.get(
        f"/courses/{course['slug']}/objectives/{approved_id}",
        headers=headers,
    ).json()
    rows = client.get(
        f"/courses/{course['slug']}/objectives/{approved_id}/criteria",
        headers=headers,
    ).json()
    assert objective["slug"] == "tuple-concepts"
    assert objective["label"] == "Tuple concepts"
    assert rows[0]["label"] == "Create tuple literals"
    # Approval carries the criterion verb through to the persisted mastery criterion.
    assert rows[0]["verb"] == "writes_implements"


def test_manager_cannot_edit_non_pending_objective_candidate(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, _module, candidate = _seed_candidate_with_criteria(client, headers, [])

    rejected = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/reject",
        headers=headers,
    )
    edited = client.put(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}",
        json={"label": "Edited after rejection"},
        headers=headers,
    )

    assert rejected.status_code == 200
    assert edited.status_code == 409
    assert edited.json()["detail"] == "Only pending objective candidates can be edited"


def _seed_candidate_with_criteria(client: TestClient, headers: dict[str, str], criteria: list[dict]):
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    captured_criteria = list(criteria)

    class FakeExtractionService:
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str, triggered_by_user_id: int | None = None):
            repo = client.app.state.course_repo
            run = await repo.get_run_by_slug(course_run_slug)
            return [
                await repo.create_objective_candidate(
                    candidate_uid="cand-tuple",
                    course_run_id=run.id,
                    module_id=module["id"],
                    slug="tuple-mutability",
                    label="Tuple mutability",
                    description="Explain tuple immutability.",
                    criteria=captured_criteria,
                    source_material_slugs=["week-03-data-structures-notes"],
                    rationale="Notes contrast mutable and immutable sequences.",
                )
            ]

    client.app.state.objective_extraction_service = FakeExtractionService()
    resp = client.post(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-extraction",
        headers=headers,
    )
    assert resp.status_code == 201
    return course, module, resp.json()[0]


def test_approve_candidate_writes_criterion_rows(client: TestClient) -> None:
    headers = _manager_headers(client)
    criteria = [
        {"label": "Identify tuple type"},
        {"label": "Predict TypeError"},
        {"label": "Explain immutability"},
    ]
    course, _module, candidate = _seed_candidate_with_criteria(client, headers, criteria)

    approved = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/approve",
        headers=headers,
    )

    assert approved.status_code == 200
    approved_id = approved.json()["approved_objective_id"]
    rows = client.get(
        f"/courses/{course['slug']}/objectives/{approved_id}/criteria",
        headers=headers,
    )
    assert rows.status_code == 200
    payload = rows.json()
    assert [c["label"] for c in payload] == [
        "Identify tuple type",
        "Predict TypeError",
        "Explain immutability",
    ]
    assert [c["position"] for c in payload] == [0, 1, 2]


def test_list_candidates_includes_advisory_criterion_warnings(client: TestClient) -> None:
    headers = _manager_headers(client)
    criteria = [
        {"label": "Student predicts that `t[0] = 1` on a tuple raises TypeError."},
        {"label": "Student understands tuples."},
    ]
    course, module, _candidate = _seed_candidate_with_criteria(client, headers, criteria)

    listed = client.get(
        f"/courses/{course['slug']}/objective-candidates?module_id={module['id']}",
        headers=headers,
    )
    assert listed.status_code == 200
    cand = listed.json()[0]
    warnings = cand["criterion_warnings"]
    # Parallel to criteria: the concrete one is clean, the vague one is flagged.
    assert warnings[0] == []
    assert "internal_state_verb" in {w["code"] for w in warnings[1]}
    # Objective-level advisory warnings are present and clean for a 2-criterion set.
    assert cand["objective_warnings"] == []


def test_list_candidates_flags_objective_with_too_many_criteria(client: TestClient) -> None:
    headers = _manager_headers(client)
    criteria = [{"label": f"Student writes example number {i}."} for i in range(6)]
    course, module, _candidate = _seed_candidate_with_criteria(client, headers, criteria)

    listed = client.get(
        f"/courses/{course['slug']}/objective-candidates?module_id={module['id']}",
        headers=headers,
    )
    assert listed.status_code == 200
    cand = listed.json()[0]
    assert "too_many_criteria" in {w["code"] for w in cand["objective_warnings"]}


def test_approve_candidate_with_no_criteria_is_rejected(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, _module, candidate = _seed_candidate_with_criteria(client, headers, [])

    approved = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/approve",
        headers=headers,
    )

    # An objective with no mastery criteria has no rubric to assess; reject it.
    assert approved.status_code == 422
    assert "criteri" in approved.json()["detail"].lower()
    # The candidate stays pending so the manager can add criteria and retry.
    assert candidate["status"] == "pending"


def test_approve_candidate_duplicate_slug_returns_409_with_guidance(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, candidate = _seed_candidate_with_criteria(
        client, headers, [{"label": "Some criterion"}]
    )
    # An approved objective already occupies the candidate's slug.
    _create_objective(client, headers, course, module_id=module["id"], slug=candidate["slug"])

    approved = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate['id']}/approve",
        headers=headers,
    )

    assert approved.status_code == 409
    assert approved.json()["detail"] == (
        "Objective slug already exists. Rename to a unique slug."
    )


def test_objective_update_replaces_criteria_via_endpoint(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": module["id"], "slug": "tuple", "label": "Tuples",
              "criteria": [{"label": "Seed criterion"}]},
        headers=headers,
    ).json()

    first = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"label": "Old A"},
                {"label": "Old B"},
            ]
        },
        headers=headers,
    )
    assert first.status_code == 200
    second = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"label": "New X"},
                {"label": "New Y"},
            ]
        },
        headers=headers,
    )
    assert second.status_code == 200

    rows = client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria",
        headers=headers,
    ).json()
    assert [c["label"] for c in rows] == ["New X", "New Y"]


def test_create_objective_with_criteria_persists_rows(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    created = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "tuple",
            "label": "Tuples",
            "description": "How tuples differ from lists",
            "criteria": [
                {"label": "Predicts tuple immutability"},
                {"label": "Builds a tuple literal"},
            ],
        },
        headers=headers,
    )
    assert created.status_code == 201
    objective = created.json()
    assert objective["description"] == "How tuples differ from lists"

    rows = client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria",
        headers=headers,
    ).json()
    assert [c["label"] for c in rows] == ["Predicts tuple immutability", "Builds a tuple literal"]
    assert [c["position"] for c in rows] == [0, 1]


def test_objective_update_partial_reorder_preserves_ids(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": module["id"], "slug": "tuple", "label": "Tuples",
              "criteria": [{"label": "Seed criterion"}]},
        headers=headers,
    ).json()
    seed = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"label": "C1"},
                {"label": "C2"},
                {"label": "C3"},
            ]
        },
        headers=headers,
    )
    assert seed.status_code == 200
    initial_ids = [c["id"] for c in client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria",
        headers=headers,
    ).json()]

    # Same labels, reordered.
    reordered = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"label": "C3"},
                {"label": "C1"},
                {"label": "C2"},
            ]
        },
        headers=headers,
    )
    assert reordered.status_code == 200

    rows = client.get(
        f"/courses/{course['slug']}/objectives/{objective['id']}/criteria",
        headers=headers,
    ).json()
    assert [c["label"] for c in rows] == ["C3", "C1", "C2"]
    # IDs preserved (set equality), positions updated.
    assert sorted(c["id"] for c in rows) == sorted(initial_ids)
    assert [c["position"] for c in rows] == [0, 1, 2]


# ---------------------------------------------------------------------------
# Material indexing routes (Session 12)
# ---------------------------------------------------------------------------


def _seed_module_with_approved_objective(
    client: TestClient,
    headers: dict[str, str],
    *,
    objective_slug: str = "tuple-mutability",
    criteria: list[dict] | None = None,
) -> tuple[dict, dict, dict]:
    """Create course, module, material, objective + criterion rows; return them."""
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": objective_slug,
            "label": objective_slug.replace("-", " ").title(),
            "criteria": [{"label": "Seed criterion"}],
        },
        headers=headers,
    ).json()
    crits = criteria or [
        {"label": "Predicts TypeError on item assignment"},
        {"label": "Explains immutability"},
    ]
    client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={"criteria": crits},
        headers=headers,
    )
    return course, module, objective


def _install_fake_indexing_service(client: TestClient, responses_by_objective: dict[str, list[dict]] | None = None):
    """Install a fake MaterialIndexingService into app.state.

    `responses_by_objective` maps objective slug -> the list of summary dicts the fake will persist.
    """
    import uuid
    responses = responses_by_objective or {}

    class FakeIndexingService:
        async def index_module(self, *, course_run_slug: str, module_slug: str):
            from mira.storage.course_repository import ObjectiveMaterialSummary
            repo = client.app.state.course_repo
            audit_repo = client.app.state.pipeline_audit_repo
            run = await repo.get_run_by_slug(course_run_slug)
            module = await repo.get_module_by_slug(run.id, module_slug)
            materials = [m for m in await repo.list_materials(run.id) if m.module_id == module.id]
            material = materials[0]
            objectives = [
                o
                for o in await repo.list_objectives(run.id)
                if o.module_id == module.id and o.status == "approved"
            ]
            created: list[ObjectiveMaterialSummary] = []
            for objective in objectives:
                payload = responses.get(objective.slug, [
                    {"criterion_position": None, "body": "Overall.", "support_status": "supported"},
                    {"criterion_position": 0, "body": "C0.", "support_status": "supported"},
                ])
                audit = await audit_repo.create_log(
                    audit_uid=f"aud-{objective.slug}-{uuid.uuid4().hex[:8]}",
                    pipeline_name="course_material_indexing",
                    entity_type="course_objective",
                    entity_id=f"{run.slug}/{module.slug}/{objective.slug}",
                    rendered_prompt="rendered",
                    input_json={"objective": {"slug": objective.slug}},
                    raw_output="{}",
                    parsed_output_json={"objective_slug": objective.slug},
                    status="succeeded",
                )
                criteria = await repo.list_criteria_for_objective(objective.id)
                criteria_by_pos = {c.position: c for c in criteria}
                for item in payload:
                    criterion_id = (
                        criteria_by_pos[item["criterion_position"]].id
                        if item.get("criterion_position") is not None
                        else None
                    )
                    status = (
                        "flagged"
                        if item.get("support_status") == "unsupported"
                        else "draft"
                    )
                    summary = await repo.create_summary(
                        objective_id=objective.id,
                        criterion_id=criterion_id,
                        summary_body=item["body"],
                        source_material_id=material.id,
                        source_anchor=item.get("source_anchor"),
                        support_status=item.get("support_status", "supported"),
                        status=status,
                        audit_log_id=audit.id,
                    )
                    for sp in item.get("spans", []):
                        await repo.create_span(
                            summary_id=summary.id,
                            source_material_id=material.id,
                            start_quote=sp["start_quote"],
                            end_quote=sp["end_quote"],
                            span_start=sp["span_start"],
                            span_end=sp["span_end"],
                            method=sp.get("method", "exact"),
                            score=sp.get("score", 1.0),
                        )
                    created.append(summary)
            return created

        async def reindex_objective(self, *, course_run_slug: str, objective_slug: str):
            from mira.storage.course_repository import ObjectiveMaterialSummary
            repo = client.app.state.course_repo
            audit_repo = client.app.state.pipeline_audit_repo
            run = await repo.get_run_by_slug(course_run_slug)
            objective = await repo.get_objective_by_slug(run.id, objective_slug)
            module = await repo.get_module(objective.module_id)
            materials = [m for m in await repo.list_materials(run.id) if m.module_id == module.id]
            material = materials[0]
            # Wipe existing.
            for row in await repo.list_summaries_for_objective(objective.id):
                await repo.delete_summary(row.id)
            audit = await audit_repo.create_log(
                audit_uid=f"aud-reindex-{objective.slug}-{uuid.uuid4().hex[:8]}",
                pipeline_name="course_material_indexing",
                entity_type="course_objective",
                entity_id=f"{run.slug}/{module.slug}/{objective.slug}",
                rendered_prompt="rendered",
                input_json={"objective": {"slug": objective.slug}},
                raw_output="{}",
                parsed_output_json={"objective_slug": objective.slug},
                status="succeeded",
            )
            criteria = await repo.list_criteria_for_objective(objective.id)
            created: list[ObjectiveMaterialSummary] = []
            created.append(
                await repo.create_summary(
                    objective_id=objective.id,
                    criterion_id=None,
                    summary_body="Re-indexed overall.",
                    source_material_id=material.id,
                    source_anchor="re",
                    support_status="supported",
                    status="draft",
                    audit_log_id=audit.id,
                )
            )
            for c in criteria:
                created.append(
                    await repo.create_summary(
                        objective_id=objective.id,
                        criterion_id=c.id,
                        summary_body=f"Re-indexed criterion {c.position}.",
                        source_material_id=material.id,
                        source_anchor="re",
                        support_status="supported",
                        status="draft",
                        audit_log_id=audit.id,
                    )
                )
            return created

    client.app.state.material_indexing_service = FakeIndexingService()


def _install_fake_assignment_digest_service(client: TestClient):
    """Install a fake AssignmentDigestService that persists a prompt + solution digest."""
    class FakeAssignmentDigestService:
        async def index_assignment(self, *, course_run_slug, assignment_slug, triggered_by_user_id=None):
            repo = client.app.state.course_repo
            run = await repo.get_run_by_slug(course_run_slug)
            assignment = await repo.get_assignment_by_slug(run.id, assignment_slug)
            created = []
            for target in ("prompt", "solution"):
                created.append(
                    await repo.create_assignment_digest(
                        assignment_id=assignment.id,
                        target=target,
                        overview=f"{target} overview",
                        assessed_objective_slugs=[],
                        sections=[{"heading": "Task", "treatment": "verbatim", "content": "Do it."}],
                    )
                )
            return created

    client.app.state.assignment_digest_service = FakeAssignmentDigestService()


def test_manager_can_trigger_and_review_assignment_digests(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    assignment = _create_assignment(client, headers, course, module_id=None, slug="hw1")
    _install_fake_assignment_digest_service(client)

    triggered = client.post(
        f"/courses/{course['slug']}/assignments/{assignment['slug']}/index",
        headers=headers,
    )
    assert triggered.status_code == 201
    digests = triggered.json()
    assert {d["target"] for d in digests} == {"prompt", "solution"}

    listed = client.get(
        f"/courses/{course['slug']}/assignments/{assignment['slug']}/digests",
        headers=headers,
    )
    assert listed.status_code == 200
    prompt = next(d for d in listed.json() if d["target"] == "prompt")
    assert prompt["sections"][0]["treatment"] == "verbatim"

    approved = client.patch(
        f"/courses/{course['slug']}/assignment-digests/{prompt['digest_uid']}",
        json={"status": "approved"},
        headers=headers,
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    deleted = client.delete(
        f"/courses/{course['slug']}/assignment-digests/{prompt['digest_uid']}",
        headers=headers,
    )
    assert deleted.status_code == 204


def test_assignment_indexing_requires_manager_role(client: TestClient) -> None:
    user_headers = _user_headers(client)
    manager_headers = _manager_headers(client)
    course = _create_course(client, manager_headers)
    assignment = _create_assignment(client, manager_headers, course, module_id=None, slug="hw1")

    resp = client.post(
        f"/courses/{course['slug']}/assignments/{assignment['slug']}/index",
        headers=user_headers,
    )
    assert resp.status_code == 403


def test_manager_can_trigger_module_indexing(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, _objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client)

    triggered = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )
    assert triggered.status_code == 201
    body = triggered.json()
    assert len(body) >= 1
    assert all("summary_uid" in row for row in body)


def test_module_indexing_requires_manager_role(client: TestClient) -> None:
    user_headers = _user_headers(client)
    manager_headers = _manager_headers(client)
    course, module, _objective = _seed_module_with_approved_objective(client, manager_headers)

    resp = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=user_headers,
    )
    assert resp.status_code == 403


def test_module_indexing_route_returns_already_running_409(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, _objective = _seed_module_with_approved_objective(client, headers)

    class FakeIndexingService:
        async def index_module(self, *, course_run_slug: str, module_slug: str):
            raise MaterialIndexingAlreadyRunning(
                "Material indexing is already running for this module."
            )

    client.app.state.material_indexing_service = FakeIndexingService()

    response = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert isinstance(detail, dict)
    assert detail.get("already_running") is True
    assert "force_required" not in detail


def test_module_indexing_refuses_when_summaries_exist_without_force(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, _objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client)

    first = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )
    assert first.status_code == 201

    second = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )
    assert second.status_code == 409
    detail = second.json()["detail"]
    if isinstance(detail, dict):
        assert detail.get("force_required") is True
        assert "existing_summary_count" in detail

    forced = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing?force=true",
        headers=headers,
    )
    assert forced.status_code == 201


def test_manager_can_list_summaries_by_module(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client)
    client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/modules/{module['slug']}/summaries",
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert "objectives" in body
    assert len(body["objectives"]) == 1
    obj = body["objectives"][0]
    assert obj["slug"] == objective["slug"]
    assert len(obj["summaries"]) >= 2
    assert all("summary_body" in s for s in obj["summaries"])


_SPAN_BODY = "Tuples cannot be modified by item assignment."


def test_module_summaries_include_resolved_spans(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, objective = _seed_module_with_approved_objective(client, headers)
    start = _SPAN_BODY.index("Tuples")
    end = _SPAN_BODY.index("assignment.") + len("assignment")
    _install_fake_indexing_service(client, responses_by_objective={
        objective["slug"]: [
            {
                "criterion_position": None, "body": "Overall.", "support_status": "supported",
                "spans": [{
                    "start_quote": "Tuples cannot be modified",
                    "end_quote": "by item assignment",
                    "span_start": start, "span_end": end,
                    "method": "exact", "score": 1.0,
                }],
            },
        ],
    })
    client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/modules/{module['slug']}/summaries",
        headers=headers,
    )
    assert resp.status_code == 200
    summaries = resp.json()["objectives"][0]["summaries"]
    overall = next(s for s in summaries if s["criterion_id"] is None)
    assert len(overall["spans"]) == 1
    span = overall["spans"][0]
    assert span["excerpt"] == "Tuples cannot be modified by item assignment"
    assert span["method"] == "exact"
    assert span["source_material_slug"] == "week-03-data-structures-notes"
    assert "span_uid" in span


def test_manager_can_delete_a_span(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, objective = _seed_module_with_approved_objective(client, headers)
    start = _SPAN_BODY.index("Tuples")
    end = _SPAN_BODY.index("assignment.") + len("assignment")
    _install_fake_indexing_service(client, responses_by_objective={
        objective["slug"]: [
            {
                "criterion_position": None, "body": "Overall.", "support_status": "supported",
                "spans": [{
                    "start_quote": "Tuples cannot be modified",
                    "end_quote": "by item assignment",
                    "span_start": start, "span_end": end,
                }],
            },
        ],
    })
    client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )
    summaries = client.get(
        f"/courses/{course['slug']}/modules/{module['slug']}/summaries",
        headers=headers,
    ).json()["objectives"][0]["summaries"]
    overall = next(s for s in summaries if s["criterion_id"] is None)
    span_uid = overall["spans"][0]["span_uid"]

    deleted = client.delete(
        f"/courses/{course['slug']}/summaries/{overall['summary_uid']}/spans/{span_uid}",
        headers=headers,
    )
    assert deleted.status_code == 204

    after = client.get(
        f"/courses/{course['slug']}/modules/{module['slug']}/summaries",
        headers=headers,
    ).json()["objectives"][0]["summaries"]
    overall_after = next(s for s in after if s["criterion_id"] is None)
    assert overall_after["spans"] == []


def test_manager_can_list_summaries_for_objective(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client)
    client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/objectives/{objective['slug']}/summaries",
        headers=headers,
    )
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) >= 2
    assert all(r["objective_id"] == objective["id"] for r in rows)


def test_manager_can_list_flagged_summaries_for_run(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client, responses_by_objective={
        objective["slug"]: [
            {"criterion_position": None, "body": "Overall.", "support_status": "supported"},
            {"criterion_position": 0, "body": "Missing.", "support_status": "unsupported"},
            {"criterion_position": 1, "body": "Found.", "support_status": "supported"},
        ]
    })
    client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/summaries/flagged",
        headers=headers,
    )
    assert resp.status_code == 200
    rows = resp.json()
    assert len(rows) == 1
    assert rows[0]["support_status"] == "unsupported"
    assert rows[0]["status"] == "flagged"


def test_manager_can_edit_summary_body_and_status(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, _objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client)
    summaries = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    ).json()
    target_uid = summaries[0]["summary_uid"]

    patched = client.patch(
        f"/courses/{course['slug']}/summaries/{target_uid}",
        json={"summary_body": "edited body", "support_status": "weak"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["summary_body"] == "edited body"
    assert patched.json()["support_status"] == "weak"


def test_manager_can_mark_flagged_summary_approved(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client, responses_by_objective={
        objective["slug"]: [
            {"criterion_position": None, "body": "Overall.", "support_status": "supported"},
            {"criterion_position": 0, "body": "Missing.", "support_status": "unsupported"},
            {"criterion_position": 1, "body": "Ok.", "support_status": "supported"},
        ]
    })
    client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    )
    flagged = client.get(
        f"/courses/{course['slug']}/summaries/flagged",
        headers=headers,
    ).json()
    assert flagged
    target_uid = flagged[0]["summary_uid"]

    patched = client.patch(
        f"/courses/{course['slug']}/summaries/{target_uid}",
        json={"status": "approved"},
        headers=headers,
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "approved"

    new_flagged = client.get(
        f"/courses/{course['slug']}/summaries/flagged",
        headers=headers,
    ).json()
    assert all(s["summary_uid"] != target_uid for s in new_flagged)


def test_manager_can_reindex_single_objective(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client)
    initial = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    ).json()
    initial_uids = {s["summary_uid"] for s in initial if s["objective_id"] == objective["id"]}

    reindex = client.post(
        f"/courses/{course['slug']}/objectives/{objective['slug']}/reindex",
        headers=headers,
    )
    assert reindex.status_code == 201
    new_rows = reindex.json()
    assert new_rows
    new_uids = {s["summary_uid"] for s in new_rows}
    assert new_uids.isdisjoint(initial_uids)


def test_manager_can_delete_summary(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, module, _objective = _seed_module_with_approved_objective(client, headers)
    _install_fake_indexing_service(client)
    summaries = client.post(
        f"/courses/{course['slug']}/modules/{module['slug']}/material-indexing",
        headers=headers,
    ).json()
    target_uid = summaries[0]["summary_uid"]

    resp = client.delete(
        f"/courses/{course['slug']}/summaries/{target_uid}",
        headers=headers,
    )
    assert resp.status_code == 204

    by_module = client.get(
        f"/courses/{course['slug']}/modules/{module['slug']}/summaries",
        headers=headers,
    ).json()
    remaining = [s for o in by_module["objectives"] for s in o["summaries"]]
    assert all(s["summary_uid"] != target_uid for s in remaining)


# ---------------------------------------------------------------------------
# Objective seeds (manager must-cover inputs) — module-scoped GET/PUT
# ---------------------------------------------------------------------------


def test_set_and_get_objective_seeds_roundtrip(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    body = {
        "objectives": [
            {
                "label": "String immutability",
                "description": "why strings can't change",
                "criteria": [
                    "Student predicts that s[0] = 'b' raises a TypeError.",
                    "Student explains why s += t makes a new string.",
                ],
            },
            {"label": "Dictionaries"},
        ],
        "criteria": ["Student predicts that 6/2 returns a float."],
    }
    put = client.put(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-seeds",
        json=body,
        headers=headers,
    )
    assert put.status_code == 200
    data = put.json()
    # Full LO keeps its two child criteria; bare LO has none; the unparented MC is top-level.
    assert [o["label"] for o in data["objectives"]] == ["String immutability", "Dictionaries"]
    assert len(data["objectives"][0]["criteria"]) == 2
    assert data["objectives"][1]["criteria"] == []
    assert [c["label"] for c in data["criteria"]] == ["Student predicts that 6/2 returns a float."]

    got = client.get(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-seeds",
        headers=headers,
    )
    assert got.status_code == 200
    assert got.json() == data


def test_put_objective_seeds_replaces_previous_set(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)
    url = f"/courses/{course['slug']}/modules/{module['id']}/objective-seeds"

    client.put(url, json={"objectives": [{"label": "First"}], "criteria": []}, headers=headers)
    second = client.put(
        url, json={"objectives": [{"label": "Second"}], "criteria": []}, headers=headers
    )
    assert [o["label"] for o in second.json()["objectives"]] == ["Second"]


def test_objective_seeds_require_manager(client: TestClient) -> None:
    manager = _manager_headers(client)
    course = _create_course(client, manager)
    module = _create_module_with_material(client, manager, course)
    user = _user_headers(client)
    resp = client.get(
        f"/courses/{course['slug']}/modules/{module['id']}/objective-seeds",
        headers=user,
    )
    assert resp.status_code == 403


def test_objective_seeds_unknown_module_is_404(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    resp = client.get(
        f"/courses/{course['slug']}/modules/999999/objective-seeds",
        headers=headers,
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Module reviews
# ---------------------------------------------------------------------------


def _insert_review(
    client: TestClient,
    *,
    course_run_id: int,
    module_id: int,
    review_uid: str,
    status: str = "complete",
    started_at: str | None = None,
    check_status: str = "{}",
) -> int:
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        now = _now_iso()
        started = started_at or now
        cur = con.execute(
            "INSERT INTO module_reviews"
            " (review_uid, course_run_id, module_id, status, check_status_json, model,"
            "  started_at, finished_at, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (review_uid, course_run_id, module_id, status, check_status, "claude-test",
             started, now, now),
        )
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def _insert_finding(
    client: TestClient,
    *,
    review_id: int,
    check_code: str = "orphan_criterion",
    source: str = "deterministic",
    severity: str = "high",
    title: str = "Finding",
    explanation: str = "Why it matters",
    entity_refs: str = "[]",
    fingerprint: str = "fp-1",
    state: str = "open",
    fix_kind: str | None = None,
    fix_payload: str | None = None,
) -> int:
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        now = _now_iso()
        cur = con.execute(
            "INSERT INTO module_review_findings"
            " (finding_uid, review_id, check_code, source, severity, title, explanation,"
            "  entity_refs_json, proposed_resolution, fix_kind, fix_payload_json,"
            "  fingerprint, state, applied_result_json, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                f"find_{uuid4().hex}", review_id, check_code, source, severity, title,
                explanation, entity_refs, None, fix_kind, fix_payload, fingerprint,
                state, None, now, now,
            ),
        )
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def _insert_suppression(
    client: TestClient,
    *,
    module_id: int,
    fingerprint: str = "fp-s",
    check_code: str = "orphan_criterion",
    title: str = "Accepted finding",
) -> int:
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        cur = con.execute(
            "INSERT INTO module_review_suppressions"
            " (module_id, fingerprint, check_code, title, created_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (module_id, fingerprint, check_code, title, _now_iso()),
        )
        con.commit()
        return cur.lastrowid
    finally:
        con.close()


def _install_fake_review_service(client: TestClient, course: dict) -> None:
    class FakeReviewService:
        async def start_review(self, *, course_run_slug, module_id, triggered_by_user_id=None):
            repo = client.app.state.course_repo
            run = await repo.get_run_by_slug(course_run_slug)
            return await client.app.state.module_review_repo.create_review(
                course_run_id=run.id,
                module_id=module_id,
                model="claude-test",
                triggered_by_user_id=triggered_by_user_id,
            )

    client.app.state.module_review_service = FakeReviewService()


def test_module_review_trigger_returns_202_and_summary(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="rev-mod", title="Review Module")
    _install_fake_review_service(client, course)

    resp = client.post(
        f"/courses/{course['slug']}/modules/{module['id']}/reviews", headers=headers
    )

    assert resp.status_code == 202
    data = resp.json()
    assert data["status"] == "running"
    assert data["module_id"] == module["id"]
    assert data["counts"] == {
        "high": 0, "medium": 0, "low": 0,
        "open": 0, "applied": 0, "resolved": 0, "accepted": 0, "suppressed": 0,
    }


def test_module_review_trigger_404_unknown_module(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    _install_fake_review_service(client, course)

    resp = client.post(
        f"/courses/{course['slug']}/modules/999999/reviews", headers=headers
    )
    assert resp.status_code == 404


def test_module_review_trigger_409_when_already_running(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="rev-busy", title="Busy")

    class FakeReviewService:
        async def start_review(self, *, course_run_slug, module_id, triggered_by_user_id=None):
            raise ModuleReviewAlreadyRunning("A review is already running for this module.")

    client.app.state.module_review_service = FakeReviewService()

    resp = client.post(
        f"/courses/{course['slug']}/modules/{module['id']}/reviews", headers=headers
    )
    assert resp.status_code == 409
    body = resp.json()
    assert body["already_running"] is True
    assert body["message"] == "A review is already running for this module."


def test_module_review_history_orders_recent_first_with_counts(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="hist-mod", title="Hist")

    _insert_review(
        client, course_run_id=course["id"], module_id=module["id"],
        review_uid="rev-old", started_at="2026-01-01T00:00:00+00:00",
    )
    new_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"],
        review_uid="rev-new", started_at="2026-02-01T00:00:00+00:00",
    )
    _insert_finding(client, review_id=new_id, severity="high", state="open", fingerprint="f1")
    _insert_finding(client, review_id=new_id, severity="low", state="resolved", fingerprint="f2")

    resp = client.get(
        f"/courses/{course['slug']}/modules/{module['id']}/reviews", headers=headers
    )
    assert resp.status_code == 200
    data = resp.json()
    assert [r["review_uid"] for r in data] == ["rev-new", "rev-old"]
    counts = data[0]["counts"]
    assert counts["high"] == 1
    assert counts["low"] == 1
    assert counts["medium"] == 0
    assert counts["open"] == 1
    assert counts["resolved"] == 1
    assert counts["accepted"] == 0


def test_module_review_detail_annotates_exists_and_suppressed_count(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="det-mod", title="Detail")
    obj = _create_objective(client, headers, course, module_id=module["id"], slug="live-obj")

    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"],
        review_uid="rev-det", check_status='{"orphan_criterion": {"status": "succeeded"}}',
    )
    refs = json.dumps([
        {"type": "objective", "uid": obj["objective_uid"], "label": "Live"},
        {"type": "objective", "uid": "objective_deleted", "label": "Gone"},
    ])
    _insert_finding(client, review_id=review_id, entity_refs=refs, state="open", fingerprint="fp-a")
    _insert_finding(client, review_id=review_id, state="suppressed", fingerprint="fp-b")

    resp = client.get(
        f"/courses/{course['slug']}/module-reviews/{review_id}", headers=headers
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["suppressed_count"] == 1
    assert data["check_status"] == {"orphan_criterion": {"status": "succeeded"}}
    finding = next(f for f in data["findings"] if f["fingerprint"] == "fp-a")
    exists_by_uid = {r["uid"]: r["exists"] for r in finding["entity_refs"]}
    assert exists_by_uid[obj["objective_uid"]] is True
    assert exists_by_uid["objective_deleted"] is False


def test_module_review_detail_404_on_run_mismatch(client: TestClient) -> None:
    headers = _manager_headers(client)
    course_a = _create_course_with_slug(client, headers, slug="course-a", title="A")
    course_b = _create_course_with_slug(client, headers, slug="course-b", title="B")
    module = _create_module(client, headers, course_a, slug="a-mod", title="A mod")
    review_id = _insert_review(
        client, course_run_id=course_a["id"], module_id=module["id"], review_uid="rev-a",
    )

    resp = client.get(
        f"/courses/{course_b['slug']}/module-reviews/{review_id}", headers=headers
    )
    assert resp.status_code == 404


def test_module_review_delete_then_detail_404(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="del-mod", title="Del")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"],
        review_uid="rev-del", status="complete",
    )
    _insert_finding(client, review_id=review_id, fingerprint="fp-del")

    deleted = client.delete(
        f"/courses/{course['slug']}/module-reviews/{review_id}", headers=headers
    )
    assert deleted.status_code == 204
    detail = client.get(
        f"/courses/{course['slug']}/module-reviews/{review_id}", headers=headers
    )
    assert detail.status_code == 404


def test_module_review_delete_running_conflicts(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="run-mod", title="Running")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"],
        review_uid="rev-run", status="running",
    )

    resp = client.delete(
        f"/courses/{course['slug']}/module-reviews/{review_id}", headers=headers
    )
    assert resp.status_code == 409


def test_module_review_export_markdown_returns_attachment(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="exp-mod", title="Export Me")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"],
        review_uid="rev-exp", status="complete",
        started_at="2026-07-05T10:00:00+00:00",
        check_status='{"orphan_criterion": {"status": "succeeded"}}',
    )
    _insert_finding(
        client, review_id=review_id, severity="high", state="open",
        title="Orphan criterion", fingerprint="fp-exp",
    )
    _insert_suppression(client, module_id=module["id"], title="Accepted thing")

    resp = client.get(
        f"/courses/{course['slug']}/module-reviews/{review_id}/export.md", headers=headers
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/markdown")
    disposition = resp.headers["content-disposition"]
    assert "attachment" in disposition
    assert 'filename="module-review-exp-mod-2026-07-05.md"' in disposition
    body = resp.text
    assert "# Module review — Export Me" in body
    assert "## Check summary" in body
    assert "Orphan criterion" in body
    assert "## Suppressed (1)" in body
    assert "Accepted thing" in body


def test_module_review_export_404_on_run_mismatch(client: TestClient) -> None:
    headers = _manager_headers(client)
    course_a = _create_course_with_slug(client, headers, slug="exp-a", title="A")
    course_b = _create_course_with_slug(client, headers, slug="exp-b", title="B")
    module = _create_module(client, headers, course_a, slug="exp-mm", title="MM")
    review_id = _insert_review(
        client, course_run_id=course_a["id"], module_id=module["id"],
        review_uid="rev-exp-mm", status="complete",
    )

    resp = client.get(
        f"/courses/{course_b['slug']}/module-reviews/{review_id}/export.md", headers=headers
    )
    assert resp.status_code == 404


def test_module_review_finding_resolve_accept_reopen(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="txn-mod", title="Txn")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-txn",
    )
    finding_id = _insert_finding(
        client, review_id=review_id, fingerprint="fp-x", title="Orphan", state="open"
    )
    base = f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}"
    sup_url = f"/courses/{course['slug']}/modules/{module['id']}/review-suppressions"

    resolved = client.post(f"{base}/resolve", headers=headers)
    assert resolved.status_code == 200
    assert resolved.json()["state"] == "resolved"

    accepted = client.post(f"{base}/accept", headers=headers)
    assert accepted.status_code == 200
    assert accepted.json()["state"] == "accepted"

    suppressions = client.get(sup_url, headers=headers).json()
    assert len(suppressions) == 1
    assert suppressions[0]["fingerprint"] == "fp-x"
    assert suppressions[0]["title"] == "Orphan"

    reopened = client.post(f"{base}/reopen", headers=headers)
    assert reopened.status_code == 200
    assert reopened.json()["state"] == "open"
    assert client.get(sup_url, headers=headers).json() == []


def test_module_review_transition_on_applied_finding_conflicts(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="ap-mod", title="Applied")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-ap",
    )
    finding_id = _insert_finding(
        client, review_id=review_id, fingerprint="fp-ap", state="applied"
    )
    base = f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}"

    for action in ("resolve", "accept", "reopen"):
        resp = client.post(f"{base}/{action}", headers=headers)
        assert resp.status_code == 409, action


def test_module_review_finding_404_when_not_in_review(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="wrong-mod", title="Wrong")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-wrong",
    )
    other_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-other",
    )
    finding_id = _insert_finding(client, review_id=other_id, fingerprint="fp-o")

    resp = client.post(
        f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}/resolve",
        headers=headers,
    )
    assert resp.status_code == 404


def test_module_review_suppression_list_and_delete(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="sup-mod", title="Sup")
    sup_id = _insert_suppression(client, module_id=module["id"], fingerprint="fp-keep")
    base = f"/courses/{course['slug']}/modules/{module['id']}/review-suppressions"

    listed = client.get(base, headers=headers)
    assert listed.status_code == 200
    assert [s["fingerprint"] for s in listed.json()] == ["fp-keep"]

    deleted = client.delete(f"{base}/{sup_id}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(base, headers=headers).json() == []

    missing = client.delete(f"{base}/{sup_id}", headers=headers)
    assert missing.status_code == 404


def _criterion_row(client: TestClient, criterion_uid: str) -> tuple[str, str]:
    """Return (label, verb) for a criterion uid, read straight from the DB."""
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        row = con.execute(
            "SELECT label, verb FROM objective_mastery_criteria WHERE criterion_uid = ?",
            (criterion_uid,),
        ).fetchone()
        return row[0], row[1]
    finally:
        con.close()


def _literal_criterion(client: TestClient, headers: dict, course: dict, module_id: int):
    """Create an objective whose sole criterion has a plain (verb=literal) label; return
    its ``criterion_uid`` read from the DB."""
    obj = _create_objective(
        client, headers, course, module_id=module_id, slug="apply-obj",
        criteria=["Recursion basics"],
    )
    con = sqlite3.connect(client._mira_db_path)  # type: ignore[attr-defined]
    try:
        uid = con.execute(
            "SELECT criterion_uid FROM objective_mastery_criteria WHERE objective_id = ?",
            (obj["id"],),
        ).fetchone()[0]
    finally:
        con.close()
    assert _criterion_row(client, uid)[1] == "literal"
    return {"criterion_uid": uid}


def test_module_review_apply_set_criterion_verb_mutates_and_records(
    client: TestClient,
) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="apply-mod", title="Apply")
    crit = _literal_criterion(client, headers, course, module["id"])
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-apply",
    )
    payload = json.dumps({
        "criterion_uid": crit["criterion_uid"], "verb": "explains_justifies",
        "expected_verb": "literal", "expected_label": "Recursion basics",
    })
    finding_id = _insert_finding(
        client, review_id=review_id, check_code="criterion_lint", severity="low",
        fingerprint="fp-verb", fix_kind="set_criterion_verb", fix_payload=payload,
    )
    base = f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}"

    resp = client.post(f"{base}/apply", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["finding"]["state"] == "applied"
    assert body["result"] == {
        "criterion_uid": crit["criterion_uid"], "verb": "explains_justifies",
    }
    assert body["finding"]["applied_result"] == body["result"]
    assert _criterion_row(client, crit["criterion_uid"])[1] == "explains_justifies"


def test_module_review_apply_precondition_failed_leaves_finding_untouched(
    client: TestClient,
) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="pf-mod", title="PF")
    crit = _literal_criterion(client, headers, course, module["id"])
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-pf",
    )
    # Snapshot label disagrees with the live label — someone edited the criterion.
    payload = json.dumps({
        "criterion_uid": crit["criterion_uid"], "verb": "explains_justifies",
        "expected_verb": "literal", "expected_label": "A stale label",
    })
    finding_id = _insert_finding(
        client, review_id=review_id, check_code="criterion_lint", severity="low",
        fingerprint="fp-pf", fix_kind="set_criterion_verb", fix_payload=payload,
    )
    base = f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}"

    resp = client.post(f"{base}/apply", headers=headers)
    assert resp.status_code == 409
    assert resp.json()["code"] == "precondition_failed"
    assert resp.json()["reason"]
    # No mutation and the finding is left open.
    assert _criterion_row(client, crit["criterion_uid"])[1] == "literal"
    detail = client.get(
        f"/courses/{course['slug']}/module-reviews/{review_id}", headers=headers
    ).json()
    assert detail["findings"][0]["state"] == "open"


def test_module_review_apply_400_when_no_fix_kind(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="nofix-mod", title="NoFix")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-nofix",
    )
    finding_id = _insert_finding(client, review_id=review_id, fingerprint="fp-nofix")
    resp = client.post(
        f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}/apply",
        headers=headers,
    )
    assert resp.status_code == 400


def test_module_review_apply_409_when_already_applied(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="done-mod", title="Done")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-done",
    )
    finding_id = _insert_finding(
        client, review_id=review_id, fingerprint="fp-done", state="applied",
        fix_kind="set_criterion_verb", fix_payload=json.dumps({"criterion_uid": "x"}),
    )
    resp = client.post(
        f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}/apply",
        headers=headers,
    )
    assert resp.status_code == 409
    assert resp.json()["code"] == "already_applied"


def test_module_review_apply_400_on_unknown_fix_kind(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="bogus-mod", title="Bogus")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-bogus",
    )
    finding_id = _insert_finding(
        client, review_id=review_id, fingerprint="fp-bogus", fix_kind="not_a_real_fix",
        fix_payload=json.dumps({}),
    )
    resp = client.post(
        f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}/apply",
        headers=headers,
    )
    assert resp.status_code == 400


def test_module_review_apply_from_accepted_removes_suppression(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="acc-mod", title="Acc")
    crit = _literal_criterion(client, headers, course, module["id"])
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-acc",
    )
    payload = json.dumps({
        "criterion_uid": crit["criterion_uid"], "verb": "explains_justifies",
        "expected_verb": "literal", "expected_label": "Recursion basics",
    })
    finding_id = _insert_finding(
        client, review_id=review_id, check_code="criterion_lint", severity="low",
        fingerprint="fp-acc", state="accepted", fix_kind="set_criterion_verb",
        fix_payload=payload,
    )
    _insert_suppression(
        client, module_id=module["id"], fingerprint="fp-acc", check_code="criterion_lint",
    )
    sup_url = f"/courses/{course['slug']}/modules/{module['id']}/review-suppressions"
    assert len(client.get(sup_url, headers=headers).json()) == 1

    base = f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}"
    resp = client.post(f"{base}/apply", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["finding"]["state"] == "applied"
    # The suppression the manager had created is gone.
    assert client.get(sup_url, headers=headers).json() == []


def test_module_review_apply_404_when_finding_not_in_review(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module(client, headers, course, slug="a404-mod", title="A404")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-a404",
    )
    other_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-a404b",
    )
    finding_id = _insert_finding(
        client, review_id=other_id, fingerprint="fp-a404", fix_kind="set_criterion_verb",
        fix_payload=json.dumps({"criterion_uid": "x"}),
    )
    resp = client.post(
        f"/courses/{course['slug']}/module-reviews/{review_id}/findings/{finding_id}/apply",
        headers=headers,
    )
    assert resp.status_code == 404


def test_module_review_endpoints_reject_non_manager(client: TestClient) -> None:
    manager = _manager_headers(client)
    course = _create_course(client, manager)
    module = _create_module(client, manager, course, slug="perm-mod", title="Perm")
    review_id = _insert_review(
        client, course_run_id=course["id"], module_id=module["id"], review_uid="rev-perm",
    )
    finding_id = _insert_finding(client, review_id=review_id, fingerprint="fp-perm")
    user = _user_headers(client)

    slug = course["slug"]
    endpoints = [
        ("post", f"/courses/{slug}/modules/{module['id']}/reviews"),
        ("get", f"/courses/{slug}/modules/{module['id']}/reviews"),
        ("get", f"/courses/{slug}/module-reviews/{review_id}"),
        ("get", f"/courses/{slug}/module-reviews/{review_id}/export.md"),
        ("delete", f"/courses/{slug}/module-reviews/{review_id}"),
        ("post", f"/courses/{slug}/module-reviews/{review_id}/findings/{finding_id}/resolve"),
        ("post", f"/courses/{slug}/module-reviews/{review_id}/findings/{finding_id}/accept"),
        ("post", f"/courses/{slug}/module-reviews/{review_id}/findings/{finding_id}/reopen"),
        ("post", f"/courses/{slug}/module-reviews/{review_id}/findings/{finding_id}/apply"),
        ("get", f"/courses/{slug}/modules/{module['id']}/review-suppressions"),
        ("delete", f"/courses/{slug}/modules/{module['id']}/review-suppressions/1"),
    ]
    for method, url in endpoints:
        resp = getattr(client, method)(url, headers=user)
        assert resp.status_code == 403, url


# ---------------------------------------------------------------------------
# Assignment dates are stored as offset-bearing ISO in the run's timezone
# ---------------------------------------------------------------------------


def test_create_assignment_localizes_naive_dates_to_run_timezone(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    resp = client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "hw4",
            "title": "HW4",
            "prompt_body": "Prompt",
            "release_at": "2026-09-23T06:00",
            "due_at": "2026-09-28T23:59",
            "solution_visible_from": "",
        },
        headers=headers,
    )

    assert resp.status_code == 201
    body = resp.json()
    assert body["release_at"] == "2026-09-23T06:00:00-04:00"
    assert body["due_at"] == "2026-09-28T23:59:00-04:00"
    assert body["solution_visible_from"] is None


def test_create_assignment_rejects_unparseable_date(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    resp = client.post(
        f"/courses/{course['slug']}/assignments",
        json={"synopsis": "Assignment synopsis", "slug": "hw4", "title": "HW4", "prompt_body": "Prompt", "due_at": "9/28/2026 23:59"},
        headers=headers,
    )

    assert resp.status_code == 422
    assert "due_at" in resp.text


def test_update_assignment_localizes_and_validates_dates(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    created = _create_assignment(client, headers, course, module_id=None, slug="hw4")

    ok = client.put(
        f"/courses/{course['slug']}/assignments/{created['id']}",
        json={"due_at": "2026-09-28T23:59"},
        headers=headers,
    )
    bad = client.put(
        f"/courses/{course['slug']}/assignments/{created['id']}",
        json={"release_at": "9/23/2026 06:00"},
        headers=headers,
    )

    assert ok.status_code == 200
    assert ok.json()["due_at"] == "2026-09-28T23:59:00-04:00"
    assert bad.status_code == 422


def test_editing_indexed_assignment_text_reports_stale_index(client: TestClient) -> None:
    """A text edit after indexing tells the form to offer a re-index; a date edit does not."""
    from mira.course.assignment_digest_service import assignment_source_hash

    headers = _manager_headers(client)
    course = _create_course(client, headers)
    created = _create_assignment(client, headers, course, module_id=None, slug="hw4")
    repo = client.app.state.course_repo
    _run(repo.create_assignment_digest(
        assignment_id=created["id"], target="prompt", overview="o",
        assessed_objective_slugs=[], sections=[],
        source_hash=assignment_source_hash("Prompt"),
    ))

    date_only = client.put(
        f"/courses/{course['slug']}/assignments/{created['id']}",
        json={"due_at": "2026-09-28T23:59"},
        headers=headers,
    )
    text_edit = client.put(
        f"/courses/{course['slug']}/assignments/{created['id']}",
        json={"prompt_body": "Prompt, substantially rewritten"},
        headers=headers,
    )
    detail = client.get(f"/courses/{course['slug']}", headers=headers).json()

    assert date_only.json()["index_stale"] is False
    assert text_edit.json()["index_stale"] is True
    assert detail["assignment_digests"]["hw4"][0]["stale"] is True


# ---------------------------------------------------------------------------
# Synopsis and alternative names: how the mentor tells assignments apart
# ---------------------------------------------------------------------------


def test_create_assignment_requires_a_synopsis(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    missing = client.post(
        f"/courses/{course['slug']}/assignments",
        json={"slug": "hw4", "title": "HW4", "prompt_body": "Prompt"},
        headers=headers,
    )
    blank = client.post(
        f"/courses/{course['slug']}/assignments",
        json={"slug": "hw4", "title": "HW4", "prompt_body": "Prompt", "synopsis": "   "},
        headers=headers,
    )

    assert missing.status_code == 422
    assert blank.status_code == 422


def test_assignment_synopsis_and_aliases_round_trip(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    created = client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "synopsis": "Assignment synopsis",
            "slug": "hw4", "title": "HW4", "prompt_body": "Prompt",
            "synopsis": "  Find genes containing HK domains  ",
            "aliases": [" Exercise 4 ", "", "HW4"],
        },
        headers=headers,
    )
    updated = client.put(
        f"/courses/{course['slug']}/assignments/{created.json()['id']}",
        json={"aliases": ["Homework 4"]},
        headers=headers,
    )
    blanked = client.put(
        f"/courses/{course['slug']}/assignments/{created.json()['id']}",
        json={"synopsis": ""},
        headers=headers,
    )

    assert created.status_code == 201
    assert created.json()["synopsis"] == "Find genes containing HK domains"
    assert created.json()["aliases"] == ["Exercise 4", "HW4"]
    assert updated.json()["aliases"] == ["Homework 4"]
    assert blanked.status_code == 422


# ---------------------------------------------------------------------------
# The course form sends a cleared field as null (jsonBody maps '' -> null)
# ---------------------------------------------------------------------------


def test_clearing_a_help_policy_stores_blank_rather_than_failing(client: TestClient) -> None:
    """Clearing the policy field sent null into a NOT NULL column: a 500."""
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    created = client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "slug": "hw4", "title": "HW4", "prompt_body": "Prompt", "synopsis": "S",
            "pre_due_help_policy": "Hints only.", "post_due_help_policy": None,
        },
        headers=headers,
    )

    cleared = client.put(
        f"/courses/{course['slug']}/assignments/{created.json()['id']}",
        json={"pre_due_help_policy": None, "post_due_help_policy": None},
        headers=headers,
    )

    assert created.status_code == 201
    assert created.json()["post_due_help_policy"] == ""
    assert cleared.status_code == 200
    assert cleared.json()["pre_due_help_policy"] == ""
    assert cleared.json()["post_due_help_policy"] == ""


def test_nulling_a_required_assignment_field_is_a_validation_error(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    created = _create_assignment(client, headers, course, module_id=None, slug="hw4")

    for field in ("title", "prompt_body", "synopsis", "slug", "status"):
        resp = client.put(
            f"/courses/{course['slug']}/assignments/{created['id']}",
            json={field: None},
            headers=headers,
        )
        assert resp.status_code == 422, field
