"""Files staged into a runner image's build context.

The build gets no host directory — MIRA composes the tar itself — so a manager
who wants their own script in an image attaches it to the image row and the
build stages it alongside the Dockerfile.
"""

from __future__ import annotations

import pytest

from mira.execution.image_files import (
    InvalidContextFilename,
    RunnerImageFileStore,
    sanitize_context_filename,
)
from mira.storage.runner_image_file_repository import RunnerImageFileRepository
from mira.storage.runner_image_repository import RunnerImageRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def store(tmp_path):
    repo = SqliteRepository(str(tmp_path / "mira.db"))
    await repo.connect()
    yield repo
    await repo.close()


@pytest.fixture
async def image_repo(store):
    return RunnerImageRepository(store._conn)


@pytest.fixture
async def file_store(store, tmp_path):
    return RunnerImageFileStore(
        RunnerImageFileRepository(store._conn), tmp_path / "image_files"
    )


# ---------------------------------------------------------------------------
# Filename rules
# ---------------------------------------------------------------------------

def test_a_bare_filename_is_accepted():
    assert sanitize_context_filename("setup.sh") == "setup.sh"


def test_path_components_are_rejected():
    for raw in ("../setup.sh", "/etc/passwd", "sub/dir.sh", "a\\b"):
        with pytest.raises(InvalidContextFilename):
            sanitize_context_filename(raw)


def test_an_empty_filename_is_rejected():
    with pytest.raises(InvalidContextFilename):
        sanitize_context_filename("   ")


def test_the_name_dockerfile_is_rejected():
    """It would overwrite the Dockerfile entry the builder puts in the same tar.

    Silently shadowing the text the manager is editing is the worst possible
    outcome, so the collision is refused by name.
    """
    with pytest.raises(InvalidContextFilename, match="Dockerfile"):
        sanitize_context_filename("Dockerfile")
    with pytest.raises(InvalidContextFilename):
        sanitize_context_filename("dockerfile")


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------

async def test_an_attached_file_round_trips(file_store, image_repo):
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await file_store.add(image_id=img.id, filename="setup.sh", data=b"echo hi\n")

    assert await file_store.staged_for_build(img.id) == [("setup.sh", b"echo hi\n")]
    listed = await file_store.list(img.id)
    assert [(f.filename, f.size_bytes) for f in listed] == [("setup.sh", 8)]


async def test_re_uploading_a_name_replaces_it(file_store, image_repo):
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await file_store.add(image_id=img.id, filename="setup.sh", data=b"old\n")
    await file_store.add(image_id=img.id, filename="setup.sh", data=b"new\n")

    assert await file_store.staged_for_build(img.id) == [("setup.sh", b"new\n")]
    assert len(await file_store.list(img.id)) == 1


async def test_removing_a_file_drops_the_bytes_and_the_row(file_store, image_repo):
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    rec = await file_store.add(image_id=img.id, filename="setup.sh", data=b"x")
    path = file_store.path_for(img.id, "setup.sh")
    assert path.is_file()

    await file_store.remove_file(rec)
    assert not path.exists()
    assert await file_store.list(img.id) == []


async def test_deleting_an_image_takes_its_files_with_it(file_store, image_repo):
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await file_store.add(image_id=img.id, filename="setup.sh", data=b"x")

    await file_store.remove_image_dir(img.id)
    assert not file_store.dir_for(img.id).exists()


async def test_total_bytes_sums_the_attachments(file_store, image_repo):
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await file_store.add(image_id=img.id, filename="a.sh", data=b"12345")
    await file_store.add(image_id=img.id, filename="b.sh", data=b"123")

    assert await file_store.total_bytes(img.id) == 8


async def test_a_file_whose_bytes_vanished_is_skipped_by_the_build(
    file_store, image_repo
):
    """A pruned volume must not take the whole build down with a stack trace."""
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await file_store.add(image_id=img.id, filename="setup.sh", data=b"x")
    file_store.path_for(img.id, "setup.sh").unlink()

    assert await file_store.staged_for_build(img.id) == []


# ---------------------------------------------------------------------------
# Rebuild invariant
# ---------------------------------------------------------------------------

async def test_changing_the_files_drops_a_built_image_back_to_draft(image_repo):
    """The same rule a Dockerfile edit follows: inputs changed, so the tag is stale."""
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await image_repo.mark_ready(img.id, digest="sha256:abc", size_bytes=1)
    assert (await image_repo.get(img.id)).status == "ready"

    await image_repo.mark_needs_rebuild(img.id)
    assert (await image_repo.get(img.id)).status == "draft"


async def test_marking_a_draft_for_rebuild_is_a_no_op(image_repo):
    img = await image_repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await image_repo.mark_needs_rebuild(img.id)
    assert (await image_repo.get(img.id)).status == "draft"
