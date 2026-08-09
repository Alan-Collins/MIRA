"""aiosqlite-backed RunnerImageRepository — manager-supplied code-execution images.

A manager authors a Dockerfile in-app; MIRA builds it, smoke-tests it, and makes
it selectable by sections, modules, exercises and the code playground. The
manager supplies a *slug*, never a raw image reference: MIRA derives the tag
(``mira-runner-<slug>:1``) so a Dockerfile upload can never be turned into
"run this arbitrary registry image".

The row is the source of truth for the Dockerfile text — the uploaded file is
never re-read, so the edit → build → read-log → fix loop works entirely in-app.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_image_uid() -> str:
    """Fresh stable external uid (course packages key on it)."""
    return f"runner_image_{uuid4().hex}"


# The image MIRA ships with, seeded as an undeletable row so it appears in every
# picker. It keeps the historical `mira-runner:1` tag rather than the derived
# `mira-runner-default:1`, so an existing deployment's already-built image keeps
# working with no rebuild (and see the rule against rebuilding it at all).
BUILTIN_IMAGE_SLUG = "default"
BUILTIN_IMAGE_TAG = "mira-runner:1"
BUILTIN_IMAGE_TITLE = "Default (Python 3.12 + Bash)"
BUILTIN_IMAGE_DESCRIPTION = (
    "Python 3.12 and Bash, standard library only. No third-party packages, no "
    "network access."
)

# Statuses an image can hold. Only `ready` is usable for execution.
STATUSES = frozenset(
    {"draft", "building", "ready", "build_failed", "smoke_failed", "missing"}
)
FAILURE_STATUSES = frozenset({"build_failed", "smoke_failed"})


def slugify_image_name(raw: str) -> str:
    """Normalise a manager-typed name into the kebab slug that drives the tag.

    Raises ``ValueError`` when nothing usable survives, rather than returning an
    empty slug that would produce the malformed tag ``mira-runner-:1``.
    """
    slug = re.sub(r"[^a-z0-9]+", "-", raw.strip().lower()).strip("-")
    if not slug:
        raise ValueError(
            "Image name must contain at least one letter or digit."
        )
    return slug


def tag_for_slug(slug: str) -> str:
    """The Docker tag MIRA owns for an image slug."""
    return f"mira-runner-{slug}:1"


def staging_tag_for_slug(slug: str) -> str:
    """Where a build lands before its smoke test passes.

    A rebuild must never overwrite a working image before the replacement is
    proven: a manager fixing a typo would otherwise break every live exercise
    using that image. The build writes here and is promoted to
    ``tag_for_slug`` only after the smoke test passes.
    """
    return f"mira-runner-{slug}:building"


@dataclass(frozen=True)
class RunnerImage:
    id: int
    image_uid: str
    slug: str
    title: str
    description: str
    packages: list[str]
    dockerfile: str
    tag: str
    status: str
    default_mem_limit_mb: int | None
    # Architecture to build for, or None to let the builder decide. A build
    # input, so changing it stales a built tag.
    platform: str | None
    # Shell commands that must exit 0 in the built image, proving its non-Python
    # tools run. Describes the image rather than building it, so editing them
    # does not stale the tag.
    tool_checks: list[str]
    is_builtin: bool
    build_log: str
    built_at: str | None
    image_digest: str | None
    size_bytes: int | None
    created_at: str
    updated_at: str

    @property
    def is_usable(self) -> bool:
        return self.status == "ready"


@dataclass(frozen=True)
class RunOptions:
    """What the runner needs to execute in a given image."""

    tag: str
    mem_limit_mb: int | None = None
    digest: str | None = None


_SELECT_COLS = (
    "id, image_uid, slug, title, description, packages_json, dockerfile, tag,"
    " status, default_mem_limit_mb, is_builtin, build_log, built_at,"
    " image_digest, size_bytes, created_at, updated_at, platform,"
    " tool_checks_json"
)


def _json_list(raw) -> list[str]:
    try:
        parsed = json.loads(raw) or []
    except (TypeError, ValueError):
        return []
    return [str(item) for item in parsed if str(item).strip()]


def _row_to_image(row: tuple) -> RunnerImage:
    return RunnerImage(
        id=row[0],
        image_uid=row[1],
        slug=row[2],
        title=row[3],
        description=row[4],
        packages=_json_list(row[5]),
        dockerfile=row[6],
        tag=row[7],
        status=row[8],
        default_mem_limit_mb=row[9],
        is_builtin=bool(row[10]),
        build_log=row[11],
        built_at=row[12],
        image_digest=row[13],
        size_bytes=row[14],
        created_at=row[15],
        updated_at=row[16],
        platform=row[17] or None,
        tool_checks=_json_list(row[18]),
    )


class RunnerImageRepository:
    # A build log is shown in a terminal panel and stored in full; cap it so a
    # pathological build (a package manager printing a progress bar per line)
    # cannot grow the row without bound. The *tail* is what diagnoses a failure,
    # so trimming drops from the front.
    MAX_BUILD_LOG_BYTES = 256_000

    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    # -- reads ------------------------------------------------------------

    async def get(self, image_id: int) -> RunnerImage | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM runner_images WHERE id = ?", (image_id,)
        ) as cur:
            row = await cur.fetchone()
        return _row_to_image(row) if row else None

    async def get_by_slug(self, slug: str) -> RunnerImage | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM runner_images WHERE slug = ?", (slug,)
        ) as cur:
            row = await cur.fetchone()
        return _row_to_image(row) if row else None

    async def get_by_uid(self, image_uid: str) -> RunnerImage | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM runner_images WHERE image_uid = ?",
            (image_uid,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_image(row) if row else None

    async def list(self) -> list[RunnerImage]:
        """All images, built-in first, then alphabetically by title."""
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM runner_images"
            " ORDER BY is_builtin DESC, title COLLATE NOCASE, id"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_image(r) for r in rows]

    async def list_ready(self) -> list[RunnerImage]:
        """Only images that can actually run code (built and smoke-tested)."""
        return [i for i in await self.list() if i.is_usable]

    # -- writes -----------------------------------------------------------

    async def create(
        self,
        *,
        slug: str,
        title: str,
        dockerfile: str,
        description: str = "",
        packages: list[str] | None = None,
        default_mem_limit_mb: int | None = None,
        platform: str | None = None,
        tool_checks: list[str] | None = None,
    ) -> RunnerImage:
        if await self.get_by_slug(slug) is not None:
            raise ValueError(f"An image with the name '{slug}' already exists.")
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO runner_images"
            " (image_uid, slug, title, description, packages_json, dockerfile, tag,"
            "  status, default_mem_limit_mb, platform, tool_checks_json, is_builtin,"
            "  created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?, ?, 0, ?, ?)",
            (
                new_image_uid(),
                slug,
                title,
                description,
                json.dumps(packages or []),
                dockerfile,
                tag_for_slug(slug),
                default_mem_limit_mb,
                (platform or "").strip() or None,
                json.dumps(tool_checks or []),
                now,
                now,
            ),
        ) as cur:
            image_id = cur.lastrowid
        await self._conn.commit()
        return await self.get(image_id)

    async def update(
        self,
        image_id: int,
        *,
        title: str | None = None,
        description: str | None = None,
        packages: list[str] | None = None,
        dockerfile: str | None = None,
        default_mem_limit_mb: int | None = None,
        platform: str | None = None,
        tool_checks: list[str] | None = None,
    ) -> RunnerImage:
        """Update editable fields.

        Changing the Dockerfile invalidates any existing build: the row drops
        back to ``draft`` so the UI cannot present edited-but-unbuilt text as a
        working image, and so nothing selects it for execution until it has been
        rebuilt and re-smoke-tested. The declared **platform** stales it the same
        way, being just as much a build input.

        The **tool checks** deliberately do not. They describe the image rather
        than build it, so staling on them would force a multi-minute rebuild to
        fix a typo in a version flag — which teaches managers to leave the checks
        empty, losing the verification the field exists for.
        """
        current = await self.get(image_id)
        if current is None:
            raise ValueError("Image not found.")
        if current.is_builtin:
            raise ValueError("The built-in image cannot be edited.")

        sets: list[str] = []
        params: list = []
        if title is not None:
            sets.append("title = ?")
            params.append(title)
        if description is not None:
            sets.append("description = ?")
            params.append(description)
        if packages is not None:
            sets.append("packages_json = ?")
            params.append(json.dumps(packages))
        if default_mem_limit_mb is not None:
            sets.append("default_mem_limit_mb = ?")
            params.append(default_mem_limit_mb)
        if tool_checks is not None:
            sets.append("tool_checks_json = ?")
            params.append(json.dumps(tool_checks))

        stales = False
        if dockerfile is not None and dockerfile != current.dockerfile:
            sets.append("dockerfile = ?")
            params.append(dockerfile)
            stales = True
        if platform is not None:
            normalised = platform.strip() or None
            if normalised != current.platform:
                sets.append("platform = ?")
                params.append(normalised)
                stales = True
        if stales and current.status != "draft":
            sets.append("status = 'draft'")

        if not sets:
            return current

        sets.append("updated_at = ?")
        params.append(_now_iso())
        params.append(image_id)
        await self._conn.execute(
            f"UPDATE runner_images SET {', '.join(sets)} WHERE id = ?", params
        )
        await self._conn.commit()
        return await self.get(image_id)

    async def mark_needs_rebuild(self, image_id: int) -> None:
        """Drop a built image back to ``draft`` because a build input changed.

        The Dockerfile is not the only input: files staged into the build context
        are too, so attaching or removing one has to stale the tag exactly as an
        edit to the Dockerfile does. Without this, a built image would keep
        serving exercises from a layer its own inputs no longer describe.
        """
        current = await self.get(image_id)
        if current is None or current.is_builtin or current.status == "draft":
            return
        await self._conn.execute(
            "UPDATE runner_images SET status = 'draft', updated_at = ? WHERE id = ?",
            (_now_iso(), image_id),
        )
        await self._conn.commit()

    async def delete(self, image_id: int) -> None:
        current = await self.get(image_id)
        if current is None:
            return
        if current.is_builtin:
            raise ValueError("The built-in image cannot be deleted.")
        await self._conn.execute("DELETE FROM runner_images WHERE id = ?", (image_id,))
        await self._conn.commit()

    # -- build lifecycle --------------------------------------------------

    async def mark_building(self, image_id: int) -> None:
        """Enter the building state, discarding the previous build's log.

        The log panel shows one build at a time; carrying the last failure's
        output into a fresh build would make it unreadable.
        """
        await self._conn.execute(
            "UPDATE runner_images"
            " SET status = 'building', build_log = '', updated_at = ?"
            " WHERE id = ?",
            (_now_iso(), image_id),
        )
        await self._conn.commit()

    async def append_build_log(self, image_id: int, chunk: str) -> None:
        """Append streamed build output, trimming the front past the cap."""
        async with self._conn.execute(
            "SELECT build_log FROM runner_images WHERE id = ?", (image_id,)
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return
        combined = (row[0] or "") + chunk
        if len(combined) > self.MAX_BUILD_LOG_BYTES:
            combined = combined[-self.MAX_BUILD_LOG_BYTES :]
        await self._conn.execute(
            "UPDATE runner_images SET build_log = ? WHERE id = ?", (combined, image_id)
        )
        await self._conn.commit()

    async def mark_ready(
        self, image_id: int, *, digest: str | None, size_bytes: int | None, build_log: str = ""
    ) -> None:
        if build_log:
            await self.append_build_log(image_id, build_log)
        now = _now_iso()
        await self._conn.execute(
            "UPDATE runner_images"
            " SET status = 'ready', image_digest = ?, size_bytes = ?,"
            "     built_at = ?, updated_at = ?"
            " WHERE id = ?",
            (digest, size_bytes, now, now, image_id),
        )
        await self._conn.commit()

    async def mark_failed(self, image_id: int, *, status: str, message: str) -> None:
        """Record a build or smoke-test failure, keeping the log for diagnosis."""
        if status not in FAILURE_STATUSES:
            raise ValueError(
                f"status must be one of {sorted(FAILURE_STATUSES)}, got {status!r}"
            )
        if message:
            await self.append_build_log(image_id, f"\n{message}\n")
        await self._conn.execute(
            "UPDATE runner_images SET status = ?, updated_at = ? WHERE id = ?",
            (status, _now_iso(), image_id),
        )
        await self._conn.commit()

    async def mark_missing(self, image_id: int) -> None:
        """Flag an image the DB believes in but the daemon no longer holds.

        Never auto-rebuilt: a daemon 404 more often means Docker is wedged than
        that the image is genuinely gone, and rebuilding would discard a
        customised image.
        """
        await self._conn.execute(
            "UPDATE runner_images SET status = 'missing', updated_at = ? WHERE id = ?",
            (_now_iso(), image_id),
        )
        await self._conn.commit()

    # -- resolution -------------------------------------------------------

    async def run_options(self, image_id: int | None) -> RunOptions:
        """Resolve an image id to what the runner needs, with a safe fallback.

        An unset, unknown, or not-yet-built image falls back to the built-in
        rather than failing the run: a half-configured image must degrade to
        "runs in the default environment", never to "this exercise is dead".
        """
        if image_id is not None:
            image = await self.get(image_id)
            if image is not None and image.is_usable:
                return RunOptions(
                    tag=image.tag,
                    mem_limit_mb=image.default_mem_limit_mb,
                    digest=image.image_digest,
                )
        builtin = await self.get_by_slug(BUILTIN_IMAGE_SLUG)
        return RunOptions(
            tag=builtin.tag if builtin else BUILTIN_IMAGE_TAG,
            mem_limit_mb=builtin.default_mem_limit_mb if builtin else None,
            digest=builtin.image_digest if builtin else None,
        )

    async def tag_for_id(self, image_id: int | None) -> str:
        return (await self.run_options(image_id)).tag


async def seed_builtin_image(conn: aiosqlite.Connection, tag: str = BUILTIN_IMAGE_TAG) -> None:
    """Ensure the shipped image has a row so it appears in every picker.

    Idempotent. The row is marked ready without a build because the image is
    built outside MIRA (``docker build -t mira-runner:1 backend/docker/mira-runner/``);
    the startup reconciliation is what verifies the daemon actually has it.
    """
    now = _now_iso()
    await conn.execute(
        "INSERT OR IGNORE INTO runner_images"
        " (image_uid, slug, title, description, packages_json, dockerfile, tag,"
        "  status, is_builtin, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, '[]', '', ?, 'ready', 1, ?, ?)",
        (
            new_image_uid(),
            BUILTIN_IMAGE_SLUG,
            BUILTIN_IMAGE_TITLE,
            BUILTIN_IMAGE_DESCRIPTION,
            tag,
            now,
            now,
        ),
    )
    await conn.commit()
