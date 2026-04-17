# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Application

```bash
# Backend
cd backend
cp .env.example .env          # set ANTHROPIC_API_KEY
uv sync
uv run uvicorn aibil.server:app --host localhost --port 8765 --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev                   # Vite dev server on http://localhost:5173
```

Dependencies: `uv` for Python (`backend/`), `npm` for Node (`frontend/`). Tests: `cd backend && uv run pytest` / `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`.

## Architecture

AIBiL Learn is an educational web app where students practice CS concepts by interacting with AI personas in role-playing scenarios. A FastAPI/uvicorn backend mediates between the React frontend and the Claude API over WebSocket.

### Communication Flow

Browser (React/Vite) <-> WebSocket (`/ws`) <-> FastAPI backend <-> Claude API (async anthropic SDK)

Messages are JSON objects over WebSocket defined in `backend/src/aibil/ws/protocol.py` (pydantic) and mirrored in `frontend/src/lib/protocol.ts` (TypeScript discriminated unions). Session routing uses `conv_id`; supervisor sessions carry a `parent_conv_id` FK linking them to their parent main session. Conversation history is persisted in SQLite and replayed to the client on reconnect via `history_snapshot`.

### Structure

`backend/src/aibil/` — FastAPI app, WS handler, personas, LLM client, subprocess runner, SQLite storage, orchestration layer.
`frontend/src/` — React 19 + Vite + TypeScript; three-panel layout (code/diff, terminal, chat) with a popup supervisor chat window.

### Learning Profile Markers

Prompt templates in `docs/prompts/` (`summarize_session.md`, `merge_persona.md`, `merge_unified.md`) use markers like `[MASTERED]`, `[PARTIAL: ...]`, `[MISCONCEPTION: ...]`, `[INTRODUCED]`, `[REGRESSION]`, `[ANCHOR: ...]`, `[PERSONA_ERROR: ...]`, `[USER_ERROR: ...]`, etc. All three templates depend on these markers — do not change marker names or format without updating all three.

## Design Roadmap

Only the TA office hours scenario is implemented. The full application includes:

- **User components**: TA office hours, pair coding, supervisor standalone chat
- **Manager components**: exercise configuration, system-wide settings, reporting/statistics
- **Infrastructure**: user authentication, manager/user roles, Docker-based code execution
- **Learning profile pipeline**: summarize session → merge into per-persona profile → merge into unified cross-persona profile. Prompt templates are in `docs/prompts/`.

See `docs/plan.md` for the full design spec and `docs/open_questions.md` for unsettled design choices.

## Testing Policy

When making code changes to `backend/`:

- **Add a test** when you add a new function, class, or module with testable behavior, or when you add a non-trivial code path.
- **Update existing tests** when you deliberately change the behavior of already-tested code.
- **Do not add a test** when:
  - The change is cosmetic (formatting, comments, renaming without behavior change)
  - The change is silent/structural (internal refactor where external behavior is unchanged)
  - The changed file has no testable logic (config, prompt templates, migrations)

Tests live in `backend/tests/`, named `test_<module>.py`. Follow existing conventions:
- `pytest` + `pytest-asyncio` (`asyncio_mode = "auto"`)
- Descriptive test names: `test_<what>_<outcome>`
- Custom hand-written mocks over `unittest.mock`
- Integration tests preferred (real SQLite, real subprocesses); avoid heavy mocking
- Cover error/negative cases alongside the happy path
- Run with: `cd backend && uv run pytest`

When making code changes to `frontend/`:

- **Add a test** when you add a new hook, utility function, or component with non-trivial logic.
- **Update existing tests** when you deliberately change the behavior of already-tested code.
- **Do not add a test** when:
  - The change is cosmetic (formatting, comments, renaming without behavior change)
  - The changed file is a style/CSS file or type-only declaration
  - The changed file has no testable logic (config, vite.config.ts, index.html)

Tests live alongside source files as `<module>.test.ts(x)`. Shared utilities are in `frontend/src/test/` (setup, MockWebSocket, fixtures). Follow existing conventions:
- Vitest + `@testing-library/react` + `@testing-library/user-event`
- Descriptive test names matching the `describe/it` pattern already in use
- Avoid mocking except where necessary (WebSocket and `convId` in hook tests); integration tests preferred
- Cover error/negative cases alongside the happy path
- Run with: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Key Conventions

- AI persona configs go in dedicated prompt files (`docs/prompts/`), not inline in code
- All user-facing interfaces use WebSocket messaging
- Code execution must run in Docker containers, not on the host
