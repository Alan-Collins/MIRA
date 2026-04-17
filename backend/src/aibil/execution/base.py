"""CodeRunner protocol — lets us swap in a Docker runner later."""

from __future__ import annotations

from typing import Protocol

from .types import RunResult


class CodeRunner(Protocol):
    async def run(self, script: str, language: str, args: str = "") -> RunResult: ...
