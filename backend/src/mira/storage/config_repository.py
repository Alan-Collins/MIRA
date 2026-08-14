"""aiosqlite-backed ConfigRepository for system-wide settings."""

from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# Valid AI-mentor personality keys; each maps to a prompt file under
# prompts/mentor/personalities/<key>.md. Used both as the course-wide default
# (mentor_personality config key) and the per-student override.
MENTOR_PERSONALITIES: frozenset[str] = frozenset(
    {"warm", "formal", "socratic", "mentor"}
)
DEFAULT_MENTOR_PERSONALITY = "socratic"


CONFIG_DEFAULTS: dict[str, str] = {
    # Deployment-wide model quality tier (fast/balanced/best). One tier governs
    # every LLM call; the active provider maps it to a concrete model id. This
    # replaces the former per-persona/per-pipeline `*_model` keys — those are no
    # longer read (any stale rows on existing deployments are inert).
    "llm_model_tier": "balanced",
    "max_tokens": "8096",
    "mentor_personality": DEFAULT_MENTOR_PERSONALITY,
    "ws_min_message_interval": "3.0",
    # Runs are metered separately from messages — see ws/routes.py.
    "ws_min_run_interval": "1.0",
    # What a student may spend before MIRA stops answering them, and over what
    # period ("day" | "week"; a week starts Monday 00:00 local). 0 = unlimited.
    # This replaces the former daily_input_token_cap / daily_output_token_cap
    # pair — two token budgets can only ever be hit one at a time, so a student
    # was stopped well below the dollar figure they were derived from. Rows for
    # the old keys are inert on an existing deployment; nothing reads them.
    "student_spend_limit_usd": "1.50",
    "student_spend_limit_period": "day",
    # IANA zone that decides when a student's day and week roll over, and the
    # date every llm_usage row is filed under. Blank = the published course
    # run's own timezone, falling back to UTC.
    "usage_timezone": "",
    # The deployment's LLM rate card, USD per 1,000,000 tokens. One set governs
    # every model; batch_* applies to tokens billed through a provider's batch
    # API. Defaults are Anthropic Sonnet's published rates (batch at 50%).
    "llm_price_input": "3.00",
    "llm_price_cache_write": "3.75",
    "llm_price_cache_read": "0.30",
    "llm_price_output": "15.00",
    "llm_price_batch_input": "1.50",
    "llm_price_batch_cache_write": "1.875",
    "llm_price_batch_cache_read": "0.15",
    "llm_price_batch_output": "7.50",
    # Send session summaries through the provider's batch API (roughly half
    # price) instead of running them live. On by default, and inert on a provider
    # with no batch API — `ChatService._should_batch_summaries` gates on
    # `batch_supported()`, so the setting can never strand a summary. It trades
    # latency for cost, but measured turnaround on a one-session batch is minutes
    # against a contractual 24h window, so the trade is usually free.
    "batch_session_summaries": "true",
    "tool_use_loop_cap": "20",
    # Free-form warning banner shown on student home pages. Empty = no banner.
    # `student_banner_updated_at` is bumped whenever the text changes and acts as
    # the dismissal version: students dismiss a specific version client-side, and a
    # new version re-shows the banner for everyone. See banner_routes.py.
    "student_banner_text": "",
    "student_banner_updated_at": "",
    # Data retention window in days for conversation-level data (sessions,
    # messages, audit logs, hidden-test runs). Empty = retention disabled: no
    # data is ever auto-purged until a real value is set. Derived per-objective
    # state (mastery, evidence events, profiles) is kept regardless. See
    # docs/operations/data-retention.md.
    "retention_days": "",
}


class ConfigRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def get(self, key: str) -> str | None:
        async with self._conn.execute(
            "SELECT value FROM system_config WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def set(self, key: str, value: str) -> None:
        await self._conn.execute(
            "INSERT INTO system_config (key, value, updated_at) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
            (key, value, _now_iso()),
        )
        await self._conn.commit()

    async def list_all(self) -> dict[str, str]:
        async with self._conn.execute(
            "SELECT key, value FROM system_config ORDER BY key"
        ) as cur:
            rows = await cur.fetchall()
        return {r[0]: r[1] for r in rows}
