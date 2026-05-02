"""Docker-based code runner: one container per execution, no network, memory-capped.

Build the runner image before starting the backend:
    docker build -t mira-runner:1 backend/docker/mira-runner/

Strategy: inject the script into the container's overlay via put_archive before
starting it, then start/wait/logs/remove. The read-only rootfs flag is omitted
because the Docker daemon rejects put_archive for read-only containers at the
API level (daemon/archive.go). Isolation is enforced by network_disabled,
mem_limit, pids_limit, and running as nobody — the overlay layer is ephemeral
and discarded on container removal.
"""

from __future__ import annotations

import asyncio
import io
import logging
import tarfile
from concurrent.futures import ThreadPoolExecutor

import docker
import docker.errors

from .types import RunResult

logger = logging.getLogger(__name__)

_INTERPRETER = {"python": "python3", "bash": "bash"}
_SUFFIX = {"python": ".py", "bash": ".sh"}
_MIRA_LABEL = "mira-runner"
_TIMEOUT_S = 12

# Shared executor so we don't spawn unbounded threads under load.
_executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix="docker-runner")


class DockerCodeRunner:
    def __init__(self, image: str, docker_host: str | None = None) -> None:
        self._image = image
        self._client = (
            docker.DockerClient(base_url=docker_host) if docker_host else docker.from_env()
        )

    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        if language not in _INTERPRETER:
            return RunResult(stdout="", stderr=f"Unsupported language: {language}", exit_code=1)

        interpreter = _INTERPRETER[language]
        script_name = f"script{_SUFFIX[language]}"
        cmd = [interpreter, f"/tmp/{script_name}"] + (args.split() if args.strip() else [])

        try:
            loop = asyncio.get_event_loop()
            return await loop.run_in_executor(
                _executor, self._run_sync, script, script_name, cmd
            )
        except Exception as exc:
            logger.error("docker runner error: %s", exc)
            return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)

    def _run_sync(self, code: str, script_name: str, command: list[str]) -> RunResult:
        """Synchronous container run — called from the thread pool executor.

        Injects the script into the stopped container's overlay via put_archive,
        then starts the container and waits for it to exit.
        """
        container = None
        try:
            container = self._client.containers.create(
                self._image,
                command=command,
                network_disabled=True,
                mem_limit="64m",
                nano_cpus=500_000_000,  # 0.5 CPUs
                pids_limit=32,
                labels={_MIRA_LABEL: "1"},
                user="nobody",
                detach=True,
            )

            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w") as tar:
                data = code.encode()
                info = tarfile.TarInfo(name=script_name)
                info.size = len(data)
                info.mode = 0o755
                tar.addfile(info, io.BytesIO(data))
            buf.seek(0)
            container.put_archive("/tmp", buf)

            container.start()
            try:
                result = container.wait(timeout=_TIMEOUT_S)
            except Exception:
                container.kill()
                return RunResult(stdout="", stderr="Execution timed out.", exit_code=1)

            stdout = container.logs(stdout=True, stderr=False).decode(errors="replace")
            stderr = container.logs(stdout=False, stderr=True).decode(errors="replace")
            exit_code = result.get("StatusCode", 1)
            return RunResult(stdout=stdout, stderr=stderr, exit_code=exit_code)
        except Exception as exc:
            logger.error("docker runner error: %s", exc)
            return RunResult(stdout="", stderr=f"Runner error: {exc}", exit_code=1)
        finally:
            if container is not None:
                try:
                    container.remove(force=True)
                except docker.errors.NotFound:
                    pass
