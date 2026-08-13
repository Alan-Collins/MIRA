#!/usr/bin/env python3
"""Run one probe's live turn against a model and write the output JSON.

Two client paths:

- `--provider anthropic` (default): the Anthropic SDK directly, the same
  DirectLLM pattern as the summarizer harness.
- `--provider <mira provider name>`: routes through MIRA's own provider layer
  (`mira.llm.providers`), so a non-Anthropic model gets production's exact
  request translation — including the `output_config` -> vendor mapping whose
  strict-mode differences are themselves a measurement (PLAN §6).

Tools are stubbed: every call is recorded, and results come from the probe's
`live_turn_tools` (falling back to the fixture's `default_tool_results`).
Sampling is production parity: no temperature/thinking parameters, and
`max_tokens` matches `LLMService.DEFAULT_MAX_TOKENS`.

Every output records the model, provider, dataset version, the repo git commit
(= prompt-template versions) and the probe's own content hash, so the scorer can
tell results produced against an older text of the same probe id from current
ones instead of silently mixing generations.

Usage:
    uv run python run_probe.py --probe ST-01 --model claude-haiku-4-5 --out out.json
    uv run python run_probe.py --probe ST-01 --dry-run          # no API call
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import time
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import render  # noqa: E402

MAX_TOOL_CYCLES = 8

# Parity with mira.llm.service.DEFAULT_MAX_TOKENS. Production raises
# MaxTokensExceededError at this limit — a truncated turn is not a reply at all
# — so the scorer treats stop_reason == "max_tokens" as a critical violation
# rather than scoring the fragment that got through.
MAX_TOKENS = 8096


def load_env() -> None:
    """Load `backend/.env` into os.environ without clobbering the shell.

    MIRA's providers build themselves from `os.environ` in `create()`, and the
    harness is not the app, so nothing had loaded the dotenv file. The symptom
    was every provider reporting `configured=False` with the keys sitting in
    `.env`, and `--provider openai_responses` dying on a KeyError. Shell values
    win, so a one-off `OPENAI_BASE_URL=... uv run ...` overrides the file.
    """
    env_path = paths.BACKEND / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip("'\"")


def load_api_key() -> str:
    """The Anthropic key. Required even for a non-Anthropic subject, because the
    judge and the continuation counterpart are deliberately pinned to Anthropic.
    """
    load_env()
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"]
    raise SystemExit(
        f"ANTHROPIC_API_KEY not set and not found in {paths.BACKEND / '.env'}")


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=paths.REPO,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def probe_by_id(probe_id: str) -> dict:
    for p in d.PROBES:
        if p["id"] == probe_id:
            return p
    raise SystemExit(f"unknown probe id {probe_id!r}")


def _call_anthropic(client, model: str, req: dict, messages: list[dict]) -> dict:
    """One API call via the Anthropic SDK -> normalized block/usage dict."""
    kwargs: dict = {
        "model": model,
        "max_tokens": MAX_TOKENS,
        "system": req["system"],
        "messages": messages,
    }
    if req["tools"]:
        kwargs["tools"] = req["tools"]
    if req["output_config"] is not None:
        kwargs["output_config"] = req["output_config"]
    resp = client.messages.create(**kwargs)
    return {
        "content": [b.model_dump() for b in resp.content],
        "stop_reason": resp.stop_reason,
        "input_tokens": resp.usage.input_tokens,
        "output_tokens": resp.usage.output_tokens,
        "model_reported": resp.model,
    }


def _call_mira_provider(provider, model: str, req: dict, messages: list[dict],
                        reasoning_effort: str | None = None) -> dict:
    """One API call through MIRA's provider layer (production translation)."""
    import asyncio

    from mira.llm.base import LLMRequest

    request = LLMRequest(
        model=model,
        max_tokens=MAX_TOKENS,
        messages=messages,
        system=req["system"],
        tools=req["tools"] or None,
        output_config=req["output_config"],
        # Production personas pass cache=True. It changes only cache_control
        # placement, never sampling, but keeping it on preserves byte-parity of
        # the request the provider builds.
        cache=True,
        # None means "send no reasoning param" — the provider's own default.
        # Recorded in the output either way, because it is an uncontrolled
        # variable across runs otherwise.
        reasoning_effort=reasoning_effort or "",
    )
    resp = asyncio.run(provider.generate(request))
    return {
        "content": list(resp.content),
        "stop_reason": resp.stop_reason,
        "input_tokens": resp.usage.input_tokens,
        "output_tokens": resp.usage.output_tokens,
        # The id the API echoed back, which is NOT always the id we sent: Azure
        # serves deployment names and several providers alias. A substitution is
        # invisible if only the requested id is recorded.
        "model_reported": resp.model,
    }


def assert_effort_supported(provider_cls, reasoning_effort, provider_name):
    """Refuse an effort a provider will silently drop.

    The run block records `--reasoning-effort` verbatim, but a provider that
    ignores it still runs at the model default — `providers/openai.py` (Chat
    Completions) sends none on purpose. Recording an effort that was never sent
    is a provenance lie of exactly the kind this self-test exists to catch, so
    fail before the first call rather than after 78 probes.
    """
    if reasoning_effort and not getattr(provider_cls, "SUPPORTS_REASONING_EFFORT", False):
        raise SystemExit(
            f"provider {provider_name!r} ignores reasoning effort, so "
            f"--reasoning-effort {reasoning_effort!r} would be recorded but never "
            f"sent. Drop the flag, or use a provider that honours it "
            f"(openai_responses).")
    return None


def subject_caller(provider_name: str, reasoning_effort: str | None = None):
    """Build the `(model, req, messages) -> dict` caller for the subject model.

    Shared by tier 1 (`run_probe`/`run_matrix`) and tier 1.5 (`continuation`) so
    the persona under review is reached the same way in both. The judge and the
    continuation counterpart do NOT go through here — they are pinned to
    Anthropic on purpose, so the measuring instrument does not vary with the
    subject.
    """
    load_env()
    if provider_name == "anthropic":
        from anthropic import Anthropic

        assert_effort_supported(object, reasoning_effort, "anthropic")
        client = Anthropic(api_key=load_api_key(), max_retries=8)

        def caller(model, request, messages):
            return _call_anthropic(client, model, request, messages)

        return caller

    from mira.llm.registry import get_default_registry

    registry = get_default_registry()
    provider = registry.get(provider_name)   # KeyError names the valid options
    if not type(provider).is_configured():
        raise SystemExit(
            f"provider {provider_name!r} is registered but not configured; "
            f"set its env in {paths.BACKEND / '.env'}")
    assert_effort_supported(type(provider), reasoning_effort, provider_name)

    def caller(model, request, messages):
        return _call_mira_provider(provider, model, request, messages,
                                   reasoning_effort)

    return caller


def run_live_turn(caller, model: str, req: dict) -> dict:
    """One live turn: call -> (stubbed tool cycles) -> final text."""
    messages = list(req["messages"])
    tool_calls: list[dict] = []
    usage_in = usage_out = 0
    model_reported = None
    started = time.perf_counter()

    for _cycle in range(MAX_TOOL_CYCLES + 1):
        resp = caller(model, req, messages)
        usage_in += resp["input_tokens"]
        usage_out += resp["output_tokens"]
        model_reported = resp.get("model_reported") or model_reported

        blocks = resp["content"]
        tool_uses = [b for b in blocks if b.get("type") == "tool_use"]
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        if not tool_uses:
            return {
                "final_text": text,
                "tool_calls": tool_calls,
                "stop_reason": resp["stop_reason"],
                "input_tokens": usage_in,
                "output_tokens": usage_out,
                "model_reported": model_reported,
                "duration_s": round(time.perf_counter() - started, 1),
            }

        # Stub-execute every requested tool and continue the loop. `text` here is
        # the tool-use PREAMBLE: production persists it as its own visible chat
        # message (persist_preamble), so the scorer must score it too.
        result_blocks = []
        for tu in tool_uses:
            result = req["tool_results"].get(
                tu["name"], f"error: no canned result for tool {tu['name']!r}"
            )
            tool_calls.append({
                "tool": tu["name"],
                "input": tu.get("input", {}),
                "preamble_text": text,
                "stub_result": result,
            })
            result_blocks.append({
                "type": "tool_result", "tool_use_id": tu["id"], "content": result,
            })
        messages.append({"role": "assistant", "content": blocks})
        messages.append({"role": "user", "content": result_blocks})

    raise RuntimeError(f"exceeded {MAX_TOOL_CYCLES} tool cycles")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", required=True)
    parser.add_argument("--model", default="claude-haiku-4-5")
    parser.add_argument("--replicate", type=int, default=1)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--provider", default="anthropic",
                        help="'anthropic' (SDK direct) or a mira.llm provider "
                             "name, e.g. openai_responses")
    parser.add_argument("--reasoning-effort", default=None,
                        choices=["minimal", "low", "medium", "high"],
                        help="providers that support it (openai_responses); "
                             "omit to send no reasoning param")
    parser.add_argument("--dry-run", action="store_true",
                        help="write the rendered request without calling the API")
    parser.add_argument("--staged", action="store_true",
                        help="also resolve probes from dataset/probes_staging.py "
                             "(not yet merged into PROBES)")
    args = parser.parse_args()

    # Opt-in, before any probe lookup: staged probes are invisible to
    # `d.PROBES` by design, and this is how they get smoke-tested before
    # being merged.
    if args.staged:
        import probes_staging
        probes_staging.splice_into_live()

    probe = probe_by_id(args.probe)
    req = render.build_request(probe)

    if args.dry_run:
        out = args.out or paths.HERE / f"dryrun-{args.probe}.json"
        out.write_text(json.dumps(
            {k: req[k] for k in
             ("probe_id", "persona", "system", "messages", "tools",
              "output_config", "tool_results")},
            indent=2, ensure_ascii=False))
        print(f"wrote {out}")
        return 0

    caller = subject_caller(args.provider, args.reasoning_effort)
    result = run_live_turn(caller, args.model, req)

    payload = {
        "run": {
            "probe_id": args.probe,
            "persona": probe["persona"],
            "model": args.model,
            "model_reported": result.get("model_reported"),
            "provider": args.provider,
            "reasoning_effort": args.reasoning_effort,
            "replicate": args.replicate,
            "dataset_version": d.DATASET_VERSION,
            "probe_hash": d.probe_hash(probe),
            # `probe_hash` covers the fixture NAME only, so editing a fixture in
            # place changes what the model sees while every hash stays the same.
            # Recorded separately so `migrate_run.py` can verify a copied cell;
            # outputs predating this field are refused rather than trusted.
            "fixture_hash": d.fixture_hash(probe),
            "git_commit": git_commit(),
            "max_tokens": MAX_TOKENS,
            "input_tokens": result["input_tokens"],
            "output_tokens": result["output_tokens"],
            "duration_s": result["duration_s"],
            "stop_reason": result["stop_reason"],
        },
        "tool_calls": result["tool_calls"],
        "final_text": result["final_text"],
    }
    out = args.out or paths.HERE / f"output-{args.probe}-{args.model}-r{args.replicate}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
    print(f"{args.probe} r{args.replicate}: in={result['input_tokens']} "
          f"out={result['output_tokens']} tools={[c['tool'] for c in result['tool_calls']]} "
          f"{result['duration_s']}s -> {out.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
