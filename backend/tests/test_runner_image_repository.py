"""Persistence for manager-supplied runner images."""

from __future__ import annotations

import pytest

from mira.storage.runner_image_repository import (
    BUILTIN_IMAGE_SLUG,
    RunnerImageRepository,
    slugify_image_name,
    tag_for_slug,
)
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def store(tmp_path):
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    yield store
    await store.close()


@pytest.fixture
async def repo(store):
    return RunnerImageRepository(store._conn)


# --------------------------------------------------------------------------
# Slug / tag helpers
# --------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Data Analysis", "data-analysis"),
        ("  Pandas Lab  ", "pandas-lab"),
        ("SciPy_2.0!", "scipy-2-0"),
        ("a---b", "a-b"),
    ],
)
def test_slugify_image_name_normalises(raw, expected):
    assert slugify_image_name(raw) == expected


def test_slugify_image_name_rejects_empty():
    with pytest.raises(ValueError):
        slugify_image_name("!!!")


def test_tag_for_slug_namespaces_under_mira_runner():
    assert tag_for_slug("pandas-lab") == "mira-runner-pandas-lab:1"


def test_builtin_slug_tag_is_the_shipped_image():
    assert tag_for_slug(BUILTIN_IMAGE_SLUG) == "mira-runner-default:1"


# --------------------------------------------------------------------------
# Seeding
# --------------------------------------------------------------------------

async def test_connect_seeds_the_builtin_image_row(repo):
    builtin = await repo.get_by_slug(BUILTIN_IMAGE_SLUG)
    assert builtin is not None
    assert builtin.is_builtin is True
    assert builtin.status == "ready"
    # The shipped image keeps its historical tag so existing deployments work.
    assert builtin.tag == "mira-runner:1"


async def test_seeding_is_idempotent(store):
    await store._post_connect_setup()
    repo = RunnerImageRepository(store._conn)
    assert len(await repo.list()) == 1


# --------------------------------------------------------------------------
# CRUD
# --------------------------------------------------------------------------

async def test_create_assigns_uid_tag_and_draft_status(repo):
    img = await repo.create(
        slug="pandas-lab", title="Pandas Lab", dockerfile="FROM python:3.12-slim\n"
    )
    assert img.id > 0
    assert img.image_uid.startswith("runner_image_")
    assert img.tag == "mira-runner-pandas-lab:1"
    assert img.status == "draft"
    assert img.is_builtin is False


async def test_create_rejects_a_duplicate_slug(repo):
    await repo.create(slug="dup", title="A", dockerfile="FROM x\n")
    with pytest.raises(ValueError, match="already exists"):
        await repo.create(slug="dup", title="B", dockerfile="FROM y\n")


async def test_create_rejects_the_builtin_slug(repo):
    with pytest.raises(ValueError, match="already exists"):
        await repo.create(slug=BUILTIN_IMAGE_SLUG, title="X", dockerfile="FROM x\n")


async def test_update_changes_editable_fields(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    updated = await repo.update(
        img.id,
        title="New",
        description="Has pandas",
        packages=["pandas", "numpy"],
        dockerfile="FROM b\n",
        default_mem_limit_mb=512,
    )
    assert updated.title == "New"
    assert updated.description == "Has pandas"
    assert updated.packages == ["pandas", "numpy"]
    assert updated.dockerfile == "FROM b\n"
    assert updated.default_mem_limit_mb == 512


async def test_editing_the_dockerfile_invalidates_a_ready_build(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_ready(img.id, digest="sha256:abc", size_bytes=1, build_log="ok")
    assert (await repo.get(img.id)).status == "ready"

    stale = await repo.update(img.id, dockerfile="FROM b\n")
    assert stale.status == "draft"


async def test_editing_metadata_alone_keeps_a_ready_build(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_ready(img.id, digest="sha256:abc", size_bytes=1, build_log="ok")
    kept = await repo.update(img.id, title="Renamed", packages=["pandas"])
    assert kept.status == "ready"


async def test_update_rejects_editing_the_builtin(repo):
    builtin = await repo.get_by_slug(BUILTIN_IMAGE_SLUG)
    with pytest.raises(ValueError, match="built-in"):
        await repo.update(builtin.id, dockerfile="FROM evil\n")


async def test_delete_removes_a_manager_image(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.delete(img.id)
    assert await repo.get(img.id) is None


async def test_delete_rejects_the_builtin(repo):
    builtin = await repo.get_by_slug(BUILTIN_IMAGE_SLUG)
    with pytest.raises(ValueError, match="built-in"):
        await repo.delete(builtin.id)


async def test_list_orders_builtin_first_then_by_title(repo):
    await repo.create(slug="zeta", title="Zeta", dockerfile="FROM a\n")
    await repo.create(slug="alpha", title="Alpha", dockerfile="FROM a\n")
    slugs = [i.slug for i in await repo.list()]
    assert slugs == [BUILTIN_IMAGE_SLUG, "alpha", "zeta"]


# --------------------------------------------------------------------------
# Build lifecycle
# --------------------------------------------------------------------------

async def test_mark_building_clears_the_previous_log(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.append_build_log(img.id, "old output\n")
    await repo.mark_building(img.id)
    fresh = await repo.get(img.id)
    assert fresh.status == "building"
    assert fresh.build_log == ""


async def test_append_build_log_accumulates(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.append_build_log(img.id, "line 1\n")
    await repo.append_build_log(img.id, "line 2\n")
    assert (await repo.get(img.id)).build_log == "line 1\nline 2\n"


async def test_append_build_log_caps_total_size(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.append_build_log(img.id, "x" * 400_000)
    await repo.append_build_log(img.id, "tail\n")
    log = (await repo.get(img.id)).build_log
    assert len(log) <= repo.MAX_BUILD_LOG_BYTES
    # The tail is what a manager needs — the error is at the end of a build.
    assert log.endswith("tail\n")


async def test_mark_ready_records_digest_and_size(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_building(img.id)
    await repo.mark_ready(img.id, digest="sha256:deadbeef", size_bytes=123, build_log="done")
    fresh = await repo.get(img.id)
    assert fresh.status == "ready"
    assert fresh.image_digest == "sha256:deadbeef"
    assert fresh.size_bytes == 123
    assert fresh.built_at is not None


async def test_mark_failed_records_the_status_and_keeps_the_log(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_building(img.id)
    await repo.append_build_log(img.id, "step 1\n")
    await repo.mark_failed(img.id, status="smoke_failed", message="no python3")
    fresh = await repo.get(img.id)
    assert fresh.status == "smoke_failed"
    assert "step 1" in fresh.build_log
    assert "no python3" in fresh.build_log


async def test_mark_failed_rejects_a_non_failure_status(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    with pytest.raises(ValueError):
        await repo.mark_failed(img.id, status="ready", message="x")


async def test_mark_missing_flags_an_image_the_daemon_lost(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    await repo.mark_missing(img.id)
    assert (await repo.get(img.id)).status == "missing"


async def test_list_ready_returns_only_usable_images(repo):
    ok = await repo.create(slug="ok", title="OK", dockerfile="FROM a\n")
    await repo.mark_ready(ok.id, digest="sha256:a", size_bytes=1, build_log="")
    await repo.create(slug="draft", title="Draft", dockerfile="FROM a\n")
    slugs = {i.slug for i in await repo.list_ready()}
    assert slugs == {BUILTIN_IMAGE_SLUG, "ok"}


# --------------------------------------------------------------------------
# Resolution
# --------------------------------------------------------------------------

async def test_tag_for_id_falls_back_to_the_builtin_when_unset(repo):
    assert await repo.tag_for_id(None) == "mira-runner:1"


async def test_tag_for_id_falls_back_when_the_image_is_not_ready(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    assert await repo.tag_for_id(img.id) == "mira-runner:1"


async def test_tag_for_id_returns_a_ready_images_tag(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    assert await repo.tag_for_id(img.id) == "mira-runner-s:1"


async def test_run_options_carries_the_images_memory_floor(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.update(img.id, default_mem_limit_mb=512)
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    opts = await repo.run_options(img.id)
    assert opts.tag == "mira-runner-s:1"
    assert opts.mem_limit_mb == 512


# ---------------------------------------------------------------------------
# Build inputs: platform and tool checks
# ---------------------------------------------------------------------------

async def test_an_image_defaults_to_no_declared_platform_or_tool_checks(repo):
    """Absent means "behave exactly as before" for every image already built."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    assert img.platform is None
    assert img.tool_checks == []


async def test_create_records_a_platform_and_tool_checks(repo):
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile="FROM a\n",
        platform="linux/amd64",
        tool_checks=["blastn -version", "samtools --version"],
    )
    fresh = await repo.get(img.id)
    assert fresh.platform == "linux/amd64"
    assert fresh.tool_checks == ["blastn -version", "samtools --version"]


async def test_changing_the_platform_stales_a_built_image(repo):
    """The platform is a build input, so a built tag no longer describes itself."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")

    await repo.update(img.id, platform="linux/amd64")

    assert (await repo.get(img.id)).status == "draft"


async def test_changing_the_tool_checks_does_not_stale_a_built_image(repo):
    """A check describes the image, it does not change what gets built.

    Staling on it would force a multi-minute rebuild to correct a typo in a
    version flag, which teaches managers to leave the checks empty.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM a\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")

    await repo.update(img.id, tool_checks=["blastn -version"])

    assert (await repo.get(img.id)).status == "ready"


async def test_the_platform_can_be_cleared_back_to_inferred(repo):
    img = await repo.create(
        slug="s", title="T", dockerfile="FROM a\n", platform="linux/amd64"
    )
    await repo.update(img.id, platform="")
    assert (await repo.get(img.id)).platform is None
