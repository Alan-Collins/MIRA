"""Moving mentor-authored exercises between deployments.

A mentor exercise is built for one student, on one deployment. Carrying it
somewhere else can only mean one thing: it arrives as a **course** exercise,
because the student it was built for does not exist there and inventing them
would be worse than useless. Import is therefore promotion across a deployment
boundary, and it lands a *draft* — the receiving manager scopes and publishes it,
exactly as they would an exercise promoted in place.

Two things distinguish this from ``course/package_export`` and its importer:

- It imports into an **existing** run. ``CoursePackageImporter`` always calls
  ``create_run``, so it cannot adopt one good exercise into a live course, which
  is the whole use case here.
- Code travels **inline** rather than as files in the zip. The course package
  uses paths because it carries data files and materials; a mentor exercise has
  neither (there is no tool for the mentor to attach one), so inlining a few
  small text blobs avoids a path scheme with nothing to gain and a dangling
  reference to lose.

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
import re
import zipfile
from datetime import datetime, timezone
from typing import Any

from ..storage.exercise_repository import Exercise

MANIFEST_NAME = "mentor-exercises.json"
PACKAGE_FORMAT = "mira-mentor-exercises"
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
    payload["allow_student_reset"] = bool(exercise.allow_student_reset)
    payload["submission_limit"] = exercise.submission_limit
    payload["run_mem_limit_mb"] = exercise.run_mem_limit_mb
    payload["run_timeout_s"] = exercise.run_timeout_s
    # The exercise's own worked solution travels: it is what the hidden tests
    # were last proved against, and re-deriving it on the far side is guesswork.
    payload["reference_solution"] = exercise.reference_solution
    return payload


def build_package(exercises: list[Exercise], *, source_run_slug: str | None = None) -> bytes:
    """A zip carrying these mentor-authored exercises."""
    manifest = {
        "format": PACKAGE_FORMAT,
        "version": PACKAGE_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source_run_slug": source_run_slug,
        "exercises": [serialize_exercise(exercise) for exercise in exercises],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2, sort_keys=True))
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
        slug = _unique_slug(slugify(original_title), slugs)

        wanted = [str(s) for s in exercise.get("objective_slugs") or [] if str(s).strip()]
        matched = [s for s in wanted if s in run_objective_slugs]
        unmatched = [s for s in wanted if s not in run_objective_slugs]

        planned.append(
            {
                "title": title,
                "renamed_from": original_title if title != original_title else None,
                "slug": slug,
                "kind": kind,
                "objective_slugs": matched,
                "unmatched_objective_slugs": unmatched,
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
