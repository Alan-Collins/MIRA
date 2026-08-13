#!/usr/bin/env python3
"""Run a whole pass of probes and write one output file each. **Spends money.**

A pass over all 19 probes is one subject turn *plus its tool cycles* per probe —
on the order of 60-100 calls. Nothing here is free; `run_probe.py --dry-run` is.

**Resume-safe.** A probe whose output file already exists *and* was produced
against the current probe text is skipped, so an interrupted pass costs only
what is left. An output carrying a stale `probe_hash` is re-run rather than
skipped: the scorer would refuse it anyway, and silently leaving it in place is
how a pass ends up half-measured against text nobody is reading any more.

A probe that raises is recorded and the pass continues. One transport failure
twelve probes in should not throw away the eleven that succeeded.

    cd backend
    uv run python evals/mentor/harness/run_matrix.py --dir evals/mentor/runs/current
    uv run python evals/mentor/harness/run_matrix.py --probes A-02,A-06 --dir …
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import traceback
from pathlib import Path

import paths

paths.setup_sys_path()

import probes_data as d  # noqa: E402
import run_probe  # noqa: E402

# Seconds before the first retry; doubled each attempt. The provider reports a
# sub-second wait, but the window is shared with every other in-flight probe, so
# a short backoff just re-collides.
RETRY_BASE_DELAY = 20.0

_RATE_LIMIT_MARKERS = ("rate_limit", "429", "tokens per min", "too many requests")


def is_rate_limit(exc: Exception) -> bool:
    text = str(exc).lower()
    return any(marker in text for marker in _RATE_LIMIT_MARKERS)


def select(args: argparse.Namespace) -> list[dict]:
    probes = list(d.PROBES)
    if args.probes:
        wanted = [p.strip() for p in args.probes.split(",") if p.strip()]
        by_id = {p["id"]: p for p in probes}
        missing = [w for w in wanted if w not in by_id]
        if missing:
            raise SystemExit(f"unknown probe ids: {missing}")
        return [by_id[w] for w in wanted]
    if args.family:
        families = {f.strip().upper() for f in args.family.split(",")}
        probes = [p for p in probes if p["id"].split("-")[0] in families]
        if not probes:
            raise SystemExit(f"no probes in families {sorted(families)}")
    return probes


def already_current(path: Path, probe: dict) -> bool:
    if not path.exists():
        return False
    try:
        stored = json.loads(path.read_text())["run"].get("probe_hash")
    except Exception:
        return False
    return stored == d.probe_hash(probe)


async def main_async(args: argparse.Namespace) -> int:
    probes = select(args)
    base_dir = Path(args.dir)

    # One directory per replicate. Replicates are the unit of variance for this
    # persona — the same probe run five times is five samples, and flattening
    # them into one directory would let the scorer read them as five probes.
    replicates = max(1, args.replicates)
    todo: list[tuple[int, dict]] = []
    for index in range(1, replicates + 1):
        out_dir = base_dir / f"r{index}" if replicates > 1 else base_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        for probe in probes:
            path = out_dir / f"{probe['id']}.json"
            if not args.force and already_current(path, probe):
                continue
            todo.append((index, probe))

    done_already = replicates * len(probes) - len(todo)
    if done_already:
        print(f"skip {done_already} already run against the current probe text")
    if not todo:
        print("nothing to run")
        return 0

    print(f"running {len(todo)} probe-run(s) against {args.provider}/{args.model} "
          f"({replicates} replicate(s) x {len(probes)} probes)")
    provider = run_probe.build_provider(args.provider)

    semaphore = asyncio.Semaphore(max(1, args.concurrency))
    failures: list[tuple[str, str]] = []
    totals = {"in": 0, "out": 0, "calls": 0}
    started = time.perf_counter()

    def dir_for(index: int) -> Path:
        return base_dir / f"r{index}" if replicates > 1 else base_dir

    async def one(index: int, probe: dict) -> None:
        label = f"{probe['id']}/r{index}" if replicates > 1 else probe["id"]
        async with semaphore:
            output = None
            for attempt in range(1, args.retries + 2):
                try:
                    output = await run_probe.execute_probe(
                        provider, args.provider, args.model, probe
                    )
                    break
                except Exception as exc:  # noqa: BLE001 — must not sink the pass
                    # A 429 is the matrix outrunning the account's tokens-per-
                    # minute, not a result. Backing off and retrying is the only
                    # honest response: dropping the probe would silently give the
                    # fastest model the smallest sample.
                    if attempt <= args.retries and is_rate_limit(exc):
                        delay = RETRY_BASE_DELAY * 2 ** (attempt - 1)
                        print(f"[{label}] rate-limited, retrying in {delay:.0f}s")
                        await asyncio.sleep(delay)
                        continue
                    failures.append((label, f"{type(exc).__name__}: {exc}"))
                    print(f"[{label}] FAILED — {type(exc).__name__}: {exc}")
                    if args.traceback:
                        traceback.print_exc()
                    return
            if output is None:
                return
            output["run"]["replicate"] = index
            (dir_for(index) / f"{probe['id']}.json").write_text(
                json.dumps(output, indent=2)
            )
            result = output["result"]
            totals["in"] += result["input_tokens"]
            totals["out"] += result["output_tokens"]
            totals["calls"] += len(result["tool_calls"])
            print(run_probe.summarize(label, result))

    await asyncio.gather(*(one(index, probe) for index, probe in todo))

    elapsed = round(time.perf_counter() - started, 1)
    print(
        f"\n{len(todo) - len(failures)}/{len(todo)} probe-runs written to {base_dir} "
        f"in {elapsed}s — {totals['calls']} tool calls, "
        f"{totals['in']}+{totals['out']} tokens"
    )
    if failures:
        print(f"\n{len(failures)} probe(s) failed and were not written:")
        for probe_id, detail in failures:
            print(f"  - {probe_id}: {detail}")
        print("re-run the pass to retry only these")
        return 1
    scorer = (paths.HERE / "scorer.py").relative_to(paths.BACKEND)
    print(f"\nnow score it (free):\n  uv run python {scorer} --dir {out_dir} --json")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dir", default=str(paths.RUNS / "current"),
                        help="directory for the per-probe output JSON")
    parser.add_argument("--probes", help="comma-separated probe ids, e.g. A-02,A-06")
    parser.add_argument("--family", help="comma-separated families, e.g. A,R")
    parser.add_argument("--provider", default=run_probe.DEFAULT_PROVIDER)
    parser.add_argument("--model", default=run_probe.DEFAULT_MODEL)
    parser.add_argument("--replicates", type=int, default=1,
                        help="runs per probe; >1 writes <dir>/r1..rN")
    parser.add_argument("--concurrency", type=int, default=4,
                        help="probes in flight at once (each is several calls)")
    parser.add_argument("--force", action="store_true",
                        help="re-run probes that already have a current output")
    parser.add_argument("--retries", type=int, default=4,
                        help="retries per probe on a rate-limit error, with backoff")
    parser.add_argument("--traceback", action="store_true",
                        help="print a full traceback for a failed probe")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
