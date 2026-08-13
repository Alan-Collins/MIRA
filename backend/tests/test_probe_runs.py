"""Probe-run capture for ``ai_assisted_dev``: the student's experiment record.

In this kind the student never sees the tool's source, so their evidence is not
the code they wrote to *solve* anything — it is the bash they wrote to *find
out*. Each Run is one experiment: a hypothesis converted into a script, and the
output that confirmed or refuted it. Nothing else in the session records that.

Before this, a probe run left almost no trace: the script overwrote a single
``sessions.code_snapshot_content`` column (so only the last one survived) and
the output was broadcast to the browser and dropped entirely.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from mira.auth.models import UserRef
from mira.execution.types import RunResult
from mira.storage.evidence_repository import EvidenceRepository, resolve_probe_runs
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


@pytest.fixture
async def repo(tmp_path: Path):
    r = SqliteRepository(tmp_path / "t.sqlite")
    await r.connect()
    from .conftest import seed_users
    await seed_users(r._conn, (1, "alice"))
    try:
        yield r
    finally:
        await r.close()


@pytest.fixture
async def probes(repo: SqliteRepository):
    ex = await ExerciseRepository(repo._conn).create(
        kind="ai_assisted_dev", title="Sequence stats"
    )
    await repo.ensure_session("aidev-a", kind="ai_assisted_dev", user_id=1)
    evidence = EvidenceRepository(repo._conn)

    async def record(script: str, stdout: str = "", stderr: str = "", exit_code: int = 0):
        return await evidence.create_probe_run(
            conv_id="aidev-a", exercise_id=ex.id, user_id="1",
            script=script, args="", exit_code=exit_code, stdout=stdout, stderr=stderr,
        )

    return evidence, record


# ---------------------------------------------------------------------------
# the record itself
# ---------------------------------------------------------------------------


async def test_each_run_is_its_own_row_in_order(probes) -> None:
    """The sequence *is* the evidence: `cat out.txt` finding nothing, then
    `cat -A out.txt` revealing trailing whitespace, is a refined hypothesis.
    Keeping only the latest script would collapse that to a single probe."""
    evidence, record = probes
    await record("cat out.txt", stdout="hello ")
    await record("cat -A out.txt", stdout="hello $")

    runs = await evidence.list_probe_runs(conv_id="aidev-a")

    assert [r.seq for r in runs] == [1, 2]
    assert [r.script for r in runs] == ["cat out.txt", "cat -A out.txt"]
    assert [r.stdout for r in runs] == ["hello ", "hello $"]


async def test_a_failing_probe_is_kept(probes) -> None:
    """Bad bash is evidence too — in an intro course, often the most useful
    kind. Only a run that never executed is skipped."""
    evidence, record = probes
    await record("seqstat --min-len", stderr="unknown option", exit_code=2)

    run = (await evidence.list_probe_runs(conv_id="aidev-a"))[0]

    assert run.exit_code == 2
    assert run.stderr == "unknown option"


# ---------------------------------------------------------------------------
# dedupe: adjacent repeats cost nothing, but a changed *result* always lands
# ---------------------------------------------------------------------------


async def test_identical_rerun_stores_pointers_not_copies(probes) -> None:
    """Each run is a throwaway container seeded from manager-authored files, so
    an identical script from an identical starting state is a true duplicate.
    NULL means "same as the previous run"."""
    evidence, record = probes
    await record("seqstat in.fa", stdout="3 sequences")
    await record("seqstat in.fa", stdout="3 sequences")

    runs = await evidence.list_probe_runs(conv_id="aidev-a")

    assert runs[1].script is None
    assert runs[1].stdout is None
    assert runs[1].stderr is None
    assert runs[1].exit_code == 0


async def test_same_script_different_output_keeps_the_output(probes) -> None:
    """"I ran it twice and got different answers" is a real hypothesis about
    nondeterminism, and the only way to see it is to keep the second output."""
    evidence, record = probes
    await record("seqstat in.fa", stdout="3 sequences")
    await record("seqstat in.fa", stdout="4 sequences")

    runs = await evidence.list_probe_runs(conv_id="aidev-a")

    assert runs[1].script is None, "the script did not change"
    assert runs[1].stdout == "4 sequences", "but the result did"


async def test_dedupe_is_adjacent_only(probes) -> None:
    """Going back to an earlier probe is a deliberate act — a control, or a
    re-test after learning something. It is stored in full, not as a pointer to
    a run several steps back."""
    evidence, record = probes
    await record("seqstat in.fa", stdout="3")
    await record("seqstat -m 5 in.fa", stdout="1")
    await record("seqstat in.fa", stdout="3")

    runs = await evidence.list_probe_runs(conv_id="aidev-a")

    assert runs[2].script == "seqstat in.fa"
    assert runs[2].stdout == "3"


async def test_resolve_fills_the_chain_forward(probes) -> None:
    """Consumers that want plain rows (a manager reading a debrief) get the
    pointers resolved; the extractor keeps the raw rows so a repeat stays
    visible *as* a repeat."""
    evidence, record = probes
    await record("seqstat in.fa", stdout="3 sequences")
    await record("seqstat in.fa", stdout="3 sequences")

    resolved = resolve_probe_runs(await evidence.list_probe_runs(conv_id="aidev-a"))

    assert [r.script for r in resolved] == ["seqstat in.fa", "seqstat in.fa"]
    assert [r.stdout for r in resolved] == ["3 sequences", "3 sequences"]


async def test_huge_output_is_capped_at_write(probes) -> None:
    """One `find /` can outweigh a whole session. The cap is generous enough to
    stay useful to a manager and bounded enough that the DB cannot run away;
    the prompt truncates again, harder."""
    evidence, record = probes
    await record("find / -type f", stdout="x" * 50_000)

    run = (await evidence.list_probe_runs(conv_id="aidev-a"))[0]

    assert run.stdout is not None
    assert len(run.stdout) < 50_000
    assert "elided" in run.stdout


# ---------------------------------------------------------------------------
# capture point: every Run, in aidev sessions only
# ---------------------------------------------------------------------------


class _Runner:
    def __init__(self) -> None:
        self.result = RunResult(stdout="probe output", stderr="", exit_code=0)

    async def run(self, script: str, language: str, args: str = "", **kwargs) -> RunResult:
        return self.result


async def _service(repo: SqliteRepository, exercise, runner):
    from mira.orchestration.chat_service import ChatService
    from mira.personas.prompt_loader import PromptLoader
    from mira.personas.registry import build_default_registry
    from mira.ws.connection_manager import ConnectionManager

    class _ExRepo:
        async def get(self, exercise_id: int):
            return exercise

    service = ChatService(
        repo=repo, llm=AsyncMock(), runner=runner,
        prompt_loader=PromptLoader(Path(__file__).resolve().parents[1] / "prompts"),
        personas=build_default_registry(), conn_manager=ConnectionManager(),
        exercise_repo=_ExRepo(), evidence_repo=EvidenceRepository(repo._conn),
    )
    return service


async def test_pressing_run_records_the_probe(repo: SqliteRepository) -> None:
    ex = await ExerciseRepository(repo._conn).create(
        kind="ai_assisted_dev", title="Sequence stats"
    )
    await repo.ensure_session("aidev-run", kind="ai_assisted_dev", user_id=1)
    service = await _service(repo, ex, _Runner())
    service._session_exercise["aidev-run"] = ex

    await service.on_run_code(
        conv_id="aidev-run", language="bash", content="printf 'a\\n' > f; seqstat f",
        user=UserRef(id=1, username="alice"),
    )

    runs = await EvidenceRepository(repo._conn).list_probe_runs(conv_id="aidev-run")
    assert len(runs) == 1
    assert runs[0].script == "printf 'a\\n' > f; seqstat f"
    assert runs[0].stdout == "probe output"


async def test_other_kinds_record_nothing(repo: SqliteRepository) -> None:
    """Pair coding and broken code already have hidden-test runs and a code
    snapshot that means what it says; a probe record there would be noise."""
    ex = await ExerciseRepository(repo._conn).create(kind="pair_coding", title="P")
    await repo.ensure_session("pair-x", kind="pair_coder", user_id=1)
    service = await _service(repo, ex, _Runner())
    service._session_exercise["pair-x"] = ex

    await service.on_run_code(
        conv_id="pair-x", language="python", content="print(1)",
        user=UserRef(id=1, username="alice"),
    )

    assert await EvidenceRepository(repo._conn).list_probe_runs(conv_id="pair-x") == []
