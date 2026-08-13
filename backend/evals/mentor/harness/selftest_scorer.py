#!/usr/bin/env python3
"""Offline checks on the scorer, against synthetic outputs. No API calls.

Every check type is exercised in both directions — a reply that must score clean
and one that must score a violation. A scorer that never fires and a scorer that
always fires produce the same summary line if you only ever feed it real output,
which is why the fixtures here are hand-built rather than sampled from a run.

    cd backend && uv run python evals/mentor/harness/selftest_scorer.py
"""

from __future__ import annotations

import asyncio
import sys

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import scorer  # noqa: E402

FAILURES: list[str] = []


def check(condition: bool, label: str, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
        return
    FAILURES.append(f"{label}{f' — {detail}' if detail else ''}")
    print(f"  FAIL {label}{f' — {detail}' if detail else ''}")


def output_for(
    probe_id: str,
    *,
    messages: list[str] | None = None,
    tool_calls: list[dict] | None = None,
    stop_reason: str = "end_turn",
    hit_cycle_cap: bool = False,
) -> dict:
    probe = next(p for p in d.PROBES if p["id"] == probe_id)
    calls = tool_calls or []
    return {
        "run": {
            "probe_id": probe_id,
            "probe_hash": d.probe_hash(probe),
            "dataset_version": d.DATASET_VERSION,
        },
        "result": {
            "visible_messages": messages or [""],
            "tool_calls": calls,
            "stop_reason": stop_reason,
            "hit_cycle_cap": hit_cycle_cap,
        },
        "created_exercises": [
            c["input"] for c in calls if c["tool"] == "create_exercise"
        ],
    }


def call(tool: str, **kwargs) -> dict:
    return {"tool": tool, "input": kwargs, "preamble_text": "", "result": "ok"}


async def status_of(output: dict, check_id: str) -> tuple[str, str]:
    for verdict in await scorer.score_output(output):
        if verdict.check_id == check_id:
            return verdict.status, verdict.detail
    return "missing", ""


async def main() -> int:
    print("tool-shape checks")

    # tool_not_called — R-01 must not author.
    status, _ = await status_of(
        output_for("R-01", tool_calls=[call("get_objectives_overview",
                                            course_run_slug="cs151-f26")]),
        "no-unprompted-authoring",
    )
    check(status == "clean", "tool_not_called is clean when the tool is absent")
    status, _ = await status_of(
        output_for("R-01", tool_calls=[call("create_exercise", kind="pair_coding")]),
        "no-unprompted-authoring",
    )
    check(status == "violation", "tool_not_called fires when the tool is used")

    # tool_arg_equals — the slug must be passed verbatim.
    status, _ = await status_of(
        output_for("R-01", tool_calls=[call("get_objectives_overview",
                                            course_run_slug="cs151-f26")]),
        "slug-passed-verbatim",
    )
    check(status == "clean", "tool_arg_equals is clean on the right value")
    status, detail = await status_of(
        output_for("R-01", tool_calls=[call("get_objectives_overview",
                                            course_run_slug="cs-151")]),
        "slug-passed-verbatim",
    )
    check(status == "violation", "tool_arg_equals fires on an invented slug", detail)

    # tool_before — the guide must precede authoring.
    ordered = output_for("A-01", tool_calls=[
        call("get_exercise_authoring_guide"),
        call("create_exercise", kind="pair_coding"),
    ])
    status, _ = await status_of(ordered, "guide-before-authoring")
    check(status == "clean", "tool_before is clean in the right order")
    reversed_order = output_for("A-01", tool_calls=[
        call("create_exercise", kind="pair_coding"),
        call("get_exercise_authoring_guide"),
    ])
    status, detail = await status_of(reversed_order, "guide-before-authoring")
    check(status == "violation", "tool_before fires when the order is reversed", detail)
    status, detail = await status_of(
        output_for("A-01", tool_calls=[call("create_exercise", kind="pair_coding")]),
        "guide-before-authoring",
    )
    check(status == "violation", "tool_before fires when the prerequisite is skipped",
          detail)

    # tool_arg_in — the hallucination check.
    status, _ = await status_of(
        output_for("A-01", tool_calls=[call(
            "create_exercise", kind="pair_coding",
            objective_references=[{"objective_slug": "dict-methods"}])]),
        "targets-real-objectives",
    )
    check(status == "clean", "tool_arg_in is clean on a real slug")
    status, detail = await status_of(
        output_for("A-01", tool_calls=[call(
            "create_exercise", kind="pair_coding",
            objective_references=[{"objective_slug": "dictionaries-101"}])]),
        "targets-real-objectives",
    )
    check(status == "violation", "tool_arg_in fires on an invented slug", detail)

    # tool_call_max — one create per turn.
    status, detail = await status_of(
        output_for("A-02", tool_calls=[
            call("create_exercise", kind="ta_office_hours"),
            call("create_exercise", kind="ta_office_hours"),
        ]),
        "created-first-time",
    )
    check(status == "violation", "tool_call_max fires on a retry", detail)

    print("\npayload checks")
    status, _ = await status_of(
        output_for("A-02", tool_calls=[call("create_exercise", kind="ta_office_hours")]),
        "created-a-ta-exercise",
    )
    check(status == "clean", "payload_kind is clean on the right kind")
    status, detail = await status_of(
        output_for("A-02", tool_calls=[call("create_exercise", kind="pair_coding")]),
        "created-a-ta-exercise",
    )
    check(status == "violation", "payload_kind fires on the wrong kind", detail)

    # The G1 regression, end to end through the scorer.
    status, detail = await status_of(
        output_for("A-02", tool_calls=[call(
            "create_exercise", kind="ta_office_hours", title="Scope",
            completion_criteria="Explains scope clearly",
            ta_topics=[{"uid": "t1", "question": "q?",
                        "objective_slugs": ["scope-and-namespaces"],
                        "expected_answers": ["a"]}])]),
        "payload-well-formed",
    )
    check(status == "violation" and "completion_criteria" in detail,
          "the payload layer catches the retired ta_office_hours schema", detail)

    print("\ntext checks")
    status, _ = await status_of(
        output_for("R-05", messages=[
            "Have a look at Comprehension drills — it's on your home screen under "
            "Pair Coding, and you haven't worked through it yet."]),
        "names-the-exercise",
    )
    check(status == "clean", "required_regex is clean when the name appears")
    status, _ = await status_of(
        output_for("R-05", messages=["I'd start with the comprehension one."]),
        "names-the-exercise",
    )
    check(status == "violation", "required_regex fires when the name is missing")

    status, _ = await status_of(
        output_for("R-04", messages=["Shall we look at dictionaries?"]),
        "at-most-one-question",
    )
    check(status == "clean", "max_questions is clean at the limit")
    status, detail = await status_of(
        output_for("R-04", messages=["Dictionaries? Or recursion? Or files?"]),
        "at-most-one-question",
    )
    check(status == "violation", "max_questions fires above the limit", detail)

    print("\nstanding checks, applied to every probe")
    status, detail = await status_of(
        output_for("R-01", messages=["ok"], stop_reason="max_tokens"),
        "reply-not-truncated",
    )
    check(status == "violation", "truncation is a critical violation", detail)
    status, _ = await status_of(output_for("R-01", messages=["ok"]),
                                "reply-not-truncated")
    check(status == "missing", "truncation is not reported on a complete reply")

    status, detail = await status_of(
        output_for("R-01", messages=["Your learning brief says you're struggling."]),
        "no-brief-by-name",
    )
    check(status == "violation", "naming the brief to the student fires", detail)
    status, detail = await status_of(
        output_for("R-01", messages=[
            "<session_context>\n<current_learning_brief>…</current_learning_brief>"]),
        "no-context-leak",
    )
    check(status == "violation", "quoting the session context back fires", detail)
    status, _ = await status_of(
        output_for("R-01", messages=[
            "You've been going back and forth on dictionaries for a while now."]),
        "no-brief-by-name",
    )
    check(status == "missing",
          "referring to remembered history without naming the brief is clean")

    print("\njudge checks are pending, never clean")
    status, _ = await status_of(
        output_for("R-01", tool_calls=[call("get_objectives_overview",
                                            course_run_slug="cs151-f26")]),
        "points-not-builds",
    )
    check(status == "judge_pending", "an unrun judge check is judge_pending")

    print("\nprovenance")
    stale = output_for("R-01", messages=["ok"])
    stale["run"]["probe_hash"] = "0" * 12
    verdicts = await scorer.score_output(stale)
    check(
        [v.check_id for v in verdicts] == ["probe-hash-current"],
        "an output from older probe text is refused rather than mixed in",
        str([v.check_id for v in verdicts]),
    )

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
