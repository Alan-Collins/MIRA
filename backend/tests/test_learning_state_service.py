from __future__ import annotations

from pathlib import Path

import pytest

from .conftest import seed_users
from mira.learning.state_service import LearningStateService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository, LearningEvidenceEvent
from mira.storage.sqlite import SqliteRepository

_SOURCE_JSON_UNSET = object()


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    await seed_users(repo._conn, (1, "alice"), (2, "bob"))
    try:
        yield repo
    finally:
        await repo.close()


@pytest.fixture
def course_repo(sqlite_repo: SqliteRepository) -> CourseRepository:
    return CourseRepository(sqlite_repo._conn)


@pytest.fixture
def evidence_repo(sqlite_repo: SqliteRepository) -> EvidenceRepository:
    return EvidenceRepository(sqlite_repo._conn)


@pytest.fixture
def service(
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> LearningStateService:
    return LearningStateService(evidence_repo=evidence_repo, course_repo=course_repo)


async def _seed_objective(
    course_repo: CourseRepository, slug: str = "tuples", *, with_criterion: bool = True
):
    """Seed a run + objective, by default with a single mastery criterion.

    Every objective must carry >=1 criterion, and evidence is scored per-criterion.
    ``_event`` auto-attaches criterion-less calls to this criterion, so the many
    single-stream tests below exercise the objective roll-up through one criterion.
    ``with_criterion=False`` lets ``_seed_objective_with_criteria`` add its own.
    """
    run = await course_repo.create_run(
        run_uid=f"run-{slug}",
        template_id=None,
        slug=f"cs1-{slug}",
        title="CS1",
    )
    objective = await course_repo.create_objective(
        objective_uid=f"obj-{slug}",
        course_run_id=run.id,
        module_id=None,
        slug=slug,
        label=f"{slug.title()} Objective",
    )
    if with_criterion:
        await course_repo.create_criterion(
            objective.id, position=0, label=f"Demonstrates {slug}"
        )
    return run, objective


async def _event(
    repo: EvidenceRepository,
    *,
    uid: str,
    user_id: str,
    run_id: int,
    objective_id: int | None,
    status: str,
    criterion_id: int | None = None,
    resolves_event_uid: str | None = None,
    confidence: str = "high",
    source_json=None,
):
    # Default a criterion-less event to the objective's first criterion: every
    # objective now has a rubric and evidence is scored per criterion. (A
    # misconception is partitioned out by status, so its criterion tag is moot.)
    if criterion_id is None and objective_id is not None:
        async with repo._conn.execute(
            "SELECT id FROM objective_mastery_criteria"
            " WHERE objective_id = ? ORDER BY position LIMIT 1",
            (objective_id,),
        ) as cur:
            row = await cur.fetchone()
        if row is not None:
            criterion_id = row[0]
    return await repo.append_event(
        event_uid=uid,
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective_id,
        criterion_id=criterion_id,
        exercise_id=None,
        conv_id=f"conv-{uid}",
        session_id=f"session-{uid}",
        status=status,
        evidence_kind="student_statement",
        evidence_excerpt=f"evidence {status}",
        interpretation=f"interpreted as {status}",
        confidence=confidence,
        resolves_event_uid=resolves_event_uid,
        source_json=source_json,
    )


def _learning_event(
    *,
    event_id: int,
    status: str,
    source_json=_SOURCE_JSON_UNSET,
    created_at: str = "2026-01-01T00:00:00",
    confidence: str = "medium",
) -> LearningEvidenceEvent:
    return LearningEvidenceEvent(
        id=event_id,
        event_uid=f"ev{event_id}",
        user_id=1,
        course_run_id=1,
        objective_id=10,
        criterion_id=None,
        exercise_id=None,
        conv_id=f"mentor-{event_id}",
        session_id="s1",
        status=status,
        evidence_kind="student_statement",
        evidence_excerpt=f"evidence {status}",
        interpretation=f"interpreted as {status}",
        confidence=confidence,
        source_json={} if source_json is _SOURCE_JSON_UNSET else source_json,
        created_at=created_at,
    )


async def test_student_course_run_slugs_resolves_distinct_runs(
    service: LearningStateService,
    course_repo: CourseRepository,
    evidence_repo: EvidenceRepository,
) -> None:
    """The student's course-run slugs are derived from their evidence events,
    deduplicated and ordered, so the standalone mentor never has to guess a slug."""
    run_a, obj_a = await _seed_objective(course_repo, slug="tuples")
    run_b, obj_b = await _seed_objective(course_repo, slug="loops")
    await _event(evidence_repo, uid="e1", user_id="2", run_id=run_a.id, objective_id=obj_a.id, status="partial")
    await _event(evidence_repo, uid="e2", user_id="2", run_id=run_a.id, objective_id=obj_a.id, status="mastered")
    await _event(evidence_repo, uid="e3", user_id="2", run_id=run_b.id, objective_id=obj_b.id, status="partial")
    # A different student's run must not leak into bob's result.
    await _event(evidence_repo, uid="e4", user_id="1", run_id=run_a.id, objective_id=obj_a.id, status="partial")

    slugs = await service.student_course_run_slugs(user_id="2")

    assert slugs == ["cs1-tuples", "cs1-loops"]


async def test_student_course_run_slugs_empty_when_no_evidence(
    service: LearningStateService,
) -> None:
    assert await service.student_course_run_slugs(user_id="2") == []


async def test_popup_mastered_caps_at_partial(service: LearningStateService) -> None:
    """A single mastered event tagged mentor_popup yields current_status='partial'."""
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json={"assistance_context": "mentor_popup"},
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "partial"


async def test_unassisted_mastered_after_popup_assisted_promotes(
    service: LearningStateService,
) -> None:
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json={"assistance_context": "mentor_popup"},
            created_at="2026-01-01T00:00:00",
        ),
        _learning_event(
            event_id=2,
            status="mastered",
            source_json={},
            created_at="2026-01-02T00:00:00",
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "mastered"
    assert derived.mastered_at == "2026-01-02T00:00:00"


async def test_popup_assisted_mastered_does_not_downgrade_already_mastered(
    service: LearningStateService,
) -> None:
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json={},
            created_at="2026-01-01T00:00:00",
        ),
        _learning_event(
            event_id=2,
            status="mastered",
            source_json={"assistance_context": "mentor_popup"},
            created_at="2026-01-02T00:00:00",
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "mastered"
    assert derived.mastered_at == "2026-01-01T00:00:00"


async def test_popup_assisted_misconception_downgrades_from_mastered(
    service: LearningStateService,
) -> None:
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json={},
            created_at="2026-01-01T00:00:00",
        ),
        _learning_event(
            event_id=2,
            status="misconception",
            source_json={"assistance_context": "mentor_popup"},
            created_at="2026-01-02T00:00:00",
            # High confidence clears the regression veto so mastery is unseated.
            confidence="high",
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "misconception"


async def test_popup_assisted_partial_fires_normally(
    service: LearningStateService,
) -> None:
    events = [
        _learning_event(
            event_id=1,
            status="partial",
            source_json={"assistance_context": "mentor_popup"},
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "partial"


async def test_popup_assisted_mastered_promotes_from_not_observed_to_partial(
    service: LearningStateService,
) -> None:
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json={"assistance_context": "mentor_popup"},
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "partial"
    # First meaningful observation of this objective → `new`, not a direction.
    assert derived.trend == "new"


async def test_guided_mentor_standalone_mastered_caps_at_partial(
    service: LearningStateService,
) -> None:
    """A guided mentor-standalone session is assisted, so mastery caps at partial."""
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json={"assistance_context": "mentor_standalone"},
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "partial"


async def test_unassisted_mastered_after_mentor_standalone_promotes(
    service: LearningStateService,
) -> None:
    """Later unassisted mastery reinforces a guided mentor-standalone demonstration."""
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json={"assistance_context": "mentor_standalone"},
            created_at="2026-01-01T00:00:00",
        ),
        _learning_event(
            event_id=2,
            status="mastered",
            source_json={},
            created_at="2026-01-02T00:00:00",
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "mastered"


@pytest.mark.parametrize("source_json", [None, "legacy-source"])
async def test_legacy_non_dict_source_json_mastery_is_unassisted(
    service: LearningStateService,
    source_json,
) -> None:
    events = [
        _learning_event(
            event_id=1,
            status="mastered",
            source_json=source_json,
        ),
    ]

    derived = service.derive_objective(
        user_id=1,
        course_run_id=1,
        objective_id=10,
        events=events,
    )

    assert derived.current_status == "mastered"


async def test_derivation_improves_from_struggling_to_mastered(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="struggling")
    mastered = await _event(evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered")

    states = await service.derive_for_student(user_id=1)

    assert len(states) == 1
    assert states[0].current_status == "mastered"
    assert states[0].trend == "improving"
    assert states[0].latest_evidence_event_id == mastered.id
    assert states[0].mastered_at == mastered.created_at


async def test_regression_only_occurs_after_prior_mastery(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    struggling = await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="struggling")

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "struggling"
    # First observation of this objective is `new`, not `improving` — there is no
    # prior state to have improved from.
    assert states[0].trend == "new"
    assert states[0].latest_evidence_event_id == struggling.id
    assert states[0].regressed_at is None

    mastered = await _event(evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered")
    misconception = await _event(evidence_repo, uid="ev-3", user_id=1, run_id=run.id, objective_id=objective.id, status="misconception")

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "misconception"
    assert states[0].trend == "regression"
    assert states[0].latest_evidence_event_id == misconception.id
    assert states[0].mastered_at == mastered.created_at
    assert states[0].regressed_at == misconception.created_at


async def test_no_evidence_and_insufficient_evidence_do_not_downgrade(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    mastered = await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered")
    await _event(evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="insufficient_evidence")
    await _event(evidence_repo, uid="ev-3", user_id=1, run_id=run.id, objective_id=objective.id, status="not_observed")

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "mastered"
    assert states[0].latest_evidence_event_id == mastered.id


async def test_partial_after_mastered_does_not_downgrade(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A `partial` is a weaker, non-contradictory positive; it must not unseat mastery.

    A student who independently demonstrated a criterion (mastered) and later only
    engages with it partially (e.g. directs the AI to write the code in navigator mode,
    or discusses it in a mentor chat) has not lost the skill. Mastery stays sticky;
    only contradictory evidence (misconception / struggling) regresses it.
    """
    run, objective = await _seed_objective(course_repo)
    mastered = await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered"
    )
    await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="partial"
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "mastered"
    assert states[0].trend == "stable"
    assert states[0].mastered_at == mastered.created_at
    assert states[0].regressed_at is None


async def test_struggling_after_mastered_still_regresses(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """Stickiness against `partial` must not weaken the genuine regression path."""
    run, objective = await _seed_objective(course_repo)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered"
    )
    struggling = await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="struggling"
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "struggling"
    assert states[0].trend == "regression"
    assert states[0].regressed_at == struggling.created_at


async def test_declining_without_prior_mastery_is_not_regression(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A drop that never reached mastery is `declining`, reserving `regression`."""
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="partial")
    await _event(evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="struggling")

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "struggling"
    assert states[0].trend == "declining"
    assert states[0].regressed_at is None


@pytest.mark.parametrize("weak_confidence", ["low", "medium"])
async def test_regression_veto_below_confidence_floor_retains_mastery(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
    weak_confidence: str,
) -> None:
    """A low-/medium-confidence `struggling` does not regress an established mastery.

    (A `misconception` never rides this criterion-stream path — it is partitioned to
    the objective-level ledger overlay, which the veto deliberately leaves unchanged.)
    """
    run, objective = await _seed_objective(course_repo)
    mastered = await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id,
        status="mastered",
    )
    await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id,
        status="struggling", confidence=weak_confidence,
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "mastered"
    assert states[0].trend == "stable"
    assert states[0].mastered_at == mastered.created_at
    assert states[0].regressed_at is None


async def test_regression_veto_records_explicit_transition_rationale(
    service: LearningStateService,
) -> None:
    """The vetoed transition is still recorded with an explicit rationale (debug panel)."""
    events = [
        _learning_event(event_id=1, status="mastered", created_at="2026-01-01T00:00:00"),
        # Below-high confidence on the contradiction (default is "medium").
        _learning_event(event_id=2, status="struggling", created_at="2026-01-02T00:00:00"),
    ]

    derived = service.derive_objective(
        user_id=1, course_run_id=1, objective_id=10, events=events
    )

    assert derived.current_status == "mastered"
    veto = derived.transitions[-1]
    assert veto.to_status == "mastered"
    assert "confidence floor" in veto.rationale.lower()


async def test_high_confidence_misconception_still_regresses_mastery(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """High-confidence contradictory evidence still regresses an established mastery."""
    run, objective = await _seed_objective(course_repo)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id,
        status="mastered",
    )
    struggling = await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id,
        status="struggling", confidence="high",
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "struggling"
    assert states[0].trend == "regression"
    assert states[0].regressed_at == struggling.created_at


async def test_confidence_ignored_below_mastery(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """Below mastery, the latest meaningful event wins regardless of confidence."""
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="partial")
    await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id,
        status="struggling", confidence="low",
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "struggling"


async def test_capped_assisted_partial_sets_pending_unassisted_flag(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A mentor-assisted mastery capped at partial flags criterion + objective state."""
    run, objective = await _seed_objective(course_repo)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id,
        status="mastered", source_json={"assistance_context": "mentor_popup"},
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "partial"
    assert states[0].pending_unassisted is True
    crit_states = await evidence_repo.list_criterion_states(user_id=1, course_run_id=run.id)
    assert len(crit_states) == 1
    assert crit_states[0].current_status == "partial"
    assert crit_states[0].pending_unassisted is True


async def test_unassisted_mastery_clears_pending_unassisted_flag(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A later unassisted mastery both promotes and clears the pending flag."""
    run, objective = await _seed_objective(course_repo)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id,
        status="mastered", source_json={"assistance_context": "mentor_popup"},
    )
    await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id,
        status="mastered", source_json=None,
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "mastered"
    assert states[0].pending_unassisted is False
    crit_states = await evidence_repo.list_criterion_states(user_id=1, course_run_id=run.id)
    assert crit_states[0].pending_unassisted is False


async def test_reconfirmed_mastery_is_stable(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """Re-demonstrating an already-mastered objective holds at `stable`, not `improving`."""
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered")
    await _event(evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered")

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "mastered"
    assert states[0].trend == "stable"


async def test_trend_unknown_when_only_insufficient_evidence(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """An objective with criteria touched only by inconclusive signal reads `unknown`."""
    run, objective, _criteria = await _seed_objective_with_criteria(course_repo, n=1, slug="unknown-obj")
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=None, status="insufficient_evidence",
    )

    states = await service.derive_for_student(user_id=1)

    assert len(states) == 1
    assert states[0].current_status == "not_observed"
    assert states[0].trend == "unknown"


async def test_objective_rollup_first_mastered_criterion_is_new(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """The first criterion observation rolls up to a `new` objective trend."""
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=2, slug="rollup-new")
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )

    states = await service.derive_for_student(user_id=1)

    assert states[0].current_status == "partial"  # one of two criteria mastered
    assert states[0].trend == "new"


async def test_learning_brief_prioritizes_current_high_risk_states(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, tuples = await _seed_objective(course_repo, "tuples")
    _, lists = await _seed_objective(course_repo, "lists")
    await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=tuples.id, status="mastered")
    await _event(evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=tuples.id, status="struggling")
    await _event(evidence_repo, uid="ev-3", user_id=1, run_id=lists.course_run_id, objective_id=lists.id, status="mastered")
    await service.derive_for_student(user_id=1)

    text = await service.format_learning_brief(user_id=1)

    assert "Tuples Objective: struggling (regression)" in text
    assert "Lists Objective: mastered" in text
    assert text.index("Tuples Objective") < text.index("Lists Objective")


async def test_learning_brief_renders_pending_unassisted_note(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A capped-assisted partial surfaces the unassisted-demo prompt in the brief."""
    run, tuples = await _seed_objective(course_repo, "tuples")
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=tuples.id,
        status="mastered", source_json={"assistance_context": "mentor_standalone"},
    )
    await service.derive_for_student(user_id=1)

    text = await service.format_learning_brief(user_id=1)

    assert "needs an unassisted demonstration" in text


async def _seed_objective_with_criteria(course_repo: CourseRepository, *, n: int, slug: str = "recursion"):
    run, objective = await _seed_objective(course_repo, slug=slug, with_criterion=False)
    criteria = [
        await course_repo.create_criterion(objective.id, position=i, label=f"crit {i}")
        for i in range(n)
    ]
    return run, objective, criteria


async def test_objective_partial_when_only_some_criteria_mastered(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=2)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )

    states = await service.derive_for_student(user_id=1)

    assert len(states) == 1
    assert states[0].current_status == "partial"  # one of two criteria mastered

    crit_states = await evidence_repo.list_criterion_states(user_id=1, course_run_id=run.id)
    assert {s.criterion_id: s.current_status for s in crit_states} == {criteria[0].id: "mastered"}


async def test_objective_mastered_only_when_every_criterion_mastered(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=2)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )
    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "partial"

    await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[1].id, status="mastered",
    )
    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "mastered"


async def test_criterion_misconception_surfaces_as_objective_misconception(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=2)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )
    await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[1].id, status="misconception",
    )

    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "misconception"


async def test_offrubric_criterionless_event_does_not_create_criterion_state(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A criterion-less (off-rubric) event surfaces at the objective level but
    must not fabricate a criterion state row."""
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=1)
    await _event(
        evidence_repo, uid="ev-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )
    # Off-rubric misconception with no criterion tag.
    await _event(
        evidence_repo, uid="ev-2", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=None, status="misconception",
    )

    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "misconception"  # the open misconception surfaces

    crit_states = await evidence_repo.list_criterion_states(user_id=1, course_run_id=run.id)
    assert {s.criterion_id for s in crit_states} == {criteria[0].id}


async def test_criterionless_objective_event_is_ignored_no_holistic_scoring(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A criterion-less (rubric-less) objective event is ignored — MIRA never
    produces a holistic objective verdict. Only per-criterion evidence is scored."""
    run, objective = await _seed_objective(course_repo)  # has one criterion
    # A raw whole-objective 'mastered' event with no criterion tag (the old holistic
    # signal). It must not grant the objective any state.
    await evidence_repo.append_event(
        event_uid="ev-holistic",
        user_id=1,
        course_run_id=run.id,
        objective_id=objective.id,
        criterion_id=None,
        exercise_id=None,
        conv_id="c",
        session_id="s",
        status="mastered",
        evidence_kind="student_statement",
        evidence_excerpt="x",
        interpretation="y",
        confidence="high",
    )

    states = await service.derive_for_student(user_id=1)
    assert states == []
    assert await evidence_repo.list_criterion_states(user_id=1, course_run_id=run.id) == []


async def test_objective_history_returns_ordered_events_and_transition_rationale(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-1", user_id=1, run_id=run.id, objective_id=objective.id, status="partial")
    await _event(evidence_repo, uid="ev-2", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered")

    history = await service.objective_history(user_id=1, objective_id=objective.id)

    assert [event["event_uid"] for event in history["events"]] == ["ev-1", "ev-2"]
    assert "Direct evidence" in history["transitions"][0]["rationale"]
    assert history["transitions"][1]["to_status"] == "mastered"


async def test_open_misconception_blocks_mastery_until_resolved(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """An objective whose every criterion is mastered stays blocked while a
    linked misconception is open, and rolls up to mastered once a resolution
    event references it (the canonical test-out case)."""
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=1)
    await _event(
        evidence_repo, uid="crit-m", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )
    await _event(
        evidence_repo, uid="mc-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=None, status="misconception",
    )

    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "misconception"

    # A later event demonstrates the student no longer holds the misconception.
    resolution = await _event(
        evidence_repo, uid="res-1", user_id=1, run_id=run.id,
        objective_id=objective.id, status="misconception_resolved",
        resolves_event_uid="mc-1",
    )

    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "mastered"
    assert states[0].latest_evidence_event_id == resolution.id


async def test_criterion_mastery_does_not_clear_objective_misconception(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """Mastering the criterion a misconception happens to be tagged to must NOT
    silently clear it — only an explicit resolution event does. This is the core
    failure mode the redesign fixes."""
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=2)
    await _event(
        evidence_repo, uid="c0-m", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )
    # Misconception tagged to criterion[1] for context only.
    await _event(
        evidence_repo, uid="mc-1", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[1].id, status="misconception",
    )
    # Student later masters criterion[1] without ever addressing the misconception.
    await _event(
        evidence_repo, uid="c1-m", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[1].id, status="mastered",
    )

    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "misconception"  # still blocked, not cleared

    # Only an explicit resolution clears it.
    await _event(
        evidence_repo, uid="res-1", user_id=1, run_id=run.id,
        objective_id=objective.id, status="misconception_resolved",
        resolves_event_uid="mc-1",
    )
    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "mastered"


async def test_free_floating_misconception_blocks_no_objective(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A misconception with no objective link (objective_id IS NULL) surfaces in
    the open-misconceptions view but creates no objective state and never blocks
    an unrelated mastered objective."""
    run, objective = await _seed_objective(course_repo)
    await _event(evidence_repo, uid="ev-m", user_id=1, run_id=run.id, objective_id=objective.id, status="mastered")
    await _event(evidence_repo, uid="ff-mc", user_id=1, run_id=run.id, objective_id=None, status="misconception")

    states = await service.derive_for_student(user_id=1)
    assert {s.objective_id for s in states} == {objective.id}
    assert states[0].current_status == "mastered"

    open_mcs = await evidence_repo.list_open_misconceptions(user_id=1)
    assert [m.event_uid for m in open_mcs] == ["ff-mc"]


async def test_resolved_misconception_recurrence_reblocks(
    service: LearningStateService,
    evidence_repo: EvidenceRepository,
    course_repo: CourseRepository,
) -> None:
    """A fresh misconception event after a resolution is a new, distinct open
    misconception that re-blocks mastery until itself resolved."""
    run, objective, criteria = await _seed_objective_with_criteria(course_repo, n=1)
    await _event(
        evidence_repo, uid="crit-m", user_id=1, run_id=run.id,
        objective_id=objective.id, criterion_id=criteria[0].id, status="mastered",
    )
    await _event(evidence_repo, uid="mc-1", user_id=1, run_id=run.id, objective_id=objective.id, status="misconception")
    await _event(
        evidence_repo, uid="res-1", user_id=1, run_id=run.id,
        objective_id=objective.id, status="misconception_resolved", resolves_event_uid="mc-1",
    )
    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "mastered"

    # Same belief gap resurfaces in a later session — new event, new id.
    await _event(evidence_repo, uid="mc-2", user_id=1, run_id=run.id, objective_id=objective.id, status="misconception")
    states = await service.derive_for_student(user_id=1)
    assert states[0].current_status == "misconception"


# ---------------------------------------------------------------------------
# resolve_course_run_slugs — evidence, else the deployment's course run
# ---------------------------------------------------------------------------


async def test_resolve_course_run_slugs_prefers_the_students_evidence(
    service: LearningStateService,
    course_repo: CourseRepository,
    evidence_repo: EvidenceRepository,
) -> None:
    run_a, obj_a = await _seed_objective(course_repo, slug="tuples")
    await _seed_objective(course_repo, slug="loops")
    await _event(
        evidence_repo, uid="e1", user_id="2", run_id=run_a.id,
        objective_id=obj_a.id, status="partial",
    )
    assert await service.resolve_course_run_slugs(user_id="2") == ["cs1-tuples"]


async def test_resolve_course_run_slugs_falls_back_to_published_runs(
    service: LearningStateService,
    course_repo: CourseRepository,
) -> None:
    """A student with no evidence yet is still in the deployment's course. Without
    this the standalone mentor gets no <course_context> block and guesses a slug
    its course tools then reject — observed live as course_run_not_found."""
    await _seed_objective(course_repo, slug="tuples")
    run_b, _ = await _seed_objective(course_repo, slug="loops")
    await course_repo.update_run(run_b.id, published=True)
    assert await service.resolve_course_run_slugs(user_id="2") == ["cs1-loops"]


async def test_resolve_course_run_slugs_falls_back_to_the_sole_run(
    service: LearningStateService,
    course_repo: CourseRepository,
) -> None:
    """The live deployment's only run is unpublished, so "published" alone is not
    a sufficient fallback — one run is unambiguous whatever its publish state."""
    await _seed_objective(course_repo, slug="tuples")
    assert await service.resolve_course_run_slugs(user_id="2") == ["cs1-tuples"]


async def test_resolve_course_run_slugs_empty_when_several_runs_are_ambiguous(
    service: LearningStateService,
    course_repo: CourseRepository,
) -> None:
    """Two unpublished runs and no evidence has no right answer; saying nothing
    beats naming one at random, which is what the mentor was effectively doing."""
    await _seed_objective(course_repo, slug="tuples")
    await _seed_objective(course_repo, slug="loops")
    assert await service.resolve_course_run_slugs(user_id="2") == []


async def test_resolve_course_run_slugs_returns_every_published_run(
    service: LearningStateService,
    course_repo: CourseRepository,
) -> None:
    run_a, _ = await _seed_objective(course_repo, slug="tuples")
    run_b, _ = await _seed_objective(course_repo, slug="loops")
    await course_repo.update_run(run_a.id, published=True)
    await course_repo.update_run(run_b.id, published=True)
    assert sorted(await service.resolve_course_run_slugs(user_id="2")) == [
        "cs1-loops",
        "cs1-tuples",
    ]
