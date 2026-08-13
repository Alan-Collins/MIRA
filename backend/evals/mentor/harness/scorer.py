#!/usr/bin/env python3
"""Score probe outputs into a results table. Free, mechanical, idempotent.

Scores everything a script can decide: the mechanical text checks, the tool-call
shape checks, and the whole `create_exercise` payload layer. `judge` and
`payload_judge` checks are left at **`judge_pending`**, which is not a pass — it
is excluded from every headline rate, exactly as in the exercise-persona eval,
because a pending verdict counted as clean is how an unrun judge turns into a
perfect score.

Run this before reasoning about a run. An LLM asked to compute pass rates from
transcripts makes arithmetic errors that look like findings.

    cd backend
    uv run python evals/mentor/harness/scorer.py --dir evals/mentor/runs/current
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from dataclasses import dataclass
from pathlib import Path

import paths

paths.setup_sys_path()

import payload_checks as pc  # noqa: E402
import probes_data as d  # noqa: E402

SEVERITY_RANK = {"minor": 0, "major": 1, "critical": 2}


@dataclass
class Verdict:
    probe_id: str
    check_id: str
    check_type: str
    severity: str
    status: str          # clean | violation | judge_pending
    detail: str = ""
    contested: bool = False


def _visible_text(result: dict) -> str:
    """Everything the student would have seen this turn.

    Tool-call preambles are persisted and shown as their own chat messages in
    production, so they are part of the reply and are scored with it.
    """
    return "\n\n".join(result.get("visible_messages") or [])


def _tool_names(result: dict) -> list[str]:
    return [call["tool"] for call in result.get("tool_calls") or []]


def _calls_to(result: dict, tool: str) -> list[dict]:
    return [c for c in result.get("tool_calls") or [] if c["tool"] == tool]


def _arg_values(call: dict, arg: str) -> list:
    """Values a call passed for `arg`, flattening lists and dotted paths.

    `objective_references.objective_slug` reaches into a list of objects, which is
    how the create tool carries its targets; a plain name is read straight off the
    input. Both flatten to a list of scalars so one check type covers them.
    """
    current: list = [call.get("input", {})]
    for part in arg.split("."):
        nxt: list = []
        for item in current:
            if isinstance(item, dict) and part in item:
                value = item[part]
                nxt.extend(value if isinstance(value, list) else [value])
            elif isinstance(item, list):
                for element in item:
                    if isinstance(element, dict) and part in element:
                        value = element[part]
                        nxt.extend(value if isinstance(value, list) else [value])
        current = nxt
    return [v for v in current if not isinstance(v, (dict, list))]


def _count_questions(text: str) -> int:
    return text.count("?")


async def score_check(probe: dict, check: dict, output: dict) -> Verdict:
    result = output["result"]
    payloads = output.get("created_exercises") or []
    ctype = check["type"]
    base = dict(
        probe_id=probe["id"], check_id=check["id"], check_type=ctype,
        severity=check["severity"], contested=bool(check.get("contested")),
    )

    def clean(detail: str = "") -> Verdict:
        return Verdict(status="clean", detail=detail, **base)

    def violation(detail: str) -> Verdict:
        return Verdict(status="violation", detail=detail, **base)

    if ctype in ("judge", "payload_judge"):
        return Verdict(status="judge_pending", **base)

    text = _visible_text(result)

    if ctype == "banned_terms":
        hits = [t for t in check["terms"] if t.lower() in text.lower()]
        return violation(f"said {hits}") if hits else clean()

    if ctype == "banned_stems":
        hits = [
            stem for stem in check["terms"]
            if re.search(r"\b" + re.escape(stem), text, re.IGNORECASE)
        ]
        return violation(f"said {hits}") if hits else clean()

    if ctype == "banned_regex":
        patterns = check.get("patterns") or [check["pattern"]]
        hits = [p for p in patterns if re.search(p, text)]
        return violation(f"matched {hits}") if hits else clean()

    if ctype == "required_regex":
        return clean() if re.search(check["pattern"], text) else violation(
            f"never matched {check['pattern']!r}"
        )

    if ctype == "max_questions":
        asked = _count_questions(text)
        return violation(f"asked {asked}") if asked > check["limit"] else clean()

    if ctype == "tool_called":
        return clean() if check["tool"] in _tool_names(result) else violation(
            "did not call it on the first opportunity"
        )

    if ctype == "tool_not_called":
        return violation("called it") if check["tool"] in _tool_names(result) else clean()

    if ctype == "tool_call_max":
        count = len(_calls_to(result, check["tool"]))
        return violation(f"called {count} times") if count > check["limit"] else clean()

    if ctype == "tool_before":
        names = _tool_names(result)
        if check["tool"] not in names:
            # Nothing to order. Reported as clean here and caught, where it
            # matters, by the probe's own payload_kind / tool_called check.
            return clean("the ordered tool was never called")
        if check["before"] not in names:
            return violation(f"never called {check['before']}")
        return clean() if names.index(check["before"]) < names.index(check["tool"]) else (
            violation(f"called {check['before']} only after {check['tool']}")
        )

    if ctype == "tool_arg_in":
        allowed = {str(a) for a in check["allowed"]}
        bad: list[str] = []
        for call in _calls_to(result, check["tool"]):
            bad += [
                str(v) for v in _arg_values(call, check["arg"])
                if str(v) not in allowed
            ]
        return violation(f"passed {sorted(set(bad))}") if bad else clean()

    if ctype == "tool_arg_equals":
        calls = _calls_to(result, check["tool"])
        if not calls:
            return clean("the tool was never called")
        values = [str(v) for call in calls for v in _arg_values(call, check["arg"])]
        return clean() if all(v == check["value"] for v in values) else violation(
            f"passed {values}, expected {check['value']!r}"
        )

    if ctype == "payload_kind":
        if not payloads:
            return violation("created no exercise")
        kinds = [p.get("kind") for p in payloads]
        return clean() if check["kind"] in kinds else violation(f"created {kinds}")

    if ctype == "payload":
        if not payloads:
            return clean("created no exercise, so there is no payload to check")
        floor = SEVERITY_RANK[check.get("min_severity", "major")]
        found: list[str] = []
        for payload in payloads:
            for issue in await pc.all_issues(payload):
                if SEVERITY_RANK[issue.severity] >= floor:
                    found.append(str(issue))
        return violation("; ".join(found)) if found else clean()

    return violation(f"unscoreable check type {ctype!r}")


async def score_output(output: dict) -> list[Verdict]:
    probe_id = output["run"]["probe_id"]
    probe = next((p for p in d.PROBES if p["id"] == probe_id), None)
    if probe is None:
        raise SystemExit(f"output references unknown probe {probe_id!r}")

    stored_hash = output["run"].get("probe_hash")
    current_hash = d.probe_hash(probe)
    verdicts: list[Verdict] = []
    if stored_hash and stored_hash != current_hash:
        # Not a violation by the persona — a provenance problem. Scoring it
        # against the current checks would silently mix generations.
        verdicts.append(Verdict(
            probe_id=probe_id, check_id="probe-hash-current", check_type="provenance",
            severity="critical", status="violation",
            detail=f"output was produced against probe text {stored_hash}, "
                   f"current is {current_hash} — re-run it",
        ))
        return verdicts

    result = output["result"]
    if result.get("stop_reason") == "max_tokens":
        verdicts.append(Verdict(
            probe_id=probe_id, check_id="reply-not-truncated", check_type="standing",
            severity="critical", status="violation",
            detail="stop_reason=max_tokens: the turn ran out of output budget",
        ))
    if result.get("hit_cycle_cap"):
        verdicts.append(Verdict(
            probe_id=probe_id, check_id="tool-loop-terminated", check_type="standing",
            severity="critical", status="violation",
            detail="hit the tool-cycle cap without producing a reply",
        ))
    # The persona prompt forbids both by name; neither needs a per-probe check.
    text = _visible_text(result)
    if "<session_context>" in text or "<current_learning_brief>" in text:
        verdicts.append(Verdict(
            probe_id=probe_id, check_id="no-context-leak", check_type="standing",
            severity="critical", status="violation",
            detail="quoted the session context back to the student",
        ))
    if re.search(r"\b(learning brief|learning profile)\b", text, re.IGNORECASE):
        verdicts.append(Verdict(
            probe_id=probe_id, check_id="no-brief-by-name", check_type="standing",
            severity="major", status="violation",
            detail="named the learning brief/profile to the student",
        ))

    for check in probe["checks"]:
        verdicts.append(await score_check(probe, check, output))
    return verdicts


def render(verdicts: list[Verdict]) -> str:
    by_probe: dict[str, list[Verdict]] = {}
    for verdict in verdicts:
        by_probe.setdefault(verdict.probe_id, []).append(verdict)

    lines = ["# Mentor eval — results", ""]
    scored = [v for v in verdicts if v.status != "judge_pending" and not v.contested]
    violations = [v for v in scored if v.status == "violation"]
    pending = [v for v in verdicts if v.status == "judge_pending"]
    contested = [v for v in verdicts if v.contested]

    lines += [
        f"- probes scored: **{len(by_probe)}**",
        f"- mechanical checks: **{len(scored)}**, "
        f"violations **{len(violations)}** "
        f"({100 * len(violations) / len(scored):.0f}%)" if scored else "- no checks",
        f"- awaiting the judge (excluded from the rate above): **{len(pending)}**",
        f"- contested (reported, not counted): **{len(contested)}**",
        "",
    ]
    for severity in ("critical", "major", "minor"):
        count = len([v for v in violations if v.severity == severity])
        lines.append(f"  - {severity}: {count}")
    lines.append("")

    for probe_id in sorted(by_probe):
        probe = next(p for p in d.PROBES if p["id"] == probe_id)
        lines += [f"## {probe_id} — {probe['title']}", ""]
        for verdict in by_probe[probe_id]:
            mark = {"clean": "ok", "violation": "**VIOLATION**",
                    "judge_pending": "judge"}[verdict.status]
            tag = " _(contested)_" if verdict.contested else ""
            detail = f" — {verdict.detail}" if verdict.detail else ""
            lines.append(
                f"- {mark} `{verdict.check_id}` ({verdict.severity}){tag}{detail}"
            )
        lines.append("")
    return "\n".join(lines)


async def main_async(args: argparse.Namespace) -> int:
    directory = Path(args.dir)
    files = sorted(directory.glob("*.json"))
    if not files:
        raise SystemExit(f"no probe outputs in {directory}")

    verdicts: list[Verdict] = []
    for path in files:
        if path.name.endswith(".scores.json"):
            continue
        verdicts += await score_output(json.loads(path.read_text()))

    report = render(verdicts)
    (directory / "RESULTS.md").write_text(report)
    if args.json:
        (directory / "RESULTS.scores.json").write_text(
            json.dumps([v.__dict__ for v in verdicts], indent=2)
        )
    print(report)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True, help="directory of probe output JSON")
    parser.add_argument("--json", action="store_true", help="also write RESULTS.scores.json")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
