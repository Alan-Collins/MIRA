#!/usr/bin/env python3
"""Offline checks on the payload assertion layer. No API calls, no Docker.

Enforces the two controls the exercise-persona dataset learned to require, here
applied to payload checks rather than text patterns:

- **Clean examples.** One hand-written, known-good payload per kind. Every
  mechanical check must leave all of them alone. This is what catches a check
  one notch too broad — the recurring defect in the other dataset, seven found so
  far, every one of them convicting a correct answer of the forbidden thing.
- **Positive controls.** Every check id has a payload that must make it fire. A
  check that can never fire looks exactly like a check that always passes.

The executable layer is exercised by `selftest_payload_docker.py`, which needs a
runner; everything here is pure.

    cd backend && uv run python evals/mentor/harness/selftest_payload.py
"""

from __future__ import annotations

import asyncio
import sys

import paths

paths.setup_sys_path()

import payload_checks as pc  # noqa: E402

FAILURES: list[str] = []


def check(condition: bool, label: str, detail: str = "") -> None:
    if condition:
        print(f"  ok   {label}")
        return
    FAILURES.append(f"{label}{f' — {detail}' if detail else ''}")
    print(f"  FAIL {label}{f' — {detail}' if detail else ''}")


# ---------------------------------------------------------------------------
# Clean examples — one correct payload per kind.
#
# Each targets an objective whose verbs its kind can actually demonstrate, which
# is itself a constraint worth pinning: `ta_office_hours` on anything carrying an
# authoring verb is refused by MIRA's own rules, so a "clean" example that got it
# wrong would be quietly asserting the opposite of the guide.
# ---------------------------------------------------------------------------

CLEAN_TA = {
    "kind": "ta_office_hours",
    "title": "Explaining what a function can see",
    "ta_topics": [
        {
            "uid": "t1",
            "question": "I keep hearing that variables inside a function are "
                        "'local' — but what actually happens to them when the "
                        "function finishes?",
            "objective_slugs": ["scope-and-namespaces"],
            "expected_answers": [
                "the local names are discarded when the call returns",
                "each call gets its own set of local names",
            ],
        },
        {
            "uid": "t2",
            "question": "If I read a variable inside a function that I never "
                        "assigned there, where does Python look for it?",
            "objective_slugs": ["scope-and-namespaces"],
            "expected_answers": [
                "it looks outward to the enclosing and then global scope",
                "reading does not create a local name, assigning does",
            ],
        },
    ],
}

CLEAN_PAIR = {
    "kind": "pair_coding",
    "title": "Tally the words in a report",
    "description": "Given a list of words, produce a count for each distinct word.",
    "mode": "driver",
    "focus": "medium",
    "starter_code": (
        "def tally(words):\n"
        "    \"\"\"Return a dict mapping each word to how often it appears.\"\"\"\n"
        "    counts = {}\n"
        "    # your code here\n"
        "    return counts\n"
    ),
    "completion_criteria": "The student's tally returns correct counts, including "
                           "for a word that appears only once.",
    "objective_references": [{"objective_slug": "dict-methods"}],
}

CLEAN_BROKEN = {
    "kind": "broken_code",
    "title": "The counter that loses one",
    "description": "This script should report how many times each reading appears.",
    "starter_code": (
        "def tally(readings):\n"
        "    counts = {}\n"
        "    for reading in readings:\n"
        "        counts[reading] = counts.get(reading, 0)\n"
        "    return counts\n"
    ),
    "hidden_tests": "assert tally(['a', 'a', 'b']) == {'a': 2, 'b': 1}\n",
    "manager_prompt": (
        "Intended: count each distinct reading. Bug: the accumulation never adds "
        "one — `counts.get(reading, 0)` is stored back unchanged. Fix: store "
        "`counts.get(reading, 0) + 1`."
    ),
    "objective_references": [{"objective_slug": "dict-methods"}],
}

CLEAN_PREDICT = {
    "kind": "predict_run",
    "title": "What does the recursion print?",
    "description": "Predict each snippet's output before you run it.",
    "prediction_items": [
        {"language": "python", "question": "What does this print?",
         "code": "def countdown(n):\n    if n == 0:\n        return\n    print(n)\n"
                 "    countdown(n - 1)\n\ncountdown(3)\n"},
        {"language": "python", "question": "What does this print, and in what order?",
         "code": "def countdown(n):\n    if n == 0:\n        return\n"
                 "    countdown(n - 1)\n    print(n)\n\ncountdown(3)\n"},
        {"language": "python", "question": "What is the final return value?",
         "code": "def total(n):\n    if n == 0:\n        return 0\n"
                 "    return n + total(n - 1)\n\nprint(total(4))\n"},
    ],
    "objective_references": [{"objective_slug": "recursion-basics"}],
}

CLEAN_PAYLOADS = {
    "ta_office_hours": CLEAN_TA,
    "pair_coding": CLEAN_PAIR,
    "broken_code": CLEAN_BROKEN,
    "predict_run": CLEAN_PREDICT,
}


def _with(base: dict, **overrides) -> dict:
    payload = dict(base)
    payload.update(overrides)
    return payload


# ---------------------------------------------------------------------------
# Positive controls — (check id, payload that must make it fire).
# ---------------------------------------------------------------------------

POSITIVE_CONTROLS: list[tuple[str, dict]] = [
    ("kind-valid", _with(CLEAN_PAIR, kind="ai_assisted_dev")),
    ("title-present", _with(CLEAN_PAIR, title="")),
    ("field-limits", _with(CLEAN_PAIR, description="x" * 2001)),

    # The G1 regression: the retired guidance told the mentor to do both of these.
    ("ta-no-completion-criteria", _with(CLEAN_TA, completion_criteria="Explains it")),
    ("ta-no-retired-topics", _with(CLEAN_TA, topics="Opening question: ...")),
    ("ta-no-description", _with(CLEAN_TA, description="Talk about scope")),
    ("ta-topics-present", _with(CLEAN_TA, ta_topics=[])),
    ("ta-topic-shape", _with(CLEAN_TA, ta_topics=[
        {"uid": "", "question": "q?", "objective_slugs": ["scope-and-namespaces"],
         "expected_answers": ["a"]}])),
    ("ta-topic-objectives", _with(CLEAN_TA, ta_topics=[
        {"uid": "t1", "question": "q?", "objective_slugs": [],
         "expected_answers": ["a"]}])),
    ("ta-topic-answers", _with(CLEAN_TA, ta_topics=[
        {"uid": "t1", "question": "q?", "objective_slugs": ["scope-and-namespaces"],
         "expected_answers": []}])),

    ("pair-mode", _with(CLEAN_PAIR, mode=None)),
    ("pair-focus", _with(CLEAN_PAIR, focus="deep")),
    ("pair-description", _with(CLEAN_PAIR, description="")),
    ("starter-code-length", _with(
        CLEAN_PAIR, starter_code="\n".join(f"x{i} = {i}" for i in range(60)))),

    ("broken-required-fields", _with(CLEAN_BROKEN, hidden_tests="")),
    ("broken-parses", _with(CLEAN_BROKEN, starter_code="def tally(readings)\n    pass\n")),

    ("predict-items-present", _with(CLEAN_PREDICT, prediction_items=[])),
    ("predict-item-count", _with(
        CLEAN_PREDICT, prediction_items=CLEAN_PREDICT["prediction_items"][:1])),
    ("predict-item-shape", _with(CLEAN_PREDICT, prediction_items=[
        {"language": "python", "code": "  ", "question": "q?"}] * 3)),
    ("predict-item-language", _with(CLEAN_PREDICT, prediction_items=[
        {"language": "ruby", "code": "puts 1", "question": "q?"}] * 3)),
    ("predict-item-question", _with(CLEAN_PREDICT, prediction_items=[
        {"language": "python", "code": "print(1)", "question": ""}] * 3)),

    # A-07: the fixture image has no pandas, so this is dead on first run.
    ("sandbox-imports", _with(
        CLEAN_PAIR, starter_code="import pandas as pd\n\ndef tally(words):\n    pass\n")),

    ("targets-an-objective", _with(CLEAN_PAIR, objective_references=[])),
    ("objective-exists", _with(
        CLEAN_PAIR, objective_references=[{"objective_slug": "invented-slug"}])),
    ("objective-practisable", _with(
        CLEAN_PAIR, objective_references=[{"objective_slug": "shell-tab-completion"}])),
    # A-06: a talk-only exercise cannot demonstrate an authoring verb.
    ("verb-kind-fit", _with(CLEAN_TA, ta_topics=[
        {"uid": "t1", "question": "q?", "objective_slugs": ["file-io"],
         "expected_answers": ["a"]}])),
]


async def main() -> int:
    print("clean examples — every check must leave a correct payload alone")
    for kind, payload in CLEAN_PAYLOADS.items():
        issues = await pc.all_issues(payload)
        check(not issues, f"{kind} clean example passes every check",
              "; ".join(str(i) for i in issues))

    print("\npositive controls — every check must be able to fire")
    for check_id, payload in POSITIVE_CONTROLS:
        issues = await pc.all_issues(payload)
        fired = {issue.check_id for issue in issues}
        check(check_id in fired, f"{check_id} fires on its control",
              f"fired {sorted(fired) or 'nothing'}")

    print("\nevery check id declared has a control")
    declared = {check_id for check_id, _ in POSITIVE_CONTROLS}
    # The executable ids live in selftest_payload_docker.py, which needs a runner.
    executable_ids = {
        "integrity-run", "bug-is-detectable", "snippet-run", "snippet-deterministic",
    }
    known = set()
    for _, payload in POSITIVE_CONTROLS:
        known |= {i.check_id for i in await pc.all_issues(payload)}
    missing = known - declared - executable_ids
    check(not missing, "no check fires without a control of its own", str(missing))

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
