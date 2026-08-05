"""End-to-end image build against a real Docker daemon.

Requires Docker and the mira-runner:1 image; skipped otherwise. Every test
builds FROM mira-runner:1 so no network pull is needed and the base layers are
already local — the shipped image itself is never rebuilt or modified.

Test images are tagged mira-runner-pytest-*:1 and removed in teardown.
"""

from __future__ import annotations

import pytest

from mira.execution.docker_runner import DockerCodeRunner
from mira.execution.image_build import ImageBuildService
from mira.storage.runner_image_repository import RunnerImageRepository
from mira.storage.sqlite import SqliteRepository


def _docker_available() -> bool:
    try:
        import docker
        docker.from_env().images.get("mira-runner:1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _docker_available(),
    reason="Docker not available or mira-runner:1 image not built",
)

_SLUG = "pytest-build"
_TAGS = (f"mira-runner-{_SLUG}:1", f"mira-runner-{_SLUG}:building")


@pytest.fixture
def docker_client():
    import docker
    client = docker.from_env()
    yield client
    for tag in _TAGS:
        try:
            client.images.remove(tag, force=True)
        except Exception:
            pass


@pytest.fixture
async def svc(tmp_path, docker_client):
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    repo = RunnerImageRepository(store._conn)
    runner = DockerCodeRunner(image="mira-runner:1")
    await runner.start()
    yield ImageBuildService(
        repo=repo,
        docker_client=docker_client,
        runner=runner,
        allow_builds=True,
        build_timeout_s=180.0,
        default_image="mira-runner:1",
    ), repo
    await runner.stop()
    await store.close()


async def test_a_real_build_produces_a_usable_image(svc, docker_client):
    service, repo = svc
    img = await repo.create(
        slug=_SLUG,
        title="Pytest build",
        dockerfile=(
            "FROM mira-runner:1\n"
            "USER root\n"
            "RUN mkdir -p /opt/marker && echo hello > /opt/marker/file\n"
        ),
    )

    result = await service.build(img.id)

    assert result.status == "ready", result.build_log
    assert result.image_digest
    # The live tag exists and the staging tag was cleaned up.
    docker_client.images.get(f"mira-runner-{_SLUG}:1")
    with pytest.raises(Exception):
        docker_client.images.get(f"mira-runner-{_SLUG}:building")


async def test_code_actually_runs_in_the_built_image(svc):
    service, repo = svc
    img = await repo.create(
        slug=_SLUG,
        title="Pytest build",
        dockerfile=(
            "FROM mira-runner:1\n"
            "USER root\n"
            "RUN mkdir -p /opt/marker && echo baked > /opt/marker/file\n"
        ),
    )
    await service.build(img.id)

    runner = service._runner
    result = await runner.run(
        "print(open('/opt/marker/file').read().strip())",
        "python",
        image=f"mira-runner-{_SLUG}:1",
    )
    assert result.stdout.strip() == "baked"
    assert result.exit_code == 0


async def test_an_image_entrypoint_does_not_break_execution(svc):
    """The runner passes entrypoint=[]; an image declaring one must be harmless."""
    service, repo = svc
    img = await repo.create(
        slug=_SLUG,
        title="Pytest build",
        dockerfile=(
            "FROM mira-runner:1\n"
            'ENTRYPOINT ["/bin/echo", "hijacked"]\n'
        ),
    )

    result = await service.build(img.id)
    assert result.status == "ready", result.build_log

    run = await service._runner.run(
        "print('student output')", "python", image=f"mira-runner-{_SLUG}:1"
    )
    assert "student output" in run.stdout
    assert "hijacked" not in run.stdout


async def test_a_broken_dockerfile_reports_build_failed(svc):
    service, repo = svc
    img = await repo.create(
        slug=_SLUG,
        title="Pytest build",
        dockerfile="FROM mira-runner:1\nUSER root\nRUN exit 1\n",
    )

    result = await service.build(img.id)

    assert result.status == "build_failed"
    assert result.build_log.strip()


async def test_an_image_without_python3_fails_the_smoke_test(svc):
    """A manager could reasonably start from a base with no Python at all."""
    service, repo = svc
    img = await repo.create(
        slug=_SLUG,
        title="Pytest build",
        dockerfile=(
            "FROM mira-runner:1\n"
            "USER root\n"
            "RUN rm -f /usr/local/bin/python3 /usr/bin/python3\n"
        ),
    )

    result = await service.build(img.id)

    assert result.status == "smoke_failed"
    assert "python3" in result.build_log.lower()


async def test_a_declared_package_that_is_not_installed_fails_the_smoke_test(svc):
    service, repo = svc
    img = await repo.create(
        slug=_SLUG,
        title="Pytest build",
        dockerfile="FROM mira-runner:1\n",
    )
    await repo.update(img.id, packages=["definitely_not_installed_pkg"])

    result = await service.build(img.id)

    assert result.status == "smoke_failed"
    assert "could not be imported" in result.build_log


async def test_reconcile_flags_an_image_removed_behind_miras_back(svc, docker_client):
    service, repo = svc
    img = await repo.create(
        slug=_SLUG, title="Pytest build", dockerfile="FROM mira-runner:1\n"
    )
    await service.build(img.id)
    assert (await repo.get(img.id)).status == "ready"

    docker_client.images.remove(f"mira-runner-{_SLUG}:1", force=True)
    await service.reconcile()

    assert (await repo.get(img.id)).status == "missing"
