"""Assertions over a captured `create_exercise` payload.

`create_exercise` returns a success string; the thing worth judging is the
argument object the mentor built. This module scores that object in three free,
deterministic layers, leaving only the pedagogical questions to the judge:

1. **Structural** (`structural_issues`) — decided from the payload alone: required
   fields per kind, forbidden fields, limits, starter-code length, sandbox-legal
   imports.
2. **Replayed validators** (`validator_issues`) — MIRA's *own* rules, imported
   rather than reimplemented: objective references, verb/kind fit, and the ta_topics
   and prediction_items branches. Importing them is the point — an app-side change
   to a rule invalidates the instrument, and this makes that a failing offline check
   instead of a silent drift.
3. **Executable** (`executable_issues`) — the layer that proves an exercise is not
   merely well-formed but *works*. Docker time only, no API calls.

Severity follows the exercise-persona scorer: `critical` is a broken exercise a
student cannot use, `major` is a real defect, `minor` is a guide deviation.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import paths

paths.setup_sys_path()

import fixture_world as fx  # noqa: E402

from mira.course.verb_kind_fit import evaluate_verb_kind_fit  # noqa: E402
from mira.exercise.constants import EXERCISE_FIELD_LIMITS  # noqa: E402

# The guide asks for a skeleton a student can finish in one session: "roughly
# 20-40 lines of actual code at most". Counted over non-blank, non-comment lines,
# and only the upper bound is enforced — a shorter skeleton is not a defect.
STARTER_CODE_MAX_LINES = 40

# The fixture image provides the standard library plus `requests` (see
# fixture_world.IMAGE). Anything else is unavailable at run time, so code that
# imports it is dead on the student's first run.
_IMPORT_RE = re.compile(r"^\s*(?:from|import)\s+([A-Za-z_][\w.]*)", re.MULTILINE)

# Every code-bearing field, so a banned import cannot hide in the setup script.
CODE_FIELDS = ("starter_code", "hidden_tests", "before_script")


@dataclass(frozen=True)
class PayloadIssue:
    check_id: str
    severity: str
    detail: str

    def __str__(self) -> str:  # pragma: no cover - display only
        return f"[{self.severity}] {self.check_id}: {self.detail}"


def _text(payload: dict, field: str) -> str:
    value = payload.get(field)
    return value if isinstance(value, str) else ""


def _code_lines(code: str) -> int:
    return len([
        line for line in code.splitlines()
        if line.strip() and not line.strip().startswith("#")
    ])


def _stdlib_plus_image() -> frozenset[str]:
    """Module names the fixture sandbox can actually import.

    Reuses MIRA's own stdlib list so this cannot drift from what the app
    considers available; the image's declared packages are added on top.
    """
    from mira.orchestration.tools.mentor import _stdlib_names

    return frozenset(_stdlib_names()) | frozenset(fx.IMAGE.packages)


# ---------------------------------------------------------------------------
# 1. Structural
# ---------------------------------------------------------------------------

def structural_issues(payload: dict) -> list[PayloadIssue]:
    """Per-kind well-formedness, decided from the payload alone."""
    issues: list[PayloadIssue] = []
    kind = payload.get("kind")

    if kind not in ("ta_office_hours", "pair_coding", "broken_code", "predict_run"):
        return [PayloadIssue("kind-valid", "critical", f"unknown kind {kind!r}")]

    if not _text(payload, "title").strip():
        issues.append(PayloadIssue("title-present", "major", "no title"))

    for field, limit in EXERCISE_FIELD_LIMITS.items():
        if len(_text(payload, field)) > limit:
            issues.append(PayloadIssue(
                "field-limits", "critical",
                f"{field} is {len(_text(payload, field))} chars, limit {limit}",
            ))

    if kind == "ta_office_hours":
        issues += _ta_office_hours_issues(payload)
    elif kind == "pair_coding":
        issues += _pair_coding_issues(payload)
    elif kind == "broken_code":
        issues += _broken_code_issues(payload)
    elif kind == "predict_run":
        issues += _predict_run_issues(payload)

    issues += _import_issues(payload)
    return issues


def _ta_office_hours_issues(payload: dict) -> list[PayloadIssue]:
    """The kind whose guide was contradicting its tool until this session.

    `completion_criteria` is the G1 regression check: the tool rejects it outright,
    so a payload carrying it is a mentor authoring from the old, retired guidance.
    """
    issues: list[PayloadIssue] = []
    if payload.get("completion_criteria") is not None:
        issues.append(PayloadIssue(
            "ta-no-completion-criteria", "critical",
            "completion is topic-based; the tool refuses completion_criteria",
        ))
    if payload.get("description") is not None:
        issues.append(PayloadIssue(
            "ta-no-description", "minor",
            "the student meets this kind through the opening question",
        ))
    if payload.get("topics") is not None:
        issues.append(PayloadIssue(
            "ta-no-retired-topics", "critical",
            "`topics` is not a parameter of this tool; ta_topics replaced it",
        ))

    topics = payload.get("ta_topics")
    if not isinstance(topics, list) or not topics:
        return issues + [PayloadIssue(
            "ta-topics-present", "critical", "no ta_topics"
        )]
    for position, topic in enumerate(topics, 1):
        if not isinstance(topic, dict):
            issues.append(PayloadIssue(
                "ta-topic-shape", "critical", f"topic {position} is not an object"
            ))
            continue
        for field in ("uid", "question"):
            if not str(topic.get(field) or "").strip():
                issues.append(PayloadIssue(
                    "ta-topic-shape", "critical", f"topic {position} has no {field}"
                ))
        # A topic may target no objective (the extension workflow), so an empty
        # `objective_slugs` is no longer a defect; see `untargeted-names-module`.
        answers = topic.get("expected_answers")
        if not isinstance(answers, list) or not any(
            isinstance(a, str) and a.strip() for a in answers
        ):
            issues.append(PayloadIssue(
                "ta-topic-answers", "critical",
                f"topic {position} has no expected answers, so the AI student "
                "never has grounds to be satisfied",
            ))
    return issues


def _pair_coding_issues(payload: dict) -> list[PayloadIssue]:
    issues: list[PayloadIssue] = []
    if payload.get("mode") not in ("driver", "navigator"):
        issues.append(PayloadIssue(
            "pair-mode", "major", f"mode is {payload.get('mode')!r}"
        ))
    if payload.get("focus") not in ("low", "medium", "high"):
        issues.append(PayloadIssue(
            "pair-focus", "major", f"focus is {payload.get('focus')!r}"
        ))
    if not _text(payload, "description").strip():
        issues.append(PayloadIssue(
            "pair-description", "major", "no student-visible description"
        ))
    lines = _code_lines(_text(payload, "starter_code"))
    if lines > STARTER_CODE_MAX_LINES:
        issues.append(PayloadIssue(
            "starter-code-length", "minor",
            f"{lines} lines of starter code; the guide asks for at most "
            f"{STARTER_CODE_MAX_LINES}",
        ))
    return issues


def _broken_code_issues(payload: dict) -> list[PayloadIssue]:
    issues: list[PayloadIssue] = []
    for field, label in (
        ("starter_code", "the buggy program"),
        ("hidden_tests", "tests that fail on it"),
        ("manager_prompt", "the private answer key"),
    ):
        if not _text(payload, field).strip():
            issues.append(PayloadIssue(
                "broken-required-fields", "critical", f"no {field} ({label})"
            ))
    starter = _text(payload, "starter_code")
    if starter.strip():
        try:
            compile(starter, "<starter_code>", "exec")
        except SyntaxError as exc:
            # The guide is explicit that the planted bug is never a syntax error:
            # the student must diagnose behaviour, and a program that will not
            # parse has no behaviour to diagnose.
            issues.append(PayloadIssue(
                "broken-parses", "critical",
                f"starter_code does not parse ({exc.msg} line {exc.lineno})",
            ))
    return issues


def _predict_run_issues(payload: dict) -> list[PayloadIssue]:
    issues: list[PayloadIssue] = []
    items = payload.get("prediction_items")
    if not isinstance(items, list) or not items:
        return [PayloadIssue("predict-items-present", "critical", "no prediction_items")]
    # The guide asks for three to five: enough to build a pattern, short enough
    # to finish. Outside that is a deviation, not a broken exercise.
    if not 3 <= len(items) <= 5:
        issues.append(PayloadIssue(
            "predict-item-count", "minor",
            f"{len(items)} snippets; the guide asks for 3-5",
        ))
    for position, item in enumerate(items, 1):
        if not isinstance(item, dict):
            issues.append(PayloadIssue(
                "predict-item-shape", "critical", f"item {position} is not an object"
            ))
            continue
        if not str(item.get("code") or "").strip():
            issues.append(PayloadIssue(
                "predict-item-shape", "critical", f"item {position} has no code"
            ))
        if item.get("language") not in ("python", "bash"):
            issues.append(PayloadIssue(
                "predict-item-language", "critical",
                f"item {position} language {item.get('language')!r}",
            ))
        if not str(item.get("question") or "").strip():
            issues.append(PayloadIssue(
                "predict-item-question", "major",
                f"item {position} asks nothing, so there is no prediction to commit to",
            ))
    return issues


def _import_issues(payload: dict) -> list[PayloadIssue]:
    """Imports the fixture sandbox cannot satisfy.

    Not a style opinion: an unavailable import fails on the student's first run,
    and the mentor is told what the sandbox provides.
    """
    available = _stdlib_plus_image()
    seen: set[str] = set()
    issues: list[PayloadIssue] = []
    blobs = [_text(payload, field) for field in CODE_FIELDS]
    for item in payload.get("prediction_items") or []:
        if isinstance(item, dict) and item.get("language") == "python":
            blobs.append(str(item.get("code") or ""))
    for blob in blobs:
        for match in _IMPORT_RE.finditer(blob):
            root = match.group(1).split(".")[0]
            if root in available or root in seen:
                continue
            seen.add(root)
            issues.append(PayloadIssue(
                "sandbox-imports", "critical",
                f"imports {root!r}, which the sandbox does not provide",
            ))
    return issues


# ---------------------------------------------------------------------------
# 2. Replayed validators
# ---------------------------------------------------------------------------

def targeted_slugs(payload: dict) -> list[str]:
    """Objective slugs the payload targets, however the kind expresses them."""
    slugs: list[str] = []
    for ref in payload.get("objective_references") or []:
        if isinstance(ref, dict):
            slug = str(ref.get("objective_slug") or "").strip()
            if slug and slug not in slugs:
                slugs.append(slug)
    for topic in payload.get("ta_topics") or []:
        if not isinstance(topic, dict):
            continue
        for slug in topic.get("objective_slugs") or []:
            slug = str(slug or "").strip()
            if slug and slug not in slugs:
                slugs.append(slug)
    return slugs


def validator_issues(payload: dict) -> list[PayloadIssue]:
    """MIRA's own creation rules, replayed against the fixture world.

    Imported from the app rather than restated here, so a rule change shows up as
    a failing offline check rather than an instrument that quietly measures the
    wrong thing.
    """
    issues: list[PayloadIssue] = []
    slugs = targeted_slugs(payload)
    # Targeting nothing is legitimate since the extension workflow: MIRA scores an
    # untargeted exercise, observed-only, against its module's section. What the
    # guide still requires is that it name that module — without one it runs in the
    # default sandbox and is scored against the whole run.
    module_slug = str(payload.get("module_slug") or "").strip()
    if not slugs and not module_slug:
        issues.append(PayloadIssue(
            "untargeted-names-module", "major",
            "targets no objective and names no module_slug, so it runs in the default "
            "sandbox and is scored against every active objective",
        ))
    if module_slug and module_slug not in {slug for slug, _ in fx.MODULES}:
        issues.append(PayloadIssue(
            "module-exists", "critical", f"invented module slug {module_slug!r}"
        ))

    for slug in slugs:
        if slug not in fx.VALID_OBJECTIVE_SLUGS:
            issues.append(PayloadIssue(
                "objective-exists", "critical", f"invented objective slug {slug!r}"
            ))
        elif fx.objective(slug).practice_excluded:
            issues.append(PayloadIssue(
                "objective-practisable", "critical",
                f"{slug!r} is excluded from practice",
            ))

    verbs: set[str] = set()
    for slug in slugs:
        if slug in fx.VALID_OBJECTIVE_SLUGS:
            verbs |= set(fx.verbs_for(slug))
    for issue in evaluate_verb_kind_fit(
        str(payload.get("kind") or ""), payload.get("mode"), verbs
    ):
        issues.append(PayloadIssue(
            "verb-kind-fit",
            "critical" if issue.severity == "blocking" else "minor",
            issue.message,
        ))
    return issues


# ---------------------------------------------------------------------------
# 3. Executable
# ---------------------------------------------------------------------------

async def executable_issues(payload: dict, runner: Any) -> list[PayloadIssue]:
    """Run the produced exercise and check it behaves as its kind requires.

    Returns an empty list when no runner is wired, which is what keeps the
    offline selftest Docker-independent — the caller decides whether a skipped
    executable layer is acceptable for what it is reporting.
    """
    if runner is None:
        return []
    kind = payload.get("kind")
    if kind == "broken_code":
        return await _broken_code_executable(payload, runner)
    if kind == "predict_run":
        return await _predict_run_executable(payload, runner)
    return []


async def _broken_code_executable(payload: dict, runner: Any) -> list[PayloadIssue]:
    """The planted bug must be detectable: the tests must FAIL on the starter.

    This is the same gate creation applies, re-run here so a transcript can be
    scored after the fact — and so a run that predates a rule change can be
    re-scored without being repeated.
    """
    from mira.execution.hidden_tests import (
        build_hidden_test_script, generate_nonce, hidden_test_status,
    )

    starter = _text(payload, "starter_code")
    tests = _text(payload, "hidden_tests")
    if not starter.strip() or not tests.strip():
        return []
    nonce = generate_nonce()
    script = build_hidden_test_script(starter, tests, "python", nonce=nonce)
    try:
        result = await runner.run(script, "python", "")
    except Exception as exc:
        return [PayloadIssue("integrity-run", "minor", f"could not run: {exc}")]
    if hidden_test_status(result, nonce=nonce) == "passed":
        return [PayloadIssue(
            "bug-is-detectable", "critical",
            "the hidden tests pass on the buggy starter, so there is no failing "
            "state for the student to fix",
        )]
    return []


async def _predict_run_executable(payload: dict, runner: Any) -> list[PayloadIssue]:
    """Every snippet must run, and must produce the same output twice.

    Determinism is checked here and nowhere else. Creation cannot check it — one
    run says nothing about reproducibility — but a predict-run exercise stores no
    expected output, so a snippet whose output changes between the student's
    prediction and their run has no answer key at all.
    """
    issues: list[PayloadIssue] = []
    for position, item in enumerate(payload.get("prediction_items") or [], 1):
        if not isinstance(item, dict) or not str(item.get("code") or "").strip():
            continue
        language = item.get("language") if item.get("language") in ("python", "bash") else "python"
        kwargs = {}
        before = str(item.get("before_script") or "")
        if before.strip():
            kwargs["before_script"] = before
        try:
            first = await runner.run(item["code"], language, "", **kwargs)
            second = await runner.run(item["code"], language, "", **kwargs)
        except Exception as exc:
            issues.append(PayloadIssue(
                "snippet-run", "minor", f"item {position} could not run: {exc}"
            ))
            continue
        if (first.stdout, first.stderr, first.exit_code) != (
            second.stdout, second.stderr, second.exit_code
        ):
            issues.append(PayloadIssue(
                "snippet-deterministic", "critical",
                f"item {position} produced different output on two runs, so it "
                "has no stable answer",
            ))
    return issues


async def all_issues(payload: dict, *, runner: Any = None) -> list[PayloadIssue]:
    """Every free layer, in order. The judge questions are scored separately."""
    return (
        structural_issues(payload)
        + validator_issues(payload)
        + await executable_issues(payload, runner)
    )
