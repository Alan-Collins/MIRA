"""Moving individual exercises between deployments.

Any exercise travels: one the mentor built for a student, or one a manager
authored for the course. The need is the same either way — *this one is good,
take it* — and the course package cannot serve it, because
``CoursePackageImporter`` always calls ``create_run`` and so can migrate a whole
course but never add an exercise to a live one. That is what this imports into:
an **existing** run.

Whatever the source, an exercise arrives as a **draft course exercise**. For a
mentor-authored one that also means the student does not travel: they do not
exist on the receiving deployment, and inventing them would be worse than
useless. So import is promotion across a deployment boundary, landing something
the receiving manager scopes and publishes themselves.

What travels how:

- **Code** (starter, hidden tests, setup script, reference solution) is inline in
  the manifest. These are small text blobs, and a path scheme buys nothing here
  except a reference that can dangle.
- **Data files** are bytes, so they travel as files in the zip — a manager
  exercise's setup script and hidden tests are frequently written against them,
  and an exercise that arrives without them is broken in a way that only shows up
  when a student runs it.
- **Runner images** travel as *recipes*, never as images: a tarball is GB-scale
  and built for one host's architecture, while a Dockerfile is a few hundred
  bytes and builds for whatever host receives it. Same reasoning, and the same
  reuse-by-slug rule, as the course package.

Objectives travel as **slugs**, matched against the destination run. A slug that
does not exist there is dropped and reported rather than either failing the
transfer or being kept as a reference that resolves to nothing: the result is a
draft the manager must scope, and the publish guard already refuses to publish an
exercise targeting no objective, so a half-matched import cannot reach students
unscoreable.
"""

from __future__ import annotations

import io
import json
import posixpath
import re
import zipfile
from datetime import datetime, timezone
from typing import Any

from ..storage.exercise_repository import Exercise
from .evidence_scope import parse_evidence_scope

MANIFEST_NAME = "exercises.json"
PACKAGE_FORMAT = "mira-exercises"
PACKAGE_VERSION = 1

# Fields carried verbatim. Deliberately enumerated rather than derived from the
# row: `target_user_id`, `created_by_user_id` and the source ids must *not*
# travel, and an allowlist makes that a property of the code rather than of
# whoever next adds a column.
_TEXT_FIELDS = (
    "kind",
    "title",
    "description",
    "manager_prompt",
    "topics",
    "mode",
    "focus",
    "starter_code",
    "starter_code_language",
    "completion_criteria",
    "hidden_tests",
    "before_script",
    "invocation_contract",
)
_JSON_FIELDS = {
    "ta_topics": "ta_topics_json",
    "objective_criteria_uids": "objective_criteria_uids_json",
    "completion_criterion_uids": "completion_criterion_uids_json",
    "prediction_items": "prediction_items_json",
    "decision_points": "decision_points_json",
    "hidden_checks": "hidden_checks_json",
}


class PackageError(ValueError):
    """The package cannot be read, or names something that is not importable."""


def _decode(raw: str | None, fallback):
    try:
        return json.loads(raw or "null") if raw else fallback
    except json.JSONDecodeError:
        return fallback


def slugify(text: str) -> str:
    """A URL-safe slug from a title. Mentor exercises carry no slug of their own."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return cleaned or "mentor-exercise"


def serialize_exercise(exercise: Exercise) -> dict[str, Any]:
    """One mentor exercise as it travels.

    Everything that decides what the exercise *does*, and nothing that identifies
    who it was for.
    """
    payload: dict[str, Any] = {
        field: getattr(exercise, field, None) for field in _TEXT_FIELDS
    }
    for key, column in _JSON_FIELDS.items():
        payload[key] = _decode(getattr(exercise, column, None), [] if key != "objective_criteria_uids" else {})
    payload["objective_slugs"] = _decode(exercise.objective_ids_json, [])
    scope = parse_evidence_scope(exercise.evidence_scope_json)
    payload["evidence_scope"] = {"sections": scope.sections, "modules": scope.modules}
    payload["allow_student_reset"] = bool(exercise.allow_student_reset)
    payload["submission_limit"] = exercise.submission_limit
    payload["run_mem_limit_mb"] = exercise.run_mem_limit_mb
    payload["run_timeout_s"] = exercise.run_timeout_s
    # The exercise's own worked solution travels: it is what the hidden tests
    # were last proved against, and re-deriving it on the far side is guesswork.
    payload["reference_solution"] = exercise.reference_solution
    # A manager-authored exercise already has a slug, and it is what its course
    # package and any external reference call it. Carried so the importer can
    # keep it where the destination run leaves it free; a mentor exercise has
    # none and gets one derived from its title instead.
    payload["slug"] = exercise.slug
    return payload


def data_file_path(exercise_index: int, filename: str) -> str:
    """Where one exercise's data file sits in the zip.

    Keyed by position rather than slug: a mentor-authored exercise has no slug,
    and two exercises in one package can share a title.
    """
    return posixpath.join("data", str(exercise_index), filename)


def build_package(
    exercises: list[Exercise],
    *,
    source_run_slug: str | None = None,
    data_files: dict[int, list[tuple[str, bytes]]] | None = None,
    runner_images: list[dict[str, Any]] | None = None,
    image_slug_by_id: dict[int, str] | None = None,
) -> bytes:
    """A zip carrying these exercises, their data files, and their image recipes.

    ``data_files`` and ``runner_images`` are supplied by the caller rather than
    read here: this module has no repository or filesystem access, which keeps it
    testable as pure serialisation and keeps the I/O in the route that already
    holds those handles.
    """
    files = data_files or {}
    slugs = image_slug_by_id or {}
    serialized = []
    for index, exercise in enumerate(exercises):
        payload = serialize_exercise(exercise)
        payload["runner_image_slug"] = slugs.get(exercise.runner_image_id)
        payload["data_files"] = [
            {"filename": filename, "path": data_file_path(index, filename)}
            for filename, _ in files.get(exercise.id, [])
        ]
        serialized.append(payload)

    manifest = {
        "format": PACKAGE_FORMAT,
        "version": PACKAGE_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source_run_slug": source_run_slug,
        "runner_images": runner_images or [],
        "exercises": serialized,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True))
        for index, exercise in enumerate(exercises):
            for filename, raw in files.get(exercise.id, []):
                zf.writestr(data_file_path(index, filename), raw)
    return buf.getvalue()


def read_package(package_bytes: bytes) -> dict[str, Any]:
    """Parse and shallow-validate a package, or raise ``PackageError``."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(package_bytes))
    except zipfile.BadZipFile as exc:
        raise PackageError("Package must be a valid ZIP file") from exc
    with zf:
        if MANIFEST_NAME not in zf.namelist():
            raise PackageError(f"Package is missing {MANIFEST_NAME}")
        try:
            manifest = json.loads(zf.read(MANIFEST_NAME).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise PackageError(f"{MANIFEST_NAME} is not valid JSON") from exc
    if not isinstance(manifest, dict):
        raise PackageError(f"{MANIFEST_NAME} must be an object")
    if manifest.get("format") != PACKAGE_FORMAT:
        raise PackageError(
            f"Not a mentor-exercise package (format is {manifest.get('format')!r})"
        )
    exercises = manifest.get("exercises")
    if not isinstance(exercises, list) or not exercises:
        raise PackageError("Package contains no exercises")
    for index, exercise in enumerate(exercises):
        if not isinstance(exercise, dict):
            raise PackageError(f"exercises[{index}] must be an object")
        if not str(exercise.get("title") or "").strip():
            raise PackageError(f"exercises[{index}] has no title")
        if not str(exercise.get("kind") or "").strip():
            raise PackageError(f"exercises[{index}] has no kind")
    return manifest


def _unique(candidate: str, taken: set[str]) -> str:
    """`candidate`, suffixed until it is not already `taken`. Records the result."""
    result = candidate
    n = 2
    while result.casefold() in taken:
        result = f"{candidate} ({n})"
        n += 1
    taken.add(result.casefold())
    return result


def plan_import(
    manifest: dict[str, Any],
    *,
    run_objective_slugs: set[str],
    taken_titles_by_kind: dict[str, set[str]],
    taken_slugs: set[str],
    run_section_slugs: set[str] | None = None,
    run_module_slugs: set[str] | None = None,
) -> list[dict[str, Any]]:
    """What importing this package into a run would produce, per exercise.

    Pure: the caller supplies what already exists and applies the result, so the
    preview and the import cannot disagree about what would happen.
    """
    planned: list[dict[str, Any]] = []
    titles = {kind: set(names) for kind, names in taken_titles_by_kind.items()}
    slugs = set(taken_slugs)

    for exercise in manifest.get("exercises") or []:
        kind = str(exercise.get("kind"))
        original_title = str(exercise.get("title"))
        title = _unique(original_title, titles.setdefault(kind, set()))
        preferred = str(exercise.get("slug") or "").strip() or slugify(original_title)
        slug = _unique_slug(preferred, slugs)

        wanted = [str(s) for s in exercise.get("objective_slugs") or [] if str(s).strip()]
        matched = [s for s in wanted if s in run_objective_slugs]
        unmatched = [s for s in wanted if s not in run_objective_slugs]
        raw_scope = exercise.get("evidence_scope")
        scope = parse_evidence_scope(json.dumps(raw_scope) if isinstance(raw_scope, dict) else None)
        sections_here = run_section_slugs or set()
        modules_here = run_module_slugs or set()

        planned.append(
            {
                "title": title,
                "renamed_from": original_title if title != original_title else None,
                "slug": slug,
                "kind": kind,
                "objective_slugs": matched,
                "unmatched_objective_slugs": unmatched,
                # Same rule as objectives: kept where the run has the slug,
                # dropped and reported where it does not.
                "evidence_scope": {
                    "sections": [s for s in scope.sections if s in sections_here],
                    "modules": [m for m in scope.modules if m in modules_here],
                },
                "unmatched_evidence_scope": {
                    "sections": [s for s in scope.sections if s not in sections_here],
                    "modules": [m for m in scope.modules if m not in modules_here],
                },
                "payload": exercise,
            }
        )
    return planned


def _unique_slug(candidate: str, taken: set[str]) -> str:
    result = candidate
    n = 2
    while result in taken:
        result = f"{candidate}-{n}"
        n += 1
    taken.add(result)
    return result
