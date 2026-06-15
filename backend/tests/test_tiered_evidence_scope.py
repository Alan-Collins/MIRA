"""Tests for _tiered_objectives_for_exercise in the Summarizer."""

from __future__ import annotations

import json
from pathlib import Path

import aiosqlite
import pytest

from .conftest import seed_users
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import Exercise
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH
from mira.summarization.summarizer import Summarizer

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "docs" / "prompts"


# ---------------------------------------------------------------------------
# Shared fixture
# ---------------------------------------------------------------------------


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "tiered.sqlite") as db:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
        await db.executescript(schema)
        await db.commit()
        yield db


@pytest.fixture
def course_repo(conn):
    return CourseRepository(conn)


def _make_summarizer(course_repo) -> Summarizer:
    from unittest.mock import AsyncMock
    llm = AsyncMock()
    profile_repo = None  # not needed for these unit tests
    return Summarizer(
        llm=llm,
        profile_repo=profile_repo,
        prompts_dir=PROMPTS_DIR,
        course_repo=course_repo,
    )


def _make_exercise(course_run_id: int, module_id: int | None, objective_slugs: list[str]) -> Exercise:
    return Exercise(
        id=1, kind="pair_coding", title="Test", description=None,
        manager_prompt=None, topics=None,
        created_at="t", updated_at="t",
        course_run_id=course_run_id, module_id=module_id,
        objective_ids_json=json.dumps(objective_slugs),
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_primary_objectives_are_exercise_linked(course_repo: CourseRepository) -> None:
    """Primary objectives are exactly the slugs listed in exercise.objective_ids_json."""
    run = await course_repo.create_run(
        run_uid="run-prim", template_id=None, slug="cs-prim", title="CS"
    )
    await course_repo.create_objective(
        objective_uid="o1", course_run_id=run.id, module_id=None,
        slug="bash-vars", label="Bash Variables", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o2", course_run_id=run.id, module_id=None,
        slug="bash-loops", label="Bash Loops", status="approved",
    )
    # This one is NOT linked to the exercise
    await course_repo.create_objective(
        objective_uid="o3", course_run_id=run.id, module_id=None,
        slug="bash-funcs", label="Bash Functions", status="approved",
    )
    exercise = _make_exercise(run.id, None, ["bash-vars", "bash-loops"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert set(primary.keys()) == {"bash-vars", "bash-loops"}
    assert "bash-funcs" not in primary


async def test_secondary_objectives_include_earlier_modules(course_repo: CourseRepository) -> None:
    """Secondary objectives include approved objectives from earlier modules."""
    run = await course_repo.create_run(
        run_uid="run-sec", template_id=None, slug="cs-sec", title="CS"
    )
    mod1 = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="week1", title="Week 1", position=1,
    )
    mod3 = await course_repo.create_module(
        module_uid="m3", course_run_id=run.id, slug="week3", title="Week 3", position=3,
    )
    # Week 1 objective (earlier module) — should be secondary
    await course_repo.create_objective(
        objective_uid="o-w1", course_run_id=run.id, module_id=mod1.id,
        slug="week1-concept", label="Week 1 Concept", status="approved",
    )
    # Week 3 objective linked to the exercise — primary
    await course_repo.create_objective(
        objective_uid="o-w3", course_run_id=run.id, module_id=mod3.id,
        slug="week3-concept", label="Week 3 Concept", status="approved",
    )
    exercise = _make_exercise(run.id, mod3.id, ["week3-concept"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "week3-concept" in primary
    assert "week1-concept" in secondary


async def test_secondary_objectives_include_current_module_other_objectives(
    course_repo: CourseRepository,
) -> None:
    """Secondary objectives include non-linked objectives from the same module."""
    run = await course_repo.create_run(
        run_uid="run-same", template_id=None, slug="cs-same", title="CS"
    )
    mod = await course_repo.create_module(
        module_uid="m", course_run_id=run.id, slug="week2", title="Week 2", position=2,
    )
    # Two objectives in the same module; only one linked to the exercise
    await course_repo.create_objective(
        objective_uid="o-a", course_run_id=run.id, module_id=mod.id,
        slug="obj-a", label="A", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-b", course_run_id=run.id, module_id=mod.id,
        slug="obj-b", label="B", status="approved",
    )
    exercise = _make_exercise(run.id, mod.id, ["obj-a"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "obj-a" in primary
    assert "obj-b" in secondary


async def test_secondary_objectives_exclude_later_modules(course_repo: CourseRepository) -> None:
    """Objectives from modules after the exercise's module are not secondary."""
    run = await course_repo.create_run(
        run_uid="run-later", template_id=None, slug="cs-later", title="CS"
    )
    mod2 = await course_repo.create_module(
        module_uid="m2", course_run_id=run.id, slug="week2", title="Week 2", position=2,
    )
    mod4 = await course_repo.create_module(
        module_uid="m4", course_run_id=run.id, slug="week4", title="Week 4", position=4,
    )
    await course_repo.create_objective(
        objective_uid="o-w2", course_run_id=run.id, module_id=mod2.id,
        slug="week2-concept", label="Week 2", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-w4", course_run_id=run.id, module_id=mod4.id,
        slug="week4-concept", label="Week 4", status="approved",
    )
    exercise = _make_exercise(run.id, mod2.id, ["week2-concept"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "week2-concept" in primary
    assert "week4-concept" not in secondary
    assert "week4-concept" not in primary


async def test_secondary_objectives_exclude_primary_overlap(course_repo: CourseRepository) -> None:
    """An objective that is linked to the exercise is in primary only, not secondary."""
    run = await course_repo.create_run(
        run_uid="run-dup", template_id=None, slug="cs-dup", title="CS"
    )
    mod = await course_repo.create_module(
        module_uid="m", course_run_id=run.id, slug="week1", title="Week 1", position=1,
    )
    await course_repo.create_objective(
        objective_uid="o-linked", course_run_id=run.id, module_id=mod.id,
        slug="the-obj", label="The Obj", status="approved",
    )
    exercise = _make_exercise(run.id, mod.id, ["the-obj"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "the-obj" in primary
    assert "the-obj" not in secondary


async def test_no_module_means_no_secondary(course_repo: CourseRepository) -> None:
    """If the exercise has no module_id, secondary is empty."""
    run = await course_repo.create_run(
        run_uid="run-nomod", template_id=None, slug="cs-nomod", title="CS"
    )
    mod = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, slug="week1", title="Week 1", position=1,
    )
    await course_repo.create_objective(
        objective_uid="o-pri", course_run_id=run.id, module_id=None,
        slug="pri-obj", label="Primary", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-wk1", course_run_id=run.id, module_id=mod.id,
        slug="wk1-obj", label="Week 1", status="approved",
    )
    exercise = _make_exercise(run.id, None, ["pri-obj"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "pri-obj" in primary
    assert secondary == {}


async def test_extraction_context_includes_primary_and_secondary_labels(
    course_repo: CourseRepository,
) -> None:
    """_build_learning_evidence_context emits primary_objectives and secondary_objectives keys."""
    from mira.storage.sqlite import SqliteRepository
    from pathlib import Path
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        real_repo = SqliteRepository(Path(tmp) / "ctx.sqlite")
        await real_repo.connect()
        await seed_users(real_repo._conn, (1, "alice"), (2, "bob"))
        try:
            cr = CourseRepository(real_repo._conn)
            run = await cr.create_run(
                run_uid="run-ctx", template_id=None, slug="cs-ctx", title="CS"
            )
            mod1 = await cr.create_module(
                module_uid="m1", course_run_id=run.id, slug="week1", title="Week 1", position=1,
            )
            mod2 = await cr.create_module(
                module_uid="m2", course_run_id=run.id, slug="week2", title="Week 2", position=2,
            )
            await cr.create_objective(
                objective_uid="o-pri", course_run_id=run.id, module_id=mod2.id,
                slug="pri-obj", label="Primary Obj", status="approved",
            )
            await cr.create_objective(
                objective_uid="o-sec", course_run_id=run.id, module_id=mod1.id,
                slug="sec-obj", label="Secondary Obj", status="approved",
            )
            # A material with a large body: it must NOT bleed into the context
            # (Issue 2 — bodies are excluded to keep extraction prompts small).
            await cr.create_material(
                material_uid="mat-1", course_run_id=run.id, module_id=mod2.id,
                slug="reading-1", title="Reading 1", content_type="markdown",
                body="LONG BODY " * 2000,
            )

            # Create a matching exercise in the exercise table
            from mira.storage.exercise_repository import ExerciseRepository
            ex_repo = ExerciseRepository(real_repo._conn)
            ex = await ex_repo.create(
                exercise_uid="ex-ctx",
                slug="bash-script",
                course_run_id=run.id,
                module_id=mod2.id,
                kind="pair_coding",
                title="Bash Script",
                objective_ids_json=json.dumps(["pri-obj"]),
            )
            await real_repo.ensure_session("conv-ctx", "pair_coder", user_id=1)
            await real_repo.set_session_exercise("conv-ctx", ex.id)

            evidence_repo = EvidenceRepository(real_repo._conn)
            audit_repo = PipelineAuditRepository(real_repo._conn)
            profile_repo = ProfileRepository(real_repo._conn)

            from unittest.mock import AsyncMock
            llm = AsyncMock()
            summarizer = Summarizer(
                llm=llm,
                profile_repo=profile_repo,
                prompts_dir=PROMPTS_DIR,
                course_repo=cr,
                evidence_repo=evidence_repo,
                exercise_repo=ex_repo,
                audit_repo=audit_repo,
            )
            from mira.storage.base import Message
            msgs = [Message(role="user", content="hi", ts="t")]
            ctx = await summarizer._build_learning_evidence_context(
                conv_id="conv-ctx",
                user_id=1,
                messages=msgs,
                persona_name="pair_coder",
                session_id="s1",
                scenario_description="test",
            )
            assert "primary_objectives" in ctx
            assert "secondary_objectives" in ctx
            primary_slugs = [o["slug"] for o in ctx["primary_objectives"]]
            secondary_slugs = [o["slug"] for o in ctx["secondary_objectives"]]
            assert "pri-obj" in primary_slugs
            assert "sec-obj" in secondary_slugs

            # Issue 2: materials are surfaced as slug/title/content_type only —
            # no large body bleeds into the extraction prompt.
            materials = ctx["course_context"]["materials"]
            assert materials, "expected the module material to be present"
            for m in materials:
                assert "body" not in m
                assert set(m) == {"slug", "title", "content_type"}
        finally:
            await real_repo.close()


def test_truncate_blob_keeps_head_and_tail_and_elides_middle() -> None:
    from mira.summarization.summarizer import _truncate_blob, _EVIDENCE_FIELD_CHAR_CAP

    assert _truncate_blob(None) is None
    assert _truncate_blob("short") == "short"

    big = "A" * 100 + "B" * 10_000 + "Z" * 100
    out = _truncate_blob(big, cap=600)
    assert len(out) < len(big)
    assert out.startswith("A")
    assert out.endswith("Z")
    assert "elided" in out
    # Default cap keeps blobs well under the old multi-KB footprint.
    assert len(_truncate_blob("X" * 50_000)) < _EVIDENCE_FIELD_CHAR_CAP + 100
