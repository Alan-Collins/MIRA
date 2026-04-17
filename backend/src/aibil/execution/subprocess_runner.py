"""Host subprocess runner. Uses TemporaryDirectory and separates stdout/stderr."""

from __future__ import annotations

import asyncio
import logging
import shlex
import tempfile
from pathlib import Path

from .types import RunResult

logger = logging.getLogger(__name__)

_SUFFIX = {"python": ".py", "bash": ".sh"}
_INTERPRETER = {"python": "python3", "bash": "bash"}


class SubprocessRunner:
    """Runs code on the host. Security-sensitive — to be swapped for a Docker runner later."""

    def __init__(self, timeout_s: float = 10.0) -> None:
        self._timeout_s = timeout_s

    async def run(self, script: str, language: str, args: str = "") -> RunResult:
        if language not in _SUFFIX:
            raise ValueError(f"unsupported language: {language!r}")

        with tempfile.TemporaryDirectory(prefix="aibil-") as tmp:
            script_path = Path(tmp) / f"question{_SUFFIX[language]}"
            script_path.write_text(script, encoding="utf-8")
            argv = [_INTERPRETER[language], str(script_path), *shlex.split(args)]
            logger.info("running %s", argv)

            proc = await asyncio.create_subprocess_exec(
                *argv,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=tmp,
            )
            try:
                stdout_b, stderr_b = await asyncio.wait_for(
                    proc.communicate(), timeout=self._timeout_s
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
                return RunResult(
                    stdout="",
                    stderr=f"aibil: timed out after {self._timeout_s}s",
                    exit_code=-1,
                )

            return RunResult(
                stdout=stdout_b.decode("utf-8", errors="replace"),
                stderr=stderr_b.decode("utf-8", errors="replace"),
                exit_code=proc.returncode if proc.returncode is not None else -1,
            )
