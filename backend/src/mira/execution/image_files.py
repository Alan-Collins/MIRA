"""On-disk store for files staged into a runner image's build context.

A MIRA build hands the daemon a tar it composes itself rather than a host
directory (see ``image_build._dockerfile_context``), so a Dockerfile that
``COPY``s a manager's own script has nothing to copy *from* unless that script
is attached to the image row first. This is where those bytes live:
``<base_dir>/<image_id>/<filename>``, with metadata in ``runner_image_files``.

Files attach to a **saved** image, which is why ``validate_dockerfile`` defers
its COPY check to build time — at create time there is no row to attach to yet,
so judging the COPY then would deadlock the only workable order.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from pathlib import Path

from ..storage.runner_image_file_repository import (
    RunnerImageFile,
    RunnerImageFileRepository,
)

# Reserved because the builder writes the Dockerfile into the same tar under
# this exact name: an attachment called "Dockerfile" would shadow the text the
# manager is editing, which is the worst possible way to fail.
RESERVED_NAMES = {"dockerfile", ".dockerignore"}


class InvalidContextFilename(ValueError):
    """Raised when an attachment's name is empty, a path, or reserved."""


def sanitize_context_filename(raw: str) -> str:
    """Return a safe bare filename for the build context.

    Stricter than the exercise-data-file rule in one place — the reserved names
    above — because these files share a tar with the Dockerfile itself.
    """
    name = (raw or "").strip()
    if not name or name in (".", ".."):
        raise InvalidContextFilename("Filename is empty or invalid.")
    if "/" in name or "\\" in name or "\x00" in name:
        raise InvalidContextFilename("Filename must not contain path separators.")
    if os.path.basename(name) != name:
        raise InvalidContextFilename("Filename must not contain path components.")
    if name.lower() in RESERVED_NAMES:
        raise InvalidContextFilename(
            f"'{name}' is reserved: the build writes the image's own Dockerfile "
            "into the build context under that name. Rename the file."
        )
    return name


class RunnerImageFileStore:
    def __init__(
        self, repo: RunnerImageFileRepository, base_dir: str | Path
    ) -> None:
        self._repo = repo
        self._base = Path(base_dir)

    def dir_for(self, image_id: int) -> Path:
        return self._base / str(image_id)

    def path_for(self, image_id: int, filename: str) -> Path:
        return self.dir_for(image_id) / filename

    async def add(
        self, *, image_id: int, filename: str, data: bytes
    ) -> RunnerImageFile:
        """Write ``data`` to disk and upsert its metadata. Caller validates size."""
        filename = sanitize_context_filename(filename)
        target_dir = self.dir_for(image_id)
        target_dir.mkdir(parents=True, exist_ok=True)
        (target_dir / filename).write_bytes(data)
        return await self._repo.create(
            image_id=image_id,
            filename=filename,
            content_sha256=hashlib.sha256(data).hexdigest(),
            size_bytes=len(data),
        )

    async def get(self, image_id: int, filename: str) -> RunnerImageFile | None:
        return await self._repo.get_by_name(image_id, filename)

    async def list(self, image_id: int) -> list[RunnerImageFile]:
        return await self._repo.list_for_image(image_id)

    async def total_bytes(self, image_id: int) -> int:
        return await self._repo.total_bytes_for_image(image_id)

    async def remove_file(self, file: RunnerImageFile) -> None:
        """Delete one file's bytes from disk and its metadata row."""
        try:
            self.path_for(file.image_id, file.filename).unlink()
        except FileNotFoundError:
            pass
        await self._repo.delete(file.id)

    async def remove_image_dir(self, image_id: int) -> None:
        """Drop every attachment for an image, on disk and in the DB.

        Called when the image is deleted. The rows would cascade with the image
        row, but the bytes would not, and an orphaned directory outlives the id
        it is named after — the next image to take that id would inherit files
        nobody attached.
        """
        shutil.rmtree(self.dir_for(image_id), ignore_errors=True)
        await self._repo.delete_for_image(image_id)

    async def staged_for_build(self, image_id: int) -> list[tuple[str, bytes]]:
        """(filename, bytes) for every attachment still present on disk.

        A row whose bytes have vanished (a pruned volume, a restored DB) is
        skipped rather than raised on: the build then fails at validation naming
        the missing file, which is a better answer than a stack trace.
        """
        staged: list[tuple[str, bytes]] = []
        for rec in await self._repo.list_for_image(image_id):
            path = self.path_for(image_id, rec.filename)
            if path.is_file():
                staged.append((rec.filename, path.read_bytes()))
        return staged
