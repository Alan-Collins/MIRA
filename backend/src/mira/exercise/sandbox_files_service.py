"""Keep an exercise's cached sandbox file listing in step with its inputs.

The listing students and personas read is derived from two things: the uploaded
data files and the ``before_script``. This module owns *when* to recompute it,
so the expensive path (a container run) only happens on an authoring action and
only when it can tell you something new.

Two cases:

* **No setup script.** The working directory is exactly the mounted data files,
  which are already in the database — derived with no container run at all.
* **A setup script.** Only a real run can say what it created, so the probe in
  ``execution/sandbox_listing.py`` runs once and the result is cached against a
  fingerprint of its inputs.
"""

from __future__ import annotations

import hashlib
import logging

from ..execution.sandbox_listing import SandboxFile, compute_sandbox_listing

logger = logging.getLogger(__name__)


async def listing_fingerprint(exercise, file_store) -> str:
    """Identity of the inputs a listing is derived from.

    Covers the setup script and every data file's content hash, so replacing a
    file's contents under the same name still invalidates the cached listing.
    """
    parts: list[str] = [getattr(exercise, "before_script", None) or ""]
    if file_store is not None:
        for rec in await file_store.list(exercise.id):
            parts.append(f"{rec.filename}:{rec.content_sha256}")
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


async def _files_from_store(exercise, file_store) -> list[SandboxFile]:
    if file_store is None:
        return []
    return [
        SandboxFile(name=rec.filename, size_bytes=rec.size_bytes, is_dir=False)
        for rec in await file_store.list(exercise.id)
    ]


async def refresh_exercise_listing(
    *,
    exercise,
    runner,
    file_store,
    sandbox_repo,
    force: bool = False,
):
    """Recompute and store the exercise's sandbox listing; return the stored row.

    Best-effort by contract: every failure path stores an ``unknown`` listing and
    returns it rather than raising, so a save or upload is never blocked by a
    broken setup script or an unavailable runner. Returns ``None`` when there is
    nothing to do (no exercise or no store wired).
    """
    if exercise is None or sandbox_repo is None:
        return None

    fingerprint = await listing_fingerprint(exercise, file_store)
    existing = await sandbox_repo.get(exercise.id)
    # An `unknown` listing is a failure, not an answer — never cache it away.
    if not force and existing is not None and existing.known and existing.fingerprint == fingerprint:
        return existing

    if not (getattr(exercise, "before_script", None) or "").strip():
        files = await _files_from_store(exercise, file_store)
    else:
        files = await compute_sandbox_listing(
            runner=runner, exercise=exercise, file_store=file_store
        )
        if files is None:
            logger.info(
                "sandbox listing unknown for exercise %s (setup script did not report)",
                exercise.id,
            )

    await sandbox_repo.save(
        exercise_id=exercise.id, files=files, fingerprint=fingerprint
    )
    return await sandbox_repo.get(exercise.id)
