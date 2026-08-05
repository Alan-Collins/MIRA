"""Image selection on sections, modules and exercises, plus the re-image sweep."""

from __future__ import annotations

import pytest


@pytest.fixture
def headers(client):
    resp = client.post(
        "/auth/login", json={"username": "admin", "password": "StrongAdminPass1"}
    )
    return {"Authorization": f"Bearer {resp.json()['token']}"}


@pytest.fixture
def image(client, headers):
    """A ready-to-use image (build is faked; only the row's state matters here)."""
    created = client.post(
        "/manager/runner-images",
        json={"title": "Pandas Lab", "dockerfile": "FROM python:3.12-slim\n"},
        headers=headers,
    ).json()
    return created


@pytest.fixture
def run(client, headers):
    return client.post(
        "/courses",
        json={"slug": "run1", "title": "Run 1"},
        headers=headers,
    ).json()


def _section(client, headers, run, **extra):
    return client.post(
        f"/courses/{run['slug']}/sections",
        json={"slug": "sec1", "title": "Sec 1", **extra},
        headers=headers,
    ).json()


def _module(client, headers, run, section, **extra):
    return client.post(
        f"/courses/{run['slug']}/modules",
        json={"section_id": section["id"], "slug": "mod1", "title": "Mod 1", **extra},
        headers=headers,
    ).json()


# ---------------------------------------------------------------------------
# Section / module selection
# ---------------------------------------------------------------------------

def test_a_section_can_be_created_with_an_image(client, headers, run, image):
    section = _section(client, headers, run, runner_image_id=image["id"])
    assert section["runner_image_id"] == image["id"]


def test_a_sections_image_can_be_changed(client, headers, run, image):
    section = _section(client, headers, run)
    assert section["runner_image_id"] is None
    resp = client.put(
        f"/courses/{run['slug']}/sections/{section['id']}",
        json={"runner_image_id": image["id"]},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["runner_image_id"] == image["id"]


def test_a_sections_image_can_be_cleared(client, headers, run, image):
    section = _section(client, headers, run, runner_image_id=image["id"])
    resp = client.put(
        f"/courses/{run['slug']}/sections/{section['id']}",
        json={"runner_image_id": None},
        headers=headers,
    )
    assert resp.json()["runner_image_id"] is None


def test_a_module_can_override_its_sections_image(client, headers, run, image):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section, runner_image_id=image["id"])
    assert module["runner_image_id"] == image["id"]


def test_selecting_an_unknown_image_is_rejected(client, headers, run):
    resp = client.post(
        f"/courses/{run['slug']}/sections",
        json={"slug": "s2", "title": "S2", "runner_image_id": 999999},
        headers=headers,
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Inherited default (what the exercise form pre-fills)
# ---------------------------------------------------------------------------

def test_the_inherited_default_reports_the_modules_own_image(
    client, headers, run, image
):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section, runner_image_id=image["id"])
    resp = client.get(
        f"/courses/{run['slug']}/modules/{module['id']}/default-image",
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["runner_image_id"] == image["id"]
    assert body["source"] == "module"


def test_the_inherited_default_falls_back_to_the_section(client, headers, run, image):
    section = _section(client, headers, run, runner_image_id=image["id"])
    module = _module(client, headers, run, section)
    body = client.get(
        f"/courses/{run['slug']}/modules/{module['id']}/default-image",
        headers=headers,
    ).json()
    assert body["runner_image_id"] == image["id"]
    assert body["source"] == "section"


def test_the_inherited_default_is_the_deployment_default_when_unset(
    client, headers, run
):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section)
    body = client.get(
        f"/courses/{run['slug']}/modules/{module['id']}/default-image",
        headers=headers,
    ).json()
    assert body["runner_image_id"] is None
    assert body["source"] == "default"


# ---------------------------------------------------------------------------
# Per-module re-image sweep
# ---------------------------------------------------------------------------

def _exercise(client, headers, module, title="Ex", **extra):
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": title,
            "description": "d",
            "manager_prompt": "p",
            "module_id": module["id"],
            **extra,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _get_exercise(client, headers, exercise_id):
    listing = client.get("/exercises?kind=pair_coding", headers=headers).json()
    return next(e for e in listing if e["id"] == exercise_id)


def test_the_sweep_previews_how_many_exercises_would_change(
    client, headers, run, image
):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section, runner_image_id=image["id"])
    _exercise(client, headers, module)
    _exercise(client, headers, module, title="Ex Two")

    resp = client.get(
        f"/courses/{run['slug']}/modules/{module['id']}/apply-image",
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["would_change"] == 2
    assert body["runner_image_id"] == image["id"]


def test_the_sweep_applies_the_modules_image_to_its_exercises(
    client, headers, run, image
):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section, runner_image_id=image["id"])
    ex = _exercise(client, headers, module)

    resp = client.post(
        f"/courses/{run['slug']}/modules/{module['id']}/apply-image",
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["changed"] == 1

    assert _get_exercise(client, headers, ex["id"])["runner_image_id"] == image["id"]


def test_the_sweep_reports_nothing_to_do_when_already_aligned(
    client, headers, run, image
):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section, runner_image_id=image["id"])
    _exercise(client, headers, module)
    client.post(
        f"/courses/{run['slug']}/modules/{module['id']}/apply-image",
        headers=headers,
    )
    second = client.post(
        f"/courses/{run['slug']}/modules/{module['id']}/apply-image",
        headers=headers,
    )
    assert second.json()["changed"] == 0


def test_the_sweep_404s_for_an_unknown_module(client, headers, run):
    resp = client.post(
        f"/courses/{run['slug']}/modules/999999/apply-image", headers=headers
    )
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# Exercise-level selection
# ---------------------------------------------------------------------------

def test_an_exercise_can_be_created_with_an_image(client, headers, run, image):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section)
    ex = _exercise(client, headers, module, runner_image_id=image["id"])
    assert ex["runner_image_id"] == image["id"]


def test_an_exercises_image_can_be_changed(client, headers, run, image):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section)
    ex = _exercise(client, headers, module)
    resp = client.put(
        f"/exercises/{ex['id']}",
        json={"runner_image_id": image["id"]},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["runner_image_id"] == image["id"]


def test_an_exercise_cannot_select_an_unknown_image(client, headers, run):
    section = _section(client, headers, run)
    module = _module(client, headers, run, section)
    resp = client.post(
        "/exercises",
        json={
            "kind": "pair_coding",
            "title": "Ex",
            "description": "d",
            "manager_prompt": "p",
            "module_id": module["id"],
            "runner_image_id": 999999,
        },
        headers=headers,
    )
    assert resp.status_code == 422
