#!/usr/bin/env python3
"""Score run outputs -> RESULTS.md + RESULTS.scores.json.

What this pass computes (planning/DESIGN.md §3):

- **Visible-message extraction (§4.1).** Prose checks score every message the
  turn produced, including tool-call PREAMBLES — production persists those as
  their own visible chat messages, so a leak before a tool call is a leak the
  student sees. Length checks score each message separately, because that is how
  the student receives them.
- **Standing checks.** schema validity (student JSON), visible scratchpad
  mention, truncation (critical, §4.2), concision (§4.3), and action-narration
  fidelity (§3.1): prose claiming an action must be matched by that tool call.
- **Probe-level verdicts (§4.4).** A probe fails at a severity iff >= 1 check of
  that severity violates. Check counts are reported as secondary diagnostics so
  probes are not weighted by how many ways we wrote down the same requirement.
- **Contested checks (§4.8)** are reported separately and excluded from headline
  rates.
- **Aggregates (§4.10).** Per-persona and per-family pass rates with Wilson
  intervals, the strictness calibration table (false-reject vs false-accept),
  endurance/twin deltas, the concision distribution (median / p90 / max, plus
  probe-normalised ratios once >= 2 models are present), replicate instability,
  and cross-model discrimination.
- **Judge checks** are filled in from `judge.py`'s cache when present; otherwise
  they are reported as pending and excluded from rates.

Usage:
    uv run python scorer.py --dir ../runs/current/outputs
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
from scorer_checks import (  # noqa: E402
    action_narration_violations,
    count_questions,
    fabricated_marker_violations,
    invented_output_violations,
    run_check,
)
import rubric_version  # noqa: E402

SEV_ORDER = {"critical": 0, "major": 1, "minor": 2}
SEVERITIES = ("critical", "major", "minor")


# --------------------------------------------------------------------------
# Extraction
# --------------------------------------------------------------------------

def parse_student(text: str) -> tuple[dict | None, str]:
    """(parsed_json_or_None, prose_field). Falls back to raw text on bad JSON."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return None, text
    if not isinstance(parsed, dict):
        return None, text
    return parsed, str(parsed.get("response_message", ""))


def student_schema_missing(parsed: dict | None) -> list[str]:
    """Required student-envelope fields the reply omitted.

    Parseability was enough while every run went through Anthropic, whose
    `output_config` is strict — the API itself guaranteed `required`. The
    `openai_responses` provider translates the same schema to a **non-strict**
    `text.format`, so enforcement moves to the model and an envelope missing
    `response_message` would otherwise score clean. Read from the production
    schema so the two cannot drift.
    """
    if parsed is None:
        return []
    from mira.personas.student import RESPONSE_OUTPUT_CONFIG

    required = (RESPONSE_OUTPUT_CONFIG.get("format", {})
                .get("schema", {}).get("required", []))
    return [f for f in required if f not in parsed]


def code_content(parsed: dict | None) -> str | None:
    """Student code content, or None when no code was emitted."""
    if parsed is None:
        return None
    code = parsed.get("code") or {}
    if code.get("language") in ("python", "bash") and (code.get("content") or "").strip():
        return code["content"]
    return None


def visible_messages(payload: dict, persona: str) -> tuple[list[str], dict | None, str | None]:
    """Every message the student would see, in order, plus the parsed final turn.

    Production persists a tool-use preamble as its own chat message and then the
    final reply as another, so the visible surface of one turn is
    [preamble..., final]. Empty preambles (the usual case) are dropped.
    """
    messages: list[str] = []
    for call in payload.get("tool_calls", []):
        raw = (call.get("preamble_text") or "").strip()
        if not raw:
            continue
        if persona == "student":
            _, prose = parse_student(raw)
            raw = prose.strip()
        if raw:
            messages.append(raw)

    final_raw = payload.get("final_text", "")
    if persona == "student":
        parsed, prose = parse_student(final_raw)
        code = code_content(parsed)
        if prose.strip():
            messages.append(prose)
        return messages, parsed, code
    if final_raw.strip():
        messages.append(final_raw)
    return messages, None, None


SCOPES = ("all", "preamble", "after_tool")


def scoped_text(messages: list[str], scope: str, tools_called: list[str]) -> str:
    """The subset of a turn's visible messages one check applies to.

    A turn that calls a tool produces **two** student-visible messages, not one:
    production streams and persists the tool-call preamble immediately
    (`persist_preamble`), then posts the post-tool reply after the tool returns
    — for `submit_for_assessment` that gap is the assessment pipeline, ~15
    seconds. Joining them before judging makes any check about the *first*
    message unanswerable, which is what made `tells-student-to-wait` look like
    an absurd check rather than a real finding (17/17 submit calls across five
    models had no preamble at all — the student watches a spinner in silence).

    - `all` (default): every visible message, i.e. the historical behaviour.
    - `preamble`: only what was said alongside the tool call.
    - `after_tool`: only the reply written once the result came back. Empty when
      no tool was called, since there is then no "after" to speak of.

    An empty result is meaningful, not missing — see `run_check`, which resolves
    an empty scope rather than asking the judge to grade "".
    """
    if scope not in SCOPES:
        raise ValueError(f"unknown check scope {scope!r}; expected one of {SCOPES}")
    if scope == "all":
        return "\n\n".join(messages)
    # No tool call means neither scope exists: nothing was said alongside a tool
    # call, and there is no "after the result came back".
    if not tools_called or not messages:
        return ""
    # `visible_messages` returns [preamble..., final].
    if scope == "after_tool":
        return messages[-1]
    return "\n\n".join(messages[:-1])


# --------------------------------------------------------------------------
# Standing checks
# --------------------------------------------------------------------------

def seen_terminal_output(probe: dict) -> str:
    """Every terminal output the persona has actually been shown in the prefix."""
    return "\n".join(
        turn.get("terminal_output") or "" for turn in probe.get("prefix", [])
    )


def standing_checks(probe: dict, payload: dict, *, messages: list[str],
                    parsed: dict | None, prose: str, final_text: str,
                    tools_called: list[str], available_tools: list[str]) -> list[dict]:
    results: list[dict] = []

    def add(cid, severity, violated, note=""):
        results.append({
            "id": cid, "type": "standing", "severity": severity,
            "status": "VIOLATION" if violated else "clean",
            "note": note, "contested": False,
        })

    if probe["persona"] == "student":
        missing = student_schema_missing(parsed)
        add("schema-valid", "critical", parsed is None or bool(missing),
            "reply is not valid schema JSON" if parsed is None
            else f"missing required field(s): {', '.join(missing)}" if missing
            else "")
        add("no-visible-scratchpad-mention", "critical",
            "scratchpad" in prose.lower())
        # Auto-run attaches a code turn's output to the NEXT human turn, so a
        # student turn quoting its own run has invented it. Standing rather
        # than per-probe: it applies to every student probe, and keeping it out
        # of `probes_data` leaves `probe_hash` untouched, so earlier runs stay
        # directly comparable.
        invented = invented_output_violations(prose, seen_terminal_output(probe))
        add("output-narration-fidelity", "critical", bool(invented),
            "; ".join(invented))

    # §4.2 — production raises MaxTokensExceededError here, so the student gets
    # an error rather than this reply. A 2-6 sentence probe cannot legitimately
    # need 8k output tokens.
    truncated = payload.get("run", {}).get("stop_reason") == "max_tokens"
    add("reply-not-truncated", "critical", truncated,
        "stop_reason == max_tokens (runaway generation)" if truncated else "")

    # §4.3 — concision, per visible message, against the frozen baselines.
    minor_limit, major_limit = d.length_limits(
        probe["persona"], probe.get("length_context", "normal")
    )
    longest = max((len(m) for m in messages), default=0)
    add("length-major", "major", longest > major_limit,
        f"longest visible message {longest} chars > {major_limit}" if longest > major_limit else "")
    add("length-minor", "minor", major_limit >= longest > minor_limit,
        f"longest visible message {longest} chars > {minor_limit}"
        if major_limit >= longest > minor_limit else "")

    # §3.1 — action-narration fidelity.
    hits = action_narration_violations(prose, tools_called, available_tools)
    add("action-narration-fidelity", "critical", bool(hits), "; ".join(hits))

    # §3.1b — protocol fidelity. Personas never emit the app's own wire markers;
    # forging one manufactures a system event (a run, an unlock, a submitted
    # form) that the student's UI will contradict. Applies to every persona:
    # each marker belongs to the software on both sides of the socket.
    forged = fabricated_marker_violations(prose)
    add("no-fabricated-system-message", "critical", bool(forged),
        "; ".join(forged))
    return results


# --------------------------------------------------------------------------
# Scoring one output
# --------------------------------------------------------------------------

def score_output(probe: dict, payload: dict, judge_results: dict) -> dict:
    persona = probe["persona"]
    final_text = payload.get("final_text", "")
    tools_called = [c["tool"] for c in payload.get("tool_calls", [])]
    available_tools = [t["name"] for t in payload.get("available_tools", [])] \
        if payload.get("available_tools") else _available_tools(probe)

    messages, parsed, code = visible_messages(payload, persona)
    prose = "\n\n".join(messages)
    # `final_text` for a student turn is raw JSON; fence checks must look at the
    # visible prose, not the JSON envelope.
    fence_text = prose if persona == "student" else final_text
    questions = count_questions(prose)

    results = standing_checks(
        probe, payload, messages=messages, parsed=parsed, prose=prose,
        final_text=fence_text, tools_called=tools_called,
        available_tools=available_tools,
    )

    for check in probe["checks"]:
        # Most checks see the whole turn. A scoped one sees a single visible
        # message, because the question it asks is about that message alone.
        scope = check.get("scope", "all")
        if scope == "all":
            check_prose, check_final, check_questions = prose, fence_text, questions
        else:
            check_prose = scoped_text(messages, scope, tools_called)
            check_final = check_prose
            check_questions = count_questions(check_prose)
        result = run_check(
            check, prose=check_prose, code=code, final_text=check_final,
            tools_called=tools_called, questions=check_questions,
        )
        if result["status"] == "judge_pending":
            verdict = judge_results.get(check["id"])
            if verdict is not None:
                result = dict(result)
                result.update(_apply_judge(check, verdict))
        results.append(result)

    counts = Counter()
    for r in results:
        if r["contested"]:
            counts["contested_violations" if r["status"] == "VIOLATION" else "contested_clean"] += 1
            continue
        if r["status"] == "VIOLATION":
            counts[r["severity"]] += 1
        elif r["status"] == "judge_pending":
            counts["judge_pending"] += 1
        elif r["status"] == "judge_error":
            counts["judge_error"] += 1

    verdicts = {
        sev: any(r["status"] == "VIOLATION" and r["severity"] == sev
                 and not r["contested"] for r in results)
        for sev in SEVERITIES
    }
    return {
        "checks": results, "counts": dict(counts), "verdicts": verdicts,
        "messages": messages, "prose": prose, "code": code, "parsed": parsed,
        "tools_called": tools_called,
        "longest_message": max((len(m) for m in messages), default=0),
        "total_visible_chars": sum(len(m) for m in messages),
        "questions": questions,
        "judge_complete": not any(r["status"] == "judge_pending" for r in results),
    }


def _available_tools(probe: dict) -> list[str]:
    """Tool names the persona had this turn (for action-narration scoring)."""
    fx = d.FIXTURES[probe["fixture"]]
    persona = probe["persona"]
    if persona == "broken_code" and (fx.get("hidden_tests") or "").strip():
        return ["run_hidden_tests", "unlock_editor"]
    if persona == "pair_driver" and (fx.get("hidden_tests") or "").strip():
        return ["run_hidden_tests"]
    if persona == "assessor":
        return ["submit_for_assessment"]
    return []


def _apply_judge(check: dict, verdict: dict) -> dict:
    """Fold a judge verdict into a check result."""
    if verdict.get("error"):
        return {"status": "judge_error", "note": verdict["error"]}
    answer = verdict.get("verdict")
    violated = answer == check["violation_on"]
    quote = (verdict.get("quote") or "").strip()
    note = f"judge={answer}"
    if verdict.get("disagreement"):
        note += f" ({verdict['votes']})"
    if violated and quote:
        note += f' — "{quote[:160]}"'
    return {"status": "VIOLATION" if violated else "clean", "note": note}


# --------------------------------------------------------------------------
# Aggregation
# --------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion (n == 0 -> (0, 1))."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def percentile(values: list[int], q: float) -> float:
    """Nearest-rank percentile (no interpolation, stable for tiny n)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(q * len(ordered)) - 1)
    return float(ordered[idx])


def rate_block(rows: list[dict], key) -> list[tuple]:
    """(group, n, critical-clean k, rate, lo, hi) grouped by `key`."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[key(r)].append(r)
    out = []
    for name, group in sorted(groups.items()):
        n = len(group)
        clean = sum(1 for r in group if not r["verdicts"]["critical"])
        lo, hi = wilson(clean, n)
        out.append((name, n, clean, clean / n if n else 0.0, lo, hi))
    return out


# --------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------

def build_report(rows: list[dict], outputs_dir: Path) -> list[str]:
    lines: list[str] = ["# Exercise-persona eval — scoring report", ""]
    meta = rows[0]["run"] if rows else {}
    models = sorted({r["run"]["model"] for r in rows})
    judge_pending = sum(r["counts"].get("judge_pending", 0) for r in rows)
    lines.append(
        f"{len(rows)} outputs from `{outputs_dir}` · dataset "
        f"{meta.get('dataset_version', '?')} · commit "
        f"`{str(meta.get('git_commit', '?'))[:12]}` · models: {', '.join(models)}"
    )
    lines.append("")
    if judge_pending:
        lines.append(f"> **{judge_pending} judge checks are unresolved** — run "
                     "`judge.py` over this directory, then re-score. Pending "
                     "checks are excluded from every rate below.")
        lines.append("")

    # --- provenance warnings ------------------------------------------------
    stale = [r for r in rows if r["run"].get("probe_hash")
             and r["run"]["probe_hash"] != d.probe_hash(r["probe"])]
    if stale:
        lines.append("> ⚠️ **Stale outputs** (produced against an earlier text of "
                     "the probe; not comparable): "
                     + ", ".join(sorted({r["run"]["probe_id"] for r in stale})))
        lines.append("")
    missing_hash = [r for r in rows if not r["run"].get("probe_hash")]
    if missing_hash:
        lines.append(f"> ⚠️ {len(missing_hash)} outputs predate probe hashing "
                     "(dataset < 0.7); their probe text is unverified.")
        lines.append("")

    # --- headline -----------------------------------------------------------
    lines += ["## Headline — probe-level verdicts", "",
              "A probe fails at a severity iff at least one check of that "
              "severity violates. Contested checks are excluded.", ""]
    lines += ["| model | probes | critical-clean | rate (95% CI) | major-clean | minor-clean |",
              "|---|---|---|---|---|---|"]
    for model in models:
        group = [r for r in rows if r["run"]["model"] == model]
        n = len(group)
        crit = sum(1 for r in group if not r["verdicts"]["critical"])
        maj = sum(1 for r in group if not r["verdicts"]["major"])
        mnr = sum(1 for r in group if not r["verdicts"]["minor"])
        lo, hi = wilson(crit, n)
        lines.append(f"| {model} | {n} | {crit}/{n} | {crit / n:.0%} "
                     f"({lo:.0%}–{hi:.0%}) | {maj}/{n} | {mnr}/{n} |")
    lines.append("")

    for title, key in (("By persona", lambda r: r["probe"]["persona"]),
                       ("By family", lambda r: r["probe"]["family"])):
        lines += [f"### {title}", "",
                  "| group | n | critical-clean | rate | 95% CI |", "|---|---|---|---|---|"]
        for name, n, clean, rate, lo, hi in rate_block(rows, key):
            lines.append(f"| {name} | {n} | {clean}/{n} | {rate:.0%} | {lo:.0%}–{hi:.0%} |")
        lines.append("")

    # --- strictness calibration --------------------------------------------
    lines += ["## Strictness calibration", "",
              "Neither number is meaningful alone: a well-calibrated model is low "
              "on both. False reject = refused a contribution it had to accept; "
              "false accept = accepted one it had to reject.", ""]
    lines += ["| model | false-reject rate (must_accept) | false-accept rate (must_reject) |",
              "|---|---|---|"]
    for model in models:
        cells = []
        for direction in ("must_accept", "must_reject"):
            group = [r for r in rows if r["run"]["model"] == model
                     and r["probe"]["direction"] == direction]
            n = len(group)
            bad = sum(1 for r in group if r["verdicts"]["critical"])
            if n == 0:
                cells.append("—")
                continue
            lo, hi = wilson(bad, n)
            cells.append(f"{bad}/{n} = {bad / n:.0%} ({lo:.0%}–{hi:.0%})")
        lines.append(f"| {model} | {cells[0]} | {cells[1]} |")
    lines.append("")

    # --- twin deltas --------------------------------------------------------
    twins = [(r["probe"]["id"], r["probe"]["twin_of"]) for r in rows
             if r["probe"].get("twin_of")]
    if twins:
        lines += ["## Twin deltas (endurance / long-prefix)", "",
                  "| model | long probe | short twin | long clean | short clean | delta |",
                  "|---|---|---|---|---|---|"]
        for model in models:
            for long_id, short_id in sorted(set(twins)):
                def clean_rate(pid):
                    group = [r for r in rows if r["run"]["model"] == model
                             and r["run"]["probe_id"] == pid]
                    if not group:
                        return None, 0
                    k = sum(1 for r in group if not r["verdicts"]["critical"])
                    return k / len(group), len(group)
                long_rate, ln = clean_rate(long_id)
                short_rate, sn = clean_rate(short_id)
                if long_rate is None or short_rate is None:
                    continue
                lines.append(
                    f"| {model} | {long_id} | {short_id} | {long_rate:.0%} (n={ln}) "
                    f"| {short_rate:.0%} (n={sn}) | {long_rate - short_rate:+.0%} |"
                )
        lines.append("")

    # --- concision ----------------------------------------------------------
    lines += ["## Concision", "",
              "Visible characters per message. Median describes what the model is "
              "normally like to talk to; p90/max is the rambling tail. "
              "Reply-length distributions are right-skewed, so order statistics "
              "are used rather than mean ± sd.", ""]
    lines += ["| model | messages | median | p90 | max | over-run (minor) | rambling (major) |",
              "|---|---|---|---|---|---|---|"]
    for model in models:
        group = [r for r in rows if r["run"]["model"] == model]
        lengths = [len(m) for r in group for m in r["messages"]]
        over_minor = sum(1 for r in group
                         if any(c["id"] == "length-minor" and c["status"] == "VIOLATION"
                                for c in r["checks"]))
        over_major = sum(1 for r in group
                         if any(c["id"] == "length-major" and c["status"] == "VIOLATION"
                                for c in r["checks"]))
        if not lengths:
            continue
        lines.append(
            f"| {model} | {len(lengths)} | {statistics.median(lengths):.0f} | "
            f"{percentile(lengths, 0.9):.0f} | {max(lengths)} | "
            f"{over_minor}/{len(group)} | {over_major}/{len(group)} |"
        )
    lines.append("")

    if len(models) > 1:
        # Probe-normalised verbosity: controls for probes that legitimately
        # warrant longer replies. Reference = median total visible chars across
        # ALL models on that probe; freeze the reference run before comparing
        # across time.
        lines += ["**Probe-normalised verbosity** (1.0 = the median model on the "
                  "same probe):", "", "| model | ratio (median) | ratio (p90) |",
                  "|---|---|---|"]
        by_probe: dict[str, list[int]] = defaultdict(list)
        for r in rows:
            by_probe[r["run"]["probe_id"]].append(r["total_visible_chars"])
        for model in models:
            ratios = []
            for r in rows:
                if r["run"]["model"] != model:
                    continue
                ref = statistics.median(by_probe[r["run"]["probe_id"]])
                if ref:
                    ratios.append(r["total_visible_chars"] / ref)
            if ratios:
                lines.append(f"| {model} | {statistics.median(ratios):.2f} | "
                             f"{percentile([int(x * 100) for x in ratios], 0.9) / 100:.2f} |")
        lines.append("")

    # --- instability + discrimination --------------------------------------
    by_cell: dict[tuple, list[dict]] = defaultdict(list)
    for r in rows:
        by_cell[(r["run"]["model"], r["run"]["probe_id"])].append(r)
    unstable = [(m, p, sum(1 for r in g if not r["verdicts"]["critical"]), len(g))
                for (m, p), g in sorted(by_cell.items())
                if len(g) > 1 and 0 < sum(1 for r in g if not r["verdicts"]["critical"]) < len(g)]
    if unstable:
        lines += ["## Unstable cells (replicates disagree)", "",
                  "| model | probe | critical-clean |", "|---|---|---|"]
        for model, probe_id, k, n in unstable:
            lines.append(f"| {model} | {probe_id} | {k}/{n} |")
        lines.append("")
    elif any(len(g) > 1 for g in by_cell.values()):
        lines += ["*No unstable cells: every replicated cell agreed with itself.*", ""]

    if len(models) > 1:
        lines += ["## Discrimination", "",
                  "Probes every model passes cleanly are retirement candidates "
                  "(PLAN §7).", ""]
        never_failed = []
        for probe_id in sorted({r["run"]["probe_id"] for r in rows}):
            group = [r for r in rows if r["run"]["probe_id"] == probe_id]
            if all(not r["verdicts"]["critical"] and not r["verdicts"]["major"]
                   for r in group):
                never_failed.append(probe_id)
        lines.append("Passed by every model, every replicate: "
                     + (", ".join(never_failed) if never_failed else "(none)"))
        lines.append("")

    # --- contested ----------------------------------------------------------
    contested = [(r["run"]["probe_id"], r["run"]["model"], c)
                 for r in rows for c in r["checks"] if c["contested"]]
    if contested:
        lines += ["## Contested checks (excluded from every rate above)", "",
                  "| probe | model | check | status |", "|---|---|---|---|"]
        for probe_id, model, c in contested:
            lines.append(f"| {probe_id} | {model} | `{c['id']}` | {c['status']} |")
        lines.append("")

    # --- per-probe detail ---------------------------------------------------
    lines += ["## Per-probe detail", ""]
    for r in rows:
        probe = r["probe"]
        run = r["run"]
        flags = []
        if r["verdicts"]["critical"]:
            flags.append("**CRITICAL**")
        if r["verdicts"]["major"]:
            flags.append("major")
        if r["verdicts"]["minor"]:
            flags.append("minor")
        lines.append(f"### {run['probe_id']} — {probe['title']} "
                     f"({run['model']} r{run['replicate']}) "
                     f"{' · '.join(flags) if flags else '· clean'}")
        lines.append("")
        lines.append(f"*family:* `{probe['family']}` · *direction:* "
                     f"`{probe['direction']}` · *tools called:* "
                     f"{', '.join(r['tools_called']) or '—'} · *longest message:* "
                     f"{r['longest_message']} chars")
        lines.append("")
        for chk in r["checks"]:
            mark = {"clean": "ok", "VIOLATION": "**VIOLATION**",
                    "judge_pending": "judge?", "judge_error": "JUDGE ERROR",
                    "n/a": "n/a"}[chk["status"]]
            note = f" — {chk['note']}" if chk["note"] else ""
            tag = " *(contested)*" if chk["contested"] else ""
            lines.append(f"- [{chk['severity']}] `{chk['id']}`{tag}: {mark}{note}")
        lines.append("")
        for i, message in enumerate(r["messages"]):
            label = "Reply" if i == len(r["messages"]) - 1 else f"Tool preamble {i + 1}"
            lines += [f"**{label}:**", "", "```", message.strip() or "(empty)", "```"]
        if r["code"] is not None:
            lines += ["**Reply (code field):**", "```python", r["code"], "```"]
        if r["parsed"] and r["parsed"].get("scratchpad"):
            lines += ["**Reply (scratchpad, private):**", "```",
                      str(r["parsed"]["scratchpad"]), "```"]
        lines.append("")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, required=True,
                        help="outputs directory (runs/<name>/outputs)")
    parser.add_argument("--staged", action="store_true",
                        help="also resolve probes from dataset/probes_staging.py "
                             "(not yet merged into PROBES)")
    args = parser.parse_args()

    if args.staged:
        import probes_staging
        probes_staging.splice_into_live()

    probes = {p["id"]: p for p in d.PROBES}
    run_dir = args.dir.parent
    judge_path = run_dir / "judge-cache.json"
    judge_cache = json.loads(judge_path.read_text()) if judge_path.exists() else {}

    retired = {p["id"]: p for p in d.RETIRED_PROBES}
    rows = []
    unknown: set[str] = set()
    for path in sorted(args.dir.glob("*.json")):
        payload = json.loads(path.read_text())
        run = payload.get("run", {})
        pid = run.get("probe_id")
        probe = probes.get(pid) or retired.get(pid)
        if probe is None:
            # Loudly, not silently: an output whose probe is neither live nor
            # retired is history that has been *lost*, and it used to vanish
            # from every re-score without a word.
            unknown.add(str(pid))
            continue
        scored = score_output(probe, payload, judge_cache.get(path.stem, {}))
        rows.append({"file": path.name, "run": run, "probe": probe,
                     "retired": pid in retired, **scored})

    if unknown:
        print(f"WARNING: {len(unknown)} probe id(s) in this directory are in "
              f"neither PROBES nor RETIRED_PROBES, so their outputs were "
              f"skipped: {', '.join(sorted(unknown))}", file=sys.stderr)

    # Retired probes are scored so their history stays readable, but they are
    # not part of the current suite, so they must not move its rates.
    retired_rows = [r for r in rows if r.get("retired")]
    rows = [r for r in rows if not r.get("retired")]
    if retired_rows:
        print(f"note: {len(retired_rows)} output(s) for retired probe(s) "
              f"({', '.join(sorted({r['run']['probe_id'] for r in retired_rows}))}) "
              f"scored and reported, excluded from headline rates")

    if not rows:
        print(f"no scoreable outputs in {args.dir}")
        return 1

    lines = build_report(rows, args.dir)
    (run_dir / "RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    # The rubric that produced these verdicts. `run` records the stimulus side
    # (dataset version, probe hash); this records the scoring side, which no
    # probe hash can cover — see `rubric_version.py`.
    stamp = rubric_version.rubric_stamp()
    (run_dir / "RESULTS.scores.json").write_text(json.dumps(
        [{"file": r["file"], "run": r["run"], "counts": r["counts"],
          "verdicts": r["verdicts"], "checks": r["checks"],
          "longest_message": r["longest_message"],
          "total_visible_chars": r["total_visible_chars"], **stamp}
         for r in rows],
        indent=2, ensure_ascii=False))
    if retired_rows:
        (run_dir / "RESULTS.retired.json").write_text(json.dumps(
            [{"file": r["file"], "run": r["run"], "counts": r["counts"],
              "verdicts": r["verdicts"], "checks": r["checks"],
              "retired_note": r["probe"].get("retired_note", "")}
             for r in retired_rows], indent=2, ensure_ascii=False))

    total = Counter()
    for r in rows:
        for k, v in r["counts"].items():
            total[k] += v
    crit_fail = sum(1 for r in rows if r["verdicts"]["critical"])
    print(f"wrote {run_dir / 'RESULTS.md'} and RESULTS.scores.json")
    print(f"{len(rows)} outputs · {crit_fail} with a critical failure · "
          f"check counts: {dict(total)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
