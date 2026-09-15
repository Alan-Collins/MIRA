"""Course template/run ZIP package export."""

from __future__ import annotations

from dataclasses import asdict, replace
import io
import re
import json
import posixpath
import zipfile

from mira.exercise.file_service import ExerciseFileStore
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository


FORMAT_VERSION = 1


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", (text or "").strip().lower()).strip("-")
    return cleaned or "mentor-exercise"


def _unique_slug(candidate: str, taken: set[str]) -> str:
    """`candidate`, suffixed until free. Records the result so a second call in
    the same package cannot hand out the same slug twice."""
    result = candidate
    n = 2
    while result in taken:
        result = f"{candidate}-{n}"
        n += 1
    taken.add(result)
    return result


def _data_file_path(slug: str, filename: str) -> str:
    return posixpath.join("data_files", slug, filename)


def _json_bytes(payload: dict) -> bytes:
    return json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")


def _clean_record(record, *, drop: set[str]) -> dict:
    data = asdict(record)
    for key in drop:
        data.pop(key, None)
    return data


def _file_path(kind: str, slug: str, ext: str) -> str:
    return posixpath.join(kind, f"{slug}.{ext}")


def _decode_json(raw: str | None, fallback):
    """Decode a stored JSON column, falling back rather than failing the export.

    A malformed column is a single broken exercise; raising here would deny the
    manager a package for the whole course with no way to fix it in the app.
    """
    try:
        return json.loads(raw or "")
    except (json.JSONDecodeError, TypeError):
        return fallback


class CoursePackageExporter:
    def __init__(
        self,
        *,
        course_repo: CourseRepository,
        exercise_repo: ExerciseRepository,
        file_store: ExerciseFileStore | None = None,
        image_repo=None,
    ) -> None:
        self._course_repo = course_repo
        self._exercise_repo = exercise_repo
        self._file_store = file_store
        self._image_repo = image_repo

    async def build_package(
        self, run_slug: str, *, include_mentor_exercises: bool = False
    ) -> bytes:
        run = await self._course_repo.get_run_by_slug(run_slug)
        if run is None:
            raise ValueError(f"Course run not found: {run_slug}")
        template = await self._course_repo.get_template(run.template_id) if run.template_id else None
        sections = await self._course_repo.list_sections(run.id)
        section_slug_by_id = {section.id: section.slug for section in sections}
        modules = await self._course_repo.list_modules(run.id)
        module_slug_by_id = {module.id: module.slug for module in modules}
        materials = await self._course_repo.list_materials(run.id)
        assignments = await self._course_repo.list_assignments(run.id)
        objectives = await self._course_repo.list_objectives(run.id)
        exercises = await self._exercise_repo.list_by_course_run(run.id)

        # Mentor-authored exercises are opt-in, and travel as *course* exercises.
        #
        # Off by default because a package is the course, and these belong to one
        # student. Opted in, they are carried the way promotion carries them: the
        # student is not part of the exercise and does not travel (they do not
        # exist on the receiving deployment, and inventing them would be worse
        # than useless), and each arrives as a draft for the receiving manager to
        # review. A synthesised slug is what lets them travel at all — the
        # manifest addresses exercises by slug, and a mentor exercise has none.
        mentor_exercises: list = []
        if include_mentor_exercises:
            taken_slugs = {ex.slug for ex in exercises if ex.slug}
            for record in await self._exercise_repo.list_mentor_authored_for_run(run.id):
                slug = _unique_slug(_slugify(record.title), taken_slugs)
                mentor_exercises.append(replace(record, slug=slug, status="draft"))
            exercises = [*exercises, *mentor_exercises]
        mentor_ids = {ex.id for ex in mentor_exercises}

        # Runner images travel as *recipes*, not bytes: an image tarball is
        # GB-scale, a Dockerfile is a few hundred bytes, and building on the
        # importing host produces an image for that host's platform. Only the
        # images this run actually references are included, and the built-in one
        # is skipped (every deployment already has it).
        referenced_image_ids = {
            record.runner_image_id
            for record in [*sections, *modules, *exercises]
            if getattr(record, "runner_image_id", None) is not None
        }
        serialized_images: list[dict] = []
        image_slug_by_id: dict[int, str] = {}
        if self._image_repo is not None:
            for image_id in sorted(referenced_image_ids):
                image = await self._image_repo.get(image_id)
                if image is None:
                    continue
                image_slug_by_id[image.id] = image.slug
                if image.is_builtin:
                    continue
                serialized_images.append(
                    {
                        "slug": image.slug,
                        "title": image.title,
                        "description": image.description,
                        "packages": image.packages,
                        "dockerfile": image.dockerfile,
                        "default_mem_limit_mb": image.default_mem_limit_mb,
                        # Build inputs, and the importing deployment is the one
                        # that builds: a lost platform means an amd64-only
                        # toolchain rebuilt for whatever host receives it.
                        "platform": image.platform,
                        "tool_checks": image.tool_checks,
                    }
                )

        serialized_objectives = []
        for objective in objectives:
            serialized_objectives.append(
                await self._serialize_objective(objective, module_slug_by_id)
            )

        serialized_assignments = []
        for assignment in assignments:
            digests = await self._course_repo.list_assignment_digests(assignment.id)
            serialized_assignments.append(
                {
                    **_clean_record(
                        assignment,
                        drop={
                            "id",
                            "course_run_id",
                            "module_id",
                            "prompt_body",
                            "solution_body",
                            "created_at",
                            "updated_at",
                        },
                    ),
                    "module_slug": module_slug_by_id.get(assignment.module_id),
                    "prompt_path": _file_path("assignments", assignment.slug, "md"),
                    "solution_path": (
                        _file_path("assignments", f"{assignment.slug}.solution", "md")
                        if assignment.solution_body is not None
                        else None
                    ),
                    "digests": [
                        {
                            "target": d.target,
                            "overview": d.overview,
                            "assessed_objective_slugs": d.assessed_objective_slugs,
                            "sections": d.sections,
                            "status": d.status,
                        }
                        for d in digests
                    ],
                }
            )

        # exercise.id -> [(filename, host_path), ...] for files that exist on disk.
        data_files_by_exercise: dict[int, list[tuple[str, str]]] = {}
        if self._file_store is not None:
            for exercise in exercises:
                if exercise.slug:
                    data_files_by_exercise[exercise.id] = (
                        await self._file_store.files_for_run(exercise.id)
                    )

        course_json = {
            "format_version": FORMAT_VERSION,
            "template": (
                _clean_record(template, drop={"id", "created_at", "updated_at"})
                if template is not None
                else {"slug": run.slug, "title": run.title, "description": None}
            ),
            "run": _clean_record(run, drop={"id", "template_id", "created_at", "updated_at"}),
            # Recipes only — status, digest and build log describe the exporting
            # host, not the image, and would be actively misleading on import.
            "runner_images": serialized_images,
            "sections": [
                {
                    **_clean_record(
                        section,
                        drop={
                            "id", "course_run_id", "created_at", "updated_at",
                            "runner_image_id",
                        },
                    ),
                    "runner_image_slug": image_slug_by_id.get(section.runner_image_id),
                }
                for section in sections
            ],
            "modules": [
                {
                    **_clean_record(
                        module,
                        drop={
                            "id", "course_run_id", "section_id", "created_at",
                            "updated_at", "runner_image_id",
                        },
                    ),
                    "section_slug": section_slug_by_id.get(module.section_id),
                    "runner_image_slug": image_slug_by_id.get(module.runner_image_id),
                }
                for module in modules
            ],
            "materials": [
                {
                    **_clean_record(
                        material,
                        drop={"id", "course_run_id", "module_id", "body", "created_at", "updated_at"},
                    ),
                    "module_slug": module_slug_by_id.get(material.module_id),
                    "body_path": _file_path("materials", material.slug, "md" if material.content_type == "markdown" else "txt"),
                }
                for material in materials
            ],
            "assignments": serialized_assignments,
            "objectives": serialized_objectives,
            "exercises": [
                {
                    "exercise_uid": exercise.exercise_uid,
                    "slug": exercise.slug,
                    "module_slug": module_slug_by_id.get(exercise.module_id),
                    "kind": exercise.kind,
                    "title": exercise.title,
                    "description": exercise.description,
                    "manager_prompt": exercise.manager_prompt,
                    "ta_topics": json.loads(exercise.ta_topics_json or "[]"),
                    "mode": exercise.mode,
                    "focus": exercise.focus,
                    "starter_code_path": (
                        _file_path("exercises", f"{exercise.slug}.starter", exercise.starter_code_language or "txt")
                        if exercise.starter_code is not None and exercise.slug
                        else None
                    ),
                    "starter_code_language": exercise.starter_code_language,
                    "allow_student_reset": exercise.allow_student_reset,
                    "persona_names": exercise.persona_names,
                    "status": exercise.status,
                    "available_from": exercise.available_from,
                    "available_until": exercise.available_until,
                    "archived_at": exercise.archived_at,
                    "objective_ids": json.loads(exercise.objective_ids_json or "[]"),
                    "objective_criteria_uids": json.loads(exercise.objective_criteria_uids_json or "{}"),
                    # Section/module slugs, verbatim: the whole course travels,
                    # so every slug it names exists on the far side too.
                    "evidence_scope": _decode_json(exercise.evidence_scope_json, {}),
                    "completion_criterion_uids": json.loads(exercise.completion_criterion_uids_json or "[]"),
                    "completion_criteria": exercise.completion_criteria,
                    # Kind-specific authoring data, inline rather than in files:
                    # these are structured lists the DB already stores as JSON, so
                    # carrying them verbatim round-trips exactly and adds no path
                    # scheme that could dangle. The uids travel with them — the
                    # transcript breadcrumbs and the check-reveal mechanism address
                    # items and checks by uid, so a re-minted one breaks grading in
                    # an imported course only once a student is mid-session.
                    "prediction_items": _decode_json(exercise.prediction_items_json, []),
                    "invocation_contract": exercise.invocation_contract,
                    "decision_points": _decode_json(exercise.decision_points_json, []),
                    "hidden_checks": _decode_json(exercise.hidden_checks_json, []),
                    "submission_limit": exercise.submission_limit,
                    # The manager's worked solution is a whole program, so it
                    # travels as a file like starter_code and hidden_tests do.
                    "reference_solution_path": (
                        _file_path("exercises", f"{exercise.slug}.reference", exercise.starter_code_language or "txt")
                        if exercise.reference_solution is not None and exercise.slug
                        else None
                    ),
                    "run_mem_limit_mb": exercise.run_mem_limit_mb,
                    "run_timeout_s": exercise.run_timeout_s,
                    "runner_image_slug": image_slug_by_id.get(exercise.runner_image_id),
                    "hidden_tests_path": (
                        _file_path("tests", f"{exercise.slug}.hidden", exercise.starter_code_language or "txt")
                        if exercise.hidden_tests is not None and exercise.slug
                        else None
                    ),
                    "before_script_path": (
                        _file_path("exercises", f"{exercise.slug}.before", "sh")
                        if exercise.before_script is not None and exercise.slug
                        else None
                    ),
                    "data_files": [
                        {"filename": filename, "path": _data_file_path(exercise.slug, filename)}
                        for filename, _ in data_files_by_exercise.get(exercise.id, [])
                    ],
                    # So a manager reading the package can tell which exercises
                    # were a mentor's work rather than the course's own. Purely
                    # informational: on import they are ordinary exercises.
                    **({"mentor_authored": True} if exercise.id in mentor_ids else {}),
                }
                for exercise in exercises
                if exercise.slug
            ],
        }

        buf = io.BytesIO()
        with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("course.json", _json_bytes(course_json))
            for material in materials:
                ext = "md" if material.content_type == "markdown" else "txt"
                zf.writestr(_file_path("materials", material.slug, ext), material.body)
            for assignment in assignments:
                zf.writestr(_file_path("assignments", assignment.slug, "md"), assignment.prompt_body)
                if assignment.solution_body is not None:
                    zf.writestr(_file_path("assignments", f"{assignment.slug}.solution", "md"), assignment.solution_body)
            for exercise in exercises:
                if not exercise.slug:
                    continue
                if exercise.starter_code is not None:
                    zf.writestr(
                        _file_path("exercises", f"{exercise.slug}.starter", exercise.starter_code_language or "txt"),
                        exercise.starter_code,
                    )
                if exercise.hidden_tests is not None:
                    zf.writestr(
                        _file_path("tests", f"{exercise.slug}.hidden", exercise.starter_code_language or "txt"),
                        exercise.hidden_tests,
                    )
                if exercise.before_script is not None:
                    zf.writestr(
                        _file_path("exercises", f"{exercise.slug}.before", "sh"),
                        exercise.before_script,
                    )
                if exercise.reference_solution is not None:
                    zf.writestr(
                        _file_path("exercises", f"{exercise.slug}.reference", exercise.starter_code_language or "txt"),
                        exercise.reference_solution,
                    )
                for filename, host_path in data_files_by_exercise.get(exercise.id, []):
                    with open(host_path, "rb") as fh:
                        zf.writestr(_data_file_path(exercise.slug, filename), fh.read())
        return buf.getvalue()

    async def _serialize_objective(self, objective, module_slug_by_id: dict) -> dict:
        criteria = await self._course_repo.list_criteria_for_objective(objective.id)
        summaries = await self._course_repo.list_summaries_for_objective(objective.id)
        criteria_by_id = {c.id: c for c in criteria}
        materials_by_id: dict = {}

        async def _material_slug(material_id: int) -> str | None:
            if material_id not in materials_by_id:
                mat = await self._course_repo.get_material(material_id)
                if mat is None:
                    return None
                materials_by_id[material_id] = mat
            return materials_by_id[material_id].slug

        serialized_summaries = []
        for s in summaries:
            spans = await self._course_repo.list_spans_for_summary(s.id)
            serialized_summaries.append(
                {
                    "summary_uid": s.summary_uid,
                    "criterion_position": (
                        criteria_by_id[s.criterion_id].position
                        if s.criterion_id and s.criterion_id in criteria_by_id
                        else None
                    ),
                    "summary_body": s.summary_body,
                    "source_material_slug": await _material_slug(s.source_material_id),
                    "source_anchor": s.source_anchor,
                    "support_status": s.support_status,
                    "status": s.status,
                    "spans": [
                        {
                            "start_quote": sp.start_quote,
                            "end_quote": sp.end_quote,
                            "span_start": sp.span_start,
                            "span_end": sp.span_end,
                            "method": sp.method,
                            "score": sp.score,
                            "position": sp.position,
                            "source_material_slug": await _material_slug(sp.source_material_id),
                        }
                        for sp in spans
                    ],
                }
            )
        return {
            **_clean_record(objective, drop={"id", "course_run_id", "module_id", "created_at", "updated_at"}),
            "module_slug": module_slug_by_id.get(objective.module_id),
            "criteria": [
                {
                    "criterion_uid": c.criterion_uid,
                    "position": c.position,
                    "label": c.label,
                    "verb": c.verb,
                }
                for c in criteria
            ],
            "summaries": serialized_summaries,
        }
