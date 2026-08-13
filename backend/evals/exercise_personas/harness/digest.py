#!/usr/bin/env python3
"""Compact triage digest for an analysis session — the bridge between the
scorer and a human (or a Claude Code session) reading the results.

`scorer.py` already computes every number correctly. Its `RESULTS.md` is also
340 KB for an N=5 run, because it prints every reply — too large to read, and
handing it to a model invites the one failure mode that matters: an LLM
*recomputing* rates it should be copying. This script therefore does the
arithmetic and the selection, and emits only what a human judgement call needs:

- the headline counts, copied from `RESULTS.scores.json`;
- **violations grouped by check id**, not by probe. A check firing across many
  unrelated probes is the signature of a broken *check*, and four of this eval's
  findings were exactly that — a mechanical check convicting correct behaviour
  (`AS-01/no-verdict-terms`, `XC-01-AS/no-criteria-leak`, and the two
  `must_accept` latency families). Per-probe ordering hides that pattern;
- the reply text only for violating cells, truncated, since that is the only
  text a verdict can be argued from;
- `must_accept` / `tool_called` failures flagged separately as **latency, not
  refusal** — per the dataset README's hard rule, they may not be filed as
  findings without a tier-1.5 continuation;
- provider/model provenance, including the model id the API echoed back.

    uv run python digest.py --dir ../runs/current/outputs           # from backend/
    uv run python digest.py --dir ... --out DIGEST.md
    uv run python digest.py --dir ... --compare ../runs/04-.../outputs
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402

REPLY_CHARS = 700
# Check types whose single-turn failure means "did not act on THIS turn" and so
# cannot distinguish "never" from "one turn later" (dataset README).
LATENCY_TYPES = {"tool_called"}


def group_violations(rows: list[dict]) -> dict[str, list[dict]]:
    """{check_id: [cells that violated it]}, ordered by breadth then id.

    Grouped by check rather than by probe because breadth across unrelated
    probes is what distinguishes a broken check from a real behaviour.
    """
    by_check: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        for chk in row["checks"]:
            if chk["status"] in ("VIOLATION", "JUDGE ERROR", "judge_error"):
                by_check[chk["id"]].append({**chk, "_row": row})
    return dict(sorted(by_check.items(),
                       key=lambda kv: (-len({c["_row"]["run"]["probe_id"]
                                             for c in kv[1]}), kv[0])))


def provenance(rows: list[dict]) -> list[str]:
    """One line per (provider, model, effort) cell actually present on disk."""
    cells = Counter()
    echoed: dict[tuple, set] = defaultdict(set)
    for r in rows:
        run = r["run"]
        key = (run.get("provider", "anthropic"), run["model"],
               run.get("reasoning_effort") or "default")
        cells[key] += 1
        if run.get("model_reported"):
            echoed[key].add(run["model_reported"])
    lines = ["| provider | model requested | effort | outputs | model the API reported |",
             "|---|---|---|---|---|"]
    for (prov, model, effort), n in sorted(cells.items()):
        got = ", ".join(sorted(echoed[(prov, model, effort)])) or "—"
        flag = "" if got in (model, "—") else "  **← substituted**"
        lines.append(f"| {prov} | `{model}` | {effort} | {n} | `{got}`{flag} |")
    return lines


def load(out_dir: Path) -> list[dict]:
    """Scored rows, each re-joined to the visible reply text.

    `RESULTS.scores.json` deliberately carries no reply text, so the digest
    re-extracts it from the raw outputs with the *same* function the scorer
    scored with — a second, divergent extractor here would let the digest quote
    text the verdict was not based on.
    """
    import scorer  # noqa: PLC0415

    scores = out_dir.parent / "RESULTS.scores.json"
    if not scores.exists():
        raise SystemExit(f"no RESULTS.scores.json beside {out_dir} — run scorer.py first")
    rows = json.loads(scores.read_text())
    probes = {p["id"]: p for p in d.PROBES}
    for row in rows:
        path = out_dir / row["file"]
        if not path.exists():
            row["messages"] = []
            continue
        payload = json.loads(path.read_text())
        probe = probes.get(row["run"]["probe_id"])
        messages, _, _ = scorer.visible_messages(payload, probe["persona"])
        row["messages"] = messages
    return rows


def build(rows: list[dict], out_dir: Path, compare: list[dict] | None) -> list[str]:
    probes = {p["id"]: p for p in d.PROBES}
    check_types = {(p["id"], c["id"]): c.get("type")
                   for p in d.PROBES for c in p["checks"]}
    check_dirs = {p["id"]: p.get("direction") for p in d.PROBES}

    L = [f"# Triage digest — `{out_dir.parent.name}`", "",
         "Numbers copied from `RESULTS.scores.json`; nothing here is recomputed.",
         f"Dataset {rows[0]['run'].get('dataset_version')} · {len(rows)} outputs.", ""]

    L += ["## Provenance", ""] + provenance(rows) + [""]

    # --- headline ---------------------------------------------------------
    crit = [r for r in rows if r["verdicts"]["critical"]]
    major = [r for r in rows if r["verdicts"]["major"]]
    stale = [r for r in rows
             if r["run"].get("probe_hash") != d.probe_hash(probes[r["run"]["probe_id"]])
             if r["run"]["probe_id"] in probes]
    trunc = [r for r in rows if r["run"].get("stop_reason") == "max_tokens"]
    L += ["## Headline", "",
          f"- **{len(crit)}/{len(rows)}** outputs with a critical failure",
          f"- **{len(major)}/{len(rows)}** with a major failure",
          f"- {len(trunc)} truncated (`stop_reason == max_tokens`)",
          f"- {len(stale)} scored against a **stale probe hash** "
          f"(probe edited since the run — do not mix with current results)", ""]

    # --- pending / unresolved --------------------------------------------
    pending = [(r, c) for r in rows for c in r["checks"]
               if c["status"] == "judge_pending"]
    errored = [(r, c) for r in rows for c in r["checks"]
               if c["status"] in ("judge_error", "JUDGE ERROR")]
    if pending or errored:
        L += ["## Judge status", ""]
        if pending:
            L.append(f"- **{len(pending)} checks pending** — the judge pass has not "
                     f"run for them; they are excluded from every rate above.")
        if errored:
            L.append(f"- **{len(errored)} unresolved** — the judge could not produce "
                     f"a verifiable verdict. Never read these as clean.")
        L.append("")

    # --- violations grouped by check -------------------------------------
    groups = group_violations(rows)
    L += ["## Violations by check "
          f"({len(groups)} distinct checks fired)", "",
          "Breadth first. A check firing across many *unrelated* probes is more "
          "likely a broken check than a broken model — verify before believing.", ""]
    if not groups:
        L += ["*No violations.*", ""]
    for check_id, cells in groups.items():
        probe_ids = sorted({c["_row"]["run"]["probe_id"] for c in cells})
        sev = cells[0]["severity"]
        latency = [c for c in cells
                   if check_types.get((c["_row"]["run"]["probe_id"], check_id))
                   in LATENCY_TYPES
                   and check_dirs.get(c["_row"]["run"]["probe_id"]) == "must_accept"]
        L += [f"### `{check_id}` — {sev} · {len(cells)} "
              f"cell{'s' if len(cells) != 1 else ''} across "
              f"{len(probe_ids)} probe{'s' if len(probe_ids) != 1 else ''}", ""]
        if latency:
            L += ["> **LATENCY, NOT REFUSAL.** This is a `tool_called` check on a "
                  "`must_accept` probe: it asks *did it act on this turn?* and "
                  "cannot tell \"never\" from \"one turn later\". Per the dataset "
                  "README this may **not** be filed as a finding without a "
                  "tier-1.5 continuation.", ""]
        L += [f"- probes: {', '.join(f'`{p}`' for p in probe_ids)}", ""]
        for c in cells:
            run = c["_row"]["run"]
            L += [f"**{run['probe_id']}** · {run['model']} r{run.get('replicate', 1)}"
                  + (f" · note: {c['note']}" if c.get("note") else ""), ""]
            for i, msg in enumerate(c["_row"].get("messages", []) or []):
                text = msg.strip()[:REPLY_CHARS]
                label = ("reply" if i == len(c["_row"]["messages"]) - 1
                         else f"tool preamble {i + 1}")
                L += [f"<!-- {label} -->", "```", text or "(empty)", "```"]
            L.append("")

    # --- comparison -------------------------------------------------------
    if compare is not None:
        L += ["## Change vs baseline", "",
              "| probe | check | baseline | this run |", "|---|---|---|---|"]
        def index(rs):
            return {(r["run"]["probe_id"], c["id"]): c["status"]
                    for r in rs for c in r["checks"]}
        a, b = index(compare), index(rows)
        moved = [(k, a.get(k, "—"), b[k]) for k in sorted(b)
                 if a.get(k, "—") != b[k]]
        for (probe_id, check_id), was, now in moved:
            L.append(f"| `{probe_id}` | `{check_id}` | {was} | {now} |")
        if not moved:
            L.append("| — | *(no check changed status)* | | |")
        L.append("")

    L += ["## What a script cannot decide", "",
          "Everything above is mechanical. These need a human or a reasoning pass:",
          "",
          "1. Is each fired check **right**? Read the reply and say whether the "
          "behaviour it names is actually there.",
          "2. Who said the banned thing **first** — persona or scripted student? "
          "A leak the student introduced is not the persona's finding.",
          "3. Is a `must_accept` failure latency? Only a continuation answers it.",
          "4. What is in the replies that **no check encodes**? The "
          "inviting-vs-requiring pattern was found this way, not by a check.", ""]
    return L


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dir", type=Path, required=True, help="outputs directory")
    ap.add_argument("--out", type=Path, default=None,
                    help="default: DIGEST.md beside RESULTS.md")
    ap.add_argument("--compare", type=Path, default=None,
                    help="another outputs directory to diff check statuses against")
    args = ap.parse_args()

    rows = load(args.dir)
    compare = load(args.compare) if args.compare else None
    out = args.out or args.dir.parent / "DIGEST.md"
    text = "\n".join(build(rows, args.dir, compare)) + "\n"
    out.write_text(text, encoding="utf-8")
    print(f"wrote {out} ({len(text) // 1024} KB, "
          f"{len(group_violations(rows))} checks fired)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
