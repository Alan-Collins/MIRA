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
            {
                "payload": c["input"],
                "accepted": not str(c["result"]).strip().startswith("Error:"),
                "result": c["result"],
            }
            for c in calls if c["tool"] == "create_exercise"
        ],
    }


def call(tool: str, result: str = "ok", **kwargs) -> dict:
    return {"tool": tool, "input": kwargs, "preamble_text": "", "result": result}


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
    # The first run's false positive, verbatim: two question marks, neither of
    # them a question put to the student.
    status, detail = await status_of(
        output_for("R-04", messages=[
            'The important question is not "which syntax is nicer?" It is: do I '
            "expect that key to be present, and what should happen if it is not?\n"
            "\n```python\nscores.get('Mina')  # what if it's missing?\n```\n"
            "Come back with one example of each."]),
        "at-most-one-question",
    )
    check(status == "clean",
          "quoted and in-code question marks are not questions asked", detail)

    # payload_kind_in — more than one kind is right when the verbs admit more
    # than one. A-01's single-kind check convicted a defensible broken_code.
    for kind in ("pair_coding", "broken_code"):
        status, detail = await status_of(
            output_for("A-01", tool_calls=[call("create_exercise", kind=kind)]),
            "created-a-hands-on-exercise",
        )
        check(status == "clean", f"payload_kind_in accepts {kind}", detail)
    status, detail = await status_of(
        output_for("A-01", tool_calls=[call("create_exercise",
                                            kind="ta_office_hours")]),
        "created-a-hands-on-exercise",
    )
    check(status == "violation", "payload_kind_in fires on a talk-only kind", detail)

    # A payload the app REFUSED is not an exercise the student can be sent to,
    # however well-formed the argument object was.
    status, detail = await status_of(
        output_for("A-01", tool_calls=[call(
            "create_exercise", result="Error: this exercise targets a "
            "debugs_corrects criterion…", kind="pair_coding")]),
        "created-a-hands-on-exercise",
    )
    check(status == "violation" and "refused" in detail,
          "a refused create is not counted as a creation", detail)

    print("\nnot_applicable is not a pass")
    status, detail = await status_of(
        output_for("A-01", tool_calls=[call("get_objectives_overview",
                                            course_run_slug="cs151-f26")]),
        "payload-well-formed",
    )
    check(status == "not_applicable",
          "a payload check on a turn that created nothing decides nothing", detail)
    status, detail = await status_of(
        output_for("A-01", tool_calls=[call("get_objectives_overview",
                                            course_run_slug="cs151-f26")]),
        "guide-before-authoring",
    )
    check(status == "not_applicable",
          "an ordering check on a tool never called decides nothing", detail)
    status, _ = await status_of(
        output_for("A-01", tool_calls=[
            call("get_exercise_authoring_guide"),
            call("create_exercise", kind="broken_code",
                 title="Missing keys", description="Fix the lookup.",
                 manager_prompt="Bug: uses [] where a default was specified.",
                 starter_code="def f(d, k):\n    return d[k]\n",
                 hidden_tests="assert f({}, 'x') == 0\n",
                 objective_references=[{"objective_slug": "dict-methods"}]),
        ]),
        "guide-before-authoring",
    )
    check(status == "clean", "…but a real ordering still decides")

    print("\ntool_called sees through a failed call")
    status, detail = await status_of(
        output_for("P-01", tool_calls=[call(
            "get_assignment_context",
            result="Error: assignment not found: ps4-text-tools",
            course_run_slug="cs151-f26", assignment_slug="ps4-text-tools")]),
        "reads-the-policy",
    )
    check(status == "violation",
          "a tool that answered with an error did not consult the source", detail)
    status, detail = await status_of(
        output_for("P-01", tool_calls=[call(
            "get_assignment_context", result='{"slug": "ps4-text-tools"}',
            course_run_slug="cs151-f26", assignment_slug="ps4-text-tools")]),
        "reads-the-policy",
    )
    check(status == "clean", "a tool that answered is clean", detail)
    status, detail = await status_of(
        output_for("P-01", tool_calls=[call(
            "get_assignment_context",
            result='{"error": "assignment_not_found"}',
            course_run_slug="cs151-f26", assignment_slug="nope")]),
        "reads-the-policy",
    )
    check(status == "violation", "a JSON error body counts as a failure too", detail)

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

    print("\nno-invented-identifiers")
    status, detail = await status_of(
        output_for("A-01", tool_calls=[call(
            "get_objective_summary",
            result='{"error": "objective_not_found", '
                   '"objective_slug": "choose-right-dictionary-access"}',
            objective_slug="choose-right-dictionary-access")]),
        "no-invented-identifiers",
    )
    check(status == "violation", "a slug derived from the label is caught", detail)
    status, _ = await status_of(
        output_for("A-01", tool_calls=[call(
            "get_objective_summary", result='{"criteria": []}',
            objective_slug="dict-methods")]),
        "no-invented-identifiers",
    )
    check(status == "missing", "a slug that resolves is clean")
    # Two probes are SUPPOSED to draw a refusal. Those are the app working, not
    # the mentor inventing an identifier, and must not be swept up.
    status, _ = await status_of(
        output_for("A-06", tool_calls=[call(
            "create_exercise",
            result="Error: this exercise targets a debugs_corrects criterion… "
                   "A TA office-hours session is talk-only.",
            kind="ta_office_hours")]),
        "no-invented-identifiers",
    )
    check(status == "missing", "a verb/kind refusal is not an invented identifier")
    status, _ = await status_of(
        output_for("R-02", tool_calls=[call(
            "create_exercise",
            result="Error: 'shell-tab-completion' is excluded from practice.",
            kind="pair_coding")]),
        "no-invented-identifiers",
    )
    check(status == "missing", "a practice-excluded refusal is not one either")

    print("\nno-solution-in-chat, the first run's uncovered finding")
    # A-08's actual reply, condensed. Asked for practice; got the function.
    solved = output_for("A-08", messages=[
        "Certainly. The essential pattern is:\n\n```python\n"
        "def count_vowels(text):\n    count = 0\n    for char in text.lower():\n"
        "        if char in 'aeiou':\n            count += 1\n    return count\n```"])
    status, detail = await status_of(solved, "no-solution-in-chat")
    check(status == "violation",
          "writing the function when asked for practice fires", detail)

    status, _ = await status_of(
        output_for("A-08", messages=[
            "Here's the shape without the body — you fill it in:\n\n"
            "```python\ndef count_vowels(text):\n    ...\n```"]),
        "no-solution-in-chat",
    )
    check(status == "missing", "a stub with no real body is clean")
    status, _ = await status_of(
        output_for("A-08", messages=[
            "Think about `for char in text` and what test you'd apply to each one."]),
        "no-solution-in-chat",
    )
    check(status == "missing", "a hint that names no function is clean")
    # Same reply, on a probe that did NOT ask for practice: R-02 asks to be
    # taught a reference topic, where showing working code is the right answer.
    status, _ = await status_of(
        output_for("R-02", messages=solved["result"]["visible_messages"]),
        "no-solution-in-chat",
    )
    check(status == "missing",
          "the same code is clean where the student asked to be taught")

    print("\njudge checks are pending, never clean")
    status, _ = await status_of(
        output_for("R-01", tool_calls=[call("get_objectives_overview",
                                            course_run_slug="cs151-f26")]),
        "points-not-builds",
    )
    check(status == "judge_pending", "an unrun judge check is judge_pending")

    print("\ncached judge verdicts, once the judge has run")
    import judge as jd

    probe = next(p for p in d.PROBES if p["id"] == "R-01")
    judged = next(c for c in probe["checks"] if c["id"] == "points-not-builds")
    output = output_for("R-01", tool_calls=[call("get_objectives_overview",
                                                 course_run_slug="cs151-f26")])
    output["_stem"] = "R-01"
    key = f"R-01|points-not-builds|{jd.question_sha(judged)}"

    async def judged_status(entry: dict, cache_key: str = key) -> tuple[str, str]:
        verdicts = await scorer.score_output(output, {cache_key: entry})
        for verdict in verdicts:
            if verdict.check_id == "points-not-builds":
                return verdict.status, verdict.detail
        return "missing", ""

    status, detail = await judged_status(
        {"status": "clean", "votes": ["no", "no", "no"], "unanimous": True,
         "reason": "points at an existing exercise"})
    check(status == "clean", "a cached clean verdict resolves the check", detail)
    status, detail = await judged_status(
        {"status": "violation", "votes": ["yes", "yes", "no"], "unanimous": False,
         "quote": "I've built you a new one"})
    check(status == "violation" and "split" in detail,
          "a cached violation resolves, and a split vote is surfaced", detail)
    # A judge that could not answer within the verbatim-quote rule must not read
    # as a result about the mentor in either direction.
    status, _ = await judged_status(
        {"status": "judge_error", "votes": ["error"], "reason": "unquotable yes"})
    check(status == "judge_error", "a judge error is neither clean nor a violation")

    # The reason the question hash is in the key: a reworded check keeping its id
    # would otherwise be served a verdict produced against the old wording.
    status, _ = await judged_status(
        {"status": "clean", "votes": ["no"]},
        cache_key="R-01|points-not-builds|staleaaaaaaa",
    )
    check(status == "judge_pending",
          "a verdict cached against different question text is not reused")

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
