"""Image selection: storage, copy-down resolution, and run wiring.

Images follow the `language` precedent: the authoring form copies the parent's
image down onto the exercise row, so an exercise validated against an image
keeps it until someone deliberately changes it. `resolve_image_for` is the
*authoring-time* helper that computes what to copy; nothing walks the chain at
run time.
"""

from __future__ import annotations

import pytest

from mira.course.runner_image_defaults import resolve_image_for
from mira.exercise.file_service import build_run_kwargs
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.runner_image_repository import RunnerImageRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def store(tmp_path):
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    yield store
    await store.close()


@pytest.fixture
async def repos(store):
    images = RunnerImageRepository(store._conn)
    course = CourseRepository(store._conn)
    exercises = ExerciseRepository(store._conn)
    return images, course, exercises


async def _ready_image(images, slug: str):
    img = await images.create(slug=slug, title=slug, dockerfile="FROM x\n")
    await images.mark_ready(img.id, digest=f"sha256:{slug}", size_bytes=1, build_log="")
    return await images.get(img.id)


# ---------------------------------------------------------------------------
# Exercise storage
# ---------------------------------------------------------------------------

async def test_an_exercise_stores_its_image(repos):
    images, _, exercises = repos
    img = await _ready_image(images, "pandas-lab")
    ex = await exercises.create(kind="pair_coding", title="T", runner_image_id=img.id)
    assert ex.runner_image_id == img.id


async def test_an_exercise_defaults_to_no_image(repos):
    _, _, exercises = repos
    ex = await exercises.create(kind="pair_coding", title="T")
    assert ex.runner_image_id is None


async def test_an_exercises_image_can_be_updated(repos):
    images, _, exercises = repos
    img = await _ready_image(images, "pandas-lab")
    ex = await exercises.create(kind="pair_coding", title="T")
    updated = await exercises.update(ex.id, runner_image_id=img.id)
    assert updated.runner_image_id == img.id


async def test_an_exercises_image_can_be_cleared(repos):
    images, _, exercises = repos
    img = await _ready_image(images, "pandas-lab")
    ex = await exercises.create(kind="pair_coding", title="T", runner_image_id=img.id)
    assert (await exercises.update(ex.id, runner_image_id=None)).runner_image_id is None


# ---------------------------------------------------------------------------
# Section / module storage
# ---------------------------------------------------------------------------

async def test_a_section_stores_a_default_image(repos):
    images, course, _ = repos
    img = await _ready_image(images, "pandas-lab")
    run = await course.create_run(run_uid="run_1", template_id=None, slug="r", title="R")
    section = await course.create_section(
        section_uid="sec_1", course_run_id=run.id, slug="s", title="S",
        runner_image_id=img.id,
    )
    assert section.runner_image_id == img.id


async def test_a_module_stores_an_image_override(repos):
    images, course, _ = repos
    img = await _ready_image(images, "pandas-lab")
    run = await course.create_run(run_uid="run_1", template_id=None, slug="r", title="R")
    section = await course.create_section(
        section_uid="sec_1", course_run_id=run.id, slug="s", title="S"
    )
    module = await course.create_module(
        module_uid="mod_1",
        course_run_id=run.id,
        section_id=section.id,
        slug="m",
        title="M",
        runner_image_id=img.id,
    )
    assert module.runner_image_id == img.id


async def test_section_and_module_images_default_to_none(repos):
    _, course, _ = repos
    run = await course.create_run(run_uid="run_1", template_id=None, slug="r", title="R")
    section = await course.create_section(
        section_uid="sec_1", course_run_id=run.id, slug="s", title="S"
    )
    module = await course.create_module(
        module_uid="mod_1", course_run_id=run.id, section_id=section.id,
        slug="m", title="M",
    )
    assert section.runner_image_id is None
    assert module.runner_image_id is None


# ---------------------------------------------------------------------------
# Authoring-time resolution (what the form copies down)
# ---------------------------------------------------------------------------

async def test_resolve_prefers_the_modules_own_image(repos):
    images, course, _ = repos
    section_img = await _ready_image(images, "section-img")
    module_img = await _ready_image(images, "module-img")
    run = await course.create_run(run_uid="run_1", template_id=None, slug="r", title="R")
    section = await course.create_section(
        section_uid="sec_1", course_run_id=run.id, slug="s", title="S",
        runner_image_id=section_img.id,
    )
    module = await course.create_module(
        module_uid="mod_1",
        course_run_id=run.id,
        section_id=section.id,
        slug="m",
        title="M",
        runner_image_id=module_img.id,
    )
    resolved = await resolve_image_for(course, module_id=module.id)
    assert resolved.image_id == module_img.id
    assert resolved.source == "module"


async def test_resolve_falls_back_to_the_section(repos):
    images, course, _ = repos
    section_img = await _ready_image(images, "section-img")
    run = await course.create_run(run_uid="run_1", template_id=None, slug="r", title="R")
    section = await course.create_section(
        section_uid="sec_1", course_run_id=run.id, slug="s", title="S",
        runner_image_id=section_img.id,
    )
    module = await course.create_module(
        module_uid="mod_1", course_run_id=run.id, section_id=section.id,
        slug="m", title="M",
    )
    resolved = await resolve_image_for(course, module_id=module.id)
    assert resolved.image_id == section_img.id
    assert resolved.source == "section"


async def test_resolve_yields_the_default_when_nothing_is_set(repos):
    _, course, _ = repos
    run = await course.create_run(run_uid="run_1", template_id=None, slug="r", title="R")
    section = await course.create_section(
        section_uid="sec_1", course_run_id=run.id, slug="s", title="S"
    )
    module = await course.create_module(
        module_uid="mod_1", course_run_id=run.id, section_id=section.id,
        slug="m", title="M",
    )
    resolved = await resolve_image_for(course, module_id=module.id)
    assert resolved.image_id is None
    assert resolved.source == "default"


async def test_resolve_handles_an_exercise_with_no_module(repos):
    _, course, _ = repos
    resolved = await resolve_image_for(course, module_id=None)
    assert resolved.image_id is None
    assert resolved.source == "default"


async def test_resolve_handles_an_unknown_module(repos):
    _, course, _ = repos
    resolved = await resolve_image_for(course, module_id=999999)
    assert resolved.image_id is None
    assert resolved.source == "default"


# ---------------------------------------------------------------------------
# Run wiring
# ---------------------------------------------------------------------------

async def test_build_run_kwargs_passes_the_exercises_image_tag(repos):
    images, _, exercises = repos
    img = await _ready_image(images, "pandas-lab")
    ex = await exercises.create(kind="pair_coding", title="T", runner_image_id=img.id)
    kwargs = await build_run_kwargs(ex, None, image_repo=images)
    assert kwargs["image"] == "mira-runner-pandas-lab:1"


async def test_build_run_kwargs_applies_the_images_memory_floor(repos):
    images, _, exercises = repos
    img = await images.create(slug="big", title="Big", dockerfile="FROM x\n")
    await images.update(img.id, default_mem_limit_mb=512)
    await images.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    ex = await exercises.create(kind="pair_coding", title="T", runner_image_id=img.id)
    kwargs = await build_run_kwargs(ex, None, image_repo=images)
    assert kwargs["mem_limit_mb"] == 512


async def test_a_per_exercise_memory_override_beats_the_images_floor(repos):
    images, _, exercises = repos
    img = await images.create(slug="big", title="Big", dockerfile="FROM x\n")
    await images.update(img.id, default_mem_limit_mb=512)
    await images.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    ex = await exercises.create(
        kind="pair_coding", title="T", runner_image_id=img.id, run_mem_limit_mb=1024
    )
    kwargs = await build_run_kwargs(ex, None, image_repo=images)
    assert kwargs["mem_limit_mb"] == 1024


async def test_an_unbuilt_image_falls_back_to_the_default_rather_than_failing(repos):
    """A half-configured image must degrade to the default, not kill the exercise."""
    images, _, exercises = repos
    img = await images.create(slug="draft-img", title="D", dockerfile="FROM x\n")
    ex = await exercises.create(kind="pair_coding", title="T", runner_image_id=img.id)
    kwargs = await build_run_kwargs(ex, None, image_repo=images)
    assert kwargs["image"] == "mira-runner:1"


async def test_build_run_kwargs_omits_the_image_without_a_repo(repos):
    """Call sites that have no image repo keep the runner's own default."""
    _, _, exercises = repos
    ex = await exercises.create(kind="pair_coding", title="T")
    assert "image" not in await build_run_kwargs(ex, None)


async def test_build_run_kwargs_is_safe_without_an_exercise(repos):
    images, _, _ = repos
    assert await build_run_kwargs(None, None, image_repo=images) == {}
