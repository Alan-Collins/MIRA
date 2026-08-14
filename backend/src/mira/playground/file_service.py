"""On-disk store for a manager's code-playground scratch files.

Bytes live under ``<base_dir>/<user_id>/<filename>`` and are injected into the
sandbox container's ``/sandbox/data`` on every playground run, exactly as an
exercise's data files are (see ``execution/docker_runner.py``).

Deliberately parallel to :class:`~mira.exercise.file_service.ExerciseFileStore`
and ``RunnerImageFileStore`` — the same problem for a third owner — but with
**no metadata table**. The exercise store keeps a row per file because its
sha256 fingerprints the cached sandbox listing; the playground caches nothing
(you can just run ``ls``), so a table would buy only a migration. The directory
is therefore the whole record, which also means a manager can drop files in by
hand while debugging and the playground will mount them.

Keyed by ``users.id`` rather than by conversation: ``getOrCreatePlaygroundConvId``
mints a fresh conv_id whenever the stored one goes missing, and files keyed on
that would be orphaned by an ordinary browser reset.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path

from ..exercise.file_service import InvalidFilename, sanitize_filename

__all__ = ["InvalidFilename", "PlaygroundFile", "PlaygroundFileStore", "sanitize_filename"]


@dataclass(frozen=True)
class PlaygroundFile:
    filename: str
    size_bytes: int


class PlaygroundFileStore:
    def __init__(self, base_dir: str | Path) -> None:
        self.base_dir = Path(base_dir)

    def dir_for(self, user_id: int) -> Path:
        return self.base_dir / str(user_id)

    def path_for(self, user_id: int, filename: str) -> Path:
        return self.dir_for(user_id) / sanitize_filename(filename)

    def add(self, *, user_id: int, filename: str, data: bytes) -> PlaygroundFile:
        """Write ``data``, replacing any file of the same name. Caller checks size."""
        path = self.path_for(user_id, filename)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return PlaygroundFile(filename=path.name, size_bytes=len(data))

    def list(self, user_id: int) -> list[PlaygroundFile]:
        """Every mountable file in this manager's scratch area, sorted by name.

        Directories are skipped: a ``data_files`` pair is handed to the runner as
        a file to read, so a directory entry would fail the run rather than the
        listing. Nothing MIRA writes here is a directory, but the area is a
        plain filesystem path a manager may also poke at by hand.
        """
        try:
            entries = list(self.dir_for(user_id).iterdir())
        except FileNotFoundError:
            return []
        return sorted(
            (
                PlaygroundFile(filename=e.name, size_bytes=e.stat().st_size)
                for e in entries
                if e.is_file()
            ),
            key=lambda f: f.filename,
        )

    def total_bytes(self, user_id: int) -> int:
        return sum(f.size_bytes for f in self.list(user_id))

    def remove(self, user_id: int, filename: str) -> bool:
        """Delete one file, returning False when it was not there."""
        try:
            self.path_for(user_id, filename).unlink()
        except (FileNotFoundError, InvalidFilename):
            return False
        return True

    def clear(self, user_id: int) -> None:
        shutil.rmtree(self.dir_for(user_id), ignore_errors=True)

    def files_for_run(self, user_id: int) -> list[tuple[str, str]]:
        """``(arcname, host_path)`` pairs to mount, matching ``ExerciseFileStore``."""
        return [
            (f.filename, str(self.path_for(user_id, f.filename)))
            for f in self.list(user_id)
        ]

    def copy_in(self, *, user_id: int, files: list[tuple[str, str]]) -> list[PlaygroundFile]:
        """Copy ``(arcname, host_path)`` pairs into the scratch area.

        Used to reproduce an exercise's environment here. A same-named scratch
        file is overwritten: the point of loading an exercise is to run what it
        runs, so its version has to win. A source that has vanished from disk is
        skipped rather than raising, matching ``files_for_run`` — a partial copy
        is still workable, and the playground has no state to corrupt.
        """
        landed: list[PlaygroundFile] = []
        for arcname, host_path in files:
            source = Path(host_path)
            if not source.is_file():
                continue
            target = self.path_for(user_id, arcname)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            landed.append(PlaygroundFile(filename=target.name, size_bytes=target.stat().st_size))
        return landed
