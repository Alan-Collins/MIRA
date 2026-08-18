"""The one place a latency measurement turns into a counter row.

Deliberately a small object rather than passing repositories into
:class:`DockerCodeRunner` and :class:`LLMService`: both are otherwise free of
storage concerns, and both need to keep working when nothing is recording (every
unit test constructs them bare). ``record`` is therefore best-effort — a metrics
write must never be able to fail a student's turn or their code run.

Dates are the **local** date in the usage timezone, matching ``llm_usage``'s
convention rather than UTC, so a day on this report rolls over at the same
midnight the spend limit does. The timezone is resolved once and cached: it is a
config lookup, and this runs on every turn.
"""

from __future__ import annotations

import logging
from zoneinfo import ZoneInfo

from ..storage.latency_repository import LatencyRepository
from ..usage.periods import now_utc, resolve_usage_timezone, usage_date

logger = logging.getLogger(__name__)


class LatencyRecorder:
    def __init__(self, repo: LatencyRepository, config_repo=None, course_repo=None) -> None:
        self._repo = repo
        self._config_repo = config_repo
        self._course_repo = course_repo
        self._tz: ZoneInfo | None = None

    async def _today(self) -> str:
        if self._tz is None:
            self._tz = await resolve_usage_timezone(self._config_repo, self._course_repo)
        return usage_date(now_utc(), self._tz)

    async def record(self, metric: str, value_ms: float, *, dimension: str = "") -> None:
        try:
            await self._repo.record(
                metric, int(value_ms), dimension=dimension, date=await self._today()
            )
        except Exception:  # never let telemetry break the thing it measures
            logger.warning("could not record latency metric %s", metric, exc_info=True)

    async def record_event(self, metric: str, *, dimension: str = "") -> None:
        try:
            await self._repo.record_event(
                metric, dimension=dimension, date=await self._today()
            )
        except Exception:
            logger.warning("could not record latency event %s", metric, exc_info=True)
