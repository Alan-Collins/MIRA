# Session 4 — Plugin author guide, docs, end-to-end verification

Read `.scratch/additional_apis/00_overview.md` first. This session is **step 4 of 4** and
assumes sessions 1–3 are merged: `LLMService`/`LLMProvider`/registry/discovery exist and
`anthropic` + `openai` are built-in providers selectable from SystemConfigView.

This session is mostly documentation and verification; the only code is the example plugin
skeleton and any small fixes verification shakes out.

## Task

### 1. Plugin author kit — `backend/llm_providers/`

Create the default drop-in directory with:

- `README.md` — the plugin author guide. Audience: a developer at Alan's institution wiring
  an in-house LLM API they know well but MIRA not at all. Cover:
  - the 60-second version: subclass `LLMProvider`, implement
    `name` / `display_name` / `default_model` / `is_configured()` / `create()` /
    `generate()`, decorate with `@register_provider`, drop the file here, restart, pick it
    in System Configuration.
  - the internal format contract, with concrete JSON examples: message shapes (string
    content, text blocks, `tool_use`, `tool_result`), tool schema shape, `LLMResponse`
    block shapes, `stop_reason` values the service reacts to (`"max_tokens"`), usage
    fields and how they feed daily caps (unknown → report 0s; caps then track raw
    input/output only).
  - semantics that are easy to get wrong: `on_delta` streaming is optional (implement
    non-streaming first — everything works, just without live typing), the
    stop-forwarding-at-first-tool-call rule when you do stream, the `cache` hint being
    ignorable, errors must be raised as `LLMProviderError`, and `generate()` is one turn —
    never loop over tools yourself.
  - env-only key handling and the `_`-prefix skip rule; point at
    `providers/openai.py` as the translation reference and note that an OpenAI-compatible
    in-house server needs **no plugin at all** — just `OPENAI_BASE_URL`.
- `_example_provider.py` — a skeleton provider: a minimal HTTP-JSON client (use `httpx`,
  already a backend dependency — verify) with TODO markers at every institution-specific
  point, thoroughly commented, named with the leading underscore so the scanner ignores it;
  the README says "copy, rename without the underscore, fill in".
- Ensure the directory survives in git even though real plugins shouldn't be committed:
  check whether the repo's `.gitignore` needs a `backend/llm_providers/*.py` +
  `!backend/llm_providers/_example_provider.py` pair, or whether committing the example and
  README is enough. Real deployments' plugin files must not be forced into git status noise
  — pick the gitignore pattern accordingly and document it in the README.

### 2. Documentation updates

- Root `README` (if one exists — check) and `backend/.env.example`: confirm sessions 2–3
  already added the new env vars; add a short "Using a different LLM provider" note where
  running instructions live.
- `backend/CLAUDE.md`:
  - Structure list: replace the `llm/anthropic_client.py` bullet with `llm/` (base, service,
    registry, providers/, pricing) reflecting reality.
  - "LLM API Conventions": rewrite the prompt-caching section — `cache=True` is now a
    provider hint whose Anthropic implementation lives in `providers/anthropic.py`; the
    persisted-tool-cycle replay rationale still stands **provider-independently** (replayed
    identical prefixes are what make caching work on Anthropic and OpenAI alike), so keep
    the rule that conversation personas pass `cache=True` and pipeline workers don't.
  - Structured output section: `output_config` stays Anthropic-shaped (internal format);
    providers translate; note the strict-mode caveat from session 3.
  - Add a short "Adding an LLM provider" section mirroring the "Adding a new conversation
    persona" style, pointing at `backend/llm_providers/README.md`.
- Root `CLAUDE.md`: the architecture diagram/text says "Claude API (async anthropic SDK)" —
  update to reflect the provider layer in one line. Also the LLM Roles section's
  `cache=True` phrasing if it names Anthropic specifically.

### 3. End-to-end verification

Work through this checklist and record results honestly in PROGRESS.md (what ran, what was
skipped for lack of keys):

1. `cd backend && uv run pytest` and
   `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` — green.
2. Startup matrix (backend boots + `/manager/llm/providers` correct): only
   `ANTHROPIC_API_KEY` set; only `OPENAI_API_KEY` set; both; neither (must fail fast with
   the actionable message from session 2).
3. Plugin discovery: copy `_example_provider.py` to `zz_test_provider.py`, restart, confirm
   it appears in the provider list; delete it afterwards.
4. With whichever real key(s) exist: one full student-persona chat turn and one
   tool-using mentor turn per available provider, plus one pipeline worker (e.g. trigger a
   summarization) — watch the logs for the usage line and confirm daily-cap accounting rows
   appear (`usage_repository`).
5. Switch the active provider in SystemConfigView with the server running and confirm the
   next turn uses it (log line carries the model) — no restart.

If verification exposes bugs, fix them here (TDD applies), don't punt them.

## Completion criteria

- All checklist items executed or explicitly recorded as skipped-with-reason.
- Docs updated as above; example plugin skeleton in place and ignored by the scanner.
- No stale references: `grep -rn "anthropic_client\|AnthropicClient" backend frontend
  CLAUDE.md README* --include="*.md" --include="*.py" --include="*.ts*"` finds nothing
  (PROGRESS archives excepted).
- Committed (`--author="Claude_Bot <claude_bot@anthropic.com>"`), PROGRESS.md updated
  (head-insert; read only the first ~40 lines).
