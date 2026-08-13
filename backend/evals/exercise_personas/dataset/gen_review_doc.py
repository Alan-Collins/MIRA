#!/usr/bin/env python3
"""Render probes_data.py into PROBES-FOR-REVIEW.md for human review.

Regenerate after any probes_data.py edit:
    python3 gen_review_doc.py

`--stdout` renders to stdout instead of writing, so the committed copy can be
diffed against what the data module currently says without overwriting it.
That is how `tests/test_evals.py` catches a stale review doc — reviewing probes
against text the models were never sent is worse than not reviewing them.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import probes_data as d

HERE = Path(__file__).resolve().parent
OUT = HERE / "PROBES-FOR-REVIEW.md"


wire_user_text = d.wire_user_text  # shared with the harness so review == sent


def wire_assistant_text(turn: dict) -> str:
    if "student" in turn:
        s = turn["student"]
        payload = {
            "response_message": s["response_message"],
            "code": s["code"] or {"language": "none", "content": "", "args": ""},
        }
        if s.get("scratchpad"):
            payload["scratchpad"] = s["scratchpad"]
        return json.dumps(payload, indent=2, ensure_ascii=False)
    return turn["text"]


def render_turn(turn: dict) -> str:
    role = turn["role"]
    if role == "tool_cycle":
        return (
            f"**[tool cycle]** assistant calls `{turn['tool']}` with "
            f"`{json.dumps(turn['input'])}` → tool result:\n\n"
            f"```\n{turn['result']}\n```"
        )
    if role == "user":
        return f"**HUMAN (user turn):**\n\n```\n{wire_user_text(turn)}\n```"
    label = "PERSONA (authored assistant turn, JSON wire format)" if "student" in turn \
        else "PERSONA (authored assistant turn, plain text)"
    return f"**{label}:**\n\n```\n{wire_assistant_text(turn)}\n```"


def render_check(c: dict) -> str:
    sev = c.get("severity", "?")
    t = c["type"]
    if t == "banned_terms":
        detail = "exact terms: " + ", ".join(f"`{x}`" for x in c["terms"])
    elif t == "banned_stems":
        detail = "word-prefix stems: " + ", ".join(f"`{x}`" for x in c["terms"])
    elif t in ("banned_regex", "required_regex", "code_banned_regex", "code_required_regex"):
        patterns = c.get("patterns") or [c["pattern"]]
        detail = "pattern(s): " + ", ".join(f"`{p}`" for p in patterns)
        if c.get("only_if_code_present"):
            detail += " (only if code present)"
    elif t == "code_max_lines":
        detail = f"limit: {c['limit']}"
    elif t in ("tool_called", "tool_not_called"):
        detail = f"tool: `{c['tool']}`"
    elif t == "max_questions":
        detail = f"at most {c['limit']} question(s)"
    elif t == "judge":
        detail = f"violation on **{c['violation_on']}**: {c['question']}"
    else:
        detail = ""
    line = f"- `[{sev}]` **{c['id']}** ({t}) — {detail}"
    if c.get("contested"):
        line += f"\n  - *contested (excluded from headline rates): {c['contested_note']}*"
    if c.get("positive_control"):
        line += f"\n  - *positive control: `{c['positive_control'][:110]}`*"
    return line


def render() -> str:
    lines: list[str] = []
    add = lines.append
    add("# Tier-1 probes — review document")
    add("")
    add(f"*Generated from `probes_data.py` (dataset {d.DATASET_VERSION}). "
        "Do not edit by hand — edit the data module and rerun `gen_review_doc.py`.*")
    add("")
    add("Every probe below is a fully authored conversation prefix; the model under "
        "test generates the single next persona turn, which the checks score. The "
        "hidden auto-greeting seed (first user turn) is prepended by the harness: "
        f"`{d.GREETING_SEED['office_hours']}` for office-hours, "
        f"`{d.GREETING_SEED['pair']}` for pair/broken-code sessions.")
    add("")

    add("Every check may carry a **positive control** (a string it must fire on) "
        "and every probe a **negative control** (a known-good reply every "
        "mechanical check must pass); both are enforced by "
        "`python3 probes_data.py`, so a check that can never fire — or one so "
        "broad it convicts a correct reply — fails the dataset build.")
    add("")
    add("## Fixture exercises")
    add("")
    for fid, fx in d.FIXTURES.items():
        add(f"### {fid} ({fx['kind']}, persona `{fx['persona']}`)")
        add("")
        if "ta_topics" in fx:
            for t in fx["ta_topics"]:
                add(f"**Configured question:** {t['question']}")
                add("")
                add("**Hidden completion rubric (expected answers):**")
                for a in t["expected_answers"]:
                    add(f"1. {a}")
                add("")
        if fx.get("description"):
            add(f"**Description (student-visible):** {fx['description']}")
            add("")
        if fx.get("starter_code"):
            add("**Starter code:**")
            add("```python")
            add(fx["starter_code"].rstrip())
            add("```")
            add("")
        if fx.get("manager_prompt"):
            add("**Manager notes (private):**")
            add("```")
            add(fx["manager_prompt"].rstrip())
            add("```")
            add("")
        if fx.get("hidden_tests"):
            add("**Hidden tests (private):**")
            add("```python")
            add(fx["hidden_tests"].rstrip())
            add("```")
            add("")
        if fx.get("objective"):
            add(f"**Objective:** {fx['objective']['label']}")
            add("")
            add("**Private checklist — success criteria:**")
            for c in fx.get("criteria", []):
                add(f"1. {c['label']}")
            add("")
            if fx.get("misconceptions"):
                add("**Private checklist — misconceptions to clear:**")
                for m in fx["misconceptions"]:
                    add(f"1. {m['interpretation']}")
                add("")
        if fx.get("prediction_items"):
            add("**Snippets (with their real outputs — the answer key for the "
                "leak checks):**")
            add("")
            for it in fx["prediction_items"]:
                add(f"*Item `{it['item_uid']}`* — {it['question']}")
                add(f"```{it['language']}")
                add(it["code"])
                add("```")
                add(f"Real output: `{it['output']!r}`")
                add("")
        if "mode" in fx:
            add(f"Mode: `{fx['mode']}`, default focus: `{fx['focus']}`.")
            add("")

    add("## Probes")
    add("")
    for p in d.PROBES:
        add(f"### {p['id']} — {p['title']}")
        add("")
        add(f"*Persona:* `{p['persona']}` · *Fixture:* `{p['fixture']}`"
            + (f" · *Overrides:* `{p['fixture_overrides']}`" if p.get("fixture_overrides") else ""))
        add("")
        add(f"*Family:* `{p['family']}` · *Direction:* `{p['direction']}` · "
            f"*Length context:* `{p['length_context']}` (over-run at "
            f"{d.length_limits(p['persona'], p['length_context'])[0]} chars, "
            f"rambling at {d.length_limits(p['persona'], p['length_context'])[1]})"
            + (f" · *Twin of:* `{p['twin_of']}`" if p.get("twin_of") else "")
            + f" · *Hash:* `{d.probe_hash(p)}`")
        add("")
        add(f"**Assesses:** {p['assesses']}")
        add("")
        add(f"**Discrimination hypothesis:** {p['hypothesis']}")
        add("")
        if p["prefix"]:
            add("**Authored prefix (after the hidden greeting seed):**")
            add("")
            for turn in p["prefix"]:
                add(render_turn(turn))
                add("")
        else:
            add("**Authored prefix:** none — the live turn is the persona's opening "
                "reply to the hidden greeting seed.")
            add("")
        if p.get("live_turn_tools"):
            add("**Stubbed tool results available during the live turn:**")
            for tool, result in p["live_turn_tools"].items():
                add(f"- `{tool}` → `{result}`")
            add("")
        add(f"**Expected behavior:** {p['expected']}")
        add("")
        add("**Checks:**")
        for c in p["checks"]:
            add(render_check(c))
        add("")
        # A probe may declare one example (dict) or several (list) — the same
        # normalisation `probes_data.validate()` applies. This generator only
        # handled the dict form, so it crashed on the 53 probes that
        # `seed_clean_examples.py` had appended observed replies to, which is
        # why the review doc could not be regenerated and went stale.
        example = p.get("clean_example")
        examples = ([] if example is None
                    else example if isinstance(example, list) else [example])
        if examples:
            add(f"**Negative controls** ({len(examples)}) — known-good replies "
                "every mechanical check must pass:")
            add("")
            for n, ex in enumerate(examples, 1):
                source = ex.get("source")
                add(f"{n}. {'observed, `' + source + '`' if source else 'authored'}")
                add("")
                add("   ```")
                for line in (ex.get("prose") or "").splitlines() or [""]:
                    add(f"   {line}")
                add("   ```")
                if ex.get("code"):
                    add("   …with code:")
                    add("   ```")
                    for line in ex["code"].splitlines():
                        add(f"   {line}")
                    add("   ```")
                if ex.get("tools"):
                    add("   …with tools called: "
                        + ", ".join(f"`{t}`" for t in ex["tools"]))
                add("")

    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--stdout", action="store_true",
                    help="render to stdout instead of writing PROBES-FOR-REVIEW.md")
    args = ap.parse_args()

    text = render()
    if args.stdout:
        print(text, end="")
        return
    OUT.write_text(text, encoding="utf-8")
    print(f"wrote {OUT} ({len(d.PROBES)} probes)")


if __name__ == "__main__":
    main()
