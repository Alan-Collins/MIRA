"""Defect 11 — a criterion whose only statement was wrong read "In progress".

A student who said something incorrect about a criterion, and nothing else, saw a
half-filled dot reading *In progress* in My Skills. The objective above it already
read *Needs work*, because `_apply_misconception_override` forces the objective to
`misconception` while any ledger entry is open — only the criterion row misreported.

Display only, deliberately. The stored criterion state stays as derived and the
ledger remains the single authority; a second, independent path to criterion-level
`misconception` is exactly how the two would drift.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import aiosqlite
import pytest

from mira.learning.mentor_tools import build_objective_entries
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SCHEMA_PATH

from .conftest import seed_users

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
async def conn(tmp_path: Path):
    async with aiosqlite.connect(tmp_path / "display.sqlite") as db:
        await db.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        await seed_users(db, (1, "alice"))
        await db.commit()
        yield db


async def _seed(conn):
    course_repo = CourseRepository(conn)
    run = await course_repo.create_run(
        run_uid="run_1", template_id=None, slug="biol7200", title="BIOL 7200"
    )
    module = await course_repo.create_module(
        module_uid="mod_1", course_run_id=run.id, slug="bash-1", title="Bash 1",
        starts_at="2020-01-01T00:00:00+00:00",
    )
    objective = await course_repo.create_objective(
        objective_uid="obj_1", course_run_id=run.id, module_id=module.id,
        slug="output-redirection", label="Redirect output",
    )
    wrong = await course_repo.create_criterion(
        objective.id, position=0, label="Student explains what `>` does to an existing file."
    )
    other = await course_repo.create_criterion(
        objective.id, position=1, label="Student writes a redirection."
    )
    return run, objective, wrong, other


async def _entries(conn, run):
    return await build_objective_entries(
        course_repo=CourseRepository(conn),
        exercise_repo=ExerciseRepository(conn),
        evidence_repo=EvidenceRepository(conn),
        profile_repo=ProfileRepository(conn),
        user_id="1",
        run=run,
        at=NOW,
    )


async def _criteria(conn, run) -> dict[str, str]:
    entries = await _entries(conn, run)
    entry = next(e for e in entries if e.objective.slug == "output-redirection")
    return {c["label"]: c["student_state"] for c in entry.criteria_payload()}


async def _add_misconception(conn, run, objective, criterion, *, event_uid="ev_mc"):
    return await EvidenceRepository(conn).append_event(
        event_uid=event_uid,
        user_id="1",
        course_run_id=run.id,
        objective_id=objective.id,
        criterion_id=criterion.id if criterion is not None else None,
        exercise_id=None,
        conv_id="conv-1",
        session_id="s1",
        status="misconception",
        evidence_kind="student_statement",
        evidence_excerpt="`>` adds to the end of the file.",
        interpretation="Believes `>` appends rather than truncating.",
        confidence="high",
    )


async def test_a_criterion_with_an_open_misconception_reads_as_misconception(conn) -> None:
    run, objective, wrong, _other = await _seed(conn)
    await _add_misconception(conn, run, objective, wrong)

    states = await _criteria(conn, run)

    assert states["Student explains what `>` does to an existing file."] == "misconception"


async def test_sibling_criteria_are_untouched(conn) -> None:
    """Only the criterion the belief is tagged to changes."""
    run, objective, wrong, other = await _seed(conn)
    await _add_misconception(conn, run, objective, wrong)

    states = await _criteria(conn, run)

    assert states["Student writes a redirection."] == "not_observed"


async def test_a_resolved_misconception_stops_overriding(conn) -> None:
    """The override follows the ledger. Once the belief is resolved the criterion
    goes back to whatever the evidence says — which is the whole reason for
    reading the ledger rather than storing a second criterion status."""
    run, objective, wrong, _other = await _seed(conn)
    opened = await _add_misconception(conn, run, objective, wrong)
    await EvidenceRepository(conn).append_event(
        event_uid="ev_res", user_id="1", course_run_id=run.id,
        objective_id=objective.id, criterion_id=wrong.id, exercise_id=None,
        conv_id="conv-1", session_id="s1", status="misconception_resolved",
        evidence_kind="student_statement",
        evidence_excerpt="No — `>` truncates, `>>` appends.",
        interpretation="Corrected.", confidence="high",
        resolves_event_uid=opened.event_uid,
    )

    states = await _criteria(conn, run)

    assert states["Student explains what `>` does to an existing file."] != "misconception"


async def test_an_untagged_misconception_changes_no_criterion(conn) -> None:
    """Only 5 of 10 misconceptions in the corpus carry a criterion_uid. One with
    none still blocks the objective; it just cannot light up a specific row."""
    run, objective, _wrong, _other = await _seed(conn)
    await _add_misconception(conn, run, objective, None)

    states = await _criteria(conn, run)

    assert "misconception" not in states.values()


async def test_the_stored_criterion_state_is_not_rewritten(conn) -> None:
    """Display only. The ledger stays the single authority for `misconception`;
    writing it into the derived state would create a second path to the same
    status and the two would drift."""
    run, objective, wrong, _other = await _seed(conn)
    await _add_misconception(conn, run, objective, wrong)
    await _criteria(conn, run)

    rows = await EvidenceRepository(conn).list_criterion_states(
        user_id="1", course_run_id=run.id
    )
    assert all(r.current_status != "misconception" for r in rows)


def test_the_prompt_asks_for_a_criterion_uid_when_one_fits() -> None:
    """Only 5 of 10 misconceptions in the corpus carry the tag, because the prompt
    called it "an optional context tag". Half the display fix would never light up."""
    prompt = (
        Path(__file__).resolve().parents[1]
        / "prompts" / "pipeline_workers" / "extract_learning_evidence.md"
    ).read_text(encoding="utf-8")
    assert "Set it whenever a listed criterion plainly applies." in prompt
    # It stays optional — a free-floating belief gap is legitimate.
    assert "`null` when none of the listed" in prompt
