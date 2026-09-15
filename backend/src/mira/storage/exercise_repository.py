"""aiosqlite-backed ExerciseRepository."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import uuid4

import aiosqlite

from ..course.visibility import is_window_visible
from ..exercise.utils import assign_persona_names, assign_persona_names_for_ta_topics


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_exercise_uid() -> str:
    """Fresh stable external uid for an exercise (module review keys on it)."""
    return f"exercise_{uuid4().hex}"


@dataclass(frozen=True)
class Exercise:
    id: int
    kind: str
    title: str
    description: str | None
    manager_prompt: str | None
    topics: str | None
    created_at: str
    updated_at: str
    ta_topics_json: str = "[]"
    mode: str | None = None
    focus: str | None = None
    starter_code: str | None = None
    starter_code_language: str | None = None
    allow_student_reset: bool = True
    persona_names: str | None = None
    created_by_user_id: str | None = None
    target_user_id: str | None = None
    exercise_uid: str | None = None
    slug: str | None = None
    course_run_id: int | None = None
    module_id: int | None = None
    status: str = "available"
    available_from: str | None = None
    available_until: str | None = None
    archived_at: str | None = None
    objective_ids_json: str = "[]"
    objective_criteria_uids_json: str = "{}"
    # Subset of this exercise's targeted mastery criteria (a flat list of
    # criterion_uids) whose demonstration defines completion. Empty ⇒ legacy
    # free-text completion (see ``completion_criteria``); non-empty ⇒ the
    # exercise is complete when every listed criterion reaches ≥ ``partial`` in
    # this exercise's sessions, computed deterministically by the summarizer.
    completion_criterion_uids_json: str = "[]"
    completion_criteria: str | None = None
    hidden_tests: str | None = None
    # predict_run kind only: JSON list of ordered prediction items, each
    # {item_uid, language, code, question}. The runner is the answer key — no
    # expected output is stored. "[]" for every other kind.
    prediction_items_json: str = "[]"
    # ai_assisted_dev kind only. The persona is told how its tool is invoked and
    # nothing else — no brief, no checks — so `invocation_contract` is the one
    # piece of the task it may see. `decision_points_json` ({point_uid, text})
    # goes to the persona and never to the student; `hidden_checks_json`
    # ({check_uid, label, code}) goes to neither. "[]" for every other kind.
    invocation_contract: str | None = None
    decision_points_json: str = "[]"
    hidden_checks_json: str = "[]"
    # Hidden-check runs the student may spend. Probe runs against the tool are
    # never metered. 0 = unlimited.
    submission_limit: int = 3
    # The manager's own worked solution, stored so the authoring form can rerun
    # the checks against it after the exercise is reopened. Stands in for the
    # `ai_assisted_dev` tool the persona will build, or the candidate the
    # `hidden_tests` run against — one field, as no kind uses both. Manager-only,
    # like `hidden_checks_json`: it reaches neither the student nor any persona.
    reference_solution: str | None = None
    # On a course exercise promoted from a mentor-authored one, the student's
    # original it was copied from. Promotion copies rather than re-owns, so this
    # is the only link between the two: it marks the source as already adopted,
    # and names the student for whom this copy is archived on sight.
    promoted_from_exercise_id: int | None = None
    # Sections/modules (by slug) whose started objectives this exercise's
    # sessions are scored against *only when observed* — see
    # ``exercise/evidence_scope.py``. "{}" = the default: the sections of the
    # targeted objectives, or the exercise's own section when it targets none.
    evidence_scope_json: str = "{}"
    before_script: str | None = None
    run_mem_limit_mb: int | None = None
    run_timeout_s: int | None = None
    # The image this exercise's code runs in. Concrete, not inherited at run
    # time: the authoring form copies the module/section default down at save,
    # so an exercise validated against an image keeps it until someone changes
    # it deliberately. NULL = the deployment's default image.
    runner_image_id: int | None = None
    is_test_draft: bool = False
    test_draft_source_id: int | None = None


@dataclass(frozen=True)
class CustomExerciseRecord:
    exercise: Exercise
    interacted: bool


@dataclass(frozen=True)
class ExerciseVisibilityRecord:
    exercise: Exercise
    visible: bool
    reason: str


_SELECT_COLS = (
    "id, exercise_uid, slug, course_run_id, module_id,"
    " kind, title, description, manager_prompt, topics, ta_topics_json,"
    " status, available_from, available_until, archived_at, objective_ids_json,"
    " completion_criteria, hidden_tests,"
    " created_at, updated_at,"
    " mode, focus, starter_code, starter_code_language, allow_student_reset, persona_names,"
    " created_by_user_id, target_user_id, before_script,"
    " run_mem_limit_mb, run_timeout_s, is_test_draft, test_draft_source_id,"
    " objective_criteria_uids_json, completion_criterion_uids_json,"
    " prediction_items_json, runner_image_id,"
    " invocation_contract, decision_points_json, hidden_checks_json, submission_limit,"
    " reference_solution, promoted_from_exercise_id, evidence_scope_json"
)


def _row_to_exercise(row: tuple) -> Exercise:
    return Exercise(
        id=row[0],
        kind=row[5],
        title=row[6],
        description=row[7],
        manager_prompt=row[8],
        topics=row[9],
        ta_topics_json=row[10] if len(row) > 10 and row[10] is not None else "[]",
        created_at=row[18],
        updated_at=row[19],
        mode=row[20] if len(row) > 20 else None,
        focus=row[21] if len(row) > 21 else None,
        starter_code=row[22] if len(row) > 22 else None,
        starter_code_language=row[23] if len(row) > 23 else None,
        allow_student_reset=bool(row[24]) if len(row) > 24 else True,
        persona_names=row[25] if len(row) > 25 else None,
        created_by_user_id=row[26] if len(row) > 26 else None,
        target_user_id=row[27] if len(row) > 27 else None,
        exercise_uid=row[1],
        slug=row[2],
        course_run_id=row[3],
        module_id=row[4],
        status=row[11],
        available_from=row[12],
        available_until=row[13],
        archived_at=row[14],
        objective_ids_json=row[15],
        completion_criteria=row[16],
        hidden_tests=row[17],
        before_script=row[28] if len(row) > 28 else None,
        run_mem_limit_mb=row[29] if len(row) > 29 else None,
        run_timeout_s=row[30] if len(row) > 30 else None,
        is_test_draft=bool(row[31]) if len(row) > 31 and row[31] is not None else False,
        test_draft_source_id=row[32] if len(row) > 32 else None,
        objective_criteria_uids_json=(
            row[33] if len(row) > 33 and row[33] is not None else "{}"
        ),
        completion_criterion_uids_json=(
            row[34] if len(row) > 34 and row[34] is not None else "[]"
        ),
        prediction_items_json=(
            row[35] if len(row) > 35 and row[35] is not None else "[]"
        ),
        runner_image_id=row[36] if len(row) > 36 else None,
        invocation_contract=row[37] if len(row) > 37 else None,
        decision_points_json=(
            row[38] if len(row) > 38 and row[38] is not None else "[]"
        ),
        hidden_checks_json=(
            row[39] if len(row) > 39 and row[39] is not None else "[]"
        ),
        # 0 is a meaningful value here (unlimited), so only a genuinely absent
        # column may fall back to the default budget.
        submission_limit=(
            row[40] if len(row) > 40 and row[40] is not None else 3
        ),
        reference_solution=row[41] if len(row) > 41 else None,
        promoted_from_exercise_id=row[42] if len(row) > 42 else None,
        evidence_scope_json=(
            row[43] if len(row) > 43 and row[43] is not None else "{}"
        ),
    )


class ExerciseRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def create(
        self,
        *,
        kind: str,
        title: str,
        description: str | None = None,
        manager_prompt: str | None = None,
        topics: str | None = None,
        ta_topics_json: str = "[]",
        mode: str | None = None,
        focus: str | None = None,
        starter_code: str | None = None,
        starter_code_language: str | None = None,
        allow_student_reset: bool = True,
        persona_names: str | None = None,
        exercise_uid: str | None = None,
        slug: str | None = None,
        course_run_id: int | None = None,
        module_id: int | None = None,
        status: str = "available",
        available_from: str | None = None,
        available_until: str | None = None,
        archived_at: str | None = None,
        objective_ids_json: str = "[]",
        objective_criteria_uids_json: str = "{}",
        completion_criterion_uids_json: str = "[]",
        completion_criteria: str | None = None,
        hidden_tests: str | None = None,
        prediction_items_json: str = "[]",
        invocation_contract: str | None = None,
        decision_points_json: str = "[]",
        hidden_checks_json: str = "[]",
        submission_limit: int = 3,
        reference_solution: str | None = None,
        before_script: str | None = None,
        run_mem_limit_mb: int | None = None,
        run_timeout_s: int | None = None,
        runner_image_id: int | None = None,
        is_test_draft: bool = False,
        test_draft_source_id: int | None = None,
        promoted_from_exercise_id: int | None = None,
        evidence_scope_json: str = "{}",
    ) -> Exercise:
        now = _now_iso()
        # Every exercise must carry a stable external uid; the manager create route
        # never passes one, so mint it here when absent (imports supply their own).
        exercise_uid = exercise_uid or new_exercise_uid()
        async with self._conn.execute(
            "INSERT INTO exercises"
            " (exercise_uid, slug, course_run_id, module_id, kind, title, description,"
            "  manager_prompt, topics, ta_topics_json, status, available_from, available_until,"
            "  archived_at, objective_ids_json,"
            "  objective_criteria_uids_json, completion_criterion_uids_json,"
            "  completion_criteria, hidden_tests, prediction_items_json, created_at, updated_at,"
            "  mode, focus, starter_code, starter_code_language, allow_student_reset, persona_names,"
            "  before_script, run_mem_limit_mb, run_timeout_s, runner_image_id,"
            "  is_test_draft, test_draft_source_id,"
            "  invocation_contract, decision_points_json, hidden_checks_json, submission_limit,"
            "  reference_solution, promoted_from_exercise_id, evidence_scope_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                exercise_uid, slug, course_run_id, module_id, kind, title, description,
                manager_prompt, topics, ta_topics_json, status, available_from, available_until,
                archived_at, objective_ids_json,
                objective_criteria_uids_json, completion_criterion_uids_json,
                completion_criteria, hidden_tests, prediction_items_json, now, now, mode,
                focus, starter_code, starter_code_language, int(allow_student_reset),
                persona_names, before_script, run_mem_limit_mb, run_timeout_s,
                runner_image_id, int(is_test_draft), test_draft_source_id,
                invocation_contract, decision_points_json, hidden_checks_json,
                submission_limit, reference_solution, promoted_from_exercise_id,
                evidence_scope_json,
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get(row_id)
        assert result is not None
        return result

    async def create_user_exercise(
        self,
        *,
        kind: str,
        title: str,
        description: str | None = None,
        manager_prompt: str | None = None,
        topics: str | None = None,
        ta_topics_json: str = "[]",
        mode: str | None = None,
        focus: str | None = None,
        starter_code: str | None = None,
        starter_code_language: str | None = None,
        persona_names: str | None = None,
        created_by_user_id: str,
        target_user_id: str,
        objective_ids_json: str = "[]",
        completion_criteria: str | None = None,
        hidden_tests: str | None = None,
        reference_solution: str | None = None,
        before_script: str | None = None,
        runner_image_id: int | None = None,
        prediction_items_json: str = "[]",
        course_run_id: int | None = None,
        module_id: int | None = None,
    ) -> Exercise:
        """Create an exercise scoped to a specific user.

        ``course_run_id`` is what makes the exercise *scoreable*: every criterion it
        targets is resolved through the run, so a NULL one silently renders the whole
        exercise unassessable. ``module_id`` is the weaker of the two — it selects the
        runner image. Both default to None for callers with no course context.
        """
        if persona_names is None:
            if kind == "ta_office_hours":
                persona_names = assign_persona_names_for_ta_topics(ta_topics_json)
            else:
                persona_names = assign_persona_names(topics)
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO exercises"
            " (exercise_uid, kind, title, description, manager_prompt, topics, ta_topics_json,"
            "  status, objective_ids_json, completion_criteria,"
            "  hidden_tests, reference_solution, created_at, updated_at,"
            "  mode, focus, starter_code, starter_code_language, persona_names,"
            "  created_by_user_id, target_user_id, before_script, runner_image_id,"
            "  prediction_items_json, course_run_id, module_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'available', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_exercise_uid(), kind, title, description, manager_prompt, topics,
                ta_topics_json, objective_ids_json,
                completion_criteria, hidden_tests, reference_solution,
                now, now, mode, focus, starter_code,
                starter_code_language, persona_names, created_by_user_id, target_user_id,
                before_script, runner_image_id, prediction_items_json,
                course_run_id, module_id,
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get(row_id)
        assert result is not None
        return result

    async def get(self, exercise_id: int) -> Exercise | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises WHERE id = ?",
            (exercise_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_exercise(row)

    async def get_by_uid(self, exercise_uid: str) -> Exercise | None:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises WHERE exercise_uid = ?",
            (exercise_uid,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_exercise(row)

    async def title_exists_for_kind(
        self,
        *,
        kind: str,
        title: str,
        exclude_id: int | None = None,
    ) -> bool:
        normalized = title.strip().casefold()
        if exclude_id is None:
            params: tuple = (kind, normalized)
            sql = (
                "SELECT 1 FROM exercises"
                " WHERE kind = ? AND target_user_id IS NULL AND is_test_draft = 0"
                " AND lower(trim(title)) = ?"
                " LIMIT 1"
            )
        else:
            params = (kind, normalized, exclude_id)
            sql = (
                "SELECT 1 FROM exercises"
                " WHERE kind = ? AND target_user_id IS NULL AND is_test_draft = 0"
                " AND lower(trim(title)) = ? AND id != ?"
                " LIMIT 1"
            )
        async with self._conn.execute(sql, params) as cur:
            row = await cur.fetchone()
        return row is not None

    async def slug_exists_for_run(
        self,
        *,
        course_run_id: int | None,
        slug: str | None,
        exclude_id: int | None = None,
    ) -> bool:
        """Whether another real exercise in this run already owns the slug.

        Scoped exactly like the ``ux_exercises_course_run_slug`` index: test drafts
        reuse their source's slug by design, and a user-scoped exercise is not part
        of the run's package.
        """
        normalized = (slug or "").strip()
        if not normalized or course_run_id is None:
            return False
        sql = (
            "SELECT 1 FROM exercises"
            " WHERE course_run_id = ? AND slug = ?"
            " AND target_user_id IS NULL AND COALESCE(is_test_draft, 0) = 0"
        )
        params: tuple = (course_run_id, normalized)
        if exclude_id is not None:
            sql += " AND id != ?"
            params += (exclude_id,)
        async with self._conn.execute(sql + " LIMIT 1", params) as cur:
            row = await cur.fetchone()
        return row is not None

    async def list_by_kind(self, kind: str) -> list[Exercise]:
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises"
            " WHERE kind = ? AND target_user_id IS NULL AND is_test_draft = 0 ORDER BY id",
            (kind,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def list_by_module(self, module_id: int) -> list[Exercise]:
        """Every real exercise filed under a module (test drafts excluded).

        Test drafts are scratch rows holding a manager's in-progress config, so
        a bulk operation over "the module's exercises" must not touch them.
        """
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises"
            " WHERE module_id = ? AND COALESCE(is_test_draft, 0) = 0"
            " ORDER BY slug, id",
            (module_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def list_by_course_run(self, course_run_id: int) -> list[Exercise]:
        """The run's real exercises — test drafts excluded, as everywhere else.

        A test draft is a scratch copy of the exercise being edited and carries its
        slug, so anything that treats this list as "the run's content" sees the same
        slug twice. Course export did, which put two records with one slug in the
        manifest and made the package fail its own validation.
        """
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises"
            " WHERE course_run_id = ? AND target_user_id IS NULL"
            " AND COALESCE(is_test_draft, 0) = 0"
            " ORDER BY module_id, slug, id",
            (course_run_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def update(self, exercise_id: int, **fields) -> Exercise:
        allowed = {
            "title", "description", "manager_prompt", "topics", "ta_topics_json", "mode", "focus",
            "starter_code", "starter_code_language", "allow_student_reset",
            "persona_names", "exercise_uid", "slug", "course_run_id", "module_id",
            "status", "available_from", "available_until", "archived_at",
            "objective_ids_json",
            "objective_criteria_uids_json",
            "completion_criterion_uids_json",
            "completion_criteria", "hidden_tests", "prediction_items_json", "before_script",
            "run_mem_limit_mb", "run_timeout_s", "runner_image_id",
            "is_test_draft", "test_draft_source_id",
            "invocation_contract", "decision_points_json", "hidden_checks_json",
            "submission_limit", "reference_solution", "evidence_scope_json",
        }
        updates = {k: v for k, v in fields.items() if k in allowed}
        updates["updated_at"] = _now_iso()
        set_clause = ", ".join(f"{k} = ?" for k in updates)
        values = list(updates.values()) + [exercise_id]
        await self._conn.execute(
            f"UPDATE exercises SET {set_clause} WHERE id = ?",
            values,
        )
        await self._conn.commit()
        result = await self.get(exercise_id)
        assert result is not None
        return result

    async def list_available_by_kind(
        self,
        kind: str,
        *,
        now: datetime,
        user_id: str | None = None,
    ) -> list[Exercise]:
        """Return exercises currently visible through scheduled availability."""
        exercises = await self._list_for_availability(kind, user_id=user_id)
        module_dates = await self._module_date_map(exercises)
        return [
            exercise for exercise in exercises
            if is_window_visible(
                status=exercise.status,
                **self._effective_window(exercise, module_dates),
                archived_at=exercise.archived_at,
                now=now,
            )[0]
        ]

    async def list_visibility_by_kind(
        self,
        kind: str,
        *,
        now: datetime,
        user_id: str | None = None,
    ) -> list[ExerciseVisibilityRecord]:
        exercises = await self._list_for_availability(kind, user_id=user_id)
        module_dates = await self._module_date_map(exercises)
        return [
            ExerciseVisibilityRecord(
                exercise=exercise,
                visible=(visible := is_window_visible(
                    status=exercise.status,
                    **self._effective_window(exercise, module_dates),
                    archived_at=exercise.archived_at,
                    now=now,
                ))[0],
                reason=visible[1],
            )
            for exercise in exercises
        ]

    @staticmethod
    def _effective_window(
        exercise: Exercise, module_dates: dict[int, tuple[str | None, str | None]]
    ) -> dict[str, str | None]:
        """Availability window for an exercise, falling back to its module's dates.

        Per-exercise ``available_from``/``available_until`` always win; the module
        window applies only where the exercise leaves a bound unset. Assignment
        dates are unrelated and untouched.
        """
        module_start, module_end = module_dates.get(exercise.module_id, (None, None))
        return {
            "available_from": exercise.available_from or module_start,
            "available_until": exercise.available_until or module_end,
        }

    async def _module_date_map(
        self, exercises: list[Exercise]
    ) -> dict[int, tuple[str | None, str | None]]:
        """Map module_id -> (starts_at, ends_at) for the exercises' modules."""
        module_ids = {ex.module_id for ex in exercises if ex.module_id is not None}
        if not module_ids:
            return {}
        placeholders = ", ".join("?" for _ in module_ids)
        async with self._conn.execute(
            f"SELECT id, starts_at, ends_at FROM course_modules WHERE id IN ({placeholders})",
            tuple(module_ids),
        ) as cur:
            rows = await cur.fetchall()
        return {row[0]: (row[1], row[2]) for row in rows}

    async def _list_for_availability(
        self,
        kind: str,
        user_id: str | None = None,
    ) -> list[Exercise]:
        if user_id is not None:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM exercises"
                " WHERE kind = ? AND is_test_draft = 0"
                " AND (target_user_id IS NULL OR target_user_id = ?)"
                " ORDER BY target_user_id IS NOT NULL, id",
                (kind, user_id),
            ) as cur:
                rows = await cur.fetchall()
        else:
            async with self._conn.execute(
                f"SELECT {_SELECT_COLS} FROM exercises"
                " WHERE kind = ? AND target_user_id IS NULL AND is_test_draft = 0 ORDER BY id",
                (kind,),
            ) as cur:
                rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def list_test_drafts(self) -> list[Exercise]:
        """Every scratch test-draft row, for the abandoned-draft sweep."""
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises WHERE is_test_draft = 1 ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(r) for r in rows]

    async def find_test_draft_for_source(self, source_exercise_id: int) -> Exercise | None:
        """The single reusable test-draft clone for an already-saved exercise."""
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises"
            " WHERE is_test_draft = 1 AND test_draft_source_id = ?"
            " ORDER BY id LIMIT 1",
            (source_exercise_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is None:
            return None
        return _row_to_exercise(row)

    async def delete(self, exercise_id: int) -> None:
        """Delete an exercise, settling the rows that reference it first.

        Most tables pointing at ``exercises`` cascade. Two deliberately do not,
        and both have to be dealt with here rather than by each caller: a
        forgotten one is not a stale row but a ``FOREIGN KEY constraint failed``
        — a 500 from the Delete button, and a dead application when the startup
        draft sweep is the caller.

        They are settled differently because they mean different things:

        - **Learning evidence** is a student's own history. It is scored against
          objectives and criteria, which outlive the exercise that occasioned it,
          so the exercise link is detached and the evidence kept. (``exercise_id``
          is nullable for exactly this reason, and readers already bucket only
          the events that still carry one.)
        - **Hidden-test runs** are a code snapshot judged against one exercise's
          tests, and say nothing once that exercise is gone — which is why the
          column is NOT NULL. They go with it.
        """
        await self._conn.execute(
            "UPDATE learning_evidence_events SET exercise_id = NULL WHERE exercise_id = ?",
            (exercise_id,),
        )
        await self._conn.execute(
            "DELETE FROM hidden_test_runs WHERE exercise_id = ?", (exercise_id,)
        )
        # Probe runs are the same case: an experiment against *this* exercise's
        # tool, meaningless once the exercise it interrogated is gone.
        await self._conn.execute(
            "DELETE FROM probe_runs WHERE exercise_id = ?", (exercise_id,)
        )
        await self._conn.execute("DELETE FROM exercises WHERE id = ?", (exercise_id,))
        await self._conn.commit()

    async def promoted_targets_by_source(self) -> dict[int, int]:
        """``source exercise id → the course exercise promoted from it``.

        Read by the custom report so a manager can see at a glance which
        mentor-authored exercises have already been adopted, and not adopt one
        twice. Last promotion wins if an exercise was somehow promoted more than
        once — the newest copy is the live one.
        """
        async with self._conn.execute(
            "SELECT promoted_from_exercise_id, id FROM exercises"
            " WHERE promoted_from_exercise_id IS NOT NULL"
            " ORDER BY id"
        ) as cur:
            return {row[0]: row[1] for row in await cur.fetchall()}

    async def list_mentor_authored_for_run(self, course_run_id: int) -> list[Exercise]:
        """Mentor-authored exercises belonging to one course run.

        The counterpart to ``list_by_course_run``, which excludes them by design.
        Archived ones are skipped: a package carries what the course offers, and
        an exercise its own student stopped using is not a candidate for
        anybody else.
        """
        async with self._conn.execute(
            f"SELECT {_SELECT_COLS} FROM exercises"
            " WHERE course_run_id = ? AND target_user_id IS NOT NULL"
            "   AND COALESCE(is_test_draft, 0) = 0"
            "   AND status != 'archived' AND archived_at IS NULL"
            " ORDER BY id",
            (course_run_id,),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_exercise(row) for row in rows]

    async def list_all_custom_exercises(self) -> list[CustomExerciseRecord]:
        """Return all user-scoped exercises with interacted flag for manager reporting."""
        async with self._conn.execute(
            f"SELECT e.{', e.'.join(_SELECT_COLS.split(', '))},"
            " EXISTS("
            "   SELECT 1 FROM sessions s"
            "   WHERE s.exercise_id = e.id AND s.user_id = e.target_user_id AND s.archived = 0"
            " ) as interacted"
            " FROM exercises e"
            " WHERE e.target_user_id IS NOT NULL"
            " ORDER BY e.created_at DESC",
        ) as cur:
            rows = await cur.fetchall()
        result = []
        col_count = len(_SELECT_COLS.split(", "))
        for row in rows:
            exercise = _row_to_exercise(row[:col_count])
            interacted = bool(row[col_count])
            result.append(CustomExerciseRecord(exercise=exercise, interacted=interacted))
        return result
