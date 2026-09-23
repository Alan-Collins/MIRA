"""Repositories for course templates, runs, modules, materials, and assignments."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from typing import TYPE_CHECKING
from uuid import uuid4

import aiosqlite

from mira.course.verbs import DEFAULT_VERB, infer_verb, normalize_verb
from mira.course.visibility import assignment_solution_visible, is_window_visible
from mira.storage.retention import purge_conversations

if TYPE_CHECKING:
    from mira.storage.exercise_repository import Exercise, ExerciseRepository


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class CourseTemplate:
    id: int
    template_uid: str
    slug: str
    title: str
    description: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CourseRun:
    id: int
    run_uid: str
    template_id: int | None
    slug: str
    title: str
    starts_at: str | None
    ends_at: str | None
    timezone: str
    published: bool
    published_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CourseSection:
    id: int
    section_uid: str
    course_run_id: int
    slug: str
    title: str
    position: int
    created_at: str
    updated_at: str
    # Concrete default code language for exercises authored under this section.
    language: str = "python"
    # Default sandbox image for exercises authored under this section, on the
    # same copy-down rule as `language`. None = the deployment's default image.
    runner_image_id: int | None = None


@dataclass(frozen=True)
class CourseModule:
    id: int
    module_uid: str
    course_run_id: int
    section_id: int
    slug: str
    title: str
    position: int
    starts_at: str | None
    ends_at: str | None
    created_at: str
    updated_at: str
    # Optional language override; None means inherit the section's language.
    language: str | None = None
    # Optional sandbox-image override; None means inherit the section's image.
    runner_image_id: int | None = None


@dataclass(frozen=True)
class CourseMaterial:
    id: int
    material_uid: str
    course_run_id: int
    module_id: int | None
    slug: str
    title: str
    content_type: str
    body: str
    status: str
    available_from: str | None
    available_until: str | None
    archived_at: str | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CourseAssignment:
    id: int
    assignment_uid: str
    course_run_id: int
    module_id: int | None
    slug: str
    title: str
    prompt_body: str
    solution_body: str | None
    status: str
    release_at: str | None
    due_at: str | None
    solution_visible_from: str | None
    pre_due_help_policy: str
    post_due_help_policy: str
    archived_at: str | None
    created_at: str
    updated_at: str
    synopsis: str = ""
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class CourseObjective:
    id: int
    objective_uid: str
    course_run_id: int
    module_id: int | None
    slug: str
    label: str
    description: str | None
    source: str
    status: str
    practice_excluded: bool
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ObjectiveExtractionCandidate:
    id: int
    candidate_uid: str
    course_run_id: int
    module_id: int | None
    material_id: int | None
    slug: str
    label: str
    description: str | None
    criteria: list[dict]
    rationale: str | None
    status: str
    approved_objective_id: int | None
    source_material_slugs: list[str]
    audit_log_id: int | None
    created_at: str
    updated_at: str
    seed_origin: dict | None = None


@dataclass(frozen=True)
class ObjectiveSeed:
    id: int
    seed_uid: str
    course_run_id: int
    module_id: int
    kind: str  # 'objective' | 'criterion'
    label: str
    description: str | None
    parent_seed_uid: str | None  # links a criterion seed to its objective seed; NULL = unparented
    position: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class MasteryCriterion:
    id: int
    criterion_uid: str
    objective_id: int
    position: int
    label: str
    verb: str
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class ObjectiveMaterialSummary:
    id: int
    summary_uid: str
    objective_id: int
    criterion_id: int | None
    summary_body: str
    source_material_id: int
    source_anchor: str | None
    support_status: str
    status: str
    audit_log_id: int | None
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class AssignmentDigest:
    id: int
    digest_uid: str
    assignment_id: int
    target: str
    overview: str
    assessed_objective_slugs: list[str]
    sections: list[dict]
    status: str
    audit_log_id: int | None
    created_at: str
    updated_at: str
    # sha256 of the body indexed; None for digests built before it was recorded.
    source_hash: str | None = None


@dataclass(frozen=True)
class ObjectiveMaterialSpan:
    id: int
    span_uid: str
    summary_id: int
    source_material_id: int
    start_quote: str
    end_quote: str
    span_start: int
    span_end: int
    method: str
    score: float
    position: int
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class VisibilityPreviewItem:
    record: CourseMaterial | CourseAssignment
    visible: bool
    reason: str


@dataclass(frozen=True)
class CourseVisibilityPreview:
    materials: list[VisibilityPreviewItem]
    assignments: list[VisibilityPreviewItem]


@dataclass(frozen=True)
class ObjectiveCoverage:
    """One approved objective plus the manager exercises that target it."""

    objective: CourseObjective
    targeting_exercises: list["Exercise"]

    @property
    def covered(self) -> bool:
        return bool(self.targeting_exercises)

    # There is deliberately no `needs_attention` here. Whether an objective blocks
    # publishing also depends on its mastery criteria (an exercise may target the
    # objective but leave a criterion untargeted, which no student can ever master),
    # and criteria are not loaded on this dataclass. The rule lives in `course/routes.py`
    # (`_coverage_entry` / `BLOCKING_COVERAGE_STATUSES`), which has both halves.


_TEMPLATE_COLS = "id, template_uid, slug, title, description, created_at, updated_at"
_RUN_COLS = (
    "id, run_uid, template_id, slug, title, starts_at, ends_at, timezone,"
    " published, published_at, created_at, updated_at"
)
_SECTION_COLS = (
    "id, section_uid, course_run_id, slug, title, position, created_at, updated_at,"
    " language, runner_image_id"
)
_MODULE_COLS = (
    "id, module_uid, course_run_id, section_id, slug, title, position, starts_at,"
    " ends_at, created_at, updated_at, language, runner_image_id"
)
# Same columns, qualified for the section join `list_modules` uses to order by.
_MODULE_COLS_M = ", ".join(f"m.{col}" for col in _MODULE_COLS.split(", "))
_MATERIAL_COLS = (
    "id, material_uid, course_run_id, module_id, slug, title, content_type, body,"
    " status, available_from, available_until, archived_at, created_at, updated_at"
)
_ASSIGNMENT_COLS = (
    "id, assignment_uid, course_run_id, module_id, slug, title, prompt_body, solution_body,"
    " status, release_at, due_at, solution_visible_from, pre_due_help_policy,"
    " post_due_help_policy, archived_at, created_at, updated_at, synopsis, aliases_json"
)
_OBJECTIVE_COLS = (
    "id, objective_uid, course_run_id, module_id, slug, label, description,"
    " source, status, practice_excluded, created_at, updated_at"
)
_CANDIDATE_COLS = (
    "id, candidate_uid, course_run_id, module_id, material_id, slug, label,"
    " description, criteria_json, rationale, status, approved_objective_id,"
    " source_material_slugs_json, audit_log_id, created_at, updated_at, seed_origin_json"
)
_CRITERION_COLS = (
    "id, criterion_uid, objective_id, position, label,"
    " verb, created_at, updated_at"
)
_SUMMARY_COLS = (
    "id, summary_uid, objective_id, criterion_id, summary_body, source_material_id,"
    " source_anchor, support_status, status, audit_log_id, created_at, updated_at"
)


def _template(row: tuple) -> CourseTemplate:
    return CourseTemplate(*row)


def _run(row: tuple) -> CourseRun:
    return CourseRun(
        id=row[0],
        run_uid=row[1],
        template_id=row[2],
        slug=row[3],
        title=row[4],
        starts_at=row[5],
        ends_at=row[6],
        timezone=row[7],
        published=bool(row[8]),
        published_at=row[9],
        created_at=row[10],
        updated_at=row[11],
    )


def _section(row: tuple) -> CourseSection:
    return CourseSection(*row)


def _module(row: tuple) -> CourseModule:
    return CourseModule(*row)


def _material(row: tuple) -> CourseMaterial:
    return CourseMaterial(*row)


def _assignment(row: tuple) -> CourseAssignment:
    return CourseAssignment(*row[:-1], aliases=tuple(_decode_list(row[-1])))


def _criterion(row: tuple) -> MasteryCriterion:
    return MasteryCriterion(
        id=row[0],
        criterion_uid=row[1],
        objective_id=row[2],
        position=row[3],
        label=row[4],
        verb=row[5],
        created_at=row[6],
        updated_at=row[7],
    )


_SPAN_COLS = (
    "id, span_uid, summary_id, source_material_id, start_quote, end_quote,"
    " span_start, span_end, method, score, position, created_at, updated_at"
)


def _summary(row: tuple) -> ObjectiveMaterialSummary:
    return ObjectiveMaterialSummary(*row)


def _span(row: tuple) -> ObjectiveMaterialSpan:
    return ObjectiveMaterialSpan(*row)


_DIGEST_COLS = (
    "id, digest_uid, assignment_id, target, overview,"
    " assessed_objective_slugs_json, sections_json, status, audit_log_id,"
    " created_at, updated_at, source_hash"
)


def _decode_sections(value: str | None) -> list[dict]:
    if not value:
        return []
    decoded = json.loads(value)
    if not isinstance(decoded, list):
        return []
    out: list[dict] = []
    for item in decoded:
        if not isinstance(item, dict):
            continue
        out.append(
            {
                "heading": str(item.get("heading", "")),
                "treatment": str(item.get("treatment", "verbatim")),
                "content": str(item.get("content", "")),
            }
        )
    return out


def _encode_sections(value: list[dict]) -> str:
    cleaned = [
        {
            "heading": str(item.get("heading", "")),
            "treatment": str(item.get("treatment", "verbatim")),
            "content": str(item.get("content", "")),
        }
        for item in value
    ]
    return json.dumps(cleaned, separators=(",", ":"))


def _digest(row: tuple) -> AssignmentDigest:
    return AssignmentDigest(
        id=row[0],
        digest_uid=row[1],
        assignment_id=row[2],
        target=row[3],
        overview=row[4],
        assessed_objective_slugs=_decode_list(row[5]),
        sections=_decode_sections(row[6]),
        status=row[7],
        audit_log_id=row[8],
        created_at=row[9],
        updated_at=row[10],
        source_hash=row[11],
    )


def _objective(row: tuple) -> CourseObjective:
    return CourseObjective(
        id=row[0],
        objective_uid=row[1],
        course_run_id=row[2],
        module_id=row[3],
        slug=row[4],
        label=row[5],
        description=row[6],
        source=row[7],
        status=row[8],
        practice_excluded=bool(row[9]),
        created_at=row[10],
        updated_at=row[11],
    )


def _decode_list(value: str | None) -> list[str]:
    if not value:
        return []
    decoded = json.loads(value)
    if not isinstance(decoded, list):
        return []
    return [str(item) for item in decoded]


def _encode_list(value: list[str]) -> str:
    return json.dumps(value, separators=(",", ":"), sort_keys=True)


def _criterion_entry(item: dict) -> dict:
    """Keep the criterion label + verb plus optional manager-seed provenance.

    The verb is normalized to a canonical value; when absent it is inferred from the label
    (best-effort, defaulting to ``literal``) so a stored candidate criterion always carries
    a usable verb.
    """
    label = str(item.get("label", ""))
    raw_verb = item.get("verb")
    verb = normalize_verb(raw_verb) if raw_verb else infer_verb(label)
    entry: dict = {"label": label, "verb": verb}
    if item.get("seed_origin") is not None:
        entry["seed_origin"] = item["seed_origin"]
    return entry


def _decode_criteria(value: str | None) -> list[dict]:
    if not value:
        return []
    decoded = json.loads(value)
    if not isinstance(decoded, list):
        return []
    out: list[dict] = []
    for item in decoded:
        if isinstance(item, dict):
            out.append(_criterion_entry(item))
        else:
            out.append({"label": str(item)})
    return out


def _encode_criteria(value: list[dict]) -> str:
    cleaned = [_criterion_entry(item) for item in value]
    return json.dumps(cleaned, separators=(",", ":"))


_SEED_COLS = (
    "id, seed_uid, course_run_id, module_id, kind, label, description,"
    " parent_seed_uid, position, created_at, updated_at"
)


def _objective_seed(row: tuple) -> ObjectiveSeed:
    return ObjectiveSeed(
        id=row[0],
        seed_uid=row[1],
        course_run_id=row[2],
        module_id=row[3],
        kind=row[4],
        label=row[5],
        description=row[6],
        parent_seed_uid=row[7],
        position=row[8],
        created_at=row[9],
        updated_at=row[10],
    )


def _candidate(row: tuple) -> ObjectiveExtractionCandidate:
    return ObjectiveExtractionCandidate(
        id=row[0],
        candidate_uid=row[1],
        course_run_id=row[2],
        module_id=row[3],
        material_id=row[4],
        slug=row[5],
        label=row[6],
        description=row[7],
        criteria=_decode_criteria(row[8]),
        rationale=row[9],
        status=row[10],
        approved_objective_id=row[11],
        source_material_slugs=_decode_list(row[12]),
        audit_log_id=row[13],
        created_at=row[14],
        updated_at=row[15],
        seed_origin=json.loads(row[16]) if row[16] else None,
    )


class CourseRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create_template(
        self, *, template_uid: str, slug: str, title: str, description: str | None = None
    ) -> CourseTemplate:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO course_templates"
            " (template_uid, slug, title, description, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (template_uid, slug, title, description, now, now),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_template(row_id)
        assert result is not None
        return result

    async def get_template(self, template_id: int) -> CourseTemplate | None:
        return await self._fetch_one(
            f"SELECT {_TEMPLATE_COLS} FROM course_templates WHERE id = ?",
            (template_id,),
            _template,
        )

    async def get_template_by_slug(self, slug: str) -> CourseTemplate | None:
        return await self._fetch_one(
            f"SELECT {_TEMPLATE_COLS} FROM course_templates WHERE slug = ?",
            (slug,),
            _template,
        )

    async def list_templates(self) -> list[CourseTemplate]:
        return await self._fetch_all(
            f"SELECT {_TEMPLATE_COLS} FROM course_templates ORDER BY slug",
            (),
            _template,
        )

    async def update_template(self, template_id: int, **fields) -> CourseTemplate:
        return await self._update("course_templates", template_id, fields, {"slug", "title", "description"}, self.get_template)

    async def create_run(
        self,
        *,
        run_uid: str,
        template_id: int | None,
        slug: str,
        title: str,
        starts_at: str | None = None,
        ends_at: str | None = None,
        timezone: str = "America/New_York",
    ) -> CourseRun:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO course_runs"
            " (run_uid, template_id, slug, title, starts_at, ends_at, timezone, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_uid, template_id, slug, title, starts_at, ends_at, timezone, now, now),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_run(row_id)
        assert result is not None
        return result

    async def get_run(self, run_id: int) -> CourseRun | None:
        return await self._fetch_one(f"SELECT {_RUN_COLS} FROM course_runs WHERE id = ?", (run_id,), _run)

    async def get_run_by_slug(self, slug: str) -> CourseRun | None:
        return await self._fetch_one(f"SELECT {_RUN_COLS} FROM course_runs WHERE slug = ?", (slug,), _run)

    async def list_runs(self) -> list[CourseRun]:
        return await self._fetch_all(f"SELECT {_RUN_COLS} FROM course_runs ORDER BY slug", (), _run)

    async def update_run(self, run_id: int, **fields) -> CourseRun:
        return await self._update(
            "course_runs",
            run_id,
            fields,
            {"template_id", "slug", "title", "starts_at", "ends_at", "timezone", "published", "published_at"},
            self.get_run,
        )

    async def count_run_children(self, run_id: int) -> dict[str, int]:
        cur = await self._conn.execute(
            """SELECT
                 (SELECT COUNT(*) FROM course_modules     WHERE course_run_id = ?),
                 (SELECT COUNT(*) FROM course_materials   WHERE course_run_id = ?),
                 (SELECT COUNT(*) FROM course_assignments WHERE course_run_id = ?),
                 (SELECT COUNT(*) FROM course_objectives  WHERE course_run_id = ?),
                 (SELECT COUNT(*) FROM exercises          WHERE course_run_id = ?)""",
            (run_id,) * 5,
        )
        row = await cur.fetchone()
        return {
            "modules": row[0],
            "materials": row[1],
            "assignments": row[2],
            "objectives": row[3],
            "exercises": row[4],
        }

    async def exercise_ids_for_run(self, run_id: int) -> list[int]:
        """*Every* exercise row of a run, drafts and user-scoped copies included.

        Deliberately not ``ExerciseRepository.list_by_course_run``, which filters
        both of those out as "not the run's content". They are still rows, the
        delete still removes them, and their dependants (hidden-test runs, data
        files on disk) still have to be settled — filtering here would leave
        exactly the orphans this method exists to prevent.
        """
        async with self._conn.execute(
            "SELECT id FROM exercises WHERE course_run_id = ?", (run_id,)
        ) as cur:
            return [row[0] for row in await cur.fetchall()]

    async def _conv_ids_for_run(self, run_id: int) -> list[str]:
        """Conversations belonging to a run: its exercises' sessions, plus their
        descendants (a mentor popup carries no exercise_id of its own, and is only
        reachable through ``parent_conv_id``).

        Reachability, never a blanket sweep — mentor-standalone chats and code
        playground sessions have no exercise at all and belong to no run, so under
        several concurrent runs a broader rule would delete another admin's data,
        or data that is nobody's to delete.
        """
        async with self._conn.execute(
            "SELECT conv_id FROM sessions WHERE exercise_id IN"
            " (SELECT id FROM exercises WHERE course_run_id = ?)",
            (run_id,),
        ) as cur:
            conv_ids = {row[0] for row in await cur.fetchall()}
        frontier = set(conv_ids)
        while frontier:
            ph = ",".join("?" * len(frontier))
            async with self._conn.execute(
                f"SELECT conv_id FROM sessions WHERE parent_conv_id IN ({ph})",
                list(frontier),
            ) as cur:
                children = {row[0] for row in await cur.fetchall()}
            frontier = children - conv_ids
            conv_ids |= frontier
        return list(conv_ids)

    async def delete_run(self, run_id: int) -> None:
        """Delete a run and everything scoped to it, in FK-safe order.

        Scoped to *this run* at every step, because MIRA is heading for several
        concurrent runs under separate admins. Three classes of row are therefore
        left alone on purpose:

        - **course_templates** — the sharing point between runs; two runs of one
          course are the normal case, so deleting the template with a run would
          take the other run's parent with it.
        - **runner_images** — deployment-wide, expensive to rebuild, and reusable
          by any run. A run delete is not a reason to discard a built image.
        - **llm_usage** — billing/operational, not run-scoped, and spend limits are
          computed deployment-wide. ``calibration_labels`` is likewise excluded, by
          its own schema's rule that it outlives student data.

        Student learning notes with a NULL ``course_run_id`` are deployment-level
        (a "knows Rust" anchor from a mentor chat) and stay; only their dangling
        pointers into this run are cleared.
        """
        conv_ids = await self._conv_ids_for_run(run_id)

        # Conversations first: hidden_test_runs and probe_runs FK to exercises with
        # no ON DELETE clause, so the exercise delete below fails while any run
        # of either kind survives.
        await purge_conversations(self._conn, conv_ids)
        # Sessions can also reference an exercise without a conversation the purge
        # reached (a test run whose session was already archived away), so sweep
        # the remainder by exercise as ExerciseRepository.delete does.
        await self._conn.execute(
            "DELETE FROM hidden_test_runs WHERE exercise_id IN"
            " (SELECT id FROM exercises WHERE course_run_id = ?)",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM probe_runs WHERE exercise_id IN"
            " (SELECT id FROM exercises WHERE course_run_id = ?)",
            (run_id,),
        )
        # Notes scoped to this run go; deployment-level ones survive with their
        # links into the run cleared (module_id/objective_id have no ON DELETE
        # clause, so a dangling pointer would block the deletes below).
        await self._conn.execute(
            "DELETE FROM student_learning_notes WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "UPDATE student_learning_notes SET module_id = NULL"
            " WHERE module_id IN (SELECT id FROM course_modules WHERE course_run_id = ?)",
            (run_id,),
        )
        await self._conn.execute(
            "UPDATE student_learning_notes SET objective_id = NULL"
            " WHERE objective_id IN (SELECT id FROM course_objectives WHERE course_run_id = ?)",
            (run_id,),
        )
        # A per-student opt-out is meaningless once its objective is gone.
        await self._conn.execute(
            "DELETE FROM student_objective_optouts WHERE objective_id IN"
            " (SELECT id FROM course_objectives WHERE course_run_id = ?)",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM student_objective_states WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM student_criterion_states WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM learning_evidence_events WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM learning_evidence_events WHERE exercise_id IN "
            "(SELECT id FROM exercises WHERE course_run_id = ?)",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM objective_extraction_candidates WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_assignments WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_materials WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_objectives WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM exercises WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM module_review_findings WHERE review_id IN "
            "(SELECT id FROM module_reviews WHERE course_run_id = ?)",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM module_reviews WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM module_review_suppressions WHERE module_id IN "
            "(SELECT id FROM course_modules WHERE course_run_id = ?)",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_modules WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_sections WHERE course_run_id = ?",
            (run_id,),
        )
        await self._conn.execute("DELETE FROM course_runs WHERE id = ?", (run_id,))
        await self._conn.commit()

    # ------------------------------------------------------------------
    # CourseSection methods (a named, ordered group of modules within a run)
    # ------------------------------------------------------------------

    async def create_section(
        self,
        *,
        section_uid: str,
        course_run_id: int,
        slug: str,
        title: str,
        position: int = 0,
        language: str = "python",
        runner_image_id: int | None = None,
    ) -> CourseSection:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO course_sections"
            " (section_uid, course_run_id, slug, title, position, created_at, updated_at,"
            "  language, runner_image_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (section_uid, course_run_id, slug, title, position, now, now, language,
             runner_image_id),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_section(row_id)
        assert result is not None
        return result

    async def get_section(self, section_id: int) -> CourseSection | None:
        return await self._fetch_one(
            f"SELECT {_SECTION_COLS} FROM course_sections WHERE id = ?", (section_id,), _section
        )

    async def get_section_by_slug(self, course_run_id: int, slug: str) -> CourseSection | None:
        return await self._fetch_one(
            f"SELECT {_SECTION_COLS} FROM course_sections WHERE course_run_id = ? AND slug = ?",
            (course_run_id, slug),
            _section,
        )

    async def list_sections(self, course_run_id: int) -> list[CourseSection]:
        return await self._fetch_all(
            f"SELECT {_SECTION_COLS} FROM course_sections WHERE course_run_id = ? ORDER BY position, slug",
            (course_run_id,),
            _section,
        )

    async def update_section(self, section_id: int, **fields) -> CourseSection:
        return await self._update(
            "course_sections",
            section_id,
            fields,
            {"slug", "title", "position", "language", "runner_image_id"},
            self.get_section,
        )

    async def reorder_sections(
        self, course_run_id: int, section_ids_in_order: list[int]
    ) -> list[CourseSection]:
        existing = {s.id for s in await self.list_sections(course_run_id)}
        for sid in section_ids_in_order:
            if sid not in existing:
                raise ValueError(f"Section {sid} does not belong to run {course_run_id}")
        for idx, sid in enumerate(section_ids_in_order):
            await self._conn.execute(
                "UPDATE course_sections SET position = ?, updated_at = ? WHERE id = ?",
                (idx, _now_iso(), sid),
            )
        await self._conn.commit()
        return await self.list_sections(course_run_id)

    async def count_section_children(self, section_id: int) -> dict[str, int]:
        """Modules in the section plus the downstream content a delete would cascade."""
        cur = await self._conn.execute(
            """SELECT
                 (SELECT COUNT(*) FROM course_modules    WHERE section_id = ?),
                 (SELECT COUNT(*) FROM course_materials
                    WHERE module_id IN (SELECT id FROM course_modules WHERE section_id = ?)),
                 (SELECT COUNT(*) FROM course_assignments
                    WHERE module_id IN (SELECT id FROM course_modules WHERE section_id = ?)),
                 (SELECT COUNT(*) FROM course_objectives
                    WHERE module_id IN (SELECT id FROM course_modules WHERE section_id = ?)),
                 (SELECT COUNT(*) FROM exercises
                    WHERE module_id IN (SELECT id FROM course_modules WHERE section_id = ?))""",
            (section_id,) * 5,
        )
        row = await cur.fetchone()
        return {
            "modules": row[0],
            "materials": row[1],
            "assignments": row[2],
            "objectives": row[3],
            "exercises": row[4],
        }

    async def delete_section(self, section_id: int) -> None:
        """Hard cascade: delete every member module (which cascades its own children),
        then the section row. Mirrors the destructive delete_run / delete_module pattern."""
        async with self._conn.execute(
            "SELECT id FROM course_modules WHERE section_id = ?", (section_id,)
        ) as cur:
            module_ids = [r[0] for r in await cur.fetchall()]
        for module_id in module_ids:
            await self.delete_module(module_id)
        await self._conn.execute("DELETE FROM course_sections WHERE id = ?", (section_id,))
        await self._conn.commit()

    async def create_module(
        self,
        *,
        module_uid: str,
        course_run_id: int,
        section_id: int,
        slug: str,
        title: str,
        position: int = 0,
        starts_at: str | None = None,
        ends_at: str | None = None,
        language: str | None = None,
        runner_image_id: int | None = None,
    ) -> CourseModule:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO course_modules"
            " (module_uid, course_run_id, section_id, slug, title, position, starts_at,"
            "  ends_at, created_at, updated_at, language, runner_image_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (module_uid, course_run_id, section_id, slug, title, position, starts_at,
             ends_at, now, now, language, runner_image_id),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_module(row_id)
        assert result is not None
        return result

    async def get_module(self, module_id: int) -> CourseModule | None:
        return await self._fetch_one(f"SELECT {_MODULE_COLS} FROM course_modules WHERE id = ?", (module_id,), _module)

    async def get_module_by_slug(self, course_run_id: int, slug: str) -> CourseModule | None:
        return await self._fetch_one(
            f"SELECT {_MODULE_COLS} FROM course_modules WHERE course_run_id = ? AND slug = ?",
            (course_run_id, slug),
            _module,
        )

    async def list_modules(self, course_run_id: int) -> list[CourseModule]:
        """Modules grouped by section, in each section's own order.

        ``position`` is per-section, so ordering the flat list by it alone
        interleaves the sections ("Bash 1", "Python 1", "Bash 2", ...). Sections
        lead in the same order `list_sections` reports; within a section, module
        position decides, with `id` (creation order) as a stable tiebreak. Titles
        and slugs never enter the ordering.
        """
        return await self._fetch_all(
            f"SELECT {_MODULE_COLS_M} FROM course_modules m"
            " JOIN course_sections s ON s.id = m.section_id"
            " WHERE m.course_run_id = ?"
            " ORDER BY s.position, s.slug, m.position, m.id",
            (course_run_id,),
            _module,
        )

    async def update_module(self, module_id: int, **fields) -> CourseModule:
        return await self._update(
            "course_modules",
            module_id,
            fields,
            {
                "section_id", "slug", "title", "position", "starts_at", "ends_at",
                "language", "runner_image_id",
            },
            self.get_module,
        )

    async def count_module_children(self, module_id: int) -> dict[str, int]:
        cur = await self._conn.execute(
            """SELECT
                 (SELECT COUNT(*) FROM course_materials   WHERE module_id = ?),
                 (SELECT COUNT(*) FROM course_assignments WHERE module_id = ?),
                 (SELECT COUNT(*) FROM course_objectives  WHERE module_id = ?),
                 (SELECT COUNT(*) FROM exercises          WHERE module_id = ?)""",
            (module_id,) * 4,
        )
        row = await cur.fetchone()
        return {
            "materials": row[0],
            "assignments": row[1],
            "objectives": row[2],
            "exercises": row[3],
        }

    async def delete_module(self, module_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM student_objective_states WHERE objective_id IN "
            "(SELECT id FROM course_objectives WHERE module_id = ?)",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM learning_evidence_events WHERE objective_id IN "
            "(SELECT id FROM course_objectives WHERE module_id = ?)",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM learning_evidence_events WHERE exercise_id IN "
            "(SELECT id FROM exercises WHERE module_id = ?)",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM objective_extraction_candidates WHERE material_id IN "
            "(SELECT id FROM course_materials WHERE module_id = ?)",
            (module_id,),
        )
        await self._conn.execute(
            "UPDATE objective_extraction_candidates SET approved_objective_id = NULL "
            "WHERE approved_objective_id IN "
            "(SELECT id FROM course_objectives WHERE module_id = ?)",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM objective_extraction_candidates WHERE module_id = ?",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_assignments WHERE module_id = ?",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_materials WHERE module_id = ?",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM course_objectives WHERE module_id = ?",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM exercises WHERE module_id = ?",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM module_review_findings WHERE review_id IN "
            "(SELECT id FROM module_reviews WHERE module_id = ?)",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM module_reviews WHERE module_id = ?",
            (module_id,),
        )
        await self._conn.execute(
            "DELETE FROM module_review_suppressions WHERE module_id = ?",
            (module_id,),
        )
        await self._conn.execute("DELETE FROM course_modules WHERE id = ?", (module_id,))
        await self._conn.commit()

    async def create_material(
        self,
        *,
        material_uid: str,
        course_run_id: int,
        module_id: int | None,
        slug: str,
        title: str,
        content_type: str,
        body: str,
        status: str = "available",
        available_from: str | None = None,
        available_until: str | None = None,
        archived_at: str | None = None,
    ) -> CourseMaterial:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO course_materials"
            " (material_uid, course_run_id, module_id, slug, title, content_type, body,"
            " status, available_from, available_until, archived_at, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                material_uid,
                course_run_id,
                module_id,
                slug,
                title,
                content_type,
                body,
                status,
                available_from,
                available_until,
                archived_at,
                now,
                now,
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_material(row_id)
        assert result is not None
        return result

    async def get_material(self, material_id: int) -> CourseMaterial | None:
        return await self._fetch_one(f"SELECT {_MATERIAL_COLS} FROM course_materials WHERE id = ?", (material_id,), _material)

    async def get_material_by_slug(self, course_run_id: int, slug: str) -> CourseMaterial | None:
        return await self._fetch_one(
            f"SELECT {_MATERIAL_COLS} FROM course_materials WHERE course_run_id = ? AND slug = ?",
            (course_run_id, slug),
            _material,
        )

    async def get_material_by_uid(self, material_uid: str) -> CourseMaterial | None:
        return await self._fetch_one(
            f"SELECT {_MATERIAL_COLS} FROM course_materials WHERE material_uid = ?",
            (material_uid,),
            _material,
        )

    async def list_materials(self, course_run_id: int) -> list[CourseMaterial]:
        return await self._fetch_all(
            f"SELECT {_MATERIAL_COLS} FROM course_materials WHERE course_run_id = ? ORDER BY slug",
            (course_run_id,),
            _material,
        )

    async def update_material(self, material_id: int, **fields) -> CourseMaterial:
        return await self._update(
            "course_materials",
            material_id,
            fields,
            {
                "module_id",
                "slug",
                "title",
                "content_type",
                "body",
                "status",
                "available_from",
                "available_until",
                "archived_at",
            },
            self.get_material,
        )

    async def delete_material(self, material_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM objective_extraction_candidates WHERE material_id = ?",
            (material_id,),
        )
        await self._conn.execute("DELETE FROM course_materials WHERE id = ?", (material_id,))
        await self._conn.commit()

    async def create_assignment(
        self,
        *,
        assignment_uid: str,
        course_run_id: int,
        module_id: int | None,
        slug: str,
        title: str,
        prompt_body: str,
        solution_body: str | None = None,
        status: str = "available",
        release_at: str | None = None,
        due_at: str | None = None,
        solution_visible_from: str | None = None,
        pre_due_help_policy: str = "",
        post_due_help_policy: str = "",
        archived_at: str | None = None,
        synopsis: str = "",
        aliases: tuple[str, ...] | list[str] = (),
    ) -> CourseAssignment:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO course_assignments"
            " (assignment_uid, course_run_id, module_id, slug, title, prompt_body, solution_body,"
            " status, release_at, due_at, solution_visible_from, pre_due_help_policy,"
            " post_due_help_policy, archived_at, created_at, updated_at, synopsis, aliases_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                assignment_uid,
                course_run_id,
                module_id,
                slug,
                title,
                prompt_body,
                solution_body,
                status,
                release_at,
                due_at,
                solution_visible_from,
                pre_due_help_policy,
                post_due_help_policy,
                archived_at,
                now,
                now,
                synopsis,
                _encode_list(list(aliases)),
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_assignment(row_id)
        assert result is not None
        return result

    async def get_assignment(self, assignment_id: int) -> CourseAssignment | None:
        return await self._fetch_one(f"SELECT {_ASSIGNMENT_COLS} FROM course_assignments WHERE id = ?", (assignment_id,), _assignment)

    async def get_assignment_by_slug(self, course_run_id: int, slug: str) -> CourseAssignment | None:
        return await self._fetch_one(
            f"SELECT {_ASSIGNMENT_COLS} FROM course_assignments WHERE course_run_id = ? AND slug = ?",
            (course_run_id, slug),
            _assignment,
        )

    async def get_assignment_for_student(self, assignment_id: int, *, now: datetime) -> CourseAssignment | None:
        assignment = await self.get_assignment(assignment_id)
        if assignment is None:
            return None
        if assignment_solution_visible(assignment.solution_visible_from, now):
            return assignment
        return replace(assignment, solution_body=None)

    async def list_assignments(self, course_run_id: int) -> list[CourseAssignment]:
        return await self._fetch_all(
            f"SELECT {_ASSIGNMENT_COLS} FROM course_assignments WHERE course_run_id = ? ORDER BY slug",
            (course_run_id,),
            _assignment,
        )

    async def update_assignment(self, assignment_id: int, **fields) -> CourseAssignment:
        if "aliases" in fields:
            fields["aliases_json"] = _encode_list(list(fields.pop("aliases") or []))
        return await self._update(
            "course_assignments",
            assignment_id,
            fields,
            {
                "module_id",
                "slug",
                "title",
                "prompt_body",
                "solution_body",
                "status",
                "release_at",
                "due_at",
                "solution_visible_from",
                "pre_due_help_policy",
                "post_due_help_policy",
                "archived_at",
                "synopsis",
                "aliases_json",
            },
            self.get_assignment,
        )

    async def delete_assignment(self, assignment_id: int) -> None:
        await self._conn.execute("DELETE FROM course_assignments WHERE id = ?", (assignment_id,))
        await self._conn.commit()

    async def create_objective(
        self,
        *,
        objective_uid: str,
        course_run_id: int,
        module_id: int,
        slug: str,
        label: str,
        description: str | None = None,
        source: str = "manual",
        status: str = "approved",
    ) -> CourseObjective:
        now = _now_iso()
        try:
            async with self._conn.execute(
                "INSERT INTO course_objectives"
                " (objective_uid, course_run_id, module_id, slug, label, description,"
                " source, status, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    objective_uid,
                    course_run_id,
                    module_id,
                    slug,
                    label,
                    description,
                    source,
                    status,
                    now,
                    now,
                ),
            ) as cur:
                row_id = cur.lastrowid
            await self._conn.commit()
        except aiosqlite.IntegrityError:
            # Roll back the failed write so the shared connection does not keep an
            # open transaction holding a lock after the caller handles the error.
            await self._conn.rollback()
            raise
        result = await self.get_objective(row_id)
        assert result is not None
        return result

    async def get_objective(self, objective_id: int) -> CourseObjective | None:
        return await self._fetch_one(f"SELECT {_OBJECTIVE_COLS} FROM course_objectives WHERE id = ?", (objective_id,), _objective)

    async def get_objective_by_slug(self, course_run_id: int, slug: str) -> CourseObjective | None:
        return await self._fetch_one(
            f"SELECT {_OBJECTIVE_COLS} FROM course_objectives WHERE course_run_id = ? AND slug = ?",
            (course_run_id, slug),
            _objective,
        )

    async def list_objectives(self, course_run_id: int) -> list[CourseObjective]:
        return await self._fetch_all(
            f"SELECT {_OBJECTIVE_COLS} FROM course_objectives WHERE course_run_id = ? ORDER BY slug",
            (course_run_id,),
            _objective,
        )

    async def objective_coverage(
        self, course_run_id: int, *, exercise_repo: "ExerciseRepository"
    ) -> list[ObjectiveCoverage]:
        """Per approved objective, the live manager exercises that target its slug.

        Only manager (non user-scoped) exercises count — ``list_by_course_run`` already
        excludes ``target_user_id`` rows. Archived exercises are ignored, as are
        test-draft clones (a manager test-run copies an exercise, including its
        objective slugs; counting the copy would list every exercise twice).
        """
        objectives = [
            o for o in await self.list_objectives(course_run_id) if o.status == "approved"
        ]
        exercises = [
            ex
            for ex in await exercise_repo.list_by_course_run(course_run_id)
            if ex.status != "archived" and ex.archived_at is None and not ex.is_test_draft
        ]
        by_slug: dict[str, list[Exercise]] = {}
        for ex in exercises:
            for slug in _decode_list(ex.objective_ids_json):
                by_slug.setdefault(slug, []).append(ex)
        return [
            ObjectiveCoverage(objective=obj, targeting_exercises=by_slug.get(obj.slug, []))
            for obj in objectives
        ]

    async def update_objective(self, objective_id: int, **fields) -> CourseObjective:
        return await self._update(
            "course_objectives",
            objective_id,
            fields,
            {"module_id", "slug", "label", "description", "source", "status", "practice_excluded"},
            self.get_objective,
        )

    async def delete_objective(self, objective_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM student_objective_states WHERE objective_id = ?",
            (objective_id,),
        )
        await self._conn.execute(
            "DELETE FROM learning_evidence_events WHERE objective_id = ?",
            (objective_id,),
        )
        await self._conn.execute(
            "UPDATE objective_extraction_candidates SET approved_objective_id = NULL "
            "WHERE approved_objective_id = ?",
            (objective_id,),
        )
        await self._conn.execute("DELETE FROM course_objectives WHERE id = ?", (objective_id,))
        await self._conn.commit()

    async def create_objective_candidate(
        self,
        *,
        candidate_uid: str,
        course_run_id: int,
        module_id: int | None,
        slug: str,
        label: str,
        description: str | None = None,
        criteria: list[dict] | None = None,
        rationale: str | None = None,
        source_material_slugs: list[str] | None = None,
        material_id: int | None = None,
        status: str = "pending",
        approved_objective_id: int | None = None,
        audit_log_id: int | None = None,
        seed_origin: dict | None = None,
    ) -> ObjectiveExtractionCandidate:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO objective_extraction_candidates"
            " (candidate_uid, course_run_id, module_id, material_id, slug, label,"
            " description, criteria_json, rationale, status, approved_objective_id,"
            " source_material_slugs_json, audit_log_id, created_at, updated_at, seed_origin_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                candidate_uid,
                course_run_id,
                module_id,
                material_id,
                slug,
                label,
                description,
                _encode_criteria(criteria or []),
                rationale,
                status,
                approved_objective_id,
                _encode_list(source_material_slugs or []),
                audit_log_id,
                now,
                now,
                json.dumps(seed_origin) if seed_origin is not None else None,
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_objective_candidate(row_id)
        assert result is not None
        return result

    async def get_objective_candidate(self, candidate_id: int) -> ObjectiveExtractionCandidate | None:
        return await self._fetch_one(
            f"SELECT {_CANDIDATE_COLS} FROM objective_extraction_candidates WHERE id = ?",
            (candidate_id,),
            _candidate,
        )

    async def list_objective_candidates(
        self,
        *,
        course_run_id: int,
        module_id: int | None = None,
    ) -> list[ObjectiveExtractionCandidate]:
        if module_id is None:
            return await self._fetch_all(
                f"SELECT {_CANDIDATE_COLS} FROM objective_extraction_candidates"
                " WHERE course_run_id = ? ORDER BY created_at, id",
                (course_run_id,),
                _candidate,
            )
        return await self._fetch_all(
            f"SELECT {_CANDIDATE_COLS} FROM objective_extraction_candidates"
            " WHERE course_run_id = ? AND module_id = ? ORDER BY created_at, id",
            (course_run_id, module_id),
            _candidate,
        )

    async def update_objective_candidate(
        self, candidate_id: int, **fields
    ) -> ObjectiveExtractionCandidate:
        encoded_fields = dict(fields)
        if "criteria" in encoded_fields:
            encoded_fields["criteria_json"] = _encode_criteria(
                encoded_fields.pop("criteria") or []
            )
        if "source_material_slugs" in encoded_fields:
            encoded_fields["source_material_slugs_json"] = _encode_list(
                encoded_fields.pop("source_material_slugs") or []
            )
        return await self._update(
            "objective_extraction_candidates",
            candidate_id,
            encoded_fields,
            {
                "module_id",
                "material_id",
                "slug",
                "label",
                "description",
                "criteria_json",
                "rationale",
                "status",
                "approved_objective_id",
                "source_material_slugs_json",
                "audit_log_id",
            },
            self.get_objective_candidate,
        )

    async def preview_visibility(self, course_run_id: int, *, now: datetime) -> CourseVisibilityPreview:
        materials = []
        for material in await self.list_materials(course_run_id):
            visible, reason = is_window_visible(
                status=material.status,
                available_from=material.available_from,
                available_until=material.available_until,
                archived_at=material.archived_at,
                now=now,
            )
            materials.append(VisibilityPreviewItem(record=material, visible=visible, reason=reason))
        assignments = []
        for assignment in await self.list_assignments(course_run_id):
            visible, reason = is_window_visible(
                status=assignment.status,
                available_from=assignment.release_at,
                available_until=None,
                archived_at=assignment.archived_at,
                now=now,
            )
            assignments.append(VisibilityPreviewItem(record=assignment, visible=visible, reason=reason))
        return CourseVisibilityPreview(materials=materials, assignments=assignments)

    async def _update(self, table: str, row_id: int, fields: dict, allowed: set[str], getter):
        updates = {key: value for key, value in fields.items() if key in allowed}
        updates["updated_at"] = _now_iso()
        set_clause = ", ".join(f"{key} = ?" for key in updates)
        values = list(updates.values()) + [row_id]
        try:
            await self._conn.execute(f"UPDATE {table} SET {set_clause} WHERE id = ?", values)
            await self._conn.commit()
        except aiosqlite.IntegrityError:
            # Roll back the failed write so the shared connection does not keep an
            # open transaction holding a lock after the caller handles the error.
            await self._conn.rollback()
            raise
        result = await getter(row_id)
        assert result is not None
        return result

    # ------------------------------------------------------------------
    # MasteryCriterion methods
    # ------------------------------------------------------------------

    async def create_criterion(
        self,
        objective_id: int,
        *,
        position: int,
        label: str,
        verb: str = DEFAULT_VERB,
    ) -> MasteryCriterion:
        now = _now_iso()
        criterion_uid = f"crit_{uuid4().hex}"
        async with self._conn.execute(
            "INSERT INTO objective_mastery_criteria"
            " (criterion_uid, objective_id, position, label, verb,"
            "  created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (criterion_uid, objective_id, position, label, normalize_verb(verb),
             now, now),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_criterion(row_id)
        assert result is not None
        return result

    async def get_criterion(self, criterion_id: int) -> MasteryCriterion | None:
        return await self._fetch_one(
            f"SELECT {_CRITERION_COLS} FROM objective_mastery_criteria WHERE id = ?",
            (criterion_id,),
            _criterion,
        )

    async def get_criterion_by_uid(self, criterion_uid: str) -> MasteryCriterion | None:
        return await self._fetch_one(
            f"SELECT {_CRITERION_COLS} FROM objective_mastery_criteria WHERE criterion_uid = ?",
            (criterion_uid,),
            _criterion,
        )

    async def list_criteria_for_objective(self, objective_id: int) -> list[MasteryCriterion]:
        return await self._fetch_all(
            f"SELECT {_CRITERION_COLS} FROM objective_mastery_criteria"
            " WHERE objective_id = ? ORDER BY position",
            (objective_id,),
            _criterion,
        )

    async def update_criterion(
        self,
        criterion_id: int,
        *,
        label: str | None = None,
        position: int | None = None,
        verb: str | None = None,
    ) -> MasteryCriterion:
        fields: dict = {}
        if label is not None:
            fields["label"] = label
        if position is not None:
            fields["position"] = position
        if verb is not None:
            fields["verb"] = normalize_verb(verb)
        return await self._update(
            "objective_mastery_criteria",
            criterion_id,
            fields,
            {"label", "position", "verb"},
            self.get_criterion,
        )

    async def user_ids_with_criterion_evidence(
        self, criterion_ids: list[int]
    ) -> list[str]:
        """Students holding evidence against any of these criteria.

        Call it *before* deleting them: it is the set whose cached objective roll-up
        goes stale the moment the evidence is purged.
        """
        if not criterion_ids:
            return []
        placeholders = ",".join("?" for _ in criterion_ids)
        async with self._conn.execute(
            "SELECT DISTINCT user_id FROM learning_evidence_events"
            f" WHERE criterion_id IN ({placeholders})",
            tuple(criterion_ids),
        ) as cur:
            rows = await cur.fetchall()
        return [str(row[0]) for row in rows]

    async def delete_criterion(self, criterion_id: int) -> None:
        """Delete a criterion and the evidence recorded against it.

        The evidence has to go with it, for two independent reasons. Mechanically,
        ``learning_evidence_events.criterion_id`` is a plain FK with no ``ON DELETE``
        and foreign keys are enforced, so leaving the rows makes the delete raise.
        Substantively, a manager deletes a criterion because it should never have been
        assessed — keeping evidence against a rubric line that no longer exists gives a
        student a row they can never move, and an open ``misconception`` tagged to it
        would pin the whole objective below mastery permanently.

        A ``misconception_resolved`` event copies the ``criterion_id`` of the
        misconception it resolves, so both halves of a pair are always tagged alike and
        this can never strand a resolution (which would silently re-open its target).

        ``student_learning_notes`` and ``objective_material_summaries`` null their
        reference and survive, since neither is rubric scoring. The caller still has to
        re-settle the objective's cached roll-up — see
        ``LearningStateService.resettle_objective``.

        Order matters: both state tables carry a ``latest_evidence_event_id`` FK, so the
        rows pointing at the doomed events have to go (or let go) before the events do.
        Relying on the criterion cascade alone is not enough — it fires only on the last
        statement, by which time the event delete has already been rejected.
        """
        await self._conn.execute(
            "DELETE FROM student_criterion_states WHERE criterion_id = ?", (criterion_id,)
        )
        for table in ("student_objective_states", "student_criterion_states"):
            await self._conn.execute(
                f"UPDATE {table} SET latest_evidence_event_id = NULL"
                " WHERE latest_evidence_event_id IN"
                " (SELECT id FROM learning_evidence_events WHERE criterion_id = ?)",
                (criterion_id,),
            )
        await self._conn.execute(
            "DELETE FROM learning_evidence_events WHERE criterion_id = ?", (criterion_id,)
        )
        await self._conn.execute(
            "DELETE FROM objective_mastery_criteria WHERE id = ?", (criterion_id,)
        )
        await self._conn.commit()

    async def reorder_criteria(
        self, objective_id: int, criterion_ids_in_order: list[int]
    ) -> list[MasteryCriterion]:
        existing = await self.list_criteria_for_objective(objective_id)
        existing_ids = {c.id for c in existing}
        for cid in criterion_ids_in_order:
            if cid not in existing_ids:
                raise ValueError(
                    f"Criterion {cid} does not belong to objective {objective_id}"
                )
        # Use negative sentinel positions to avoid UNIQUE (objective_id, position) violations
        # during the two-phase update.
        for idx, cid in enumerate(criterion_ids_in_order):
            await self._conn.execute(
                "UPDATE objective_mastery_criteria SET position = ? WHERE id = ?",
                (-(idx + 1), cid),
            )
        for idx, cid in enumerate(criterion_ids_in_order):
            await self._conn.execute(
                "UPDATE objective_mastery_criteria SET position = ?, updated_at = ? WHERE id = ?",
                (idx, _now_iso(), cid),
            )
        await self._conn.commit()
        return await self.list_criteria_for_objective(objective_id)

    # ------------------------------------------------------------------
    # ObjectiveMaterialSummary methods
    # ------------------------------------------------------------------

    async def create_summary(
        self,
        *,
        objective_id: int,
        criterion_id: int | None = None,
        summary_body: str,
        source_material_id: int,
        source_anchor: str | None = None,
        support_status: str,
        status: str = "draft",
        audit_log_id: int | None = None,
    ) -> ObjectiveMaterialSummary:
        now = _now_iso()
        summary_uid = f"sum_{uuid4().hex}"
        async with self._conn.execute(
            "INSERT INTO objective_material_summaries"
            " (summary_uid, objective_id, criterion_id, summary_body, source_material_id,"
            "  source_anchor, support_status, status, audit_log_id, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (summary_uid, objective_id, criterion_id, summary_body, source_material_id,
             source_anchor, support_status, status, audit_log_id, now, now),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_summary(row_id)
        assert result is not None
        return result

    async def get_summary(self, summary_id: int) -> ObjectiveMaterialSummary | None:
        return await self._fetch_one(
            f"SELECT {_SUMMARY_COLS} FROM objective_material_summaries WHERE id = ?",
            (summary_id,),
            _summary,
        )

    async def get_summary_by_uid(self, summary_uid: str) -> ObjectiveMaterialSummary | None:
        return await self._fetch_one(
            f"SELECT {_SUMMARY_COLS} FROM objective_material_summaries WHERE summary_uid = ?",
            (summary_uid,),
            _summary,
        )

    async def list_summaries_for_objective(
        self, objective_id: int
    ) -> list[ObjectiveMaterialSummary]:
        return await self._fetch_all(
            f"SELECT {_SUMMARY_COLS} FROM objective_material_summaries"
            " WHERE objective_id = ? ORDER BY id",
            (objective_id,),
            _summary,
        )

    async def list_summaries_for_criterion(
        self, criterion_id: int
    ) -> list[ObjectiveMaterialSummary]:
        return await self._fetch_all(
            f"SELECT {_SUMMARY_COLS} FROM objective_material_summaries"
            " WHERE criterion_id = ? ORDER BY id",
            (criterion_id,),
            _summary,
        )

    async def list_flagged_summaries(self, course_run_id: int) -> list[ObjectiveMaterialSummary]:
        cols = ", ".join(f"s.{c.strip()}" for c in _SUMMARY_COLS.split(","))
        return await self._fetch_all(
            f"SELECT {cols}"
            " FROM objective_material_summaries s"
            " JOIN course_objectives o ON o.id = s.objective_id"
            " WHERE s.status = 'flagged' AND o.course_run_id = ?"
            " ORDER BY s.id",
            (course_run_id,),
            _summary,
        )

    async def update_summary(
        self,
        summary_id: int,
        *,
        summary_body: str | None = None,
        source_anchor: str | None = None,
        support_status: str | None = None,
        status: str | None = None,
    ) -> ObjectiveMaterialSummary:
        fields: dict = {}
        if summary_body is not None:
            fields["summary_body"] = summary_body
        if source_anchor is not None:
            fields["source_anchor"] = source_anchor
        if support_status is not None:
            fields["support_status"] = support_status
        if status is not None:
            fields["status"] = status
        return await self._update(
            "objective_material_summaries",
            summary_id,
            fields,
            {"summary_body", "source_anchor", "support_status", "status"},
            self.get_summary,
        )

    async def delete_summary(self, summary_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM objective_material_summaries WHERE id = ?", (summary_id,)
        )
        await self._conn.commit()

    # -- Objective material spans -------------------------------------------

    async def create_span(
        self,
        *,
        summary_id: int,
        source_material_id: int,
        start_quote: str,
        end_quote: str,
        span_start: int,
        span_end: int,
        method: str,
        score: float,
        position: int = 0,
    ) -> ObjectiveMaterialSpan:
        now = _now_iso()
        span_uid = f"span_{uuid4().hex}"
        async with self._conn.execute(
            "INSERT INTO objective_material_spans"
            " (span_uid, summary_id, source_material_id, start_quote, end_quote,"
            "  span_start, span_end, method, score, position, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (span_uid, summary_id, source_material_id, start_quote, end_quote,
             span_start, span_end, method, score, position, now, now),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_span(row_id)
        assert result is not None
        return result

    async def get_span(self, span_id: int) -> ObjectiveMaterialSpan | None:
        return await self._fetch_one(
            f"SELECT {_SPAN_COLS} FROM objective_material_spans WHERE id = ?",
            (span_id,),
            _span,
        )

    async def list_spans_for_summary(self, summary_id: int) -> list[ObjectiveMaterialSpan]:
        return await self._fetch_all(
            f"SELECT {_SPAN_COLS} FROM objective_material_spans"
            " WHERE summary_id = ? ORDER BY position, id",
            (summary_id,),
            _span,
        )

    async def list_spans_for_objective(self, objective_id: int) -> list[ObjectiveMaterialSpan]:
        cols = ", ".join(f"sp.{c.strip()}" for c in _SPAN_COLS.split(","))
        return await self._fetch_all(
            f"SELECT {cols}"
            " FROM objective_material_spans sp"
            " JOIN objective_material_summaries s ON s.id = sp.summary_id"
            " WHERE s.objective_id = ? ORDER BY sp.summary_id, sp.position, sp.id",
            (objective_id,),
            _span,
        )

    async def delete_span(self, span_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM objective_material_spans WHERE id = ?", (span_id,)
        )
        await self._conn.commit()

    # -- Objective seeds (manager must-cover inputs to extraction) -----------

    async def create_objective_seed(
        self,
        *,
        seed_uid: str,
        course_run_id: int,
        module_id: int,
        kind: str,
        label: str,
        description: str | None = None,
        parent_seed_uid: str | None = None,
        position: int = 0,
    ) -> ObjectiveSeed:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO objective_seeds"
            " (seed_uid, course_run_id, module_id, kind, label, description,"
            " parent_seed_uid, position, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                seed_uid,
                course_run_id,
                module_id,
                kind,
                label,
                description,
                parent_seed_uid,
                position,
                now,
                now,
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_objective_seed(row_id)
        assert result is not None
        return result

    async def get_objective_seed(self, seed_id: int) -> ObjectiveSeed | None:
        return await self._fetch_one(
            f"SELECT {_SEED_COLS} FROM objective_seeds WHERE id = ?",
            (seed_id,),
            _objective_seed,
        )

    async def list_objective_seeds(self, *, module_id: int) -> list[ObjectiveSeed]:
        return await self._fetch_all(
            f"SELECT {_SEED_COLS} FROM objective_seeds"
            " WHERE module_id = ? ORDER BY position, id",
            (module_id,),
            _objective_seed,
        )

    async def delete_objective_seed(self, seed_id: int) -> None:
        await self._conn.execute("DELETE FROM objective_seeds WHERE id = ?", (seed_id,))
        await self._conn.commit()

    async def replace_objective_seeds(
        self, *, course_run_id: int, module_id: int, rows: list[dict]
    ) -> list[ObjectiveSeed]:
        """Replace all of a module's seeds with the provided flat rows in one transaction.

        Each row needs ``seed_uid``, ``kind``, ``label`` and may carry ``description``,
        ``parent_seed_uid`` and ``position`` (the caller assigns uids / linkage / order).
        """
        now = _now_iso()
        await self._conn.execute(
            "DELETE FROM objective_seeds WHERE module_id = ?", (module_id,)
        )
        for row in rows:
            await self._conn.execute(
                "INSERT INTO objective_seeds"
                " (seed_uid, course_run_id, module_id, kind, label, description,"
                " parent_seed_uid, position, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    row["seed_uid"],
                    course_run_id,
                    module_id,
                    row["kind"],
                    row["label"],
                    row.get("description"),
                    row.get("parent_seed_uid"),
                    row.get("position", 0),
                    now,
                    now,
                ),
            )
        await self._conn.commit()
        return await self.list_objective_seeds(module_id=module_id)

    # -- Assignment digests -------------------------------------------------

    async def create_assignment_digest(
        self,
        *,
        assignment_id: int,
        target: str,
        overview: str,
        assessed_objective_slugs: list[str],
        sections: list[dict],
        status: str = "draft",
        audit_log_id: int | None = None,
        source_hash: str | None = None,
    ) -> AssignmentDigest:
        """Insert a digest, replacing any existing one for the same (assignment, target)."""
        await self._conn.execute(
            "DELETE FROM assignment_digests WHERE assignment_id = ? AND target = ?",
            (assignment_id, target),
        )
        now = _now_iso()
        digest_uid = f"digest_{uuid4().hex}"
        async with self._conn.execute(
            "INSERT INTO assignment_digests"
            " (digest_uid, assignment_id, target, overview, assessed_objective_slugs_json,"
            "  sections_json, status, audit_log_id, created_at, updated_at, source_hash)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (digest_uid, assignment_id, target, overview,
             _encode_list(assessed_objective_slugs), _encode_sections(sections),
             status, audit_log_id, now, now, source_hash),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_assignment_digest_by_id(row_id)
        assert result is not None
        return result

    async def get_assignment_digest_by_id(self, digest_id: int) -> AssignmentDigest | None:
        return await self._fetch_one(
            f"SELECT {_DIGEST_COLS} FROM assignment_digests WHERE id = ?",
            (digest_id,),
            _digest,
        )

    async def get_assignment_digest(
        self, assignment_id: int, target: str
    ) -> AssignmentDigest | None:
        return await self._fetch_one(
            f"SELECT {_DIGEST_COLS} FROM assignment_digests"
            " WHERE assignment_id = ? AND target = ?",
            (assignment_id, target),
            _digest,
        )

    async def get_assignment_digest_by_uid(self, digest_uid: str) -> AssignmentDigest | None:
        return await self._fetch_one(
            f"SELECT {_DIGEST_COLS} FROM assignment_digests WHERE digest_uid = ?",
            (digest_uid,),
            _digest,
        )

    async def list_assignment_digests(self, assignment_id: int) -> list[AssignmentDigest]:
        return await self._fetch_all(
            f"SELECT {_DIGEST_COLS} FROM assignment_digests"
            " WHERE assignment_id = ? ORDER BY target",
            (assignment_id,),
            _digest,
        )

    async def update_assignment_digest(
        self,
        digest_id: int,
        *,
        overview: str | None = None,
        assessed_objective_slugs: list[str] | None = None,
        sections: list[dict] | None = None,
        status: str | None = None,
    ) -> AssignmentDigest:
        fields: dict = {}
        if overview is not None:
            fields["overview"] = overview
        if assessed_objective_slugs is not None:
            fields["assessed_objective_slugs_json"] = _encode_list(assessed_objective_slugs)
        if sections is not None:
            fields["sections_json"] = _encode_sections(sections)
        if status is not None:
            fields["status"] = status
        return await self._update(
            "assignment_digests",
            digest_id,
            fields,
            {"overview", "assessed_objective_slugs_json", "sections_json", "status"},
            self.get_assignment_digest_by_id,
        )

    async def delete_assignment_digest_for_target(self, assignment_id: int, target: str) -> None:
        await self._conn.execute(
            "DELETE FROM assignment_digests WHERE assignment_id = ? AND target = ?",
            (assignment_id, target),
        )
        await self._conn.commit()

    async def delete_assignment_digest(self, digest_id: int) -> None:
        await self._conn.execute(
            "DELETE FROM assignment_digests WHERE id = ?", (digest_id,)
        )
        await self._conn.commit()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _fetch_one(self, sql: str, params: tuple, mapper):
        async with self._conn.execute(sql, params) as cur:
            row = await cur.fetchone()
        return mapper(row) if row is not None else None

    async def _fetch_all(self, sql: str, params: tuple, mapper):
        async with self._conn.execute(sql, params) as cur:
            rows = await cur.fetchall()
        return [mapper(row) for row in rows]
