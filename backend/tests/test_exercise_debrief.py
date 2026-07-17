"""Student debrief: build_exercise_debrief service + GET /exercises/{id}/debrief."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from mira.learning.debrief_service import build_exercise_debrief
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import Exercise
from mira.storage.sqlite import SqliteRepository


# ---------------------------------------------------------------------------
# service-level fixtures (mirroring test_learning_state_service.py)
# ---------------------------------------------------------------------------


@pytest.fixture
async def sqlite_repo(tmp_path: Path):
    repo = SqliteRepository(tmp_path / "test.sqlite")
    await repo.connect()
    from .conftest import seed_users
    await seed_users(repo._conn, (1, "alice"))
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


async def _seed_course(course_repo: CourseRepository, *, slugs: list[str]):
    run = await course_repo.create_run(
        run_uid="run-debrief",
        template_id=None,
        slug="cs1-debrief",
        title="CS1",
    )
    objectives = {}
    for slug in slugs:
        objectives[slug] = await course_repo.create_objective(
            objective_uid=f"obj-{slug}",
            course_run_id=run.id,
            module_id=None,
            slug=slug,
            label=f"{slug.replace('-', ' ').title()} Objective",
        )
    return run, objectives


async def _insert_exercise_row(sqlite_repo: SqliteRepository, exercise: Exercise) -> None:
    """Insert an exercise with a pinned id so evidence-event FKs are satisfied."""
    await sqlite_repo._conn.execute(
        "INSERT INTO exercises (id, kind, title, ta_topics_json, status,"
        " created_at, updated_at, course_run_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            exercise.id,
            exercise.kind,
            exercise.title,
            exercise.ta_topics_json,
            exercise.status,
            exercise.created_at,
            exercise.updated_at,
            exercise.course_run_id,
        ),
    )
    await sqlite_repo._conn.commit()


async def _ta_exercise(
    sqlite_repo: SqliteRepository,
    *,
    exercise_id: int = 7,
    course_run_id: int,
    topics: list[dict],
) -> Exercise:
    exercise = Exercise(
        id=exercise_id,
        kind="ta_office_hours",
        title="Office Hours",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2026-06-01T00:00:00+00:00",
        updated_at="2026-06-01T00:00:00+00:00",
        ta_topics_json=json.dumps(topics),
        course_run_id=course_run_id,
    )
    await _insert_exercise_row(sqlite_repo, exercise)
    return exercise


async def _seed_session(
    sqlite_repo: SqliteRepository,
    conv_id: str,
    *,
    user_id: int = 1,
    exercise_id: int = 7,
    topic_uid: str | None = None,
) -> None:
    await sqlite_repo.ensure_session(conv_id, kind="student", user_id=user_id)
    await sqlite_repo.set_session_exercise(conv_id, exercise_id)
    if topic_uid is not None:
        await sqlite_repo.set_session_topic(conv_id, topic_uid)


async def _completion_event(
    evidence_repo: EvidenceRepository,
    *,
    uid: str,
    objective,
    run_id: int,
    conv_id: str,
    session_id: str,
    topic_uid: str,
    component: str,
    status: str,
    user_id: int = 1,
    exercise_id: int = 7,
):
    return await evidence_repo.append_event(
        event_uid=uid,
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective.id,
        exercise_id=exercise_id,
        conv_id=conv_id,
        session_id=session_id,
        status=status,
        evidence_kind="completion_signal",
        evidence_excerpt=f"excerpt {uid}",
        interpretation=f"component interpretation {uid}",
        confidence="medium",
        source_json={
            "objective_slug": objective.slug,
            "ta_topic_uid": topic_uid,
            "expected_component": component,
            "session_kind": "student",
        },
    )


async def _misconception_event(
    evidence_repo: EvidenceRepository,
    *,
    uid: str,
    objective,
    run_id: int,
    conv_id: str,
    session_id: str,
    interpretation: str,
    user_id: int = 1,
    exercise_id: int = 7,
):
    return await evidence_repo.append_event(
        event_uid=uid,
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective.id,
        exercise_id=exercise_id,
        conv_id=conv_id,
        session_id=session_id,
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt=f"excerpt {uid}",
        interpretation=interpretation,
        confidence="medium",
        source_json={"objective_slug": objective.slug, "session_kind": "student"},
    )


def _topic(uid: str, *, question: str = "Why do lists do that?", components: list[dict]) -> dict:
    # `components` is the legacy {objective_slug, component} shape; map it to the
    # per-topic split: objectives drive mastery scope, component texts are the
    # (decoupled) expected answers used only for completion/debrief.
    slugs: list[str] = []
    for c in components:
        slug = c["objective_slug"]
        if slug not in slugs:
            slugs.append(slug)
    return {
        "uid": uid,
        "question": question,
        "objective_references": [
            {"objective_slug": slug, "criterion_uids": []} for slug in slugs
        ],
        "expected_answers": [c["component"] for c in components],
    }


# ---------------------------------------------------------------------------
# service: emptiness and scoping
# ---------------------------------------------------------------------------


async def test_debrief_none_when_no_events(sqlite_repo, course_repo, evidence_repo):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": "x"}])],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    assert debrief is None


async def test_debrief_none_for_exercise_without_ta_topics(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = Exercise(
        id=7,
        kind="pair_coding",
        title="Pairs",
        description=None,
        manager_prompt=None,
        topics=None,
        created_at="2026-06-01T00:00:00+00:00",
        updated_at="2026-06-01T00:00:00+00:00",
        course_run_id=run.id,
    )
    await _insert_exercise_row(sqlite_repo, exercise)
    await sqlite_repo.ensure_session("pair-1", kind="pair_coder", user_id=1)
    await sqlite_repo.set_session_exercise("pair-1", 7)
    await _misconception_event(
        evidence_repo,
        uid="m1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="pair-1",
        session_id="s1",
        interpretation="mixed up append and extend",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    assert debrief is None


# ---------------------------------------------------------------------------
# service: coverage counts
# ---------------------------------------------------------------------------


async def test_debrief_counts_addressed_components(sqlite_repo, course_repo, evidence_repo):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[
            _topic(
                "t1",
                components=[
                    {"objective_slug": "lists", "component": "idea one"},
                    {"objective_slug": "lists", "component": "idea two"},
                ],
            )
        ],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    for index, component in enumerate(["idea one", "idea two"]):
        await _completion_event(
            evidence_repo,
            uid=f"c{index}",
            objective=objectives["lists"],
            run_id=run.id,
            conv_id="office_hours-1",
            session_id="s1",
            topic_uid="t1",
            component=component,
            status="addressed",
        )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    assert debrief is not None
    assert debrief.exercise_id == 7
    assert debrief.needs_review is False
    assert len(debrief.topics) == 1
    topic = debrief.topics[0]
    assert topic.topic_uid == "t1"
    assert topic.topic_question == "Why do lists do that?"
    assert topic.assessed is True
    assert topic.conv_id == "office_hours-1"
    assert topic.covered_components == 2
    assert topic.total_components == 2
    assert topic.flagged == []


async def test_debrief_latest_batch_wins_within_conversation(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": "idea one"}])],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo,
        uid="old",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component="idea one",
        status="unresolved",
    )
    await _completion_event(
        evidence_repo,
        uid="new",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s2",
        topic_uid="t1",
        component="idea one",
        status="addressed",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    topic = debrief.topics[0]
    assert topic.covered_components == 1
    assert topic.total_components == 1
    assert topic.flagged == []
    assert debrief.needs_review is False


async def test_debrief_latest_conversation_wins_per_topic(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": "idea one"}])],
    )
    await _seed_session(sqlite_repo, "office_hours-old", topic_uid="t1")
    await _seed_session(sqlite_repo, "office_hours-new", topic_uid="t1")
    await _completion_event(
        evidence_repo,
        uid="old-c",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-old",
        session_id="s1",
        topic_uid="t1",
        component="idea one",
        status="unresolved",
    )
    await _misconception_event(
        evidence_repo,
        uid="old-m",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-old",
        session_id="s1",
        interpretation="old misconception",
    )
    await _completion_event(
        evidence_repo,
        uid="new-c",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-new",
        session_id="s2",
        topic_uid="t1",
        component="idea one",
        status="addressed",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    topic = debrief.topics[0]
    assert topic.conv_id == "office_hours-new"
    assert topic.covered_components == 1
    assert topic.flagged == []
    assert debrief.needs_review is False


# ---------------------------------------------------------------------------
# service: flagged items
# ---------------------------------------------------------------------------


async def test_debrief_flags_grouped_per_objective_without_detail(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[
            _topic(
                "t1",
                components=[
                    {"objective_slug": "lists", "component": "secret rubric idea one"},
                    {"objective_slug": "lists", "component": "secret rubric idea two"},
                    {"objective_slug": "lists", "component": "idea three"},
                ],
            )
        ],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo,
        uid="c1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component="secret rubric idea one",
        status="not_known",
    )
    await _completion_event(
        evidence_repo,
        uid="c2",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component="secret rubric idea two",
        status="unresolved",
    )
    await _completion_event(
        evidence_repo,
        uid="c3",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component="idea three",
        status="addressed",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    topic = debrief.topics[0]
    assert topic.covered_components == 1
    assert topic.total_components == 3
    # One aggregated item per objective; unresolved outranks not_known.
    assert len(topic.flagged) == 1
    item = topic.flagged[0]
    assert item.objective_slug == "lists"
    assert item.objective_label == "Lists Objective"
    assert item.status == "unresolved"
    assert item.note is None
    assert debrief.needs_review is True


async def test_debrief_misconception_keeps_latest_note_and_suppresses_generic_flag(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": "idea one"}])],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo,
        uid="c1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component="idea one",
        status="not_known",
    )
    await _misconception_event(
        evidence_repo,
        uid="m1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        interpretation="mixed up append and extend",
    )
    await _misconception_event(
        evidence_repo,
        uid="m2",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s2",
        interpretation="still seems to think extend adds one element",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    topic = debrief.topics[0]
    assert len(topic.flagged) == 1
    item = topic.flagged[0]
    assert item.status == "misconception"
    assert item.note == "still seems to think extend adds one element"
    assert debrief.needs_review is True


async def test_debrief_response_never_contains_component_text(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    secret = "SECRET-RUBRIC-COMPONENT-TEXT"
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": secret}])],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo,
        uid="c1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component=secret,
        status="unresolved",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    assert secret not in debrief.model_dump_json()
    # The extractor's per-component interpretation/excerpt must not surface either.
    assert "component interpretation" not in debrief.model_dump_json()
    assert "excerpt" not in debrief.model_dump_json()


async def test_debrief_unassessed_topics_listed(sqlite_repo, course_repo, evidence_repo):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[
            _topic("t1", components=[{"objective_slug": "lists", "component": "idea one"}]),
            _topic("t2", question="What about tuples?", components=[
                {"objective_slug": "lists", "component": "idea two"},
            ]),
        ],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo,
        uid="c1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component="idea one",
        status="addressed",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    assert [t.topic_uid for t in debrief.topics] == ["t1", "t2"]
    t2 = debrief.topics[1]
    assert t2.assessed is False
    assert t2.conv_id is None
    assert t2.total_components == 0
    assert t2.flagged == []


async def test_debrief_misconception_only_conversation_counts_as_assessed(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": "idea one"}])],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _misconception_event(
        evidence_repo,
        uid="m1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        interpretation="mixed up append and extend",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    topic = debrief.topics[0]
    assert topic.assessed is True
    assert topic.total_components == 0
    assert [item.status for item in topic.flagged] == ["misconception"]
    assert debrief.needs_review is True


# ---------------------------------------------------------------------------
# service: independence marker (mentor popup help + unmet completion)
# ---------------------------------------------------------------------------


async def _seed_popup_evidence(
    sqlite_repo: SqliteRepository,
    evidence_repo: EvidenceRepository,
    *,
    parent_conv_id: str,
    objective,
    run_id: int,
    popup_conv_id: str = "mentor-popup-1",
    user_id: int = 1,
):
    """A mentor-popup child session of ``parent_conv_id`` with one popup-tagged
    evidence event (assistance_context=mentor_popup)."""
    await sqlite_repo.ensure_session(
        popup_conv_id, kind="mentor", parent_conv_id=parent_conv_id, user_id=user_id
    )
    await evidence_repo.append_event(
        event_uid=f"{popup_conv_id}-ev",
        user_id=user_id,
        course_run_id=run_id,
        objective_id=objective.id,
        exercise_id=None,  # popup child sessions carry no exercise id
        conv_id=popup_conv_id,
        session_id="popup-s1",
        status="partial",
        evidence_kind="student_statement",
        evidence_excerpt="student was walked through it",
        interpretation="assisted by popup mentor",
        confidence="medium",
        source_json={
            "objective_slug": objective.slug,
            "session_kind": "mentor",
            "assistance_context": "mentor_popup",
        },
    )


async def test_debrief_marks_not_independently_completed_when_popup_used_and_unmet(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[
            _topic(
                "t1",
                components=[
                    {"objective_slug": "lists", "component": "idea one"},
                    {"objective_slug": "lists", "component": "idea two"},
                ],
            )
        ],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    # Only one of two components addressed → completion unmet.
    await _completion_event(
        evidence_repo, uid="c1", objective=objectives["lists"], run_id=run.id,
        conv_id="office_hours-1", session_id="s1", topic_uid="t1",
        component="idea one", status="addressed",
    )
    await _completion_event(
        evidence_repo, uid="c2", objective=objectives["lists"], run_id=run.id,
        conv_id="office_hours-1", session_id="s1", topic_uid="t1",
        component="idea two", status="not_known",
    )
    await _seed_popup_evidence(
        sqlite_repo, evidence_repo,
        parent_conv_id="office_hours-1", objective=objectives["lists"], run_id=run.id,
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    topic = debrief.topics[0]
    assert topic.not_independently_completed is True


async def test_debrief_no_independence_marker_when_completion_met(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": "idea one"}])],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo, uid="c1", objective=objectives["lists"], run_id=run.id,
        conv_id="office_hours-1", session_id="s1", topic_uid="t1",
        component="idea one", status="addressed",
    )
    await _seed_popup_evidence(
        sqlite_repo, evidence_repo,
        parent_conv_id="office_hours-1", objective=objectives["lists"], run_id=run.id,
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    # Fully covered → independent, even though popup help was used.
    assert debrief.topics[0].not_independently_completed is False


async def test_debrief_no_independence_marker_without_popup(
    sqlite_repo, course_repo, evidence_repo
):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[
            _topic(
                "t1",
                components=[
                    {"objective_slug": "lists", "component": "idea one"},
                    {"objective_slug": "lists", "component": "idea two"},
                ],
            )
        ],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo, uid="c1", objective=objectives["lists"], run_id=run.id,
        conv_id="office_hours-1", session_id="s1", topic_uid="t1",
        component="idea one", status="addressed",
    )
    await _completion_event(
        evidence_repo, uid="c2", objective=objectives["lists"], run_id=run.id,
        conv_id="office_hours-1", session_id="s1", topic_uid="t1",
        component="idea two", status="not_known",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    # Unmet but no popup help → not marked (the marker is specifically about help).
    assert debrief.topics[0].not_independently_completed is False


# ---------------------------------------------------------------------------
# service: material pointers
# ---------------------------------------------------------------------------


async def test_debrief_material_pointers_resolved(sqlite_repo, course_repo, evidence_repo):
    run, objectives = await _seed_course(course_repo, slugs=["lists"])
    material = await course_repo.create_material(
        material_uid="mat-1",
        course_run_id=run.id,
        module_id=None,
        slug="lists-chapter",
        title="Lists and Iteration",
        content_type="markdown",
        body="# Loops\nbody",
    )
    await course_repo.create_summary(
        objective_id=objectives["lists"].id,
        summary_body="Covers list mutation.",
        source_material_id=material.id,
        source_anchor="Loops",
        support_status="supported",
    )
    # Duplicate (material, anchor) pair must dedupe.
    await course_repo.create_summary(
        objective_id=objectives["lists"].id,
        summary_body="Covers list mutation again.",
        source_material_id=material.id,
        source_anchor="Loops",
        support_status="supported",
    )
    exercise = await _ta_exercise(
        sqlite_repo,
        course_run_id=run.id,
        topics=[_topic("t1", components=[{"objective_slug": "lists", "component": "idea one"}])],
    )
    await _seed_session(sqlite_repo, "office_hours-1", topic_uid="t1")
    await _completion_event(
        evidence_repo,
        uid="c1",
        objective=objectives["lists"],
        run_id=run.id,
        conv_id="office_hours-1",
        session_id="s1",
        topic_uid="t1",
        component="idea one",
        status="unresolved",
    )

    debrief = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
    )
    item = debrief.topics[0].flagged[0]
    assert len(item.material_pointers) == 1
    pointer = item.material_pointers[0]
    assert pointer.material_slug == "lists-chapter"
    assert pointer.material_title == "Lists and Iteration"
    assert pointer.anchor == "Loops"

    light = await build_exercise_debrief(
        evidence_repo=evidence_repo,
        course_repo=course_repo,
        conv_repo=sqlite_repo,
        exercise=exercise,
        user_id=1,
        include_materials=False,
    )
    assert light.topics[0].flagged[0].material_pointers == []
    assert light.needs_review is True


# ---------------------------------------------------------------------------
# route-level tests (module TestClient; helpers mirror
# test_exercise_student_list_routes.py)
# ---------------------------------------------------------------------------


def _manager_token(client: TestClient) -> str:
    resp = client.post(
        "/auth/login",
        json={"username": "admin", "password": "StrongAdminPass1"},
    )
    return resp.json()["token"]


def _user_token(client: TestClient, username: str = "regular") -> str:
    mgr = _manager_token(client)
    client.post(
        "/users",
        json={"username": username, "password": "securepass12345", "role": "user"},
        headers={"Authorization": f"Bearer {mgr}"},
    )
    return client.post(
        "/auth/login",
        json={"username": username, "password": "securepass12345"},
    ).json()["token"]


def _create_course_with_objective(client: TestClient, token: str) -> dict:
    course = client.post(
        "/courses",
        json={"slug": "intro-python", "title": "Intro Python"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    section = client.post(
        f"/courses/{course['slug']}/sections",
        json={"slug": "unit-1", "title": "Unit 1"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    module = client.post(
        f"/courses/{course['slug']}/modules",
        json={"section_id": section["id"], "slug": "lists", "title": "Lists", "position": 1},
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    objective = client.post(
        f"/courses/{course['slug']}/objectives",
        json={
            "module_id": module["id"],
            "slug": "lists-objective",
            "label": "Lists",
            "description": "Lists basics",
            "criteria": [{"label": "Student can describe lists"}],
        },
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    return {"course": course, "module": module, "objective": objective}


def _make_ta_exercise(client: TestClient, mgr_token: str, refs: dict) -> int:
    payload = {
        "kind": "ta_office_hours",
        "title": "Debrief TA",
        "course_run_id": refs["course"]["id"],
        "module_id": refs["module"]["id"],
        "status": "available",
        "ta_topics": [
            {
                "uid": "t1",
                "question": "Why do lists do that?",
                "objective_references": [
                    {"objective_slug": "lists-objective", "criterion_uids": []}
                ],
                "expected_answers": ["idea one", "idea two"],
            }
        ],
    }
    return client.post(
        "/exercises", json=payload, headers={"Authorization": f"Bearer {mgr_token}"}
    ).json()["id"]


def _seed_debrief_events(
    client: TestClient,
    *,
    exercise_id: int,
    refs: dict,
    user_id: str = "regular",
    conv_id: str = "office_hours-deb-1",
) -> None:
    loop = asyncio.get_event_loop()
    conv_repo = client.app.state.conv_repo
    evidence_repo = client.app.state.evidence_repo
    user_repo = client.app.state.user_repo
    actor_uid = loop.run_until_complete(user_repo.get_by_username(user_id)).id
    loop.run_until_complete(conv_repo.ensure_session(conv_id, kind="student", user_id=actor_uid))
    loop.run_until_complete(conv_repo.set_session_exercise(conv_id, exercise_id))
    loop.run_until_complete(conv_repo.set_session_topic(conv_id, "t1"))
    objective_id = refs["objective"]["id"]
    run_id = refs["course"]["id"]
    for uid, component, status in (
        ("c1", "idea one", "addressed"),
        ("c2", "idea two", "unresolved"),
    ):
        loop.run_until_complete(
            evidence_repo.append_event(
                event_uid=f"{conv_id}-{uid}",
                user_id=actor_uid,
                course_run_id=run_id,
                objective_id=objective_id,
                exercise_id=exercise_id,
                conv_id=conv_id,
                session_id="s1",
                status=status,
                evidence_kind="completion_signal",
                evidence_excerpt=f"excerpt {uid}",
                interpretation=f"interpretation {uid}",
                confidence="medium",
                source_json={
                    "objective_slug": "lists-objective",
                    "ta_topic_uid": "t1",
                    "expected_component": component,
                    "session_kind": "student",
                },
            )
        )


def test_debrief_route_requires_auth(client: TestClient):
    resp = client.get("/exercises/1/debrief")
    assert resp.status_code == 401


def test_debrief_route_404_for_unknown_exercise(client: TestClient):
    user = _user_token(client)
    resp = client.get(
        "/exercises/9999/debrief",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404


def test_debrief_route_204_before_pipeline_output(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)
    resp = client.get(
        f"/exercises/{ex_id}/debrief",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 204


def test_debrief_route_returns_own_data_only(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)
    other = _user_token(client, username="other")
    _seed_debrief_events(client, exercise_id=ex_id, refs=refs)

    resp = client.get(
        f"/exercises/{ex_id}/debrief",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["exercise_id"] == ex_id
    assert data["needs_review"] is True
    topic = data["topics"][0]
    assert topic["topic_uid"] == "t1"
    assert topic["covered_components"] == 1
    assert topic["total_components"] == 2
    assert topic["flagged"][0]["objective_label"] == "Lists"
    assert topic["flagged"][0]["status"] == "unresolved"

    other_resp = client.get(
        f"/exercises/{ex_id}/debrief",
        headers={"Authorization": f"Bearer {other}"},
    )
    assert other_resp.status_code == 204


def test_student_list_includes_debrief_summary(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)
    _seed_debrief_events(client, exercise_id=ex_id, refs=refs)

    resp = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 200
    items = resp.json()["active"]
    item = next(i for i in items if i["exercise"]["id"] == ex_id)
    assert item["debrief"]["needs_review"] is True
    assert item["debrief"]["flagged_count"] == 1
    assert item["debrief"]["latest_event_id"] > 0


def _seed_misconception_event(
    client: TestClient,
    *,
    exercise_id: int,
    refs: dict,
    user_id: str = "regular",
    conv_id: str = "office_hours-misc-1",
) -> None:
    """Seed a single misconception event on a TA topic (no completion signal)."""
    loop = asyncio.get_event_loop()
    conv_repo = client.app.state.conv_repo
    evidence_repo = client.app.state.evidence_repo
    user_repo = client.app.state.user_repo
    actor_uid = loop.run_until_complete(user_repo.get_by_username(user_id)).id
    loop.run_until_complete(conv_repo.ensure_session(conv_id, kind="student", user_id=actor_uid))
    loop.run_until_complete(conv_repo.set_session_exercise(conv_id, exercise_id))
    loop.run_until_complete(conv_repo.set_session_topic(conv_id, "t1"))
    loop.run_until_complete(
        evidence_repo.append_event(
            event_uid=f"{conv_id}-m1",
            user_id=actor_uid,
            course_run_id=refs["course"]["id"],
            objective_id=refs["objective"]["id"],
            exercise_id=exercise_id,
            conv_id=conv_id,
            session_id="s1",
            status="misconception",
            evidence_kind="student_statement",
            evidence_excerpt="thinks append and extend are the same",
            interpretation="mixed up append and extend",
            confidence="medium",
            source_json={"objective_slug": "lists-objective", "session_kind": "student"},
        )
    )


def test_student_list_misconception_raises_review_badge(client: TestClient):
    """Note 31: a misconception on a topic raises needs_review AND the badge."""
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)
    _seed_misconception_event(client, exercise_id=ex_id, refs=refs)

    resp = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    item = next(i for i in resp.json()["active"] if i["exercise"]["id"] == ex_id)
    assert item["debrief"]["needs_review"] is True
    assert item["debrief"]["show_review_badge"] is True
    assert item["debrief"]["flagged_count"] == 1


def test_student_list_show_review_badge_true_when_flagged(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)
    _seed_debrief_events(client, exercise_id=ex_id, refs=refs)

    resp = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    item = next(i for i in resp.json()["active"] if i["exercise"]["id"] == ex_id)
    assert item["debrief"]["show_review_badge"] is True


def test_review_flag_clear_hides_badge_until_new_evidence(client: TestClient):
    """Note 21/23: dismissing clears the badge server-side; new evidence re-raises."""
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)
    _seed_debrief_events(client, exercise_id=ex_id, refs=refs)

    def badge_shown() -> bool:
        resp = client.get(
            "/exercises/student-list?kind=ta_office_hours",
            headers={"Authorization": f"Bearer {user}"},
        )
        item = next(i for i in resp.json()["active"] if i["exercise"]["id"] == ex_id)
        return item["debrief"]["show_review_badge"]

    assert badge_shown() is True

    clear = client.post(
        f"/exercises/{ex_id}/review-flag/clear",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert clear.status_code == 204
    # needs_review is still true, but the badge is cleared (no newer evidence).
    resp = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    item = next(i for i in resp.json()["active"] if i["exercise"]["id"] == ex_id)
    assert item["debrief"]["needs_review"] is True
    assert item["debrief"]["show_review_badge"] is False

    # New evidence (larger event id) re-raises the badge.
    _seed_debrief_events(
        client, exercise_id=ex_id, refs=refs, conv_id="office_hours-deb-2"
    )
    assert badge_shown() is True


def test_share_with_mentor_clears_review_badge(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)
    _seed_debrief_events(client, exercise_id=ex_id, refs=refs)

    share = client.post(
        f"/exercises/{ex_id}/share-with-mentor",
        json={"topic_uid": "t1"},
        headers={"Authorization": f"Bearer {user}"},
    )
    assert share.status_code == 204

    resp = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    item = next(i for i in resp.json()["active"] if i["exercise"]["id"] == ex_id)
    assert item["debrief"]["show_review_badge"] is False


def test_review_flag_clear_404_for_unknown_exercise(client: TestClient):
    user = _user_token(client)
    resp = client.post(
        "/exercises/9999/review-flag/clear",
        headers={"Authorization": f"Bearer {user}"},
    )
    assert resp.status_code == 404


def test_student_list_debrief_null_without_events(client: TestClient):
    mgr = _manager_token(client)
    refs = _create_course_with_objective(client, mgr)
    ex_id = _make_ta_exercise(client, mgr, refs)
    user = _user_token(client)

    resp = client.get(
        "/exercises/student-list?kind=ta_office_hours",
        headers={"Authorization": f"Bearer {user}"},
    )
    item = next(i for i in resp.json()["active"] if i["exercise"]["id"] == ex_id)
    assert item["debrief"] is None
