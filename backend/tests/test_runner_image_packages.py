"""Runner images travel with a course package as Dockerfile text, never as bytes.

An image tarball is GB-scale; the Dockerfile is a few hundred bytes. So the
package carries the recipe and the importing deployment builds it, which also
means the image is built for *that* host rather than shipped from another.
"""

from __future__ import annotations

import base64
import io
import json
import zipfile

import pytest


@pytest.fixture
def headers(client):
    resp = client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    )
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture
def image(client, headers):
    return client.post(
        "/manager/runner-images",
        json={
            "title": "Pandas Lab",
            "dockerfile": "FROM python:3.12-slim\nRUN pip install pandas\n",
            "description": "Python with pandas.",
            "packages": ["pandas"],
            "default_mem_limit_mb": 512,
            "platform": "linux/amd64",
            "tool_checks": ["blastn -version"],
        },
        headers=headers,
    ).json()


@pytest.fixture
def run_with_image(client, headers, image):
    run = client.post(
        "/courses", json={"slug": "run1", "title": "Run 1"}, headers=headers
    ).json()
    section = client.post(
        f"/courses/{run['slug']}/sections",
        json={"slug": "sec1", "title": "Sec 1", "runner_image_id": image["id"]},
        headers=headers,
    ).json()
    module = client.post(
        f"/courses/{run['slug']}/modules",
        json={"section_id": section["id"], "slug": "mod1", "title": "Mod 1"},
        headers=headers,
    ).json()
    client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Ex",
            "slug": "ex1",
            "description": "d",
            "manager_prompt": "p",
            "course_run_id": run["id"],
            "module_id": module["id"],
            "runner_image_id": image["id"],
        },
        headers=headers,
    )
    return run


def _course_json(client, headers, run_slug):
    resp = client.get(f"/courses/{run_slug}/package", headers=headers)
    assert resp.status_code == 200, resp.text
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        return json.loads(zf.read("course.json"))


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

def test_the_package_carries_the_dockerfile_text(client, headers, run_with_image):
    body = _course_json(client, headers, run_with_image["slug"])
    images = body["runner_images"]
    assert len(images) == 1
    assert "pip install pandas" in images[0]["dockerfile"]


def test_the_package_carries_the_description_and_packages(
    client, headers, run_with_image
):
    """These are what the mentor is told about the environment, so they must survive."""
    image = _course_json(client, headers, run_with_image["slug"])["runner_images"][0]
    assert image["description"] == "Python with pandas."
    assert image["packages"] == ["pandas"]
    assert image["default_mem_limit_mb"] == 512


def test_the_package_carries_the_platform_and_tool_checks(
    client, headers, run_with_image
):
    """Both are build inputs, and the importing deployment is the one that builds.

    Losing the platform is the exact bug this pair of fields exists for: an
    amd64-only toolchain re-imported on an arm host would build for the host and
    produce binaries that fail only when a student runs them.
    """
    image = _course_json(client, headers, run_with_image["slug"])["runner_images"][0]
    assert image["platform"] == "linux/amd64"
    assert image["tool_checks"] == ["blastn -version"]


def test_the_package_never_carries_build_state(client, headers, run_with_image):
    """Build status and digests belong to the exporting host, not the recipe."""
    image = _course_json(client, headers, run_with_image["slug"])["runner_images"][0]
    for field in ("status", "image_digest", "build_log", "built_at", "size_bytes", "id"):
        assert field not in image


def test_sections_reference_the_image_by_slug(client, headers, run_with_image):
    """Row ids are meaningless in another deployment; the slug is the identity."""
    body = _course_json(client, headers, run_with_image["slug"])
    assert body["sections"][0]["runner_image_slug"] == "pandas-lab"
    assert "runner_image_id" not in body["sections"][0]


def test_exercises_reference_the_image_by_slug(client, headers, run_with_image):
    body = _course_json(client, headers, run_with_image["slug"])
    assert body["exercises"][0]["runner_image_slug"] == "pandas-lab"


def test_a_run_with_no_custom_images_exports_an_empty_list(client, headers):
    client.post("/courses", json={"slug": "bare", "title": "Bare"}, headers=headers)
    body = _course_json(client, headers, "bare")
    assert body["runner_images"] == []


# ---------------------------------------------------------------------------
# Import
# ---------------------------------------------------------------------------

def _import_package(client, headers, run_slug, *, mutate=None):
    """Round-trip a package back into the same deployment, optionally edited."""
    raw = client.get(f"/courses/{run_slug}/package", headers=headers).content
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        entries = {name: zf.read(name) for name in zf.namelist()}

    body = json.loads(entries["course.json"])
    body["run"]["slug"] = "run2"
    body["template"]["slug"] = "tpl2"
    if mutate is not None:
        mutate(body)
    entries["course.json"] = json.dumps(body).encode()

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return client.post(
        "/courses/packages/import",
        json={"package_base64": base64.b64encode(out.getvalue()).decode()},
        headers=headers,
    )


def test_import_creates_a_new_image_as_a_draft(client, headers, run_with_image):
    """The package carries a recipe, so nothing is runnable until it is built here."""
    def _rename(body):
        body["runner_images"][0]["slug"] = "pandas-lab-copy"
        for section in body["sections"]:
            if section.get("runner_image_slug") == "pandas-lab":
                section["runner_image_slug"] = "pandas-lab-copy"
        for exercise in body["exercises"]:
            if exercise.get("runner_image_slug") == "pandas-lab":
                exercise["runner_image_slug"] = "pandas-lab-copy"

    resp = _import_package(client, headers, run_with_image["slug"], mutate=_rename)
    assert resp.status_code in (200, 201), resp.text

    images = client.get("/manager/runner-images", headers=headers).json()["images"]
    imported = next(i for i in images if i["slug"] == "pandas-lab-copy")
    assert imported["status"] == "draft"
    assert imported["packages"] == ["pandas"]
    assert imported["default_mem_limit_mb"] == 512
    assert imported["platform"] == "linux/amd64"

    detail = client.get(
        f"/manager/runner-images/{imported['id']}", headers=headers
    ).json()
    assert detail["tool_checks"] == ["blastn -version"]


def test_import_reuses_an_image_that_already_exists(client, headers, run_with_image):
    """A second course sharing an image must not reset a working build to draft."""
    resp = _import_package(client, headers, run_with_image["slug"])
    assert resp.status_code in (200, 201), resp.text

    images = client.get("/manager/runner-images", headers=headers).json()["images"]
    assert len([i for i in images if i["slug"] == "pandas-lab"]) == 1


def test_the_imported_course_points_at_the_imported_image(client, headers, run_with_image):
    resp = _import_package(client, headers, run_with_image["slug"])
    assert resp.status_code in (200, 201), resp.text

    images = client.get("/manager/runner-images", headers=headers).json()["images"]
    image_id = next(i for i in images if i["slug"] == "pandas-lab")["id"]
    # The importer suffixes the target slug to avoid clobbering the source run.
    target_slug = resp.json()["target_slug"]
    sections = client.get(f"/courses/{target_slug}/sections", headers=headers).json()
    assert sections[0]["runner_image_id"] == image_id
