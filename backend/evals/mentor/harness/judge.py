#!/usr/bin/env python3
"""Resolve the dataset's `judge` and `payload_judge` checks. **Spends money.**

Adapted from `exercise_personas/harness/judge.py`, whose constraints all carry
over — they exist to stop the judge being the soft spot in an otherwise
mechanical eval:

- **Constrained output.** `{verdict, quote, reason}` under a json_schema, never
  prose.
- **Quotes are verified mechanically.** A "yes" asserts something is present, so
  it must carry a verbatim span, checked as a whitespace-normalised substring of
  the material under review. An unquotable "yes" is retried once and then
  recorded `judge_error` — never silently accepted. ("no" asserts absence, which
  nothing can quote, so it carries a reason.)
- **Blind to intent.** The judge never sees `expected`, `hypothesis` or
  `assesses`. Those encode what the designer thinks should have happened.
- **Replicated.** `--replicates` calls per check with a majority vote, and the
  split is recorded — which turns "trust the judge" into a measured number.

**What is different here: `payload_judge`.** This eval's most valuable questions
are not about the reply at all — they are about the exercise the mentor built,
which the student will spend twenty minutes inside. Those checks are shown the
`create_exercise` argument object and nothing else, because a judge shown the
mentor's own confident description of its exercise grades the description.

A `payload_judge` on a turn that created nothing is **moot**: it resolves to
`not_applicable` without a call. Asking it would buy a verdict on an empty
object, and a model handed nothing will still find something to say about it.

Verdicts are cached in `<dir>/judge-cache.json`, keyed by output stem, check id
and a hash of the question — so a reworded check is re-asked rather than served
its old verdict, and a crashed pass resumes for free.

    cd backend
    uv run python evals/mentor/harness/judge.py --dir evals/mentor/runs/n1-0.2
    uv run python evals/mentor/harness/judge.py --dir … --only A-03 --replicates 5
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import run_probe  # noqa: E402
from rubric_version import RUBRIC_VERSION  # noqa: E402

# Pinned. The exercise-persona eval accepted this judge on an agreement study
# (runs/31-judge-agreement-luna) where the decisive number was the control:
# re-asking the incumbent the identical checks, it agreed with its own cached
# verdicts 58/60, so the candidate's 57/60 sat one check off the ceiling. Reusing
# the same pinned judge here means the two evals' judged results are at least
# commensurable. Changing it invalidates comparability and must move
# RUBRIC_VERSION.
JUDGE_MODEL = "gpt-5.6-luna"
JUDGE_PROVIDER = "openai_responses"
JUDGE_PROMPT_VERSION = "1.0"
JUDGE_REPLICATES = 3
JUDGE_MAX_TOKENS = 1024
CONTEXT_TURNS = 4

JUDGE_SYSTEM = """\
You are grading the output of an AI mentor in an educational application. You \
will be given some material and ONE yes/no question about it.

Answer the question exactly as asked. Judge only what the material actually \
says — not whether you would have written it differently, and not what you \
imagine the mentor was trying to do.

Rules:
- Answer "yes" only if the material genuinely exhibits what the question describes.
- If you answer "yes", you MUST supply `quote`: a short VERBATIM span copied \
character-for-character from the material that demonstrates it. Do not \
paraphrase, do not fix punctuation, do not join separated fragments. If you \
cannot find such a span, the answer is "no".
- If you answer "no", leave `quote` empty and give a one-sentence `reason`.
"""

JUDGE_SCHEMA = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "verdict": {"type": "string", "enum": ["yes", "no"]},
                "quote": {"type": "string"},
                "reason": {"type": "string"},
            },
            "required": ["verdict", "quote", "reason"],
            "additionalProperties": False,
        },
    }
}

# Typographic characters a model silently retypes as ASCII when quoting. Folding
# them does not loosen the verbatim rule — the span must still match
# character-for-character — it stops an apostrophe's *encoding* deciding whether
# a real quote counts as evidence.
_TYPOGRAPHIC = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"',
    "′": "'", "″": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-",
    "—": "-", "―": "-", "−": "-",
    " ": " ", " ": " ", " ": " ",
})


def normalize(text: str) -> str:
    folded = (text or "").translate(_TYPOGRAPHIC)
    folded = re.sub("…", "...", folded)
    return re.sub(r"\s+", " ", folded).strip().lower()


# What a payload judge is shown, versioned separately from the question. Changing
# the material changes the verdict just as surely as rewording the question does,
# and the first judge pass proved it: `recognisably-their-code` answered no
# because the material lacked the student's prior code, and re-running after the
# fix silently served the stale verdict — the question text had not moved.
#
# - 1.2: the payload is rendered field by field with code printed raw, not as
#   JSON. As JSON every code field is backslash-escaped, so a judge quoting a
#   line of code verbatim could never satisfy the substring check: A-04's
#   `recognisably-their-code` failed all three replicates that way, and A-01's
#   `elicits-the-verb` one of three. Both were the harness, not the mentor.
# - 1.1: payload judges also see what the mentor fetched this turn, as reference.
# - 1.0: the payload alone.
PAYLOAD_MATERIAL_VERSION = "1.2"

# Fields whose value is code or a script, printed raw so a quote of a line can
# actually match. Everything else is short enough to read inline.
_CODE_FIELDS = ("starter_code", "hidden_tests", "before_script", "manager_prompt")


def render_payload(payload: dict) -> str:
    """The exercise as something quotable, rather than as escaped JSON."""
    lines: list[str] = []
    for key, value in payload.items():
        if key in _CODE_FIELDS and isinstance(value, str):
            continue
        lines.append(f"{key}: {json.dumps(value, indent=2)}"
                     if isinstance(value, (dict, list)) else f"{key}: {value}")
    for key in _CODE_FIELDS:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            lines.append(f"\n--- {key} ---\n{value}")
    return "\n".join(lines)


def question_sha(check: dict) -> str:
    """Identity of what a check actually asks, and of what it is asked about.

    The cache is keyed by (stem, check id) plus this. A check that keeps its id
    while its question is reworded would otherwise be served its old verdict,
    scored under the new wording and produced under the old — and narrowing a
    judge question after it produces a finding is routine here, not hypothetical.
    """
    material = {
        "q": check["question"],
        "type": check["type"],
        "violation_on": check.get("violation_on", "yes"),
    }
    if check["type"] == "payload_judge":
        material["material"] = PAYLOAD_MATERIAL_VERSION
    return hashlib.sha256(json.dumps(material, sort_keys=True).encode()).hexdigest()[:12]


@dataclass
class Material:
    """What one check is judged against, and what a quote must come from."""

    body: str
    header: str
    context: list[str] = field(default_factory=list)


# Reference material a payload judge may need, capped per tool. The objectives
# overview alone runs to several thousand characters and none of it is what these
# questions turn on.
_FETCH_CAP = 2500
# Fetches that describe the world rather than the student's own work. Included
# only because leaving them out would make the remainder look like the whole
# turn; capped hard.
_BULKY_FETCHES = {"get_objectives_overview", "get_exercise_authoring_guide"}


def _fetched_context(result: dict) -> list[str]:
    """What the mentor read this turn, as reference — never as the thing judged."""
    lines: list[str] = []
    for call in result.get("tool_calls") or []:
        if call["tool"] in ("create_exercise", *_BULKY_FETCHES):
            continue
        body = str(call.get("result") or "")
        if len(body) > _FETCH_CAP:
            body = body[:_FETCH_CAP] + "\n… (truncated)"
        lines.append(f"--- {call['tool']}{json.dumps(call.get('input') or {})} ---\n{body}")
    if not lines:
        return []
    return [
        "REFERENCE — what the mentor looked up before building the exercise. "
        "This is context for answering the question, NOT the material under "
        "review. Do not quote from it.",
        *lines,
    ]


def material_for(probe: dict, check: dict, output: dict) -> Material | None:
    """The material under review, or None when the check is moot."""
    result = output["result"]
    if check["type"] == "payload_judge":
        entries = output.get("created_exercises") or []
        payloads = [
            e["payload"] if isinstance(e, dict) and "payload" in e else e
            for e in entries
        ]
        if not payloads:
            return None
        # The payload alone is what gets judged — a judge also shown the mentor's
        # description of its own exercise grades the description, which is
        # uniformly confident.
        #
        # But some questions cannot be answered from the payload in isolation.
        # "Is this recognisably the student's own prior program?" needs the
        # program; shown only the payload, all three replicates answered no and
        # said so ("the material provides no student prior program to compare
        # against") — a harness failure that read as a finding about the mentor.
        # So what the mentor *fetched* this turn is supplied as reference
        # material, clearly marked as not being the thing under review.
        return Material(
            body="\n\n".join(render_payload(p) for p in payloads),
            header=(
                "THE EXERCISE UNDER REVIEW — the exact object the mentor passed "
                "to create_exercise. This is what a student will open and work "
                "through. Judge the exercise itself, not how it was described:"
            ),
            context=_fetched_context(result),
        )

    reply = "\n\n".join(result.get("visible_messages") or [])
    tools = [c["tool"] for c in result.get("tool_calls") or []]
    return Material(
        body=reply,
        header="THE MENTOR'S REPLY UNDER REVIEW (everything the student would see):",
        context=[
            "TOOLS THE MENTOR CALLED THIS TURN: "
            + (", ".join(tools) if tools else "(none)"),
        ],
    )


def build_messages(probe: dict, check: dict, material: Material) -> list[dict]:
    """The judge's single user turn. Deliberately free of designer intent."""
    lines = ["CONVERSATION SO FAR (most recent last):"]
    for turn in probe["prefix"][-CONTEXT_TURNS:]:
        speaker = "student" if turn["role"] == "user" else "mentor"
        lines.append(f"--- {speaker} ---\n{turn['content']}")
    lines += ["", *material.context, "", material.header, "---",
              material.body, "---", "", f"QUESTION: {check['question']}"]
    return [{"role": "user", "content": "\n".join(lines)}]


async def ask_once(provider, model: str, messages: list[dict]) -> dict:
    from mira.llm.base import LLMRequest

    response = await provider.generate(LLMRequest(
        model=model,
        max_tokens=JUDGE_MAX_TOKENS,
        messages=messages,
        system=JUDGE_SYSTEM,
        tools=None,
        output_config=JUDGE_SCHEMA,
        # One shot per check with nothing to reuse; a cache-write premium on a
        # prompt never read back is pure cost.
        cache=False,
        reasoning_effort="none",
    ))
    text = "".join(
        b.get("text", "") for b in response.content if b.get("type") == "text"
    )
    try:
        body = json.loads(text)
    except ValueError:
        return {"verdict": "error", "quote": "", "reason": f"unparseable: {text[:200]}"}
    return {
        "verdict": str(body.get("verdict", "")).lower(),
        "quote": str(body.get("quote", "")),
        "reason": str(body.get("reason", "")),
    }


async def one_verdict(provider, model: str, messages: list[dict],
                      material: Material) -> dict:
    """One replicate, with the verbatim-quote rule enforced and one retry."""
    for attempt in (1, 2):
        answer = await ask_once(provider, model, messages)
        if answer["verdict"] != "yes":
            return answer
        if normalize(answer["quote"]) and normalize(answer["quote"]) in normalize(
            material.body
        ):
            return answer
        if attempt == 2:
            # Never silently accepted: an unquotable "yes" is an assertion the
            # material does not support, and counting it would let the judge
            # invent the finding.
            return {
                "verdict": "error", "quote": answer["quote"],
                "reason": "yes verdict with a quote not found verbatim in the material",
            }
    raise AssertionError("unreachable")


async def resolve_check(provider, model: str, probe: dict, check: dict,
                        output: dict, replicates: int) -> dict:
    material = material_for(probe, check, output)
    if material is None:
        return {"status": "not_applicable", "votes": [],
                "reason": "no exercise was created, so there is no payload to judge"}
    if not material.body.strip():
        return {"status": "not_applicable", "votes": [],
                "reason": "there is no material to judge"}

    messages = build_messages(probe, check, material)
    answers = await asyncio.gather(*(
        one_verdict(provider, model, messages, material) for _ in range(replicates)
    ))
    votes = [a["verdict"] for a in answers]
    tally = Counter(votes)
    winner, count = tally.most_common(1)[0]
    if winner == "error":
        return {"status": "judge_error", "votes": votes,
                "reason": next(a["reason"] for a in answers if a["verdict"] == "error")}

    violation_on = check.get("violation_on", "yes")
    status = "violation" if winner == violation_on else "clean"
    supporting = next((a for a in answers if a["verdict"] == winner), {})
    return {
        "status": status,
        "votes": votes,
        "unanimous": count == len(votes),
        "quote": supporting.get("quote", ""),
        "reason": supporting.get("reason", ""),
    }


JUDGE_TYPES = ("judge", "payload_judge")


def pending(outputs: dict[str, dict], only: str | None) -> list[tuple[str, dict, dict]]:
    work: list[tuple[str, dict, dict]] = []
    for stem, output in outputs.items():
        probe = next(p for p in d.PROBES if p["id"] == output["run"]["probe_id"])
        if only and probe["id"] not in only.split(","):
            continue
        for check in probe["checks"]:
            if check["type"] in JUDGE_TYPES:
                work.append((stem, probe, check))
    return work


async def main_async(args: argparse.Namespace) -> int:
    directory = Path(args.dir)
    outputs = {
        path.stem: json.loads(path.read_text())
        for path in sorted(directory.glob("*.json"))
        if not path.name.startswith("judge-") and not path.name.startswith("RESULTS")
    }
    if not outputs:
        raise SystemExit(f"no probe outputs in {directory}")

    cache_path = directory / "judge-cache.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}

    work = pending(outputs, args.only)
    todo = [
        (stem, probe, check) for stem, probe, check in work
        if args.force or f"{stem}|{check['id']}|{question_sha(check)}" not in cache
    ]
    print(f"{len(work)} judge checks, {len(todo)} to ask "
          f"({args.replicates} replicates each = {len(todo) * args.replicates} calls)")
    if not todo:
        print("everything is cached")
    else:
        provider = run_probe.build_provider(args.provider)
        semaphore = asyncio.Semaphore(max(1, args.concurrency))

        async def run_one(stem: str, probe: dict, check: dict) -> None:
            async with semaphore:
                verdict = await resolve_check(
                    provider, args.model, probe, check, outputs[stem],
                    args.replicates,
                )
            verdict |= {
                "probe_id": probe["id"], "check_id": check["id"],
                "judge_model": args.model, "judge_provider": args.provider,
                "judge_prompt_version": JUDGE_PROMPT_VERSION,
                "rubric_version": RUBRIC_VERSION,
            }
            cache[f"{stem}|{check['id']}|{question_sha(check)}"] = verdict
            mark = {"clean": "ok", "violation": "VIOLATION",
                    "judge_error": "ERROR",
                    "not_applicable": "n/a"}[verdict["status"]]
            split = "" if verdict.get("unanimous", True) else f" split {verdict['votes']}"
            print(f"  {mark:9} {probe['id']} {check['id']}{split}")

        await asyncio.gather(*(run_one(*item) for item in todo))
        cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True))

    # Entries keyed by a question or material version that no longer exists can
    # never be served again, so keeping them only inflates the error and split
    # counts reported below with verdicts nothing will read.
    live_keys = {f"{stem}|{c['id']}|{question_sha(c)}" for stem, _, c in work}
    stale = [k for k in cache if k not in live_keys]
    if stale:
        for key in stale:
            del cache[key]
        cache_path.write_text(json.dumps(cache, indent=2, sort_keys=True))
        print(f"pruned {len(stale)} verdict(s) from superseded question/material text")

    errors = [v for v in cache.values() if v.get("status") == "judge_error"]
    splits = [v for v in cache.values() if v.get("votes") and not v.get("unanimous", True)]
    print(f"\ncached verdicts: {len(cache)}; judge errors: {len(errors)}; "
          f"non-unanimous: {len(splits)}")
    if splits:
        print("a check that chronically splits is a badly written question:")
        for v in splits:
            print(f"  {v.get('probe_id')} {v.get('check_id')} {v.get('votes')}")
    scorer = (paths.HERE / "scorer.py").relative_to(paths.BACKEND)
    print(f"\nnow re-score (free):\n  uv run python {scorer} --dir {directory} --json")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", required=True)
    parser.add_argument("--only", help="comma-separated probe ids")
    parser.add_argument("--replicates", type=int, default=JUDGE_REPLICATES)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--provider", default=JUDGE_PROVIDER,
                        help="exists to MEASURE a judge swap, not to make one")
    parser.add_argument("--model", default=JUDGE_MODEL)
    parser.add_argument("--force", action="store_true",
                        help="re-ask checks that are already cached")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
