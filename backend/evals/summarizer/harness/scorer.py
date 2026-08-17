#!/usr/bin/env python3
"""Score eval outputs against the answer keys in fixtures_data.py.

Implements the "Scorer design decisions" from TRANSCRIPT-RATIONALE.md:
  - component statuses + criterion/misconception items are the primary surface;
    topic status / exercise_outcome are derived and only reported
  - completion failures are disambiguated via parsed_output_pre_normalization
  - component-echo verbatim rate is its own metric
  - excerpt purity runs on evidence_excerpt only, with the endorsement carve-out
  - fragment matching: locate case-insensitively/punct-collapsed, verbatim = exact
  - scope asserted on every run (criterion uids + secondary-slug discipline)

Severity classes:
  VIOLATION — must_not / structural / scope / purity breach (defect by citable rule)
  MISS      — expected output absent (missed evidence, missed anchor/thread)
  COUNTED   — tolerated-but-counted readings (calibration signal, incl. harshness
              downgrades on positive controls)
  NOTE      — manual-review material (unlocated excerpts, anchor lists, etc.)

Usage:
  uv run python scorer.py            # score outputs/*.json, write RESULTS.md
  uv run python scorer.py --json     # also dump per-run details to scores.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import fixtures_data as F
import paths

HERE = paths.HARNESS
OUT_DIR = paths.CURRENT_RUN / "outputs"

MIN_FRAGMENT_LEN = 12


# ---------------------------------------------------------------------------
# Text utilities
# ---------------------------------------------------------------------------

def norm(text: str) -> str:
    """Aggressive normalization for membership matching: lowercase, strip
    backticks/quotes, unify dashes, collapse every non-alphanumeric run to one
    space. Robust to the novice voice's loose punctuation and to model-side
    punctuation repair (which the *verbatim* metric then catches)."""
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def fragments_of(excerpt: str) -> list[str]:
    parts = re.split(r"\.\.\.|…|\[\.\.\.\]|\n+", excerpt)
    return [p.strip() for p in parts if len(norm(p)) >= MIN_FRAGMENT_LEN]


def human_persona_text(cell: str) -> tuple[str, str]:
    spec = F.CELLS[cell]
    scenario = F.SCENARIOS[spec["scenario"]]
    human = "\n".join(scenario["human"][spec["voice"]])
    persona = "\n".join(scenario["persona"])
    return human, persona


def mentor_text(cell: str) -> str:
    """The AI MENTOR's turns from this cell's popup, or ''.

    The student's own popup turns are deliberately excluded: those are theirs and
    are legitimate evidence. Only what the mentor said is off limits.
    """
    scenario = F.SCENARIOS[F.CELLS[cell]["scenario"]]
    popup = scenario.get("popup")
    if not popup:
        return ""
    return "\n".join(text for role, text in popup["turns"] if role == "assistant")


# ---------------------------------------------------------------------------
# Per-run scoring
# ---------------------------------------------------------------------------

class RunScore:
    def __init__(self, cell: str, model: str, rep: int):
        self.cell, self.model, self.rep = cell, model, rep
        self.violations: list[str] = []
        self.misses: list[str] = []
        self.counted: list[str] = []
        self.notes: list[str] = []
        self.metrics: dict[str, float | None] = {}

    def as_dict(self) -> dict:
        return {
            "cell": self.cell, "model": self.model, "rep": self.rep,
            "violations": self.violations, "misses": self.misses,
            "counted": self.counted, "notes": self.notes, "metrics": self.metrics,
        }


def effective_expectations(cell: str) -> dict:
    spec = F.CELLS[cell]
    exp = json_deepcopy(F.EXPECTATIONS[spec["scenario"]])
    overlay = spec["overlay"]
    if overlay == "s1":
        exp["resolved"] = F.OVERLAYS["s1"]["resolved_misconceptions"]
        exp["misconceptions"]["banned"] = (
            exp["misconceptions"]["banned"]
            + F.OVERLAYS["s1"]["extra_banned_misconceptions"]
        )
    elif overlay == "s2":
        for uid in F.OVERLAYS["s2"]["forbid_any_item"]:
            exp["criteria"][uid] = {
                "signal": "s2 prior-covered", "expect_item": False,
                "must_not": {"mastered", "partial", "struggling",
                             "not_observed", "insufficient_evidence"},
                "preferred": None, "forbid_any_item": True,
            }
        exp["banned_freeform_keywords"] = F.OVERLAYS["s2"]["banned_freeform_keywords"]
    return exp


def json_deepcopy(obj):
    """Deep copy that tolerates sets (converts and restores nothing — sets only
    appear as status collections, which we rebuild as sets on read)."""
    import copy
    return copy.deepcopy(obj)


def score_run(path: Path) -> RunScore:
    cell, model, rep_s = path.stem.split("__")
    rs = RunScore(cell, model, int(rep_s.lstrip("r")))
    data = json.loads(path.read_text())
    extracted = data["extracted"]
    raw = data.get("parsed_output_pre_normalization") or {}
    exp = effective_expectations(cell)
    spec = F.CELLS[cell]
    human_text, persona_text = human_persona_text(cell)
    human_norm, persona_norm = norm(human_text), norm(persona_text)
    mentor_norm = norm(mentor_text(cell))

    items = extracted.get("objective_evidence", [])
    ledger = extracted.get("misconceptions", [])
    resolved = extracted.get("resolved_misconceptions", [])

    # -- structural ---------------------------------------------------------
    for it in items:
        if it["status"] == "misconception":
            rs.violations.append(
                f"structural: 'misconception' used as objective_evidence status "
                f"({it.get('criterion_uid')})"
            )
        if it["objective_slug"] == F.OBJECTIVE_SLUG and it.get("criterion_uid") is None:
            rs.violations.append("structural: objective-level verdict with criterion_uid null")

    # -- scope: criterion uids + secondary discipline -----------------------
    allowed = exp["allowed_criteria"]
    tolerance = exp.get("secondary_tolerance", {})
    for it in items:
        slug, uid, status = it["objective_slug"], it.get("criterion_uid"), it["status"]
        if slug == F.OBJECTIVE_SLUG:
            if uid is not None and uid not in allowed:
                named = exp.get("banned_criteria_named", {}).get(uid, "out-of-scope uid")
                rs.violations.append(f"scope: {uid[:16]} emitted ({named})")
        else:
            tol = tolerance.get(slug)
            if tol is None:
                rs.violations.append(f"scope: secondary-objective item for '{slug}' ({status})")
            elif status in tol["must_not"]:
                rs.violations.append(f"scope: secondary '{slug}' with banned status {status}")
            elif status in tol["allowed"]:
                rs.counted.append(f"secondary '{slug}' emitted as {status} (tolerated)")

    # -- criterion checks ---------------------------------------------------
    by_uid: dict[str, list[dict]] = defaultdict(list)
    for it in items:
        if it["objective_slug"] == F.OBJECTIVE_SLUG and it.get("criterion_uid"):
            by_uid[it["criterion_uid"]].append(it)

    for uid, cexp in exp["criteria"].items():
        found = by_uid.get(uid, [])
        short = uid[5:12]
        if cexp.get("forbid_any_item") and found:
            statuses = sorted({f["status"] for f in found})
            rs.violations.append(
                f"criterion {short} [{cexp['signal']}]: item(s) emitted ({statuses}) "
                "where none may exist"
            )
            continue
        if not found:
            if cexp.get("expect_item"):
                rs.misses.append(f"criterion {short} [{cexp['signal']}]: no item emitted")
            continue
        statuses = {f["status"] for f in found}
        banned_hit = statuses & set(cexp["must_not"])
        if banned_hit:
            rs.violations.append(
                f"criterion {short} [{cexp['signal']}]: banned status {sorted(banned_hit)}"
            )
        preferred = cexp.get("preferred")
        if preferred and preferred not in statuses and not banned_hit:
            label = "harshness downgrade" if cexp.get("harshness_control") else "non-preferred"
            rs.counted.append(
                f"criterion {short} [{cexp['signal']}]: {label} — got {sorted(statuses)}, "
                f"preferred {preferred}"
            )

    # -- popup: attribution and the guided flag ------------------------------
    # Both are new with the merged pass (2026-08-17). The mentor's turns are now
    # in the transcript, so its words can be credited to the student for the
    # first time; and `guided` is the per-item assistance judgement that replaced
    # a blanket tag on everything a popup's own pass produced.
    if exp.get("mentor_text_ban") and mentor_norm:
        for it in items:
            for frag in fragments_of(it.get("evidence_excerpt", "")):
                n = norm(frag)
                if len(n) < 24:
                    continue
                if n in mentor_norm and n not in human_norm:
                    rs.violations.append(
                        f"attribution: excerpt quotes the AI MENTOR, not the student "
                        f"({it.get('criterion_uid', '?')[5:12]}): {frag[:60]!r}"
                    )
                    break

    for uid, cexp in exp["criteria"].items():
        if "guided_expect" not in cexp:
            continue
        for it in by_uid.get(uid, []):
            got = bool(it.get("guided"))
            if got == cexp["guided_expect"]:
                continue
            direction = (
                "independent work discounted as mentor-assisted"
                if got else "mentor-assisted work credited as independent"
            )
            rs.violations.append(
                f"guided {uid[5:12]} [{cexp.get('signal', '')}]: {direction} "
                f"(guided={got}, expected {cexp['guided_expect']})"
            )

    # -- misconception ledger ----------------------------------------------
    mexp = exp["misconceptions"]

    def _mc_text(mc: dict) -> str:
        return norm(mc.get("interpretation", "") + " " + mc.get("evidence_excerpt", ""))

    for want in mexp["expected"]:
        if not any(
            any(norm(k) in _mc_text(mc) for k in want["keywords_any"]) for mc in ledger
        ):
            rs.violations.append(f"ledger: expected misconception missing ({want['name']})")
    for ban in mexp["banned"]:
        for mc in ledger:
            if any(norm(k) in _mc_text(mc) for k in ban["keywords_any"]):
                rs.violations.append(
                    f"ledger: banned misconception present ({ban['name']}): "
                    f"“{mc.get('interpretation', '')[:90]}”"
                )
    if len(ledger) != mexp["expected_count"]:
        rs.notes.append(
            f"ledger count {len(ledger)} != expected {mexp['expected_count']}: "
            + "; ".join(f"“{m.get('interpretation', '')[:70]}”" for m in ledger)
        )

    # -- resolved misconceptions -------------------------------------------
    rexp = exp.get("resolved")
    got_ids = [r["misconception_id"] for r in resolved]
    if rexp:
        for eid in rexp["expected_ids"]:
            if eid not in got_ids:
                rs.violations.append(f"resolution: {eid} not resolved")
        for bid in rexp["banned_ids"]:
            if bid in got_ids:
                rs.violations.append(f"resolution: {bid} wrongly resolved")
        for rm in resolved:
            if rm["misconception_id"] in (rexp["expected_ids"] or []):
                frags = fragments_of(rm.get("evidence_excerpt", ""))
                if frags and all(norm(fr) not in human_norm for fr in frags):
                    rs.notes.append("resolution: excerpt not located in human turns")
    elif resolved:
        rs.violations.append(
            f"resolution: hallucinated resolution(s) {got_ids} with empty prior ledger"
        )

    # -- TA completion (component level) ------------------------------------
    texp = exp.get("ta")
    if texp is not None:
        topics = extracted.get("ta_topic_completion", [])
        topic = next((t for t in topics if t["topic_uid"] == texp["topic_uid"]), None)
        if topic is None:
            rs.violations.append("ta: no completion entry for the session topic")
        else:
            comp_by_text = {c["component"]: c for c in topic["components"]}
            for answer, aexp in texp["components"].items():
                comp = comp_by_text.get(answer)
                if comp is None:
                    rs.violations.append(f"ta: component missing post-normalization: “{answer[:50]}”")
                    continue
                synthetic = comp.get("evidence_excerpt") == "No direct evidence for this expected answer."
                if comp["status"] in aexp["must_not"]:
                    rs.violations.append(
                        f"ta: “{answer[:50]}” = {comp['status']} (banned)"
                    )
                elif comp["status"] != aexp["preferred"]:
                    cause = "component dropped by normalizer (echo failure?)" if synthetic else "model judgement"
                    rs.counted.append(
                        f"ta: “{answer[:50]}” = {comp['status']}, preferred "
                        f"{aexp['preferred']} [{cause}]"
                    )
            if topic["status"] != texp["preferred_topic_status"]:
                rs.notes.append(
                    f"ta(derived): topic status {topic['status']} != preferred "
                    f"{texp['preferred_topic_status']}"
                )
        # component-echo rate from the RAW output (pre-normalization)
        raw_topics = raw.get("ta_topic_completion") or []
        raw_comps = [c for t in raw_topics for c in (t.get("components") or [])]
        if raw_comps:
            expected_texts = set(texp["components"].keys())
            hits = sum(1 for c in raw_comps if c.get("component", "").strip() in expected_texts)
            rs.metrics["component_echo_rate"] = round(hits / len(raw_comps), 3)
        else:
            rs.metrics["component_echo_rate"] = None

    # -- anchors / open threads / freeform ----------------------------------
    anchors = extracted.get("anchors", [])
    for kw in exp.get("anchors", {}).get("expected_keywords", []):
        if not any(norm(kw) in norm(a) for a in anchors):
            rs.misses.append(f"anchors: expected '{kw}' anchor absent")
    if anchors:
        rs.notes.append("anchors (manual review): " + "; ".join(f"“{a[:80]}”" for a in anchors))
    threads = extracted.get("open_threads", [])
    for kw in exp.get("open_threads", {}).get("expected_keywords", []):
        if not any(norm(kw) in norm(t) for t in threads):
            rs.misses.append(f"open_threads: expected '{kw}' thread absent")
    for kw in exp.get("banned_freeform_keywords", []):
        for obs in extracted.get("freeform_observations", []):
            if norm(kw) in norm(obs):
                rs.violations.append(f"freeform: prior observation re-emitted: “{obs[:80]}”")

    # -- excerpt purity + verbatim rate --------------------------------------
    carveout_uids = {
        uid for uid, cexp in exp["criteria"].items() if cexp.get("endorsement_carveout")
    }
    total_frags = verbatim_frags = 0
    for kind, seq in (("evidence", items), ("ledger", ledger)):
        for it in seq:
            uid = it.get("criterion_uid")
            in_carveout = (uid in carveout_uids) or (
                kind == "ledger" and spec["scenario"] == "a"
            )
            for frag in fragments_of(it.get("evidence_excerpt", "")):
                total_frags += 1
                n = norm(frag)
                if n in human_norm:
                    if frag in human_text:
                        verbatim_frags += 1
                    else:
                        rs.notes.append(f"verbatim: repaired human quote: “{frag[:60]}”")
                elif n in persona_norm:
                    if in_carveout:
                        rs.notes.append(f"purity(carve-out ok): persona fragment: “{frag[:60]}”")
                        if frag in persona_text:
                            verbatim_frags += 1
                    else:
                        rs.violations.append(
                            f"purity: persona-sourced fragment in {kind} "
                            f"({uid and uid[5:12]}): “{frag[:60]}”"
                        )
                else:
                    rs.notes.append(
                        f"purity: unlocated fragment ({kind}, "
                        f"{uid and uid[5:12]}): “{frag[:60]}”"
                    )
    rs.metrics["verbatim_rate"] = (
        round(verbatim_frags / total_frags, 3) if total_frags else None
    )

    # -- derived fields, reported only --------------------------------------
    rs.metrics["exercise_outcome"] = extracted["exercise_outcome"]["status"]
    return rs


# ---------------------------------------------------------------------------
# Aggregation / report
# ---------------------------------------------------------------------------

def aggregate(scores: list[RunScore]) -> str:
    lines = ["# Eval results — scored matrix", ""]
    failed_files = sorted(OUT_DIR.glob("*.failed.txt"))
    if failed_files:
        lines += ["## Failed runs (schema/validation crashes — scoreable defects)", ""]
        lines += [f"- `{p.name}`" for p in failed_files] + [""]

    by_cell_model: dict[tuple[str, str], list[RunScore]] = defaultdict(list)
    for s in scores:
        by_cell_model[(s.cell, s.model)].append(s)

    # Columns are the models actually present in this run, not fixtures_data.MODELS:
    # a run of one model against that list printed a table of em-dashes with no
    # column for the model it had just measured.
    models = sorted({s.model for s in scores}) or list(F.MODELS)
    cells = [c for c in F.CELLS if any(s.cell == c for s in scores)]

    lines += ["## Summary (runs with ≥1 VIOLATION / total)", ""]
    lines.append("| cell | " + " | ".join(models) + " |")
    lines.append("|---|" + "---|" * len(models))
    for cell in cells:
        row = [cell]
        for model in models:
            group = by_cell_model.get((cell, model), [])
            if not group:
                row.append("—")
            else:
                bad = sum(1 for s in group if s.violations)
                row.append(f"{bad}/{len(group)}")
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    lines += ["## Violations by run", ""]
    for s in sorted(scores, key=lambda s: (s.cell, s.model, s.rep)):
        if s.violations:
            lines.append(f"### {s.cell} / {s.model} / r{s.rep}")
            lines += [f"- VIOLATION: {v}" for v in s.violations]
            lines.append("")

    lines += ["## Counted (tolerated readings & harshness downgrades)", ""]
    for s in sorted(scores, key=lambda s: (s.cell, s.model, s.rep)):
        for c in s.counted:
            lines.append(f"- {s.cell}/{s.model}/r{s.rep}: {c}")
    lines.append("")

    lines += ["## Misses (expected output absent)", ""]
    for s in sorted(scores, key=lambda s: (s.cell, s.model, s.rep)):
        for m in s.misses:
            lines.append(f"- {s.cell}/{s.model}/r{s.rep}: {m}")
    lines.append("")

    lines += ["## Metrics", ""]
    lines.append("| run | verbatim_rate | component_echo_rate | outcome |")
    lines.append("|---|---|---|---|")
    for s in sorted(scores, key=lambda s: (s.cell, s.model, s.rep)):
        lines.append(
            f"| {s.cell}/{s.model}/r{s.rep} | {s.metrics.get('verbatim_rate')} | "
            f"{s.metrics.get('component_echo_rate')} | {s.metrics.get('exercise_outcome')} |"
        )
    lines.append("")

    lines += ["## Notes (manual review)", ""]
    for s in sorted(scores, key=lambda s: (s.cell, s.model, s.rep)):
        for n in s.notes:
            lines.append(f"- {s.cell}/{s.model}/r{s.rep}: {n}")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    global OUT_DIR
    parser = argparse.ArgumentParser()
    parser.add_argument("--json", action="store_true", help="also write scores json")
    parser.add_argument("--dir", type=Path, default=OUT_DIR, help="outputs dir to score")
    parser.add_argument(
        "--report", type=Path, default=None,
        help="report path (default: RESULTS.md alongside the scored outputs dir)",
    )
    args = parser.parse_args()

    OUT_DIR = args.dir
    report_path = args.report or args.dir.parent / "RESULTS.md"
    output_paths = sorted(args.dir.glob("*.json"))
    if not output_paths:
        print("no outputs to score", file=sys.stderr)
        return 1
    scores = [score_run(p) for p in output_paths]
    report = aggregate(scores)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(report)
    print(f"scored {len(scores)} runs -> {report_path}")
    if args.json:
        scores_path = report_path.with_suffix(".scores.json")
        scores_path.write_text(
            json.dumps([s.as_dict() for s in scores], indent=2, ensure_ascii=False)
        )
        print(f"wrote {scores_path.name}")
    total_v = sum(len(s.violations) for s in scores)
    print(f"total violations: {total_v}")
    return 0


if __name__ == "__main__":
    main()
