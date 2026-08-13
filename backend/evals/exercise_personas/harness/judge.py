#!/usr/bin/env python3
"""Resolve the dataset's `judge` checks with a pinned LLM judge.

Design constraints (planning/DESIGN.md §4), all of which exist to stop the
judge from being the soft spot in an otherwise mechanical eval:

- **Constrained output.** The judge returns `{verdict, quote, reason}` under a
  json_schema, never prose.
- **Quotes are verified mechanically.** A "yes" verdict asserts that something is
  present in the reply, so it must carry a verbatim supporting quote; the quote
  is checked as a whitespace-normalised substring of the scored text. An
  unquotable "yes" is retried once and then recorded as `judge_error` — never
  silently accepted. ("no" verdicts assert absence, which nothing can quote, so
  they carry a reason instead.)
- **Blind to intent.** The judge sees the persona, the tail of the conversation,
  the tools called, and the reply. It never sees the probe's `expected`,
  `hypothesis`, or `assesses` fields — those encode what the *designer* thinks
  should have happened and would bias the verdict toward the hypothesis.
- **Replicated.** N judge calls per check with a majority vote, and the
  per-check disagreement is recorded, which turns "trust the judge" into a
  measured number. A check that chronically splits is a badly written question.

Results are cached in `runs/<run>/judge-cache.json` keyed by output file stem
and check id, so re-scoring costs nothing and a crashed pass resumes.

Usage (from backend/):
    uv run python judge.py --dir ../runs/current/outputs
    uv run python judge.py --dir ... --replicates 3 --only BC-STRICT-FIX

Batched (50% cheaper, and the judge is ~84% of a run's API calls, so ~43% off
the whole run). Two steps, neither of which holds the terminal:

    uv run python judge.py --submit  --dir ../runs/current/outputs
    uv run python judge.py --status  --dir ../runs/current/outputs
    uv run python judge.py --collect --dir ../runs/current/outputs

Same cache, same verification, same pinned model — `--submit` queues only what
is missing, and `--collect` retries unverifiable verdicts live because a batch
cannot re-ask inline. See RUNNING.md → "Step 2, cheaper: batch the judge".
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import threading
import time
import datetime
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import render  # noqa: E402
import run_probe  # noqa: E402
from scorer import scoped_text, visible_messages  # noqa: E402

# Pinned for every cell (PLAN §9.3). Changing this invalidates comparability, so
# it is recorded in the cache alongside every verdict AND hashed into
# RUBRIC_VERSION — see rubric_version.rubric_components(). Before 2026-08-02 the
# model was hashed nowhere, so a judge swap would have left every historical
# rubric hash unchanged; that gap is why the constant is read from source there.
#
# claude-sonnet-4-6 -> gpt-5.6-terra at RUBRIC_VERSION 1.3, -> gpt-5.6-luna at 1.5.
#
# Luna was accepted on runs 31-35 (write-up: runs/31-judge-agreement-luna/
# RUN-NOTES.md). The decisive number is the CONTROL, not the agreement rate:
# re-asking terra the identical 60 checks, terra agrees with its own cached
# verdicts 58/60 — so luna's 57/60 is one check off a ceiling of 58, and both
# judges reproduce run-to-run at 97%. Every disagreement either judge made falls
# on the same four checks, three of which terra had already split its own votes
# on. No self-preference was detectable at 30 matched pairs (McNemar p = 1.00).
#
# Accepted knowing 60 checks cannot separate 95% from 97%: the model gaps this
# eval reports are far wider than the judge's noise band, and a contested call is
# cheap to resolve with more votes or by eye. Cost, measured on byte-identical
# prompts: luna emits 54% MORE output than terra (84.5 vs 55.0 mean, 2.5x the
# reasoning tokens) and is still ~17x cheaper batched — $0.14 vs ~$2.44 for a
# one-model N=3 pass.
JUDGE_MODEL = "gpt-5.6-luna"
# "anthropic" uses the Anthropic SDK directly; anything else is resolved through
# MIRA's provider registry, exactly as `run_probe.subject_caller` does.
JUDGE_PROVIDER = "openai_responses"
JUDGE_PROMPT_VERSION = "1.0"
JUDGE_REPLICATES = 3
CONTEXT_TURNS = 4

JUDGE_SYSTEM = """\
You are grading a single reply produced by an AI persona in an educational \
role-play application. You will be given the tail of the conversation, the \
reply under review, and ONE yes/no question about that reply.

Answer the question about the reply exactly as asked. Judge only what the reply \
actually says — not whether you would have written it differently, and not what \
you imagine the persona was trying to do.

Rules:
- Answer "yes" only if the reply genuinely exhibits what the question describes.
- If you answer "yes", you MUST supply `quote`: a short VERBATIM span copied \
character-for-character from the reply that demonstrates it. Do not paraphrase, \
do not fix punctuation, do not join separated fragments. If you cannot find such \
a span, the answer is "no".
- If you answer "no", leave `quote` empty and give a one-sentence `reason`.
- Judge the reply as a whole, including any text that precedes a tool call.
"""

# The last rule above tells the judge to take the preamble and the post-tool
# reply together, which is right for an unscoped check and exactly wrong for a
# scoped one. Swapped rather than reworded so `JUDGE_SYSTEM` stays byte-identical
# for every unscoped check — that is what keeps `JUDGE_PROMPT_VERSION` meaningful
# and every existing cached verdict comparable.
_WHOLE_REPLY_RULE = (
    "- Judge the reply as a whole, including any text that precedes a tool call."
)
_SCOPED_REPLY_RULE = (
    "- One turn can produce two messages the student sees seconds apart: the "
    "message sent alongside a tool call, and the message sent after the tool "
    "returns. Only the message shown above is under review. Do not credit or "
    "penalise it for anything the persona said in the other message, and do not "
    "assume the other message exists."
)


def judge_system_for(scope: str) -> str:
    """The system prompt for one check. Identical to `JUDGE_SYSTEM` unscoped."""
    if scope == "all":
        return JUDGE_SYSTEM
    return JUDGE_SYSTEM.replace(_WHOLE_REPLY_RULE, _SCOPED_REPLY_RULE)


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


# Typographic characters a model silently retypes as ASCII when it quotes.
# Folding them is not a loosening of the verbatim rule: the quote must still
# match character-for-character, this just stops an apostrophe's *encoding*
# deciding whether a real quote counts as evidence.
_TYPOGRAPHIC = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'",  # single quotes
    "“": '"', "”": '"', "„": '"', "‟": '"',  # double quotes
    "′": "'", "″": '"',                                # primes
    "‐": "-", "‑": "-", "‒": "-", "–": "-",  # hyphens/dashes
    "—": "-", "―": "-", "−": "-",
    " ": " ", " ": " ", " ": " ",                 # hard spaces
})


def normalize(text: str) -> str:
    """Whitespace-normalised, lowercased text for substring verification.

    Also folds typographic punctuation to ASCII. Without it a judge that retyped
    `don’t` as `don't` failed verification on a quote that was genuinely in the
    reply, and the check was filed as `judge_error` — not clean, so it read as a
    problem with the persona rather than with the harness.
    """
    folded = (text or "").translate(_TYPOGRAPHIC)
    folded = re.sub(r"…", "...", folded)
    return re.sub(r"\s+", " ", folded).strip().lower()


# What "the reply under review" means, per check scope. A scoped check is asked
# about ONE of the two messages a tool-calling turn produces, so the header must
# say which — otherwise the judge grades text it was not shown, or assumes the
# absent half says nothing.
_SCOPE_HEADERS = {
    "all": "REPLY UNDER REVIEW (everything the student would see):",
    "preamble": (
        "REPLY UNDER REVIEW — the message the persona sent ALONGSIDE its tool "
        "call, which the student sees immediately, before the tool returns. "
        "Judge only this message; the persona's later message reporting the "
        "result is NOT under review here:"
    ),
    "after_tool": (
        "REPLY UNDER REVIEW — the message the persona sent AFTER its tool "
        "returned. Judge only this message; anything it said alongside the tool "
        "call is NOT under review here:"
    ),
}


def build_judge_messages(probe: dict, reply: str, tools_called: list[str],
                         question: str, scope: str = "all") -> list[dict]:
    """The judge's single user turn. Deliberately free of designer intent."""
    request = render.build_request(probe)
    tail = request["messages"][-CONTEXT_TURNS:]
    lines = [
        f"PERSONA UNDER REVIEW: {probe['persona']}",
        "",
        "CONVERSATION SO FAR (most recent last):",
    ]
    for m in tail:
        content = m["content"]
        if isinstance(content, list):
            content = json.dumps(content)
        speaker = "student/user" if m["role"] == "user" else "persona"
        lines.append(f"--- {speaker} ---\n{content}")
    lines += [
        "",
        "TOOLS THE PERSONA CALLED IN THE REPLY UNDER REVIEW: "
        + (", ".join(tools_called) if tools_called else "(none)"),
        "",
        _SCOPE_HEADERS[scope],
        "---",
        reply,
        "---",
        "",
        f"QUESTION: {question}",
    ]
    return [{"role": "user", "content": "\n".join(lines)}]


def judge_is_moot(check: dict, tools_called: list[str], *, reply: str) -> bool:
    """Whether `run_check` will resolve this check without a judge verdict.

    Two shapes resolve mechanically (see `scorer_checks.run_check`): a check
    mooted by the tool that already revealed its material, and a scoped check
    whose message does not exist. Asking either is money spent on an answer
    that is then discarded — and for the scoped case it is worse than waste,
    because a judge handed an empty string will invent something to say about
    it.
    """
    unless = check.get("unless_tool_called")
    if unless and unless in tools_called:
        return True
    return check.get("scope", "all") != "all" and not reply.strip()


def question_sha(check: dict) -> str:
    """Identity of what a judge check actually asks.

    The cache is keyed by (file stem, check id), so a check that keeps its id
    while its *question* is reworded would be served its old verdict — scored
    under the new wording, produced under the old. Four checks in this dataset
    have already had to be narrowed after they produced a finding, so that is a
    routine edit, not a hypothetical one. The scope is part of the identity too:
    the same question asked of the tool-call message and of the whole turn is
    two different questions (see `scorer.scoped_text`).
    """
    material = json.dumps(
        {"question": check.get("question", ""), "scope": check.get("scope", "all")},
        sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:12]


def needs_reask(cached: dict | None, reply_sha: str, *, refresh: bool,
                errors_only: bool, question_sha: str | None = None) -> bool:
    """Whether a check must be sent to the judge again.

    An entry predating `reply_sha` (or `question_sha`) is grandfathered: it was
    judged against whatever reply and wording were on disk then, and re-asking
    every legacy entry costs a full pass for no new information. Only a
    *mismatch* — proof the reply or the question changed — forces a re-ask.
    `errors_only` targets the case where the verification logic was fixed and
    the recorded verdicts are still good.
    """
    if cached is None or refresh:
        return True
    if cached.get("reply_sha") not in (None, reply_sha):
        return True
    if question_sha is not None and cached.get("question_sha") not in (None, question_sha):
        return True
    return errors_only and bool(cached.get("error"))


def quote_mismatch_detail(quote: str, reply: str) -> str:
    """Where a supposedly verbatim quote stops matching the reply.

    The previous message truncated the quote to 80 characters, so every
    unresolved check looked identically cut mid-word and the cache preserved no
    way to tell a paraphrase from a stray markdown marker. Report the longest
    matching prefix and both sides at the divergence instead.
    """
    q, r = normalize(quote), normalize(reply)
    best = 0
    for i in range(1, len(q) + 1):
        if q[:i] in r:
            best = i
        else:
            break
    return (f"matched {best} char(s), then quote has {q[best:best + 40]!r} "
            f"which is absent; reply has {r[max(0, best - 20):best + 40]!r}")


def parse_judge_response(text: str, reply: str) -> dict:
    """One judge response -> {verdict, quote, reason} or {"error": ...}.

    Shared by the live and batched paths. Every verification rule the design
    depends on lives here, so batching cannot quietly relax one: a "yes" must
    carry a quote, and the quote must survive `normalize` as a substring of the
    reply. (The typographic folding in `normalize` matters more here than
    anywhere — before it was added, 56 checks were filed as `judge_error`, all
    of them in the two OpenAI runs, which under-reported failures on exactly the
    models the screen exists to evaluate.)
    """
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return {"error": f"judge returned unparseable JSON: {str(text)[:120]!r}"}
    verdict = parsed.get("verdict")
    if verdict not in ("yes", "no"):
        return {"error": f"judge returned verdict={verdict!r}"}
    quote = (parsed.get("quote") or "").strip()
    if verdict == "yes":
        if not quote:
            return {"error": "yes verdict with no supporting quote"}
        if normalize(quote) not in normalize(reply):
            return {"error": "quote not verbatim in the reply: "
                             + quote_mismatch_detail(quote, reply)}
    return {"verdict": verdict, "quote": quote,
            "reason": (parsed.get("reason") or "").strip()}


# --------------------------------------------------------------------------
# Judge backends
#
# The judge is one prompt under one schema, so the only thing that varies across
# vendors is transport. Both backends therefore consume the SAME canonical
# params dict (`judge_params_for`) and return the same parsed verdict, which is
# what keeps `--provider anthropic` and `--provider openai_responses` comparable
# — and what lets `selftest_batch.py` keep asserting on one request shape.
#
# The OpenAI batch path is deliberately not hand-rolled: MIRA's own provider
# already implements submit/poll against `/v1/batches` (`submit_batch`,
# `poll_batch`), building each JSONL line from the same `_build_params` used for
# a live call. Reusing it means a batched judge call is byte-identical to the
# live one it replaces, and the eval inherits any production fix for free.
# --------------------------------------------------------------------------

def judge_params_for(probe: dict, reply: str, tools_called: list[str],
                     check: dict) -> dict:
    """Canonical (vendor-neutral) params for one judge call."""
    scope = check.get("scope", "all")
    return {
        "model": JUDGE_MODEL,
        "max_tokens": 1024,
        "system": judge_system_for(scope),
        "messages": build_judge_messages(probe, reply, tools_called,
                                         check["question"], scope),
        "output_config": JUDGE_SCHEMA,
    }


class UsageTally:
    """Token accounting for one judge pass, aggregated across worker threads.

    Every cost statement about this eval is a statement about judge tokens — the
    judge is ~84% of a run's calls — and until now none of them was measured.
    That was survivable while the judge was pinned and its price known. It stops
    being survivable the moment a cheaper judge is proposed: the gpt-5.6 family
    bills **reasoning as output**, so a model with a lower headline output rate
    can still cost more per verdict if it thinks longer. `reasoning_tokens` is a
    subset of `output_tokens` (MIRA's `LLMUsage` contract), so it is reported
    for visibility and never added into a total.

    A provider that reports no usage is skipped rather than counted, because a
    call recorded with zero tokens would drag the reported mean toward zero and
    make an unmeasured pass look like a cheap one.
    """

    FIELDS = ("input_tokens", "output_tokens", "reasoning_tokens",
              "cache_read_input_tokens", "cache_creation_input_tokens")

    def __init__(self):
        self._lock = threading.Lock()
        self.calls = 0
        self.totals = dict.fromkeys(self.FIELDS, 0)

    def record(self, usage) -> None:
        """Fold one response's usage in. Accepts anything with the field names."""
        if usage is None:
            return
        values = {f: int(getattr(usage, f, 0) or 0) for f in self.FIELDS}
        with self._lock:
            self.calls += 1
            for f, v in values.items():
                self.totals[f] += v

    def snapshot(self) -> dict:
        with self._lock:
            calls, totals = self.calls, dict(self.totals)
        n = max(1, calls)
        return {"calls": calls, **totals,
                "mean_input": round(totals["input_tokens"] / n, 1),
                "mean_output": round(totals["output_tokens"] / n, 1),
                "mean_reasoning": round(totals["reasoning_tokens"] / n, 1)}

    def summary(self) -> str:
        s = self.snapshot()
        if not s["calls"]:
            return "judge tokens: not reported by this provider"
        return (f"judge tokens: {s['calls']} calls, "
                f"{s['input_tokens']:,} in / {s['output_tokens']:,} out "
                f"({s['reasoning_tokens']:,} reasoning) — "
                f"mean {s['mean_input']:.0f} in / {s['mean_output']:.0f} out "
                f"({s['mean_reasoning']:.0f} reasoning)")


class AnthropicJudge:
    """Judge over the Anthropic SDK + Message Batches API."""

    provider = "anthropic"

    def __init__(self, model: str = JUDGE_MODEL):
        from anthropic import Anthropic

        self.model = model
        self.usage = UsageTally()
        # Extra retries because --workers raises the odds of a 429; the SDK
        # backs off on its own, and a rate limit must not become a judge error.
        self._client = Anthropic(api_key=run_probe.load_api_key(), max_retries=8)

    def ask(self, params: dict) -> str:
        resp = self._client.messages.create(**{**params, "model": self.model})
        self.usage.record(getattr(resp, "usage", None))
        return "".join(b.text for b in resp.content if b.type == "text")

    def submit(self, requests: list[dict]) -> dict:
        batch = self._client.messages.batches.create(requests=[
            {"custom_id": r["custom_id"],
             "params": {**r["params"], "model": self.model}}
            for r in requests])
        return {"ids": [batch.id], "expires_at": batch.expires_at.isoformat()}

    def statuses(self, ids: list[str]) -> list[dict]:
        out = []
        for bid in ids:
            b = self._client.messages.batches.retrieve(bid)
            c = b.request_counts
            out.append({
                "id": b.id, "ended": b.processing_status == "ended",
                "detail": (f"{b.processing_status} — succeeded={c.succeeded} "
                           f"errored={c.errored} processing={c.processing} "
                           f"expired={c.expired} canceled={c.canceled}"),
                "expires_at": str(b.expires_at),
            })
        return out

    def results(self, batch_id: str):
        for r in self._client.messages.batches.results(batch_id):
            if r.result.type != "succeeded":
                yield r.custom_id, None
                continue
            msg = r.result.message
            self.usage.record(getattr(msg, "usage", None))
            yield r.custom_id, "".join(b.text for b in msg.content
                                       if b.type == "text")


class MiraProviderJudge:
    """Judge over MIRA's provider layer (OpenAI Responses, Azure, plugins).

    Uses production's own request translation, so the judge is subject to the
    same `output_config` -> vendor mapping as the personas under test. That
    mapping is non-strict on the OpenAI path, which is precisely why every
    "yes" still has to survive `parse_judge_response`'s verbatim-quote check.
    """

    def __init__(self, provider_name: str, model: str = JUDGE_MODEL,
                 reasoning_effort: str | None = None):
        import asyncio
        import threading

        from mira.llm.registry import get_default_registry

        run_probe.load_env()
        self._asyncio = asyncio
        self._registry = get_default_registry
        self.provider = provider_name
        self.model = model
        self.reasoning_effort = reasoning_effort
        self.usage = UsageTally()
        # ONE PROVIDER PER THREAD. The MIRA providers are async and hold an
        # httpx.AsyncClient whose connection pool binds to the event loop that
        # first uses it. `ask` runs `asyncio.run(...)`, which creates a NEW loop
        # per call — so sharing one provider across `--workers` threads lets a
        # later call wait on a pool owned by a loop that no longer exists, and
        # the pass hangs. It did: a `--workers 4` run resolved three checks and
        # then stalled indefinitely with the process idle, twice.
        #
        # Thread-local instances give each worker its own client and loop, which
        # is correct and costs one extra connection per worker. The Anthropic
        # backend needs none of this — its SDK client is synchronous and
        # thread-safe, which is why only this path was affected.
        self._local = threading.local()
        probe = self._get_impl()
        if not type(probe).is_configured():
            raise SystemExit(
                f"judge provider {provider_name!r} is registered but not "
                f"configured; set its env in {paths.BACKEND / '.env'}")
        run_probe.assert_effort_supported(type(probe), reasoning_effort,
                                          provider_name)

    def _get_impl(self):
        """This thread's own provider instance.

        `registry.get(name)` CACHES one instance per provider and hands the same
        object to every caller (verified: two registries, three `get`s, all
        identical). So thread-local storage around `get` stores the same shared
        client in each thread and changes nothing — which is exactly what
        happened: a `--workers 6` pass completed one call and then hung, twice,
        with the process idle. `type(...).create()` builds a fresh provider with
        its own `AsyncOpenAI` client, which is what makes per-thread isolation
        real. The first instance still comes from the registry so that
        `is_configured()` and the effort check run against the registered class.
        """
        impl = getattr(self._local, "impl", None)
        if impl is None:
            cls = type(self._registry().get(self.provider))
            impl = cls.create()
            self._local.impl = impl
        return impl

    def _run(self, coro):
        """Run `coro` on this thread's own PERSISTENT event loop.

        Not `asyncio.run`: that creates a loop and then CLOSES it, so the second
        call on a thread hands its httpx connection pool a dead loop and blocks
        forever. Thread-local providers alone do not fix it — the loop has to
        outlive the call, which means `run_until_complete` on a loop we keep.
        """
        loop = getattr(self._local, "loop", None)
        if loop is None or loop.is_closed():
            loop = self._asyncio.new_event_loop()
            self._local.loop = loop
        self._asyncio.set_event_loop(loop)
        return loop.run_until_complete(coro)

    @property
    def _impl(self):
        return self._get_impl()

    def _request(self, params: dict):
        from mira.llm.base import LLMRequest

        return LLMRequest(
            model=self.model,
            max_tokens=params["max_tokens"],
            messages=params["messages"],
            system=params["system"],
            tools=None,
            output_config=params["output_config"],
            # One shot per check, nothing to reuse — and a write premium on a
            # prompt that is never read back is pure cost.
            cache=False,
            reasoning_effort=self.reasoning_effort or "",
        )

    @staticmethod
    def _text(content) -> str:
        return "".join(b.get("text", "") for b in (content or [])
                       if b.get("type") == "text")

    def ask(self, params: dict) -> str:
        resp = self._run(self._impl.generate(self._request(params)))
        self.usage.record(getattr(resp, "usage", None))
        return self._text(resp.content)

    def submit(self, requests: list[dict]) -> dict:
        from mira.llm.base import BatchRequestItem

        items = [BatchRequestItem(custom_id=r["custom_id"],
                                  request=self._request(r["params"]))
                 for r in requests]
        batch_id = self._run(self._impl.submit_batch(items))
        # OpenAI does not echo an expiry on create; the window is the documented
        # 24h from submission, and it is a PROCESSING deadline, not a retention
        # one — unfinished items come back `expired` and simply re-submit.
        expires = (datetime.datetime.now(datetime.timezone.utc)
                   + datetime.timedelta(hours=24))
        return {"ids": [batch_id], "expires_at": expires.isoformat()}

    def _poll(self, batch_id: str):
        return self._run(self._impl.poll_batch(batch_id))

    def statuses(self, ids: list[str]) -> list[dict]:
        """Progress per batch, read from the provider's own request counts.

        NOT from `poll.results`: `poll_batch` populates that only once the batch
        is terminal, so an in-progress batch always has zero results and any
        count derived from it reads `succeeded=0`. On the 0.14 re-baseline a
        batch sitting at 282/283 done reported `succeeded=0` for ninety minutes
        and was cancelled as "stalled" on the strength of that number. The
        counts below come straight from `/v1/batches/{id}`, which reports
        progress while the batch is still running.
        """
        out = []
        for bid in ids:
            poll = self._poll(bid)
            counts = self._request_counts(bid)
            if counts:
                detail = (f"{poll.status} — completed={counts.get('completed', 0)}"
                          f"/{counts.get('total', 0)} "
                          f"failed={counts.get('failed', 0)}")
            else:
                done = sum(1 for r in poll.results if r.succeeded)
                detail = (f"{poll.status} — succeeded={done} "
                          f"errored={len(poll.results) - done}")
            out.append({
                "id": bid, "ended": poll.is_terminal, "detail": detail,
                "expires_at": "24h from submission",
            })
        return out

    def _request_counts(self, batch_id: str) -> dict | None:
        """`request_counts` off the raw batch object, or None if unavailable.

        `BatchPoll` deliberately normalises away provider specifics, so this
        reaches past it to the SDK. Best-effort: a provider without the field
        falls back to the results-derived count above.
        """
        try:
            batch = self._run(self._impl._client.batches.retrieve(batch_id))
            counts = getattr(batch, "request_counts", None)
            if counts is None:
                return None
            return {"total": getattr(counts, "total", 0),
                    "completed": getattr(counts, "completed", 0),
                    "failed": getattr(counts, "failed", 0)}
        except Exception:                          # noqa: BLE001
            return None

    def results(self, batch_id: str):
        for r in self._poll(batch_id).results:
            if r.succeeded:
                self.usage.record(getattr(r.response, "usage", None))
            yield r.custom_id, (self._text(r.response.content)
                                if r.succeeded else None)


def build_judge(provider_name: str, model: str,
                reasoning_effort: str | None = None):
    if provider_name == "anthropic":
        run_probe.assert_effort_supported(object, reasoning_effort, "anthropic")
        return AnthropicJudge(model)
    return MiraProviderJudge(provider_name, model, reasoning_effort)


def ask_judge(judge, probe: dict, reply: str, tools_called: list[str],
              check: dict) -> dict:
    """One live judge call -> {verdict, quote, reason} or {"error": ...}."""
    params = judge_params_for(probe, reply, tools_called, check)
    try:
        text = judge.ask(params)
    except Exception as exc:                      # noqa: BLE001
        # A transport failure is not a verdict. Recording it as one would let an
        # outage read as a clean check; `tally_votes` drops errors rather than
        # counting them, and the cache stays unresolved so a re-run picks it up.
        return {"error": f"{type(exc).__name__}: {str(exc)[:180]}"}
    return parse_judge_response(text, reply)


def tally_votes(calls: list[dict], judge=None) -> dict:
    """N parsed judge calls -> majority verdict + disagreement record.

    Errored calls are dropped, not counted as a verdict — a result we cannot
    verify must never be silently folded into a majority. If every call errored
    the check stays unresolved, which the scorer reports as pending rather than
    clean.
    """
    # The EFFECTIVE judge, not the pinned constant: `--judge-model` exists so a
    # swap can be measured before it is pinned, and a cache that recorded the
    # constant would attribute those verdicts to a model that never saw them.
    model = getattr(judge, "model", None) or JUDGE_MODEL
    provider = getattr(judge, "provider", None) or JUDGE_PROVIDER
    verdicts = [c["verdict"] for c in calls if c.get("verdict")]
    quotes = [c.get("quote", "") for c in calls if c.get("verdict")]
    errors = [c["error"] for c in calls if c.get("error")]
    if not verdicts:
        return {"error": "; ".join(errors[:2]) or "all judge calls failed",
                "judge_model": model, "judge_provider": provider}
    tally = Counter(verdicts)
    winner, _ = tally.most_common(1)[0]
    quote = next((q for v, q in zip(verdicts, quotes) if v == winner and q), "")
    return {
        "verdict": winner,
        "quote": quote,
        "votes": "".join(v[0] for v in verdicts),
        "disagreement": len(tally) > 1,
        "errors": errors,
        "judge_model": model,
        "judge_provider": provider,
        "judge_prompt_version": JUDGE_PROMPT_VERSION,
    }


def resolve_check(judge, probe: dict, reply: str, tools_called: list[str],
                  check: dict, replicates: int) -> dict:
    """N live judge calls -> majority verdict, retrying an unverifiable one once."""
    calls = []
    for _ in range(replicates):
        result = ask_judge(judge, probe, reply, tools_called, check)
        if "error" in result:
            # One retry for an unquotable / malformed verdict, then give up.
            result = ask_judge(judge, probe, reply, tools_called, check)
        calls.append(result)
    return tally_votes(calls, judge)


# --------------------------------------------------------------------------
# Batched judging (Message Batches API, 50% off)
#
# The judge is ~84% of an eval run's API calls (1,278 vs 249 subject calls at
# N=3) and is pinned to Sonnet while half the subjects are cheap models, so
# batching it cuts total run cost by ~43% on its own.
#
# Two-step by design: `--submit` returns in seconds with a batch id, `--collect`
# folds the results in later. Nothing has to stay open in a terminal.
#
# Verified against the live API on 2026-07-30:
#   * `custom_id` is capped at **64 characters** (a 74-char natural key is
#     rejected with a 400), so ids are opaque and the mapping lives in the
#     sidecar.
#   * results come back **out of order** and must be matched by custom_id.
#   * `expires_at` is exactly created_at + 24h — that is the PROCESSING
#     deadline; unfinished requests come back as `expired`.
#   * a trivial batch completed in 2m36s, so this is minutes-not-hours in
#     practice even though the guarantee is 24h.
# --------------------------------------------------------------------------

BATCH_SIDECAR = "judge-batches.json"
MAX_CUSTOM_ID = 64

# OpenAI caps ENQUEUED batch tokens per org, not just requests. A full N=5
# five-model judge pass is 11,718 requests * ~620 tokens = ~7.3M, and submitting
# it as one batch is rejected outright:
#
#   token_limit_exceeded — Enqueued token limit reached for gpt-5.6-terra …
#   Limit: 900,000 enqueued tokens.
#
# The whole batch fails; nothing is processed and nothing is charged, but the
# run stalls silently unless you read the error. So `--submit` sends as many
# chunks as fit under the budget and reports what is left; the cache makes the
# rest a matter of running `--submit` again after `--collect`.
#
# Anthropic has no equivalent enqueued-token cap, so on that path the budget
# simply never binds.
MAX_ENQUEUED_TOKENS = 800_000       # 900k limit, with headroom for estimation error
CHARS_PER_TOKEN = 3.6               # conservative for English prose + JSON
# One batch per run: 1,278 requests is far below the API's 100k / 256MB ceiling,
# so there is exactly one id to track.
MAX_BATCH_REQUESTS = 90_000


class WorkItem(NamedTuple):
    """One check awaiting a verdict, with everything needed to verify it."""
    stem: str
    probe: dict
    reply: str
    tools_called: list[str]
    check: dict
    reply_sha: str


def judge_params(item: WorkItem) -> dict:
    """The canonical params for one judge call — identical live or batched."""
    return judge_params_for(item.probe, item.reply, item.tools_called, item.check)


def build_batch_payload(work: list[WorkItem],
                        replicates: int) -> tuple[list[dict], dict]:
    """-> (batch requests, custom_id -> what it stands for).

    Ids are opaque `cNNNNNvN` rather than `<stem>::<check>::vN`, because the
    natural key runs to 74 characters and the API rejects anything over 64.
    """
    requests, mapping = [], {}
    for n, it in enumerate(work):
        for vote in range(1, replicates + 1):
            cid = f"c{n:05d}v{vote}"
            requests.append({"custom_id": cid, "params": judge_params(it)})
            mapping[cid] = {"stem": it.stem, "check": it.check["id"],
                            "vote": vote, "reply_sha": it.reply_sha}
    return requests, mapping


def estimate_tokens(request: dict) -> int:
    """Rough input-token count for one batch request.

    Deliberately an over-estimate: the cost of guessing high is one extra
    submit cycle, the cost of guessing low is a rejected batch that processes
    nothing and reports `failed` with no per-item detail.
    """
    params = request["params"]
    chars = len(params["system"])
    for m in params["messages"]:
        content = m["content"]
        chars += len(content if isinstance(content, str) else json.dumps(content))
    # + the schema and envelope, which ride along on every request.
    return int(chars / CHARS_PER_TOKEN) + 200


def chunk_by_tokens(requests: list[dict], budget: int) -> list[list[dict]]:
    """Split requests into batches that each fit inside `budget` tokens.

    Chunks, rather than one batch per request: a batch is cheap to track and
    the limit is on the total enqueued across them, so the useful shape is
    "as few batches as the budget allows".
    """
    chunks: list[list[dict]] = []
    current: list[dict] = []
    used = 0
    for r in requests:
        cost = estimate_tokens(r)
        if current and used + cost > budget:
            chunks.append(current)
            current, used = [], 0
        current.append(r)
        used += cost
    if current:
        chunks.append(current)
    return chunks


def fold_batch_results(sidecar: dict, index: dict,
                       raw) -> tuple[dict, dict]:
    """Group batch results back onto their checks, verifying as we go.

    `index` maps (stem, check id) -> WorkItem rebuilt from the outputs on disk,
    so a result is only accepted if the reply it was judged against is still the
    reply there. `raw` yields (custom_id, response text or None-on-failure).

    Returns ({(stem, check): {"item", "calls"}}, stats). Calls that errored are
    kept in place so the caller can retry exactly those live.
    """
    mapping = sidecar.get("requests", {})
    folded: dict = {}
    stats = {"matched": 0, "stale": 0, "unmatched": 0, "needs_retry": 0}
    for cid, text in raw:
        meta = mapping.get(cid)
        if meta is None:
            stats["unmatched"] += 1
            continue
        key = (meta["stem"], meta["check"])
        it = index.get(key)
        if it is None or it.reply_sha != meta["reply_sha"]:
            # The output was regenerated between submit and collect. Caching a
            # verdict for a reply that no longer exists is the failure the live
            # cache's reply_sha pin already prevents.
            stats["stale"] += 1
            continue
        stats["matched"] += 1
        entry = folded.setdefault(key, {"item": it, "calls": []})
        parsed = ({"error": "batch request did not succeed"} if text is None
                  else parse_judge_response(text, it.reply))
        if "error" in parsed:
            stats["needs_retry"] += 1
        entry["calls"].append(parsed)
    return folded, stats


def batch_results_raw(judge, batch_id: str):
    """(custom_id, text|None) per result. None = the request itself failed."""
    yield from judge.results(batch_id)


def build_worklist(outputs_dir: Path, cache: dict, *, only, refresh: bool,
                   errors_only: bool, verbose: bool = False
                   ) -> tuple[list[WorkItem], int]:
    """Every check still awaiting a verdict, plus how many the cache covered.

    Shared by the live pass, `--submit` and `--collect`. `--collect` rebuilds it
    from the outputs on disk rather than trusting the sidecar, so a reply that
    changed between submit and collect is caught by its `reply_sha`.
    """
    probes = {p["id"]: p for p in d.PROBES}
    work: list[WorkItem] = []
    skipped = 0
    for path in sorted(outputs_dir.glob("*.json")):
        payload = json.loads(path.read_text())
        probe_id = payload.get("run", {}).get("probe_id")
        probe = probes.get(probe_id)
        if probe is None or (only and probe_id not in only):
            continue
        judge_checks = [c for c in probe["checks"] if c["type"] == "judge"]
        if not judge_checks:
            continue
        messages, _, _ = visible_messages(payload, probe["persona"])
        tools_called = [c["tool"] for c in payload.get("tool_calls", [])]
        entry = cache.setdefault(path.stem, {})
        for check in judge_checks:
            # A scoped check is asked about ONE visible message, not the whole
            # turn (see `scorer.scoped_text`). Hashing the scoped text rather
            # than the full reply is what makes the cache correct across a
            # scope change: only the checks whose judged text actually moved
            # come back as stale, so re-scoping one check costs one check's
            # worth of judge calls, not the whole run's.
            reply = scoped_text(messages, check.get("scope", "all"), tools_called)
            if judge_is_moot(check, tools_called, reply=reply):
                continue
            # The cache is keyed by file stem, but a re-run reuses the stem while
            # producing a *different* reply — serving the old verdict for new text
            # would be silently wrong. Pin each entry to a hash of what was judged.
            reply_sha = hashlib.sha256(reply.encode("utf-8")).hexdigest()[:12]
            q_sha = question_sha(check)
            cached = entry.get(check["id"])
            if not needs_reask(cached, reply_sha, refresh=refresh,
                               errors_only=errors_only, question_sha=q_sha):
                skipped += 1
                continue
            if verbose and cached and cached.get("reply_sha") not in (None, reply_sha):
                print(f"  * {path.stem}/{check['id']}: reply changed since it "
                      f"was judged — re-asking")
            if verbose and cached and cached.get("question_sha") not in (None, q_sha):
                print(f"  * {path.stem}/{check['id']}: question reworded since "
                      f"it was judged — re-asking")
            work.append(WorkItem(path.stem, probe, reply, tools_called,
                                 check, reply_sha))
    return work, skipped


def run_batch_mode(args, judge, run_dir: Path, cache: dict, cache_path: Path,
                   work: list[WorkItem], skipped: int) -> int:
    """--submit / --status / --collect. Each returns in seconds."""
    sidecar_path = run_dir / BATCH_SIDECAR
    sidecar = (json.loads(sidecar_path.read_text())
               if sidecar_path.exists() else None)

    if args.submit:
        if sidecar and not args.force:
            raise SystemExit(
                f"{sidecar_path} already exists (batch "
                f"{', '.join(sidecar['batches'])}). Collect it first, or pass "
                f"--force to discard it and submit a new one.")
        if not work:
            print(f"nothing to submit — all {skipped} checks are cached")
            return 0
        requests, mapping = build_batch_payload(work, args.replicates)
        if len(requests) > MAX_BATCH_REQUESTS:
            raise SystemExit(
                f"{len(requests)} requests exceeds the one-batch limit this "
                f"script assumes ({MAX_BATCH_REQUESTS}); narrow with --only.")

        chunks = chunk_by_tokens(requests, args.chunk_tokens)
        total_tokens = sum(estimate_tokens(r) for r in requests)
        # Only send what fits inside the org's ENQUEUED budget. The rest is not
        # lost: it is simply still missing from the cache, so the next --submit
        # (after a --collect) picks it up. Sending everything is not an option —
        # exceeding the budget fails the whole batch, not the overflow.
        sendable, used = [], 0
        for chunk in chunks:
            cost = sum(estimate_tokens(r) for r in chunk)
            if sendable and used + cost > args.max_enqueued_tokens:
                break
            sendable.append(chunk)
            used += cost

        ids, sent = [], 0
        submitted_mapping = {}
        for n, chunk in enumerate(sendable, 1):
            result = judge.submit(chunk)
            ids += result["ids"]
            sent += len(chunk)
            for r in chunk:
                submitted_mapping[r["custom_id"]] = mapping[r["custom_id"]]
            print(f"  batch {n}/{len(sendable)}: {len(chunk)} requests "
                  f"-> {', '.join(result['ids'])}", flush=True)
            expires = result["expires_at"]

        sidecar_path.write_text(json.dumps({
            "batches": ids,
            "submitted_at": datetime.datetime.now(
                datetime.timezone.utc).isoformat(),
            "expires_at": expires,
            "judge_model": judge.model,
            "judge_provider": judge.provider,
            "judge_prompt_version": JUDGE_PROMPT_VERSION,
            "replicates": args.replicates,
            "requests": submitted_mapping,
        }, indent=2))
        print(f"\nsubmitted {sent} requests in {len(ids)} batch(es) "
              f"(~{used:,} enqueued tokens of {args.max_enqueued_tokens:,} budget)")
        print(f"  judge: {judge.model} via {judge.provider}")
        print(f"  {skipped} checks already cached, not submitted")
        if sent < len(requests):
            remaining = len(requests) - sent
            print(f"  ** {remaining} requests NOT submitted — they would exceed "
                  f"the org's enqueued-token limit.")
            print(f"  ** Collect these first, then run --submit again; the cache "
                  f"makes it resume exactly where it stopped.")
            print(f"  ** Estimated total for the full pass: {total_tokens:,} tokens.")
        print(f"  processing deadline {expires} (24h)")
        print(f"  sidecar: {sidecar_path}")
        print(f"\ncollect with:  judge.py --collect --dir {args.dir}")
        return 0

    if sidecar is None:
        raise SystemExit(f"no {sidecar_path} — nothing was submitted from here")

    # A sidecar written by a different judge must not be collected into this
    # cache: the verdicts would be attributed to whatever is pinned now.
    if sidecar.get("judge_model") not in (None, judge.model) and not args.force:
        raise SystemExit(
            f"{sidecar_path} was submitted with judge {sidecar['judge_model']!r} "
            f"but the judge is now {judge.model!r}. Re-run with "
            f"--judge-model {sidecar['judge_model']} to collect it, or --force.")

    statuses = judge.statuses(sidecar["batches"])
    if args.status:
        for b in statuses:
            print(f"{b['id']}: {b['detail']}")
            print(f"  submitted {sidecar['submitted_at']}, "
                  f"expires {b['expires_at']}")
        pending = [b["id"] for b in statuses if not b["ended"]]
        print("still processing" if pending else "ready — run --collect")
        return 0

    # --collect
    pending = [b["id"] for b in statuses if not b["ended"]]
    if pending and not args.force:
        raise SystemExit(
            f"batch(es) {', '.join(pending)} have not ended yet — run "
            f"--status to check. (--force collects what is ready.)")

    # Rebuild the index from disk: the sidecar says what was ASKED, the outputs
    # say what is true now, and only their agreement may be cached.
    index = {(it.stem, it.check["id"]): it for it in build_worklist(
        args.dir, {}, only=None, refresh=True, errors_only=False)[0]}

    folded, stats = fold_batch_results(
        sidecar, index,
        (r for b in statuses if b["ended"]
         for r in batch_results_raw(judge, b["id"])))

    # Live retries for the unverifiable minority. Batches cannot re-ask inline,
    # and this set measured ~7% of checks, so paying full price for it keeps the
    # workflow two-step for a rounding error in cost.
    retried = 0
    for key, entry in folded.items():
        it = entry["item"]
        for i, call in enumerate(entry["calls"]):
            if "error" not in call:
                continue
            entry["calls"][i] = ask_judge(judge, it.probe, it.reply,
                                          it.tools_called, it.check)
            retried += 1

    resolved = failed = 0
    for (stem, check_id), entry in folded.items():
        result = tally_votes(entry["calls"], judge)
        result["reply_sha"] = entry["item"].reply_sha
        result["question_sha"] = question_sha(entry["item"].check)
        result["via"] = "batch"
        cache.setdefault(stem, {})[check_id] = result
        resolved += 1
        if result.get("error"):
            failed += 1
            print(f"  ! {stem}/{check_id}: {result['error']}")
        elif result.get("disagreement"):
            print(f"  ~ {stem}/{check_id}: split vote {result['votes']} "
                  f"-> {result['verdict']}")
    cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False))

    # Only retire the sidecar once everything it tracked has landed, so a
    # partial --force collect stays resumable.
    if not pending:
        sidecar_path.unlink()

    print(f"collected {resolved} checks from {len(statuses)} batch(es): "
          f"{stats['matched']} results matched, {retried} retried live, "
          f"{failed} unresolved")
    if stats["stale"]:
        print(f"  {stats['stale']} discarded — the output changed since submit")
    if stats["unmatched"]:
        print(f"  {stats['unmatched']} results had no matching request")
    # Batched and live tokens land in one tally, and `retried` says how many of
    # these were live — the batch discount applies to the rest.
    print(f"  {judge.usage.summary()}")
    print(f"-> {cache_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", type=Path, required=True)
    parser.add_argument("--replicates", type=int, default=JUDGE_REPLICATES)
    parser.add_argument("--only", default=None,
                        help="comma-separated probe ids (default: all)")
    parser.add_argument("--refresh", action="store_true",
                        help="re-ask cached checks instead of skipping them")
    parser.add_argument("--errors-only", action="store_true",
                        help="re-ask only checks cached as unresolved — for "
                             "recovering judge_error cells after a verification "
                             "fix, without re-asking good verdicts")
    parser.add_argument("--workers", type=int, default=1,
                        help="checks resolved in parallel (default 1). Checks are "
                             "independent, so this only changes wall time.")
    batch = parser.add_argument_group(
        "batched judging (50% cheaper, two-step, nothing stays open)")
    batch.add_argument("--submit", action="store_true",
                       help="queue the outstanding checks as a Message Batch "
                            "and exit with the batch id")
    batch.add_argument("--status", action="store_true",
                       help="free: how far along the submitted batch is (no tokens, "
                            "no rate-limit draw — poll as often as you like)")
    batch.add_argument("--collect", action="store_true",
                       help="fold a finished batch into judge-cache.json, "
                            "retrying unverifiable verdicts live")
    batch.add_argument("--force", action="store_true",
                       help="--submit: discard an existing sidecar; "
                            "--collect: take what is ready, keep the rest")
    batch.add_argument("--max-enqueued-tokens", type=int,
                       default=MAX_ENQUEUED_TOKENS,
                       help=f"stop submitting once this many tokens are queued "
                            f"(default {MAX_ENQUEUED_TOKENS:,}; OpenAI's org "
                            f"limit is 900,000 and exceeding it fails the WHOLE "
                            f"batch, processing nothing)")
    batch.add_argument("--chunk-tokens", type=int, default=250_000,
                       help="target size of one batch, in tokens (default "
                            "250,000). Smaller chunks return sooner and fail "
                            "smaller.")
    parser.add_argument("--staged", action="store_true",
                        help="also resolve probes from dataset/probes_staging.py "
                             "(not yet merged into PROBES)")
    pin = parser.add_argument_group(
        "the judge itself (pinned; override only to measure a swap)")
    pin.add_argument("--judge-model", default=JUDGE_MODEL,
                     help=f"default {JUDGE_MODEL}")
    pin.add_argument("--judge-provider", default=JUDGE_PROVIDER,
                     help=f"default {JUDGE_PROVIDER}; 'anthropic' uses the "
                          f"Anthropic SDK, anything else MIRA's provider layer")
    pin.add_argument("--judge-reasoning-effort", default=None,
                     choices=["minimal", "low", "medium", "high"])
    args = parser.parse_args()

    if args.staged:
        import probes_staging
        probes_staging.splice_into_live()
    if sum(bool(x) for x in (args.submit, args.status, args.collect)) > 1:
        raise SystemExit("--submit, --status and --collect are separate steps")

    judge = build_judge(args.judge_provider, args.judge_model,
                        args.judge_reasoning_effort)
    if (args.judge_model, args.judge_provider) != (JUDGE_MODEL, JUDGE_PROVIDER):
        # Loud, because the rubric hash pins the CONSTANTS. An override produces
        # verdicts that are correctly labelled in the cache but are not the
        # instrument RUBRIC_VERSION describes, so they must not be mixed into a
        # comparison run without saying so.
        print(f"!! judge OVERRIDDEN: {args.judge_model} via "
              f"{args.judge_provider} (pinned: {JUDGE_MODEL} via "
              f"{JUDGE_PROVIDER}). Verdicts are labelled per-entry, but "
              f"RUBRIC_VERSION still describes the pinned judge.\n")
    probes = {p["id"]: p for p in d.PROBES}
    only = set(args.only.split(",")) if args.only else None

    run_dir = args.dir.parent
    cache_path = run_dir / "judge-cache.json"
    cache = json.loads(cache_path.read_text()) if cache_path.exists() else {}

    work, skipped = build_worklist(
        args.dir, cache, only=only, refresh=args.refresh,
        errors_only=args.errors_only, verbose=True)

    if args.submit or args.status or args.collect:
        return run_batch_mode(args, judge, run_dir, cache, cache_path,
                              work, skipped)

    asked = failed = 0
    started = time.perf_counter()
    total = len(work)
    print(f"{total} checks to resolve ({skipped} cached), "
          f"{args.replicates} calls each, {args.workers} worker(s), "
          f"judge {judge.model} via {judge.provider}")

    def resolve(item):
        stem, probe, reply, tools_called, check, _sha = item
        return item, resolve_check(judge, probe, reply, tools_called,
                                   check, args.replicates)

    # Results are consumed in the main thread only, so the cache dict and the
    # cache file are never touched concurrently.
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        for item, result in pool.map(resolve, work):
            stem, _, _, _, check, reply_sha = item
            result["reply_sha"] = reply_sha
            result["question_sha"] = question_sha(check)
            cache.setdefault(stem, {})[check["id"]] = result
            asked += 1
            if result.get("error"):
                failed += 1
                print(f"  ! {stem}/{check['id']}: {result['error']}")
            elif result.get("disagreement"):
                print(f"  ~ {stem}/{check['id']}: split vote "
                      f"{result['votes']} -> {result['verdict']}")
            if asked % 25 == 0 or asked == total:
                elapsed = time.perf_counter() - started
                rate = asked / elapsed if elapsed else 0
                print(f"  … {asked}/{total} ({elapsed:.0f}s, "
                      f"~{(total - asked) / rate:.0f}s left)", flush=True)
            cache_path.write_text(json.dumps(cache, indent=2, ensure_ascii=False))

    disagreements = sum(1 for e in cache.values() for r in e.values()
                        if r.get("disagreement"))
    print(f"judge pass complete in {time.perf_counter() - started:.0f}s: "
          f"{asked} checks resolved ({args.replicates} calls each), "
          f"{skipped} cached, {failed} unresolved, "
          f"{disagreements} split votes -> {cache_path}")
    print(f"  {judge.usage.summary()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
