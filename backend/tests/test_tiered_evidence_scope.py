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

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "prompts"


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


async def _section(course_repo: CourseRepository, run_id: int, slug: str, position: int = 0):
    return await course_repo.create_section(
        section_uid=f"sec-{slug}", course_run_id=run_id, slug=slug, title=slug.title(),
        position=position,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


async def test_primary_objectives_are_exercise_linked(course_repo: CourseRepository) -> None:
    """Primary objectives are exactly the slugs listed in exercise.objective_ids_json."""
    run = await course_repo.create_run(
        run_uid="run-prim", template_id=None, slug="cs-prim", title="CS"
    )
    sec = await _section(course_repo, run.id, "bash")
    mod = await course_repo.create_module(
        module_uid="m1", course_run_id=run.id, section_id=sec.id, slug="week1", title="Week 1",
    )
    await course_repo.create_objective(
        objective_uid="o1", course_run_id=run.id, module_id=mod.id,
        slug="bash-vars", label="Bash Variables", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o2", course_run_id=run.id, module_id=mod.id,
        slug="bash-loops", label="Bash Loops", status="approved",
    )
    # This one is in the same section but NOT linked to the exercise → secondary
    await course_repo.create_objective(
        objective_uid="o3", course_run_id=run.id, module_id=mod.id,
        slug="bash-funcs", label="Bash Functions", status="approved",
    )
    exercise = _make_exercise(run.id, mod.id, ["bash-vars", "bash-loops"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert set(primary.keys()) == {"bash-vars", "bash-loops"}
    assert "bash-funcs" not in primary


async def test_secondary_scoped_to_primary_section_excludes_other_section(
    course_repo: CourseRepository,
) -> None:
    """A single-section exercise pulls same-section LOs but never another section's."""
    run = await course_repo.create_run(
        run_uid="run-sec", template_id=None, slug="cs-sec", title="CS"
    )
    bash = await _section(course_repo, run.id, "bash", position=0)
    python = await _section(course_repo, run.id, "python", position=1)
    bash_mod = await course_repo.create_module(
        module_uid="mb", course_run_id=run.id, section_id=bash.id, slug="bash-wk", title="Bash Wk",
    )
    py_mod1 = await course_repo.create_module(
        module_uid="mp1", course_run_id=run.id, section_id=python.id, slug="py-wk1", title="Py Wk1",
    )
    py_mod2 = await course_repo.create_module(
        module_uid="mp2", course_run_id=run.id, section_id=python.id, slug="py-wk2", title="Py Wk2",
    )
    # Bash LO (other section) — must be excluded from a Python exercise's secondary.
    await course_repo.create_objective(
        objective_uid="o-bash", course_run_id=run.id, module_id=bash_mod.id,
        slug="bash-concept", label="Bash Concept", status="approved",
    )
    # Two Python LOs across two Python modules; only one linked to the exercise.
    await course_repo.create_objective(
        objective_uid="o-py1", course_run_id=run.id, module_id=py_mod1.id,
        slug="py-earlier", label="Py Earlier", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-py2", course_run_id=run.id, module_id=py_mod2.id,
        slug="py-primary", label="Py Primary", status="approved",
    )
    exercise = _make_exercise(run.id, py_mod2.id, ["py-primary"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "py-primary" in primary
    assert "py-earlier" in secondary      # same section
    assert "bash-concept" not in secondary  # other section


async def test_multi_section_primary_loads_both_sections(
    course_repo: CourseRepository,
) -> None:
    """When primary LOs span two sections, both sections' LOs are secondary."""
    run = await course_repo.create_run(
        run_uid="run-multi", template_id=None, slug="cs-multi", title="CS"
    )
    bash = await _section(course_repo, run.id, "bash", position=0)
    python = await _section(course_repo, run.id, "python", position=1)
    bash_mod = await course_repo.create_module(
        module_uid="mb", course_run_id=run.id, section_id=bash.id, slug="bash-wk", title="Bash Wk",
    )
    py_mod = await course_repo.create_module(
        module_uid="mp", course_run_id=run.id, section_id=python.id, slug="py-wk", title="Py Wk",
    )
    await course_repo.create_objective(
        objective_uid="o-bp", course_run_id=run.id, module_id=bash_mod.id,
        slug="bash-primary", label="Bash Primary", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-bs", course_run_id=run.id, module_id=bash_mod.id,
        slug="bash-secondary", label="Bash Secondary", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-pp", course_run_id=run.id, module_id=py_mod.id,
        slug="py-primary", label="Py Primary", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-ps", course_run_id=run.id, module_id=py_mod.id,
        slug="py-secondary", label="Py Secondary", status="approved",
    )
    # An exercise deliberately spanning both sections.
    exercise = _make_exercise(run.id, py_mod.id, ["bash-primary", "py-primary"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert set(primary.keys()) == {"bash-primary", "py-primary"}
    assert "bash-secondary" in secondary
    assert "py-secondary" in secondary


async def test_secondary_excludes_not_yet_started_module(
    course_repo: CourseRepository,
) -> None:
    """A same-section LO whose module has not started yet is not secondary."""
    from datetime import datetime, timedelta, timezone

    run = await course_repo.create_run(
        run_uid="run-start", template_id=None, slug="cs-start", title="CS"
    )
    sec = await _section(course_repo, run.id, "python")
    started_mod = await course_repo.create_module(
        module_uid="ms", course_run_id=run.id, section_id=sec.id, slug="wk1", title="Wk1",
    )
    future = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
    future_mod = await course_repo.create_module(
        module_uid="mf", course_run_id=run.id, section_id=sec.id, slug="wk2", title="Wk2",
        starts_at=future,
    )
    await course_repo.create_objective(
        objective_uid="o-p", course_run_id=run.id, module_id=started_mod.id,
        slug="py-primary", label="Py Primary", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-f", course_run_id=run.id, module_id=future_mod.id,
        slug="py-future", label="Py Future", status="approved",
    )
    exercise = _make_exercise(run.id, started_mod.id, ["py-primary"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "py-primary" in primary
    assert "py-future" not in secondary


async def test_secondary_excludes_practice_excluded_objective(
    course_repo: CourseRepository,
) -> None:
    """A same-section, started-module LO flagged practice_excluded is not secondary.

    Practice-excluded objectives are reference-only (e.g. taught but unobservable in
    MIRA); they must never be pulled into an exercise's evidence-extraction scope, or a
    student would accrue mastery/misconception events for a topic the manager removed
    from practice.
    """
    run = await course_repo.create_run(
        run_uid="run-excl", template_id=None, slug="cs-excl", title="CS"
    )
    sec = await _section(course_repo, run.id, "bash")
    mod = await course_repo.create_module(
        module_uid="m", course_run_id=run.id, section_id=sec.id, slug="week1", title="Week 1",
    )
    await course_repo.create_objective(
        objective_uid="o-primary", course_run_id=run.id, module_id=mod.id,
        slug="primary-obj", label="Primary Obj", status="approved",
    )
    excluded = await course_repo.create_objective(
        objective_uid="o-excl", course_run_id=run.id, module_id=mod.id,
        slug="excluded-obj", label="Excluded Obj", status="approved",
    )
    await course_repo.update_objective(excluded.id, practice_excluded=True)
    exercise = _make_exercise(run.id, mod.id, ["primary-obj"])
    summarizer = _make_summarizer(course_repo)
    primary, secondary = await summarizer._tiered_objectives_for_exercise(exercise)
    assert "primary-obj" in primary
    assert "excluded-obj" not in secondary


async def test_secondary_objectives_exclude_primary_overlap(course_repo: CourseRepository) -> None:
    """An objective that is linked to the exercise is in primary only, not secondary."""
    run = await course_repo.create_run(
        run_uid="run-dup", template_id=None, slug="cs-dup", title="CS"
    )
    sec = await _section(course_repo, run.id, "bash")
    mod = await course_repo.create_module(
        module_uid="m", course_run_id=run.id, section_id=sec.id, slug="week1", title="Week 1",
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
            sec = await cr.create_section(
                section_uid="sec-ctx", course_run_id=run.id, slug="unit", title="Unit",
            )
            mod1 = await cr.create_module(
                module_uid="m1", course_run_id=run.id, section_id=sec.id,
                slug="week1", title="Week 1", position=1,
            )
            mod2 = await cr.create_module(
                module_uid="m2", course_run_id=run.id, section_id=sec.id,
                slug="week2", title="Week 2", position=2,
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


async def test_a_mentor_authored_exercise_is_scoreable(course_repo: CourseRepository) -> None:
    """The end of the chain defect 2 broke: student hits trouble -> shares the
    exercise into a mentor chat -> mentor authors targeted practice -> that
    practice can score something.

    `create_user_exercise` named no `course_run_id` column, so every mentor-authored
    exercise arrived here with a NULL run and this function early-returned an empty
    rubric. Two real exercises in the UAT corpus targeted 20 criteria between them
    and produced zero scoreable evidence across 41 student turns.
    """
    run = await course_repo.create_run(
        run_uid="run-mentor", template_id=None, slug="cs-mentor", title="CS"
    )
    section = await _section(course_repo, run.id, "bash")
    module = await course_repo.create_module(
        module_uid="mod-mentor",
        course_run_id=run.id,
        section_id=section.id,
        slug="bash-1",
        title="Bash 1",
    )
    await course_repo.create_objective(
        objective_uid="obj-mentor",
        course_run_id=run.id,
        module_id=module.id,
        slug="stream-redirection",
        label="Redirect streams",
    )
    summarizer = _make_summarizer(course_repo)

    scoped = _make_exercise(run.id, module.id, ["stream-redirection"])
    primary, _secondary = await summarizer._tiered_objectives_for_exercise(scoped)
    assert "stream-redirection" in primary

    orphaned = _make_exercise(None, None, ["stream-redirection"])
    assert await summarizer._tiered_objectives_for_exercise(orphaned) == ({}, {})


# ---------------------------------------------------------------------------
# Untargeted exercises and the explicit evidence scope
# ---------------------------------------------------------------------------


def _scoped_exercise(
    course_run_id: int | None,
    module_id: int | None,
    objective_slugs: list[str],
    *,
    sections: list[str] | None = None,
    modules: list[str] | None = None,
) -> Exercise:
    scope: dict[str, list[str]] = {}
    if sections:
        scope["sections"] = sections
    if modules:
        scope["modules"] = modules
    return Exercise(
        id=1, kind="ai_assisted_dev", title="Test", description=None,
        manager_prompt=None, topics=None,
        created_at="t", updated_at="t",
        course_run_id=course_run_id, module_id=module_id,
        objective_ids_json=json.dumps(objective_slugs),
        evidence_scope_json=json.dumps(scope),
    )


async def _two_section_course(course_repo: CourseRepository, suffix: str):
    """A run with a Bash section (two modules) and a Python section (one module)."""
    run = await course_repo.create_run(
        run_uid=f"run-{suffix}", template_id=None, slug=f"cs-{suffix}", title="CS"
    )
    bash = await _section(course_repo, run.id, "bash", position=0)
    python = await _section(course_repo, run.id, "python", position=1)
    bash1 = await course_repo.create_module(
        module_uid=f"b1-{suffix}", course_run_id=run.id, section_id=bash.id,
        slug="bash-1", title="Bash 1",
    )
    bash2 = await course_repo.create_module(
        module_uid=f"b2-{suffix}", course_run_id=run.id, section_id=bash.id,
        slug="bash-2", title="Bash 2", position=1,
    )
    py1 = await course_repo.create_module(
        module_uid=f"p1-{suffix}", course_run_id=run.id, section_id=python.id,
        slug="py-1", title="Py 1",
    )
    for uid, module, slug in (
        ("o-redirect", bash1, "bash-redirect"),
        ("o-loops", bash2, "bash-loops"),
        ("o-funcs", py1, "py-funcs"),
    ):
        await course_repo.create_objective(
            objective_uid=f"{uid}-{suffix}", course_run_id=run.id, module_id=module.id,
            slug=slug, label=slug, status="approved",
        )
    return run, bash1, bash2, py1


async def test_untargeted_exercise_observes_its_own_section(
    course_repo: CourseRepository,
) -> None:
    """An exercise targeting nothing is scored, observed-only, against its section.

    Before this the secondary set was derived only from the sections of the
    *targeted* objectives, so an exercise targeting nothing had an empty rubric
    and banked no evidence however much the student demonstrated.
    """
    run, bash1, _bash2, _py1 = await _two_section_course(course_repo, "own")
    summarizer = _make_summarizer(course_repo)

    primary, secondary = await summarizer._tiered_objectives_for_exercise(
        _scoped_exercise(run.id, bash1.id, [])
    )

    assert primary == {}
    assert set(secondary) == {"bash-redirect", "bash-loops"}


async def test_untargeted_exercise_with_no_module_observes_the_active_rubric(
    course_repo: CourseRepository,
) -> None:
    """With neither targets nor a module there is no section to take; the whole
    started, practisable rubric is observed instead of nothing at all."""
    run, _bash1, _bash2, _py1 = await _two_section_course(course_repo, "nomod")
    summarizer = _make_summarizer(course_repo)

    primary, secondary = await summarizer._tiered_objectives_for_exercise(
        _scoped_exercise(run.id, None, [])
    )

    assert primary == {}
    assert set(secondary) == {"bash-redirect", "bash-loops", "py-funcs"}


async def test_explicit_section_scope_replaces_the_own_section_default(
    course_repo: CourseRepository,
) -> None:
    """An aidev exercise filed under a Python module but scoped to the Bash section
    observes Bash objectives, and not the Python ones its placement would imply."""
    run, _bash1, _bash2, py1 = await _two_section_course(course_repo, "sec")
    summarizer = _make_summarizer(course_repo)

    primary, secondary = await summarizer._tiered_objectives_for_exercise(
        _scoped_exercise(run.id, py1.id, [], sections=["bash"])
    )

    assert primary == {}
    assert set(secondary) == {"bash-redirect", "bash-loops"}


async def test_module_scope_observes_only_that_module(
    course_repo: CourseRepository,
) -> None:
    run, _bash1, _bash2, py1 = await _two_section_course(course_repo, "mod")
    summarizer = _make_summarizer(course_repo)

    _primary, secondary = await summarizer._tiered_objectives_for_exercise(
        _scoped_exercise(run.id, py1.id, [], modules=["bash-2"])
    )

    assert set(secondary) == {"bash-loops"}


async def test_scope_widens_a_targeted_exercise(course_repo: CourseRepository) -> None:
    """Targets keep their own sections; the scope adds to them."""
    run, _bash1, _bash2, py1 = await _two_section_course(course_repo, "wide")
    summarizer = _make_summarizer(course_repo)

    primary, secondary = await summarizer._tiered_objectives_for_exercise(
        _scoped_exercise(run.id, py1.id, ["py-funcs"], modules=["bash-1"])
    )

    assert set(primary) == {"py-funcs"}
    assert set(secondary) == {"bash-redirect"}


async def test_scope_respects_start_dates_exclusions_and_unknown_slugs(
    course_repo: CourseRepository,
) -> None:
    from datetime import datetime, timedelta, timezone

    run = await course_repo.create_run(
        run_uid="run-gates", template_id=None, slug="cs-gates", title="CS"
    )
    bash = await _section(course_repo, run.id, "bash")
    started = await course_repo.create_module(
        module_uid="m-started", course_run_id=run.id, section_id=bash.id,
        slug="started", title="Started",
    )
    future = await course_repo.create_module(
        module_uid="m-future", course_run_id=run.id, section_id=bash.id,
        slug="future", title="Future", position=1,
        starts_at=(datetime.now(timezone.utc) + timedelta(days=30)).isoformat(),
    )
    await course_repo.create_objective(
        objective_uid="o-ok", course_run_id=run.id, module_id=started.id,
        slug="ok", label="ok", status="approved",
    )
    await course_repo.create_objective(
        objective_uid="o-later", course_run_id=run.id, module_id=future.id,
        slug="later", label="later", status="approved",
    )
    excluded = await course_repo.create_objective(
        objective_uid="o-excluded", course_run_id=run.id, module_id=started.id,
        slug="excluded", label="excluded", status="approved",
    )
    await course_repo.update_objective(excluded.id, practice_excluded=True)
    await course_repo.create_objective(
        objective_uid="o-candidate", course_run_id=run.id, module_id=started.id,
        slug="candidate", label="candidate", status="candidate",
    )
    summarizer = _make_summarizer(course_repo)

    _primary, secondary = await summarizer._tiered_objectives_for_exercise(
        _scoped_exercise(
            run.id, None, [], sections=["bash", "no-such-section"], modules=["gone"]
        )
    )

    assert set(secondary) == {"ok"}
