#!/usr/bin/env python3
"""Run MIRA's learning-evidence extraction pipeline against one session, with the
model and thinking level swappable, so output quality can be compared across them.

The prompt, the context payload, the output schema, and the post-parse normalizers
all come from the running application code (`mira.summarization.summarizer`) — this
script only substitutes the LLM call so it can set `model` and thinking parameters
that `AnthropicProvider` does not currently expose.

Thinking levels are named, and translated per model family:

  * Haiku 4.5 and other pre-4.6 models -> `thinking={"type": "enabled",
    "budget_tokens": N}` (the only form they accept; `effort` errors on them).
  * Sonnet 4.6 / Sonnet 5 / Opus 4.6+ -> `thinking={"type": "adaptive"}` plus
    `output_config.effort`, since `budget_tokens` is deprecated or rejected there.

  level   | budget_tokens (legacy) | effort (adaptive)
  --------|------------------------|------------------
  off     | no thinking block      | thinking disabled
  low     | 2048                   | low
  medium  | 8192                   | medium
  high    | 24576                  | high

`off` is production parity: MIRA's AnthropicProvider sends no thinking parameter today.

Usage:
    uv run python run_extraction.py --model claude-haiku-4-5 --thinking off
    uv run python run_extraction.py --model claude-sonnet-4-6 --thinking high
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
import paths  # noqa: E402

BACKEND = paths.BACKEND
sys.path.insert(0, str(BACKEND / "src"))

from anthropic import AsyncAnthropic  # noqa: E402

from mira.llm.base import LLMRequest, pinned_reasoning_effort  # noqa: E402
from mira.llm.pricing import load_prices  # noqa: E402
from mira.storage.sqlite import SqliteRepository  # noqa: E402
from mira.storage.course_repository import CourseRepository  # noqa: E402
from mira.storage.evidence_repository import EvidenceRepository  # noqa: E402
from mira.storage.exercise_repository import ExerciseRepository  # noqa: E402
from mira.storage.pipeline_audit_repository import PipelineAuditRepository  # noqa: E402
from mira.storage.profile_repository import ProfileRepository  # noqa: E402
from mira.summarization.summarizer import Summarizer  # noqa: E402

DEFAULT_CONV_ID = "office_hours-gaeU_eATepEjtnwgtcXneQ"
SOURCE_DB = paths.FIXTURE_DB

# Named level -> (legacy budget_tokens, adaptive effort). None means "no thinking".
THINKING_LEVELS: dict[str, tuple[int | None, str | None]] = {
    "off": (None, None),
    "low": (2048, "low"),
    "medium": (8192, "medium"),
    "high": (24576, "high"),
}

# Models that take `thinking={"type": "adaptive"}` + `output_config.effort` rather
# than the legacy `budget_tokens` form.
ADAPTIVE_PREFIXES = (
    "claude-sonnet-4-6",
    "claude-sonnet-5",
    "claude-opus-4-6",
    "claude-opus-4-7",
    "claude-opus-4-8",
    "claude-fable-5",
)


def load_api_key(name: str = "ANTHROPIC_API_KEY") -> str:
    """Read an API key from backend/.env (env var wins if already set)."""
    if os.environ.get(name):
        return os.environ[name]
    env_path = BACKEND / ".env"
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if line.startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip("'\"")
    raise SystemExit(f"{name} not set and not found in {env_path}")


def is_openai_model(model: str) -> bool:
    return model.startswith("gpt-")


def build_thinking_kwargs(model: str, level: str) -> dict:
    """Translate a named thinking level into this model's request parameters."""
    budget, effort = THINKING_LEVELS[level]
    adaptive = model.startswith(ADAPTIVE_PREFIXES)
    if budget is None:
        # Adaptive-capable models default to running adaptive when the field is
        # omitted, so `off` has to be explicit there.
        return {"thinking": {"type": "disabled"}} if adaptive else {}
    if adaptive:
        return {"thinking": {"type": "adaptive"}, "_effort": effort}
    return {"thinking": {"type": "enabled", "budget_tokens": budget}}


@dataclass
class RunStats:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    duration_s: float = 0.0


class DirectAnthropicLLM:
    """Stand-in for `LLMService`, exposing only what the Summarizer calls.

    Calls the Anthropic API directly so the thinking parameters can be set. Streams
    because thinking budgets push `max_tokens` past the SDK's non-streaming timeout
    guard.
    """

    def __init__(
        self,
        *,
        api_key: str,
        model: str,
        thinking_level: str,
        max_tokens_override: int | None = None,
    ) -> None:
        self._client = AsyncAnthropic(api_key=api_key)
        self._model = model
        self._thinking_level = thinking_level
        self._max_tokens_override = max_tokens_override
        self.stats = RunStats()

    async def current_model(self) -> str:
        return self._model

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict],
        output_config: dict | None = None,
        max_tokens: int = 8192,
        label: str | None = None,
        model: str | None = None,
        user_id: str | None = None,
        cache: bool = False,
    ) -> str:
        model = model or self._model
        # Default to the pipeline's own max_tokens so an `off` run is byte-faithful
        # to production; --max-tokens overrides it for thinking runs.
        max_tokens = self._max_tokens_override or max_tokens
        kwargs = build_thinking_kwargs(model, self._thinking_level)
        effort = kwargs.pop("_effort", None)

        request: dict = {
            "model": model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": messages,
            **kwargs,
        }
        if output_config is not None:
            request["output_config"] = dict(output_config)
        if effort is not None:
            request.setdefault("output_config", {})["effort"] = effort

        budget = (kwargs.get("thinking") or {}).get("budget_tokens")
        if budget is not None and budget >= max_tokens:
            # budget_tokens must be strictly below max_tokens.
            request["max_tokens"] = budget + 8192

        started = time.perf_counter()
        async with self._client.messages.stream(**request) as stream:
            message = await stream.get_final_message()
        self.stats.duration_s = time.perf_counter() - started
        self.stats.input_tokens = message.usage.input_tokens
        self.stats.output_tokens = message.usage.output_tokens
        self.stats.cache_creation_tokens = getattr(
            message.usage, "cache_creation_input_tokens", 0
        ) or 0
        self.stats.cache_read_tokens = getattr(
            message.usage, "cache_read_input_tokens", 0
        ) or 0

        if message.stop_reason == "max_tokens":
            raise RuntimeError(
                "response hit max_tokens — output is truncated, raise --max-tokens"
            )
        text = "".join(b.text for b in message.content if b.type == "text")
        if not text.strip():
            raise RuntimeError(f"no text content returned (stop_reason={message.stop_reason})")
        return text


class DirectOpenAILLM:
    """The same stand-in for `LLMService`, against the OpenAI Responses API.

    Deliberately goes through MIRA's own ``OpenAIResponsesProvider`` rather than
    the OpenAI SDK directly: the translation (schema → ``text.format``, system →
    instructions, the reasoning pin) is exactly what production sends, so a
    finding here is a finding about the deployed pipeline rather than about a
    second, eval-only translation that happens to resemble it.

    Reasoning is sent at the pinned deployment level (``none``) for the same
    reason ``--thinking off`` is the Anthropic default: parity first. Note
    ``none`` is not the same as omitting the field — a gpt-5.6 model still
    reasons when nothing is specified.
    """

    def __init__(self, *, api_key: str, model: str) -> None:
        from mira.llm.providers.openai_responses import OpenAIResponsesProvider

        os.environ["OPENAI_API_KEY"] = api_key
        self._provider = OpenAIResponsesProvider.create()
        self._model = model
        self.stats = RunStats()

    async def current_model(self) -> str:
        return self._model

    async def complete(
        self,
        *,
        system: str,
        messages: list[dict],
        output_config: dict | None = None,
        max_tokens: int = 8192,
        label: str | None = None,
        model: str | None = None,
        user_id: str | None = None,
        cache: bool = False,
    ) -> str:
        request = LLMRequest(
            model=model or self._model,
            max_tokens=max_tokens,
            messages=messages,
            system=system,
            output_config=output_config,
            cache=cache,
            reasoning_effort=pinned_reasoning_effort(),
        )
        started = time.perf_counter()
        response = await self._provider.generate(request)
        self.stats.duration_s = time.perf_counter() - started
        self.stats.input_tokens = response.usage.input_tokens
        self.stats.output_tokens = response.usage.output_tokens
        self.stats.cache_read_tokens = response.usage.cache_read_input_tokens
        self.stats.cache_creation_tokens = response.usage.cache_creation_input_tokens

        if response.stop_reason == "max_tokens":
            raise RuntimeError(
                "response hit max_tokens — output is truncated, raise --max-tokens"
            )
        text = "".join(
            block.get("text", "")
            for block in response.content
            if block.get("type") == "text"
        )
        if not text.strip():
            raise RuntimeError(
                f"no text content returned (stop_reason={response.stop_reason})"
            )
        return text


def build_llm(model: str, thinking: str, max_tokens: int | None):
    """The right stand-in for the model family, so `--model` is the only switch."""
    if is_openai_model(model):
        if thinking != "off":
            raise SystemExit(
                "--thinking applies to Anthropic models only; MIRA pins reasoning "
                "effort deployment-wide for the OpenAI provider (see llm/base.py)"
            )
        return DirectOpenAILLM(api_key=load_api_key("OPENAI_API_KEY"), model=model)
    return DirectAnthropicLLM(
        api_key=load_api_key("ANTHROPIC_API_KEY"),
        model=model,
        thinking_level=thinking,
        max_tokens_override=max_tokens,
    )


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default="claude-haiku-4-5")
    parser.add_argument("--thinking", choices=sorted(THINKING_LEVELS), default="off")
    parser.add_argument("--conv-id", default=DEFAULT_CONV_ID)
    parser.add_argument(
        "--max-tokens",
        type=int,
        default=None,
        help="override the pipeline's own max_tokens (4096). Auto-raised anyway when "
        "a thinking budget would not fit under it.",
    )
    parser.add_argument("--out", type=Path, default=None, help="output JSON path")
    parser.add_argument(
        "--db",
        type=Path,
        default=paths.WORK_DB,
        help="working DB copy (refreshed from the fixture DB each run so the "
        "pipeline's audit writes never touch a database anyone cares about)",
    )
    parser.add_argument(
        "--source-db",
        type=Path,
        default=SOURCE_DB,
        help="the frozen fixture DB the working copy is refreshed from. Defaults to "
        "harness/fixture-db/mira-eval-base.sqlite — deliberately NOT backend/mira.sqlite, "
        "so live course-authoring work cannot drift the answer key or dirty the baseline.",
    )
    parser.add_argument(
        "--seed-sql",
        type=Path,
        default=None,
        help="SQL file executed against the working DB copy right after the refresh "
        "(seeded-state cases: prior events, open misconceptions, prior audit rows — "
        "see design/SEEDED-STATE-CASES.md)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="build and dump the extraction context (topic scoping, priors, transcript) "
        "without calling the API — validates seeding for free",
    )
    args = parser.parse_args()

    shutil.copyfile(args.source_db, args.db)

    repo = SqliteRepository(str(args.db))
    await repo.connect()
    conn = repo._conn
    if args.seed_sql is not None:
        await conn.executescript(args.seed_sql.read_text())
        await conn.commit()

    llm = build_llm(args.model, args.thinking, args.max_tokens)
    evidence_repo = EvidenceRepository(conn)
    summarizer = Summarizer(
        llm=llm,
        profile_repo=ProfileRepository(conn),
        prompts_dir=str(BACKEND / "prompts"),
        evidence_repo=evidence_repo,
        exercise_repo=ExerciseRepository(conn),
        course_repo=CourseRepository(conn),
        audit_repo=PipelineAuditRepository(conn),
        model=args.model,
    )

    messages = await repo.list_messages(args.conv_id)
    if not messages:
        raise SystemExit(f"no messages for conv_id {args.conv_id}")
    session = await repo.get_session(args.conv_id)
    user_id = session.user_id if session is not None else 1

    # Production parity (chat_service._run_summarization): prior events for this
    # conversation are fed back so the incremental-pass prompt rules activate.
    # Empty on unseeded runs, so the default path is behavior-identical.
    prior_events = [
        {
            "objective_slug": (event.source_json or {}).get("objective_slug"),
            "status": event.status,
            "evidence_excerpt": event.evidence_excerpt,
            "interpretation": event.interpretation,
            "confidence": event.confidence,
            "created_at": event.created_at,
        }
        for event in await evidence_repo.list_events(conv_id=args.conv_id)
    ]

    if args.dry_run:
        context = await summarizer._build_learning_evidence_context(
            conv_id=args.conv_id,
            user_id=user_id,
            messages=messages,
            persona_name="student",
            session_id="dry_run",
            scenario_description=(
                "TA office hours: the human user answers questions from an AI student persona."
            ),
            prior_events=prior_events,
        )
        out = args.out or HERE / f"dryrun-{args.conv_id}.json"
        out.write_text(json.dumps(context, indent=2, sort_keys=True))
        print(f"wrote {out}")
        print(
            f"dry-run conv={args.conv_id}\n"
            f"  session_kind={context.get('session_kind')}\n"
            f"  ta_topics={[t.get('uid') for t in context.get('ta_topics', [])]}\n"
            f"  primary={[o.get('slug') for o in context.get('primary_objectives', [])]}\n"
            f"  primary_criteria="
            f"{[c.get('criterion_uid', '')[:12] for o in context.get('primary_objectives', []) for c in o.get('criteria', [])]}\n"
            f"  secondary_count={len(context.get('secondary_objectives', []))}\n"
            f"  prior_events={len(context.get('prior_events', []))} "
            f"prior_open_misconceptions={[m.get('id') for m in context.get('prior_open_misconceptions', [])]}\n"
            f"  prior_freeform={context.get('prior_freeform_observations', [])}\n"
            f"  transcript_turns={context.get('transcript', '').count('HUMAN USER:') } human / "
            f"{context.get('transcript', '').count('AI PERSONA:')} persona"
        )
        await repo.close()
        return 0

    extracted, audit = await summarizer.extract_learning_evidence(
        conv_id=args.conv_id,
        user_id=user_id,
        messages=messages,
        persona_name="student",
        session_id=f"eval_{args.model}_{args.thinking}",
        scenario_description=(
            "TA office hours: the human user answers questions from an AI student persona."
        ),
        prior_events=prior_events,
    )

    out = args.out or HERE / f"output-{args.model}-thinking-{args.thinking}.json"
    payload = {
        "run": {
            "model": args.model,
            "thinking_level": args.thinking,
            "thinking_params": build_thinking_kwargs(args.model, args.thinking),
            "conv_id": args.conv_id,
            "seed_sql": str(args.seed_sql) if args.seed_sql is not None else None,
            "prior_events_count": len(prior_events),
            "max_tokens": args.max_tokens,
            "input_tokens": llm.stats.input_tokens,
            "output_tokens": llm.stats.output_tokens,
            "cache_creation_tokens": llm.stats.cache_creation_tokens,
            "cache_read_tokens": llm.stats.cache_read_tokens,
            "duration_s": round(llm.stats.duration_s, 1),
            # MIRA's own estimate, at the deployment's default rate card. There
            # is deliberately no per-model table any more (prices move, and one
            # compiled into the source can only be corrected by someone with
            # deployment access), so **one rate applies to every model**: this
            # number compares runs of the same model honestly and says nothing
            # about the relative cost of two different ones.
            "mira_estimated_usd": round(
                (await load_prices(None)).spend_usd(
                    input_tokens=llm.stats.input_tokens,
                    output_tokens=llm.stats.output_tokens,
                    cache_creation_tokens=llm.stats.cache_creation_tokens,
                    cache_read_tokens=llm.stats.cache_read_tokens,
                ),
                6,
            ),
        },
        "extracted": extracted.model_dump(),
        # The raw parsed model JSON, captured before Pydantic validation and the
        # post-parse normalizers (_normalize_ta_topic_completion overwrites topic
        # status and exercise_outcome, and auto-fills missing components). The
        # scorer needs this to disambiguate completion-level failures; it must be
        # persisted here because the working DB (and its audit rows) is refreshed
        # on every run.
        "parsed_output_pre_normalization": (
            audit.parsed_output_json if audit is not None else None
        ),
    }
    await repo.close()
    out.write_text(json.dumps(payload, indent=2))
    print(f"wrote {out}")
    print(
        f"model={args.model} thinking={args.thinking} "
        f"in={llm.stats.input_tokens} out={llm.stats.output_tokens} "
        f"{llm.stats.duration_s:.1f}s"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
