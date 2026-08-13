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
    out_dir = Path(args.dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    todo: list[dict] = []
    for probe in probes:
        path = out_dir / f"{probe['id']}.json"
        if not args.force and already_current(path, probe):
            print(f"skip {probe['id']} — already run against the current probe text")
            continue
        todo.append(probe)

    if not todo:
        print("nothing to run")
        return 0

    print(f"running {len(todo)} probe(s) against {args.provider}/{args.model}")
    provider = run_probe.build_provider(args.provider)

    semaphore = asyncio.Semaphore(max(1, args.concurrency))
    failures: list[tuple[str, str]] = []
    totals = {"in": 0, "out": 0, "calls": 0}
    started = time.perf_counter()

    async def one(probe: dict) -> None:
        async with semaphore:
            try:
                output = await run_probe.execute_probe(
                    provider, args.provider, args.model, probe
                )
            except Exception as exc:  # noqa: BLE001 — one probe must not sink the pass
                failures.append((probe["id"], f"{type(exc).__name__}: {exc}"))
                print(f"[{probe['id']}] FAILED — {type(exc).__name__}: {exc}")
                if args.traceback:
                    traceback.print_exc()
                return
            (out_dir / f"{probe['id']}.json").write_text(json.dumps(output, indent=2))
            result = output["result"]
            totals["in"] += result["input_tokens"]
            totals["out"] += result["output_tokens"]
            totals["calls"] += len(result["tool_calls"])
            print(run_probe.summarize(probe["id"], result))

    await asyncio.gather(*(one(probe) for probe in todo))

    elapsed = round(time.perf_counter() - started, 1)
    print(
        f"\n{len(todo) - len(failures)}/{len(todo)} probes written to {out_dir} "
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
    parser.add_argument("--concurrency", type=int, default=4,
                        help="probes in flight at once (each is several calls)")
    parser.add_argument("--force", action="store_true",
                        help="re-run probes that already have a current output")
    parser.add_argument("--traceback", action="store_true",
                        help="print a full traceback for a failed probe")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
