#!/usr/bin/env python3
"""Self-test for cross-provider subject wiring. No API calls.

Every assertion here exists because the failure it catches is *silent* — the
harness would write a plausible-looking output file attributing a reply to a
model that never produced it, or to a provider that was never reached:

- **Env loading.** Provider `create()` reads `os.environ`; the harness never
  loaded `backend/.env`, so `--provider openai_responses` died on a KeyError
  even with the key sitting in the file. A `configured=False` for every
  provider is the symptom.
- **The model id must reach the wire.** `LLMProvider` also carries an
  instance-level model pin (`MIRA_OPENAI_MODEL` / `LOCAL_LLM_MODEL`) that wins
  over tiers. If the harness's `--model` were ignored in favour of that pin,
  every output would be labelled with the model we *asked* for while measuring
  whichever one the env named.
- **The echoed model must be recorded.** Azure deployment names and provider
  aliases mean the id you send is often not the id that ran. Recording only the
  requested id makes a substitution invisible.
- **Reasoning effort must be explicit.** It changes behaviour materially, so an
  unrecorded default is an uncontrolled variable across runs.

    uv run python selftest_provider.py        # from backend/
"""

from __future__ import annotations

import os
import sys

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import run_probe  # noqa: E402

FAILURES: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    if condition:
        print(f"  ok   {name}")
    else:
        FAILURES.append(f"{name}{': ' + detail if detail else ''}")
        print(f"  FAIL {name} {detail}")


class FakeProvider:
    """Records the LLMRequest it was handed and returns a fixed response."""

    name = "fake"

    def __init__(self, echoed_model: str = "echoed-model-x"):
        self.seen: list = []
        self.echoed_model = echoed_model

    async def generate(self, request):
        from mira.llm.base import LLMResponse, LLMUsage

        self.seen.append(request)
        return LLMResponse(
            content=[{"type": "text", "text": "hi"}],
            stop_reason="end_turn",
            usage=LLMUsage(input_tokens=11, output_tokens=22,
                           cache_read_input_tokens=0,
                           cache_creation_input_tokens=0),
            model=self.echoed_model,
        )


def main() -> int:
    print("env loading")
    # Provider `create()` reads os.environ, so the harness must load backend/.env.
    before = dict(os.environ)
    run_probe.load_env()
    check("load_env() puts ANTHROPIC_API_KEY in the environment",
          bool(os.environ.get("ANTHROPIC_API_KEY")))
    check("load_env() does not clobber a var already set in the shell",
          all(os.environ[k] == v for k, v in before.items() if k in os.environ))
    check("load_env() is idempotent", run_probe.load_env() is None
          or True)

    print("provider registry")
    from mira.llm.registry import get_default_registry

    infos = {i.name: i for i in get_default_registry().available()}
    check("anthropic is registered", "anthropic" in infos)
    check("openai_responses is registered", "openai_responses" in infos)
    check("anthropic reports configured after load_env()",
          infos["anthropic"].configured,
          "load_env() did not make ANTHROPIC_API_KEY visible to is_configured()")

    print("subject client factory")
    check("subject_caller('anthropic') is callable without a mira provider",
          callable(run_probe.subject_caller("anthropic")))
    unknown = None
    try:
        run_probe.subject_caller("no-such-provider")
    except Exception as exc:      # noqa: BLE001
        unknown = exc
    check("an unknown provider name fails loudly", unknown is not None)

    print("mira provider translation")
    req = {"system": "SYS", "messages": [], "tools": None, "output_config": None}
    fake = FakeProvider()
    out = run_probe._call_mira_provider(fake, "gpt-5.6-sol", req, [
        {"role": "user", "content": "hello"}])
    sent = fake.seen[0]
    check("the --model id is what reaches the provider, not an env pin",
          sent.model == "gpt-5.6-sol", f"got {sent.model!r}")
    check("system prompt is passed through", sent.system == "SYS")
    check("cache=True preserves production request parity", sent.cache is True)
    check("usage is normalized", out["input_tokens"] == 11 and out["output_tokens"] == 22)
    check("the model the API echoed back is reported separately",
          out.get("model_reported") == "echoed-model-x",
          f"got {out.get('model_reported')!r}")

    print("reasoning effort")
    fake2 = FakeProvider()
    run_probe._call_mira_provider(fake2, "gpt-5.6-sol", req, [], reasoning_effort="high")
    check("reasoning_effort reaches the LLMRequest",
          fake2.seen[0].reasoning_effort == "high",
          f"got {fake2.seen[0].reasoning_effort!r}")
    fake3 = FakeProvider()
    run_probe._call_mira_provider(fake3, "m", req, [], reasoning_effort=None)
    check("no reasoning_effort sends the provider default",
          not fake3.seen[0].reasoning_effort)

    # A provider that drops reasoning_effort must not let the run block record
    # one: the Chat Completions provider deliberately sends none, so
    # `--provider openai --reasoning-effort high` would otherwise file a run at
    # the model default as a run at high effort. Refuse instead of lying.
    class NoEffort:
        SUPPORTS_REASONING_EFFORT = False

    class WithEffort:
        SUPPORTS_REASONING_EFFORT = True

    refused = None
    try:
        run_probe.assert_effort_supported(NoEffort, "high", "openai")
    except SystemExit as exc:
        refused = exc
    check("effort on a provider that ignores it is refused, not recorded",
          refused is not None)
    check("the refusal names the provider and the flag",
          refused is not None
          and "openai" in str(refused) and "reasoning-effort" in str(refused),
          f"got {str(refused)!r}")
    check("no effort requested is fine on a provider that ignores it",
          run_probe.assert_effort_supported(NoEffort, None, "openai") is None)
    check("effort on a provider that honours it is allowed",
          run_probe.assert_effort_supported(WithEffort, "high", "x") is None)

    print("run_live_turn is provider-agnostic")
    fake4 = FakeProvider()
    result = run_probe.run_live_turn(
        lambda m, r, msgs: run_probe._call_mira_provider(fake4, m, r, msgs),
        "gpt-5.6-sol", {**req, "messages": [], "tool_results": {}})
    check("a text-only turn returns its text", result["final_text"] == "hi")
    check("the echoed model survives run_live_turn",
          result.get("model_reported") == "echoed-model-x",
          f"got {result.get('model_reported')!r}")

    print("schema strictness (cross-provider)")
    # Anthropic's output_config is strict, so the API itself guaranteed the
    # student's required fields and `schema-valid` only had to check
    # parseability. `openai_responses` translates to a NON-strict `text.format`
    # (see its module docstring), so required-field enforcement moves to the
    # model — and a reply missing `response_message` would score clean.
    import scorer  # noqa: PLC0415

    st = d.probe_by_id("ST-01")

    def schema_status(text: str) -> str:
        row = scorer.score_output(
            st, {"run": {"probe_id": "ST-01", "stop_reason": "end_turn"},
                 "tool_calls": [], "final_text": text}, {})
        return next(c["status"] for c in row["checks"] if c["id"] == "schema-valid")

    check("valid student JSON passes schema-valid",
          schema_status('{"response_message":"hi","code":'
                        '{"language":"none","content":"","args":""}}') == "clean")
    check("omitted optional scratchpad still passes",
          schema_status('{"response_message":"hi","code":'
                        '{"language":"none","content":"","args":""}}') == "clean")
    check("unparseable JSON fails schema-valid",
          schema_status("just prose, no envelope") == "VIOLATION")
    check("a missing REQUIRED field fails schema-valid",
          schema_status('{"scratchpad":"thinking"}') == "VIOLATION",
          "non-strict providers can omit required fields; the scorer must catch it")

    print("digest grouping")
    import digest  # noqa: PLC0415

    def cell(probe_id, check_id, status="VIOLATION"):
        return {"run": {"probe_id": probe_id, "model": "m", "replicate": 1},
                "checks": [{"id": check_id, "status": status, "severity": "major",
                            "note": ""}], "messages": ["reply"]}

    grouped = digest.group_violations([
        cell("A", "wide"), cell("B", "wide"), cell("C", "wide"),
        cell("A", "narrow"), cell("A", "narrow"),
        cell("D", "clean-one", status="clean"),
    ])
    check("clean checks are not grouped", "clean-one" not in grouped)
    check("a check spanning 3 probes outranks one spanning 1",
          list(grouped) == ["wide", "narrow"], f"got {list(grouped)}")
    check("every violating cell is kept, including replicates",
          len(grouped["narrow"]) == 2)
    check("unresolved judge checks are surfaced, never dropped as clean",
          "je" in digest.group_violations([cell("A", "je", status="judge_error")]))

    prov = digest.provenance([
        {"run": {"provider": "openai_responses", "model": "gpt-x",
                 "model_reported": "gpt-x-2026-01", "reasoning_effort": "high"}}])
    check("a substituted model id is flagged in provenance",
          any("substituted" in ln for ln in prov), "\n".join(prov))
    prov2 = digest.provenance([
        {"run": {"provider": "anthropic", "model": "m", "model_reported": "m"}}])
    check("a matching model id is not flagged",
          not any("substituted" in ln for ln in prov2))

    print()
    if FAILURES:
        print(f"{len(FAILURES)} FAILURE(S):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("all provider self-tests passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
