"""Course ZIP package validation, preview, and import."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import io
import json
import posixpath
import zipfile
from typing import Any
from uuid import uuid4

from mira.course.verbs import infer_verb
from mira.exercise.evidence_scope import evidence_scope_to_storage
from mira.exercise.file_service import ExerciseFileStore
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.runner_image_repository import BUILTIN_IMAGE_SLUG

FORMAT_VERSION = 1


def _uid(prefix: str) -> str:
    return f"{prefix}_{uuid4().hex}"


def _err(path: str, message: str) -> dict[str, str]:
    return {"path": path, "message": message}


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value.replace(" ", "+"))


def _shift_dt(value: str | None, days: int) -> str | None:
    parsed = _parse_dt(value)
    return (parsed + timedelta(days=days)).isoformat() if parsed else value


def _read_bytes(zf: zipfile.ZipFile, path: str | None, errors: list[dict[str, str]]) -> bytes | None:
    if not path:
        return None
    normalized = posixpath.normpath(path)
    if normalized.startswith("../") or normalized.startswith("/"):
        errors.append(_err(path, "Package paths must stay inside the ZIP"))
        return None
    try:
        return zf.read(normalized)
    except KeyError:
        errors.append(_err(path, "Referenced file is missing from the ZIP"))
    return None


def _read_text(zf: zipfile.ZipFile, path: str | None, errors: list[dict[str, str]]) -> str | None:
    raw = _read_bytes(zf, path, errors)
    if raw is None:
        return None
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        errors.append(_err(path, "Referenced file must be UTF-8 text"))
    return None


DEFAULT_SUBMISSION_LIMIT = 3


def _submission_limit(value: Any) -> int:
    """The exercises.submission_limit schema default when the key is absent."""
    if value is None:
        return DEFAULT_SUBMISSION_LIMIT
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return DEFAULT_SUBMISSION_LIMIT


def _required_str(payload: dict[str, Any], key: str, path: str, errors: list[dict[str, str]]) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        errors.append(_err(f"{path}.{key}", "Required string is missing"))
        return ""
    return value


@dataclass(frozen=True)
class ImportOptions:
    mode: str = "fresh_run"
    target_slug: str | None = None
    target_title: str | None = None
    selected_modules: list[str] | None = None
    date_shift_days: int = 0



def _evidence_scope_json(raw) -> str:
    """Canonical storage for a packaged scope; absent (older packages) is empty."""
    if not isinstance(raw, dict):
        return "{}"
    return evidence_scope_to_storage(raw.get("sections"), raw.get("modules"))


class CoursePackageValidator:
    def parse(self, package_bytes: bytes) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
        errors: list[dict[str, str]] = []
        try:
            zf = zipfile.ZipFile(io.BytesIO(package_bytes))
        except zipfile.BadZipFile:
            return None, [_err("package", "Package must be a valid ZIP file")]
        with zf:
            if "course.json" not in zf.namelist():
                return None, [_err("course.json", "Package is missing course.json")]
            try:
                manifest = json.loads(zf.read("course.json").decode("utf-8"))
            except json.JSONDecodeError as exc:
                return None, [_err("course.json", f"Invalid JSON: {exc.msg}")]
            except UnicodeDecodeError:
                return None, [_err("course.json", "course.json must be UTF-8 JSON")]
            if not isinstance(manifest, dict):
                return None, [_err("course.json", "course.json must contain a JSON object")]
            self._validate_manifest(zf, manifest, errors)
            return manifest, errors

    def _validate_manifest(
        self,
        zf: zipfile.ZipFile,
        manifest: dict[str, Any],
        errors: list[dict[str, str]],
    ) -> None:
        if manifest.get("format_version") != FORMAT_VERSION:
            errors.append(_err("format_version", f"Unsupported format_version; expected {FORMAT_VERSION}"))
        template = manifest.get("template")
        if not isinstance(template, dict):
            errors.append(_err("template", "Template object is required"))
        else:
            _required_str(template, "slug", "template", errors)
            _required_str(template, "title", "template", errors)

        seen_sections: set[str] = set()
        for index, section in enumerate(manifest.get("sections") or []):
            path = f"sections[{index}]"
            if not isinstance(section, dict):
                errors.append(_err(path, "Section must be an object"))
                continue
            slug = _required_str(section, "slug", path, errors)
            if slug in seen_sections:
                errors.append(_err(f"{path}.slug", "Duplicate section slug"))
            seen_sections.add(slug)

        seen_modules: set[str] = set()
        for index, module in enumerate(manifest.get("modules") or []):
            path = f"modules[{index}]"
            if not isinstance(module, dict):
                errors.append(_err(path, "Module must be an object"))
                continue
            slug = _required_str(module, "slug", path, errors)
            if slug in seen_modules:
                errors.append(_err(f"{path}.slug", "Duplicate module slug"))
            seen_modules.add(slug)
            section_slug = module.get("section_slug")
            if not section_slug:
                errors.append(_err(f"{path}.section_slug", "Module must reference a section"))
            elif section_slug not in seen_sections:
                errors.append(_err(f"{path}.section_slug", "Referenced section slug is not in this package"))

        for collection, slug_required in [
            ("materials", True),
            ("assignments", True),
            ("objectives", True),
            ("exercises", True),
        ]:
            seen: set[str] = set()
            for index, item in enumerate(manifest.get(collection) or []):
                path = f"{collection}[{index}]"
                if not isinstance(item, dict):
                    errors.append(_err(path, "Record must be an object"))
                    continue
                slug = _required_str(item, "slug", path, errors) if slug_required else ""
                if slug in seen:
                    errors.append(_err(f"{path}.slug", f"Duplicate {collection} slug"))
                seen.add(slug)
                module_slug = item.get("module_slug")
                if module_slug is not None and module_slug not in seen_modules:
                    errors.append(_err(f"{path}.module_slug", "Referenced module slug is not in this package"))

        seen_material_slugs: set[str] = set()
        for index, material in enumerate(manifest.get("materials") or []):
            if isinstance(material, dict):
                _read_text(zf, material.get("body_path"), errors)
                if isinstance(material.get("slug"), str):
                    seen_material_slugs.add(material["slug"])
        for index, assignment in enumerate(manifest.get("assignments") or []):
            if isinstance(assignment, dict):
                _read_text(zf, assignment.get("prompt_path"), errors)
                _read_text(zf, assignment.get("solution_path"), errors)
        for index, exercise in enumerate(manifest.get("exercises") or []):
            if isinstance(exercise, dict):
                _read_text(zf, exercise.get("starter_code_path"), errors)
                _read_text(zf, exercise.get("hidden_tests_path"), errors)
                _read_text(zf, exercise.get("before_script_path"), errors)
                _read_text(zf, exercise.get("reference_solution_path"), errors)
                for data_file in exercise.get("data_files") or []:
                    if isinstance(data_file, dict):
                        _read_bytes(zf, data_file.get("path"), errors)
                self._validate_exercise_kind(exercise, f"exercises[{index}]", errors)
        for obj_index, objective in enumerate(manifest.get("objectives") or []):
            if not isinstance(objective, dict):
                continue
            # Every objective must belong to a module (module → section is required).
            if not objective.get("module_slug"):
                errors.append(_err(
                    f"objectives[{obj_index}].module_slug",
                    "Objective must reference a module",
                ))
            # Every objective must carry at least one mastery criterion — its rubric.
            valid_criteria = [
                c for c in (objective.get("criteria") or [])
                if isinstance(c, dict) and (c.get("label") or "").strip()
            ]
            if not valid_criteria:
                errors.append(_err(
                    f"objectives[{obj_index}].criteria",
                    "Objective must define at least one mastery criterion",
                ))
            for s_index, summary in enumerate(objective.get("summaries") or []):
                if not isinstance(summary, dict):
                    continue
                mat_slug = summary.get("source_material_slug")
                if mat_slug and mat_slug not in seen_material_slugs:
                    errors.append(_err(
                        f"objectives[{obj_index}].summaries[{s_index}].source_material_slug",
                        f"source_material_slug {mat_slug!r} is not present in this package",
                    ))
                for sp_index, span in enumerate(summary.get("spans") or []):
                    if not isinstance(span, dict):
                        continue
                    span_slug = span.get("source_material_slug")
                    if span_slug and span_slug not in seen_material_slugs:
                        errors.append(_err(
                            f"objectives[{obj_index}].summaries[{s_index}].spans[{sp_index}].source_material_slug",
                            f"source_material_slug {span_slug!r} is not present in this package",
                        ))

    def _validate_exercise_kind(
        self,
        exercise: dict[str, Any],
        path: str,
        errors: list[dict[str, str]],
    ) -> None:
        """The authoring floor for kinds whose substance lives in their own columns.

        Mirrors what ``exercise/routes.py`` enforces when a manager saves the form.
        These are refusals rather than warnings because the resulting row is not a
        degraded exercise but an unusable one — a predict_run with no snippets has
        nothing to run, and an ai_assisted_dev with no checks can never complete
        (``all_checks_passed`` requires a non-zero total).

        This also means a package exported *before* these keys existed now fails to
        import instead of quietly producing those empty shells. That is the point:
        the fix is to re-export from the source deployment, and silently importing
        a broken exercise is how the gap went unnoticed in the first place.
        """
        kind = exercise.get("kind")
        if kind == "predict_run":
            items = [
                item for item in (exercise.get("prediction_items") or [])
                if isinstance(item, dict) and (item.get("code") or "").strip()
            ]
            if not items:
                errors.append(_err(
                    f"{path}.prediction_items",
                    "Predict-then-run exercises require at least one prediction item "
                    "with code. Re-export this course from a deployment that includes "
                    "prediction items in its packages.",
                ))
        elif kind == "ai_assisted_dev":
            if not (exercise.get("invocation_contract") or "").strip():
                errors.append(_err(
                    f"{path}.invocation_contract",
                    "AI-assisted development exercises require an invocation contract — "
                    "it is the only part of the task the persona is ever told.",
                ))
            checks = [
                check for check in (exercise.get("hidden_checks") or [])
                if isinstance(check, dict) and (check.get("code") or "").strip()
            ]
            if not checks:
                errors.append(_err(
                    f"{path}.hidden_checks",
                    "AI-assisted development exercises require at least one completion "
                    "check; with none the exercise can never be completed.",
                ))


class CoursePackageImporter:
    def __init__(
        self,
        *,
        course_repo: CourseRepository,
        exercise_repo: ExerciseRepository,
        file_store: "ExerciseFileStore | None" = None,
        image_repo=None,
    ) -> None:
        self._course_repo = course_repo
        self._exercise_repo = exercise_repo
        self._file_store = file_store
        self._image_repo = image_repo
        self._validator = CoursePackageValidator()

    async def _import_runner_images(self, manifest: dict, created: list) -> dict[str, int]:
        """Create rows for the package's images; return {slug: id} for wiring up.

        Imported images arrive as **drafts**: the package carries a Dockerfile,
        not an image, so nothing is runnable until the importing manager builds
        it on their own host. An exercise pointing at an unbuilt image falls back
        to the default at run time rather than failing, so the course is usable
        immediately and gets its real environment once the build is done.

        An image whose slug already exists is *reused, never overwritten* — a
        second course sharing an image must not reset a working build back to
        draft, or replace a Dockerfile the local manager has since edited.
        """
        image_id_by_slug: dict[str, int] = {}
        if self._image_repo is None:
            return image_id_by_slug

        # Deployment-wide slugs (unlike everything else here, which is scoped to
        # the run), so an existing one is a genuine match rather than a clash.
        for payload in manifest.get("runner_images") or []:
            slug = str(payload.get("slug") or "").strip()
            if not slug:
                continue
            existing = await self._image_repo.get_by_slug(slug)
            if existing is not None:
                image_id_by_slug[slug] = existing.id
                continue
            image = await self._image_repo.create(
                slug=slug,
                title=payload.get("title") or slug,
                dockerfile=payload.get("dockerfile") or "",
                description=payload.get("description") or "",
                packages=list(payload.get("packages") or []),
                default_mem_limit_mb=payload.get("default_mem_limit_mb"),
                # Absent in packages written before these fields existed, which
                # is the same as "not declared" — infer as before.
                platform=payload.get("platform"),
                tool_checks=list(payload.get("tool_checks") or []),
            )
            image_id_by_slug[slug] = image.id
            created.append({"kind": "runner_image", "slug": slug})

        # The built-in image is never exported (every deployment has it), but a
        # package may still reference it by slug.
        builtin = await self._image_repo.get_by_slug(BUILTIN_IMAGE_SLUG)
        if builtin is not None:
            image_id_by_slug.setdefault(BUILTIN_IMAGE_SLUG, builtin.id)
        return image_id_by_slug

    async def preview(self, package_bytes: bytes, options: ImportOptions) -> dict[str, Any]:
        manifest, errors = self._validator.parse(package_bytes)
        if manifest is None or errors:
            return {"valid": False, "errors": errors, "creates": [], "conflicts": [], "skips": []}
        return {
            "valid": True,
            "errors": [],
            **await self._build_plan(manifest, options),
            "parse_tree": self._parse_tree(manifest, options),
        }

    async def execute(self, package_bytes: bytes, options: ImportOptions) -> dict[str, Any]:
        manifest, errors = self._validator.parse(package_bytes)
        if manifest is None or errors:
            return {"valid": False, "errors": errors, "created": [], "conflicts": [], "skips": []}
        plan = await self._build_plan(manifest, options)
        if plan["conflicts"]:
            return {"valid": True, "errors": [], "created": [], **plan}
        with zipfile.ZipFile(io.BytesIO(package_bytes)) as zf:
            created = await self._import_manifest(zf, manifest, options, plan)
        return {"valid": True, "errors": [], "created": created, **plan}

    async def _build_plan(self, manifest: dict[str, Any], options: ImportOptions) -> dict[str, Any]:
        selected = set(options.selected_modules or [])
        creates: list[dict[str, str]] = []
        conflicts: list[dict[str, str]] = []
        skips: list[dict[str, str]] = []
        target_slug = options.target_slug or self._default_target_slug(manifest, options)
        existing_run = await self._course_repo.get_run_by_slug(target_slug)
        if existing_run is not None:
            conflicts.append({"kind": "course_run", "slug": target_slug, "reason": "target_run_slug_exists"})
            run_id = existing_run.id
        else:
            creates.append({"kind": "course_run", "slug": target_slug})
            run_id = None

        for module in manifest.get("modules") or []:
            slug = module["slug"]
            if selected and slug not in selected:
                skips.append({"kind": "module", "slug": slug, "reason": "not_selected"})
            else:
                creates.append({"kind": "module", "slug": slug})

        if run_id is not None:
            existing_materials = {m.slug for m in await self._course_repo.list_materials(run_id)}
            existing_assignments = {a.slug for a in await self._course_repo.list_assignments(run_id)}
            existing_objectives = {o.slug for o in await self._course_repo.list_objectives(run_id)}
            existing_exercises = {
                e.slug for e in await self._exercise_repo.list_by_course_run(run_id) if e.slug
            }
        else:
            existing_materials = existing_assignments = existing_objectives = existing_exercises = set()

        for collection, kind, existing in [
            ("materials", "material", existing_materials),
            ("assignments", "assignment", existing_assignments),
            ("objectives", "objective", existing_objectives),
            ("exercises", "exercise", existing_exercises),
        ]:
            for item in manifest.get(collection) or []:
                slug = item["slug"]
                module_slug = item.get("module_slug")
                if selected and module_slug not in selected:
                    skips.append({"kind": kind, "slug": slug, "reason": "module_not_selected"})
                elif slug in existing:
                    conflicts.append({"kind": kind, "slug": slug, "reason": "slug_exists"})
                else:
                    creates.append({"kind": kind, "slug": slug})

        return {"target_slug": target_slug, "creates": creates, "conflicts": conflicts, "skips": skips}

    def _default_target_slug(self, manifest: dict[str, Any], options: ImportOptions) -> str:
        source = (manifest.get("run") or manifest.get("template") or {}).get("slug", "imported-course")
        return source if options.mode == "fresh_template" else f"{source}-imported"

    def _parse_tree(self, manifest: dict[str, Any], options: ImportOptions) -> dict[str, Any]:
        selected = set(options.selected_modules or [])
        modules = [
            {"slug": module["slug"], "selected": not selected or module["slug"] in selected}
            for module in manifest.get("modules") or []
        ]
        return {
            "template_slug": (manifest.get("template") or {}).get("slug"),
            "run_slug": (manifest.get("run") or {}).get("slug"),
            "modules": modules,
            "counts": {
                "materials": len(manifest.get("materials") or []),
                "assignments": len(manifest.get("assignments") or []),
                "objectives": len(manifest.get("objectives") or []),
                "exercises": len(manifest.get("exercises") or []),
            },
        }

    async def _import_manifest(
        self,
        zf: zipfile.ZipFile,
        manifest: dict[str, Any],
        options: ImportOptions,
        plan: dict[str, Any],
    ) -> list[dict[str, str]]:
        created: list[dict[str, str]] = []
        template_payload = manifest["template"]
        template_slug = options.target_slug if options.mode == "fresh_template" else template_payload["slug"]
        template = await self._course_repo.get_template_by_slug(template_slug)
        if template is None:
            template = await self._course_repo.create_template(
                template_uid=_uid("template"),
                slug=template_slug,
                title=options.target_title or template_payload["title"],
                description=template_payload.get("description"),
            )
            created.append({"kind": "course_template", "slug": template.slug})

        run_payload = manifest.get("run") or {}
        run = await self._course_repo.create_run(
            run_uid=_uid("run"),
            template_id=template.id,
            slug=plan["target_slug"],
            title=options.target_title or run_payload.get("title") or template.title,
            starts_at=_shift_dt(run_payload.get("starts_at"), options.date_shift_days),
            ends_at=_shift_dt(run_payload.get("ends_at"), options.date_shift_days),
            timezone=run_payload.get("timezone") or "America/New_York",
        )
        created.append({"kind": "course_run", "slug": run.slug})

        image_id_by_slug = await self._import_runner_images(manifest, created)

        section_by_slug = {}
        for section in manifest.get("sections") or []:
            created_section = await self._course_repo.create_section(
                section_uid=_uid("section"),
                course_run_id=run.id,
                slug=section["slug"],
                title=section["title"],
                position=int(section.get("position") or 0),
                language=section.get("language") or "python",
                runner_image_id=image_id_by_slug.get(section.get("runner_image_slug")),
            )
            section_by_slug[created_section.slug] = created_section
            created.append({"kind": "section", "slug": created_section.slug})

        selected = set(options.selected_modules or [])
        module_by_slug = {}
        for module in manifest.get("modules") or []:
            if selected and module["slug"] not in selected:
                continue
            created_module = await self._course_repo.create_module(
                module_uid=_uid("module"),
                course_run_id=run.id,
                section_id=section_by_slug[module["section_slug"]].id,
                slug=module["slug"],
                title=module["title"],
                position=int(module.get("position") or 0),
                starts_at=_shift_dt(module.get("starts_at"), options.date_shift_days),
                ends_at=_shift_dt(module.get("ends_at"), options.date_shift_days),
                language=module.get("language"),
                runner_image_id=image_id_by_slug.get(module.get("runner_image_slug")),
            )
            module_by_slug[created_module.slug] = created_module
            created.append({"kind": "module", "slug": created_module.slug})

        for material in manifest.get("materials") or []:
            module_slug = material.get("module_slug")
            if selected and module_slug not in selected:
                continue
            body = _read_text(zf, material.get("body_path"), [])
            created_material = await self._course_repo.create_material(
                material_uid=_uid("material"),
                course_run_id=run.id,
                module_id=module_by_slug[module_slug].id if module_slug in module_by_slug else None,
                slug=material["slug"],
                title=material["title"],
                content_type=material.get("content_type") or "markdown",
                body=body or "",
                status=material.get("status") or "available",
                available_from=_shift_dt(material.get("available_from"), options.date_shift_days),
                available_until=_shift_dt(material.get("available_until"), options.date_shift_days),
                archived_at=_shift_dt(material.get("archived_at"), options.date_shift_days),
            )
            created.append({"kind": "material", "slug": created_material.slug})

        for assignment in manifest.get("assignments") or []:
            module_slug = assignment.get("module_slug")
            if selected and module_slug not in selected:
                continue
            created_assignment = await self._course_repo.create_assignment(
                assignment_uid=_uid("assignment"),
                course_run_id=run.id,
                module_id=module_by_slug[module_slug].id if module_slug in module_by_slug else None,
                slug=assignment["slug"],
                title=assignment["title"],
                prompt_body=_read_text(zf, assignment.get("prompt_path"), []) or "",
                solution_body=_read_text(zf, assignment.get("solution_path"), []),
                status=assignment.get("status") or "available",
                release_at=_shift_dt(assignment.get("release_at"), options.date_shift_days),
                due_at=_shift_dt(assignment.get("due_at"), options.date_shift_days),
                solution_visible_from=_shift_dt(assignment.get("solution_visible_from"), options.date_shift_days),
                pre_due_help_policy=assignment.get("pre_due_help_policy") or "",
                post_due_help_policy=assignment.get("post_due_help_policy") or "",
                archived_at=_shift_dt(assignment.get("archived_at"), options.date_shift_days),
                # Absent from packages exported before these fields existed.
                synopsis=assignment.get("synopsis") or "",
                aliases=tuple(assignment.get("aliases") or ()),
            )
            for digest in assignment.get("digests") or []:
                target = digest.get("target")
                if target not in ("prompt", "solution"):
                    continue
                await self._course_repo.create_assignment_digest(
                    assignment_id=created_assignment.id,
                    target=target,
                    overview=digest.get("overview") or "",
                    assessed_objective_slugs=list(digest.get("assessed_objective_slugs") or []),
                    sections=list(digest.get("sections") or []),
                    status=digest.get("status") or "draft",
                )
            created.append({"kind": "assignment", "slug": created_assignment.slug})

        material_by_slug = {m.slug: m for m in await self._course_repo.list_materials(run.id)}

        for objective in manifest.get("objectives") or []:
            module_slug = objective.get("module_slug")
            if selected and module_slug not in selected:
                continue
            created_objective = await self._course_repo.create_objective(
                objective_uid=_uid("objective"),
                course_run_id=run.id,
                module_id=module_by_slug[module_slug].id,
                slug=objective["slug"],
                label=objective["label"],
                description=objective.get("description"),
                source=objective.get("source") or "imported",
                status=objective.get("status") or "approved",
            )
            if objective.get("practice_excluded"):
                await self._course_repo.update_objective(
                    created_objective.id, practice_excluded=True
                )
            created.append({"kind": "objective", "slug": created_objective.slug})

            # Import criteria
            criteria_by_position: dict[int, object] = {}
            for crit in objective.get("criteria") or []:
                # Old packages predate the verb field — default it by inferring from the
                # label (falling back to ``literal``).
                verb = crit.get("verb") or infer_verb(crit.get("label") or "")
                # ``visible_to_persona`` was retired; old packages may still carry it —
                # ignore the field rather than failing the import.
                c = await self._course_repo.create_criterion(
                    created_objective.id,
                    position=int(crit["position"]),
                    label=crit["label"],
                    verb=verb,
                )
                # Preserve the original criterion_uid by updating directly
                await self._course_repo._conn.execute(
                    "UPDATE objective_mastery_criteria SET criterion_uid = ? WHERE id = ?",
                    (crit["criterion_uid"], c.id),
                )
                await self._course_repo._conn.commit()
                criteria_by_position[c.position] = c

            # Import summaries
            for s in objective.get("summaries") or []:
                mat_slug = s.get("source_material_slug")
                mat = material_by_slug.get(mat_slug) if mat_slug else None
                if mat is None:
                    # Validation already caught this; skip gracefully
                    continue
                crit_pos = s.get("criterion_position")
                criterion_id = (
                    criteria_by_position[crit_pos].id
                    if crit_pos is not None and crit_pos in criteria_by_position
                    else None
                )
                created_summary = await self._course_repo.create_summary(
                    objective_id=created_objective.id,
                    criterion_id=criterion_id,
                    summary_body=s.get("summary_body") or "",
                    source_material_id=mat.id,
                    source_anchor=s.get("source_anchor"),
                    support_status=s.get("support_status") or "weak",
                    status=s.get("status") or "draft",
                )
                # Spans carry absolute offsets into the material body, which is
                # imported verbatim — so the stored indices stay valid without
                # re-resolving the boundary quotes.
                for span in s.get("spans") or []:
                    span_mat = material_by_slug.get(span.get("source_material_slug")) or mat
                    await self._course_repo.create_span(
                        summary_id=created_summary.id,
                        source_material_id=span_mat.id,
                        start_quote=span.get("start_quote") or "",
                        end_quote=span.get("end_quote") or "",
                        span_start=int(span.get("span_start") or 0),
                        span_end=int(span.get("span_end") or 0),
                        method=span.get("method") or "exact",
                        score=float(span.get("score") or 1.0),
                        position=int(span.get("position") or 0),
                    )

        for exercise in manifest.get("exercises") or []:
            module_slug = exercise.get("module_slug")
            if selected and module_slug not in selected:
                continue
            created_exercise = await self._exercise_repo.create(
                exercise_uid=_uid("exercise"),
                slug=exercise["slug"],
                course_run_id=run.id,
                module_id=module_by_slug[module_slug].id if module_slug in module_by_slug else None,
                kind=exercise["kind"],
                title=exercise["title"],
                description=exercise.get("description"),
                manager_prompt=exercise.get("manager_prompt"),
                topics=None,
                ta_topics_json=json.dumps(exercise.get("ta_topics") or [], separators=(",", ":")),
                mode=exercise.get("mode"),
                focus=exercise.get("focus"),
                starter_code=_read_text(zf, exercise.get("starter_code_path"), []),
                starter_code_language=exercise.get("starter_code_language"),
                allow_student_reset=bool(exercise.get("allow_student_reset", True)),
                persona_names=exercise.get("persona_names"),
                status=exercise.get("status") or "available",
                available_from=_shift_dt(exercise.get("available_from"), options.date_shift_days),
                available_until=_shift_dt(exercise.get("available_until"), options.date_shift_days),
                archived_at=_shift_dt(exercise.get("archived_at"), options.date_shift_days),
                objective_ids_json=json.dumps(exercise.get("objective_ids") or [], separators=(",", ":")),
                objective_criteria_uids_json=json.dumps(
                    exercise.get("objective_criteria_uids") or {},
                    separators=(",", ":"),
                    sort_keys=True,
                ),
                completion_criterion_uids_json=json.dumps(
                    exercise.get("completion_criterion_uids") or [],
                    separators=(",", ":"),
                ),
                evidence_scope_json=_evidence_scope_json(exercise.get("evidence_scope")),
                runner_image_id=image_id_by_slug.get(exercise.get("runner_image_slug")),
                completion_criteria=exercise.get("completion_criteria"),
                hidden_tests=_read_text(zf, exercise.get("hidden_tests_path"), []),
                before_script=_read_text(zf, exercise.get("before_script_path"), []),
                run_mem_limit_mb=exercise.get("run_mem_limit_mb"),
                run_timeout_s=exercise.get("run_timeout_s"),
                # Kind-specific authoring data. Absent in packages written before
                # these keys existed, which is the same as "this kind has none" —
                # the same treatment `platform`/`tool_checks` get above. The
                # validator is what refuses an empty predict_run or ai_assisted_dev,
                # so a missing key cannot quietly become a broken exercise.
                prediction_items_json=json.dumps(
                    exercise.get("prediction_items") or [], separators=(",", ":")
                ),
                invocation_contract=exercise.get("invocation_contract"),
                decision_points_json=json.dumps(
                    exercise.get("decision_points") or [], separators=(",", ":")
                ),
                hidden_checks_json=json.dumps(
                    exercise.get("hidden_checks") or [], separators=(",", ":")
                ),
                # 0 is a *meaningful* authored value here (unlimited submissions),
                # so an absent key must fall back to the schema default rather than
                # being coerced through `or` into granting unlimited attempts.
                submission_limit=_submission_limit(exercise.get("submission_limit")),
                reference_solution=_read_text(
                    zf, exercise.get("reference_solution_path"), []
                ),
            )
            if self._file_store is not None:
                for data_file in exercise.get("data_files") or []:
                    filename = data_file.get("filename")
                    raw = _read_bytes(zf, data_file.get("path"), [])
                    if filename and raw is not None:
                        await self._file_store.add(
                            exercise_id=created_exercise.id,
                            filename=filename,
                            data=raw,
                        )
            created.append({"kind": "exercise", "slug": created_exercise.slug or ""})

        return created
