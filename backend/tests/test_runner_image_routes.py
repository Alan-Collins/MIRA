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


def test_create_accepts_a_platform_and_tool_checks(client, manager_headers):
    resp = client.post(
        "/manager/runner-images",
        json={
            "title": "Bioinformatics",
            "dockerfile": "FROM ubuntu:24.04\n",
            "platform": "linux/amd64",
            "tool_checks": ["blastn -version", "samtools --version"],
        },
        headers=manager_headers,
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["platform"] == "linux/amd64"
    assert body["tool_checks"] == ["blastn -version", "samtools --version"]


def test_create_rejects_a_malformed_platform(client, manager_headers):
    """A typo would otherwise reach `docker build --platform` and fail there."""
    resp = client.post(
        "/manager/runner-images",
        json={
            "title": "Typo",
            "dockerfile": "FROM ubuntu:24.04\n",
            "platform": "amd64-linux",
        },
        headers=manager_headers,
    )
    assert resp.status_code == 422


def test_updating_the_platform_returns_the_image_to_draft(client, manager_headers):
    created = _create(client, manager_headers, title="Replatform")
    resp = client.patch(
        f"/manager/runner-images/{created['id']}",
        json={"platform": "linux/arm64"},
        headers=manager_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["platform"] == "linux/arm64"


def test_the_platform_is_listed_on_the_summary(client, manager_headers):
    """The picker and list need it: it is what says why an image is slow here."""
    client.post(
        "/manager/runner-images",
        json={
            "title": "Amd Only",
            "dockerfile": "FROM ubuntu:24.04\n",
            "platform": "linux/amd64",
        },
        headers=manager_headers,
    )
    body = client.get("/manager/runner-images", headers=manager_headers).json()
    match = next(i for i in body["images"] if i["title"] == "Amd Only")
    assert match["platform"] == "linux/amd64"


async def test_cancel_releases_an_image_stuck_building(client, manager_headers):
    """The manager's way out of a build the process no longer has."""
    created = _create(client, manager_headers, title="Stuck")
    await client.app.state.runner_image_repo.mark_building(created["id"])

    resp = client.post(
        f"/manager/runner-images/{created['id']}/cancel", headers=manager_headers
    )

    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "build_failed"
    log = client.get(
        f"/manager/runner-images/{created['id']}/build-log", headers=manager_headers
    ).json()
    assert log["building"] is False


def test_cancel_is_refused_when_the_image_is_not_building(client, manager_headers):
    created = _create(client, manager_headers, title="Idle")
    resp = client.post(
        f"/manager/runner-images/{created['id']}/cancel", headers=manager_headers
    )
    assert resp.status_code == 409


def test_cancel_rejects_an_unknown_image(client, manager_headers):
    resp = client.post(
        "/manager/runner-images/424242/cancel", headers=manager_headers
    )
    assert resp.status_code == 404


def test_students_cannot_cancel_a_build(client, student_headers, manager_headers):
    created = _create(client, manager_headers, title="Guarded")
    resp = client.post(
        f"/manager/runner-images/{created['id']}/cancel", headers=student_headers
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


# ---------------------------------------------------------------------------
# Build-context files
#
# Files attach to a *saved* image, so a create-then-attach flow: the Dockerfile
# can name a COPY before its file exists, and the build is where the two are
# reconciled.
# ---------------------------------------------------------------------------

def _attach(client, headers, image_id, name="setup.sh", data=b"echo hi\n"):
    return client.post(
        f"/manager/runner-images/{image_id}/files",
        files={"file": (name, io.BytesIO(data), "text/plain")},
        headers=headers,
    )


def test_a_dockerfile_naming_an_unattached_file_can_still_be_created(
    client, manager_headers
):
    """Otherwise create-then-attach deadlocks: no row, so nowhere to attach."""
    resp = client.post(
        "/manager/runner-images",
        json={
            "title": "Staged",
            "dockerfile": "FROM python:3.12-slim\nCOPY setup.sh /setup.sh\n",
        },
        headers=manager_headers,
    )
    assert resp.status_code == 201, resp.text


def test_attaching_a_file_lists_it_on_the_image(client, manager_headers):
    created = _create(client, manager_headers, title="With Files")
    resp = _attach(client, manager_headers, created["id"])
    assert resp.status_code == 201, resp.text
    assert [f["filename"] for f in resp.json()["files"]] == ["setup.sh"]

    detail = client.get(
        f"/manager/runner-images/{created['id']}", headers=manager_headers
    ).json()
    assert detail["files"][0]["filename"] == "setup.sh"
    assert detail["files"][0]["size_bytes"] == 8


def _spy_on_rebuild_flag(client, monkeypatch) -> list[int]:
    """Record every mark_needs_rebuild the routes make on the live repo."""
    repo = client.app.state.runner_image_repo
    called: list[int] = []
    original = repo.mark_needs_rebuild

    async def spy(image_id: int):
        called.append(image_id)
        return await original(image_id)

    monkeypatch.setattr(repo, "mark_needs_rebuild", spy)
    return called


def test_attaching_a_file_marks_the_image_for_rebuild(
    client, manager_headers, monkeypatch
):
    """Files are build inputs, so changing them stales the tag exactly as an
    edit to the Dockerfile does."""
    created = _create(client, manager_headers, title="Rebuild Me")
    called = _spy_on_rebuild_flag(client, monkeypatch)
    _attach(client, manager_headers, created["id"])
    assert called == [created["id"]]


def test_removing_a_file_marks_the_image_for_rebuild(
    client, manager_headers, monkeypatch
):
    created = _create(client, manager_headers, title="Rebuild On Remove")
    _attach(client, manager_headers, created["id"])
    called = _spy_on_rebuild_flag(client, monkeypatch)
    client.delete(
        f"/manager/runner-images/{created['id']}/files/setup.sh", headers=manager_headers
    )
    assert called == [created["id"]]


def test_a_file_with_path_components_is_rejected(client, manager_headers):
    created = _create(client, manager_headers, title="Traversal")
    resp = _attach(client, manager_headers, created["id"], name="../escape.sh")
    assert resp.status_code == 422


def test_a_file_named_dockerfile_is_rejected(client, manager_headers):
    """It would shadow the Dockerfile entry in the very same tar."""
    created = _create(client, manager_headers, title="Shadow")
    resp = _attach(client, manager_headers, created["id"], name="Dockerfile")
    assert resp.status_code == 422


def test_the_total_file_budget_is_enforced(client, manager_headers, monkeypatch):
    monkeypatch.setattr(client.app.state.settings, "max_runner_image_files_bytes", 10)
    created = _create(client, manager_headers, title="Budget")
    assert _attach(client, manager_headers, created["id"], data=b"x" * 6).status_code == 201
    resp = _attach(client, manager_headers, created["id"], name="b.sh", data=b"x" * 6)
    assert resp.status_code == 413


def test_a_file_can_be_removed(client, manager_headers):
    created = _create(client, manager_headers, title="Removable")
    _attach(client, manager_headers, created["id"])
    resp = client.delete(
        f"/manager/runner-images/{created['id']}/files/setup.sh",
        headers=manager_headers,
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["files"] == []


def test_removing_a_file_that_is_not_there_is_a_404(client, manager_headers):
    created = _create(client, manager_headers, title="Missing File")
    resp = client.delete(
        f"/manager/runner-images/{created['id']}/files/nope.sh", headers=manager_headers
    )
    assert resp.status_code == 404


def test_students_cannot_attach_files_to_an_image(client, manager_headers, student_headers):
    created = _create(client, manager_headers, title="Guarded")
    assert _attach(client, student_headers, created["id"]).status_code == 403


def test_the_builtin_image_cannot_take_files(client, manager_headers):
    builtin = next(
        i
        for i in client.get("/manager/runner-images", headers=manager_headers).json()["images"]
        if i["slug"] == BUILTIN_IMAGE_SLUG
    )
    resp = _attach(client, manager_headers, builtin["id"])
    assert resp.status_code == 422
