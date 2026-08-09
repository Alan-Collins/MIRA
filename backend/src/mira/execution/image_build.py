"""Building, validating and reconciling manager-supplied runner images.

Flow for one build:

    validate → build to a *staging* tag → smoke test the staged image
             → promote to the live tag (or discard it)

The staging tag is the important part. A rebuild that went straight to the live
tag would let one typo in a Dockerfile break every exercise already using that
image; building to ``mira-runner-<slug>:building`` and promoting only after the
smoke test passes means a failed rebuild leaves the working image untouched.

The smoke test runs the *real* runner harness against the staged image, with the
real hardening flags. It is what turns "docker build succeeded" into "this can
actually execute a student's code", and it catches the failure a manager is most
likely to hit first: the 64MB default memory limit, which OOMs any scientific
Python stack (numpy alone is ~40-60MB RSS, pandas ~90-120MB).

Security note: ``docker build`` is root-level code execution on the host daemon
with network access, which is a step up from a ``before_script`` (that only ever
runs inside the locked-down sandbox). It is gated on ``allow_builds``
(``MIRA_ALLOW_IMAGE_BUILDS``) on top of the manager role. Runtime isolation of
student code is unaffected by anything a Dockerfile declares — the runner forces
``user=nobody``, ``cap_drop=ALL``, ``no-new-privileges``, ``network_disabled``
and ``entrypoint=[]`` at container-create time regardless.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
import os
import re
import shutil
import tarfile
import threading
from collections.abc import Collection, Sequence
from fnmatch import fnmatch
from typing import TYPE_CHECKING

import docker
import docker.errors

from ..storage.runner_image_repository import (
    RunnerImage,
    RunnerImageRepository,
    staging_tag_for_slug,
)
from .resource_report import RESOURCE_WARN_RATIO
from .types import DEFAULT_MEM_LIMIT_MB

if TYPE_CHECKING:  # pragma: no cover
    from .base import CodeRunner

logger = logging.getLogger(__name__)

# A Dockerfile is prose-sized. The cap exists so an accidental paste of a binary
# or a whole repo is rejected at the edge rather than stored and shipped to the
# daemon.
DOCKERFILE_MAX_BYTES = 64_000

# Printed by the smoke scripts; seeing it on stdout is what proves the
# interpreter ran the injected script rather than the image's own entrypoint.
SMOKE_MARKER_PY = "__MIRA_SMOKE_PY__"
SMOKE_MARKER_SH = "__MIRA_SMOKE_SH__"

# Instructions that read from the build context. MIRA's context holds exactly
# the Dockerfile plus the files a manager attached to the image, so these lines
# are checked against that list. Docker would fail an unresolvable one anyway,
# but naming the missing file up front beats a daemon error three minutes in.
_CONTEXT_ONLY = re.compile(r"^\s*(COPY|ADD)\s+(.*)$", re.IGNORECASE)
_URL_SOURCE = re.compile(r"^(https?|git)://", re.IGNORECASE)
# `COPY --from=<stage|image>` reads out of another image, not the build context,
# so it is unaffected by there being no context. Multi-stage builds are the
# normal way to get a compiled tool into a slim final image, which makes this the
# most common legitimate COPY in a runner Dockerfile.
_FROM_FLAG = re.compile(r"^--from=", re.IGNORECASE)

# A `FROM` that names its own platform. Its presence means the manager has
# stated an architecture intent per stage, which MIRA must not override — see
# `dockerfile_declares_platform`.
_FROM_PLATFORM = re.compile(r"^\s*FROM\s+--platform=", re.IGNORECASE)

_PIP_INSTALL = re.compile(
    r"(?:pip3?|python3?\s+-m\s+pip)\s+install\s+(.*)", re.IGNORECASE
)
# Where one shell command ends and the next begins. Without this, the `.*` above
# swallows whatever is chained after the pip install and its tokens get read as
# package names.
_SHELL_SEPARATOR = re.compile(r"&&|\|\||[;|]")


def _context_source(raw: str) -> str | None:
    """Normalise a COPY/ADD source to a context-relative name.

    Returns ``None`` when the path leaves the context (absolute, or climbing out
    through ``..``), which no attachment can ever satisfy.
    """
    src = raw.strip().strip('"')
    if src.startswith("/"):
        return None
    while src.startswith("./"):
        src = src[2:]
    if not src or src == "." or any(part == ".." for part in src.split("/")):
        return None
    return src


def validate_dockerfile(
    text: str, *, staged_files: Collection[str] | None = None
) -> None:
    """Reject a Dockerfile MIRA structurally cannot build, with a clear reason.

    Deliberately *not* a security control — a Dockerfile that passes here can
    still run arbitrary root commands during the build, which is exactly why
    building is gated on ``MIRA_ALLOW_IMAGE_BUILDS``. This only catches shapes
    that would fail confusingly or produce an unusable image.

    ``staged_files`` is the list of attachments the build context will hold.
    Pass it at **build** time, where it is known. Leave it ``None`` at create and
    save time: files attach to a saved image, so a Dockerfile has to be storable
    before its files exist, or the manager deadlocks — no row to attach to until
    the COPY validates, and no valid COPY until the file is attached. Sources
    that no attachment could ever satisfy are still caught either way.
    """
    if not text.strip():
        raise ValueError("The Dockerfile is empty.")
    if len(text.encode("utf-8")) > DOCKERFILE_MAX_BYTES:
        raise ValueError(
            f"The Dockerfile is too large (limit {DOCKERFILE_MAX_BYTES} bytes)."
        )

    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    if not any(ln.strip().upper().startswith("FROM") for ln in lines):
        raise ValueError("The Dockerfile must start with a FROM instruction.")

    staged = None if staged_files is None else set(staged_files)

    for line in lines:
        match = _CONTEXT_ONLY.match(line)
        if not match:
            continue
        instruction, rest = match.group(1).upper(), match.group(2)
        args = rest.split()
        if any(_FROM_FLAG.match(a) for a in args):
            continue  # sourced from another stage or image, not the context
        sources = [a for a in args if not a.startswith("--")]
        # The last argument is the destination; everything before it is a source.
        for raw in sources[:-1]:
            if _URL_SOURCE.match(raw):
                continue
            src = _context_source(raw)
            if src is None:
                raise ValueError(
                    f"{instruction} {raw} points outside the build context. The "
                    "context holds only the files attached to this image, so a "
                    "source must be a plain name like 'setup.sh'."
                )
            if staged is None:
                continue  # resolved at build time, once the attachments are known
            if not any(fnmatch(name, src) for name in staged):
                raise ValueError(
                    f"{instruction} {raw} refers to a file that is not attached to "
                    "this image. Upload it under Files, copy it from an earlier "
                    "stage with COPY --from=<stage>, or create it with a RUN heredoc."
                )


def dockerfile_declares_platform(text: str) -> bool:
    """Whether any ``FROM`` names its own platform.

    When one does, MIRA must not impose a build-wide platform of its own. The
    two are not additive: docker-py can only drive the **classic** builder (a
    BuildKit build needs a session the SDK does not implement), and that builder
    fails ``COPY --from=<stage>`` with "does not provide the specified platform"
    whenever the build-wide platform disagrees with the stage's. The result was
    a Dockerfile that builds on the CLI — where the same file goes through
    BuildKit — and fails inside MIRA, which reads as MIRA being broken.

    Cross-architecture staging is the normal reason to write this: an amd64-only
    toolchain compiled in a builder stage and copied into the final image, on an
    arm host. So the flag is a deliberate statement, and it wins.
    """
    return any(
        _FROM_PLATFORM.match(line)
        for line in text.splitlines()
        if not line.strip().startswith("#")
    )


def parse_packages_from_dockerfile(text: str) -> list[str]:
    """Best-effort guess at the **Python** packages a Dockerfile pip-installs.

    Seeds the manager's package tags at upload time as an **editable
    suggestion**. The tags are what the mentor persona is told about the
    environment, so they must end up manager-confirmed rather than
    regex-derived — this only saves typing.

    Deliberately pip-only. Every tag is import-checked by the smoke test, and an
    apt package is usually a CLI tool or a shared library with no importable
    module of that name — seeding those handed the manager a list that failed its
    own build. System tools belong in the image's description instead.
    """
    # Join line continuations so a multi-line `pip install \` is one string.
    joined = re.sub(r"\\\s*\n\s*", " ", text)
    found: set[str] = set()
    for line in joined.splitlines():
        if line.strip().startswith("#"):
            continue
        match = _PIP_INSTALL.search(line)
        if not match:
            continue
        # Only the pip command's own arguments, not whatever is chained after it.
        for token in _SHELL_SEPARATOR.split(match.group(1))[0].split():
            if token.startswith("-") or token == "\\":
                continue
            if token.startswith("$") or "/" in token:
                continue
            # Strip a version pin: pandas==2.2 / numpy>=1.0 / scipy[extra]
            name = re.split(r"[=<>!~\[]", token)[0].strip()
            if name and re.fullmatch(r"[A-Za-z0-9._+-]+", name):
                found.add(name)
    return sorted(found)


def _dockerfile_context(
    text: str, staged: Sequence[tuple[str, bytes]] = ()
) -> io.BytesIO:
    """A tar stream holding the Dockerfile plus the image's attached files.

    MIRA composes the context in memory rather than pointing the daemon at a
    host directory, so what a build can see is exactly this list and nothing
    else — no stray file from the server's filesystem can be reached by a COPY.

    Attachments are mode 0o644: a script a manager wants executable should be
    ``chmod +x``'d by a RUN line, which keeps the intent visible in the
    Dockerfile rather than hidden in an upload's permission bits.
    """
    buf = io.BytesIO()
    entries: list[tuple[str, bytes]] = [("Dockerfile", text.encode("utf-8"))]
    entries.extend(staged)
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name, data in entries:
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    buf.seek(0)
    return buf


class _StreamRenderer:
    """Turns the daemon's chunk stream into the text a manager reads.

    Stateful for one reason: a layer pull emits a `status` chunk per progress
    tick — thousands of them for a base image. The docker CLI redraws one line in
    place; a log panel cannot, so replaying every tick would bury the build steps
    the manager is actually looking for. Only a change of phase for a given layer
    is emitted, which keeps "Downloading / Extracting / Pull complete" per layer
    and drops the bar itself.
    """

    def __init__(self) -> None:
        self._last_phase: dict[str, str] = {}

    def render(self, chunk: dict) -> str:
        if "stream" in chunk:
            return str(chunk["stream"])
        if "error" in chunk:
            return str(chunk["error"]).rstrip() + "\n"
        if "status" in chunk:
            layer = str(chunk.get("id") or "")
            status = str(chunk["status"])
            if self._last_phase.get(layer) == status:
                return ""
            self._last_phase[layer] = status
            return f"{status} {layer}".rstrip() + "\n"
        return ""


# What the classic builder prints when it has produced an image. Newer daemons
# report it only in an `aux` chunk, so both are read.
_BUILT_IMAGE_ID = re.compile(r"(?:^Successfully built |sha256:)([0-9a-f]+)$")


class _BuildCancelled(Exception):
    """Raised inside the build worker once a manager has cancelled.

    Distinct from a build failure because the terminal state is already written
    by ``cancel()`` — everything downstream must clean up and stay quiet rather
    than record a second, contradictory outcome.
    """


# Sentinel for "resolve the docker binary from PATH at construction". Explicit
# because ``None`` is a meaningful value: it means "there is no CLI, use the
# SDK", which is what a deployment talking to a remote daemon gets.
_RESOLVE_CLI = object()


class _BuildHandle:
    """What a running build exposes to a manager who wants it stopped.

    Two mechanisms because there are two builders. The CLI build has a child
    process, so cancelling it genuinely ends the work; the SDK build has only a
    thread draining a socket, so all it can do is stop consuming at the next
    chunk. ``stop`` does whichever applies.
    """

    def __init__(self) -> None:
        self.cancelled = threading.Event()
        self.proc = None

    def stop(self) -> None:
        self.cancelled.set()
        proc = self.proc
        if proc is not None and proc.returncode is None:
            proc.kill()


async def _spawn_docker(*argv: str):
    """Start `docker build`, with the context arriving on stdin.

    stderr is folded into stdout because BuildKit writes its entire progress
    stream to stderr — reading only stdout gives an empty log and a bare exit
    code, which is the failure mode this whole log panel exists to avoid.
    """
    return await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        env={**os.environ, "DOCKER_BUILDKIT": "1"},
    )


class ImageBuildService:
    def __init__(
        self,
        *,
        repo: RunnerImageRepository,
        docker_client,
        runner: "CodeRunner",
        allow_builds: bool = True,
        build_timeout_s: float = 600.0,
        default_image: str | None = None,
        file_store=None,
        docker_cli=_RESOLVE_CLI,
        spawn_process=None,
    ) -> None:
        self._repo = repo
        self._client = docker_client
        self._runner = runner
        self._allow_builds = allow_builds
        self._build_timeout_s = build_timeout_s
        self._default_image = default_image
        # Optional so a caller with no staging store (tests, a deployment that
        # never attaches files) still gets a working builder — it just builds
        # with a context of one Dockerfile, exactly as before.
        self._file_store = file_store
        # One build at a time: concurrent apt/pip runs make the log panel
        # unreadable and thrash the daemon for no throughput gain.
        self._build_lock = asyncio.Lock()
        # Builds this process is running, by image id. Absence is meaningful: a
        # row that says `building` with no entry here is an orphan from a
        # process that no longer exists.
        self._builds: dict[int, _BuildHandle] = {}
        # The docker binary, or None to build through docker-py instead. The CLI
        # is strongly preferred because it is the only way to reach BuildKit —
        # see `_build_with_cli`.
        self._docker_cli = (
            shutil.which("docker") if docker_cli is _RESOLVE_CLI else docker_cli
        )
        self._spawn_process = spawn_process or _spawn_docker

    @property
    def builds_allowed(self) -> bool:
        return self._allow_builds

    # -- build ------------------------------------------------------------

    async def build(self, image_id: int) -> RunnerImage:
        """Build, smoke-test and promote one image. Never raises on build failure.

        A failing build is a normal outcome the manager reads in the log panel,
        so it is recorded on the row rather than raised. Refusals (builds
        disabled, built-in image, another build in flight) *are* raised — they
        are caller errors, not build results.
        """
        image = await self._repo.get(image_id)
        if image is None:
            raise ValueError("Image not found.")
        if image.is_builtin:
            raise ValueError(
                "The built-in image is built outside MIRA and cannot be rebuilt here."
            )
        if not self._allow_builds:
            raise PermissionError(
                "In-app image builds are disabled on this deployment "
                "(MIRA_ALLOW_IMAGE_BUILDS)."
            )
        if self._build_lock.locked():
            raise RuntimeError("A build is already running. Wait for it to finish.")

        async with self._build_lock:
            return await self._run_build(image)

    async def _run_build(self, image: RunnerImage) -> RunnerImage:
        handle = _BuildHandle()
        self._builds[image.id] = handle
        try:
            return await self._run_build_inner(image, handle)
        finally:
            self._builds.pop(image.id, None)

    async def _run_build_inner(
        self, image: RunnerImage, handle: _BuildHandle
    ) -> RunnerImage:
        cancel = handle.cancelled
        staging = staging_tag_for_slug(image.slug)
        await self._repo.mark_building(image.id)

        async def _fail(status: str, message: str) -> RunnerImage:
            """Record a failure, unless a cancel already settled the outcome.

            ``cancel()`` writes the terminal state the moment it is called, so
            whatever the abandoned build reports on its way out — a torn stream,
            a discarded tag — must not overwrite the manager's reason with a
            derived one.
            """
            await self._discard(staging)
            if not cancel.is_set():
                await self._repo.mark_failed(
                    image.id, status=status, message=message
                )
            return await self._repo.get(image.id)

        staged = await self._staged_files(image.id)
        try:
            validate_dockerfile(
                image.dockerfile, staged_files=[name for name, _ in staged]
            )
        except ValueError as exc:
            await self._repo.mark_failed(
                image.id, status="build_failed", message=f"Invalid Dockerfile: {exc}"
            )
            return await self._repo.get(image.id)

        await self._repo.append_build_log(
            image.id, f"Building {image.tag} (staging as {staging})\n"
        )
        if staged:
            await self._repo.append_build_log(
                image.id,
                "Build context: " + ", ".join(name for name, _ in staged) + "\n",
            )

        try:
            built = await asyncio.wait_for(
                self._build_to_staging(image, staging, staged, handle),
                timeout=self._build_timeout_s,
            )
        except _BuildCancelled:
            return await _fail("build_failed", "")  # cancel() owns the message
        except asyncio.TimeoutError:
            # wait_for only abandons the coroutine; a `docker build` child would
            # keep going, holding the daemon for a build nobody is reading.
            handle.stop()
            return await _fail(
                "build_failed",
                f"Build exceeded the {int(self._build_timeout_s)}s time limit "
                "and was abandoned.",
            )
        except docker.errors.BuildError as exc:
            return await _fail("build_failed", f"Build failed: {exc}")
        except Exception as exc:  # daemon down, bad base image, transport error
            logger.error("image build failed for %s: %s", image.slug, exc)
            return await _fail("build_failed", f"Build failed: {exc}")

        # A cancel that lands while the daemon is finishing still counts: the
        # manager decided against this image, so the proven-but-unwanted staging
        # tag is dropped rather than promoted.
        if cancel.is_set():
            return await _fail("build_failed", "")

        mismatch = await self._architecture_mismatch(image, built)
        if mismatch is not None:
            return await _fail("build_failed", mismatch)

        failure = await self._smoke_test(image, staging)
        if failure is not None:
            return await _fail("smoke_failed", failure)
        if cancel.is_set():
            return await _fail("build_failed", "")

        await self._promote(image, staging, built)
        await self._repo.append_build_log(
            image.id, f"\nSmoke test passed. {image.tag} is ready.\n"
        )
        return await self._repo.get(image.id)

    def _build_platform(
        self, dockerfile: str = "", declared: str | None = None
    ) -> str | None:
        """Resolve the platform to build for, most specific source first.

        ``declared`` — the manager's own field — always wins. It is the one
        source that can express "this toolchain is amd64-only" on an arm host,
        which neither the Dockerfile nor MIRA's inference can be relied on to
        convey, and it is what the built image's architecture is checked against.

        Failing that, MIRA falls back to matching the deployment's default image.

        Without this, a host whose default platform differs from the base image
        the manager picked fails with an opaque "no match for platform in
        manifest" — which is exactly what happens on an arm64 machine running an
        amd64 ``mira-runner:1``, a natural base for a manager extending the
        default environment. Matching the default image also guarantees a
        manager's image runs under the same emulation (or lack of it) as
        everything else MIRA executes.

        It is a default for a Dockerfile that says nothing, never an override: a
        file carrying its own ``FROM --platform=`` is left alone, because
        imposing a second, disagreeing platform on the classic builder breaks
        cross-architecture staging outright (see
        ``dockerfile_declares_platform``).

        Best-effort: if the default image can't be inspected, let the daemon
        choose, which is the correct behaviour on a single-architecture host.
        """
        if declared and declared.strip():
            return declared.strip()
        if dockerfile and dockerfile_declares_platform(dockerfile):
            return None
        if not self._default_image:
            return None
        try:
            attrs = self._client.images.get(self._default_image).attrs
            os_name = attrs.get("Os")
            arch = attrs.get("Architecture")
        except Exception:
            return None
        if not os_name or not arch:
            return None
        variant = attrs.get("Variant")
        return f"{os_name}/{arch}/{variant}" if variant else f"{os_name}/{arch}"

    async def _staged_files(self, image_id: int) -> list[tuple[str, bytes]]:
        """The image's attached files, or nothing when staging is not wired up."""
        if self._file_store is None:
            return []
        return await self._file_store.staged_for_build(image_id)

    async def _architecture_mismatch(self, image: RunnerImage, built) -> str | None:
        """Reject an image whose architecture is not the one that was asked for.

        Only checked against an **explicitly declared** platform: that is a
        promise MIRA can hold the build to, whereas an inferred one is a guess
        and a Dockerfile's own ``--platform`` is already authoritative.

        Worth checking even though BuildKit gets this right, because the failure
        it catches is invisible until it reaches a student. The classic-builder
        fallback produced exactly that: a final stage taken from a locally cached
        arm64 image while its `COPY --from` binaries were amd64, so Python ran,
        the smoke test passed, and every bundled tool died on the first
        invocation.
        """
        if not image.platform:
            return None
        attrs = getattr(built, "attrs", {}) or {}
        os_name, arch = attrs.get("Os"), attrs.get("Architecture")
        if not os_name or not arch:
            return None  # nothing to compare against; not a reason to fail
        actual = f"{os_name}/{arch}"
        wanted = image.platform.strip()
        # A declared "linux/arm64/v8" is satisfied by "linux/arm64": the variant
        # is a refinement, and Docker reports it inconsistently.
        if actual == wanted or wanted.startswith(actual + "/"):
            return None
        return (
            f"This image declares platform {wanted}, but the build produced "
            f"{actual}. The base images are most likely resolving to the host's "
            "architecture — check that every FROM can be pulled for "
            f"{wanted}. Shipping it would give binaries that only fail when a "
            "student runs them."
        )

    async def _build_to_staging(
        self,
        image: RunnerImage,
        staging: str,
        staged: Sequence[tuple[str, bytes]] = (),
        handle: _BuildHandle | None = None,
    ):
        """Build the image, streaming the daemon's output onto the row."""
        handle = handle or _BuildHandle()
        platform = await asyncio.get_event_loop().run_in_executor(
            None, self._build_platform, image.dockerfile, image.platform
        )
        if platform:
            source = (
                "declared on this image"
                if image.platform
                else "matching this deployment's default runner image"
            )
            await self._repo.append_build_log(
                image.id, f"Platform: {platform} ({source})\n"
            )
        elif dockerfile_declares_platform(image.dockerfile):
            await self._repo.append_build_log(
                image.id,
                "Platform: left to the Dockerfile, which sets its own on FROM.\n",
            )

        if self._docker_cli:
            return await self._build_with_cli(
                image, staging, staged, platform, handle
            )
        await self._repo.append_build_log(
            image.id,
            "Note: no docker CLI on PATH, so this build uses the legacy builder "
            "through the API. Cross-architecture builds are unreliable there — "
            "install the docker CLI to build through BuildKit.\n",
        )
        return await self._build_with_sdk(image, staging, staged, platform, handle)

    async def _build_with_cli(
        self,
        image: RunnerImage,
        staging: str,
        staged: Sequence[tuple[str, bytes]],
        platform: str | None,
        handle: _BuildHandle,
    ):
        """Build through `docker build`, which is the only route to BuildKit.

        docker-py cannot drive BuildKit at all — it needs a session the library
        does not implement — and the classic builder it *can* drive mishandles
        per-stage platforms: it honours ``FROM --platform`` only when it has to
        pull, otherwise silently taking a locally cached image of the host's
        architecture. That produced images that built cleanly, passed the smoke
        test, and failed on the first tool a student invoked.

        The context still never touches the host filesystem: MIRA composes the
        tar and pipes it to ``docker build -``, so the build sees exactly the
        Dockerfile plus the manager's attachments and nothing else.
        """
        argv = [self._docker_cli, "build", "--progress=plain", "-t", staging]
        if platform:
            argv += ["--platform", platform]
        argv.append("-")  # read the build context from stdin

        proc = await self._spawn_process(*argv)
        handle.proc = proc
        if handle.cancelled.is_set():  # cancelled in the gap before we had a handle
            handle.stop()

        context = _dockerfile_context(image.dockerfile, staged).getvalue()

        async def _feed() -> None:
            try:
                proc.stdin.write(context)
                await proc.stdin.drain()
            except (BrokenPipeError, ConnectionResetError):
                pass  # the build died early; its own exit code is the real story
            finally:
                proc.stdin.close()

        feeder = asyncio.ensure_future(_feed())
        try:
            while True:
                chunk = await proc.stdout.read(8192)
                if not chunk:
                    break
                await self._repo.append_build_log(
                    image.id, chunk.decode("utf-8", "replace")
                )
        finally:
            await asyncio.gather(feeder, return_exceptions=True)

        code = await proc.wait()
        if handle.cancelled.is_set():
            raise _BuildCancelled()
        if code != 0:
            raise docker.errors.BuildError(
                f"docker build exited {code}", build_log=[]
            )
        return await asyncio.get_event_loop().run_in_executor(
            None, self._client.images.get, staging
        )

    async def _build_with_sdk(
        self,
        image: RunnerImage,
        staging: str,
        staged: Sequence[tuple[str, bytes]],
        platform: str | None,
        handle: _BuildHandle,
    ):
        """Legacy fallback: build in a worker thread, streaming the log to the row."""
        cancel = handle.cancelled
        loop = asyncio.get_event_loop()
        queue: asyncio.Queue = asyncio.Queue()

        def _sync():
            # The *low-level* API on purpose. docker-py's high-level
            # `images.build` tees the daemon's stream and drains it to completion
            # before it returns, so the "stream" it hands back is a replay of a
            # build that has already finished — the log panel stayed empty for the
            # whole build and then filled in one go. Worse, it raises on the first
            # error chunk with the output attached to the exception, so a *failed*
            # build lost every step that led to the failure. `api.build` is a lazy
            # generator straight off the HTTP response, so chunks reach the row as
            # the daemon emits them; the image-id extraction the helper did for us
            # is done below instead.
            renderer = _StreamRenderer()
            image_id: str | None = None
            error: str | None = None
            try:
                stream = self._client.api.build(
                    fileobj=_dockerfile_context(image.dockerfile, staged),
                    custom_context=True,
                    tag=staging,
                    rm=True,
                    forcerm=True,
                    platform=platform,
                    decode=True,
                    # Deliberately no pull=True. Forcing a registry pull of the
                    # base image breaks two real cases: a FROM that only exists
                    # locally (including mira-runner:1 itself, a natural base for
                    # a manager extending the default environment), and a host
                    # with no outbound registry access — both hang or fail rather
                    # than using the perfectly good local layer. Docker's default
                    # already pulls when the base is absent.
                )
                for chunk in stream:
                    # Checked per chunk, which is as often as this thread is
                    # awake: it is otherwise blocked reading the daemon's
                    # socket. That is why cancel() writes the row itself rather
                    # than waiting for the build to acknowledge it — a long RUN
                    # step can emit nothing for minutes.
                    if cancel is not None and cancel.is_set():
                        raise _BuildCancelled()
                    if isinstance(chunk, (bytes, str)):
                        try:
                            chunk = json.loads(chunk)
                        except (TypeError, ValueError):
                            chunk = {"stream": str(chunk)}
                    text = renderer.render(chunk)
                    if text:
                        loop.call_soon_threadsafe(queue.put_nowait, text)
                    if chunk.get("error"):
                        error = str(chunk["error"])
                    aux = chunk.get("aux")
                    if isinstance(aux, dict) and aux.get("ID"):
                        image_id = str(aux["ID"])
                    if "stream" in chunk:
                        found = _BUILT_IMAGE_ID.search(str(chunk["stream"]).strip())
                        if found:
                            image_id = found.group(1)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

            # Raised only after the stream is drained, so everything the daemon
            # said is already in the log by the time the failure is recorded.
            if error is not None:
                raise docker.errors.BuildError(error, build_log=[])
            if image_id is None:
                raise docker.errors.BuildError(
                    "the daemon finished without reporting an image id", build_log=[]
                )
            return self._client.images.get(image_id)

        task = loop.run_in_executor(None, _sync)

        while True:
            text = await queue.get()
            if text is None:
                break
            await self._repo.append_build_log(image.id, text)

        return await task

    async def _smoke_test(self, image: RunnerImage, staging: str) -> str | None:
        """Prove the staged image can actually run MIRA's harness.

        Returns a failure message, or ``None`` when the image is usable. Runs
        with the image's own memory limit so an under-provisioned scientific
        image fails here — with an explanation — rather than on a student's
        first run with an opaque OOM.
        """
        await self._repo.append_build_log(
            image.id, "\nRunning smoke test (python3, bash, declared packages)...\n"
        )
        mem = image.default_mem_limit_mb

        imports = "".join(
            f"import {pkg.replace('-', '_')}\n"
            for pkg in image.packages
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_-]*", pkg)
        )
        py_script = f"{imports}print('{SMOKE_MARKER_PY}')\n"

        result = await self._runner.run(
            py_script, "python", "", mem_limit_mb=mem, image=staging,
            collect_metrics=True,
        )
        await self._report_baseline_memory(image, result, mem)
        if SMOKE_MARKER_PY not in result.stdout:
            detail = (result.stderr or result.stdout).strip()
            if image.packages and "ModuleNotFoundError" in detail:
                return (
                    "Smoke test failed: a package listed on this image could not be "
                    f"imported. Either install it in the Dockerfile or remove it from "
                    f"the package list.\n{detail}"
                )
            if not detail:
                detail = (
                    "the script produced no output — the image may not have exited "
                    "cleanly, or may have run out of memory"
                )
            return (
                "Smoke test failed: the image could not run a Python script. It must "
                "provide python3 on PATH and enough memory for the packages it "
                f"declares (currently {mem or 64}MB).\n{detail}"
            )

        result = await self._runner.run(
            f"echo {SMOKE_MARKER_SH}\n", "bash", "", mem_limit_mb=mem, image=staging
        )
        if SMOKE_MARKER_SH not in result.stdout:
            detail = (result.stderr or result.stdout).strip()
            return (
                "Smoke test failed: the image could not run a Bash script. MIRA runs "
                "every sandbox through bash, so the image must provide it (slim and "
                f"alpine base images often do not).\n{detail}"
            )

        return await self._run_tool_checks(image, staging, mem)

    async def _run_tool_checks(
        self, image: RunnerImage, staging: str, mem: int | None
    ) -> str | None:
        """Run the manager's own proof that the image's CLI tools work.

        The declared packages are Python-only and verified by import, which says
        nothing about a command-line tool. The gap is not hypothetical: a binary
        built for the wrong architecture sits on PATH, executable, and fails the
        moment it is invoked — the image's Python still runs, so every other
        check passes and the breakage surfaces in a student's session.

        Managers supply whole commands rather than tool names because version
        flags are not uniform (``blastn -version``, ``samtools --version``, and
        plenty with neither), and a name alone could only prove the file exists
        — which is exactly what is already true in the failure above.
        """
        if not image.tool_checks:
            return None

        await self._repo.append_build_log(
            image.id,
            f"\nChecking {len(image.tool_checks)} tool(s) provided by this image...\n",
        )
        for command in image.tool_checks:
            result = await self._runner.run(
                f"{command}\n", "bash", "", mem_limit_mb=mem, image=staging
            )
            output = (result.stdout or result.stderr).strip().splitlines()
            first = output[0] if output else ""
            if result.exit_code != 0:
                detail = (result.stderr or result.stdout).strip()
                return (
                    f"Tool check failed: `{command}` exited {result.exit_code}. The "
                    "image does not provide a working version of this tool — a "
                    "common cause is a binary built for a different architecture, "
                    "which is present and executable but cannot run.\n"
                    f"{detail}"
                )
            await self._repo.append_build_log(
                image.id, f"  {command} -> {first}\n" if first else f"  {command} -> ok\n"
            )
        return None

    async def _report_baseline_memory(
        self, image: RunnerImage, result, mem: int | None
    ) -> None:
        """Log what the image costs before any exercise code runs.

        This is the half of the memory question the build *can* answer: importing
        the declared packages is a floor every run of this image pays. It cannot
        answer the other half — what a given exercise's data costs on top — which
        is why the exercise-level diagnostic measures the real solution too. A
        baseline that already crowds the limit is a warning, not a build failure:
        the image works, it just leaves student code no room.
        """
        peak = getattr(result, "peak_mem_mb", None)
        if peak is None:
            return
        limit = mem or DEFAULT_MEM_LIMIT_MB
        pct = round(peak / limit * 100)
        lines = [
            f"Baseline peak memory: {peak} MB of the {limit} MB limit ({pct}%) — "
            "importing the declared packages, before any exercise code runs.\n"
        ]
        if peak >= limit * RESOURCE_WARN_RATIO:
            lines.append(
                f"WARNING: that leaves under {100 - pct}% of the memory limit for "
                "student code. Raise this image's memory limit.\n"
            )
        await self._repo.append_build_log(image.id, "".join(lines))

    async def _promote(self, image: RunnerImage, staging: str, built) -> None:
        """Retag the proven staged image as the live one and drop the staging tag."""
        def _sync():
            built.tag(f"mira-runner-{image.slug}", tag="1", force=True)
            try:
                self._client.images.remove(staging, force=False)
            except docker.errors.ImageNotFound:
                pass

        await asyncio.get_event_loop().run_in_executor(None, _sync)

        digest = getattr(built, "id", None)
        size = (getattr(built, "attrs", {}) or {}).get("Size")
        await self._repo.mark_ready(image.id, digest=digest, size_bytes=size)

    async def _discard(self, staging: str) -> None:
        """Drop a staging tag after a failed build or smoke test."""
        def _sync():
            try:
                self._client.images.remove(staging, force=True)
            except Exception:
                pass  # never built, already gone, or in use — nothing to clean

        await asyncio.get_event_loop().run_in_executor(None, _sync)

    # -- lifecycle --------------------------------------------------------

    async def cancel(self, image_id: int) -> RunnerImage:
        """Release an image from ``building``, whether or not a build is running.

        Two situations reach here and both need the same escape. One is a live
        build the manager has decided against. The other is a row this process
        never owned — a build whose process died mid-flight — which is otherwise
        permanent: the log poll never terminates and ``build()`` refuses to
        start a replacement while the status says ``building``.

        The row is settled here rather than by the build itself, because a build
        blocked in a long ``RUN`` step cannot be relied on to notice promptly,
        and the manager is waiting on a stuck panel.
        """
        image = await self._repo.get(image_id)
        if image is None:
            raise ValueError("Image not found.")
        if image.status != "building":
            raise ValueError("This image is not building.")

        handle = self._builds.get(image_id)
        if handle is not None:
            handle.stop()
            message = (
                "Build cancelled. The previous image, if any, is untouched — "
                "start a new build when you are ready."
            )
        else:
            message = (
                "This build was no longer running: the server restarted while it "
                "was in flight, and a build does not survive its process. The "
                "image has been released — start a new build when you are ready."
            )
        await self._repo.mark_failed(
            image_id, status="build_failed", message=message
        )
        return await self._repo.get(image_id)

    async def delete(self, image_id: int) -> None:
        """Remove an image from the daemon, its files from disk, its row from the DB."""
        image = await self._repo.get(image_id)
        if image is None:
            return
        await self._repo.delete(image_id)  # raises for the built-in
        if self._file_store is not None:
            # After the row is gone, so a refused delete (the built-in) cannot
            # take a manager's attachments with it.
            await self._file_store.remove_image_dir(image_id)

        def _sync():
            for tag in (image.tag, staging_tag_for_slug(image.slug)):
                try:
                    self._client.images.remove(tag, force=True)
                except Exception:
                    pass

        await asyncio.get_event_loop().run_in_executor(None, _sync)

    async def reconcile(self) -> list[str]:
        """Align DB status with what the daemon actually holds, at startup.

        The DB can outlive the daemon's image store (a prune, a rebuilt daemon, a
        moved host). An image the daemon has lost is flagged ``missing`` so the
        manager sees it and can rebuild deliberately; one that has come back is
        restored to ``ready``.

        A row still marked ``building`` is failed outright. A build lives only in
        the process that spawned it — an in-memory task streaming from the
        daemon — so one still recorded as running at startup belonged to a
        process that is gone (a reload, a crash, a restart). Left alone it is
        permanent: the build-log poll never reports a terminal state, and
        ``build()`` refuses to start a replacement, so the image is stranded with
        no in-app way out.

        Deliberately never rebuilds. A 404 from the daemon more often means
        Docker is wedged than that the image is genuinely gone, and an automatic
        rebuild would silently discard a customised image.

        Returns the slugs newly flagged missing, for the startup log.
        """
        newly_missing: list[str] = []
        interrupted: list[str] = []

        def _present(tag: str) -> bool:
            try:
                self._client.images.get(tag)
                return True
            except Exception:
                return False

        loop = asyncio.get_event_loop()
        for image in await self._repo.list():
            if image.status == "building":
                await self._repo.mark_failed(
                    image.id,
                    status="build_failed",
                    message=(
                        "This build was interrupted before it finished: the server "
                        "restarted while it was running, and a build does not "
                        "survive its process. Nothing was changed — start a new "
                        "build when you are ready."
                    ),
                )
                interrupted.append(image.slug)
                continue
            if image.status not in ("ready", "missing"):
                continue
            present = await loop.run_in_executor(None, _present, image.tag)
            if present and image.status == "missing":
                await self._repo.mark_ready(
                    image.id, digest=image.image_digest, size_bytes=image.size_bytes
                )
            elif not present and image.status == "ready":
                await self._repo.mark_missing(image.id)
                newly_missing.append(image.slug)

        if interrupted:
            logger.warning(
                "runner image builds interrupted by a restart: %s — marked failed "
                "so they can be started again from the Runner Images page",
                ", ".join(interrupted),
            )
        if newly_missing:
            logger.warning(
                "runner images missing from the Docker daemon: %s — rebuild them from "
                "the Runner Images page (not rebuilt automatically)",
                ", ".join(newly_missing),
            )
        return newly_missing
