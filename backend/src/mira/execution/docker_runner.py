"""Docker-based code runner: one throwaway container per execution.

Build the default runner image before starting the backend:
    docker build -t mira-runner:1 backend/docker/mira-runner/

Strategy: for each run, create a container from the requested image, inject the
script via put_archive, start it, collect output, then destroy it. Concurrency
is bounded by a semaphore (``max_concurrent``); a caller that cannot get a slot
within ``queue_timeout`` is told the runner is busy.

There is deliberately **no pre-warmed container pool**. An earlier version kept
three created-but-not-started containers ready. Measured against a real daemon,
``containers.create`` costs ~20ms of a ~236ms end-to-end run — and it is flat
across image size (19.5ms for a 371MB image, 20.8ms for a 10.7GB one) because
the expensive half is ``start`` plus interpreter boot, which a pool of *created*
containers never avoided. Removing it costs ~8% of a code run (invisible beside
the multi-second LLM turn the student is really waiting on) and buys the ability
to run every exercise in its own manager-supplied image without maintaining a
pool per image, or leaving a freshly built image cold.

Which image a run uses is chosen per call (``run(..., image=...)``), resolved
from the exercise's ``runner_image_id`` upstream. ``entrypoint=[]`` is passed on
every create: ``command=`` overrides an image's CMD but is appended as arguments
to its ENTRYPOINT, so a manager's Dockerfile declaring one would otherwise
silently swallow the student's script.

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
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import docker
import docker.errors

from .types import (
    DEFAULT_MEM_LIMIT_MB,
    DEFAULT_TIMEOUT_S,
    METRICS_MARKER,
    SANDBOX_BIN_DIR,
    SETUP_FAILED_MARKER,
    RunResult,
    extract_metrics,
    is_setup_failure,  # noqa: F401  re-exported for callers/tests
    strip_setup_marker,  # noqa: F401  re-exported for callers/tests
)

logger = logging.getLogger(__name__)

_INTERPRETER = {"python": "python3", "bash": "bash"}
_SUFFIX = {"python": ".py", "bash": ".sh"}
_MIRA_LABEL = "mira-runner"
_TIMEOUT_S = DEFAULT_TIMEOUT_S

# Read the container's own peak memory from its cgroup once the script has
# finished. cgroup v2 exposes memory.peak (Linux 5.19+); the v1 path is the
# fallback. Both are world-readable, so this works as nobody. When neither
# exists the marker is omitted and the peak is simply reported as unknown —
# a metrics read must never be able to fail a run.
_PEAK_READ = (
    "__mira_peak=$(cat /sys/fs/cgroup/memory.peak 2>/dev/null "
    "|| cat /sys/fs/cgroup/memory/memory.max_usage_in_bytes 2>/dev/null)\n"
    '[ -n "$__mira_peak" ] && echo "' + METRICS_MARKER + '${__mira_peak}" 1>&2\n'
)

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
        max_concurrent: int = 8,
        queue_timeout: float = 5.0,
        latency_recorder=None,
        docker_host: str | None = None,
    ) -> None:
        self._image = image
        self._max_concurrent = max_concurrent
        self._queue_timeout = queue_timeout
        self._latency = latency_recorder
        self._client = (
            docker.DockerClient(base_url=docker_host) if docker_host else docker.from_env()
        )
        effective_host = docker_host or "default (system socket)"
        logger.info("docker runner connecting to: %s", effective_host)
        # The single concurrency bound: how many containers may execute at once.
        # Previously this was implied by a pool size plus a waiter count, which
        # bounded *waiters* rather than running containers.
        self._slots = asyncio.Semaphore(max_concurrent)
        self._started = False

    async def start(self) -> None:
        """Reap containers left behind by a previous crashed process."""
        await asyncio.get_event_loop().run_in_executor(None, self._reap_orphans)
        self._started = True
        logger.info("docker runner ready (max %d concurrent)", self._max_concurrent)

    async def stop(self) -> None:
        """Remove any container this runner still has in flight.

        With no idle pool there is usually nothing to do — every container is
        removed in the ``finally`` of its own run. This covers a shutdown that
        interrupts a run mid-flight, which would otherwise leak a container that
        the next process's orphan reap has to clean up.
        """
        await asyncio.get_event_loop().run_in_executor(None, self._reap_own)
        logger.info("docker runner shut down")

    def _reap_own(self) -> None:
        """Remove containers stamped with *this* process's owner label."""
        try:
            mine = self._client.containers.list(
                all=True, filters={"label": f"{_OWNER_LABEL}={_PROCESS_ID}"}
            )
        except Exception as exc:
            logger.warning("shutdown container sweep failed: %s", exc)
            return
        for c in mine:
            try:
                c.remove(force=True)
            except docker.errors.NotFound:
                pass
            except Exception as exc:
                logger.warning("failed to remove container %s: %s", c.short_id, exc)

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

    async def _create_idle_container(self, mem_limit: str = "64m", image: str | None = None):
        """Create one idle (not yet started) container in the thread pool.

        ``image`` defaults to the deployment's default runner image; an exercise
        selecting a manager-supplied image passes its tag. ``mem_limit`` defaults
        to the global cap; an image or exercise needing more (any scientific
        Python stack does — numpy alone is ~40-60MB RSS) raises it.
        """
        target_image = image or self._image

        def _sync():
            return self._client.containers.create(
                target_image,
                command=["bash", "/sandbox/run.sh"],
                # An image is free to declare ENTRYPOINT; `command` would then be
                # passed to it as arguments instead of being executed, silently
                # breaking every run. Clearing it makes the runner independent of
                # whatever a manager's Dockerfile declares.
                entrypoint=[],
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

    async def _acquire_slot(self) -> bool:
        """Take a concurrency slot, or report the runner busy after the timeout."""
        try:
            await asyncio.wait_for(self._slots.acquire(), timeout=self._queue_timeout)
            return True
        except asyncio.TimeoutError:
            return False

    async def run(
        self,
        script: str,
        language: str,
        args: str = "",
        before_script: str | None = None,
        data_files: list[tuple[str, str]] | None = None,
        mem_limit_mb: int | None = None,
        timeout_s: int | None = None,
        image: str | None = None,
        collect_metrics: bool = False,
    ) -> RunResult:
        if language not in _INTERPRETER:
            return RunResult(stdout="", stderr=f"Unsupported language: {language}", exit_code=1)

        try:
            cmd_args = shlex.split(args) if args.strip() else []
        except ValueError as exc:
            return RunResult(stdout="", stderr=f"Invalid arguments: {exc}", exit_code=1)

        # Bound concurrency *before* creating anything: a rejected run must not
        # leave a container behind, and the daemon should never be asked to hold
        # more than max_concurrent at once.
        #
        # Everything timed from here is measured in Python around calls that
        # happen anyway, so it costs nothing and is recorded on *every* run,
        # student runs included — queue wait is the first thing to move when the
        # host is saturated, and it is the whole point of the report.
        started_at = time.monotonic()
        if not await self._acquire_slot():
            await self._record_event("runner_busy")
            await self._record_ms("run_queue_wait", started_at)
            return RunResult(
                stdout="", stderr="code runner busy — queue full", exit_code=1
            )
        acquired_at = time.monotonic()
        await self._record_ms("run_queue_wait", started_at, acquired_at)

        try:
            mem_limit = (
                f"{mem_limit_mb}m" if mem_limit_mb is not None
                else f"{DEFAULT_MEM_LIMIT_MB}m"
            )
            try:
                container = await self._create_idle_container(
                    mem_limit=mem_limit, image=image or None
                )
            except Exception as exc:
                logger.error("docker runner error creating container: %s", exc)
                return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)

            interpreter = _INTERPRETER[language]
            script_name = f"script{_SUFFIX[language]}"
            effective_timeout = timeout_s if timeout_s is not None else _TIMEOUT_S

            try:
                loop = asyncio.get_event_loop()
                result = await loop.run_in_executor(
                    _executor,
                    self._run_in_container,
                    container, script, script_name, interpreter, cmd_args,
                    before_script, data_files, effective_timeout, collect_metrics,
                )
            except Exception as exc:
                logger.error("docker runner error: %s", exc)
                return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)
            await self._record_run_timings(result, acquired_at, started_at)
            return result
        finally:
            self._slots.release()

    async def _record_ms(
        self, metric: str, start: float, end: float | None = None
    ) -> None:
        if self._latency is None:
            return
        finish = time.monotonic() if end is None else end
        await self._latency.record(metric, (finish - start) * 1000)

    async def _record_event(self, metric: str) -> None:
        if self._latency is None:
            return
        await self._latency.record_event(metric)

    async def _record_run_timings(
        self, result: RunResult, acquired_at: float, started_at: float
    ) -> None:
        """Split a finished run into the parts a manager can act on.

        ``run_exec`` is the container's own start-to-exit window. Everything else
        between taking the slot and having output — create, upload, log read,
        teardown — is daemon overhead, and it is that figure, not the student's
        script, which climbs when the host runs short of CPU or memory.
        """
        if self._latency is None:
            return
        finished = time.monotonic()
        await self._latency.record("run_total", (finished - started_at) * 1000)
        if result.exec_ms is not None:
            await self._latency.record("run_exec", result.exec_ms)
            overhead = (finished - acquired_at) * 1000 - result.exec_ms
            await self._latency.record("run_container", max(0.0, overhead))
        if result.oom_killed or result.exit_code == 137:
            await self._latency.record_event("run_oom")
        if result.stderr.strip() == "Execution timed out.":
            await self._latency.record_event("run_timeout")

    @staticmethod
    def _read_oom_flag(container) -> bool:
        """Ask the daemon whether the memory cap killed anything in this run.

        Best-effort: the container is about to be removed, so a lost race here
        must degrade to "not OOM" rather than fail the run.
        """
        try:
            container.reload()
            return bool(container.attrs.get("State", {}).get("OOMKilled"))
        except Exception:
            return False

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
        collect_metrics: bool = False,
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

                # /sandbox/bin is the one place a before-script can install
                # something *executable*. The container runs as nobody with no
                # capabilities, so every root-owned dir (/usr/local/bin included)
                # is read-only to it, and the two tmpfs mounts Docker gives us
                # are mounted noexec — a shim written there fails with a bare
                # "Permission denied" at the moment a student invokes it. This
                # dir sits on the container's own writable layer, so it is both
                # writable and exec-capable, and it is outside the working
                # directory, so nothing installed here shows up in the student's
                # file listing. Used by ai_assisted_dev to install the persona's
                # compiled tool; harmless and empty everywhere else.
                bin_dir_info = tarfile.TarInfo(name=SANDBOX_BIN_DIR.lstrip("/"))
                bin_dir_info.type = tarfile.DIRTYPE
                bin_dir_info.mode = 0o777
                tar.addfile(bin_dir_info)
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

                # Normally the student command replaces run.sh outright (exec),
                # which is one process cheaper and keeps signals simple. When
                # metrics are asked for, run.sh has to survive the command: the
                # cgroup's peak is only final once the script has exited, and
                # only run.sh is left to read it. The exit status is captured
                # and re-raised so instrumenting a run cannot change its verdict.
                run_word = "" if collect_metrics else "exec "
                student_cmd = f"{run_word}{interpreter} /sandbox/{script_name}"
                if args:
                    student_cmd += " " + " ".join(shlex.quote(a) for a in args)
                if collect_metrics:
                    student_cmd += (
                        "\n__mira_status=$?\n" + _PEAK_READ + 'exit "$__mira_status"'
                    )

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
            # Time from start to exit — the same window the timeout applies to,
            # so a reported runtime is directly comparable to the limit.
            started_at = time.monotonic()
            container.start()

            try:
                result = container.wait(timeout=timeout_s)
            except Exception:
                try:
                    container.kill()
                except Exception:
                    pass  # container may have exited between wait-timeout and kill
                # The run that most needs its runtime reported is the one that
                # hit the limit: report the limit itself, which is how long it
                # was allowed to run before being killed.
                return RunResult(
                    stdout="",
                    stderr="Execution timed out.",
                    exit_code=1,
                    duration_ms=timeout_s * 1000 if collect_metrics else None,
                    exec_ms=timeout_s * 1000,
                )

            duration_ms = int((time.monotonic() - started_at) * 1000)
            exit_code = result.get("StatusCode", 1)
            oom_killed = self._read_oom_flag(container) if collect_metrics else False
            # Logs are fetched defensively: a container the daemon has already
            # started tearing down (which is what an OOM kill can look like)
            # answers /logs with a 409, and losing the exit code to that would
            # turn "out of memory" into an unexplained "Runner error".
            try:
                stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")
                stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")
            except Exception as exc:
                logger.warning("could not read container logs: %s", exc)
                stdout, stderr = "", ""
            # Always strip: a marker must never reach a caller's output, even
            # if one is somehow present on a run that didn't ask for metrics.
            stderr, peak_bytes = extract_metrics(stderr)
            return RunResult(
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                duration_ms=duration_ms if collect_metrics else None,
                exec_ms=duration_ms,
                peak_mem_mb=(
                    round(peak_bytes / (1024 * 1024), 1) if peak_bytes is not None else None
                ),
                oom_killed=oom_killed,
            )
        except Exception as exc:
            logger.error("docker runner error: %s", exc)
            return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)
        finally:
            try:
                container.remove(force=True)
            except docker.errors.NotFound:
                pass
