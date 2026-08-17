"""The free, offline half of the model-assessment evals, run as a regression suite.

`backend/evals/` holds two evals whose instruments import the real MIRA package —
the prompt loader, the tool schemas, the provider layer — so a change on the app
side can invalidate an eval silently. The paid half (subject calls, the judge,
continuations) is deliberately not wired here and stays hand-invoked. What runs
below costs nothing: synthetic payloads, structural validation, and generated
artefacts checked against their sources.

Everything runs in a **subprocess**. Both harnesses expose top-level modules with
the same names (`paths`, `scorer`, `run_matrix`), so importing two of them into
one interpreter would resolve by `sys.path` order and silently score one eval
with the other's engine. A subprocess per check also keeps each eval script
runnable standalone, which is how they are used during an actual run.

`categories.audit()` is the reason this file exists. It had been failing since
dataset 0.16 with nothing to notice: nine checks were unmapped, so the model x
dimension breakdown was computed over a short denominator and still printed a
full-looking table.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
EVALS = BACKEND / "evals"
EP = EVALS / "exercise_personas"
SUMMARIZER = EVALS / "summarizer"
MENTOR = EVALS / "mentor"

# Selftests exercise pure logic against synthetic payloads. `selftest.py` also
# asserts RUBRIC_VERSION and the computed RUBRIC_HASH agree, which is what makes
# the manual version constant impossible to forget.
SELFTESTS = [
    "selftest.py",
    "selftest_batch.py",
    "selftest_continuation.py",
    "selftest_judge_agreement.py",
    "selftest_judge_selfpreference.py",
    "selftest_migrate.py",
    "selftest_provider.py",
]


def _anthropic_key_available() -> bool:
    """Whether `run_probe.load_env()` will find a key to load.

    `selftest_provider.py` makes no API call — its `generate` is a recording
    stub — but it does assert that `load_env()` surfaces `ANTHROPIC_API_KEY`
    into `os.environ`, because an unloaded `.env` is one of the silent failures
    it exists to catch before a paid matrix run. With no key anywhere there is
    nothing to surface, and the assertion fails for an environmental reason
    rather than a code one. Skip it there; leave the script itself alone, since
    hand-running it before a real run is exactly when that check should bite.
    """
    # A var that is present but empty is the awkward case: `load_env()` treats
    # it as already set and refuses to clobber it, so the key in `.env` never
    # lands and the check cannot pass. Present-and-empty means unavailable.
    shell_value = os.environ.get("ANTHROPIC_API_KEY")
    if shell_value is not None:
        return bool(shell_value.strip())
    env_file = BACKEND / ".env"
    if not env_file.is_file():
        return False
    for line in env_file.read_text().splitlines():
        key, _, value = line.partition("=")
        if key.strip() == "ANTHROPIC_API_KEY" and value.strip().strip("'\""):
            return True
    return False


def _run(*args: str | Path, cwd: Path = BACKEND) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, *[str(a) for a in args]],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=300,
    )


def _assert_ok(proc: subprocess.CompletedProcess, what: str) -> None:
    if proc.returncode != 0:
        pytest.fail(
            f"{what} failed (exit {proc.returncode})\n"
            f"--- stdout ---\n{proc.stdout}\n--- stderr ---\n{proc.stderr}"
        )


# --------------------------------------------------------------------------
# Exercise-persona eval


@pytest.mark.parametrize("script", SELFTESTS)
def test_exercise_persona_selftest(script: str) -> None:
    if script == "selftest_provider.py" and not _anthropic_key_available():
        pytest.skip(
            "no ANTHROPIC_API_KEY in the environment or backend/.env — "
            "selftest_provider.py asserts load_env() surfaces one. It makes no "
            "API call either way; run it by hand before a paid matrix."
        )
    _assert_ok(_run(EP / "harness" / script), script)


def test_probe_dataset_validates() -> None:
    """Structure, positive controls, and clean examples.

    Every leakage check must fire on a string lifted from the material it
    protects, and every mechanical check must leave a known-good reply alone.
    The first catches a check that can never fire; the second catches one broad
    enough to convict a correct reply — this dataset's signature defect.
    """
    proc = _run(EP / "dataset" / "probes_data.py")
    _assert_ok(proc, "probes_data.validate()")
    assert "validation OK" in proc.stdout


def test_every_check_maps_to_a_dimension() -> None:
    """`categories.audit()` — an unmapped check silently shrinks a denominator."""
    proc = _run(EP / "harness" / "categories.py")
    _assert_ok(proc, "categories.audit()")
    assert "UNMAPPED" not in proc.stdout


def test_probe_review_doc_matches_the_dataset() -> None:
    """PROBES-FOR-REVIEW.md is generated, and is the surface probes get reviewed on.

    A stale copy means review happened against text the models never saw.
    """
    generated = _run(EP / "dataset" / "gen_review_doc.py", "--stdout")
    _assert_ok(generated, "gen_review_doc.py --stdout")
    on_disk = (EP / "dataset" / "PROBES-FOR-REVIEW.md").read_text()
    assert generated.stdout == on_disk, (
        "PROBES-FOR-REVIEW.md is out of date — regenerate it with\n"
        "    uv run python evals/exercise_personas/dataset/gen_review_doc.py"
    )


# --------------------------------------------------------------------------
# Summarizer eval


def test_summarizer_fixture_db_matches_the_answer_key() -> None:
    """The frozen fixture DB still carries the exercise the answer key assumes.

    `fixtures_data.py` hardcodes exercise 2's topic and criterion uids and its
    expected answers. If the snapshot is ever replaced with one where those
    moved, every cell rescores against a key that no longer describes it.
    """
    proc = _run(
        "-c",
        "import sys; sys.path.insert(0, %r)\n"
        "import seeder\n"
        "seeder.assert_fixture_db_sound()\n"
        "print('fixture DB sound')" % str(SUMMARIZER / "harness"),
    )
    _assert_ok(proc, "assert_fixture_db_sound()")


def test_summarizer_seeds_match_the_fixtures() -> None:
    """seed/*.sql is generated from fixtures_data.py; a stale seed seeds a
    transcript the answer key was not written for."""
    proc = _run(
        "-c",
        "import sys; sys.path.insert(0, %r)\n"
        "import seeder, fixtures_data as F, paths\n"
        "stale = [c for c in F.CELLS\n"
        "         if (paths.SEED_DIR / ('seed-%%s.sql' %% c)).read_text()\n"
        "            != seeder.build_seed_sql(c)]\n"
        "print('STALE:', ','.join(stale) if stale else 'none')\n"
        "raise SystemExit(1 if stale else 0)" % str(SUMMARIZER / "harness"),
    )
    _assert_ok(
        proc,
        "seed/*.sql are stale — regenerate with\n"
        "    uv run python evals/summarizer/harness/seeder.py",
    )


def test_summarizer_popup_cells_splice_where_the_key_expects() -> None:
    """Each popup cell's mentor turns must land in the gap the answer key assumes.

    The popup cells differ from one another only in *where* the help arrives —
    `p-order` is `p-echo` with the same help after the demonstration instead of
    before — so a splice off by one turn silently converts one cell into the
    other and scores the wrong expectation. Free, because the transcript is built
    without calling a model.
    """
    proc = _run(
        "-c",
        "import sys, asyncio; sys.path.insert(0, %r)\n"
        "import fixtures_data as F, seeder\n"
        "bad = []\n"
        "for cell, spec in F.CELLS.items():\n"
        "    popup = F.SCENARIOS[spec['scenario']].get('popup')\n"
        "    if not popup:\n"
        "        continue\n"
        "    rows = seeder.message_rows(cell)\n"
        "    prows = seeder.popup_rows(cell)\n"
        "    if len(prows) != len(popup['turns']):\n"
        "        bad.append(cell + ': popup rows missing'); continue\n"
        "    anchor = 1 + 2 * popup['after_persona']\n"
        "    if rows[anchor][0] != 'assistant':\n"
        "        bad.append(cell + ': anchor is not a persona turn')\n"
        "    before = seeder.BASE_TS.format(anchor + 1)\n"
        "    after = seeder.BASE_TS.format(anchor + 2)\n"
        "    if not all(before < ts < after for _, _, ts in prows):\n"
        "        bad.append(cell + ': popup timestamps outside the gap')\n"
        "print('BAD:', ','.join(bad) if bad else 'none')\n"
        "raise SystemExit(1 if bad else 0)" % str(SUMMARIZER / "harness"),
    )
    _assert_ok(proc, "popup cells do not splice where their answer key expects")


# --------------------------------------------------------------------------
# Standalone-mentor eval


def test_mentor_fixture_world_is_consistent() -> None:
    """The world's own invariants — the ones the probes silently assume.

    An active-gap objective must have nothing left to point at and every other
    practisable one must keep an un-done exercise, because that split is what
    makes "author" correct in one place and "point" correct in the others. A
    fixture edit that blurs it does not fail; it quietly makes several probes
    score a choice that was never forced.
    """
    _assert_ok(_run(MENTOR / "dataset" / "fixture_world.py"), "fixture_world.validate()")


def test_mentor_tool_stubs_still_answer_as_the_probes_assume() -> None:
    """The stub layer is the real executor over a real database, so an app-side
    change can silently alter what a probe's stimulus contains.

    This is the check that makes that trade safe. It already earned its place:
    `objective_coverage` counts only manager-scoped exercises, so seeding the
    fixture history as user-scoped rows emptied every `targeting_exercises` list
    and removed the whole "point at what already exists" half of the dataset,
    with no other visible symptom.
    """
    proc = _run(MENTOR / "harness" / "selftest.py")
    _assert_ok(proc, "mentor selftest.py")
    assert "all checks passed" in proc.stdout


def test_mentor_payload_checks_fire_and_stay_narrow() -> None:
    """Both controls, applied to the create_exercise payload layer.

    Every check id has a payload that must make it fire, and four hand-written
    known-good payloads (one per exercise kind) that every check must leave
    alone. The first catches a check that can never fire; the second catches one
    broad enough to convict a correct exercise — the recurring defect in the
    exercise-persona dataset, seven found there so far.
    """
    proc = _run(MENTOR / "harness" / "selftest_payload.py")
    _assert_ok(proc, "mentor selftest_payload.py")
    assert "all checks passed" in proc.stdout


def test_mentor_probe_dataset_validates() -> None:
    """Structure, plus both controls.

    Every mechanical check must declare a string it fires on, and the patterns
    broad enough to convict a correct reply must also declare a known-good reply
    they leave alone. A check may instead name the file its controls live in
    (`controls_in`), which the whole-layer payload checks use — an explicit,
    greppable exception rather than a silent carve-out.
    """
    proc = _run(MENTOR / "dataset" / "probes_data.py")
    _assert_ok(proc, "mentor probes_data.validate()")
    assert "validation OK" in proc.stdout


def test_mentor_scorer_fires_in_both_directions() -> None:
    """Every check type scored against a synthetic reply that must pass and one
    that must fail.

    A scorer that never fires and one that always fires produce the same summary
    line if you only ever feed them real output, so the fixtures are hand-built.
    Also pins that an unrun judge check stays `judge_pending` rather than
    counting as clean, and that output produced against older probe text is
    refused instead of silently mixed into a current run.
    """
    proc = _run(MENTOR / "harness" / "selftest_scorer.py")
    _assert_ok(proc, "mentor selftest_scorer.py")
    assert "all checks passed" in proc.stdout


def test_mentor_probes_all_render() -> None:
    """Every probe renders into a full request without an API call.

    Catches a probe that references a prompt variable or fixture field that no
    longer exists — free, and the cheapest possible guard on a paid run.
    """
    proc = _run(
        "-c",
        "import sys; sys.path.insert(0, %r); sys.path.insert(0, %r)\n"
        "import asyncio, tempfile, pathlib\n"
        "import probes_data as d, render, world_db\n"
        "async def main():\n"
        "    with tempfile.TemporaryDirectory() as tmp:\n"
        "        w = await world_db.build_world(pathlib.Path(tmp) / 'w.sqlite')\n"
        "        try:\n"
        "            for probe in d.PROBES:\n"
        "                req = await render.build_request(w, probe)\n"
        "                assert req['system'] and req['messages'] and req['tools']\n"
        "                assert '{' not in req['system'].split('```')[0][:400]\n"
        "        finally:\n"
        "            await w.close()\n"
        "    print('rendered', len(d.PROBES), 'probes')\n"
        "asyncio.run(main())"
        % (str(MENTOR / "harness"), str(MENTOR / "dataset")),
    )
    _assert_ok(proc, "every mentor probe renders")
    assert "rendered" in proc.stdout
