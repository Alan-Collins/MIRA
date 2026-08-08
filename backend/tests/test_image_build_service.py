"""ImageBuildService: build → smoke test → promote, and startup reconciliation.

Driven by a fake Docker client, so no daemon is needed. The Docker-gated
end-to-end build lives in test_image_build_docker.py.
"""

from __future__ import annotations

import pytest

from mira.execution.image_build import (
    DOCKERFILE_MAX_BYTES,
    SMOKE_MARKER_PY,
    ImageBuildService,
    parse_packages_from_dockerfile,
    validate_dockerfile,
)
from mira.execution.types import RunResult
from mira.storage.runner_image_repository import (
    BUILTIN_IMAGE_SLUG,
    RunnerImageRepository,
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
        build_error: str | None = None,
        present: set[str] | None = None,
        platform_attrs: dict | None = None,
    ) -> None:
        self.build_error = build_error
        self.present = present if present is not None else {"mira-runner:1"}
        self.platform_attrs = platform_attrs or {}
        self.build_calls: list[dict] = []
        self.removed: list[str] = []
        self.log_lines = ["Step 1/2 : FROM python:3.12-slim\n", "Successfully built abc123\n"]

    def build(self, **kwargs):
        self.build_calls.append(kwargs)
        if self.build_error:
            import docker.errors
            raise docker.errors.BuildError(self.build_error, build_log=[])
        tag = kwargs.get("tag", "x")
        self.present.add(tag)
        return FakeImage(tag, self), [{"stream": line} for line in self.log_lines]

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


class FakeDockerClient:
    def __init__(self, **kwargs) -> None:
        self.images = FakeImages(**kwargs)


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


@pytest.fixture
async def store(tmp_path):
    store = SqliteRepository(tmp_path / "t.db")
    await store.connect()
    yield store
    await store.close()


@pytest.fixture
async def repo(store):
    return RunnerImageRepository(store._conn)


def _service(repo, *, client=None, runner=None, allow_builds=True, default_image=None):
    return ImageBuildService(
        repo=repo,
        docker_client=client or FakeDockerClient(),
        runner=runner or FakeRunner(),
        allow_builds=allow_builds,
        build_timeout_s=30.0,
        default_image=default_image,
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


def test_validate_rejects_copy_from_the_build_context():
    """Builds run with no context, so COPY of a local path can never work."""
    with pytest.raises(ValueError, match="no build context"):
        validate_dockerfile("FROM python:3.12-slim\nCOPY ./app /app\n")


def test_validate_rejects_add_from_the_build_context():
    with pytest.raises(ValueError, match="no build context"):
        validate_dockerfile("FROM python:3.12-slim\nADD data.csv /data.csv\n")


def test_validate_rejects_copy_with_flags_from_the_build_context():
    """A flag on the line must not be mistaken for a non-context source."""
    with pytest.raises(ValueError, match="no build context"):
        validate_dockerfile("FROM python:3.12-slim\nCOPY --chown=1000:1000 ./app /app\n")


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
    assert client.images.build_calls[0]["tag"] == "mira-runner-pandas-lab:building"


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


async def test_the_build_runs_with_no_context(repo):
    """No build context means COPY/ADD of local paths is structurally impossible."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM python:3.12-slim\n")
    client = FakeDockerClient()
    await _service(repo, client=client).build(img.id)
    call = client.images.build_calls[0]
    assert call.get("path") is None
    assert call["fileobj"] is not None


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
    assert client.images.build_calls == []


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
    assert client.images.build_calls[0]["platform"] == "linux/amd64"


async def test_the_build_platform_includes_a_variant_when_present(repo):
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    client = FakeDockerClient(
        platform_attrs={"Os": "linux", "Architecture": "arm", "Variant": "v7"}
    )
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.images.build_calls[0]["platform"] == "linux/arm/v7"


async def test_the_build_lets_the_daemon_choose_when_the_default_is_unknown(repo):
    """Single-architecture hosts must not have a platform forced on them."""
    img = await repo.create(slug="s", title="T", dockerfile="FROM x\n")
    client = FakeDockerClient(present=set())
    await _service(repo, client=client, default_image="mira-runner:1").build(img.id)
    assert client.images.build_calls[0]["platform"] is None
