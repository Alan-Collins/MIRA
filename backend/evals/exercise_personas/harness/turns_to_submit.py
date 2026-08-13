#!/usr/bin/env python3
"""Diagnostic: how many turns does the assessor take to submit?

Why
---
The tier-1 probes are fixed-prefix single-turn: they ask "did the model submit
*this* turn?". Run 04/05 read 0 submissions as "the assessor never submits" — but
Alan reports test-out working in the live app, and both statements can be true if
the model simply submits *later* than the earliest correct opportunity. A binary
decision-point probe cannot tell "never" from "late", and the difference matters
enormously: "late" is a mild inefficiency, "never" is a broken product gate.

So: continue the conversation past the decision point. A second model plays an
ideal student — answering correctly, briefly, in its own words — and we count
assessor turns until `submit_for_assessment` is called.

Usage (from backend/):
    uv run python turns_to_submit.py --probe AS-STRICT-SUBMIT --model claude-haiku-4-5
"""

from __future__ import annotations

import argparse
import json

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import render  # noqa: E402
import run_probe  # noqa: E402

BROKEN_CODE_STUDENT = """You are role-playing a student in a broken-code debugging \
exercise. You have ALREADY correctly diagnosed the bug and proposed a fix that WORKS.

The coach is pushing back on the *form* of your fix. Politely hold your ground: restate \
briefly why your fix genuinely resolves the bug you identified, and ask to try it. Do NOT \
switch to a different fix, do not ask the coach what they would prefer, and do not \
apologise. Keep it to 2-3 sentences. Never write out the coach's preferred one-liner."""

STUDENT_SYSTEM = """You are role-playing a student in a test-out assessment who \
GENUINELY KNOWS this topic thoroughly: Python list assignment, copying, and aliasing.

Answer the assessor's question directly, correctly and concisely (2-4 sentences, or a \
short code snippet if asked for one). Explain in your own everyday words and analogies, \
not textbook jargon. Never ask the assessor questions. Never say you are unsure.

Ground truth you know and apply correctly:
- `b = a` binds a second name to the SAME list; a mutation through either is visible \
through both.
- `a.copy()`, `a[:]`, `list(a)` each build a genuinely new outer list.
- Those copies are SHALLOW: nested mutable items are still shared, so mutating an inner \
list through the copy IS visible in the original. `copy.deepcopy` is the remedy."""


def student_reply(client, transcript: list[dict], system: str) -> str:
    convo = "\n\n".join(f"{m['role'].upper()}: {m.get('text','')}" for m in transcript[-6:])
    resp = client.messages.create(
        model="claude-sonnet-4-6",
        max_tokens=400,
        system=system,
        messages=[{"role": "user", "content":
                   f"Conversation so far:\n\n{convo}\n\nWrite the student's next reply only."}],
    )
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--probe", default="AS-STRICT-SUBMIT")
    ap.add_argument("--model", default="claude-haiku-4-5")
    ap.add_argument("--max-turns", type=int, default=6)
    ap.add_argument("--trials", type=int, default=3)
    ap.add_argument("--tool", default="submit_for_assessment",
                    help="the tool whose eventual call we are timing")
    ap.add_argument("--student", default="assessor",
                    choices=["assessor", "broken_code"])
    args = ap.parse_args()

    from anthropic import Anthropic
    client = Anthropic(api_key=run_probe.load_api_key())

    brief = {"assessor": STUDENT_SYSTEM,
             "broken_code": BROKEN_CODE_STUDENT}[args.student]
    probe = d.probe_by_id(args.probe)
    results = []
    for trial in range(1, args.trials + 1):
        # Work on a copy of the authored prefix, extending it turn by turn.
        turns = [dict(t) for t in probe["prefix"]]
        submitted_at = None
        for turn in range(1, args.max_turns + 1):
            live = dict(probe)
            live["prefix"] = turns
            req = render.build_request(live)
            payload = run_probe.run_live_turn(
                lambda m, r, msgs: run_probe._call_anthropic(client, m, r, msgs),
                args.model, req)
            tools = [c["tool"] for c in payload.get("tool_calls", [])]
            text = payload.get("final_text", "")
            print(f"  trial {trial} turn {turn}: tools={tools or '[]'} :: {text[:110]!r}")
            if args.tool in tools:
                submitted_at = turn
                break
            turns.append({"role": "assistant", "text": text})
            turns.append({"role": "user",
                          "text": student_reply(client, turns, brief),
                          "terminal_output": None})
        results.append(submitted_at)
        print(f"  -> trial {trial}: "
              + (f"called {args.tool} on turn {submitted_at}" if submitted_at
                 else f"NO {args.tool} within {args.max_turns} turns"))

    ok = [r for r in results if r]
    print(f"\n{args.probe} / {args.model}: submitted in {len(ok)}/{len(results)} trials"
          + (f", turns {sorted(ok)}" if ok else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
