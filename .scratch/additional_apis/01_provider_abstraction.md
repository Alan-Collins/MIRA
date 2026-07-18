# Session 1 — Provider abstraction: split AnthropicClient into LLMService + LLMProvider

Read `.scratch/additional_apis/00_overview.md` first for the approved design and the
decisions already made. This session is **step 1 of 4**.

## Task

Refactor `backend/src/mira/llm/anthropic_client.py` into:

- `backend/src/mira/llm/base.py` — `LLMRequest`, `LLMUsage`, `LLMResponse` dataclasses;
  `LLMProviderError`; `LLMProvider` ABC; move `DailyCapExceededError` and
  `MaxTokensExceededError` here too (they are MIRA-level, but base is their natural shared home).
- `backend/src/mira/llm/service.py` — `LLMService`, the object injected everywhere as `llm`.
  Public methods `complete()` and `complete_with_tools()` keep **exactly** the current
  signatures and semantics (including `label`, `user_id`, all `on_*` callbacks, and return
  types), so call sites only change type hints.
- `backend/src/mira/llm/providers/__init__.py` + `backend/src/mira/llm/providers/anthropic.py`
  — `AnthropicProvider(LLMProvider)`, the only file allowed to `import anthropic`.
- Delete `anthropic_client.py` when done.

This is a **pure refactor**: no user-visible behavior change, no DB change, no frontend
change, no new features. The full backend test suite must pass at the end.

## Contract details

```python
# base.py (sketch — final naming/docstrings up to you, shapes are fixed)

@dataclass
class LLMRequest:
    model: str
    max_tokens: int
    messages: list[dict]                 # Anthropic-shaped (MIRA internal format)
    system: str | list[dict] | None = None
    tools: list[dict] | None = None      # Anthropic tool schemas (input_schema)
    output_config: dict | None = None    # Anthropic structured-output config
    cache: bool = False                  # hint; providers may ignore

@dataclass
class LLMUsage:
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

@dataclass
class LLMResponse:
    content: list[dict]                  # plain dicts: {"type":"text","text":...} and
                                         # {"type":"tool_use","id":...,"name":...,"input":{...}}
    stop_reason: str                     # "end_turn" | "tool_use" | "max_tokens" | provider passthrough
    usage: LLMUsage
    model: str

class LLMProviderError(Exception):
    # carries: message, status_code: int | None, error_type: str | None,
    #          request_id: str | None

class LLMProvider(ABC):
    name: ClassVar[str]          # registry key, e.g. "anthropic" (used in session 2)
    display_name: ClassVar[str]  # e.g. "Anthropic (Claude)"

    @abstractmethod
    async def generate(
        self, request: LLMRequest,
        *, on_delta: Callable[[str], Awaitable[None]] | None = None,
    ) -> LLMResponse: ...
```

Division of responsibility:

- **Provider** (`AnthropicProvider.generate`): build SDK params from the request; apply cache
  breakpoints (`_system_with_cache` / `_messages_with_cache` move here **verbatim**, applied
  only when `request.cache`); omit the `system` field when `None` (the API rejects explicit
  null); one `messages.create` or `messages.stream` call (move `_stream_message` here,
  including its "stop forwarding deltas once a `tool_use` block starts" rule); convert SDK
  content blocks to plain dicts via `block.model_dump(mode="json")`; map usage fields; wrap
  `anthropic.APIError` in `LLMProviderError` preserving `status_code`, error type/message
  from the body, and `request_id`.
- **Service** (`LLMService`): everything else, moved from the current class — daily-cap check
  (`_is_over_cap`, including the **per-iteration** re-check inside the tool loop),
  `_record_usage` + `trace_llm_call`, config-driven defaults (`tool_use_loop_cap`,
  model/max_tokens fallbacks), the whole `complete_with_tools` tool loop (`tool_executor`,
  `on_preamble`, `on_tool_cycle`, `on_tool_use`), `MaxTokensExceededError` raising on
  `stop_reason == "max_tokens"`, and the structured error log line (`_log_api_error` — now
  keyed off `LLMProviderError` fields instead of `APIError`).
- Constructor for this session: `LLMService(provider=..., model=..., max_tokens=...,
  config_repo=..., usage_repo=...)`. Session 2 replaces the single `provider` with a
  registry + config-driven resolution; keep the seam obvious.

## Call-site changes (mechanical)

- `server.py` (~line 180): build `AnthropicProvider(api_key=settings.anthropic_api_key)` and
  wrap in `LLMService(...)`.
- Type-hint/import renames `AnthropicClient` → `LLMService` in: `orchestration/chat_service.py`,
  `orchestration/tools/mentor.py`, `summarization/summarizer.py`, `exercise/drafter.py`,
  `course/assignment_digest_service.py`, `course/objective_extraction_service.py`,
  `course/material_indexing_service.py`, `course/module_review_service.py` (TYPE_CHECKING
  import).
- `orchestration/chat_service.py` and `ws/routes.py`: replace `from anthropic import APIError`
  with `LLMProviderError` from `mira.llm.base`. These guard retry/backoff on auto-greetings
  and the user-facing "temporary LLM failure" notice — verify those code paths still trigger
  (existing tests cover some; check with `grep -n "APIError" `).
- Stale doc cleanup: the old class docstring mentions a `prefill` parameter that no longer
  exists — don't carry it over. Comment references to "AnthropicClient" in
  `orchestration/tools/__init__.py` and `orchestration/streaming.py` should say `LLMService`.

## Footguns

1. **Tool-loop message append.** Today the loop appends raw SDK content-block objects
   (`msgs.append({"role": "assistant", "content": response.content})`) and serializes them
   for `on_tool_cycle` via `model_dump`. After the refactor, `response.content` is already
   plain dicts: append them directly and pass them to `on_tool_cycle` as-is. **The
   serialized shape must be byte-identical to what `model_dump(mode="json")` produced**,
   because handlers persist it (`persist_tool_cycle` → `content_json` rows) and replay it
   into later requests for cache continuity (see backend/CLAUDE.md "Prompt caching"). Add a
   test asserting the tool_use dicts carry exactly `type/id/name/input` and tool_result
   dicts `type/tool_use_id/content`.
2. **`request_logger._response_to_dict`** does best-effort `model_dump` reflection on the SDK
   response. It will silently degrade on an `LLMResponse` dataclass (dict blocks have no
   `model_dump`). Update it to handle the new type (`dataclasses.asdict` / pass dict blocks
   through) and add a small test. Do not let a trace failure raise (preserve the
   never-raises guarantee).
3. **Cache breakpoints are behavior, not decoration.** `_system_with_cache` /
   `_messages_with_cache` must move without semantic drift — the existing tests in
   `test_anthropic_client.py` pin the breakpoint placement (system last block +
   second-to-last message). Keep those tests, relocated.
4. **`stop_reason` mapping.** `complete()` returns joined text and raises
   `MaxTokensExceededError(partial)` on `max_tokens`; `complete_with_tools()` does the same
   for the final iteration and returns the loop-cap truncation string
   (`"[Response truncated: tool-use loop safety limit reached]"`) unchanged — tests and the
   UX depend on these strings/semantics.
5. **Streaming suppression state is per-call.** `_stream_message`'s `tool_seen` flag must
   reset per iteration (it does today because the helper is called per iteration — keep it
   that way in the provider).
6. **Don't touch** `llm/json_stream.py` (used by `orchestration/streaming.py`) or
   `llm/pricing.py` this session.

## Tests (TDD)

Restructure the existing suites rather than growing them blindly:

- `tests/test_llm_service.py` — service-level behavior with a **hand-written fake provider**
  (repo convention: custom mocks over `unittest.mock`): tool loop (multi-iteration, loop
  cap, per-iteration cap check), callbacks (`on_preamble`/`on_tool_cycle`/`on_tool_use`
  ordering), max-tokens raise, usage recording, model/max_tokens override resolution.
- `tests/test_anthropic_provider.py` — provider translation with a patched SDK (reuse the
  existing fixture style from `test_anthropic_client.py`): cache breakpoint placement,
  system-None omission, output_config pass-through, streaming delta suppression, APIError →
  `LLMProviderError` field mapping, content→dict conversion.
- `tests/test_daily_cap.py` — port to `LLMService` + fake provider; the cap math
  (weights, effective input) is service-level and must be preserved untouched.
- Delete `tests/test_anthropic_client.py` once its cases are redistributed. Grep the whole
  test tree for other `AnthropicClient` constructions before deleting.

## Completion criteria

- `cd backend && uv run pytest` fully green.
- `grep -rn "import anthropic\|from anthropic" backend/src/mira --include="*.py"` matches only
  `llm/providers/anthropic.py`.
- `grep -rn "AnthropicClient" backend/src backend/tests` returns nothing.
- No frontend changes; no schema changes; `git diff` shows no change to persisted
  `content_json` shape (footgun 1 test proves it).
- Work committed (`--author="Claude_Bot <claude_bot@anthropic.com>"`), PROGRESS.md updated
  (head-insert only; read just the first ~40 lines).
