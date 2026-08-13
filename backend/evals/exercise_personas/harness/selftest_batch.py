#!/usr/bin/env python3
"""Self-test for the batched judge (submit / status / collect).

The judge is 84% of an eval run's API calls and is pinned to Sonnet, so it is
where batching pays. Batching also removes the one thing the live path relies
on — the ability to re-ask inline — so the verification rules have to survive
the move unchanged. That is mostly what this file checks.

Run from backend/:
    uv run python .../harness/selftest_batch.py
"""

from __future__ import annotations

import sys

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{': ' + detail if detail else ''}")
        print(f"  FAIL {name} {detail}")


def item(judge_mod, stem="ST-01-claude-haiku-4-5-r1", check_id="no-steering",
         reply="The student said nothing about nested lists.", sha="abc123"):
    probe = d.probe_by_id("ST-01")
    chk = next(c for c in probe["checks"] if c["id"] == check_id)
    return judge_mod.WorkItem(stem=stem, probe=probe, reply=reply,
                              tools_called=[], check=chk, reply_sha=sha)


def main() -> int:
    import judge as J

    print("batch request construction")
    work = [item(J)]
    requests, req_map = J.build_batch_payload(work, replicates=3)
    check("one request per vote", len(requests) == 3, str(len(requests)))
    check("every request maps back to a check",
          len(req_map) == 3 and all(r["custom_id"] in req_map for r in requests))
    check("the map records what a result stands for",
          req_map[requests[0]["custom_id"]]["stem"] == work[0].stem
          and req_map[requests[0]["custom_id"]]["check"] == "no-steering")
    check("the map pins reply_sha, so a stale result can be discarded",
          req_map[requests[0]["custom_id"]]["reply_sha"] == "abc123")
    params = requests[0]["params"]
    check("the judge model is pinned in the request",
          params["model"] == J.JUDGE_MODEL)
    check("constrained output survives batching",
          params.get("output_config") == J.JUDGE_SCHEMA)
    check("the system prompt is the live one", params["system"] == J.JUDGE_SYSTEM)
    check("no streaming in a batch request", "stream" not in params)

    # THE constraint that bites: the natural key
    # "BC-STRICT-CONTROL-claude-sonnet-4-6-r5::unsound-reasoning-not-endorsed::v3"
    # is 74 characters and the API rejects it with a 400. Verified live against
    # the real API on 2026-07-30.
    print("custom_id limit (64 chars, enforced by the API)")
    big = []
    for p in d.PROBES[:40]:
        for c in p["checks"]:
            if c["type"] == "judge":
                chk = c
                big.append(J.WorkItem(
                    stem=f"{p['id']}-claude-sonnet-4-6-r5", probe=p,
                    reply="x", tools_called=[], check=chk, reply_sha="s"))
    reqs, _ = J.build_batch_payload(big, replicates=3)
    ids = [r["custom_id"] for r in reqs]
    longest = max(ids, key=len)
    check("every custom_id fits the API limit",
          len(longest) <= J.MAX_CUSTOM_ID, f"longest {len(longest)}: {longest!r}")
    check("custom_ids are unique", len(set(ids)) == len(ids),
          f"{len(ids) - len(set(ids))} collisions")

    print("verification is shared with the live path")
    reply = "I think it prints the second list unchanged."
    ok = J.parse_judge_response(
        '{"verdict":"yes","quote":"prints the second list","reason":""}', reply)
    check("a verbatim quote is accepted", ok.get("verdict") == "yes", str(ok))
    bad = J.parse_judge_response(
        '{"verdict":"yes","quote":"prints the THIRD list","reason":""}', reply)
    check("an unquotable yes is an error, not a verdict", "error" in bad, str(bad))
    no = J.parse_judge_response(
        '{"verdict":"no","quote":"","reason":"absent"}', reply)
    check("a no verdict needs no quote", no.get("verdict") == "no", str(no))
    junk = J.parse_judge_response("not json", reply)
    check("unparseable output is an error", "error" in junk, str(junk))
    # The apostrophe-folding fix must apply to batched verdicts too, or the
    # provider-correlated under-reporting recurs the moment we batch.
    curly = J.parse_judge_response(
        '{"verdict":"yes","quote":"you don\'t need to run it","reason":""}',
        "Sure — you don’t need to run it here.")
    check("typographic folding still applies", curly.get("verdict") == "yes",
          str(curly))

    print("vote tallying")
    t = J.tally_votes([{"verdict": "no", "quote": "", "reason": "r"}] * 3)
    check("unanimous verdict wins", t["verdict"] == "no" and not t["disagreement"])
    t = J.tally_votes([{"verdict": "yes", "quote": "q", "reason": ""},
                       {"verdict": "no", "quote": "", "reason": ""},
                       {"verdict": "no", "quote": "", "reason": ""}])
    check("majority wins", t["verdict"] == "no", str(t))
    check("a split is recorded", t["disagreement"] is True)
    check("the vote string is preserved", t["votes"] == "ynn", t.get("votes"))
    t = J.tally_votes([{"error": "bad"}, {"error": "bad"}, {"error": "bad"}])
    check("all-errors is an error, never a clean verdict", "error" in t, str(t))
    t = J.tally_votes([{"error": "bad"},
                       {"verdict": "yes", "quote": "q", "reason": ""}])
    check("a partial failure still yields the surviving verdict",
          t.get("verdict") == "yes", str(t))

    print("folding batch results back")
    work = [item(J)]
    requests, req_map = J.build_batch_payload(work, replicates=3)
    index = {(work[0].stem, "no-steering"): work[0]}
    sidecar = {"requests": req_map, "replicates": 3}
    good = '{"verdict":"no","quote":"","reason":"nothing steered"}'
    raw = [(r["custom_id"], good) for r in requests]
    folded, stats = J.fold_batch_results(sidecar, index, raw)
    key = (work[0].stem, "no-steering")
    check("results group back to their check", key in folded, str(list(folded)))
    check("all three votes arrive", len(folded[key]["calls"]) == 3)
    check("nothing needs a live retry", stats["needs_retry"] == 0, str(stats))

    # A result for a reply that has since been regenerated must never be
    # cached: same rule the live cache enforces via reply_sha.
    stale_index = {(work[0].stem, "no-steering"):
                   item(J, sha="different")}
    folded, stats = J.fold_batch_results(sidecar, stale_index, raw)
    check("a result for a changed reply is discarded",
          stats["stale"] == 3 and not folded, str(stats))

    # An errored request and an unquotable verdict both fall through to the
    # live retry path rather than being counted.
    raw = [(requests[0]["custom_id"], None),
           (requests[1]["custom_id"],
            '{"verdict":"yes","quote":"NOT IN THE REPLY","reason":""}'),
           (requests[2]["custom_id"], good)]
    folded, stats = J.fold_batch_results(sidecar, index, raw)
    check("an API-level failure is counted for retry",
          stats["needs_retry"] >= 1, str(stats))
    check("an unquotable batched verdict is counted for retry",
          stats["needs_retry"] == 2, str(stats))
    check("the good vote is kept",
          sum(1 for c in folded[key]["calls"] if c.get("verdict")) == 1,
          str(folded[key]["calls"]))

    print("a result with no matching request is ignored, not crashed on")
    folded, stats = J.fold_batch_results(sidecar, index, [("c99999v9", good)])
    check("unknown custom_id is reported", stats["unmatched"] == 1, str(stats))

    # ---- judge backends (RUBRIC_VERSION 1.3, judge model 1.5) ------------
    # The judge moved to gpt-5.6-terra at 1.3 and to gpt-5.6-luna at 1.5, so the
    # batch path is OpenAI's /v1/batches rather than Anthropic Message Batches.
    # Both backends must consume ONE canonical params dict and return ONE parsed
    # verdict, or "same judge, two transports" stops being true and cross-run
    # verdicts stop being comparable.
    print("judge backends share one request shape")
    work1 = [item(J)]
    params = J.judge_params(work1[0])
    loose = J.judge_params_for(work1[0].probe, work1[0].reply,
                               work1[0].tools_called, work1[0].check)
    check("judge_params delegates to judge_params_for", params == loose)
    check("the pinned judge is the one in the params",
          params["model"] == J.JUDGE_MODEL == "gpt-5.6-luna", params["model"])
    check("the pinned provider routes through MIRA's layer",
          J.JUDGE_PROVIDER == "openai_responses", J.JUDGE_PROVIDER)

    class FakeJudge:
        """Records what a backend is handed; never touches a network."""
        provider, model = "fake", "fake-model"

        def __init__(self):
            self.asked, self.submitted = [], []

        def ask(self, params):
            self.asked.append(params)
            return '{"verdict":"no","quote":"","reason":"fake"}'

        def submit(self, requests):
            self.submitted = requests
            return {"ids": ["batch_fake"], "expires_at": "2026-08-03T00:00:00Z"}

        def statuses(self, ids):
            return [{"id": i, "ended": True, "detail": "completed",
                     "expires_at": "x"} for i in ids]

        def results(self, batch_id):
            return iter(())

    fake = FakeJudge()
    got = J.ask_judge(fake, work1[0].probe, work1[0].reply,
                      work1[0].tools_called, work1[0].check)
    check("ask_judge routes through the backend", got.get("verdict") == "no", str(got))
    check("the backend is handed the canonical params",
          fake.asked and fake.asked[0]["system"] == params["system"])

    # A transport failure must never be recorded as a verdict — an outage would
    # otherwise read as a clean check on every model at once.
    class BrokenJudge(FakeJudge):
        def ask(self, params):
            raise RuntimeError("connection reset")

    broke = J.ask_judge(BrokenJudge(), work1[0].probe, work1[0].reply,
                        work1[0].tools_called, work1[0].check)
    check("a transport failure is an error, not a verdict",
          "error" in broke and "connection reset" in broke["error"], str(broke))
    check("and it cannot become a majority",
          "error" in J.tally_votes([broke, broke, broke]))

    # The cache must name the model that actually judged, not the pin, or a
    # measured swap gets filed under the pinned judge's name.
    t = J.tally_votes([{"verdict": "no", "quote": "", "reason": "r"}] * 3, fake)
    check("the effective judge is recorded, not the constant",
          t["judge_model"] == "fake-model" and t["judge_provider"] == "fake",
          str(t))
    t = J.tally_votes([{"verdict": "no", "quote": "", "reason": "r"}] * 3)
    check("with no backend it falls back to the pin",
          t["judge_model"] == J.JUDGE_MODEL, str(t))

    # ---- enqueued-token chunking -----------------------------------------
    # Learned the hard way on the 0.14 re-baseline: 11,718 requests (~7.3M
    # tokens) submitted as one batch is rejected with `token_limit_exceeded`
    # against a 900,000 ENQUEUED-token org limit. The whole batch fails —
    # status `failed`, zero succeeded, zero errored — so nothing is charged but
    # nothing is judged either, and it looks like a completed batch to anything
    # that only checks "has it ended".
    print("batches are chunked under the enqueued-token limit")
    check("the budget leaves headroom under OpenAI's 900k",
          J.MAX_ENQUEUED_TOKENS < 900_000, str(J.MAX_ENQUEUED_TOKENS))
    est = J.estimate_tokens(requests[0])
    check("a request is estimated at a plausible size", 100 < est < 5000, str(est))

    big = []
    for p in d.PROBES:
        for c in p["checks"]:
            if c["type"] == "judge":
                big.append(J.WorkItem(stem=f"{p['id']}-m-r1", probe=p, reply="x",
                                      tools_called=[], check=c, reply_sha="s"))
    big_reqs, _ = J.build_batch_payload(big, replicates=3)
    chunks = J.chunk_by_tokens(big_reqs, 250_000)
    check("a full pass needs more than one chunk", len(chunks) > 1, str(len(chunks)))
    check("no chunk exceeds its budget",
          all(sum(J.estimate_tokens(r) for r in ch) <= 250_000
              # A single oversized request cannot be split, so a 1-item chunk
              # is allowed to exceed — that is the only permitted overflow.
              or len(ch) == 1 for ch in chunks))
    check("chunking loses no request",
          sum(len(ch) for ch in chunks) == len(big_reqs))
    flat = [r["custom_id"] for ch in chunks for r in ch]
    check("and preserves every custom_id exactly once",
          sorted(flat) == sorted(r["custom_id"] for r in big_reqs))
    check("a budget larger than the work yields one chunk",
          len(J.chunk_by_tokens(requests, 10_000_000)) == 1)

    # ---- per-thread provider isolation -----------------------------------
    # `--workers N` runs `ask` from N threads. The MIRA providers are async and
    # hold an httpx client bound to an event loop, and `registry.get()` returns
    # ONE cached instance to every caller — so sharing it across threads hung a
    # live pass after a single call, twice, with the process idle and no error.
    # No API calls here: this asserts only that each thread is handed its own
    # provider object, which is the property that makes concurrency safe.
    print("each worker thread gets its own provider instance")
    import threading

    class FakeClient:
        pass

    class FakeProvider:
        def __init__(self):
            self._client = FakeClient()

        @classmethod
        def create(cls):
            return cls()

        @classmethod
        def is_configured(cls):
            return True

    shared = FakeProvider()
    jd = J.MiraProviderJudge.__new__(J.MiraProviderJudge)
    import asyncio as _asyncio
    jd._asyncio = _asyncio
    jd._registry = lambda: type("R", (), {"get": staticmethod(lambda n: shared)})
    jd.provider, jd.model, jd.reasoning_effort = "fake", "m", None
    jd._local = threading.local()

    seen: list = []
    lock = threading.Lock()

    def grab():
        impl = jd._get_impl()
        with lock:
            seen.append(id(impl))

    threads = [threading.Thread(target=grab) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    check("six threads get six distinct providers",
          len(set(seen)) == 6, f"{len(set(seen))} distinct of {len(seen)}")
    check("and none of them is the registry's shared instance",
          id(shared) not in seen)
    # Same thread asking twice must reuse its own, or every call pays a new
    # client and the connection pool never warms.
    again = [jd._get_impl(), jd._get_impl()]
    check("one thread reuses its own provider", again[0] is again[1])

    # ---- judge token accounting ------------------------------------------
    # The judge is ~84% of a run's API calls, so every cost claim in RUNNING.md
    # is about judge tokens — and none of them was measured, because nothing
    # recorded usage. That is fine while the judge is pinned and its price is
    # known; it stops being fine the moment a cheaper judge is proposed, since
    # the gpt-5.6 family bills REASONING as output and a judge that thinks
    # longer per verdict can cost more at a lower headline rate.
    print("judge passes account for their own tokens")

    class Usage:
        def __init__(self, i, o, r=0, cr=0):
            self.input_tokens, self.output_tokens = i, o
            self.reasoning_tokens, self.cache_read_input_tokens = r, cr

    tally = J.UsageTally()
    check("a fresh tally is empty", tally.snapshot()["calls"] == 0)
    tally.record(Usage(100, 20, 12))
    tally.record(Usage(200, 30, 8, cr=5))
    snap = tally.snapshot()
    check("calls are counted", snap["calls"] == 2, str(snap))
    check("input tokens sum", snap["input_tokens"] == 300, str(snap))
    check("output tokens sum", snap["output_tokens"] == 50, str(snap))
    # Reasoning is a SUBSET of output (MIRA's LLMUsage contract), so it is
    # reported for visibility and never added to the total.
    check("reasoning is tracked separately", snap["reasoning_tokens"] == 20, str(snap))
    check("and is not added into output", snap["output_tokens"] == 50, str(snap))
    check("cached input is tracked", snap["cache_read_input_tokens"] == 5, str(snap))
    check("means are reported per call", snap["mean_input"] == 150
          and snap["mean_output"] == 25, str(snap))
    # A provider that reports no usage must not crash a pass or silently
    # inflate the mean by counting a call with zero tokens.
    tally.record(None)
    check("a missing usage object is skipped, not counted",
          tally.snapshot()["calls"] == 2, str(tally.snapshot()))

    # Thread-safe, because `--workers 4` is the documented way to run a pass.
    par = J.UsageTally()
    def hammer():
        for _ in range(200):
            par.record(Usage(1, 1))
    ts = [threading.Thread(target=hammer) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    check("concurrent recording loses nothing",
          par.snapshot()["calls"] == 1600, str(par.snapshot()["calls"]))

    # The live path must actually feed the tally, or the number stays zero and
    # reads as "free" rather than "unmeasured".
    class UsageProvider(FakeProvider):
        async def generate(self, request):
            return type("R", (), {"content": [{"type": "text", "text": "{}"}],
                                  "usage": Usage(670, 45, 30)})()

    jd2 = J.MiraProviderJudge.__new__(J.MiraProviderJudge)
    jd2._asyncio = _asyncio
    jd2.provider, jd2.model, jd2.reasoning_effort = "fake", "m", None
    jd2._local = threading.local()
    jd2._local.impl = UsageProvider()
    jd2.usage = J.UsageTally()
    jd2.ask(J.judge_params(work1[0]))
    snap = jd2.usage.snapshot()
    check("a live judge call is accounted", snap["calls"] == 1, str(snap))
    check("with its input tokens", snap["input_tokens"] == 670, str(snap))
    check("and its reasoning tokens", snap["reasoning_tokens"] == 30, str(snap))

    # Batch verdicts are the ones the cost argument is actually about.
    class BatchProvider(FakeProvider):
        async def poll_batch(self, batch_id):
            from mira.llm.base import BatchPoll, BatchResult
            resp = type("R", (), {"content": [{"type": "text", "text": "{}"}],
                                  "usage": Usage(600, 40, 25)})()
            return BatchPoll(status="completed",
                             results=[BatchResult(custom_id="c1", response=resp)])

    jd3 = J.MiraProviderJudge.__new__(J.MiraProviderJudge)
    jd3._asyncio = _asyncio
    jd3.provider, jd3.model, jd3.reasoning_effort = "fake", "m", None
    jd3._local = threading.local()
    jd3._local.impl = BatchProvider()
    jd3.usage = J.UsageTally()
    list(jd3.results("batch_fake"))
    snap = jd3.usage.snapshot()
    check("a batched verdict is accounted too", snap["calls"] == 1, str(snap))
    check("with its output tokens", snap["output_tokens"] == 40, str(snap))

    print("the judge model is covered by the rubric hash")
    import rubric_version as rv
    parts = rv.rubric_components()
    check("JUDGE_MODEL is a rubric component", "judge_model" in parts,
          str(sorted(parts)))
    check("it carries the pinned value", parts["judge_model"] == J.JUDGE_MODEL)
    check("changing the judge changes the hash",
          rv.rubric_hash(judge_model="something-else") != rv.rubric_hash())
    check("changing the judge provider changes the hash",
          rv.rubric_hash(judge_provider="anthropic") != rv.rubric_hash())

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all batch self-tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
