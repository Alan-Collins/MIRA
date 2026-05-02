"""DockerCodeRunner pool lifecycle tests.

Requires Docker to be available and the mira-runner:1 image built.
All tests are skipped automatically if Docker or the image is absent.

Build the image first:
    docker build -t mira-runner:1 backend/docker/mira-runner/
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

async def test_pool_fills_on_startup() -> None:
    runner = _runner(pool_size=3)
    try:
        await runner.start()
        assert runner._pool.qsize() == 3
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

    runner = _runner(pool_size=2)
    try:
        await runner.start()
        # Orphan should have been removed; pool containers are different
        remaining = client.containers.list(all=True, filters=_LABEL_FILTER)
        remaining_ids = {c.id for c in remaining}
        assert orphan_id not in remaining_ids, "Orphan was not reaped on startup"
    finally:
        await runner.stop()
        try:
            orphan.remove(force=True)
        except Exception:
            pass


async def test_pool_replenishes_after_run() -> None:
    runner = _runner(pool_size=2)
    try:
        await runner.start()
        assert runner._pool.qsize() == 2

        await runner.run('print("hi")', "python")

        # Allow replenishment task to complete
        await asyncio.sleep(1.0)
        assert runner._pool.qsize() == 2
    finally:
        await runner.stop()


async def test_queue_full_returns_error() -> None:
    # pool_size=0 so pool is empty after start; queue_max=1 so only 1 waiter allowed
    runner = _runner(pool_size=0, queue_max=1, queue_timeout=1.0)
    await runner.start()

    # R1 starts waiting (no containers in pool); it becomes the sole allowed waiter
    r1 = asyncio.create_task(runner.run('print("r1")', "python"))
    # Yield to let R1 enter the wait path and increment _waiters
    await asyncio.sleep(0.05)

    # R2 arrives: queue is full (waiters == queue_max == 1) → immediate error
    result = await runner.run('print("r2")', "python")
    assert result.exit_code == 1
    assert "busy" in result.stderr.lower()

    # Clean up R1 (it will timeout after queue_timeout)
    await r1
    await runner.stop()


async def test_pool_drains_on_shutdown() -> None:
    client = _docker_client()
    runner = _runner(pool_size=3)
    await runner.start()
    assert runner._pool.qsize() == 3

    await runner.stop()

    remaining = client.containers.list(all=True, filters=_LABEL_FILTER)
    assert remaining == [], f"Containers remain after stop: {remaining}"


async def test_used_container_not_reused() -> None:
    runner = _runner(pool_size=2)
    try:
        await runner.start()

        used_ids: list[str] = []
        original = runner._run_in_container

        def tracking(container, *args, **kwargs):
            used_ids.append(container.id)
            return original(container, *args, **kwargs)

        runner._run_in_container = tracking

        await runner.run('print("first")', "python")
        # Allow replenishment to refill pool
        await asyncio.sleep(1.0)
        await runner.run('print("second")', "python")

        assert len(used_ids) == 2, f"Expected 2 distinct containers, got {used_ids}"
        assert used_ids[0] != used_ids[1], "Same container was reused across two runs"
    finally:
        await runner.stop()
