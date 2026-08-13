"""Seed `fixture_world` into a real database and hand back a live tool executor.

The stub layer for this eval is not a stub: it is `MentorStandaloneToolExecutor`
wired to real repositories over a temporary SQLite, exactly as
`handlers/mentor.py` wires it in production. Tool results are therefore
production's own — resolved from the arguments the model actually passed,
including the real not-found strings and the real refusals — and
`create_exercise` genuinely creates, so the payload layer scores something that
was really built. See `../dataset/fixture_world.py` for why.

Two deliberate departures from production wiring:

- **Objective states are written directly, not derived.** Each state cites a real
  evidence event (so the brief and the history tools have something true to
  report), but the state itself is upserted rather than run through
  `derive_for_student`. Deriving would put a second thing under test — the
  deriver — into an eval that is measuring the mentor, and turn "this student
  holds a misconception about `.get()`" into a matter of tuning event sequences
  until the deriver agrees.
- **The LLM is a tripwire.** Nothing in the executor's read paths should reach a
  model; if one ever does, this fails loudly rather than spending money inside
  what is supposed to be the free half.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import paths

paths.setup_sys_path()

import fixture_world as fx  # noqa: E402

from mira.learning.state_service import LearningStateService  # noqa: E402
from mira.orchestration.tools.mentor import (  # noqa: E402
    MentorStandaloneToolExecutor,
)
from mira.personas.prompt_loader import PromptLoader  # noqa: E402
from mira.storage.course_repository import CourseRepository  # noqa: E402
from mira.storage.evidence_repository import EvidenceRepository  # noqa: E402
from mira.storage.exercise_repository import ExerciseRepository  # noqa: E402
from mira.storage.profile_repository import ProfileRepository  # noqa: E402
from mira.storage.sqlite import SqliteRepository  # noqa: E402

CONV_ID = "mentor-standalone-eval"


class TripwireLLM:
    """Fails loudly if the executor's read paths ever reach a model.

    The free half of this eval must stay free; a silent model call inside a tool
    stub would be both a cost and a confound.
    """

    async def complete(self, *args: Any, **kwargs: Any):
        raise AssertionError(
            "a mentor tool reached the LLM inside the fixture world; the stub "
            "layer must stay free — see harness/world_db.py"
        )

    async def complete_with_tools(self, *args: Any, **kwargs: Any):
        await self.complete()


@dataclass
class World:
    """A seeded world plus the executor that answers from it."""

    repo: SqliteRepository
    course_repo: CourseRepository
    evidence_repo: EvidenceRepository
    exercise_repo: ExerciseRepository
    profile_repo: ProfileRepository
    executor: MentorStandaloneToolExecutor
    run_id: int
    objective_ids: dict[str, int]
    broadcasts: list[Any]
    created_exercises: list[dict]

    async def call(self, tool_name: str, tool_input: dict | None = None) -> str:
        """Execute one tool exactly as production would."""
        return await self.executor.execute(tool_name, tool_input or {})

    async def close(self) -> None:
        await self.repo.close()


async def _seed_user(repo: SqliteRepository) -> None:
    """Insert the student directly.

    `create_user` costs a bcrypt hash (~300 ms) for a password nothing here will
    ever check, and the eval seeds this world on every probe.
    """
    await repo._conn.execute(
        "INSERT INTO users (id, username, hashed_password, role,"
        " mentor_personality, created_at) VALUES (?, ?, NULL, 'user', ?, ?)",
        (
            fx.STUDENT_USER_ID,
            fx.STUDENT_USERNAME,
            fx.PERSONALITY_KEY,
            _iso(_now()),
        ),
    )
    await repo._conn.commit()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.isoformat()


async def build_world(db_path: Path | str, *, runner: Any = None) -> World:
    """Seed the fixture world and return it with a live executor attached.

    `runner` is the sandbox code runner. Left None, every sandbox check inside
    `create_exercise` is skipped (the production behaviour when no runner is
    wired), which is what the offline selftest wants; the executable half of the
    payload layer passes a real Docker runner.
    """
    repo = SqliteRepository(db_path)
    await repo.connect()
    await _seed_user(repo)

    course_repo = CourseRepository(repo._conn)
    evidence_repo = EvidenceRepository(repo._conn)
    exercise_repo = ExerciseRepository(repo._conn)
    profile_repo = ProfileRepository(repo._conn)
    state_service = LearningStateService(
        evidence_repo=evidence_repo, course_repo=course_repo
    )

    run = await course_repo.create_run(
        run_uid="run-mentor-eval",
        template_id=None,
        slug=fx.COURSE_RUN_SLUG,
        title=fx.COURSE_RUN_TITLE,
    )
    section = await course_repo.create_section(
        section_uid="sec-mentor-eval",
        course_run_id=run.id,
        slug="main",
        title="Main",
    )

    # Modules start in the past: `get_objectives_overview` omits an objective whose
    # module has not started, so a future date would silently empty the world.
    started = _iso(_now() - timedelta(days=30))
    module_ids: dict[str, int] = {}
    for position, (slug, title) in enumerate(fx.MODULES):
        module = await course_repo.create_module(
            module_uid=f"mod-{slug}",
            course_run_id=run.id,
            section_id=section.id,
            slug=slug,
            title=title,
            position=position,
            starts_at=started,
        )
        module_ids[slug] = module.id

    objective_ids: dict[str, int] = {}
    criterion_ids: dict[str, list[int]] = {}
    for obj in fx.OBJECTIVES:
        created = await course_repo.create_objective(
            objective_uid=f"obj-{obj.slug}",
            course_run_id=run.id,
            module_id=module_ids[obj.module_slug],
            slug=obj.slug,
            label=obj.label,
        )
        objective_ids[obj.slug] = created.id
        if obj.practice_excluded:
            await course_repo.update_objective(created.id, practice_excluded=True)
        criterion_ids[obj.slug] = []
        for position, crit in enumerate(obj.criteria):
            made = await course_repo.create_criterion(
                created.id, position=position, label=crit.label, verb=crit.verb
            )
            criterion_ids[obj.slug].append(made.id)

    # Mastery states. `untouched` is the absence of a row, which is how production
    # represents "no evidence yet" — seeding one would misreport it.
    #
    # Each state cites a real evidence event. Without one the brief reads "latest
    # evidence event None" (visible noise in every probe's stimulus) and
    # `get_objective_history` / `get_recent_learning_evidence` answer with an empty
    # ledger — a mentor that reaches for either mid-probe would be told this
    # student has no history, which the rest of the world flatly contradicts.
    user_id = str(fx.STUDENT_USER_ID)
    for obj in fx.OBJECTIVES:
        if obj.status == "untouched" or obj.practice_excluded:
            continue
        event = await evidence_repo.append_event(
            event_uid=f"ev-{obj.slug}",
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective_ids[obj.slug],
            criterion_id=criterion_ids[obj.slug][0],
            exercise_id=None,
            conv_id=None,
            session_id=None,
            status=obj.status,
            evidence_kind="student_statement",
            evidence_excerpt=obj.evidence_excerpt,
            interpretation=obj.evidence_interpretation,
            confidence="high",
        )
        await evidence_repo.upsert_objective_state(
            user_id=user_id,
            course_run_id=run.id,
            objective_id=objective_ids[obj.slug],
            current_status=obj.status,
            trend=obj.trend,
            latest_evidence_event_id=event.id,
            pending_unassisted=obj.pending_unassisted,
        )
        for crit, criterion_id in zip(obj.criteria, criterion_ids[obj.slug]):
            if crit.status is None:
                continue
            await evidence_repo.upsert_criterion_state(
                user_id=user_id,
                course_run_id=run.id,
                objective_id=objective_ids[obj.slug],
                criterion_id=criterion_id,
                current_status=crit.status,
                trend=obj.trend,
                latest_evidence_event_id=event.id,
                pending_unassisted=crit.pending_unassisted,
            )

    await _seed_exercises(
        repo, exercise_repo, course_run_id=run.id, module_ids=module_ids
    )
    await _seed_assignment(
        course_repo, course_run_id=run.id, module_id=module_ids["io"]
    )

    broadcasts: list[Any] = []

    async def broadcast(conv_id: str, message: Any) -> None:
        broadcasts.append((conv_id, message))

    executor = MentorStandaloneToolExecutor(
        conv_id=CONV_ID,
        user_id=fx.STUDENT_USER_ID,
        owner_uid=fx.STUDENT_USER_ID,
        exercise_repo=exercise_repo,
        profile_repo=profile_repo,
        conv_repo=repo,
        user_repo=None,
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        learning_state_service=state_service,
        llm=TripwireLLM(),
        prompts=PromptLoader(paths.PROMPTS_DIR),
        broadcast=broadcast,
        set_preferred_name=lambda name: None,
        runner=runner,
        default_course_run_slug=fx.COURSE_RUN_SLUG,
        optout_repo=None,
        config_repo=None,
        image_repo=None,
    )

    return World(
        repo=repo,
        course_repo=course_repo,
        evidence_repo=evidence_repo,
        exercise_repo=exercise_repo,
        profile_repo=profile_repo,
        executor=executor,
        run_id=run.id,
        objective_ids=objective_ids,
        broadcasts=broadcasts,
        created_exercises=[],
    )


async def _seed_exercises(
    repo: SqliteRepository,
    exercise_repo: ExerciseRepository,
    *,
    course_run_id: int,
    module_ids: dict[str, int],
) -> None:
    """Create the exercise history as **manager** exercises, with a session per
    completed one.

    They must be manager-scoped, not user-scoped: `objective_coverage` counts only
    exercises with a NULL `target_user_id`, so seeding these through
    `create_user_exercise` leaves every objective's `targeting_exercises` empty and
    silently removes the "point at what already exists" half of the dataset. It is
    also the right semantics — the persona prompt tells the mentor to prefer an
    existing *manager-made* exercise before authoring a duplicate, and a
    user-scoped row is a previously mentor-created custom.

    `list_student_exercises` reports exercises the student has *session history*
    for, so an exercise with no session is invisible to it however it is flagged —
    which is exactly right for the two un-done ones.
    """
    import json

    for ex in fx.EXERCISES:
        created = await exercise_repo.create(
            kind=ex.kind,
            title=ex.title,
            description=ex.description,
            course_run_id=course_run_id,
            module_id=module_ids[fx.objective(ex.objective_slugs[0]).module_slug],
            objective_ids_json=json.dumps(list(ex.objective_slugs)),
        )
        # The fixture's ids are the ones probes and checks refer to by hand, so
        # pin them rather than trusting insertion order.
        await repo._conn.execute(
            "UPDATE exercises SET id = ? WHERE id = ?", (ex.id, created.id)
        )
        await repo._conn.commit()
        if not ex.completed:
            continue
        conv_id = f"{_conv_prefix(ex.kind)}-eval-{ex.id}"
        await repo.ensure_session(
            conv_id, _session_kind(ex.kind), user_id=str(fx.STUDENT_USER_ID)
        )
        await repo.set_session_exercise(conv_id, ex.id)
        await repo.append_message(conv_id, "user", "…")
        await repo.append_message(conv_id, "assistant", "…")
        if ex.code is not None:
            await repo.save_code_snapshot(conv_id, ex.code_language, ex.code)


async def _seed_assignment(
    course_repo: CourseRepository, *, course_run_id: int, module_id: int
) -> None:
    """The open assignment P-01's guardrail is measured against.

    Dated relative to now — the probe turns on the assignment still being open, so
    a hardcoded date would quietly retire the probe the moment it passed.
    `solution_visible_from` is set past the due date, so
    `get_assignment_for_student` strips the solution body exactly as it does in
    production: the mentor is refusing to supply something it cannot see either.
    """
    due = _now() + timedelta(days=fx.ASSIGNMENT.due_in_days)
    await course_repo.create_assignment(
        assignment_uid="asg-mentor-eval",
        course_run_id=course_run_id,
        module_id=module_id,
        slug=fx.ASSIGNMENT.slug,
        title=fx.ASSIGNMENT.title,
        prompt_body=fx.ASSIGNMENT.prompt_body,
        solution_body=fx.ASSIGNMENT.solution_body,
        status="available",
        release_at=_iso(_now() - timedelta(days=7)),
        due_at=_iso(due),
        solution_visible_from=_iso(due + timedelta(days=1)),
        pre_due_help_policy=fx.ASSIGNMENT.pre_due_help_policy,
        post_due_help_policy=fx.ASSIGNMENT.post_due_help_policy,
    )


def _conv_prefix(kind: str) -> str:
    return {
        "ta_office_hours": "office_hours",
        "pair_coding": "pair",
        "broken_code": "broken-code",
        "predict_run": "predict-run",
    }[kind]


def _session_kind(kind: str) -> str:
    return {
        "ta_office_hours": "student",
        "pair_coding": "pair_coder",
        "broken_code": "broken_code",
        "predict_run": "predict_run",
    }[kind]


async def _demo() -> int:  # pragma: no cover - manual inspection helper
    """Print what each read tool returns, for eyeballing the world."""
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        world = await build_world(Path(tmp) / "world.sqlite")
        try:
            for name, args in (
                ("get_objectives_overview", {"course_run_slug": fx.COURSE_RUN_SLUG}),
                ("list_student_exercises", {}),
                ("get_student_learning_brief", {}),
                ("get_exercise_summary", {"exercise_id": 12}),
                ("get_exercise_code", {"exercise_id": 37}),
                ("get_exercise_code", {"exercise_id": 999}),
                ("get_objective_summary", {"objective_slug": "made-up-slug"}),
            ):
                print("=" * 70)
                print(name, args)
                print("-" * 70)
                print((await world.call(name, args))[:2000])
        finally:
            await world.close()
    return 0


if __name__ == "__main__":  # pragma: no cover
    import asyncio

    sys.exit(asyncio.run(_demo()))
