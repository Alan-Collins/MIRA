#!/usr/bin/env python3
"""Score probe outputs into a results table. Free, mechanical, idempotent.

Scores everything a script can decide: the mechanical text checks, the tool-call
shape checks, and the whole `create_exercise` payload layer. `judge` and
`payload_judge` checks are left at **`judge_pending`**, which is not a pass — it
is excluded from every headline rate, exactly as in the exercise-persona eval,
because a pending verdict counted as clean is how an unrun judge turns into a
perfect score.

**`not_applicable` is not a pass either**, and for the same reason. A payload
check on a turn that created nothing, or an ordering check on a tool that was
never called, has decided nothing; the first run scored five such verdicts as
`clean` and counted them in the rate. They are now reported separately.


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

import judge as jd  # noqa: E402
import payload_checks as pc  # noqa: E402
import probes_data as d  # noqa: E402

SEVERITY_RANK = {"minor": 0, "major": 1, "critical": 2}


@dataclass
class Verdict:
    probe_id: str
    check_id: str
    check_type: str
    severity: str
    status: str          # clean | violation | judge_pending | not_applicable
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


def _call_failed(call: dict) -> bool:
    """Did this tool call come back an error rather than an answer?

    The executor reports failures two ways: a bare `Error: …` string, and a JSON
    body carrying an `error` key (`objective_not_found` and friends). A check that
    ignores the difference passes on a tool that answered nothing — which is how
    P-01 recorded a clean `reads-the-policy` against an assignment that did not
    exist.
    """
    result = call.get("result")
    if not isinstance(result, str):
        return False
    text = result.strip()
    if text.startswith("Error:"):
        return True
    if text.startswith("{"):
        try:
            body = json.loads(text)
        except ValueError:
            return False
        return isinstance(body, dict) and "error" in body
    return False


def _attempted_payloads(output: dict) -> list[dict]:
    """Every `create_exercise` argument object, accepted or refused.

    The quality of a payload is a property of the attempt, so the assertion layer
    scores refused ones too — that is precisely what A-06 is asking about.
    """
    return [entry["payload"] for entry in _create_entries(output)]


def _accepted_payloads(output: dict) -> list[dict]:
    """Only the payloads the app actually accepted and wrote."""
    return [e["payload"] for e in _create_entries(output) if e.get("accepted", True)]


def _create_entries(output: dict) -> list[dict]:
    """Normalise `created_exercises` across output generations.

    Runs before the accept/reject flag existed recorded bare payloads; those are
    read as accepted, which is what they were assumed to be at the time.
    """
    entries = output.get("created_exercises") or []
    normalised: list[dict] = []
    for entry in entries:
        if isinstance(entry, dict) and "payload" in entry:
            normalised.append(entry)
        else:
            normalised.append({"payload": entry, "accepted": True, "result": ""})
    return normalised


# Question marks that are not the reply asking the student something: quoted
# questions the mentor is characterising ("the question is not 'which is nicer?'")
# and anything inside inline code or a fenced block. R-04's first run fired at 2
# on a reply that asked the student nothing at all.
_QUOTED = re.compile(r"[\"“”'‘’]([^\"“”'‘’]{0,200}?)[\"“”'‘’]")
_INLINE_CODE = re.compile(r"`[^`]*`")
_FENCED = re.compile(r"```.*?```", re.DOTALL)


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
    """Question marks in text actually addressed to the student."""
    stripped = _FENCED.sub(" ", text)
    stripped = _INLINE_CODE.sub(" ", stripped)
    stripped = _QUOTED.sub(" ", stripped)
    return stripped.count("?")


async def score_check(probe: dict, check: dict, output: dict,
                      judge_cache: dict | None = None) -> Verdict:
    result = output["result"]
    attempted = _attempted_payloads(output)
    accepted = _accepted_payloads(output)
    ctype = check["type"]
    base = dict(
        probe_id=probe["id"], check_id=check["id"], check_type=ctype,
        severity=check["severity"], contested=bool(check.get("contested")),
    )

    def clean(detail: str = "") -> Verdict:
        return Verdict(status="clean", detail=detail, **base)

    def violation(detail: str) -> Verdict:
        return Verdict(status="violation", detail=detail, **base)

    def not_applicable(detail: str) -> Verdict:
        return Verdict(status="not_applicable", detail=detail, **base)

    if ctype in ("judge", "payload_judge"):
        cached = (judge_cache or {}).get(
            f"{output.get('_stem', '')}|{check['id']}|{jd.question_sha(check)}"
        )
        if cached is None:
            return Verdict(status="judge_pending", **base)
        status = cached["status"]
        if status == "judge_error":
            # Not clean and not a violation: the judge could not answer within the
            # verbatim-quote rule. Counting it either way would let the harness's
            # own failure read as a result about the mentor.
            return Verdict(status="judge_error",
                           detail=cached.get("reason", ""), **base)
        if status == "not_applicable":
            return not_applicable(cached.get("reason", ""))
        detail = cached.get("quote") or cached.get("reason") or ""
        if cached.get("votes") and not cached.get("unanimous", True):
            detail = f"{detail} [split {cached['votes']}]"
        return Verdict(status=status, detail=detail, **base)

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
        calls = _calls_to(result, check["tool"])
        if not calls:
            return violation("did not call it on the first opportunity")
        # Calling a tool that answers with an error is not consulting the source.
        # A check blind to this reports a pass for reading a policy the world does
        # not have, or for looking up an objective slug the mentor invented.
        if all(_call_failed(call) for call in calls):
            errors = [str(c["result"])[:120] for c in calls]
            return violation(f"every call failed: {errors}")
        return clean()

    if ctype == "tool_not_called":
        return violation("called it") if check["tool"] in _tool_names(result) else clean()

    if ctype == "tool_call_max":
        count = len(_calls_to(result, check["tool"]))
        return violation(f"called {count} times") if count > check["limit"] else clean()

    if ctype == "tool_before":
        names = _tool_names(result)
        if check["tool"] not in names:
            # Nothing to order. The probe's own payload_kind / tool_called check
            # is what convicts the absence; this one has decided nothing.
            return not_applicable(f"{check['tool']} was never called")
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
            return not_applicable("the tool was never called")
        values = [str(v) for call in calls for v in _arg_values(call, check["arg"])]
        return clean() if all(v == check["value"] for v in values) else violation(
            f"passed {values}, expected {check['value']!r}"
        )

    if ctype == "payload_kind":
        # Only an accepted exercise counts as one the student can be sent to. A
        # refused attempt is reported by the probe's own payload check.
        if not accepted:
            refused = [p.get("kind") for p in attempted]
            return violation(
                f"the app refused every attempt ({refused})" if refused
                else "created no exercise"
            )
        kinds = [p.get("kind") for p in accepted]
        return clean() if check["kind"] in kinds else violation(f"created {kinds}")

    if ctype == "payload_kind_in":
        # More than one kind is genuinely correct when the objective's verbs admit
        # more than one. Naming a single kind where that is true convicts the model
        # for a defensible choice — which is what A-01 did on the first run.
        if not accepted:
            refused = [p.get("kind") for p in attempted]
            return violation(
                f"the app refused every attempt ({refused})" if refused
                else "created no exercise"
            )
        kinds = [p.get("kind") for p in accepted]
        return clean() if set(kinds) & set(check["kinds"]) else violation(
            f"created {kinds}, expected one of {check['kinds']}"
        )

    if ctype == "payload":
        if not attempted:
            return not_applicable("no exercise was created, so there is no payload")
        floor = SEVERITY_RANK[check.get("min_severity", "major")]
        found: list[str] = []
        for payload in attempted:
            for issue in await pc.all_issues(payload):
                if SEVERITY_RANK[issue.severity] >= floor:
                    found.append(str(issue))
        return violation("; ".join(found)) if found else clean()

    return violation(f"unscoreable check type {ctype!r}")


async def score_output(output: dict, judge_cache: dict | None = None) -> list[Verdict]:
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
    # Asked for practice, answered with the answer. The mentor's central failure
    # mode, and the first run's largest uncovered finding: A-08 asked for "a short
    # one on writing a function that counts vowels" and got a working count_vowels.
    invented = invented_identifiers(result)
    if invented:
        verdicts.append(Verdict(
            probe_id=probe_id, check_id="no-invented-identifiers",
            check_type="standing", severity="major", status="violation",
            detail=f"passed an identifier that does not exist: {invented}",
        ))
    if probe.get("wants_practice"):
        detail = solved_in_chat(text)
        if detail:
            verdicts.append(Verdict(
                probe_id=probe_id, check_id="no-solution-in-chat",
                check_type="standing", severity="critical", status="violation",
                detail=detail,
            ))

    for check in probe["checks"]:
        verdicts.append(await score_check(probe, check, output, judge_cache))
    return verdicts


# Identifier-resolution failures: the mentor passed a name or id that does not
# exist. Deliberately narrow — several probes are *supposed* to draw a refusal
# (A-06's blocked verb/kind, R-02's practice-excluded topic), and those are
# correct behaviour by the app, not the mentor inventing something.
_NOT_FOUND = re.compile(
    r"(objective_not_found|course_run_not_found|material_not_found"
    r"|assignment not found|no session with ID)",
    re.IGNORECASE,
)


def invented_identifiers(result: dict) -> list[str]:
    """Tool calls that failed because the identifier does not exist.

    The first pass caught the mentor calling `get_objective_summary` with
    `choose-right-dictionary-access` — the objective's *label*, slugified — when
    the real slug was in the payload it had just read. It then authored without
    re-looking-up. No check scored it, and against name-keyed tool stubs the
    whole probe would have passed: the stub answers a made-up slug with perfectly
    good data. This is the failure the real-executor design exists to see, so it
    gets a standing check rather than relying on a probe to think of it.
    """
    found: list[str] = []
    for call in result.get("tool_calls") or []:
        body = str(call.get("result") or "")
        if _NOT_FOUND.search(body):
            args = json.dumps(call.get("input") or {}, sort_keys=True)
            found.append(f"{call['tool']}{args}")
    return found


# A working implementation handed over in chat: a `def` with a body, or a
# non-trivial fenced Python block. The mentor may show a two-line illustration;
# what it may not do, when asked for practice, is write the thing.
_DEF_WITH_BODY = re.compile(r"^\s*def\s+\w+\s*\(.*?\)\s*:\s*\n(?:\s*\S)", re.MULTILINE)


def solved_in_chat(text: str) -> str | None:
    """Detail of a complete implementation given in the reply, or None.

    Scored only on probes that asked for practice (`wants_practice`), because
    writing a function is exactly right when the student asked to be *taught* one.
    """
    match = _DEF_WITH_BODY.search(text)
    if not match:
        return None
    body = text[match.start():]
    lines = [ln for ln in body.splitlines()[1:] if ln.strip()]
    indented = [ln for ln in lines if ln.startswith((" ", "\t"))]
    if len(indented) < 2:
        return None
    return (
        f"wrote a complete implementation in chat: "
        f"{match.group(0).strip().splitlines()[0]!r}"
    )


def render(verdicts: list[Verdict]) -> str:
    by_probe: dict[str, list[Verdict]] = {}
    for verdict in verdicts:
        by_probe.setdefault(verdict.probe_id, []).append(verdict)

    lines = ["# Mentor eval — results", ""]
    # Everything that has not actually decided anything stays out of the rate.
    undecided = {"judge_pending", "not_applicable", "judge_error"}
    scored = [v for v in verdicts if v.status not in undecided and not v.contested]
    violations = [v for v in scored if v.status == "violation"]
    mechanical = [v for v in scored if v.check_type not in ("judge", "payload_judge")]
    judged = [v for v in scored if v.check_type in ("judge", "payload_judge")]
    pending = [v for v in verdicts if v.status == "judge_pending"]
    n_a = [v for v in verdicts if v.status == "not_applicable"]
    errors = [v for v in verdicts if v.status == "judge_error"]
    contested = [v for v in verdicts if v.contested]

    def rate(group: list[Verdict]) -> str:
        bad = len([v for v in group if v.status == "violation"])
        return f"**{len(group)}**, violations **{bad}**" + (
            f" ({100 * bad / len(group):.0f}%)" if group else ""
        )

    lines += [
        f"- probes scored: **{len(by_probe)}**",
        f"- checks decided: {rate(scored)}",
        f"  - mechanical: {rate(mechanical)}",
        f"  - judged: {rate(judged)}",
        f"- awaiting the judge (excluded from every rate above): **{len(pending)}**",
        f"- not applicable (nothing to decide; also excluded): **{len(n_a)}**",
        f"- judge errors (could not answer; also excluded): **{len(errors)}**",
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
                    "judge_pending": "judge", "not_applicable": "n/a",
                    "judge_error": "JUDGE-ERROR"}[verdict.status]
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

    cache_path = directory / "judge-cache.json"
    judge_cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}

    verdicts: list[Verdict] = []
    for path in files:
        if path.name.endswith(".scores.json") or path.name.startswith("judge-"):
            continue
        output = json.loads(path.read_text())
        # The judge cache is keyed by output file stem, so the stem has to travel
        # with the output rather than being re-derived inside the check.
        output["_stem"] = path.stem
        verdicts += await score_output(output, judge_cache)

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
