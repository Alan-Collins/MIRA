"""Per-run image selection and concurrency bounding in DockerCodeRunner.

No Docker daemon needed — these drive a fake client and assert on the kwargs
handed to ``containers.create`` and on the semaphore's backpressure behaviour.
"""

from __future__ import annotations

import asyncio

import pytest

from mira.execution.docker_runner import DockerCodeRunner


class FakeContainer:
    def __init__(self) -> None:
        self.started = False
        self.removed = False

    def put_archive(self, path, data) -> None:
        pass

    def start(self) -> None:
        self.started = True

    def wait(self, timeout=None):
        return {"StatusCode": 0}

    def logs(self, stdout=False, stderr=False) -> bytes:
        return b""

    def remove(self, force=False) -> None:
        self.removed = True


class RecordingContainers:
    def __init__(self) -> None:
        self.create_calls: list[dict] = []

    def create(self, image, **kwargs):
        self.create_calls.append({"image": image, **kwargs})
        return FakeContainer()

    def list(self, all=False, filters=None):
        return []


class RecordingClient:
    def __init__(self) -> None:
        self.containers = RecordingContainers()


@pytest.fixture
def runner(monkeypatch):
    client = RecordingClient()
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    r = DockerCodeRunner(image="mira-runner:1")
    r._client = client
    return r


# ---------------------------------------------------------------------------
# Image selection
# ---------------------------------------------------------------------------

async def test_run_uses_the_default_image_when_none_is_given(runner) -> None:
    await runner.run("print(1)", "python")
    assert runner._client.containers.create_calls[0]["image"] == "mira-runner:1"


async def test_run_uses_a_per_run_image_override(runner) -> None:
    await runner.run("print(1)", "python", image="mira-runner-pandas-lab:1")
    assert runner._client.containers.create_calls[0]["image"] == "mira-runner-pandas-lab:1"


async def test_an_empty_image_falls_back_to_the_default(runner) -> None:
    """A resolver that yields '' must not produce a container with no image."""
    await runner.run("print(1)", "python", image="")
    assert runner._client.containers.create_calls[0]["image"] == "mira-runner:1"


async def test_image_override_combines_with_a_memory_override(runner) -> None:
    await runner.run("print(1)", "python", image="mira-runner-big:1", mem_limit_mb=512)
    call = runner._client.containers.create_calls[0]
    assert call["image"] == "mira-runner-big:1"
    assert call["mem_limit"] == "512m"
    assert call["memswap_limit"] == "512m"


# ---------------------------------------------------------------------------
# ENTRYPOINT neutralisation
# ---------------------------------------------------------------------------

async def test_create_clears_any_image_entrypoint(runner) -> None:
    """A manager's image may declare ENTRYPOINT, which would swallow our command.

    ``command=`` overrides CMD but is appended as *arguments* to an ENTRYPOINT,
    so an image with one would run `entrypoint bash /sandbox/run.sh` and never
    execute the student's script. Clearing it at create time makes the runner
    immune to whatever the Dockerfile declares.
    """
    await runner.run("print(1)", "python")
    assert runner._client.containers.create_calls[0]["entrypoint"] == []


# ---------------------------------------------------------------------------
# Concurrency bounding (replaces the former pre-warm pool)
# ---------------------------------------------------------------------------

async def test_concurrent_runs_are_capped_by_the_semaphore(monkeypatch) -> None:
    client = RecordingClient()
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1", max_concurrent=2, queue_timeout=5.0)
    runner._client = client

    peak = 0
    live = 0
    gate = asyncio.Event()

    def _blocking_run(*args, **kwargs):
        nonlocal peak, live
        live += 1
        peak = max(peak, live)
        # Hold the slot until every task has had a chance to pile up.
        while not gate.is_set():
            pass
        live -= 1
        from mira.execution.types import RunResult
        return RunResult(stdout="", stderr="", exit_code=0)

    monkeypatch.setattr(runner, "_run_in_container", _blocking_run)

    async def _release() -> None:
        await asyncio.sleep(0.05)
        gate.set()

    results = await asyncio.gather(
        _release(), *[runner.run("print(1)", "python") for _ in range(6)]
    )
    assert peak <= 2, f"ran {peak} containers concurrently with a cap of 2"
    assert all(r.exit_code == 0 for r in results[1:])


async def test_queue_timeout_reports_the_runner_as_busy(monkeypatch) -> None:
    client = RecordingClient()
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1", max_concurrent=1, queue_timeout=0.01)
    runner._client = client

    started = asyncio.Event()
    release = asyncio.Event()

    async def _hog() -> None:
        async with runner._slots:
            started.set()
            await release.wait()

    task = asyncio.create_task(_hog())
    await started.wait()
    result = await runner.run("print(1)", "python")
    release.set()
    await task

    assert result.exit_code == 1
    assert "busy" in result.stderr


async def test_a_busy_runner_creates_no_container(monkeypatch) -> None:
    client = RecordingClient()
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1", max_concurrent=1, queue_timeout=0.01)
    runner._client = client

    started = asyncio.Event()
    release = asyncio.Event()

    async def _hog() -> None:
        async with runner._slots:
            started.set()
            await release.wait()

    task = asyncio.create_task(_hog())
    await started.wait()
    await runner.run("print(1)", "python")
    release.set()
    await task

    assert client.containers.create_calls == []


async def test_the_slot_is_released_when_a_run_raises(monkeypatch) -> None:
    """A crashed run must not permanently consume a concurrency slot."""
    client = RecordingClient()
    monkeypatch.setattr("mira.execution.docker_runner.docker.from_env", lambda: client)
    runner = DockerCodeRunner(image="mira-runner:1", max_concurrent=1, queue_timeout=0.5)
    runner._client = client

    def _boom(*args, **kwargs):
        raise RuntimeError("daemon exploded")

    monkeypatch.setattr(runner, "_run_in_container", _boom)
    first = await runner.run("print(1)", "python")
    assert first.exit_code == 1

    # The slot must be free again for the next caller.
    monkeypatch.undo()
    runner._client = client
    second = await runner.run("print(1)", "python")
    assert second.exit_code == 0
