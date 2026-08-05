"""CodeRunner protocol — lets us swap in a Docker runner later."""

from __future__ import annotations

from typing import Protocol

from .types import RunResult


class CodeRunner(Protocol):
    async def run(
        self,
        script: str,
        language: str,
        args: str = "",
        before_script: str | None = None,
        data_files: list[tuple[str, str]] | None = None,
        mem_limit_mb: int | None = None,
        timeout_s: int | None = None,
        collect_metrics: bool = False,
    ) -> RunResult: ...
