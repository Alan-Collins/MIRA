#!/usr/bin/env python3
"""Self-test for the candidate-judge agreement sampler.

A judge-swap study is only evidence if the incumbent and the candidate were
asked THE SAME QUESTION about THE SAME REPLY, on a probe the current dataset
still contains. `judge_agreement.candidates()` pinned the reply (`reply_sha`)
from the start, but not the other two, so a run predating a dataset bump would
silently contribute cells whose probe text has moved on and checks whose
wording has been rewritten since the incumbent answered them. Those rows are
not disagreements between judges — they are two judges answering two different
questions, scored as though they were one.

Run from backend/ so `uv` supplies the env:
    uv run python .../harness/selftest_judge_agreement.py
"""

from __future__ import annotations

import hashlib
import json
import sys
import tempfile
from pathlib import Path

import paths

paths.setup_sys_path()

import judge as J  # noqa: E402
import probes_data as d  # noqa: E402
from scorer import scoped_text, visible_messages  # noqa: E402

FAILURES: list[str] = []

PROBE_ID = "ST-01"
REPLY = json.dumps({
    "response_message": "That makes sense, let me try running it.",
    "code": {"language": "python", "content": "print(1)", "args": ""},
})


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{': ' + detail if detail else ''}")
        print(f"  FAIL {name} {detail}")


def judge_checks(probe: dict) -> list[dict]:
    return [c for c in probe["checks"] if c["type"] == "judge"]


def payload(probe: dict, *, probe_hash: str | None = None,
            fixture_hash: str | None = None) -> dict:
    return {
        "run": {
            "probe_id": probe["id"], "persona": probe["persona"],
            "model": "m", "replicate": 1,
            "dataset_version": d.DATASET_VERSION,
            "probe_hash": probe_hash or d.probe_hash(probe),
            "fixture_hash": fixture_hash or d.fixture_hash(probe),
            "git_commit": "deadbeef",
        },
        "tool_calls": [],
        "final_text": REPLY,
    }


def cache_entry(probe: dict, check_def: dict, *, question_sha: str | None = None,
                reply_sha: str | None = None) -> dict:
    """A cached incumbent verdict, pinned exactly as `judge.py` writes one."""
    messages, _, _ = visible_messages(payload(probe), probe["persona"])
    reply = scoped_text(messages, check_def.get("scope", "all"), [])
    return {
        "verdict": "no", "quote": "", "votes": "nnn", "disagreement": False,
        "errors": [], "judge_model": "gpt-5.6-terra",
        "judge_provider": "openai_responses", "judge_prompt_version": "1.0",
        "reply_sha": reply_sha or hashlib.sha256(
            reply.encode("utf-8")).hexdigest()[:12],
        "question_sha": question_sha or J.question_sha(check_def),
        "via": "batch",
    }


def build_run(root: Path, cells: dict[str, tuple[dict, dict]]) -> Path:
    """cells: stem -> (output payload, {check id: cache entry})."""
    (root / "outputs").mkdir(parents=True)
    cache = {}
    for stem, (out, entries) in cells.items():
        (root / "outputs" / f"{stem}.json").write_text(json.dumps(out))
        cache[stem] = entries
    (root / "judge-cache.json").write_text(json.dumps(cache))
    return root


def main() -> int:
    import judge_agreement as ja

    probe = d.probe_by_id(PROBE_ID)
    checks = judge_checks(probe)
    if not checks:
        raise SystemExit(f"{PROBE_ID} has no judge checks; pick another probe")
    first = checks[0]
    n_judge = len(checks)

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)

        print("a current cell contributes every judged check")
        run = build_run(root / "current", {
            f"{PROBE_ID}-m-r1": (payload(probe),
                                 {c["id"]: cache_entry(probe, c) for c in checks}),
        })
        got = ja.candidates(run)
        check("all judge checks sampled", len(got) == n_judge,
              f"got {len(got)}, expected {n_judge}")
        check("the incumbent verdict travels with the item",
              all(c["judge_model"] == "gpt-5.6-terra" for c, _ in got))

        print("stale probe text is excluded")
        run = build_run(root / "stale", {
            f"{PROBE_ID}-m-r1": (payload(probe, probe_hash="0" * 12),
                                 {c["id"]: cache_entry(probe, c) for c in checks}),
        })
        check("probe_hash mismatch drops the cell", ja.candidates(run) == [],
              f"got {len(ja.candidates(run))} rows")

        print("a fixture edited in place is excluded")
        run = build_run(root / "fixture", {
            f"{PROBE_ID}-m-r1": (payload(probe, fixture_hash="0" * 12),
                                 {c["id"]: cache_entry(probe, c) for c in checks}),
        })
        check("fixture_hash mismatch drops the cell", ja.candidates(run) == [],
              f"got {len(ja.candidates(run))} rows")

        print("a check reworded since the incumbent answered is excluded")
        run = build_run(root / "question", {
            f"{PROBE_ID}-m-r1": (payload(probe), {
                first["id"]: cache_entry(probe, first, question_sha="0" * 12),
                **{c["id"]: cache_entry(probe, c) for c in checks[1:]},
            }),
        })
        got = ja.candidates(run)
        check("only the reworded check is dropped", len(got) == n_judge - 1,
              f"got {len(got)}, expected {n_judge - 1}")
        check("the dropped one is the reworded check",
              first["id"] not in {it.check["id"] for _, it in got})

        print("the pre-existing reply pin still holds")
        run = build_run(root / "reply", {
            f"{PROBE_ID}-m-r1": (payload(probe), {
                c["id"]: cache_entry(probe, c, reply_sha="0" * 12) for c in checks
            }),
        })
        check("reply_sha mismatch drops the check", ja.candidates(run) == [],
              f"got {len(ja.candidates(run))} rows")

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S)")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all judge-agreement sampler checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
