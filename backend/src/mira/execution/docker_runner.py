"""Docker-based code runner: pre-warmed container pool, one container per execution.

Build the runner image before starting the backend:
    docker build -t mira-runner:1 backend/docker/mira-runner/

Strategy: maintain a pool of idle created-but-not-started containers. On each
run request, acquire one container from the pool, inject the script via
put_archive, start the container, collect output, then destroy it. A
replacement is created asynchronously to keep the pool full.

The read-only rootfs flag is omitted because the Docker daemon rejects
put_archive for read-only containers at the API level (daemon/archive.go).
Isolation is enforced by network_disabled, mem_limit, pids_limit, cap_drop=ALL,
no-new-privileges, and running as nobody.

Scripts are injected into /sandbox (root-owned, in the writable layer) rather
than /tmp: /tmp and /var/tmp carry size-limited tmpfs mounts to bound disk
writes, and a tmpfs mount obscures any files injected at the same path before
start. run.sh cd's into /sandbox/data (world-writable) before running the
before-script and the student script, so per-exercise data files are reachable
by bare name and the before-script seeds files into the same working directory
the student code reads from.
"""

from __future__ import annotations

import asyncio
import io
import logging
import shlex
import tarfile
import uuid
from concurrent.futures import ThreadPoolExecutor

import docker
import docker.errors

from ..tasks import spawn
from .types import (
    SETUP_FAILED_MARKER,
    RunResult,
    is_setup_failure,  # noqa: F401  re-exported for callers/tests
    strip_setup_marker,  # noqa: F401  re-exported for callers/tests
)

logger = logging.getLogger(__name__)

_INTERPRETER = {"python": "python3", "bash": "bash"}
_SUFFIX = {"python": ".py", "bash": ".sh"}
_MIRA_LABEL = "mira-runner"
_TIMEOUT_S = 12

# Orphan reaping keys off the mira-runner label, but that label alone cannot tell
# "left behind by a crashed previous process" from "in active use by another pool
# in *this* process". The test suite builds several apps per process, so reaping on
# the shared label destroys a live sibling's pool and its later stop() then 404s.
# Stamping each container with a per-process id keeps crash recovery (a dead
# process's id never matches) while leaving live siblings alone. Containers from
# older versions carry no owner label and so are still reaped.
_OWNER_LABEL = "mira-runner-owner"
_PROCESS_ID = uuid.uuid4().hex

# Shared executor so we don't spawn unbounded threads under load.
_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="docker-runner")


class DockerCodeRunner:
    def __init__(
        self,
        image: str,
        pool_size: int = 3,
        queue_max: int = 8,
        queue_timeout: float = 5.0,
        docker_host: str | None = None,
    ) -> None:
        self._image = image
        self._pool_size = pool_size
        self._queue_max = queue_max
        self._queue_timeout = queue_timeout
        self._client = (
            docker.DockerClient(base_url=docker_host) if docker_host else docker.from_env()
        )
        effective_host = docker_host or "default (system socket)"
        logger.info("docker runner connecting to: %s", effective_host)
        self._pool: asyncio.Queue = asyncio.Queue()
        self._waiters = 0
        self._waiters_lock = asyncio.Lock()
        self._started = False

    async def start(self) -> None:
        """Reap orphaned containers from prior crashes, then fill the idle pool."""
        await asyncio.get_event_loop().run_in_executor(None, self._reap_orphans)
        self._started = True
        await asyncio.gather(*[self._add_to_pool() for _ in range(self._pool_size)])
        logger.info("docker pool ready with %d containers", self._pool.qsize())

    async def stop(self) -> None:
        """Drain and remove all idle containers from the pool."""
        while not self._pool.empty():
            try:
                container = self._pool.get_nowait()
            except asyncio.QueueEmpty:
                break
            def _remove(c=container) -> None:
                # The container may already be gone (docker prune, a daemon
                # restart, an older-version reap). Shutdown must not fail on that.
                try:
                    c.remove(force=True)
                except docker.errors.NotFound:
                    pass

            await asyncio.get_event_loop().run_in_executor(None, _remove)
        logger.info("docker pool shut down")

    def _reap_orphans(self) -> None:
        """Remove containers with the mira-runner label left from previous crashes."""
        try:
            orphans = self._client.containers.list(
                all=True, filters={"label": f"{_MIRA_LABEL}=1"}
            )
            for c in orphans:
                if (c.labels or {}).get(_OWNER_LABEL) == _PROCESS_ID:
                    # Belongs to another pool alive in this process — not an orphan.
                    continue
                try:
                    c.remove(force=True)
                    logger.info("reaped orphan container %s", c.short_id)
                except Exception:
                    pass
        except Exception as exc:
            logger.warning("orphan reap failed: %s", exc)

    async def _create_idle_container(self, mem_limit: str = "64m"):
        """Create one idle (not yet started) container in the thread pool.

        ``mem_limit`` defaults to the global cap; an exercise with a per-exercise
        resource override creates a dedicated (non-pooled) container with a
        larger limit so data-heavy code does not OOM.
        """
        def _sync():
            return self._client.containers.create(
                self._image,
                command=["bash", "/sandbox/run.sh"],
                network_disabled=True,
                mem_limit=mem_limit,
                memswap_limit=mem_limit,
                nano_cpus=500_000_000,
                pids_limit=32,
                labels={_MIRA_LABEL: "1", _OWNER_LABEL: _PROCESS_ID},
                user="nobody",
                cap_drop=["ALL"],
                security_opt=["no-new-privileges"],
                # Bound disk: these are the only dirs writable by nobody.
                tmpfs={
                    "/tmp": "size=16m,mode=1777",
                    "/var/tmp": "size=16m,mode=1777",
                },
                detach=True,
            )
        return await asyncio.get_event_loop().run_in_executor(None, _sync)

    async def _add_to_pool(self) -> None:
        try:
            container = await self._create_idle_container()
            await self._pool.put(container)
        except Exception as exc:
            logger.error("failed to add container to pool: %s", exc)

    async def _acquire_container(self):
        """Return an idle container, respecting queue_max and queue_timeout."""
        async with self._waiters_lock:
            if self._waiters >= self._queue_max:
                raise RuntimeError("code runner busy — queue full")
            self._waiters += 1
        try:
            # Fast path: pool already has a container.
            try:
                return self._pool.get_nowait()
            except asyncio.QueueEmpty:
                pass

            if not self._started:
                # Degraded mode (e.g. tests that skip lifespan): create on-demand.
                return await self._create_idle_container()

            try:
                return await asyncio.wait_for(
                    self._pool.get(), timeout=self._queue_timeout
                )
            except asyncio.TimeoutError:
                raise RuntimeError("code runner busy — queue full")
        finally:
            async with self._waiters_lock:
                self._waiters -= 1

    async def run(
        self,
        script: str,
        language: str,
        args: str = "",
        before_script: str | None = None,
        data_files: list[tuple[str, str]] | None = None,
        mem_limit_mb: int | None = None,
        timeout_s: int | None = None,
    ) -> RunResult:
        if language not in _INTERPRETER:
            return RunResult(stdout="", stderr=f"Unsupported language: {language}", exit_code=1)

        try:
            cmd_args = shlex.split(args) if args.strip() else []
        except ValueError as exc:
            return RunResult(stdout="", stderr=f"Invalid arguments: {exc}", exit_code=1)

        # An exercise with a memory override gets a dedicated container at that
        # limit; pooled containers are fixed at the global cap at create time, so
        # they cannot serve a larger limit. Exercises with only data files keep
        # using the fast pool (overlay storage does not affect the mem limit).
        if mem_limit_mb is not None:
            try:
                container = await self._create_idle_container(mem_limit=f"{mem_limit_mb}m")
            except Exception as exc:
                logger.error("docker runner error creating override container: %s", exc)
                return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)
        else:
            try:
                container = await self._acquire_container()
            except RuntimeError as exc:
                return RunResult(stdout="", stderr=str(exc), exit_code=1)
            if self._started:
                spawn(self._add_to_pool())

        interpreter = _INTERPRETER[language]
        script_name = f"script{_SUFFIX[language]}"
        effective_timeout = timeout_s if timeout_s is not None else _TIMEOUT_S

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                _executor,
                self._run_in_container,
                container, script, script_name, interpreter, cmd_args,
                before_script, data_files, effective_timeout,
            )
        except Exception as exc:
            logger.error("docker runner error: %s", exc)
            return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)

    def _run_in_container(
        self,
        container,
        code: str,
        script_name: str,
        interpreter: str,
        args: list[str],
        before_script: str | None = None,
        data_files: list[tuple[str, str]] | None = None,
        timeout_s: int = _TIMEOUT_S,
    ) -> RunResult:
        """Inject script, start container, collect output. Always removes container."""
        try:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tar:
                dir_info = tarfile.TarInfo(name="sandbox")
                dir_info.type = tarfile.DIRTYPE
                dir_info.mode = 0o755
                tar.addfile(dir_info)

                # Per-exercise data files live in /sandbox/data, which is also the
                # student code's working directory (so open("foo.csv") just
                # works). The dir is world-writable so code can also write scratch
                # output beside the inputs; everything is discarded when the
                # container is removed after the run.
                data_dir_info = tarfile.TarInfo(name="sandbox/data")
                data_dir_info.type = tarfile.DIRTYPE
                data_dir_info.mode = 0o777
                tar.addfile(data_dir_info)
                for arcname, host_path in data_files or []:
                    file_info = tar.gettarinfo(
                        name=host_path, arcname=f"sandbox/data/{arcname}"
                    )
                    # World read/write: the student (running as nobody) gets a
                    # writable copy it may read, append to, or overwrite. All
                    # changes are discarded when the container is removed after
                    # the run, so the canonical file on disk is never affected.
                    file_info.mode = 0o666
                    file_info.uid = file_info.gid = 0
                    file_info.uname = file_info.gname = ""
                    with open(host_path, "rb") as fh:
                        tar.addfile(file_info, fh)

                script_data = code.encode()
                script_info = tarfile.TarInfo(name=f"sandbox/{script_name}")
                script_info.size = len(script_data)
                script_info.mode = 0o755
                tar.addfile(script_info, io.BytesIO(script_data))

                student_cmd = f"exec {interpreter} /sandbox/{script_name}"
                if args:
                    student_cmd += " " + " ".join(shlex.quote(a) for a in args)

                # Both before.sh and the student script run with /sandbox/data as
                # the working directory: data files land there (so open("foo.csv")
                # works) and the before-script seeds files the student then reads
                # from the same cwd.
                cd_data = "cd /sandbox/data\n"

                if before_script is not None:
                    before_data = before_script.encode()
                    before_info = tarfile.TarInfo(name="sandbox/before.sh")
                    before_info.size = len(before_data)
                    before_info.mode = 0o755
                    tar.addfile(before_info, io.BytesIO(before_data))
                    # Setup runs first (always bash, so bashisms like brace
                    # expansion and arrays are available for contriving data).
                    # Its stdout is discarded so it never leaks into the
                    # student's visible output; its stderr is captured and
                    # surfaced only on failure (for server-side logging). On
                    # nonzero exit, emit a marker so callers distinguish "setup
                    # failed" from "student code failed" and never run the
                    # student script.
                    #
                    # Setup is *sourced inside a child `bash -c`*, not into
                    # run.sh itself. That gives two properties at once:
                    #   1. A stray `exit` in the setup script terminates only the
                    #      child, so it can never silently skip the student script
                    #      (which would surface as a bogus empty success).
                    #   2. On success the child dumps its exported environment
                    #      (`export -p`) to a file that run.sh re-imports before
                    #      exec'ing the student, so vars the setup script exports
                    #      propagate into the student process (and, across exec,
                    #      into a Python student's os.environ). `&&` means an
                    #      early `exit 0` skips the dump but still lets the
                    #      student run — the safe degradation. run.sh must run
                    #      under bash too: bash's `export -p` emits `declare -x`
                    #      lines that only bash can re-source.
                    run_sh = (
                        "#!/bin/bash\n"
                        f"{cd_data}"
                        "bash -c '. /sandbox/before.sh && export -p > /tmp/.mira_env'"
                        " >/dev/null 2>/tmp/.mira_setup_err\n"
                        "__mira_setup_status=$?\n"
                        'if [ "$__mira_setup_status" -ne 0 ]; then\n'
                        "  cat /tmp/.mira_setup_err 1>&2\n"
                        f"  echo {SETUP_FAILED_MARKER} 1>&2\n"
                        '  exit "$__mira_setup_status"\n'
                        "fi\n"
                        "[ -f /tmp/.mira_env ] && . /tmp/.mira_env\n"
                        f"{student_cmd}\n"
                    )
                else:
                    run_sh = f"#!/bin/bash\n{cd_data}{student_cmd}\n"
                run_sh_data = run_sh.encode()
                run_sh_info = tarfile.TarInfo(name="sandbox/run.sh")
                run_sh_info.size = len(run_sh_data)
                run_sh_info.mode = 0o755
                tar.addfile(run_sh_info, io.BytesIO(run_sh_data))

            buf.seek(0)
            container.put_archive("/", buf)
            container.start()

            try:
                result = container.wait(timeout=timeout_s)
            except Exception:
                try:
                    container.kill()
                except Exception:
                    pass  # container may have exited between wait-timeout and kill
                return RunResult(stdout="", stderr="Execution timed out.", exit_code=1)

            stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")
            stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")
            exit_code = result.get("StatusCode", 1)
            return RunResult(stdout=stdout, stderr=stderr, exit_code=exit_code)
        except Exception as exc:
            logger.error("docker runner error: %s", exc)
            return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)
        finally:
            try:
                container.remove(force=True)
            except docker.errors.NotFound:
                pass
