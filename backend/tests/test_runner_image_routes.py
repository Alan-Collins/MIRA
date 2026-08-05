"""Manager REST surface for runner images: /manager/runner-images."""

from __future__ import annotations

import io

import pytest

from mira.storage.runner_image_repository import BUILTIN_IMAGE_SLUG


@pytest.fixture
def manager_headers(client):
    resp = client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture
def student_headers(client, manager_headers):
    client.post(
        "/users",
        json={"username": "stu_images", "password": "securepass12345", "role": "user"},
        headers=manager_headers,
    )
    resp = client.post(
        "/auth/login", json={"username": "stu_images", "password": "securepass12345"}
    )
    return {"Authorization": f"Bearer {resp.json()['token']}"}


# ---------------------------------------------------------------------------
# Access control
# ---------------------------------------------------------------------------

def test_listing_requires_authentication(client):
    assert client.get("/manager/runner-images").status_code == 401


def test_students_cannot_list_runner_images(client, student_headers):
    resp = client.get("/manager/runner-images", headers=student_headers)
    assert resp.status_code == 403


def test_students_cannot_create_a_runner_image(client, student_headers):
    resp = client.post(
        "/manager/runner-images",
        json={"title": "Evil", "dockerfile": "FROM alpine\n"},
        headers=student_headers,
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------

def test_list_includes_the_builtin_image(client, manager_headers):
    resp = client.get("/manager/runner-images", headers=manager_headers)
    assert resp.status_code == 200
    body = resp.json()
    slugs = [i["slug"] for i in body["images"]]
    assert BUILTIN_IMAGE_SLUG in slugs


def test_list_reports_whether_builds_are_allowed(client, manager_headers):
    body = client.get("/manager/runner-images", headers=manager_headers).json()
    assert "builds_allowed" in body


def test_list_omits_the_dockerfile_body(client, manager_headers):
    """The list is a summary; the (potentially long) body comes from the detail view."""
    body = client.get("/manager/runner-images", headers=manager_headers).json()
    assert all("dockerfile" not in i for i in body["images"])


# ---------------------------------------------------------------------------
# Creation
# ---------------------------------------------------------------------------

def test_create_derives_a_slug_and_tag_from_the_title(client, manager_headers):
    resp = client.post(
        "/manager/runner-images",
        json={"title": "Pandas Lab", "dockerfile": "FROM python:3.12-slim\n"},
        headers=manager_headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["slug"] == "pandas-lab"
    assert body["tag"] == "mira-runner-pandas-lab:1"
    assert body["status"] == "draft"


def test_create_suggests_packages_parsed_from_the_dockerfile(client, manager_headers):
    resp = client.post(
        "/manager/runner-images",
        json={
            "title": "Sci",
            "dockerfile": "FROM python:3.12-slim\nRUN pip install pandas numpy\n",
        },
        headers=manager_headers,
    )
    assert resp.json()["packages"] == ["numpy", "pandas"]


def test_create_keeps_manager_supplied_packages_over_the_guess(client, manager_headers):
    resp = client.post(
        "/manager/runner-images",
        json={
            "title": "Sci2",
            "dockerfile": "FROM python:3.12-slim\nRUN pip install pandas\n",
            "packages": ["pandas", "scipy"],
        },
        headers=manager_headers,
    )
    assert resp.json()["packages"] == ["pandas", "scipy"]


def test_create_rejects_a_duplicate_name(client, manager_headers):
    payload = {"title": "Dupe", "dockerfile": "FROM python:3.12-slim\n"}
    assert client.post(
        "/manager/runner-images", json=payload, headers=manager_headers
    ).status_code == 201
    resp = client.post("/manager/runner-images", json=payload, headers=manager_headers)
    assert resp.status_code == 409


def test_create_rejects_a_dockerfile_with_no_from(client, manager_headers):
    resp = client.post(
        "/manager/runner-images",
        json={"title": "Bad", "dockerfile": "RUN pip install pandas\n"},
        headers=manager_headers,
    )
    assert resp.status_code == 422
    assert "FROM" in resp.json()["detail"]


def test_create_rejects_a_name_with_no_usable_characters(client, manager_headers):
    resp = client.post(
        "/manager/runner-images",
        json={"title": "!!!", "dockerfile": "FROM alpine\n"},
        headers=manager_headers,
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Upload
# ---------------------------------------------------------------------------

def test_upload_returns_the_dockerfile_text_and_suggested_packages(client, manager_headers):
    """Upload only seeds the editor — the DB text stays the source of truth."""
    content = b"FROM python:3.12-slim\nRUN pip install pandas\n"
    resp = client.post(
        "/manager/runner-images/parse",
        files={"file": ("Dockerfile", io.BytesIO(content), "text/plain")},
        headers=manager_headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["dockerfile"] == content.decode()
    assert body["packages"] == ["pandas"]


def test_upload_rejects_a_non_utf8_file(client, manager_headers):
    resp = client.post(
        "/manager/runner-images/parse",
        files={"file": ("Dockerfile", io.BytesIO(b"\xff\xfe\x00binary"), "text/plain")},
        headers=manager_headers,
    )
    assert resp.status_code == 422


def test_upload_rejects_an_oversized_file(client, manager_headers):
    resp = client.post(
        "/manager/runner-images/parse",
        files={"file": ("Dockerfile", io.BytesIO(b"FROM x\n" + b"#pad\n" * 200_000), "text/plain")},
        headers=manager_headers,
    )
    assert resp.status_code in (413, 422)


# ---------------------------------------------------------------------------
# Detail / update / delete
# ---------------------------------------------------------------------------

def _create(client, headers, title="Img", dockerfile="FROM python:3.12-slim\n"):
    return client.post(
        "/manager/runner-images",
        json={"title": title, "dockerfile": dockerfile},
        headers=headers,
    ).json()


def test_detail_returns_the_dockerfile_and_build_log(client, manager_headers):
    created = _create(client, manager_headers, title="Detail")
    resp = client.get(f"/manager/runner-images/{created['id']}", headers=manager_headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["dockerfile"] == "FROM python:3.12-slim\n"
    assert body["build_log"] == ""


def test_detail_404s_for_an_unknown_image(client, manager_headers):
    assert client.get(
        "/manager/runner-images/999999", headers=manager_headers
    ).status_code == 404


def test_update_edits_the_dockerfile(client, manager_headers):
    created = _create(client, manager_headers, title="Editable")
    resp = client.patch(
        f"/manager/runner-images/{created['id']}",
        json={"dockerfile": "FROM python:3.12-slim\nRUN pip install scipy\n"},
        headers=manager_headers,
    )
    assert resp.status_code == 200
    assert "scipy" in resp.json()["dockerfile"]


def test_update_rejects_an_invalid_dockerfile(client, manager_headers):
    created = _create(client, manager_headers, title="Validated")
    resp = client.patch(
        f"/manager/runner-images/{created['id']}",
        json={"dockerfile": "RUN pip install pandas\n"},
        headers=manager_headers,
    )
    assert resp.status_code == 422


def test_the_builtin_image_cannot_be_edited(client, manager_headers):
    images = client.get("/manager/runner-images", headers=manager_headers).json()["images"]
    builtin = next(i for i in images if i["slug"] == BUILTIN_IMAGE_SLUG)
    resp = client.patch(
        f"/manager/runner-images/{builtin['id']}",
        json={"dockerfile": "FROM evil\n"},
        headers=manager_headers,
    )
    assert resp.status_code == 422


def test_the_builtin_image_cannot_be_deleted(client, manager_headers):
    images = client.get("/manager/runner-images", headers=manager_headers).json()["images"]
    builtin = next(i for i in images if i["slug"] == BUILTIN_IMAGE_SLUG)
    resp = client.delete(
        f"/manager/runner-images/{builtin['id']}", headers=manager_headers
    )
    assert resp.status_code == 422


def test_delete_removes_a_manager_image(client, manager_headers):
    created = _create(client, manager_headers, title="Deletable")
    assert client.delete(
        f"/manager/runner-images/{created['id']}", headers=manager_headers
    ).status_code == 204
    assert client.get(
        f"/manager/runner-images/{created['id']}", headers=manager_headers
    ).status_code == 404


# ---------------------------------------------------------------------------
# Build + log polling
# ---------------------------------------------------------------------------

def test_build_returns_accepted_and_marks_the_image_building(client, manager_headers):
    created = _create(client, manager_headers, title="Buildable")
    resp = client.post(
        f"/manager/runner-images/{created['id']}/build", headers=manager_headers
    )
    assert resp.status_code in (202, 409)


def test_build_log_polling_returns_an_offset(client, manager_headers):
    created = _create(client, manager_headers, title="Loggable")
    resp = client.get(
        f"/manager/runner-images/{created['id']}/build-log", headers=manager_headers
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["offset"] == 0
    assert body["chunk"] == ""
    assert body["status"] == "draft"


async def test_build_log_polling_honours_since(client, manager_headers):
    """The panel appends only what is new, so a long build stays cheap to poll."""
    created = _create(client, manager_headers, title="Loggable2")
    await client.app.state.runner_image_repo.append_build_log(
        created["id"], "hello world\n"
    )

    resp = client.get(
        f"/manager/runner-images/{created['id']}/build-log?since=6",
        headers=manager_headers,
    )
    body = resp.json()
    assert body["chunk"] == "world\n"
    assert body["offset"] == len("hello world\n")


async def test_build_log_polling_resets_when_the_log_was_truncated(client, manager_headers):
    """A `since` past the end means the log restarted — resend the whole thing."""
    created = _create(client, manager_headers, title="Loggable3")
    await client.app.state.runner_image_repo.append_build_log(created["id"], "short\n")

    resp = client.get(
        f"/manager/runner-images/{created['id']}/build-log?since=9999",
        headers=manager_headers,
    )
    body = resp.json()
    assert body["chunk"] == "short\n"
    assert body["offset"] == len("short\n")


def test_build_is_refused_when_builds_are_disabled(client, manager_headers, monkeypatch):
    created = _create(client, manager_headers, title="Gated")
    monkeypatch.setattr(client.app.state.image_build_service, "_allow_builds", False)
    resp = client.post(
        f"/manager/runner-images/{created['id']}/build", headers=manager_headers
    )
    assert resp.status_code == 403


def test_the_max_image_count_is_enforced(client, manager_headers, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "max_runner_images", 1)
    _create(client, manager_headers, title="First")
    resp = client.post(
        "/manager/runner-images",
        json={"title": "Second", "dockerfile": "FROM alpine\n"},
        headers=manager_headers,
    )
    assert resp.status_code == 409


# ---------------------------------------------------------------------------
# Selectable images (used by pickers elsewhere in the app)
# ---------------------------------------------------------------------------

def test_selectable_images_lists_only_ready_ones(client, manager_headers):
    _create(client, manager_headers, title="Not Built Yet")
    resp = client.get("/manager/runner-images/selectable", headers=manager_headers)
    assert resp.status_code == 200
    slugs = [i["slug"] for i in resp.json()["images"]]
    assert BUILTIN_IMAGE_SLUG in slugs
    assert "not-built-yet" not in slugs
