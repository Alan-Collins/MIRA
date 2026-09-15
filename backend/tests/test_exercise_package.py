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
        "/exercises/package",
        params={"exercise_ids": ",".join(str(i) for i in ids)},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    return resp.content


def _manifest(package: bytes) -> dict:
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        return json.loads(zf.read("exercises.json").decode())


def _import(client: TestClient, token: str, package: bytes, run_id: int, **extra) -> dict:
    resp = client.post(
        "/exercises/package/import",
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
    assert manifest["format"] == "mira-exercises"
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


def test_exports_a_manager_authored_exercise_too(client: TestClient):
    """Any exercise travels, not just a mentor's. A course exercise moving on its
    own is the same need — this one is good, take it — and the course package
    cannot serve it: importing one always creates a whole new run."""
    mgr = _manager_token(client)
    course = _course(client, mgr, "mgr-export-run")
    course_ex = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Course drill",
            "course_run_id": course["course"]["id"],
            "hidden_tests": "assert True",
            "objective_references": [
                {"objective_slug": "loop-invariants", "criterion_uids": []}
            ],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    exercise = _manifest(_export(client, mgr, [course_ex]))["exercises"][0]
    assert exercise["title"] == "Course drill"
    assert exercise["hidden_tests"] == "assert True"
    assert exercise["objective_slugs"] == ["loop-invariants"]


def test_export_requires_a_manager(client: TestClient):
    student = _user_token(client, "nosy")
    resp = client.get(
        "/exercises/package",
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
    asks before publishing one targeting nothing, so it cannot reach students
    untargeted by accident."""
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


def test_evidence_scope_travels_and_unmatched_slugs_are_reported(client: TestClient):
    """Scope slugs match against the destination run like objective slugs do:
    kept where they exist, dropped and reported where they do not."""
    mgr = _manager_token(client)
    source = _course(client, mgr, "src-scope-run")
    _user_token(client, "ada")
    ex_id = _make_custom(
        client, "ada", title="Scoped drill", course_run_id=source["course"]["id"],
    )
    _run(
        client.app.state.exercise_repo.update(
            ex_id,
            evidence_scope_json=json.dumps(
                {"sections": ["unit-1", "gone-section"], "modules": ["mod-1"]}
            ),
        )
    )
    package = _export(client, mgr, [ex_id])
    assert _manifest(package)["exercises"][0]["evidence_scope"] == {
        "sections": ["unit-1", "gone-section"], "modules": ["mod-1"],
    }
    target = _course(client, mgr, "dst-scope-run")

    result = _import(client, mgr, package, target["course"]["id"])

    assert result["imported"][0]["unmatched_evidence_scope"] == {
        "sections": ["gone-section"], "modules": [],
    }
    created = client.get(
        "/exercises?kind=pair_coding", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    match = [e for e in created if e["title"] == "Scoped drill"][0]
    assert match["evidence_scope"] == {"sections": ["unit-1"], "modules": ["mod-1"]}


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
        "/exercises/package/preview",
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
        "/exercises/package/import",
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
        "/exercises/package/import",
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
        "/exercises/package/import",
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


# --- what a manager-authored exercise carries that a mentor's cannot --------


def _upload(client: TestClient, token: str, exercise_id: int, name: str, data: bytes):
    return client.post(
        f"/exercises/{exercise_id}/files",
        files={"file": (name, data, "text/csv")},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_package_carries_data_files(client: TestClient):
    """A course exercise's data files are part of what it *is* — its setup script
    and hidden tests are written against them. The mentor path never needed this
    (there is no tool for a mentor to attach one), which is why the guard used to
    refuse course exercises rather than drop their files silently."""
    mgr = _manager_token(client)
    course = _course(client, mgr, "files-run")
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Data drill",
            "course_run_id": course["course"]["id"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    assert _upload(client, mgr, ex_id, "data.csv", b"a,b\n1,2\n").status_code in (200, 201)

    package = _export(client, mgr, [ex_id])
    exercise = _manifest(package)["exercises"][0]
    assert [f["filename"] for f in exercise["data_files"]] == ["data.csv"]
    with zipfile.ZipFile(io.BytesIO(package)) as zf:
        assert zf.read(exercise["data_files"][0]["path"]) == b"a,b\n1,2\n"


def test_import_restores_data_files(client: TestClient):
    mgr = _manager_token(client)
    course = _course(client, mgr, "files-src")
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Data round trip",
            "course_run_id": course["course"]["id"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    _upload(client, mgr, ex_id, "data.csv", b"payload")
    package = _export(client, mgr, [ex_id])

    target = _course(client, mgr, "files-dst")
    result = _import(client, mgr, package, target["course"]["id"])
    imported_id = result["imported"][0]["exercise_id"]

    listed = client.get(
        f"/exercises/{imported_id}/files", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    assert [f["filename"] for f in listed] == ["data.csv"]


def test_package_carries_the_runner_image_as_a_recipe(client: TestClient):
    """An image tarball is GB-scale and host-specific; the Dockerfile is a few
    hundred bytes and builds for whatever host receives it. Same reasoning as the
    course package."""
    mgr = _manager_token(client)
    image = client.post(
        "/manager/runner-images",
        json={
            "title": "Pandas image",
            "dockerfile": "FROM mira-runner:1\nRUN pip install pandas\n",
            "packages": ["pandas"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert image.status_code == 201, image.text
    image_id = image.json()["id"]
    course = _course(client, mgr, "image-run")
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Image drill",
            "course_run_id": course["course"]["id"],
            "runner_image_id": image_id,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]

    manifest = _manifest(_export(client, mgr, [ex_id]))
    assert manifest["exercises"][0]["runner_image_slug"]
    recipe = manifest["runner_images"][0]
    assert "pip install pandas" in recipe["dockerfile"]
    assert recipe["packages"] == ["pandas"]


def test_import_reuses_an_existing_image_of_the_same_slug(client: TestClient):
    """Never overwritten: a second package sharing an image must not reset a
    working build back to draft or replace a Dockerfile edited locally."""
    mgr = _manager_token(client)
    created = client.post(
        "/manager/runner-images",
        json={
            "title": "Shared image",
            "dockerfile": "FROM mira-runner:1\n",
            "packages": [],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()
    course = _course(client, mgr, "image-src")
    ex_id = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Shared image drill",
            "course_run_id": course["course"]["id"],
            "runner_image_id": created["id"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    ).json()["id"]
    package = _export(client, mgr, [ex_id])

    target = _course(client, mgr, "image-dst")
    result = _import(client, mgr, package, target["course"]["id"])
    imported = client.get(
        f"/exercises?kind=pair_coding", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    match = [
        e for e in imported if e["id"] == result["imported"][0]["exercise_id"]
    ][0]
    assert match["runner_image_id"] == created["id"]

    images = client.get(
        "/manager/runner-images", headers={"Authorization": f"Bearer {mgr}"}
    ).json()["images"]
    assert len([i for i in images if i["slug"] == created["slug"]]) == 1


def test_export_refuses_a_test_draft(client: TestClient):
    """A scratch row holding a manager's in-progress config, not an exercise."""
    mgr = _manager_token(client)
    draft = client.post(
        "/exercises/test-draft",
        json={"kind": "pair_coding", "title": "Scratch", "course_run_id": None},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert draft.status_code == 200, draft.text
    draft_id = draft.json()["draft_exercise_id"]

    resp = client.get(
        "/exercises/package",
        params={"exercise_ids": str(draft_id)},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    assert resp.status_code == 422


def test_import_keeps_the_source_slug_when_it_is_free(client: TestClient):
    """A course exercise already has a slug, and it is what its course package
    and any external reference call it. Re-deriving one from the title would
    rename it for no reason."""
    mgr = _manager_token(client)
    course = _course(client, mgr, "slug-src-run")
    client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Slugged drill",
            "slug": "week-03-drill",
            "course_run_id": course["course"]["id"],
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    listed = client.get(
        "/exercises?kind=pair_coding", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    ex_id = [e for e in listed if e["title"] == "Slugged drill"][0]["id"]

    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "slug-dst-run")
    result = _import(client, mgr, package, target["course"]["id"])
    assert result["imported"][0]["slug"] == "week-03-drill"


def test_import_of_an_ai_assisted_dev_exercise_round_trips(client: TestClient):
    """The kind a mentor cannot author, and the one with the most authoring state."""
    mgr = _manager_token(client)
    course = _course(client, mgr, "aidev-src")
    client.post(
        "/exercises",
        json={
            "kind": "ai_assisted_dev",
            "title": "Build a tool",
            "course_run_id": course["course"]["id"],
            "invocation_contract": "wordcount FILE",
            "decision_points": [{"text": "How are ties broken?"}],
            # A check must invoke the tool the contract names.
            "hidden_checks": [
                {"label": "counts words", "code": "wordcount sample.txt"}
            ],
            "submission_limit": 0,
        },
        headers={"Authorization": f"Bearer {mgr}"},
    )
    listed = client.get(
        "/exercises?kind=ai_assisted_dev", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    ex_id = [e for e in listed if e["title"] == "Build a tool"][0]["id"]

    package = _export(client, mgr, [ex_id])
    target = _course(client, mgr, "aidev-dst")
    _import(client, mgr, package, target["course"]["id"])

    after = client.get(
        "/exercises?kind=ai_assisted_dev", headers={"Authorization": f"Bearer {mgr}"}
    ).json()
    match = [e for e in after if e["course_run_id"] == target["course"]["id"]][0]
    assert match["invocation_contract"] == "wordcount FILE"
    assert match["decision_points"][0]["text"] == "How are ties broken?"
    assert match["hidden_checks"][0]["label"] == "counts words"
    # 0 means unlimited and must not be coerced into the default of 3.
    assert match["submission_limit"] == 0
