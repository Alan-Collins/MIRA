"""Moving mentor-authored exercises between deployments.

A mentor exercise is built for one student, on one deployment. Carrying it to
another can only mean one thing — it arrives as a *course* exercise, because the
student it was built for does not exist there and inventing them would be worse
than useless. So import is promotion across a deployment boundary, and lands a
draft for the receiving manager to scope and publish.

Unlike a course package, this imports into an **existing** run: the whole point
is adopting one good exercise into a live course, which `CoursePackageImporter`
cannot do (it always creates a new run).
"""

from __future__ import annotations

import asyncio
import base64
import io
import json
import zipfile

from fastapi.testclient import TestClient

from .conftest import app_uid


def _run(coro):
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


def _course(client: TestClient, token: str, slug: str, objective_slugs=("loop-invariants",)) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    course = client.post(
        "/courses", json={"slug": slug, "title": f"Course {slug}"}, headers=headers
    ).json()
    section = client.post(
        f"/courses/{slug}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers=headers,
    ).json()
    module = client.post(
        f"/courses/{slug}/modules",
        json={"section_id": section["id"], "slug": "mod-1", "title": "Module 1", "position": 1},
        headers=headers,
    ).json()
    for objective_slug in objective_slugs:
        client.post(
            f"/courses/{slug}/objectives",
            json={
                "module_id": module["id"],
                "slug": objective_slug,
                "label": objective_slug.replace("-", " ").title(),
                "description": "Objective description.",
                "criteria": [{"label": "Student demonstrates it"}],
            },
            headers=headers,
        )
    return {"course": course, "module": module}


def _make_custom(client: TestClient, username: str, **fields) -> int:
    repo = client.app.state.exercise_repo
    uid = _run(app_uid(client, username))
    fields.setdefault("kind", "pair_coding")
    fields.setdefault("title", "Mentor drill")
    ex = _run(
        repo.create_user_exercise(
            created_by_user_id=str(uid), target_user_id=str(uid), **fields
        )
    )
    return ex.id


def _export(client: TestClient, token: str, ids: list[int]) -> bytes:
    resp = client.get(
        "/exercises/custom-package",
        params={"exercise_ids": ",".join(str(i) for i in ids)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.content


def _manifest(package: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        return json.loads(zf.read("mentor-exercises.json").decode())


def _import(client: TestClient, token: str, package: bytes, run_id: int, **extra) -> dict:
    resp = client.post(
        "/exercises/custom-package/import",
        json={
            "package_base64": base64.b64encode(package).decode(),
            "course_run_id": run_id,
            **extra,
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


# --- export ---------------------------------------------------------------


def test_package_carries_the_whole_design(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "export-run")
    _user_token(client, "ada")
    ex_id = _make_custom(
        client,
        "ada",
        title="Invariant drill",
        description="Work it out.",
        manager_prompt="Nudge, never state.",
        course_run_id=course["course"]["id"],
        objective_ids_json=json.dumps(["loop-invariants"]),
        starter_code="def total(xs):\n    ...\n",
        hidden_tests="assert True",
        before_script="echo seed > data.txt",
        completion_criteria="States the invariant.",
    )

    manifest = _manifest(_export(client, mgr, [ex_id]))
    assert manifest["format"] == "mira-mentor-exercises"
    exercise = manifest["exercises"][0]
    assert exercise["title"] == "Invariant drill"
    assert exercise["manager_prompt"] == "Nudge, never state."
    assert exercise["starter_code"] == "def total(xs):\n    ...\n"
    assert exercise["hidden_tests"] == "assert True"
    assert exercise["before_script"] == "echo seed > data.txt"
    assert exercise["completion_criteria"] == "States the invariant."
    assert exercise["objective_slugs"] == ["loop-invariants"]


def test_package_carries_prediction_snippets(client: TestClient):
    mgr = _manager_token(client)
    _user_token(client, "ada")
    ex_id = _make_custom(
        client,
        "ada",
        kind="predict_run",
        title="Trace these",
        prediction_items_json=json.dumps(
            [{"item_uid": "a", "language": "python", "code": "print(1 + 1)"}]
        ),
    )
    exercise = _manifest(_export(client, mgr, [ex_id]))["exercises"][0]
    assert exercise["prediction_items"][0]["code"] == "print(1 + 1)"


def test_package_never_carries_the_student(client: TestClient):
    """Nothing about the student it was built for travels: the receiving
    deployment has no such person, and their identity is not the exercise."""
    mgr = _manager_token(client)
    _user_token(client, "ada")
    ex_id = _make_custom(client, "ada", title="Private drill")

    raw = _export(client, mgr, [ex_id]).decode("utf-8", "ignore")
    assert "ada" not in raw
    exercise = _manifest(_export(client, mgr, [ex_id]))["exercises"][0]
    assert "target_user_id" not in exercise
    assert "created_by_user_id" not in exercise


def test_export_refuses_an_exercise_that_is_not_mentor_authored(client: TestClient):
    """The endpoint exports mentor-authored exercises; a course exercise already
    travels in the course package."""
    mgr = _manager_token(client)
    course_ex = client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Course drill"},
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    resp = client.get(
        "/exercises/custom-package",
        params={"exercise_ids": str(course_ex)},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 422


def test_export_requires_a_manager(client: TestClient):
    student = _user_token(client, "nosy")
    resp = client.get(
        "/exercises/custom-package",
        params={"exercise_ids": "1"},
        headers={"Authorization": f"Bearer {student}"},
    )
    assert resp.status_code == 403


# --- import ---------------------------------------------------------------


def test_import_creates_a_draft_course_exercise(client: TestClient):
    mgr = _manager_token(client)
    source = _course(client, mgr, "src-run")
    _user_token(client, "ada")
    ex_id = _make_custom(
        client,
        "ada",
        title="Imported drill",
        course_run_id=source["course"]["id"],
        objective_ids_json=json.dumps(["loop-invariants"]),
        hidden_tests="assert True",
    )
    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "dst-run")

    result = _import(client, mgr, package, target["course"]["id"])
    assert len(result["imported"]) == 1

    created = client.get(
        "/exercises?kind=pair_coding", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    match = [e for e in created if e["title"] == "Imported drill"]
    assert len(match) == 1
    assert match[0]["status"] == "draft"
    assert match[0]["target_user_id"] is None
    assert match[0]["course_run_id"] == target["course"]["id"]
    assert match[0]["hidden_tests"] == "assert True"


def test_import_matches_objectives_by_slug_in_the_destination_run(client: TestClient):
    mgr = _manager_token(client)
    source = _course(client, mgr, "src-slug-run")
    _user_token(client, "ada")
    ex_id = _make_custom(
        client,
        "ada",
        title="Slug drill",
        course_run_id=source["course"]["id"],
        objective_ids_json=json.dumps(["loop-invariants"]),
    )
    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "dst-slug-run")

    _import(client, mgr, package, target["course"]["id"])
    created = client.get(
        "/exercises?kind=pair_coding", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    match = [e for e in created if e["title"] == "Slug drill"][0]
    assert [r["objective_slug"] for r in match["objective_references"]] == [
        "loop-invariants"
    ]


def test_import_drops_unmatched_slugs_and_reports_them(client: TestClient):
    """A draft the manager must scope before publishing — and the publish guard
    refuses to publish one targeting nothing, so it cannot silently reach
    students unscoreable."""
    mgr = _manager_token(client)
    source = _course(
        client, mgr, "src-miss-run", objective_slugs=("loop-invariants", "recursion")
    )
    _user_token(client, "ada")
    ex_id = _make_custom(
        client,
        "ada",
        title="Partly matched",
        course_run_id=source["course"]["id"],
        objective_ids_json=json.dumps(["loop-invariants", "recursion"]),
    )
    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "dst-miss-run", objective_slugs=("loop-invariants",))

    result = _import(client, mgr, package, target["course"]["id"])
    assert result["imported"][0]["unmatched_objective_slugs"] == ["recursion"]

    created = client.get(
        "/exercises?kind=pair_coding", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    match = [e for e in created if e["title"] == "Partly matched"][0]
    assert [r["objective_slug"] for r in match["objective_references"]] == [
        "loop-invariants"
    ]


def test_import_renames_a_title_that_already_exists(client: TestClient):
    """Titles are unique per kind. Failing the whole transfer over a name is
    worse than landing it under one the manager can change in the form."""
    mgr = _manager_token(client)
    _user_token(client, "ada")
    ex_id = _make_custom(client, "ada", title="Clashing drill")
    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "dst-clash-run")
    client.post(
        "/exercises",
        json={"kind": "pair_coding", "title": "Clashing drill"},
        headers={"Authorization": f"Bearer {mgr}"},
    )

    result = _import(client, mgr, package, target["course"]["id"])
    assert result["imported"][0]["title"] != "Clashing drill"
    assert result["imported"][0]["renamed_from"] == "Clashing drill"


def test_import_gives_each_exercise_a_slug_unique_in_the_run(client: TestClient):
    mgr = _manager_token(client)
    _user_token(client, "ada")
    first = _make_custom(client, "ada", title="Same Name")
    second = _make_custom(client, "ada", title="Same name")
    package = _export(client, mgr, [first, second])
    target = _course(client, mgr, "dst-slug-unique")

    result = _import(client, mgr, package, target["course"]["id"])
    slugs = [item["slug"] for item in result["imported"]]
    assert len(slugs) == len(set(slugs))


def test_preview_reports_what_import_would_do_without_creating_it(client: TestClient):
    mgr = _manager_token(client)
    _user_token(client, "ada")
    ex_id = _make_custom(client, "ada", title="Preview drill")
    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "dst-preview-run")

    resp = client.post(
        "/exercises/custom-package/preview",
        json={
            "package_base64": base64.b64encode(package).decode(),
            "course_run_id": target["course"]["id"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 200
    assert resp.json()["exercises"][0]["title"] == "Preview drill"

    created = client.get(
        "/exercises?kind=pair_coding", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    assert [e for e in created if e["title"] == "Preview drill"] == []


def test_import_rejects_a_package_that_is_not_a_zip(client: TestClient):
    mgr = _manager_token(client)
    target = _course(client, mgr, "dst-badzip-run")
    resp = client.post(
        "/exercises/custom-package/import",
        json={
            "package_base64": base64.b64encode(b"not a zip").decode(),
            "course_run_id": target["course"]["id"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 422


def test_import_rejects_an_unknown_course_run(client: TestClient):
    mgr = _manager_token(client)
    _user_token(client, "ada")
    ex_id = _make_custom(client, "ada", title="Nowhere drill")
    package = _export(client, mgr, [ex_id])

    resp = client.post(
        "/exercises/custom-package/import",
        json={
            "package_base64": base64.b64encode(package).decode(),
            "course_run_id": 999999,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 404


def test_import_requires_a_manager(client: TestClient):
    student = _user_token(client, "nosy2")
    resp = client.post(
        "/exercises/custom-package/import",
        json={"package_base64": "", "course_run_id": 1},
        headers={"Authorization": f"Bearer {student}"},
    )
    assert resp.status_code == 403


def test_round_trip_preserves_the_design(client: TestClient):
    """Export then import must yield the same exercise, not a lossy echo of it."""
    mgr = _manager_token(client)
    source = _course(client, mgr, "rt-src")
    _user_token(client, "ada")
    ex_id = _make_custom(
        client,
        "ada",
        kind="broken_code",
        title="Round trip",
        description="Find the bug.",
        manager_prompt="Intent / bug / fix.",
        course_run_id=source["course"]["id"],
        objective_ids_json=json.dumps(["loop-invariants"]),
        starter_code="def f():\n    return 0\n",
        starter_code_language="python",
        hidden_tests="assert f() == 1",
        before_script="echo setup",
    )
    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "rt-dst")
    _import(client, mgr, package, target["course"]["id"])

    created = client.get(
        "/exercises?kind=broken_code", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    match = [e for e in created if e["title"] == "Round trip"][0]
    assert match["description"] == "Find the bug."
    assert match["manager_prompt"] == "Intent / bug / fix."
    assert match["starter_code"] == "def f():\n    return 0\n"
    assert match["starter_code_language"] == "python"
    assert match["hidden_tests"] == "assert f() == 1"
    assert match["before_script"] == "echo setup"
