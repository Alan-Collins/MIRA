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
start. WORKDIR is /tmp, so student scratch writes land on the capped tmpfs.
"""

from __future__ import annotations

import asyncio
import io
import logging
import shlex
import tarfile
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
            await asyncio.get_event_loop().run_in_executor(
                None, lambda c=container: c.remove(force=True)
            )
        logger.info("docker pool shut down")

    def _reap_orphans(self) -> None:
        """Remove containers with the mira-runner label left from previous crashes."""
        try:
            orphans = self._client.containers.list(
                all=True, filters={"label": f"{_MIRA_LABEL}=1"}
            )
            for c in orphans:
                try:
                    c.remove(force=True)
                    logger.info("reaped orphan container %s", c.short_id)
                except Exception:
                    pass
        except Exception as exc:
            logger.warning("orphan reap failed: %s", exc)

    async def _create_idle_container(self):
        """Create one idle (not yet started) container in the thread pool."""
        def _sync():
            return self._client.containers.create(
                self._image,
                command=["sh", "/sandbox/run.sh"],
                network_disabled=True,
                mem_limit="64m",
                memswap_limit="64m",
                nano_cpus=500_000_000,
                pids_limit=32,
                labels={_MIRA_LABEL: "1"},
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
    ) -> RunResult:
        if language not in _INTERPRETER:
            return RunResult(stdout="", stderr=f"Unsupported language: {language}", exit_code=1)

        try:
            cmd_args = shlex.split(args) if args.strip() else []
        except ValueError as exc:
            return RunResult(stdout="", stderr=f"Invalid arguments: {exc}", exit_code=1)

        try:
            container = await self._acquire_container()
        except RuntimeError as exc:
            return RunResult(stdout="", stderr=str(exc), exit_code=1)

        if self._started:
            spawn(self._add_to_pool())

        interpreter = _INTERPRETER[language]
        script_name = f"script{_SUFFIX[language]}"

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                _executor,
                self._run_in_container,
                container, script, script_name, interpreter, cmd_args, before_script,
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
    ) -> RunResult:
        """Inject script, start container, collect output. Always removes container."""
        try:
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tar:
                dir_info = tarfile.TarInfo(name="sandbox")
                dir_info.type = tarfile.DIRTYPE
                dir_info.mode = 0o755
                tar.addfile(dir_info)

                script_data = code.encode()
                script_info = tarfile.TarInfo(name=f"sandbox/{script_name}")
                script_info.size = len(script_data)
                script_info.mode = 0o755
                tar.addfile(script_info, io.BytesIO(script_data))

                student_cmd = f"exec {interpreter} /sandbox/{script_name}"
                if args:
                    student_cmd += " " + " ".join(shlex.quote(a) for a in args)

                if before_script is not None:
                    before_data = before_script.encode()
                    before_info = tarfile.TarInfo(name="sandbox/before.sh")
                    before_info.size = len(before_data)
                    before_info.mode = 0o755
                    tar.addfile(before_info, io.BytesIO(before_data))
                    # Setup runs first (always sh). Its stdout is discarded so
                    # it never leaks into the student's visible output; its
                    # stderr is captured and surfaced only on failure (for
                    # server-side logging). On nonzero exit, emit a marker so
                    # callers distinguish "setup failed" from "student code
                    # failed" and never run the student script.
                    run_sh = (
                        "#!/bin/sh\n"
                        "sh /sandbox/before.sh >/dev/null 2>/tmp/.mira_setup_err\n"
                        "__mira_setup_status=$?\n"
                        'if [ "$__mira_setup_status" -ne 0 ]; then\n'
                        "  cat /tmp/.mira_setup_err 1>&2\n"
                        f"  echo {SETUP_FAILED_MARKER} 1>&2\n"
                        '  exit "$__mira_setup_status"\n'
                        "fi\n"
                        f"{student_cmd}\n"
                    )
                else:
                    run_sh = f"#!/bin/sh\n{student_cmd}\n"
                run_sh_data = run_sh.encode()
                run_sh_info = tarfile.TarInfo(name="sandbox/run.sh")
                run_sh_info.size = len(run_sh_data)
                run_sh_info.mode = 0o755
                tar.addfile(run_sh_info, io.BytesIO(run_sh_data))

            buf.seek(0)
            container.put_archive("/", buf)
            container.start()

            try:
                result = container.wait(timeout=_TIMEOUT_S)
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
