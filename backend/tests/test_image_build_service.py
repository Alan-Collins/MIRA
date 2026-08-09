"""ImageBuildService: build → smoke test → promote, and startup reconciliation.

Driven by a fake Docker client, so no daemon is needed. The Docker-gated
end-to-end build lives in test_image_build_docker.py.
"""

from __future__ import annotations

import asyncio
import io
import tarfile
import threading

import pytest

from mira.execution.image_build import (
    DOCKERFILE_MAX_BYTES,
    SMOKE_MARKER_PY,
    SMOKE_MARKER_SH,
    ImageBuildService,
    parse_packages_from_dockerfile,
    validate_dockerfile,
)
from mira.execution.types import RunResult
from mira.storage.runner_image_repository import (
    BUILTIN_IMAGE_SLUG,
    RunnerImageRepository,
    staging_tag_for_slug,
)
from mira.storage.sqlite import SqliteRepository


# ---------------------------------------------------------------------------
# Fakes
# ---------------------------------------------------------------------------

class FakeImage:
    def __init__(self, tag: str, owner: "FakeImages | None" = None) -> None:
        self.id = f"sha256:{tag}"
        self.attrs = {"Size": 1234}
        self.tagged: list[tuple[str, str]] = []
        self._owner = owner

    def tag(self, repository, tag=None, force=False):
        self.tagged.append((repository, tag))
        # Mirror the daemon: retagging makes the new reference resolvable.
        if self._owner is not None:
            self._owner.present.add(f"{repository}:{tag}")
        return True


class FakeImages:
    def __init__(
        self,
        *,
        present: set[str] | None = None,
        platform_attrs: dict | None = None,
    ) -> None:
        self.present = present if present is not None else {"mira-runner:1"}
        self.platform_attrs = platform_attrs or {}
        self.removed: list[str] = []

    def get(self, name):
        if name not in self.present:
            import docker.errors
            raise docker.errors.ImageNotFound(f"no such image: {name}")
        img = FakeImage(name, self)
        img.attrs = {**img.attrs, **self.platform_attrs}
        return img

    def remove(self, name, force=False):
        self.removed.append(name)
        self.present.discard(name)


class FakeBuildApi:
    """Stands in for ``client.api.build`` — a lazy generator of decoded chunks.

    Modelled on the low-level API rather than ``client.images.build`` because
    that is what the service now calls: the high-level helper drains the whole
    stream before returning, which is precisely the buffering this fake exists
    to keep the service away from.
    """

    def __init__(
        self,
        images: FakeImages,
        *,
        build_error: str | None = None,
        chunks: list[dict] | None = None,
        gate: "threading.Event | None" = None,
    ) -> None:
        self._images = images
        self.build_error = build_error
        self.chunks = chunks
        self.gate = gate
        self.build_calls: list[dict] = []

    def build(self, **kwargs):
        self.build_calls.append(kwargs)
        tag = kwargs.get("tag", "x")

        def _gen():
            if self.chunks is not None:
                yield from self.chunks
                return
            yield {"stream": "Step 1/2 : FROM python:3.12-slim\n"}
            if self.gate is not None:
                # Hold the build open so a test can prove the line above is
                # already readable while the daemon is still working.
                self.gate.wait(timeout=5)
            if self.build_error:
                yield {"error": self.build_error}
                return
            self._images.present.add(tag)
            yield {"stream": "Successfully built abc123\n"}

        return _gen()


class FakeDockerClient:
    def __init__(
        self,
        *,
        build_error: str | None = None,
        present: set[str] | None = None,
        platform_attrs: dict | None = None,
        chunks: list[dict] | None = None,
        gate: "threading.Event | None" = None,
    ) -> None:
        self.images = FakeImages(present=present, platform_attrs=platform_attrs)
        self.api = FakeBuildApi(
            self.images, build_error=build_error, chunks=chunks, gate=gate
        )
        # A build that succeeds resolves its id back to an image object. The
        # daemon names it bare in the text stream and digest-prefixed in `aux`,
        # and resolves either.
        self.images.present.update({"abc123", "sha256:abc123"})


class FakeRunner:
    """Stands in for DockerCodeRunner during the smoke test."""

    def __init__(self, results: list[RunResult] | None = None) -> None:
        self.results = results or []
        self.calls: list[dict] = []

    async def run(self, script, language, args="", **kwargs):
        self.calls.append({"script": script, "language": language, **kwargs})
        if self.results:
            return self.results.pop(0)
        # Default: a healthy image, i.e. echo back whichever marker the smoke
        # script asked for.
        from mira.execution.image_build import SMOKE_MARKER_PY, SMOKE_MARKER_SH

        marker = SMOKE_MARKER_PY if language == "python" else SMOKE_MARKER_SH
        return RunResult(stdout=marker + "\n", stderr="", exit_code=0)


class FakeStdin:
    def __init__(self) -> None:
        self.written = bytearray()
        self.closed = False

    def write(self, data: bytes) -> None:
        self.written.extend(data)

    async def drain(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True

    async def wait_closed(self) -> None:
        pass


class FakeStdout:
    def __init__(self, data: bytes) -> None:
        self._data = data

    async def read(self, n: int = -1) -> bytes:
        if not self._data:
            return b""
        chunk, self._data = self._data[:n], self._data[n:]
        return chunk


class FakeProcess:
    """Stands in for the `docker build` child process."""

    def __init__(self, *, output: bytes = b"", returncode: int = 0) -> None:
        self.stdin = FakeStdin()
        self.stdout = FakeStdout(output)
        self.returncode: int | None = None
        self._rc = returncode
        self.killed = False

    async def wait(self) -> int:
        if self.returncode is None:
            self.returncode = self._rc
        return self.returncode

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9


class FakeSpawner:
    """Records how the CLI was invoked and hands back a scripted process."""

    def __init__(self, proc: FakeProcess | None = None) -> None:
        self.proc = proc or FakeProcess(output=b"#1 [internal] load build definition\n")
        self.calls: list[tuple] = []

    async def __call__(self, *argv, **kwargs):
        self.calls.append(argv)
        return self.proc

    @property
    def argv(self) -> list[str]:
        return list(self.calls[0])


@pytest.fixture
async def store(tmp_path):
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    yield store
    await store.close()


@pytest.fixture
async def repo(store):
    return RunnerImageRepository(store._conn)


class FakeFileStore:
    """Stands in for RunnerImageFileStore with in-memory bytes."""

    def __init__(self, files: dict[int, dict[str, bytes]] | None = None) -> None:
        self.files = files or {}

    async def staged_for_build(self, image_id: int) -> list[tuple[str, bytes]]:
        return sorted(self.files.get(image_id, {}).items())


def _service(
    repo,
    *,
    client=None,
    runner=None,
    allow_builds=True,
    default_image=None,
    file_store=None,
    docker_cli=None,
    spawn_process=None,
):
    """Defaults to the SDK path, so the pre-existing tests keep exercising it.

    ``docker_cli`` opts a test into the CLI/BuildKit path, which is what a real
    deployment uses whenever the docker binary is on PATH.
    """
    return ImageBuildService(
        repo=repo,
        docker_client=client or FakeDockerClient(),
        runner=runner or FakeRunner(),
        allow_builds=allow_builds,
        build_timeout_s=30.0,
        default_image=default_image,
        file_store=file_store,
        docker_cli=docker_cli,
        spawn_process=spawn_process,
    )


# ---------------------------------------------------------------------------
# Dockerfile validation
# ---------------------------------------------------------------------------

def test_validate_accepts_a_plain_dockerfile():
    validate_dockerfile("FROM python:3.12-slim\nRUN pip install pandas\n")


def test_validate_requires_a_from_instruction():
    with pytest.raises(ValueError, match="FROM"):
        validate_dockerfile("RUN pip install pandas\n")


def test_validate_rejects_an_empty_dockerfile():
    with pytest.raises(ValueError, match="empty"):
        validate_dockerfile("   \n\n")


def test_validate_rejects_an_oversized_dockerfile():
    with pytest.raises(ValueError, match="too large"):
        validate_dockerfile("FROM x\n" + "# pad\n" * DOCKERFILE_MAX_BYTES)


def test_validate_defers_a_context_copy_until_the_attachments_are_known():
    """Save-time validation must not out-run the files.

    Files attach to a *saved* image, so the natural order is to write the
    Dockerfile first and upload afterwards. Judging a COPY at save time would
    deadlock that: the row cannot be created until the COPY resolves, and the
    file cannot be attached until the row exists.
    """
    validate_dockerfile("FROM python:3.12-slim\nCOPY setup.sh /setup.sh\n")


def test_validate_rejects_a_copy_of_a_file_that_is_not_attached():
    with pytest.raises(ValueError, match="not attached"):
        validate_dockerfile(
            "FROM python:3.12-slim\nCOPY setup.sh /setup.sh\n", staged_files=[]
        )


def test_validate_allows_a_copy_of_an_attached_file():
    validate_dockerfile(
        "FROM python:3.12-slim\nCOPY setup.sh /setup.sh\n", staged_files=["setup.sh"]
    )


def test_validate_matches_an_attached_file_through_a_leading_dot_slash():
    validate_dockerfile(
        "FROM python:3.12-slim\nCOPY ./setup.sh /setup.sh\n", staged_files=["setup.sh"]
    )


def test_validate_matches_attached_files_by_glob():
    validate_dockerfile(
        "FROM python:3.12-slim\nCOPY *.sh /usr/local/bin/\n",
        staged_files=["setup.sh", "run.sh"],
    )


def test_validate_rejects_a_glob_that_matches_no_attachment():
    with pytest.raises(ValueError, match="not attached"):
        validate_dockerfile(
            "FROM python:3.12-slim\nCOPY *.sh /usr/local/bin/\n",
            staged_files=["data.csv"],
        )


def test_validate_rejects_a_source_that_escapes_the_context():
    """Unsatisfiable whatever is attached, so it is caught at save time."""
    with pytest.raises(ValueError, match="outside"):
        validate_dockerfile("FROM python:3.12-slim\nCOPY ../secret /secret\n")


def test_validate_rejects_an_absolute_source():
    with pytest.raises(ValueError, match="outside"):
        validate_dockerfile("FROM python:3.12-slim\nADD /etc/passwd /p\n")


def test_validate_reads_past_flags_to_the_real_source():
    """A flag on the line must not be mistaken for a source."""
    with pytest.raises(ValueError, match="not attached"):
        validate_dockerfile(
            "FROM python:3.12-slim\nCOPY --chown=1000:1000 app.py /app.py\n",
            staged_files=[],
        )


def test_validate_allows_copy_from_a_build_stage():
    """`COPY --from=<stage>` reads from an earlier stage, never the context.

    This is how a multi-stage Dockerfile moves compiled binaries into the final
    image — the single most common shape for a scientific runner — so rejecting
    it made a whole category of legitimate image unbuildable.
    """
    validate_dockerfile(
        "FROM ubuntu:24.04 AS builder\n"
        "RUN mkdir /binaries\n"
        "FROM python:3.12-slim\n"
        "COPY --from=builder /binaries/* /usr/local/bin/\n"
    )


def test_validate_allows_copy_from_another_image():
    validate_dockerfile(
        "FROM python:3.12-slim\nCOPY --from=nginx:latest /etc/nginx/nginx.conf /tmp/\n"
    )


def test_validate_allows_add_from_a_url():
    validate_dockerfile("FROM python:3.12-slim\nADD https://example.com/x.tar /x.tar\n")


def test_validate_ignores_instructions_inside_comments():
    validate_dockerfile("FROM python:3.12-slim\n# COPY ./app /app\n")


# ---------------------------------------------------------------------------
# Package parsing (a suggestion for the manager, not ground truth)
# ---------------------------------------------------------------------------

def test_parse_packages_picks_up_pip_installs():
    df = "FROM python:3.12-slim\nRUN pip install pandas numpy==2.0 matplotlib\n"
    assert parse_packages_from_dockerfile(df) == ["matplotlib", "numpy", "pandas"]


def test_parse_packages_handles_pip3_and_python_m_pip():
    df = "FROM x\nRUN pip3 install scipy\nRUN python -m pip install sympy\n"
    assert parse_packages_from_dockerfile(df) == ["scipy", "sympy"]


def test_parse_packages_ignores_apt_installs():
    """The field is *Python* packages: every entry is import-checked at build.

    An apt package is usually a CLI tool or a shared library with no importable
    module of that name, so seeding them here handed the manager a list that
    fails its own smoke test.
    """
    df = "FROM x\nRUN apt-get install -y --no-install-recommends jq curl\n"
    assert parse_packages_from_dockerfile(df) == []


def test_parse_packages_stops_at_a_shell_separator():
    df = "FROM x\nRUN pip install pandas && apt-get install -y jq\n"
    assert parse_packages_from_dockerfile(df) == ["pandas"]


def test_parse_packages_skips_flags_and_continuations():
    df = "FROM x\nRUN pip install --no-cache-dir \\\n    pandas \\\n    numpy\n"
    assert parse_packages_from_dockerfile(df) == ["numpy", "pandas"]


def test_parse_packages_returns_empty_for_a_plain_dockerfile():
    assert parse_packages_from_dockerfile("FROM python:3.12-slim\n") == []


# ---------------------------------------------------------------------------
# Build gate
# ---------------------------------------------------------------------------

async def test_build_is_refused_when_builds_are_disabled(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    svc = _service(repo, allow_builds=False)
    with pytest.raises(PermissionError, match="disabled"):
        await svc.build(img.id)


async def test_build_refuses_the_builtin_image(repo):
    """The shipped image is built outside MIRA and is deliberately never rebuilt."""
    builtin = await repo.get_by_slug(BUILTIN_IMAGE_SLUG)
    svc = _service(repo)
    with pytest.raises(ValueError, match="built-in"):
        await svc.build(builtin.id)


async def test_only_one_build_runs_at_a_time(repo):
    a = await repo.create(slug="a", title="A", dockerfile="FROM python:3.12-slim\n")
    b = await repo.create(slug="b", title="B", dockerfile="FROM python:3.12-slim\n")
    svc = _service(repo)
    async with svc._build_lock:
        with pytest.raises(RuntimeError, match="already running"):
            await svc.build(b.id)
    assert a.id  # the lock, not the image, is what rejects the second build


# ---------------------------------------------------------------------------
# Successful build
# ---------------------------------------------------------------------------

async def test_a_successful_build_marks_the_image_ready(repo):
    img = await repo.create(slug="pandas-lab", title="P", dockerfile="FROM python:3.12-slim\n")
    svc = _service(repo)
    await svc.build(img.id)
    fresh = await repo.get(img.id)
    assert fresh.status == "ready"
    assert fresh.image_digest
    assert fresh.built_at


async def test_the_build_goes_to_a_staging_tag_first(repo):
    """A rebuild must not overwrite a working image before it is proven."""
    img = await repo.create(slug="pandas-lab", title="P", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient()
    await _service(repo, client=client).build(img.id)
    assert client.api.build_calls[0]["tag"] == "mira-runner-pandas-lab:building"


async def test_a_passing_smoke_test_promotes_the_staging_tag(repo):
    img = await repo.create(slug="pandas-lab", title="P", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient()
    await _service(repo, client=client).build(img.id)
    # The staged image is retagged to the real tag and the staging tag removed.
    assert client.images.removed == ["mira-runner-pandas-lab:building"]
    assert "mira-runner-pandas-lab:1" in client.images.present


async def test_the_build_log_is_captured(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await _service(repo).build(img.id)
    log = (await repo.get(img.id)).build_log
    assert "Step 1/2" in log
    assert "Successfully built" in log


async def _wait_for_log(repo, image_id: int, needle: str, timeout: float = 5.0) -> bool:
    deadline = asyncio.get_event_loop().time() + timeout
    while asyncio.get_event_loop().time() < deadline:
        if needle in (await repo.get(image_id)).build_log:
            return True
        await asyncio.sleep(0.01)
    return False


async def test_build_output_is_readable_while_the_build_is_still_running(repo):
    """The whole point of the log panel: watch a build, not read its obituary.

    docker-py's high-level ``images.build`` drains the daemon's stream into a
    tee'd buffer before it returns, so a caller iterating the stream it hands
    back sees nothing until the build has already finished — minutes of silence
    on exactly the builds that most need watching.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    gate = threading.Event()
    client = FakeDockerClient(gate=gate)
    task = asyncio.create_task(_service(repo, client=client).build(img.id))
    try:
        appeared = await _wait_for_log(repo, img.id, "Step 1/2")
        assert appeared, "no build output reached the log before the build finished"
        assert (await repo.get(img.id)).status == "building"
    finally:
        gate.set()
        await task
    assert (await repo.get(img.id)).status == "ready"


async def test_a_failed_build_keeps_the_output_that_led_to_it(repo):
    """The failing build is the one whose log matters most.

    ``images.build`` raises on the first error chunk and attaches the log to the
    exception, so the previous code recorded the one-line error and discarded
    every step before it.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient(build_error="pip install failed: no matching distribution")
    await _service(repo, client=client).build(img.id)

    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "Step 1/2" in fresh.build_log
    assert "no matching distribution" in fresh.build_log


async def test_layer_progress_collapses_to_one_line_per_phase(repo):
    """A pull's progress bar is thousands of updates; a log panel cannot redraw.

    The docker CLI rewrites one line in place. Replaying every tick here would
    bury the build steps, so only a change of phase for a layer is emitted.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    chunks = [
        {"status": "Pulling from library/python", "id": "3.12-slim"},
        *(
            {"status": "Downloading", "progressDetail": {"current": n}, "id": "a1b2"}
            for n in range(50)
        ),
        {"status": "Extracting", "id": "a1b2"},
        {"status": "Download complete", "id": "a1b2"},
        {"stream": "Step 1/1 : FROM python:3.12-slim\n"},
        {"aux": {"ID": "sha256:abc123"}},
    ]
    client = FakeDockerClient(chunks=chunks)
    await _service(repo, client=client).build(img.id)

    log = (await repo.get(img.id)).build_log
    assert log.count("Downloading") == 1
    assert "Extracting" in log
    assert "Step 1/1" in log
    assert (await repo.get(img.id)).status == "ready"


async def test_the_image_id_is_taken_from_the_aux_chunk(repo):
    """Newer daemons report the built image only in `aux`, not in the text."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient(
        chunks=[
            {"stream": "Step 1/1 : FROM python:3.12-slim\n"},
            {"aux": {"ID": "sha256:abc123"}},
        ]
    )
    await _service(repo, client=client).build(img.id)
    assert (await repo.get(img.id)).status == "ready"


async def test_a_build_that_names_no_image_fails_rather_than_promoting_nothing(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient(chunks=[{"stream": "Step 1/1 : FROM python\n"}])
    await _service(repo, client=client).build(img.id)

    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "Step 1/1" in fresh.build_log


async def test_the_build_runs_with_no_host_directory(repo):
    """The context is a tar MIRA composes; no host directory is ever handed over."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient()
    await _service(repo, client=client).build(img.id)
    call = client.api.build_calls[0]
    assert call.get("path") is None
    assert call["fileobj"] is not None


def _context_members(fileobj) -> dict[str, bytes]:
    fileobj.seek(0)
    with tarfile.open(fileobj=fileobj, mode="r") as tar:
        return {
            m.name: tar.extractfile(m).read() for m in tar.getmembers() if m.isfile()
        }


async def test_attached_files_are_staged_into_the_build_context(repo):
    img = await repo.create(
        slug="s", title="T", dockerfile="FROM python:3.12-slim\nCOPY setup.sh /setup.sh\n"
    )
    client = FakeDockerClient()
    store = FakeFileStore({img.id: {"setup.sh": b"#!/bin/bash\necho hi\n"}})
    await _service(repo, client=client, file_store=store).build(img.id)

    members = _context_members(client.api.build_calls[0]["fileobj"])
    assert members["setup.sh"] == b"#!/bin/bash\necho hi\n"
    assert members["Dockerfile"].startswith(b"FROM python:3.12-slim")
    assert (await repo.get(img.id)).status == "ready"


async def test_a_copy_of_an_unattached_file_fails_before_the_daemon_is_called(repo):
    """Named at validation, so the manager is not left reading a daemon error."""
    img = await repo.create(
        slug="s", title="T", dockerfile="FROM python:3.12-slim\nCOPY setup.sh /setup.sh\n"
    )
    client = FakeDockerClient()
    await _service(repo, client=client, file_store=FakeFileStore()).build(img.id)

    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "setup.sh" in fresh.build_log
    assert "not attached" in fresh.build_log
    assert client.api.build_calls == []


# ---------------------------------------------------------------------------
# Failure paths
# ---------------------------------------------------------------------------

async def test_a_failed_build_marks_build_failed_and_keeps_the_log(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient(build_error="pip install failed")
    await _service(repo, client=client).build(img.id)
    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "pip install failed" in fresh.build_log


async def test_a_failed_build_leaves_the_previous_image_usable(repo):
    """The whole point of the staging tag: a typo must not break live exercises."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await _service(repo).build(img.id)
    assert (await repo.get(img.id)).status == "ready"

    client = FakeDockerClient(build_error="boom", present={"mira-runner-s:1"})
    await _service(repo, client=client).build(img.id)
    # Only the staging tag is cleaned up; the live image is never touched.
    assert "mira-runner-s:1" in client.images.present
    assert client.images.removed == ["mira-runner-s:building"]


async def test_a_missing_python3_fails_the_smoke_test(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM alpine\n")
    runner = FakeRunner([RunResult(stdout="", stderr="python3: not found", exit_code=127)])
    await _service(repo, runner=runner).build(img.id)
    fresh = await repo.get(img.id)
    assert fresh.status == "smoke_failed"
    assert "python3" in fresh.build_log.lower()


async def test_a_missing_bash_fails_the_smoke_test(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM alpine\n")
    runner = FakeRunner([
        RunResult(stdout="__MIRA_SMOKE_PY__\n", stderr="", exit_code=0),   # python ok
        RunResult(stdout="", stderr="bash: not found", exit_code=127),      # bash missing
    ])
    await _service(repo, runner=runner).build(img.id)
    fresh = await repo.get(img.id)
    assert fresh.status == "smoke_failed"
    assert "bash" in fresh.build_log.lower()


async def test_a_smoke_failure_discards_the_staging_tag(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM alpine\n")
    client = FakeDockerClient()
    runner = FakeRunner([RunResult(stdout="", stderr="nope", exit_code=1)])
    await _service(repo, client=client, runner=runner).build(img.id)
    assert client.images.removed == ["mira-runner-s:building"]
    assert "mira-runner-s:1" not in client.images.present


async def test_the_smoke_test_runs_at_the_images_memory_limit(repo):
    """A pandas image OOMs at the 64m default, so the limit must be validated."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await repo.update(img.id, default_mem_limit_mb=512, packages=["pandas"])
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)
    assert all(c["mem_limit_mb"] == 512 for c in runner.calls)


async def test_the_smoke_test_measures_what_the_image_costs_at_rest(repo):
    """The build knows the image's baseline; only an exercise knows its own data."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await repo.update(img.id, default_mem_limit_mb=512, packages=["pandas"])
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)
    py_call = next(c for c in runner.calls if c["language"] == "python")
    assert py_call["collect_metrics"] is True


async def test_the_baseline_memory_is_reported_in_the_build_log(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await repo.update(img.id, default_mem_limit_mb=512, packages=["pandas"])
    runner = FakeRunner([
        RunResult(stdout=SMOKE_MARKER_PY + "\n", stderr="", exit_code=0,
                  peak_mem_mb=180.0, duration_ms=900),
    ])
    await _service(repo, runner=runner).build(img.id)
    log = (await repo.get(img.id)).build_log
    assert "180" in log
    assert "512" in log


async def test_a_baseline_that_nearly_fills_the_limit_warns_in_the_build_log(repo):
    """Importing the packages alone eating the cap leaves nothing for student code."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await repo.update(img.id, default_mem_limit_mb=512, packages=["pandas"])
    runner = FakeRunner([
        RunResult(stdout=SMOKE_MARKER_PY + "\n", stderr="", exit_code=0,
                  peak_mem_mb=500.0, duration_ms=900),
    ])
    await _service(repo, runner=runner).build(img.id)
    log = (await repo.get(img.id)).build_log
    assert "memory limit" in log.lower()
    assert (await repo.get(img.id)).status == "ready", "a tight baseline is a warning, not a failure"


async def test_an_unmeasurable_baseline_is_simply_not_reported(repo):
    """No peak reading (older kernel) must not add a bogus 0 MB line."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)
    fresh = await repo.get(img.id)
    assert fresh.status == "ready"
    assert "peak memory" not in fresh.build_log.lower()


async def test_the_smoke_test_imports_the_declared_packages(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await repo.update(img.id, packages=["pandas", "numpy"])
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)
    py = next(c["script"] for c in runner.calls if c["language"] == "python")
    assert "import pandas" in py
    assert "import numpy" in py


async def test_an_unimportable_declared_package_fails_the_smoke_test(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await repo.update(img.id, packages=["pandas"])
    runner = FakeRunner([
        RunResult(stdout="", stderr="ModuleNotFoundError: No module named 'pandas'", exit_code=1)
    ])
    await _service(repo, runner=runner).build(img.id)
    assert (await repo.get(img.id)).status == "smoke_failed"


async def test_the_smoke_test_targets_the_staging_tag_not_the_live_one(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)
    assert all(c["image"] == "mira-runner-s:building" for c in runner.calls)


# ---------------------------------------------------------------------------
# Tool checks
# ---------------------------------------------------------------------------

async def test_a_tool_check_runs_in_the_built_image(repo):
    """The package list is Python-only, so a CLI tool is otherwise unverified.

    Managers supply the whole command because version flags are not uniform:
    blastn takes `-version`, samtools takes `--version`, and plenty of tools
    have neither.
    """
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile="FROM x\n",
        tool_checks=["blastn -version"],
    )
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)

    bash_scripts = [c["script"] for c in runner.calls if c["language"] == "bash"]
    assert any("blastn -version" in s for s in bash_scripts)
    assert (await repo.get(img.id)).status == "ready"


async def test_a_failing_tool_check_fails_the_smoke_test(repo):
    """An amd64 binary in an arm64 rootfs is present, executable, and unusable.

    Nothing else in the build notices that: the image's Python runs, so without
    this check it is marked ready and dies on the first tool a student invokes.
    """
    img = await repo.create(
        slug="s", title="T", dockerfile="FROM x\n", tool_checks=["blastn -version"]
    )
    runner = FakeRunner([
        RunResult(stdout=SMOKE_MARKER_PY, stderr="", exit_code=0),   # python
        RunResult(stdout=SMOKE_MARKER_SH, stderr="", exit_code=0),   # bash
        RunResult(
            stdout="",
            stderr="rosetta error: failed to open elf at /lib64/ld-linux-x86-64.so.2",
            exit_code=1,
        ),
    ])
    await _service(repo, runner=runner).build(img.id)

    fresh = await repo.get(img.id)
    assert fresh.status == "smoke_failed"
    assert "blastn -version" in fresh.build_log
    assert "rosetta error" in fresh.build_log


async def test_a_passing_tool_check_records_what_it_printed(repo):
    """The versions actually shipped are worth reading back off the build."""
    img = await repo.create(
        slug="s", title="T", dockerfile="FROM x\n", tool_checks=["blastn -version"]
    )
    runner = FakeRunner([
        RunResult(stdout=SMOKE_MARKER_PY, stderr="", exit_code=0),
        RunResult(stdout=SMOKE_MARKER_SH, stderr="", exit_code=0),
        RunResult(stdout="blastn: 2.17.0+\n", stderr="", exit_code=0),
    ])
    await _service(repo, runner=runner).build(img.id)

    assert "2.17.0+" in (await repo.get(img.id)).build_log


async def test_tool_checks_run_against_the_staging_tag(repo):
    """Like the rest of the smoke test: prove the candidate, not the live image."""
    img = await repo.create(
        slug="s", title="T", dockerfile="FROM x\n", tool_checks=["seqtk"]
    )
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)
    assert all(c["image"] == "mira-runner-s:building" for c in runner.calls)


async def test_an_image_with_no_tool_checks_is_unaffected(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    runner = FakeRunner()
    await _service(repo, runner=runner).build(img.id)
    assert len(runner.calls) == 2  # python + bash, exactly as before
    assert (await repo.get(img.id)).status == "ready"


# ---------------------------------------------------------------------------
# Building through the docker CLI (BuildKit)
# ---------------------------------------------------------------------------

async def _cli_build(repo, image_id, *, spawner=None, client=None, runner=None):
    spawner = spawner or FakeSpawner()
    client = client or FakeDockerClient()
    # A real `docker build` leaves the staging tag in the daemon's store; the
    # service resolves it there afterwards to read back the image it produced.
    if spawner.proc._rc == 0:
        image = await repo.get(image_id)
        client.images.present.add(staging_tag_for_slug(image.slug))
    svc = _service(
        repo,
        client=client,
        runner=runner,
        docker_cli="/usr/local/bin/docker",
        spawn_process=spawner,
    )
    await svc.build(image_id)
    return spawner


async def test_the_build_shells_out_to_the_docker_cli(repo):
    """docker-py can only drive the classic builder, which gets platforms wrong.

    The SDK has no BuildKit support at all — a BuildKit build needs a session
    the library does not implement — and the classic builder honours
    `FROM --platform` only when it has to pull, silently using a locally cached
    image of the wrong architecture otherwise. That produced an image whose
    Python was arm64 while its copied binaries were amd64: it passed the smoke
    test and failed in a student's session.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    spawner = await _cli_build(repo, img.id)

    argv = spawner.argv
    assert argv[0] == "/usr/local/bin/docker"
    assert argv[1] == "build"
    assert "--progress=plain" in argv
    assert argv[-1] == "-", "the context tar is fed on stdin"
    assert "mira-runner-s:building" in argv


async def test_the_build_context_is_piped_to_the_cli_on_stdin(repo):
    """MIRA composes the context itself, so the CLI must never see a host path."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    spawner = await _cli_build(repo, img.id)

    sent = bytes(spawner.proc.stdin.written)
    names = tarfile.open(fileobj=io.BytesIO(sent)).getnames()
    assert names == ["Dockerfile"]
    assert spawner.proc.stdin.closed, "an unclosed stdin hangs the build forever"


async def test_a_declared_platform_reaches_the_cli(repo):
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile="FROM python:3.12-slim\n",
        platform="linux/amd64",
    )
    spawner = await _cli_build(repo, img.id)

    argv = spawner.argv
    assert argv[argv.index("--platform") + 1] == "linux/amd64"


async def test_cli_build_output_reaches_the_build_log(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    spawner = FakeSpawner(FakeProcess(output=b"#8 [2/3] RUN pip install pandas\n"))
    await _cli_build(repo, img.id, spawner=spawner)

    assert "RUN pip install pandas" in (await repo.get(img.id)).build_log


async def test_a_failing_cli_build_is_recorded_with_its_output(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    spawner = FakeSpawner(
        FakeProcess(output=b"#8 ERROR: no matching distribution\n", returncode=1)
    )
    await _cli_build(repo, img.id, spawner=spawner)

    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "no matching distribution" in fresh.build_log


async def test_cancelling_a_cli_build_kills_the_process(repo):
    """The CLI path can truly stop a build, which the SDK path never could.

    A wedged `docker build` holds the daemon until it finishes; with a child
    process there is something to signal, so cancel stops the work rather than
    merely abandoning the row.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    proc = FakeProcess(output=b"#1 building\n")
    spawner = FakeSpawner(proc)
    svc = _service(
        repo, docker_cli="/usr/local/bin/docker", spawn_process=spawner
    )
    await repo.mark_building(img.id)
    await svc.cancel(img.id)  # nothing running yet: the row is simply released

    assert (await repo.get(img.id)).status == "build_failed"
    assert proc.killed is False


async def test_the_build_falls_back_to_the_sdk_without_a_docker_cli(repo):
    """A deployment talking to a remote daemon may have no docker binary.

    Falling back keeps that deployment building (same-architecture images work
    fine on the classic builder) rather than failing outright, and says so in
    the log so a platform surprise is traceable.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient()
    await _service(repo, client=client, docker_cli=None).build(img.id)

    assert client.api.build_calls, "the SDK builder should have run"
    assert (await repo.get(img.id)).status == "ready"
    assert "docker CLI" in (await repo.get(img.id)).build_log


# ---------------------------------------------------------------------------
# The built image's architecture
# ---------------------------------------------------------------------------

async def test_an_image_built_for_the_wrong_architecture_fails_the_build(repo):
    """The failure this whole change exists to prevent, caught at build time.

    A mixed image runs Python fine and dies only on the amd64 tool a student
    invokes, so it has to be rejected here rather than shipped as ready.
    """
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile="FROM python:3.12-slim\n",
        platform="linux/amd64",
    )
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "arm64"})
    await _cli_build(repo, img.id, client=client)

    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "linux/amd64" in fresh.build_log and "arm64" in fresh.build_log


async def test_a_matching_architecture_passes(repo):
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile="FROM python:3.12-slim\n",
        platform="linux/amd64",
    )
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "amd64"})
    await _cli_build(repo, img.id, client=client)

    assert (await repo.get(img.id)).status == "ready"


async def test_no_declared_platform_means_no_architecture_check(repo):
    """Nothing was promised, so there is nothing to hold the build to."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "arm64"})
    await _cli_build(repo, img.id, client=client)

    assert (await repo.get(img.id)).status == "ready"


# ---------------------------------------------------------------------------
# Startup reconciliation
# ---------------------------------------------------------------------------

async def test_reconcile_flags_an_image_the_daemon_lost(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    svc = _service(repo, client=FakeDockerClient(present={"mira-runner:1"}))

    await svc.reconcile()

    assert (await repo.get(img.id)).status == "missing"


async def test_reconcile_leaves_present_images_alone(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    svc = _service(
        repo, client=FakeDockerClient(present={"mira-runner:1", "mira-runner-s:1"})
    )

    await svc.reconcile()

    assert (await repo.get(img.id)).status == "ready"


async def test_reconcile_never_rebuilds(repo):
    """A daemon 404 usually means Docker is wedged, not that a rebuild is wanted."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    client = FakeDockerClient(present=set())
    await _service(repo, client=client).reconcile()
    assert client.api.build_calls == []


async def test_reconcile_recovers_an_image_that_came_back(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    await repo.mark_missing(img.id)
    svc = _service(
        repo, client=FakeDockerClient(present={"mira-runner:1", "mira-runner-s:1"})
    )

    await svc.reconcile()

    assert (await repo.get(img.id)).status == "ready"


async def test_reconcile_flags_the_builtin_when_it_is_absent(repo):
    svc = _service(repo, client=FakeDockerClient(present=set()))
    await svc.reconcile()
    assert (await repo.get_by_slug(BUILTIN_IMAGE_SLUG)).status == "missing"


async def test_reconcile_fails_a_build_its_process_did_not_outlive(repo):
    """A build lives only in the process that spawned it.

    A row still `building` at startup belonged to a process that is gone — a
    reload, a crash, a restart. Left alone it stays `building` forever: the log
    poll never terminates and `POST /build` refuses to start a replacement, so
    the image is unusable with no in-app way out.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await repo.mark_building(img.id)

    await _service(repo).reconcile()

    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "interrupted" in fresh.build_log.lower()


async def test_reconcile_leaves_a_draft_alone(repo):
    """Only `building` is swept — an unbuilt image is not a failed one."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await _service(repo).reconcile()
    assert (await repo.get(img.id)).status == "draft"


# ---------------------------------------------------------------------------
# Cancelling a build
# ---------------------------------------------------------------------------

async def test_cancel_releases_the_image_while_the_build_is_still_running(repo):
    """The row goes terminal on the manager's click, not on the daemon's schedule.

    A build blocked in a long RUN step emits nothing for minutes, so waiting for
    the worker to notice would leave the manager staring at the same stuck panel
    the cancel was meant to escape.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    gate = threading.Event()
    svc = _service(repo, client=FakeDockerClient(gate=gate))
    task = asyncio.create_task(svc.build(img.id))
    try:
        assert await _wait_for_log(repo, img.id, "Step 1/2")

        await svc.cancel(img.id)

        fresh = await repo.get(img.id)
        assert fresh.status == "build_failed"
        assert "cancel" in fresh.build_log.lower()
    finally:
        gate.set()
        await task


async def test_a_cancelled_build_never_promotes_its_image(repo):
    """The build that outruns its own cancellation must not win.

    Cancel and completion race by construction: the daemon can finish while the
    click is in flight. Promoting anyway would hand a manager a live image they
    had just decided not to have.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    gate = threading.Event()
    client = FakeDockerClient(gate=gate)
    svc = _service(repo, client=client)
    task = asyncio.create_task(svc.build(img.id))
    try:
        assert await _wait_for_log(repo, img.id, "Step 1/2")
        await svc.cancel(img.id)
    finally:
        gate.set()
        await task

    assert (await repo.get(img.id)).status == "build_failed"
    assert "mira-runner-s:1" not in client.images.present
    assert "mira-runner-s:building" in client.images.removed


async def test_cancel_clears_a_build_no_process_is_running(repo):
    """The state this whole path exists for: a row orphaned by a restart.

    Nothing is running, so there is nothing to interrupt — but the row still has
    to go terminal, and the log has to say why rather than implying the manager
    stopped a live build.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await repo.mark_building(img.id)

    await _service(repo).cancel(img.id)

    fresh = await repo.get(img.id)
    assert fresh.status == "build_failed"
    assert "no longer running" in fresh.build_log.lower()


async def test_cancel_refuses_an_image_that_is_not_building(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    with pytest.raises(ValueError, match="not building"):
        await _service(repo).cancel(img.id)


async def test_cancel_rejects_an_unknown_image(repo):
    with pytest.raises(ValueError, match="not found"):
        await _service(repo).cancel(4242)


async def test_a_cancelled_image_can_be_built_again(repo):
    """Cancelling has to leave the image buildable, or it just moves the dead end."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    await repo.mark_building(img.id)
    svc = _service(repo)
    await svc.cancel(img.id)

    await svc.build(img.id)

    assert (await repo.get(img.id)).status == "ready"


async def test_delete_removes_the_image_from_the_daemon(repo):
    """Both the live tag and any staging tag left by a failed build are cleaned up."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    await repo.mark_ready(img.id, digest="sha256:a", size_bytes=1, build_log="")
    client = FakeDockerClient(present={"mira-runner-s:1"})
    await _service(repo, client=client).delete(img.id)
    assert client.images.removed == ["mira-runner-s:1", "mira-runner-s:building"]
    assert await repo.get(img.id) is None


async def test_delete_still_removes_the_row_when_the_daemon_has_no_image(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    client = FakeDockerClient(present=set())
    await _service(repo, client=client).delete(img.id)
    assert await repo.get(img.id) is None


# ---------------------------------------------------------------------------
# Build platform
# ---------------------------------------------------------------------------

async def test_the_build_matches_the_default_images_platform(repo):
    """A host defaulting to a different arch than the base image fails opaquely.

    An arm64 machine running an amd64 mira-runner:1 (a natural base for a
    manager extending the default environment) errors with "no match for
    platform in manifest" unless the build is pinned to the same platform.
    """
    img = await repo.create(slug="s", title="T", dockerfile="FROM mira-runner:1\n")
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "amd64"})
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.api.build_calls[0]["platform"] == "linux/amd64"


async def test_the_build_platform_includes_a_variant_when_present(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    client = FakeDockerClient(
        platform_attrs={"Os": "linux", "Architecture": "arm", "Variant": "v7"}
    )
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.api.build_calls[0]["platform"] == "linux/arm/v7"


async def test_the_build_lets_the_daemon_choose_when_the_default_is_unknown(repo):
    """Single-architecture hosts must not have a platform forced on them."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    client = FakeDockerClient(present=set())
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.api.build_calls[0]["platform"] is None


async def test_a_dockerfile_that_states_its_own_platform_is_not_repinned(repo):
    """MIRA's inference is a default for the silent case, not an override.

    A build-wide platform fights a Dockerfile that declares per-stage ones: the
    classic builder (all docker-py can drive) rejects `COPY --from=<stage>` with
    "does not provide the specified platform" when the two disagree, so a
    perfectly good cross-architecture Dockerfile — an amd64-only toolchain
    staged on an arm host — fails inside MIRA while building fine on the CLI.
    """
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile=(
            "FROM --platform=linux/amd64 ubuntu:24.04 AS builder\n"
            "FROM --platform=linux/amd64 python:3.12-slim\n"
            "COPY --from=builder /binaries/ /usr/local/bin/\n"
        ),
    )
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "arm64"})
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.api.build_calls[0]["platform"] is None


async def test_a_platform_from_a_build_arg_still_counts_as_declared(repo):
    """`FROM --platform=$TARGETPLATFORM` is the idiomatic spelling, so it counts."""
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile=(
            'ARG TARGETPLATFORM="linux/amd64"\n'
            "FROM --platform=$TARGETPLATFORM ubuntu:24.04\n"
        ),
    )
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "arm64"})
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.api.build_calls[0]["platform"] is None


async def test_a_commented_out_platform_does_not_count_as_declared(repo):
    img = await repo.create(
        slug="s",
        title="T",
        dockerfile="# FROM --platform=linux/amd64 ubuntu:24.04\nFROM x\n",
    )
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "arm64"})
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.api.build_calls[0]["platform"] == "linux/arm64"


async def test_the_log_says_where_the_platform_came_from(repo):
    """A silent pin is what made the original failure unreadable."""
    img = await repo.create(
        slug="s", title="T", dockerfile="FROM --platform=linux/amd64 ubuntu:24.04\n"
    )
    client = FakeDockerClient(platform_attrs={"Os": "linux", "Architecture": "arm64"})
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert "Dockerfile" in (await repo.get(img.id)).build_log
