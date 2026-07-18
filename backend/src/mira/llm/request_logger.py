"""Optional full LLM request/response trace logging.

Off by default. When ``MIRA_LLM_TRACE_ENABLED`` is set, every Anthropic call
appends one JSON line (request + response + usage) to a size-rotated file set.
Rotation (``RotatingFileHandler``) bounds total disk use to roughly
``max_bytes * (max_files + 1)``, so it is safe to leave on in dev and opt into
in prod under a constrained disk. When disabled the hot path is a single
attribute check — zero serialization, zero I/O.

Used for debugging and auditing automated pipelines: the per-turn record is the
only place the full prompt, tools, and raw response are captured (the standard
log line carries token counts only).
"""

from __future__ import annotations

import dataclasses
import json
import logging
from datetime import datetime, timezone
from functools import lru_cache
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class _TraceWriter:
    """Append-only JSONL writer backed by a rotating file handler."""

    def __init__(self, *, path: Path, max_bytes: int, max_files: int) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            path, maxBytes=max_bytes, backupCount=max_files, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter("%(message)s"))
        self._log = logging.getLogger("mira.llm.trace.file")
        self._log.setLevel(logging.INFO)
        self._log.propagate = False  # don't echo full prompts to the app log
        self._log.handlers = [handler]

    def write(self, record: dict[str, Any]) -> None:
        # default=str keeps non-JSON values (objects, datetimes) from raising.
        self._log.info(json.dumps(record, default=str))


@lru_cache(maxsize=1)
def _writer() -> _TraceWriter | None:
    """Build (once) the trace writer from settings, or ``None`` when disabled."""
    from ..config import get_settings

    settings = get_settings()
    if not settings.llm_trace_enabled:
        return None
    try:
        return _TraceWriter(
            path=Path(settings.llm_trace_dir) / "llm_trace.jsonl",
            max_bytes=settings.llm_trace_max_bytes,
            max_files=settings.llm_trace_max_files,
        )
    except Exception:
        logger.exception("failed to initialise LLM trace writer; tracing disabled")
        return None


def _response_to_dict(response: object) -> Any:
    """Best-effort serialisation of an LLM response.

    Handles both a raw SDK response object (``model_dump``) and MIRA's
    ``LLMResponse`` dataclass, whose blocks are already plain dicts.
    """
    dump = getattr(response, "model_dump", None)
    if callable(dump):
        try:
            return dump(mode="json")
        except Exception:
            pass
    if dataclasses.is_dataclass(response) and not isinstance(response, type):
        try:
            return dataclasses.asdict(response)
        except Exception:
            pass
    # Fallback: pull the fields we care about.
    out: dict[str, Any] = {}
    for attr in ("model", "stop_reason", "stop_sequence"):
        if hasattr(response, attr):
            out[attr] = getattr(response, attr)
    content = getattr(response, "content", None)
    if content is not None:
        out["content"] = [getattr(b, "model_dump", lambda **_: str(b))() for b in content]
    usage = getattr(response, "usage", None)
    if usage is not None:
        out["usage"] = getattr(usage, "model_dump", lambda **_: str(usage))()
    return out


def trace_llm_call(
    *,
    label: str,
    user_id: int | None,
    model: str,
    params: dict | None,
    response: object,
) -> None:
    """Append one request/response record when tracing is enabled (else no-op).

    Never raises: a trace failure must not break an LLM call.
    """
    writer = _writer()
    if writer is None:
        return
    try:
        request: dict[str, Any] = {}
        if params is not None:
            request = {
                k: params.get(k)
                for k in ("model", "max_tokens", "system", "messages", "tools", "output_config")
                if k in params
            }
        writer.write(
            {
                "ts": datetime.now(timezone.utc).isoformat(),
                "label": label or "(unlabeled)",
                "user_id": user_id,
                "model": model,
                "request": request,
                "response": _response_to_dict(response),
            }
        )
    except Exception:
        logger.exception("failed to write LLM trace record")


def reset_writer_cache() -> None:
    """Drop the cached writer (tests that toggle settings call this)."""
    _writer.cache_clear()
