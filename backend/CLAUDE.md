# Backend — Claude Code guidance

See the root `CLAUDE.md` for the TDD workflow, commit conventions, and architecture overview.

## Structure

`backend/src/mira/`
- `server.py` — FastAPI app, lifespan (wires all services into `app.state`), mounts routers
- `config.py` — Settings (env vars: `ANTHROPIC_API_KEY`, `JWT_SECRET`, `MIRA_LLM_PROVIDER`, DB path, prompts dir, `MIRA_ALLOWED_ORIGINS`, Docker settings)
- `rate_limit.py` — SlowAPI limiter singleton; login rate limit (10/min) + per-username exponential backoff (`auth/backoff.py`)
- `auth/` — JWT tokens (2h TTL, `token_version` revocation), bcrypt passwords, `require_auth`/`require_role` deps, user CRUD routes; `backoff.py` per-username delay state
- `ws/` — WebSocket route (`/ws`) with Origin allowlist check; connection manager (conv_id → sockets); frame dispatcher; `rate_limiter.py` per-user inter-message floor
- `orchestration/chat_service.py` — Core turn cycle: join/ownership, history fetch, persist, code run/emit, auto-greetings, auto-title, and the summarization pipeline trigger. `_dispatch_llm` resolves a `PersonaHandler` and delegates the turn; it no longer contains per-persona branches.
- `orchestration/handlers/` — one `PersonaHandler` per kind (`student`, `pair`, `broken_code`, `mentor` popup/standalone, `testout`); each owns its system prompt, tools, LLM call, and reply handling, reaching shared ChatService helpers via `DispatchContext.svc`
- `orchestration/tools/` — per-domain tool-schema constants + executor classes (`mentor.py`, `manager.py`, `pair.py`); `orchestration/streaming.py` — `ReplyStream`/`JsonReplyStream`; `orchestration/prompt_context.py` — shared system-prompt helpers
- `personas/` — `student`, `pair_coder`, `mentor`, `mentor_standalone`; `registry.py` maps conv_id prefix → persona kind; `prompt_loader.py` loads and renders `backend/prompts/**/*.md` templates (resolved by flat stem; see `backend/prompts/CLAUDE.md`)
- `exercise/` — Exercise CRUD routes; `GET /exercises/active-list?kind=` (student-facing, includes user-scoped exercises); `GET /exercises/custom-report` (manager); `Exercise` dataclass with `kind`, `mode`, `competence`, `starter_code`, `allow_student_reset`, `topics` (multi-topic text, `\n---\n` separated), `persona_names` (auto-derived from topics), `created_by_user_id`, `target_user_id`
- Sandbox file listing: what a student finds in the working directory — uploaded data files *plus* whatever `before_script` creates there. Because only a real run can reveal the generated half, `execution/sandbox_listing.py` probes the exercise's own sandbox once at **authoring** time and `exercise/sandbox_files_service.py` caches the result in `exercise_sandbox_listings` (`storage/exercise_sandbox_repository.py`), keyed by a fingerprint of the setup script + data-file hashes. Refreshed from exercise create/update, test-draft upsert, and data-file upload/delete, always best-effort: a failing script stores `status='unknown'` rather than breaking the save. Never compute it on a student turn — `ChatService` reads the cached row once at join time and renders it as the `{sandbox_files}` prompt block (`orchestration/prompt_context.py`). Predict-and-run is excluded by design: its setup is per-snippet and hidden from the student.
- `conversations/` — `GET /conversations` (list by kind), `PATCH /conversations/{conv_id}` (title rename), and `history_routes.py`: the student's own `GET /me/exercise-history` plus the manager's `GET /manager/exercise-history` multi-field search (student, free text, kind, module, date range, `include_unprocessed`). `conv_id` there is an exact **lookup**, not a filter — it ignores every other argument *and* the baseline predicates, because an id shared outside the app is usually shared because that session failed, and filtering it the ordinary way returns nothing in the one case the search is for
- `course/` — course-run/module/objective/material CRUD (`routes.py`), coverage/publish gate, indexing + objective-extraction pipelines, and the **AI module review** feature (design in `.scratch/module_review/design.md`): `module_review_service.py` (first background-spawn + poll pipeline; runs deterministic + aggregated checks then one `exercise_evidence` LLM call per exercise), `module_review_export.py` (pure markdown renderer), `module_review_fixes.py` (precondition-validated one-click fix registry), `module_review_fingerprint.py` (suppression identity). Its REST surface lives in the "Module reviews" section of `routes.py`, manager-gated
- `manager/` — `config_routes.py` (system config key-value store), `runner_image_routes.py` (`/manager/runner-images`: CRUD plus spawn-and-poll build — `POST /build` returns 202, the client polls `/build-log?since=<offset>`, and `POST /cancel` releases a row stuck in `building` — 404 when the image is unknown, 409 when it is not building; `/selectable` returns only ready images, since offering a draft would silently fall back to the default at run time), `stats_routes.py` (usage summary + per-user detail), `user_routes.py` (role + preferred_name updates), `analytics_routes.py` + `analytics_service.py` (manager analytics surface, computed deterministically from learning-evidence/state tables — no manager-only LLM pass). **Learning tables must go through `report_rules.py`** (best status per criterion, demonstrated all/some/none, criterion progress, open misconceptions, the report-side regression rule) rather than reading `student_objective_states.current_status`: that stored status lets an open misconception replace the criterion roll-up and records same-session mastery-then-misconception as a regression, which is how a student who demonstrated an idea and surfaced a misconception came to be reported as "No mastery". The stored state is left as it is because My Skills and the mentor brief read it
- `summarization/summarizer.py` — Post-session pipeline worker: extracts structured learning evidence into `learning_evidence_events` and writes a Markdown debug summary into `session_summaries`
- `storage/` — `sqlite.py` (async SQLite repo), `schema.sql` (auto-created on first connect), `runner_image_repository.py` (manager-supplied sandbox images; MIRA owns the tag, so a manager supplies a *slug* and can never point the runner at an arbitrary registry image), `exercise_repository.py`, `config_repository.py`, `profile_repository.py` (session summaries), `evidence_repository.py` (learning evidence events + objective states), `usage_repository.py` (per-user token tracking, keyed by the student's *local* usage date and a `batch` flag), `module_review_repository.py` (reviews, findings, per-module suppressions)
- `llm/` — provider-agnostic LLM stack (`base`, `service`, `registry`, `providers/`, `pricing`). `base.py` defines the internal wire contract (`LLMRequest`/`LLMResponse`/`LLMUsage` dataclasses, Anthropic-shaped), the `LLMProvider` ABC (incl. the `MODEL_TIERS` map + `model_for_tier`/`tier_models` quality-tier resolution), and the MIRA-level errors (`LLMProviderError`, `SpendLimitExceededError`, `MaxTokensExceededError`). `service.py` — `LLMService`, injected everywhere as `llm`: MIRA policy only (per-call provider resolution from system config `llm_provider`; model resolution from the deployment-wide `llm_model_tier` via the active provider — the service holds no model pin of its own; spend-limit enforcement + per-user usage tracking, including `record_batch_usage` for results that land hours later; tool-use loop cap; `complete_with_tools()` runs the tool-use loop — call → execute tools → repeat until text response; both methods accept `cache=True` and `user_id`). `registry.py` — `ProviderRegistry` + `@register_provider` decorator + drop-in discovery (`load_external_providers` scans `MIRA_LLM_PROVIDER_DIR`, skipping `_`-prefixed files). `providers/anthropic.py` — `AnthropicProvider`, the **only** module allowed to `import anthropic`: translates a request to the SDK, places the explicit ephemeral `cache_control` breakpoints on the system prefix and second-to-last message when `cache=True`, streams, and wraps `anthropic.APIError` in `LLMProviderError`. `providers/openai.py` — built-in `OpenAIProvider` (Chat Completions translation), scoped to **self-hosted / OpenAI-compatible local servers** (vLLM/Ollama/LiteLLM/gateways): display name "OpenAI-compatible (local / self-hosted)", `is_configured()` gates on `LOCAL_LLM_BASE_URL` (not a key), model named via `LOCAL_LLM_MODEL`, no hardcoded tier map. It sends **no** `reasoning_effort` — the former gpt-5.6-only `reasoning_effort="none"` tool hack was removed because gpt-5.6-terra rejects tools *with* it (a dead end), so real OpenAI gpt cannot be served here; use the Responses provider for that. `providers/openai_responses.py` — built-in `OpenAIResponsesProvider` (name `openai_responses`, display name **"OpenAI"**, the `/v1/responses` API; targets real OpenAI, where a reasoning model can call function tools *and* reason at once). Configured by `OPENAI_API_KEY` (optionally `OPENAI_BASE_URL` for a proxy that implements `/v1/responses`, or an Azure OpenAI/AI Foundry resource endpoint). Batch can address a **separate deployment**: `MIRA_OPENAI_BATCH_MODEL` (plus `OPENAI_BATCH_BASE_URL` / `OPENAI_BATCH_API_KEY` for a different resource) — Azure refuses a real-time deployment SKU for batch jobs, so the batch path needs its own `*Batch`-SKU deployment of the same model; unset everywhere, batch is identical to the live path, as on real OpenAI; owns the gpt-5.6 tier map (`gpt-5.6-luna`/`terra`/`sol`). Stateless: `store:false`, no `previous_response_id`, no hosted tools (web_search/code_interpreter/…), reasoning items discarded; maps `reasoning_effort`→`reasoning.effort` and `output_config`→`text.format`. The two OpenAI providers share pure translation helpers in `providers/_openai_shared.py`. `pricing.py` — the deployment's manager-set rate card (`Prices`, `load_prices`): eight per-MTok figures, standard and batch, applied to **every** model. There is deliberately no per-model table — prices move, and one compiled into the source can only be corrected by someone with deployment access. Additional providers drop into `providers/` (built-ins) or the external plugin dir — see `backend/llm_providers/README.md`.
- `execution/docker_runner.py` — Docker-based Python/Bash code runner: one throwaway container per run, network-disabled, memory/CPU/PID limited, runs as nobody, `entrypoint=[]`; 12 s timeout. Concurrency is an `asyncio.Semaphore` (`MIRA_DOCKER_MAX_CONCURRENT`). **There is no pre-warmed pool** — measured against a real daemon, `containers.create` is ~20 ms of a ~236 ms run and flat across image size (the expensive half is `start` + interpreter boot, which a pool of *created* containers never avoided), so it was removed rather than replicated per image. The image is chosen **per call** (`run(..., image=...)`).
- `execution/resource_report.py` — `build_resource_report`: turns a run's measured cost (`RunResult.peak_mem_mb` / `duration_ms` / `oom_killed`, populated only under `run(..., collect_metrics=True)`) into the manager-facing verdict returned by the authoring diagnostics. Warns past `RESOURCE_WARN_RATIO` (90%) of the memory cap or timeout, naming the setting to raise. OOM is `oom_killed or exit 137` — neither signal alone is dependable, since a killed *child* can leave the container exiting 0 while a container torn down early loses its state entirely
- `execution/image_build.py` — `ImageBuildService`: builds a manager's Dockerfile to a **staging tag** (`mira-runner-<slug>:building`), smoke-tests the staged image (python3 + bash + every declared package, at the image's own memory limit), and promotes to the live tag only on success — so a failed rebuild can never break live exercises. Also `validate_dockerfile(text, *, staged_files=None)` — the context is a tar MIRA composes (Dockerfile + the image's attached files), so a `COPY`/`ADD` source must name an attachment. `staged_files` is passed at **build** time only; at create/save it is `None` and the check is deferred, because files attach to a saved image and judging the COPY earlier deadlocks the flow. Sources that no attachment could satisfy (absolute, `../`) are rejected either way, and `COPY --from=<stage|image>` / `ADD <url>` are always fine since neither reads the context. Also `parse_packages_from_dockerfile` (pip only, and an editable *suggestion* for the manager, never ground truth — the tags are import-checked by the smoke test, so an apt package seeded there would fail its own build), and `reconcile()` at startup, which flags images the daemon has lost and **never rebuilds** them (a 404 usually means Docker is wedged). A build lives only in the process that spawned it, so `reconcile()` also **fails any row still marked `building`**: one that survives a restart is an orphan, and left alone it is permanent — the log poll never reports a terminal state and `build()` refuses to start a replacement, stranding the image with no in-app way out (this is what a `--reload` restart during a build produced). `cancel(image_id)` is the manual counterpart, for a live build *or* an orphan: it settles the row itself rather than waiting for the build to acknowledge — a long `RUN` step emits nothing for minutes, and the worker only sees the `threading.Event` between chunks — so every downstream terminal write checks the flag and stays quiet, and a build that finishes mid-cancel is discarded rather than promoted. **Builds shell out to the `docker` CLI** (`_build_with_cli`: `docker build --progress=plain -t <staging> [--platform p] -`, with MIRA's context tar piped to stdin and stderr folded into stdout, since BuildKit writes its whole progress stream there). This is the only route to **BuildKit** — docker-py cannot drive it at all, since a BuildKit build needs a session the SDK does not implement. It matters because the classic builder honours `FROM --platform` only when it has to *pull*: if the tag is already in the local store it silently uses whatever architecture is cached. That produced an image whose final stage was arm64 while its `COPY --from` binaries were amd64 — it built cleanly, passed the smoke test, and every bundled tool died on a student's first invocation. The context still never touches the host filesystem; `docker build -` reads the same in-memory tar. `_build_with_sdk` (the old `client.api.build` path) remains as a **fallback for a deployment with no docker binary on PATH**, and says so in the build log.

Platform resolution, most specific first: the image's own **`platform` field** → the Dockerfile's own `FROM --platform=` (`dockerfile_declares_platform`; MIRA then passes nothing, because a build-wide platform that disagrees with a per-stage one makes the classic builder reject `COPY --from=<stage>`) → matching the **default image's** platform, which exists so an arm64 host with an amd64 `mira-runner:1` base does not fail with an opaque "no match for platform in manifest". The choice is always written to the build log — it used to be a silent pin, which produced platform errors naming an architecture the manager's Dockerfile never mentions. When (and only when) the platform is **explicitly declared**, `_architecture_mismatch` checks the built image's `Os/Architecture` against it and fails the build, because that failure is otherwise invisible until a student hits it. Builds also deliberately do **not** pass `pull=True`, which hangs on a base image that only exists locally.

`_run_tool_checks` runs the image's manager-supplied `tool_checks` — whole shell commands (`blastn -version`), because version flags are not uniform — in the staged image, failing the smoke test on any non-zero exit and logging what each printed. The `packages` list is Python-only and proved by import, which says nothing about a CLI tool: a wrong-architecture binary is present, executable, and unusable. Builds call the **low-level `client.api.build(..., decode=True)`**, never `client.images.build`: the high-level helper tees the daemon's stream and drains it to completion before returning, so the log panel stayed empty for the whole build and then filled at once, and a *failed* build (it raises on the first error chunk with the output attached to the exception) lost every step that led to the failure. The image-id extraction the helper did for us is done inline instead, from the `aux` chunk or the `Successfully built` line. `_StreamRenderer` collapses a layer pull's per-tick `status` chunks to one line per phase — the CLI redraws one line in place, a log panel cannot
- `execution/image_files.py` — `RunnerImageFileStore`: bytes for the files staged into an image's build context, on disk under `<runner_image_files_dir>/<image_id>/<filename>` with metadata in `runner_image_files` (`storage/runner_image_file_repository.py`). Deliberately parallel to `ExerciseFileStore` — same problem at a different point in the lifecycle (build time vs run time). `sanitize_context_filename` is stricter than the exercise rule in one place: `Dockerfile`/`.dockerignore` are reserved, because an attachment of that name would shadow the Dockerfile entry the builder writes into the very same tar. Attaching or removing a file calls `RunnerImageRepository.mark_needs_rebuild` — files are build inputs, so changing them stales the tag exactly as a Dockerfile edit does
- `usage/` — student spend accounting: `periods.py` (usage timezone, local usage date, day/week boundaries, half-up percentage), `spend_limit.py` (the limit config + `compute_period_spend`, the one answer both enforcement and the student widget use), `routes.py` (`GET /me/usage`). See "Student spend limits" below
- `ui_state/` — `GET /me/ui-state`, `PUT /me/ui-state/{key}`: small per-user UI flags in
  `user_ui_state` (`storage/ui_state_repository.py`). First consumer is the per-exercise-kind
  intro window, which must appear on a student's *first* session of a kind and never again —
  localStorage cannot answer that (a lab machine or a second browser re-nags, and nothing can
  reset it centrally). Generic key/value on purpose, so the next onboarding flag needs no
  migration; client-writable, hence the key pattern and value-length limits on the route
- `playground/` — the code playground's own state, since it is the one session with **no
  exercise** to inherit a sandbox from. `file_service.py` is a per-user scratch directory
  (`<playground_files_dir>/<user_id>/<filename>`) mounted into `/sandbox/data` on that manager's
  runs, keyed on `users.id` rather than the conversation (the playground conv_id is re-minted
  whenever the stored one goes missing, orphaning anything keyed on it). Deliberately **table-free**
  — the exercise store keeps a row per file because its sha256 fingerprints the cached sandbox
  listing, and the playground caches no listing — so the directory is the whole record. `routes.py`
  is manager-only upload/list/delete under `/manager/playground/files`, plus
  `POST /load-from-exercise/{id}`, which copies an exercise's data files in and returns its
  `before_script` (one call fills both halves of the sidebar). The setup script itself is **not**
  stored here: it travels on the run frame as a playground-only `CodePayload.before_script` and is
  dropped server-side for every other kind, where the exercise is the authority — honouring a
  client's would let a hand-rolled one overwrite an exercise's mounted files or replace the
  bytecode tool an `ai_assisted_dev` session installs. A playground setup script that fails prints
  its own stderr in the terminal instead of the student-facing "report this to your instructor"
  notice: here the manager *is* the instructor, and debugging it is the point. `mem_limit_mb` /
  `timeout_s` ride along the same way, bounded to the range the exercise form accepts and applied
  *after* the image's own floor (an override beats a default). The playground is also the only
  session that runs with `collect_metrics=True`, printing `format_resource_lines`
  (`execution/resource_report.py`) after every run: the numbers are for the person watching, who
  is deciding what limits an exercise should carry, and instrumenting every student run to tell
  nobody would be waste
- `export/` — ZIP builder; `GET /export/me` (own data), `GET /export/all` (manager, all users)

Outside `src/mira/`, `backend/evals/` holds the two model assessments — the exercise
personas and the summarizer. They import the real package (prompt loader, tool schemas,
provider layer), so an app-side change can invalidate an instrument silently; their free,
offline half therefore runs with the backend suite as `tests/test_evals.py`. **Every eval
command that calls a model is hand-invoked and costs money — never start one unprompted.**
See `backend/evals/CLAUDE.md`.

## Adding a new router

Mount it in `server.py`. If the router needs a service reference (e.g., a DB repo), wire it
through `app.state` in the lifespan function and inject via a FastAPI dependency.

## Adding a new conversation persona

Touch points (the per-persona turn flow now lives in its own handler class, not a
branch in `chat_service.py`):
1. Add the prefix pattern in `personas/registry.py` → `kind_for_conv_id()`
2. Create a prompt file under `backend/prompts/` (see `backend/prompts/CLAUDE.md`)
3. Add a `Persona` builder (`personas/<kind>.py`) and register it (kind → Persona)
   in `build_default_registry()`
4. Add a `PersonaHandler` subclass in `orchestration/handlers/<kind>.py` that owns
   the whole turn (build system prompt, pick tools, call the LLM with a
   `ReplyStream`/`JsonReplyStream` bridge, handle the reply), and register it (kind →
   handler) in `build_persona_handlers()`. `ChatService._dispatch_llm` resolves and
   delegates to it automatically — no ChatService edit needed.
5. If the persona has tools, add the schema dicts + an executor class in
   `orchestration/tools/<domain>.py` and offer them from the handler.

Task-specific prompt guidance that only applies in some sessions should be a
`<!--section:KEY-->` block in the prompt file (not always-on prose), with the `KEY` derived at the
render site from session-stable signals and passed via `loader.render(..., sections=...)`. See
`backend/prompts/CLAUDE.md` → "Conditional content".

`conv_id` prefix convention (from `registry.py` `kind_for_conv_id()`):
- `office_hours*` → student persona
- `mentor-standalone*` → mentor_standalone persona
- `mentor*` → mentor persona (checked after `mentor-standalone`)
- `pair*` → pair_coder persona
- `broken-code*` → broken_code persona
- `testout*` → testout (assessor) persona

## Testing Policy

- **Add a test** when you add a new function, class, or module with testable behavior, or a non-trivial code path.
- **Update existing tests** when you deliberately change the behavior of already-tested code.
- **Do not add a test** when the change is cosmetic, a silent structural refactor, or the file has no testable logic (config, prompt templates, migrations).

Tests live in `backend/tests/`, named `test_<module>.py`. Conventions:
- `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`)
- Descriptive test names: `test_<what>_<outcome>`
- Custom hand-written mocks over `unittest.mock`
- Integration tests preferred (real SQLite, real subprocesses); avoid heavy mocking
- Cover error/negative cases alongside the happy path
- Run with: `cd backend && uv run pytest`

## LLM API Conventions

### Prompt caching

All **conversation personas** (`student`, `pair_coder`, `mentor`, `mentor_standalone`) **must**
pass `cache=True` to `LLMService.complete()` or `complete_with_tools()`. Conversation
message lists grow with each turn, making them the primary beneficiaries of caching.

**Pipeline workers** (summarizer, course-setup pipelines) **must not** use `cache=True` — the
5-minute TTL is unlikely to yield savings at current usage levels.

**OpenAI usage semantics (both providers).** OpenAI reports an input total that is *inclusive* of
cached tokens (`usage.input_tokens` on Responses, `usage.prompt_tokens` on Chat Completions),
whereas MIRA's internal `LLMUsage` follows Anthropic's convention where `input_tokens`,
`cache_read_input_tokens` and `cache_creation_input_tokens` are **disjoint**. Both providers
therefore subtract the cached half through `providers/_openai_shared.py` `build_usage()`. Skipping
that subtraction bills every cached token twice — once at the full input rate and again at the
cached rate — which inflated the spend-limit draw and the manager spend estimate ~11x at a realistic
hit rate. **Historical caveat:** `llm_usage` rows written for OpenAI models *before* this fix
overstate `input_tokens` and spend; they were deliberately left unmigrated.

`LLMUsage.reasoning_tokens` is a **subset** of `output_tokens` (providers bill reasoning as
output), never an addition. It is logged, not stored, and should read 0 while the reasoning pin
holds — it is the cheapest check that the pin is working.

`cache=True` is now a **provider hint**, not an API detail: `LLMService` passes it through on the
`LLMRequest`, and each provider decides what to do with it. Providers without explicit prompt-cache
control (OpenAI, most in-house APIs) ignore it and rely on automatic prefix caching. The Anthropic
implementation lives in `providers/anthropic.py`: rather than a top-level `cache_control` (which
auto-anchors the one breakpoint on the volatile final turn, so tool turns blow it away) it places
two explicit breakpoints — on the last `system` block (caches the static `tools + system` prefix)
and on the second-to-last message (incremental conversation caching that skips the volatile last
user turn carrying `<session_context>`); see `_system_with_cache` / `_messages_with_cache` there.

The persisted-tool-cycle replay rationale is **provider-independent**: replaying identical prefixes
is what makes caching pay off on Anthropic *and* OpenAI (and any prefix-caching API) alike. So the
rule stands regardless of provider — conversation personas pass `cache=True`, pipeline workers
don't. To keep those prefixes byte-identical across turns, `complete_with_tools` surfaces each tool
exchange via `on_tool_cycle`, and the handlers persist it as hidden `content_json` rows
(`persist_tool_cycle`) that `_history_entry` replays. If the signatures change, keep both the
provider cache handling and the structured tool-turn persistence.

### Student spend limits

A student's budget is **one dollar figure per day or per week** (config
`student_spend_limit_usd` / `student_spend_limit_period`, 0 = unlimited), priced from the
manager's own rate card in System Configuration → "Token Pricing & Spend Limit". It replaced a
pair of daily token caps: two token budgets can only ever be reached one at a time, so an
output-heavy exercise stopped a student well below the dollar figure the caps were derived from.
The old `daily_input_token_cap` / `daily_output_token_cap` / `cap_cache_*_weight` keys are inert —
nothing reads them, and the manager UI hides them.

`usage/spend_limit.py` `compute_period_spend` is the **single** answer to "how much has this
student spent this period". `LLMService._is_over_spend_limit` and the student's `GET /me/usage`
widget both call it, so the bar a student sees and the check that refuses their turn cannot
disagree.

`usage/periods.py` owns when a period rolls over. `llm_usage.date` is a **local** calendar date in
the deployment's usage timezone (`usage_timezone`, defaulting to the published course run's own
zone, then UTC) — not a UTC date. A row is the finest grain the table has, so a non-UTC midnight
would otherwise cut through one; the boundary is therefore decided at *record* time. A week starts
Monday 00:00 local. Rows written before this shipped carry UTC dates, so one period spanning the
change is off by a few hours at one boundary.

`llm_usage.batch` marks tokens billed through a provider's batch API, and is part of the primary
key: a batched call and a live one sharing (user, date, model, label) must not upsert into one row
and be priced at a single rate. Batch results arrive hours later in a different process, so
`submit_batch` records who to bill in `llm_batch_jobs.item_meta_json`, and the poller bills
**after** the write-back succeeds — a retried job re-applies every item, so billing earlier would
charge the same tokens twice.

### Structured output

Whenever an LLM call must return a specific format (JSON, schema-constrained), pass the schema
via the `output_config` parameter — do **not** rely on prompt instructions alone. `output_config`
stays in MIRA's internal, **Anthropic-shaped** format (`{"format": {"type": "json_schema",
"schema": {...}}}`); the active provider translates it (the Anthropic provider passes it through;
`providers/openai.py` maps it to `response_format`). See `backend/src/mira/personas/pair_coder.py`
`RESPONSE_OUTPUT_CONFIG` for a reference example.
Docs: https://platform.claude.com/docs/en/build-with-claude/structured-outputs

**Strict-mode caveat (session 3):** OpenAI's *strict* json_schema mode requires
`additionalProperties: false`, every property required at every level, and forbids keywords like
`minLength` (which MIRA's summarizer schema uses). The built-in OpenAI provider therefore ships
**non-strict** on purpose — do not edit persona schemas to chase strict mode.

### Model selection (quality tiers)

MIRA does **not** select models per persona or per call. A manager picks **one deployment-wide
quality tier** — `fast` / `balanced` / `best` — in SystemConfigView → "Model quality" (config key
`llm_model_tier`, default `balanced`). `LLMService` resolves that tier against the **active
provider's** `MODEL_TIERS` map (`_resolve_tier` → `provider.model_for_tier`) to a concrete model
id, and every LLM call — live personas *and* background pipelines — uses it. The former per-persona
/ per-pipeline `*_model` config keys (`student_model`, `pair_coder_model`, …) are **gone**; any
stale rows left in an existing DB are inert (no code reads them). Provider `MODEL_TIERS` maps live
in `providers/{anthropic,openai,openai_responses}.py`; the resolution logic is in `llm/base.py`
(`model_for_tier` / `tier_models`) and `llm/service.py` (`_resolve_model`).

An **exact-model pin** is always **provider-scoped**: each provider reads its own env var in
`create()` (`MIRA_ANTHROPIC_MODEL` / `MIRA_OPENAI_MODEL` / `LOCAL_LLM_MODEL`) into
`self._model_pin`, which `model_for_tier` returns for every tier while that provider is active,
and which is ignored while another one is. There is deliberately **no** deployment-wide model
setting — the old `MIRA_MODEL` was removed because it outlived an in-app provider switch and sent
one vendor's model id to another's API (400 `model_not_found`); `server.py` warns at startup if it
is still set in the environment.

**Reasoning effort is pinned OFF deployment-wide** and has no UI control. Measured on MIRA's
personas, reasoning did not improve answer quality — within-turn work is light, and the across-turn
gains came from the personas' scratchpad, not model thinking — so every call sends
`reasoning.effort: "none"`, which is cheaper and faster. Note `"none"` is **not** the same as
omitting the param: with no reasoning field a gpt-5.6 model still reasons, so the pin has to send
the level explicitly.

The mechanism is `REASONING_EFFORT_ENABLED` / `PINNED_REASONING_EFFORT` in `llm/base.py`, read via
`pinned_reasoning_effort()`. While the flag is `False`, `LLMService._resolve_reasoning_effort`
returns the pinned level and **ignores the `llm_reasoning_effort` config row entirely** — a value
saved before the control was withdrawn must not be able to switch reasoning back on with no UI to
turn it off. To reactivate: flip the flag and restore the selector in `SystemConfigView.tsx` (the
backend still reports levels and per-provider support, so no other backend change is needed).

The dormant config path stays fully tested (see the `reasoning_enabled` fixture in
`tests/test_llm_service.py`). `REASONING_EFFORT_LEVELS` mirrors what gpt-5.6 actually accepts —
`none`/`low`/`medium`/`high`/`xhigh`/`max`. **`minimal` is not a valid level** on that family (it
returns a 400) and was removed; do not re-add it.

Each provider still declares `LLMProvider.SUPPORTS_REASONING_EFFORT` (default `False`, `True` only
on `OpenAIResponsesProvider`), flowing through `ProviderInfo` → `GET /manager/llm/providers` for
when the control returns.

### Batch (deferred) LLM work

Batch trades latency for a large provider discount. It is an **opt-in provider capability**:
`LLMProvider.SUPPORTS_BATCH` plus `submit_batch()` / `poll_batch()` (`llm/base.py`). The two methods
are deliberately *not* abstract — a provider without a batch API is still a complete provider — but
they raise `BatchNotSupportedError` rather than no-op, because a caller that believes it queued work
which was silently dropped would leave that work undone forever. Only `OpenAIResponsesProvider`
implements it today.

**Nothing a student waits on may go through batch.** The completion window is contractually 24h even
when typical turnaround is minutes.

Pieces:
- `LLMService.submit_batch(kind=, items=, payload=)` — builds each item's `LLMRequest` through the
  *same* provider/model/reasoning resolution a live call uses, so a batched turn is byte-identical
  to the live one it replaces, then records the job. `batch_supported()` gates call sites.
- `storage/batch_repository.py` — `llm_batch_jobs`, one row per submitted batch keyed by the
  **provider's own batch id** so polling survives a restart. Owns the turnaround statistics
  (median/p90/max per kind, nearest-rank percentiles).
- `orchestration/batch_poller.py` — polls open jobs and routes results to a per-`kind` handler.
  A job stays open until its results are **applied**, not merely until the provider finishes, so a
  crash mid-write-back retries instead of losing results; a batch that can never produce results
  (failed/expired, or a `kind` with no registered handler) is closed out rather than retried forever.
- `summarization/batch_handler.py` — the `session_summary` handler.

Session summaries are the one wired pipeline, behind the **`batch_session_summaries` config key
(default **on**, toggled in System Configuration → "Batch session summaries")**. The toggle is
inert where the provider has no batch API, and the UI disables it there off `supports_batch` from
`GET /manager/llm/providers` rather than offering a switch that silently changes nothing. A queued
session deliberately does not advance its `last_summarized_message_id` watermark and does not reach
`pipeline_status='complete'`; only the handler's successful write-back does both.
`pipeline_status='queued'` is the new state, and unlike `'running'` it is **not** reset at startup —
the batch is still out there.

A batch that dies (expired/rejected) **parks** every session it covered rather than releasing them
to the sweep: it will die the same way on resubmission, and an automatic re-queue of a
provider-side failure is a loop with no exit.

### Summarisation failures are parked, never auto-retried

`pipeline_status='failed'` is **terminal**. The sweep excludes it, `pipeline_error` /
`pipeline_attempts` record what happened, and only a manager (`POST
/manager/stats/summarisation-failures/{conv_id}/retry`) releases a session for one further attempt.

This is not a tuning choice, and **do not add a backoff ladder**. The sweep selects on the
watermark, so before this a deterministic failure — context overflow, an unparseable evidence
response — re-fired every 30 seconds forever, and where the failure came after a billed response
each attempt was charged to the *student's* spend limit until it emptied and locked them out for
the rest of the period. The provider SDKs already retry transport failures internally
(`max_retries=2` by default, and MIRA adds none), so anything reaching this layer has had its
retries: it either needs a human or cannot succeed at all.

Two carve-outs:
- **`deferred_cap`** is a deferral, not a failure — rejected pre-flight at no cost, clears itself at
  the spend-period rollover. It stays on the automatic path and must never reach the manager queue.
- **Stale `'running'`** at startup resets to NULL, not `'failed'`: a restart mid-summarisation is
  not a summarisation failure, and parking those would strand them behind a manual retry.

The sweep's candidate window (`list_sessions_with_unsummarised_messages`) excludes live sockets in
SQL and drains **oldest-first**. Both matter: connected sessions selected into a capped window and
skipped in Python let a cohort chatting at once starve a finished session out of the sweep
entirely, and newest-first ordering put the least-ready sessions at the front.

To add another pipeline: build its request via `prepare_*`-style split (see the summarizer's
`prepare_evidence_call` / `finalize_evidence`), keep the payload **serialisable** — it must survive a
restart and be reconstitutable hours later with no live state — and register a handler in
`server.py`'s `BatchPollerService` wiring.

## Adding an LLM provider

Built-in providers live in `llm/providers/` and register via `@register_provider` on import of
`mira.llm.providers`. A deployment adds its own without touching core code by dropping a `*.py`
file into `MIRA_LLM_PROVIDER_DIR` (default `backend/llm_providers/`), scanned once at startup.
Touch points to implement a provider:
1. Subclass `LLMProvider` (`llm/base.py`): set `name` / `display_name` / `default_model` /
   `MODEL_TIERS`, and implement `is_configured()` / `create()` (env-only key handling) plus
   `generate(request, on_delta=...)` — one turn, translating MIRA's internal (Anthropic-shaped)
   `LLMRequest` ⇄ the vendor API and back to an `LLMResponse`. Never loop over tools (the loop is
   `LLMService`'s); raise `LLMProviderError` for transport failures.
2. Decorate the class with `@register_provider`.
3. For a built-in, add the module under `llm/providers/` and ensure it's imported by
   `llm/providers/__init__.py`; for a deployment plugin, drop it in `MIRA_LLM_PROVIDER_DIR`.

The full contract — message/tool/response JSON shapes, streaming rules, usage accounting, the
strict-output caveat, and git hygiene — is documented for plugin authors in
`backend/llm_providers/README.md`, with a runnable skeleton in
`backend/llm_providers/_example_provider.py`. `providers/openai.py` is the reference translation.

## Key Conventions

- AI persona configs go in dedicated prompt files (`backend/prompts/`), not inline in code
- Code execution uses Docker (`execution/docker_runner.py`), one throwaway container per run, no pre-warmed pool
- **Runner images**: exercises can run in manager-supplied images. The chain is section → module → exercise, resolved at **authoring** time and copied down onto the exercise row (the `language` precedent) — never walked on a student's turn, so editing a module's image cannot silently re-point exercises already validated against a different one. `course/runner_image_defaults.py` computes what to copy; `POST /courses/{run}/modules/{id}/apply-image` is the explicit, previewable sweep that re-images a module's exercises. `build_run_kwargs` (`exercise/file_service.py`) resolves the tag and the image's memory floor, so every execution path downstream of it lands in the right image. Memory resolves exercise override > image floor > global default. Anything unbuilt or missing falls back to the default rather than failing the run
