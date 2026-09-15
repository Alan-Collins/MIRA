"""Derive the file listing a student will find in the sandbox working directory.

An exercise's working directory (``/sandbox/data``) is assembled from two
sources: the manager's uploaded data files, which are mounted verbatim, and
whatever the optional ``before_script`` creates there. The uploaded half is
already known from the database; the generated half is only knowable by running
the setup script, so this module runs a tiny probe script in the same sandbox and
reads back the directory contents.

This is an **authoring-time** operation (a container run), not something to do on
a student's chat turn: callers persist the result and read it from storage
thereafter (see ``exercise/sandbox_files_service.py``).
"""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass

from ..exercise.file_service import build_run_kwargs
from .types import is_setup_failure

logger = logging.getLogger(__name__)

# Delimits the probe's JSON payload so a chatty before_script can print freely
# without corrupting the listing.
LISTING_MARKER = "<<<MIRA_SANDBOX_FILES>>>"

# Guardrails on a pathological setup script (one that seeds thousands of files):
# the listing is a student-facing orientation aid, not a full manifest.
#
# The depth has to comfortably exceed the deepest tree an exercise would seed:
# stopping short leaves a directory listed with nothing under it, which reads as
# "this folder is empty" and contradicts the panel telling students they can open
# the files by name. The student panel renders these paths as a collapsible tree,
# so depth costs nothing but bytes.
MAX_ENTRIES = 200
MAX_DEPTH = 8

# Runs as the student's script would, with the same cwd and mounted files.
LISTING_SCRIPT = f'''
import json, os

MARKER = "{LISTING_MARKER}"
MAX_ENTRIES = {MAX_ENTRIES}
MAX_DEPTH = {MAX_DEPTH}

entries = []


def walk(rel, depth):
    try:
        found = sorted(os.scandir(rel or "."), key=lambda e: e.name)
    except OSError:
        return
    for entry in found:
        if len(entries) >= MAX_ENTRIES:
            return
        if entry.name.startswith("."):
            continue
        path = rel + "/" + entry.name if rel else entry.name
        try:
            is_dir = entry.is_dir()
            size = 0 if is_dir else entry.stat().st_size
        except OSError:
            continue
        entries.append({{"name": path, "size_bytes": size, "is_dir": is_dir}})
        if is_dir and depth + 1 < MAX_DEPTH:
            walk(path, depth + 1)


walk("", 0)
print(MARKER)
print(json.dumps(entries[:MAX_ENTRIES]))
'''

# A single container run plus the exercise's own setup script; generous enough
# for a setup script that builds fixtures, short enough not to wedge a save.
LISTING_TIMEOUT_S = 30.0


@dataclass(frozen=True)
class SandboxFile:
    name: str
    size_bytes: int
    is_dir: bool = False

    def to_dict(self) -> dict:
        return {"name": self.name, "size_bytes": self.size_bytes, "is_dir": self.is_dir}

    @classmethod
    def from_dict(cls, raw: dict) -> "SandboxFile | None":
        name = str(raw.get("name") or "").strip()
        if not name:
            return None
        try:
            size = int(raw.get("size_bytes") or 0)
        except (TypeError, ValueError):
            size = 0
        return cls(name=name, size_bytes=size, is_dir=bool(raw.get("is_dir")))


def sort_files(files: list[SandboxFile]) -> list[SandboxFile]:
    """Directories first, then files, each alphabetically — a familiar ``ls`` order."""
    return sorted(files, key=lambda f: (not f.is_dir, f.name))


def parse_listing_output(stdout: str) -> list[SandboxFile] | None:
    """Extract the probe's JSON payload from raw stdout.

    Returns ``None`` when the marker is missing or the payload is unusable, so
    callers can distinguish "the listing is unknown" from "the directory is
    empty" — the two mean very different things to an author.
    """
    marker_at = stdout.rfind(LISTING_MARKER)
    if marker_at == -1:
        return None
    payload = stdout[marker_at + len(LISTING_MARKER):].strip()
    if not payload:
        return None
    try:
        raw = json.loads(payload.splitlines()[0])
    except (json.JSONDecodeError, IndexError):
        return None
    if not isinstance(raw, list):
        return None
    files = [
        SandboxFile.from_dict(item) for item in raw if isinstance(item, dict)
    ]
    return sort_files([f for f in files if f is not None])


async def compute_sandbox_listing(
    *,
    runner,
    exercise,
    file_store,
    image_repo=None,
    before_script: str | None = None,
    timeout_s: float = LISTING_TIMEOUT_S,
) -> list[SandboxFile] | None:
    """Run the probe in the exercise's sandbox and return its working directory.

    ``before_script`` overrides the exercise's stored script (the exercise editor
    passes its unsaved text). Returns ``None`` whenever the listing could not be
    established — no runner, a failing setup script, a runner error, or output the
    probe could not be read from — never a misleading empty list.
    """
    if runner is None:
        return None
    run_kwargs = await build_run_kwargs(exercise, file_store, image_repo)
    if before_script is not None:
        if before_script.strip():
            run_kwargs["before_script"] = before_script
        else:
            run_kwargs.pop("before_script", None)
    try:
        result = await asyncio.wait_for(
            runner.run(LISTING_SCRIPT, "python", "", **run_kwargs), timeout=timeout_s
        )
        if is_setup_failure(result):
            return None
        return parse_listing_output(result.stdout)
    except Exception as exc:  # includes TimeoutError; any runner fault is non-fatal
        logger.warning(
            "sandbox listing probe failed for exercise %s: %s",
            getattr(exercise, "id", "?"),
            exc,
        )
        return None
