# Session 2 — Provider registry, drop-in discovery, in-app selection

Read `.scratch/additional_apis/00_overview.md` first. This session is **step 2 of 4** and
assumes session 1 is merged: `LLMService` + `LLMProvider` ABC + `AnthropicProvider` exist in
`backend/src/mira/llm/`, and `server.py` wires `LLMService(provider=AnthropicProvider(...))`.

Read `frontend/CLAUDE.md` too — this session touches `SystemConfigView`.

## Task

1. A `ProviderRegistry` (`backend/src/mira/llm/registry.py`) holding provider **classes** by
   `name`, instantiating lazily (one cached instance per provider).
2. Drop-in discovery: at startup, scan `MIRA_LLM_PROVIDER_DIR` (new `Settings` field,
   default `Path("llm_providers")` — resolved relative to the backend working directory like
   `prompts_dir`) for `*.py` files, import each, let it register itself. Skip files starting
   with `_`. A plugin that raises on import is **logged and skipped** — a broken plugin must
   not prevent server startup.
3. In-app, deployment-wide provider selection: config key `llm_provider` in the existing
   system-config store, resolved **per call** by `LLMService` so switching needs no restart.
4. Manager REST + UI: list providers with configured/active status; pick the active one in
   `SystemConfigView`.

## Design details

### ABC additions (`base.py`)

```python
class LLMProvider(ABC):
    name: ClassVar[str]
    display_name: ClassVar[str]

    @classmethod
    @abstractmethod
    def is_configured(cls) -> bool: ...     # e.g. bool(os.environ.get("ANTHROPIC_API_KEY"))

    @classmethod
    @abstractmethod
    def create(cls) -> "LLMProvider": ...   # construct from env; only called when is_configured()

    default_model: ClassVar[str]            # used when neither call site nor config supplies one
```

Keys stay env-only (approved decision): `AnthropicProvider.is_configured()` checks
`ANTHROPIC_API_KEY`. Providers read their own env in `create()` — the registry never handles
secrets.

### Registry (`registry.py`)

- `register_provider(cls)` — usable as a decorator; rejects duplicate names with a clear error.
- Built-ins register on import of `mira.llm.providers` (keep it explicit — import the modules
  in `providers/__init__.py`; no magic).
- `load_external_providers(directory: Path)` — the startup scan (importlib.util spec-from-file;
  give modules unique names like `mira_llm_plugin_<stem>` to avoid collisions). Log one INFO
  line per loaded provider and one ERROR (with traceback) per skipped file.
- `available() -> list[ProviderInfo]` — `name`, `display_name`, `configured: bool`.
- `get(name) -> LLMProvider` — lazy instance, raises `KeyError`-ish clear error for unknown.

### Selection resolution (`service.py`)

`LLMService` gains the registry plus a resolution step at the top of `complete()` /
`complete_with_tools()` (and used by the tool loop for all its iterations — resolve **once
per public call**, not per iteration, so a mid-conversation-turn config flip can't split a
tool loop across providers):

1. config repo `llm_provider` (if set)
2. env `MIRA_LLM_PROVIDER` (new optional Settings field)
3. `"anthropic"`

If the resolved name is unknown or not configured: log an ERROR and fall back to the first
*configured* registered provider (built-ins first); if none is configured, raise
`LLMProviderError` with an actionable message. The REST layer (below) prevents selecting
unconfigured providers, so this path only fires when a plugin file was removed or env
changed under a stale config row.

Model resolution stays: explicit per-call `model` arg (handlers already resolve persona
config keys like `pair_coder_model`) → `LLMService`'s constructor default → the active
provider's `default_model`. `settings.model` (`MIRA_MODEL`) remains the service default and
is documented as Anthropic-flavored; per-persona model keys are the manager's tool for
matching models to the active provider.

### Settings changes (`config.py`)

- `anthropic_api_key` becomes `str | None = None`. **Footgun:** it is currently a required
  field — existing deployments all set it, but tests may construct `Settings` relying on the
  env; check `grep -rn "anthropic_api_key\|ANTHROPIC_API_KEY" backend/tests backend/src`.
  Add a startup check in `server.py`'s lifespan: if **no** registered provider is
  configured, fail fast with a clear message listing the env vars it looked for.
- New: `llm_provider: str | None` (alias `MIRA_LLM_PROVIDER`),
  `llm_provider_dir: Path` (alias `MIRA_LLM_PROVIDER_DIR`, default `Path("llm_providers")`).

### REST (manager-gated)

`GET /manager/llm/providers` → `{"providers": [{"name", "display_name", "configured",
"active": bool}]}` — put it in `manager/config_routes.py` beside the config store it
complements. `active` reflects the same resolution order the service uses.

Selection writes go through the **existing** `PATCH /manager/config` with key
`llm_provider`, but that endpoint is a blind key-value write — add validation there: when
`updates` contains `llm_provider`, reject (400, with detail) values that aren't a registered
**and configured** provider name.

### Frontend (`SystemConfigView.tsx`)

- Add `llm_provider` to `HIDDEN_KEYS` — **footgun:** otherwise the generic settings loop
  renders any existing config row as a `type="number"` input.
- New "LLM Provider" section (own `config-section`, above Settings): a `<select>` fed by
  `GET /manager/llm/providers`; unconfigured providers rendered `disabled` with
  "(no API key configured)" suffix; saving PATCHes `/manager/config`. Add a `HelpIcon`
  noting that per-persona model settings must name models the chosen provider understands,
  and that keys are configured via server environment variables, not here.
- Follow the style guide (`docs/style-guide.md`); reuse existing section/field/button
  classes — no new CSS should be needed.

## Tests (TDD)

- `tests/test_llm_registry.py`: register/duplicate/unknown; discovery against a tmp dir
  containing a valid plugin file, a `_skipped.py`, and a `broken.py` that raises on import
  (server must still get the valid one); `available()` configured-flag behavior via
  monkeypatched env.
- `tests/test_llm_service.py` additions: resolution order (config beats env beats default),
  fallback on unconfigured selection, resolve-once-per-call across a multi-iteration tool
  loop, no-provider-configured raise.
- Config-routes test: PATCH rejects unknown/unconfigured `llm_provider`, accepts a
  configured one; GET providers shape + `active` flag.
- Frontend: `SystemConfigView.test.tsx` — renders provider section from a mocked fetch,
  disables unconfigured options, saves the selection; existing tests keep passing (the new
  fetch must be mocked in them — check how the view's other fetches are stubbed).

## Completion criteria

- Backend `uv run pytest` and frontend `npm test` fully green.
- With no `llm_providers/` dir present, startup works (scan of a missing dir is a no-op).
- Manually verifiable flow (describe in PROGRESS.md, run it if a key is available): start
  backend, open System Configuration as a manager, see "Anthropic (Claude)" configured and
  active; OpenAI will appear here after session 3.
- `.env.example`: add commented `MIRA_LLM_PROVIDER` / `MIRA_LLM_PROVIDER_DIR` lines.
- Committed (`--author="Claude_Bot <claude_bot@anthropic.com>"`), PROGRESS.md updated
  (head-insert; read only the first ~40 lines).
