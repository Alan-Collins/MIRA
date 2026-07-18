# Backend AGENTS

Read the root `AGENTS.md` for the overall project model, startup commands, and repo-wide testing
workflow. This file covers backend-specific orientation and change patterns.

## Key Locations

- `backend/src/mira/server.py` wires services into `app.state`, mounts routers, and defines app
  startup/shutdown behavior.
- `backend/src/mira/orchestration/chat_service.py` is the core turn cycle for live conversation
  flows.
- `backend/src/mira/personas/registry.py` maps `conv_id` prefixes to persona kinds.
- `backend/src/mira/personas/prompt_loader.py` loads prompt templates from `backend/prompts/`.
- `backend/src/mira/ws/protocol.py` is the backend source of truth for WebSocket message shapes.
- `backend/src/mira/llm/` is the provider-agnostic LLM stack: `service.py` (`LLMService` — MIRA
  policy: provider/model-tier resolution, daily caps, usage, tool-use loop), `base.py` (internal
  Anthropic-shaped wire contract + `LLMProvider` ABC + errors), `registry.py` (provider registry +
  drop-in plugin discovery), and `providers/` (built-in `anthropic.py` / `openai.py`; the only
  modules allowed to import a vendor SDK). Add a provider via `backend/llm_providers/README.md`.

## Key Conventions

- Keep persona and pipeline prompts in `backend/prompts/`, not inline in Python code.
- When frontend and backend both depend on a WebSocket payload shape, update
  `backend/src/mira/ws/protocol.py` first and then mirror the change in
  `frontend/src/lib/protocol.ts`.
- If a router needs access to a service or repository, wire it through `app.state` in
  `server.py` and inject it via a FastAPI dependency.
- Prefer integration-style tests when practical: real SQLite and realistic execution paths are
  favored over heavy mocking.

## LLM API Rules

- Conversation personas (`student`, `pair_coder`, `mentor`, `mentor_standalone`) must use
  `cache=True` for LLM calls.
- Pipeline workers (`summarizer`, manager analytics, course-setup pipelines, exercise-content screener) must not use `cache=True`.
- If an LLM call must return structured data, pass a schema through `output_config` rather than
  relying on prompt instructions alone.

## Common Change Checklists

### Adding A Router

- Mount the router in `backend/src/mira/server.py`.
- If the router needs app services, add them to lifespan wiring and expose them through
  dependencies.
- Add or update tests in `backend/tests/` if the change affects behavior.

### Adding A Conversation Persona

- Add the `conv_id` prefix mapping in `backend/src/mira/personas/registry.py`.
- Create the corresponding prompt template in `backend/prompts/` (see `backend/prompts/CLAUDE.md`).
- Add the handling branch in `backend/src/mira/orchestration/chat_service.py`.
- Confirm any protocol or frontend surface changes are mirrored where needed.

## Testing Policy

- Add a test when introducing new backend behavior, a new module with logic, or a non-trivial
  code path.
- Update existing tests when intentionally changing established behavior.
- Skip new tests for purely cosmetic refactors, static config edits, or prompt-only changes with
  no testable code-path impact.
- Always run the full test suite after changes to check for regressions.

Run backend tests with `cd backend && uv run pytest`.
