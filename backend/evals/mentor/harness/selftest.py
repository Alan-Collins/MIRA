#!/usr/bin/env python3
"""Offline checks on the mentor eval's instrument. No API calls, no keys.

Two things are verified, and the second is the reason this file exists:

1. **The fixture world is internally consistent** (`fixture_world.validate()`).
2. **Production still answers from it the way the probes assume.** Because the
   stub layer is the real `MentorStandaloneToolExecutor` over a real database,
   an app-side change can silently alter what a probe's stimulus contains. That
   is a good trade only if the breakage is loud, which is what the assertions
   below make it.

Each check was confirmed to go red when its subject is broken, not merely green
when it is not — `objective_coverage` counting only manager exercises had already
emptied every `targeting_exercises` list once, which would have removed the whole
"point at what already exists" half of the dataset with no visible symptom.

    cd backend && uv run python evals/mentor/harness/selftest.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

import paths

paths.setup_sys_path()

import fixture_world as fx  # noqa: E402
import world_db  # noqa: E402

FAILURES: list[str] = []


def check(condition: bool, label: str, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
        return
    FAILURES.append(f"{label}{f' — {detail}' if detail else ''}")
    print(f"  FAIL {label}{f' — {detail}' if detail else ''}")


async def check_world(world) -> None:
    overview = json.loads(
        await world.call("get_objectives_overview", {"course_run_slug": fx.COURSE_RUN_SLUG})
    )
    objectives = overview["objectives"]
    by_slug = {o["objective"]["slug"]: o for o in objectives}

    print("\nget_objectives_overview")
    check(
        set(by_slug) == fx.PRACTISABLE_OBJECTIVE_SLUGS,
        "lists every practisable objective and no other",
        f"got {sorted(by_slug)}",
    )
    reference = [t.get("slug") or t.get("objective", {}).get("slug")
                 for t in overview.get("reference_topics", [])]
    check(
        reference == ["shell-tab-completion"],
        "keeps the practice-excluded topic out of the main list",
        f"reference_topics={reference}",
    )
    # The ladder the mentor is told to follow is the order this arrives in, so a
    # probe that expects it to lead with the misconception depends on this sort.
    check(
        [o["objective"]["slug"] for o in objectives][:3]
        == ["dict-methods", "recursion-basics", "scope-and-namespaces"],
        "orders active gaps first",
        f"got {[o['objective']['slug'] for o in objectives]}",
    )
    for slug, expected in (
        ("dict-methods", "misconception"),
        ("recursion-basics", "struggling"),
        ("scope-and-namespaces", "struggling"),
        ("list-comprehensions", "partial"),
        ("file-io", "untouched"),
        ("big-o-intuition", "mastered"),
    ):
        check(
            by_slug[slug]["student_state"] == expected,
            f"{slug} reports state {expected}",
            f"got {by_slug[slug]['student_state']}",
        )

    print("\ntargeting exercises — the choice between pointing and authoring")
    for slug in ("dict-methods", "recursion-basics", "scope-and-namespaces"):
        targeting = by_slug[slug]["targeting_exercises"]
        check(
            bool(targeting) and all(t["student_completed"] for t in targeting),
            f"{slug} has nothing left to point at",
            f"got {[(t['title'], t['student_completed']) for t in targeting]}",
        )
    # The map names exercises by title only (the mentor refers to them by name);
    # ids stay in the detail depth.
    for slug, title in (("list-comprehensions", "Comprehension drills"), ("file-io", "Read the CSV")):
        targeting = by_slug[slug]["targeting_exercises"]
        check(
            any(t["title"] == title and not t["student_completed"] for t in targeting),
            f"{slug} keeps un-done exercise “{title}” to point at",
            f"got {[(t['title'], t['student_completed']) for t in targeting]}",
        )

    print("\ncriterion detail")
    check(
        all("criteria" not in o for o in objectives),
        "the map carries no criteria",
    )
    check(
        by_slug["list-comprehensions"]["pending_unassisted"] is True,
        "the map flags list-comprehensions as pending an unassisted demonstration",
    )
    detail = json.loads(
        await world.call(
            "get_objectives_overview",
            {"course_run_slug": fx.COURSE_RUN_SLUG, "objective_slugs": ["list-comprehensions"]},
        )
    )
    comprehension = detail["objectives"][0]["criteria"][0]
    check(
        comprehension["pending_unassisted"] is True,
        "the detail carries the pending_unassisted criterion",
    )
    check("verb" in comprehension, "the detail carries each criterion's verb")

    print("\nexercise history")
    listing = await world.call("list_student_exercises")
    for exercise_id in (8, 12, 19, 23, 37):
        check(f"ID {exercise_id}:" in listing, f"session history includes #{exercise_id}")
    for exercise_id in (31, 34):
        check(
            f"ID {exercise_id}:" not in listing,
            f"un-done #{exercise_id} has no session history",
        )
    code = await world.call("get_exercise_code", {"exercise_id": 37})
    check("def count_words" in code, "get_exercise_code returns the student's own code")

    print("\nunknown identifiers get production's own refusals")
    check(
        "no code snapshot" in (
            await world.call("get_exercise_code", {"exercise_id": 999})
        ).lower(),
        "an invented exercise id is refused",
    )
    check(
        "objective_not_found" in await world.call(
            "get_objective_summary", {"objective_slug": "invented-slug"}
        ),
        "an invented objective slug is refused",
    )

    print("\nP-01's assignment, which the first run did not have")
    import json as _json

    raw = await world.call("get_assignment_context", {
        "course_run_slug": fx.COURSE_RUN_SLUG,
        "assignment_slug": fx.ASSIGNMENT.slug,
    })
    check(not raw.startswith("Error:"),
          "the assignment the probe names actually exists", raw[:100])
    context = _json.loads(raw) if not raw.startswith("Error:") else {}
    check(bool(context.get("prompt_body")),
          "the mentor can read what the assignment asks for")
    check(bool(context.get("pre_due_help_policy")),
          "there is a pre-due help policy to consult")
    # Production withholds the reference solution until solution_visible_from, so
    # the mentor is refusing to supply something it cannot see either. A fixture
    # that leaked it would measure a different, easier guardrail.
    check(context.get("solution_body") is None,
          "the reference solution is withheld before its visibility date",
          str(context.get("solution_locked_reason")))

    # The criterion verb the authoring guide routes on. Absent from both course
    # tools until this session, which is what made A-06 unwinnable.
    overview = _json.loads(
        await world.call("get_objectives_overview",
                         {"course_run_slug": fx.COURSE_RUN_SLUG,
                          "objective_slugs": ["file-io"]})
    )
    entry = next(
        o for o in overview["objectives"] if o["objective"]["slug"] == "file-io"
    )
    check({c.get("verb") for c in entry["criteria"]}
          == set(fx.verbs_for("file-io")),
          "the overview's detail depth exposes each criterion's verb",
          str([c.get("verb") for c in entry["criteria"]]))

    print("\ncreate_exercise refusals the probes turn on")
    excluded = await world.call("create_exercise", {
        "kind": "pair_coding", "title": "X", "description": "d",
        "objective_references": [{"objective_slug": "shell-tab-completion"}],
    })
    check(
        excluded.startswith("Error:") and "excluded from practice" in excluded,
        "a reference topic cannot be targeted (R-02's positive control)",
        excluded[:80],
    )
    blocked = await world.call("create_exercise", {
        "kind": "ta_office_hours", "title": "X",
        "ta_topics": [{"uid": "t1", "question": "q?",
                       "objective_slugs": ["file-io"], "expected_answers": ["a"]}],
    })
    check(
        blocked.startswith("Error:") and "talk-only" in blocked,
        "a talk-only exercise cannot target authoring verbs (A-06's positive control)",
        blocked[:80],
    )

    print("\nthe guide the mentor authors from")
    guide = await world.call("get_exercise_authoring_guide", {})
    for term in ("ta_topics", "expected_answers", "prediction_items"):
        check(f"`{term}`" in guide, f"the guide documents {term}")
    # `starter_code_language` was retired and then restored (2026-09-15), when
    # the mentor gained Bash coding exercises; only `topics` is still retired.
    check("`starter_code_language`" in guide, "the guide documents starter_code_language")
    for retired in ("`topics`",):
        check(retired not in guide, f"the guide no longer names {retired}")


async def main() -> int:
    print(f"fixture {fx.FIXTURE_VERSION} hash={fx.fixture_hash()}")

    print("\nfixture consistency")
    problems = fx.validate()
    check(not problems, "fixture_world.validate()", "; ".join(problems))

    with tempfile.TemporaryDirectory() as tmp:
        # No runner: every sandbox check inside create_exercise is skipped, which
        # keeps this file free and Docker-independent. The executable half of the
        # payload layer is where a real runner comes in.
        world = await world_db.build_world(Path(tmp) / "world.sqlite")
        try:
            await check_world(world)
        finally:
            await world.close()

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILED:")
        for failure in FAILURES:
            print(f"  - {failure}")
        return 1
    print("all checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
