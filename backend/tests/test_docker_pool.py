"""DockerCodeRunner lifecycle and concurrency tests against a real daemon.

Requires Docker to be available and the mira-runner:1 image built.
All tests are skipped automatically if Docker or the image is absent.

Build the image first:
    docker build -t mira-runner:1 backend/docker/mira-runner/

The runner keeps no pre-warmed pool (see the module docstring in
``execution/docker_runner.py`` for the measurements that removed it), so these
cover crash recovery, per-run container isolation, and the concurrency bound.
"""

from __future__ import annotations

import asyncio

import pytest

# ---------------------------------------------------------------------------
# Skip guard
# ---------------------------------------------------------------------------

def _docker_available() -> bool:
    try:
        import docker
        client = docker.from_env()
        client.images.get("mira-runner:1")
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _docker_available(),
    reason="Docker not available or mira-runner:1 image not built",
)

_LABEL_FILTER = {"label": "mira-runner=1"}


def _runner(**kwargs):
    from mira.execution.docker_runner import DockerCodeRunner
    return DockerCodeRunner(image="mira-runner:1", **kwargs)


def _docker_client():
    import docker
    return docker.from_env()


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

async def test_start_leaves_no_idle_containers_behind() -> None:
    """Startup must not pre-create containers — every run makes its own."""
    client = _docker_client()
    runner = _runner()
    try:
        await runner.start()
        assert client.containers.list(all=True, filters=_LABEL_FILTER) == []
    finally:
        await runner.stop()


async def test_orphan_reap_on_startup() -> None:
    client = _docker_client()

    # Create an orphan container with the mira-runner label before start
    orphan = client.containers.create(
        "mira-runner:1",
        command=["sleep", "infinity"],
        labels={"mira-runner": "1"},
    )
    orphan_id = orphan.id

    runner = _runner()
    try:
        await runner.start()
        remaining_ids = {
            c.id for c in client.containers.list(all=True, filters=_LABEL_FILTER)
        }
        assert orphan_id not in remaining_ids, "Orphan was not reaped on startup"
    finally:
        await runner.stop()
        try:
            orphan.remove(force=True)
        except Exception:
            pass


async def test_a_run_leaves_no_container_behind() -> None:
    client = _docker_client()
    runner = _runner()
    try:
        await runner.start()
        result = await runner.run('print("hi")', "python")
        assert result.exit_code == 0
        assert client.containers.list(all=True, filters=_LABEL_FILTER) == []
    finally:
        await runner.stop()


async def test_concurrency_cap_reports_busy_rather_than_queueing_forever() -> None:
    runner = _runner(max_concurrent=1, queue_timeout=0.5)
    await runner.start()
    try:
        # Occupy the only slot with a run that outlives the queue timeout.
        hog = asyncio.create_task(
            runner.run("import time; time.sleep(3)", "python")
        )
        await asyncio.sleep(0.3)

        result = await runner.run('print("second")', "python")
        assert result.exit_code == 1
        assert "busy" in result.stderr.lower()

        await hog
    finally:
        await runner.stop()


async def test_used_container_not_reused() -> None:
    runner = _runner()
    try:
        await runner.start()

        used_ids: list[str] = []
        original = runner._run_in_container

        def tracking(container, *args, **kwargs):
            used_ids.append(container.id)
            return original(container, *args, **kwargs)

        runner._run_in_container = tracking

        await runner.run('print("first")', "python")
        await runner.run('print("second")', "python")

        assert len(used_ids) == 2, f"Expected 2 distinct containers, got {used_ids}"
        assert used_ids[0] != used_ids[1], "Same container was reused across two runs"
    finally:
        await runner.stop()


async def test_a_missing_image_fails_the_run_without_leaking() -> None:
    """Selecting an image the daemon does not have must degrade, not hang."""
    client = _docker_client()
    runner = _runner()
    try:
        await runner.start()
        result = await runner.run(
            'print("hi")', "python", image="mira-runner-does-not-exist:1"
        )
        assert result.exit_code == 1
        assert client.containers.list(all=True, filters=_LABEL_FILTER) == []
    finally:
        await runner.stop()
