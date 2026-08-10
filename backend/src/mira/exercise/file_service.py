"""On-disk store for per-exercise data files.

Bytes live under ``<base_dir>/<exercise_id>/<filename>``; metadata (size, hash)
lives in the ``exercise_files`` table via :class:`ExerciseFileRepository`. A copy
of each file is injected into the sandbox container's ``/sandbox/data`` on every
run for that exercise (see ``execution/docker_runner.py``).
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

from ..storage.exercise_file_repository import ExerciseFile, ExerciseFileRepository


class InvalidFilename(ValueError):
    """Raised when an uploaded filename is empty or contains path components."""


def sanitize_filename(raw: str) -> str:
    """Return a safe bare filename, rejecting traversal and path separators."""
    name = (raw or "").strip()
    if not name or name in (".", ".."):
        raise InvalidFilename("Filename is empty or invalid.")
    if "/" in name or "\\" in name or "\x00" in name:
        raise InvalidFilename("Filename must not contain path separators.")
    # Defense in depth: basename should equal the input after the checks above.
    if os.path.basename(name) != name:
        raise InvalidFilename("Filename must not contain path components.")
    return name


class ExerciseFileStore:
    def __init__(self, repo: ExerciseFileRepository, base_dir: str | Path) -> None:
        self._repo = repo
        self._base = Path(base_dir)

    def dir_for(self, exercise_id: int) -> Path:
        return self._base / str(exercise_id)

    def path_for(self, exercise_id: int, filename: str) -> Path:
        return self.dir_for(exercise_id) / filename

    async def add(
        self, *, exercise_id: int, filename: str, data: bytes
    ) -> ExerciseFile:
        """Write ``data`` to disk and upsert its metadata. Caller validates size."""
        filename = sanitize_filename(filename)
        target_dir = self.dir_for(exercise_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        path = target_dir / filename
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        return await self._repo.create(
            exercise_id=exercise_id,
            filename=filename,
            content_sha256=digest,
            size_bytes=len(data),
        )

    async def get(self, file_id: int) -> ExerciseFile | None:
        return await self._repo.get(file_id)

    async def list(self, exercise_id: int) -> list[ExerciseFile]:
        return await self._repo.list_for_exercise(exercise_id)

    async def total_bytes(self, exercise_id: int) -> int:
        return await self._repo.total_bytes_for_exercise(exercise_id)

    async def remove_file(self, file: ExerciseFile) -> None:
        """Delete one file's bytes from disk and its metadata row."""
        path = self.path_for(file.exercise_id, file.filename)
        try:
            path.unlink()
        except FileNotFoundError:
            pass
        await self._repo.delete(file.id)

    def remove_exercise_dir(self, exercise_id: int) -> None:
        """Delete all on-disk bytes for an exercise (rows cascade with the exercise)."""
        shutil.rmtree(self.dir_for(exercise_id), ignore_errors=True)

    async def copy_all(self, *, source_exercise_id: int, target_exercise_id: int) -> int:
        """Copy every file of one exercise onto another, returning how many landed.

        Used when a brand-new exercise adopts the test-draft it was authored
        against: uploads need an id, so files staged before the first save belong
        to the draft, and the saved exercise has to end up with its own copy.

        Copied rather than moved because the draft outlives the save as that
        exercise's test-draft clone — moving would leave the next test session
        without the files it was just run against. A file the target already has
        wins: adoption fills gaps, it never overwrites deliberate content.
        A source file missing from disk is skipped rather than raising, matching
        ``files_for_run``: a half-copied exercise is still usable, a failed save
        is not.
        """
        existing = {rec.filename for rec in await self._repo.list_for_exercise(target_exercise_id)}
        copied = 0
        for rec in await self._repo.list_for_exercise(source_exercise_id):
            if rec.filename in existing:
                continue
            source = self.path_for(source_exercise_id, rec.filename)
            if not source.is_file():
                continue
            target_dir = self.dir_for(target_exercise_id)
            target_dir.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target_dir / rec.filename)
            await self._repo.create(
                exercise_id=target_exercise_id,
                filename=rec.filename,
                content_sha256=rec.content_sha256,
                size_bytes=rec.size_bytes,
            )
            copied += 1
        return copied

    async def files_for_run(self, exercise_id: int) -> list[tuple[str, str]]:
        """Return (arcname, host_path) pairs for files that still exist on disk.

        ``arcname`` is the bare filename as it should appear in the container's
        data directory; ``host_path`` is the absolute path to read bytes from.
        """
        pairs: list[tuple[str, str]] = []
        for rec in await self._repo.list_for_exercise(exercise_id):
            path = self.path_for(exercise_id, rec.filename)
            if path.is_file():
                pairs.append((rec.filename, str(path)))
        return pairs


def data_file_exercise_ids(exercise) -> list[int]:
    """The exercise ids a run for ``exercise`` draws data files from, own first.

    Normally just the exercise itself. A **test draft** also draws on the
    exercise it clones: the draft copies the config being edited but holds file
    rows only for what was staged on it directly (uploads made before the
    exercise had an id of its own). Without the source's files, a manager's test
    session runs in an empty working directory — the setup script that unpacks
    them fails, and the Files panel shows nothing — while every authoring
    diagnostic, which runs against the saved exercise id, passes. Own files come
    first because they are the edit under test.

    Resolved at run time rather than by copying bytes onto the draft, so a file
    added to (or replaced on) the exercise reaches the next test session without
    a sync step to forget.
    """
    ids = [exercise.id]
    source = getattr(exercise, "test_draft_source_id", None)
    if source is not None and source != exercise.id:
        ids.append(source)
    return ids


async def resolved_data_files(exercise, file_store) -> list[tuple[str, str]]:
    """``(arcname, host_path)`` pairs to mount for ``exercise``, deduped by name."""
    pairs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for exercise_id in data_file_exercise_ids(exercise):
        for name, path in await file_store.files_for_run(exercise_id):
            if name in seen:
                continue
            seen.add(name)
            pairs.append((name, path))
    return pairs


async def build_run_kwargs(
    exercise,
    file_store: "ExerciseFileStore | None",
    image_repo=None,
) -> dict:
    """Assemble ``CodeRunner.run`` kwargs for an exercise.

    Bundles the exercise's ``before_script``, its mounted data files, its sandbox
    image, and any per-exercise resource overrides. Safe when ``exercise``,
    ``file_store`` or ``image_repo`` is ``None`` (returns only what is
    available), so callers can use it uniformly.

    Memory resolves in three tiers, most specific first: the exercise's own
    ``run_mem_limit_mb``, then the image's ``default_mem_limit_mb`` (a
    scientific-Python image OOMs at the global 64MB default, so it declares its
    own floor), then the runner's global default.
    """
    kwargs: dict = {}
    if exercise is None:
        return kwargs
    if getattr(exercise, "before_script", None):
        kwargs["before_script"] = exercise.before_script
    if file_store is not None:
        files = await resolved_data_files(exercise, file_store)
        if files:
            kwargs["data_files"] = files

    if image_repo is not None:
        # The exercise row holds a concrete image id (copied down at save), so
        # this is one indexed lookup, not a walk up the course tree. An image
        # that is missing or not yet built resolves to the default rather than
        # failing: a half-configured image must degrade to "runs in the default
        # environment", never to "this exercise is dead".
        options = await image_repo.run_options(
            getattr(exercise, "runner_image_id", None)
        )
        kwargs["image"] = options.tag
        if options.mem_limit_mb is not None:
            kwargs["mem_limit_mb"] = options.mem_limit_mb

    if getattr(exercise, "run_mem_limit_mb", None) is not None:
        kwargs["mem_limit_mb"] = exercise.run_mem_limit_mb
    if getattr(exercise, "run_timeout_s", None) is not None:
        kwargs["timeout_s"] = exercise.run_timeout_s
    return kwargs
