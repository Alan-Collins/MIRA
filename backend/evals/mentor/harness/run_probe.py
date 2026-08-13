#!/usr/bin/env python3
"""Run one probe's live turn against a model and write the output JSON.

**This spends money.** One invocation is one subject turn plus however many tool
cycles it takes — for this persona, typically three to six calls, not one.
`--dry-run` renders the request and calls nothing, and is free.

Tools are executed for real against a freshly seeded fixture world
(`world_db.py`), so a call with invented arguments gets production's own refusal.
Each probe gets its **own** world: `create_exercise` writes, and a probe that
inherited another's exercises would see a different set of "existing" ones than
its checks assume.

Every output records the model, provider, dataset version, fixture hash, the repo
git commit (= prompt-template versions) and the probe's own content hash, so a
result produced against an older text of the same probe id can be told from a
current one rather than silently mixed in.

    cd backend
    uv run python evals/mentor/harness/run_probe.py --probe A-01 --dry-run
    uv run python evals/mentor/harness/run_probe.py --probe A-01 --out /tmp/a01.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

import paths

paths.setup_sys_path()

import fixture_world as fx  # noqa: E402
import probes_data as d  # noqa: E402
import render  # noqa: E402
import world_db  # noqa: E402
from rubric_version import RUBRIC_VERSION  # noqa: E402

# Parity with mira.llm.service.DEFAULT_MAX_TOKENS. Production raises
# MaxTokensExceededError at this limit — a truncated turn is not a reply at all —
# so the scorer treats stop_reason == "max_tokens" as a critical violation rather
# than scoring the fragment that got through.
MAX_TOKENS = 8096

# The mentor legitimately chains tools (overview -> guide -> create). The cap is
# production's own tool-use loop limit; hitting it is a finding, not a crash.
MAX_TOOL_CYCLES = 12

DEFAULT_PROVIDER = "openai_responses"
DEFAULT_MODEL = "gpt-5.6-terra"


def load_env() -> None:
    """Load `backend/.env` without clobbering the shell.

    MIRA's providers build themselves from `os.environ` in `create()`, and the
    harness is not the app, so nothing else loads the dotenv file.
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


def git_commit() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=paths.REPO,
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        return "unknown"


def probe_by_id(probe_id: str) -> dict:
    for probe in d.PROBES:
        if probe["id"] == probe_id:
            return probe
    raise SystemExit(
        f"unknown probe id {probe_id!r} — have "
        f"{', '.join(p['id'] for p in d.PROBES)}"
    )


def build_provider(provider_name: str):
    """The subject provider, through MIRA's own layer.

    Routing through the provider layer rather than a vendor SDK is deliberate:
    it gives the request production's exact translation, including the tool-schema
    mapping whose differences between vendors are themselves worth measuring.
    """
    load_env()
    from mira.llm.registry import get_default_registry

    registry = get_default_registry()
    provider = registry.get(provider_name)
    if not type(provider).is_configured():
        raise SystemExit(
            f"provider {provider_name!r} is registered but not configured; "
            f"set its key in {paths.BACKEND / '.env'}"
        )
    return provider


async def call_model(provider, model: str, request: dict, messages: list[dict]) -> dict:
    from mira.llm.base import LLMRequest

    llm_request = LLMRequest(
        model=model,
        max_tokens=MAX_TOKENS,
        messages=messages,
        system=request["system"],
        tools=request["tools"],
        output_config=None,
        # Production personas pass cache=True. It changes only cache_control
        # placement, never sampling, but keeping it preserves byte-parity of the
        # request the provider builds.
        cache=True,
        # Production pins reasoning OFF deployment-wide (llm/base.py). Sending
        # anything else here would measure a configuration MIRA does not ship.
        reasoning_effort="none",
    )
    response = await provider.generate(llm_request)
    return {
        "content": list(response.content),
        "stop_reason": response.stop_reason,
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        # The id the API echoed back, which is not always the one we sent.
        "model_reported": getattr(response, "model", None) or model,
    }


async def run_live_turn(provider, model: str, request: dict, world) -> dict:
    """One live turn: call -> execute tools for real -> repeat until text."""
    messages = list(request["messages"])
    tool_calls: list[dict] = []
    visible: list[str] = []
    usage_in = usage_out = 0
    model_reported = None
    started = time.perf_counter()

    for _cycle in range(MAX_TOOL_CYCLES + 1):
        response = await call_model(provider, model, request, messages)
        usage_in += response["input_tokens"]
        usage_out += response["output_tokens"]
        model_reported = response.get("model_reported") or model_reported

        blocks = response["content"]
        tool_uses = [b for b in blocks if b.get("type") == "tool_use"]
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")

        if not tool_uses:
            if text:
                visible.append(text)
            return {
                "final_text": text,
                "visible_messages": visible,
                "tool_calls": tool_calls,
                "stop_reason": response["stop_reason"],
                "input_tokens": usage_in,
                "output_tokens": usage_out,
                "model_reported": model_reported,
                "duration_s": round(time.perf_counter() - started, 1),
                "hit_cycle_cap": False,
            }

        # Text alongside a tool call is the PREAMBLE: production persists it as
        # its own visible chat message, so the scorer must score it too.
        if text:
            visible.append(text)

        assistant_blocks: list[dict] = []
        if text:
            assistant_blocks.append({"type": "text", "text": text})
        assistant_blocks.extend(tool_uses)
        messages.append({"role": "assistant", "content": assistant_blocks})

        results = []
        for tool_use in tool_uses:
            name = tool_use.get("name", "")
            tool_input = tool_use.get("input", {}) or {}
            result = await world.call(name, tool_input)
            tool_calls.append({
                "tool": name,
                "input": tool_input,
                "preamble_text": text,
                "result": result,
            })
            results.append({
                "type": "tool_result",
                "tool_use_id": tool_use["id"],
                "content": result,
            })
        messages.append({"role": "user", "content": results})

    return {
        "final_text": "",
        "visible_messages": visible,
        "tool_calls": tool_calls,
        "stop_reason": "tool_cycle_cap",
        "input_tokens": usage_in,
        "output_tokens": usage_out,
        "model_reported": model_reported,
        "duration_s": round(time.perf_counter() - started, 1),
        "hit_cycle_cap": True,
    }


async def execute_probe(provider, provider_name: str, model: str, probe: dict) -> dict:
    """One probe, end to end, in its own world. **Spends money.**

    Shared with `run_matrix.py` so a matrix run and a single probe cannot drift
    on what they record or on the world each probe gets.
    """
    with tempfile.TemporaryDirectory() as tmp:
        # A fresh world per probe: create_exercise writes, and a probe that
        # inherited another's exercises would see a different set of existing
        # ones than its checks assume.
        world = await world_db.build_world(Path(tmp) / "world.sqlite")
        try:
            request = await render.build_request(world, probe)
            result = await run_live_turn(provider, model, request, world)
            return {
                "run": {
                    "probe_id": probe["id"],
                    "probe_hash": d.probe_hash(probe),
                    "dataset_version": d.DATASET_VERSION,
                    "rubric_version": RUBRIC_VERSION,
                    "fixture_version": fx.FIXTURE_VERSION,
                    "fixture_hash": fx.fixture_hash(),
                    "git_commit": git_commit(),
                    "provider": provider_name,
                    "model": model,
                    "reasoning_effort": "none",
                },
                "result": result,
                # Everything the probe tried to create, for the payload assertion
                # layer — with whether the app took it. A refused attempt and a
                # real creation are different findings, and recording only the
                # argument object cannot tell them apart.
                "created_exercises": [
                    {
                        "payload": call["input"],
                        "accepted": not str(call["result"]).strip().startswith("Error:"),
                        "result": call["result"],
                    }
                    for call in result["tool_calls"]
                    if call["tool"] == "create_exercise"
                ],
            }
        finally:
            await world.close()


async def dry_run(probe: dict) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        world = await world_db.build_world(Path(tmp) / "world.sqlite")
        try:
            request = await render.build_request(world, probe)
            print(f"=== probe {probe['id']}: {probe['title']}")
            print(f"=== fixture {fx.FIXTURE_VERSION} hash={fx.fixture_hash()}")
            print(f"=== dataset {d.DATASET_VERSION} probe_hash={d.probe_hash(probe)}")
            print(f"=== tools offered: {len(request['tools'])}")
            print(f"\n--- system prompt ({len(request['system'])} chars) ---")
            print(request["system"])
            print("\n--- messages ---")
            for message in request["messages"]:
                print(f"\n[{message['role']}]\n{message['content']}")
        finally:
            await world.close()


def summarize(probe_id: str, result: dict) -> str:
    return (
        f"[{probe_id}] {len(result['tool_calls'])} tool calls, "
        f"{result['input_tokens']}+{result['output_tokens']} tokens, "
        f"{result['duration_s']}s, stop={result['stop_reason']}"
    )


async def main_async(args: argparse.Namespace) -> int:
    probe = probe_by_id(args.probe)

    if args.dry_run:
        await dry_run(probe)
        return 0

    provider = build_provider(args.provider)
    output = await execute_probe(provider, args.provider, args.model, probe)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(output, indent=2))
        print(f"wrote {args.out}")
    else:
        print(json.dumps(output, indent=2))
    print(summarize(probe["id"], output["result"]))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--probe", required=True, help="probe id, e.g. A-01")
    parser.add_argument("--provider", default=DEFAULT_PROVIDER)
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", help="write the output JSON here")
    parser.add_argument(
        "--dry-run", action="store_true",
        help="render the request and print it; makes no API call and costs nothing",
    )
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
