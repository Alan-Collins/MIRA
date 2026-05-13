"""Manager course routes and student-safe assignment context."""

from __future__ import annotations

import os
import base64
from pathlib import Path
import zipfile
import io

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
    resp = client.post(
        "/courses",
        json={"slug": "cs1-spring", "title": "CS1 Spring", "timezone": "America/New_York"},
        headers=headers,
    )
    assert resp.status_code == 201
    return resp.json()


def _create_module_with_material(client: TestClient, headers: dict[str, str], course: dict) -> dict:
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"slug": "week-03", "title": "Week 3", "position": 3},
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


def test_course_routes_require_manager_role(client: TestClient) -> None:
    headers = _user_headers(client)

    resp = client.get("/courses", headers=headers)

    assert resp.status_code == 403


def test_manager_can_create_update_and_read_course_records(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)

    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"slug": "week-01", "title": "Week 1", "position": 1},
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
            "success_criteria": "Explains append side effects.",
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
    manager_headers = _manager_headers(client)
    user_headers = _user_headers(client)
    course = _create_course(client, manager_headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "slug": "locked-hw",
            "title": "Locked HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret solution",
            "release_at": "2026-05-09T12:00:00+00:00",
            "solution_visible_from": "2026-05-12T12:00:00+00:00",
        },
        headers=manager_headers,
    )

    locked = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/context?at=2026-05-10T12:00:00+00:00",
        headers=user_headers,
    )
    debug = client.get(
        f"/courses/{course['slug']}/assignments/locked-hw/debug?at=2026-05-10T12:00:00+00:00",
        headers=manager_headers,
    )

    assert locked.status_code == 200
    assert locked.json()["solution_body"] is None
    assert locked.json()["solution_locked_reason"] == "before_solution_visible_from"
    assert debug.status_code == 200
    assert debug.json()["solution_body"] == "Secret solution"
    assert debug.json()["solution_visible"] is False


def test_assignment_context_includes_solution_after_visible_from(client: TestClient) -> None:
    manager_headers = _manager_headers(client)
    user_headers = _user_headers(client)
    course = _create_course(client, manager_headers)
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
            "slug": "released-hw",
            "title": "Released HW",
            "prompt_body": "Solve it",
            "solution_body": "Secret solution",
            "release_at": "2026-05-09T12:00:00+00:00",
            "solution_visible_from": "2026-05-10T12:00:00+00:00",
        },
        headers=manager_headers,
    )

    resp = client.get(
        f"/courses/{course['slug']}/assignments/released-hw/context?at=2026-05-11T12:00:00+00:00",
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
    assert assignment["solution_body"] is None
    assert assignment["solution_locked_reason"] == "before_solution_visible_from"
    assert {
        "field": "solution_body",
        "reason": "before_solution_visible_from",
    } in assignment["withheld_content"]
    assert "Do the secret thing" not in resp.text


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
    assert "Visible body" in resp.text
    assert "Future body" not in resp.text
    assert context["withheld_content"][0]["reason"] == "before_available_from"


def test_manager_can_export_preview_and_import_course_package(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"slug": "week-03", "title": "Week 3", "position": 3},
        headers=headers,
    ).json()
    client.post(
        f"/courses/{course['slug']}/assignments",
        json={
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
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str):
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
                        {
                            "label": "Predict tuple item assignment raises TypeError.",
                            "description": None,
                        }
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


def test_manager_can_approve_reject_and_merge_objective_candidates(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    class FakeExtractionService:
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str):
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
                        {"label": f"{label} criterion A", "description": None},
                        {"label": f"{label} criterion B", "description": None},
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
    manual = client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": module["id"], "slug": "sequence-model", "label": "Sequence model"},
        headers=headers,
    ).json()
    merged = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidates[2]['id']}/merge",
        json={"objective_id": manual["id"]},
        headers=headers,
    )
    detail = client.get(f"/courses/{course['slug']}", headers=headers).json()

    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["approved_objective_id"] is not None
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    assert merged.status_code == 200
    assert merged.json()["status"] == "merged"
    assert merged.json()["approved_objective_id"] == manual["id"]
    assert sorted(item["slug"] for item in detail["objectives"]) == [
        "sequence-model",
        "tuple-mutability",
    ]


def _seed_candidate_with_criteria(client: TestClient, headers: dict[str, str], criteria: list[dict]):
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)

    captured_criteria = list(criteria)

    class FakeExtractionService:
        async def extract_for_module(self, *, course_run_slug: str, module_slug: str):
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
        {"label": "Identify tuple type", "description": "Differentiate tuples from lists."},
        {"label": "Predict TypeError", "description": None},
        {"label": "Explain immutability", "description": "Articulate why tuples cannot be mutated."},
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
    assert payload[0]["description"] == "Differentiate tuples from lists."
    assert payload[1]["description"] is None


def test_approve_candidate_with_no_criteria_succeeds(client: TestClient) -> None:
    headers = _manager_headers(client)
    course, _module, candidate = _seed_candidate_with_criteria(client, headers, [])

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
    assert rows.json() == []


def test_merge_candidate_does_not_auto_merge_criteria(client: TestClient) -> None:
    headers = _manager_headers(client)
    criteria_b = [
        {"label": "Candidate B criterion", "description": None},
        {"label": "Candidate B criterion 2", "description": None},
    ]
    course, module, candidate_b = _seed_candidate_with_criteria(client, headers, criteria_b)
    # Create objective A with its own criteria.
    objective_a = client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": module["id"], "slug": "sequence-model", "label": "Sequence model"},
        headers=headers,
    ).json()
    seeded = client.put(
        f"/courses/{course['slug']}/objectives/{objective_a['id']}",
        json={
            "criteria": [
                {"label": "A1", "description": None},
                {"label": "A2", "description": None},
            ]
        },
        headers=headers,
    )
    assert seeded.status_code == 200

    merged = client.post(
        f"/courses/{course['slug']}/objective-candidates/{candidate_b['id']}/merge",
        json={"objective_id": objective_a["id"]},
        headers=headers,
    )

    assert merged.status_code == 200
    rows = client.get(
        f"/courses/{course['slug']}/objectives/{objective_a['id']}/criteria",
        headers=headers,
    ).json()
    assert [c["label"] for c in rows] == ["A1", "A2"]


def test_objective_update_replaces_criteria_via_endpoint(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": module["id"], "slug": "tuple", "label": "Tuples"},
        headers=headers,
    ).json()

    first = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"label": "Old A", "description": None},
                {"label": "Old B", "description": None},
            ]
        },
        headers=headers,
    )
    assert first.status_code == 200
    second = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"label": "New X", "description": "explained"},
                {"label": "New Y", "description": None},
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
    assert rows[0]["description"] == "explained"


def test_objective_update_partial_reorder_preserves_ids(client: TestClient) -> None:
    headers = _manager_headers(client)
    course = _create_course(client, headers)
    module = _create_module_with_material(client, headers, course)
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={"module_id": module["id"], "slug": "tuple", "label": "Tuples"},
        headers=headers,
    ).json()
    seed = client.put(
        f"/courses/{course['slug']}/objectives/{objective['id']}",
        json={
            "criteria": [
                {"label": "C1", "description": None},
                {"label": "C2", "description": None},
                {"label": "C3", "description": None},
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
                {"label": "C3", "description": None},
                {"label": "C1", "description": None},
                {"label": "C2", "description": None},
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
