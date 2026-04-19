# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Working Protocol

- Maintain a PROGRESS.md file tracking: completed tasks ✅, current task 🔄, next tasks 📋
- Update it before every stopping point
- Never consider a session complete without updating this file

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

**Prompt template changes require a backend restart.** `--reload` only watches `.py` files. `PromptLoader` caches each `docs/prompts/*.md` file at first access, so edits to prompt templates are not picked up by a running process — restart the backend manually after any template change.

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

Only the TA office hours scenario is implemented. The full application is described in `docs/Roadmap.md` and includes:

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

## TDD Workflow

When a code change is requested, follow this sequence:

1. **Write tests first.** Before touching implementation code, identify the behavior the change must produce and write one or more tests that assert it. Place tests according to the conventions in *Testing Policy* above.

2. **Confirm tests fail (red).** Run only the new/affected tests and verify they fail with the current code. If a test passes before any implementation change, it is not testing the right thing — revise it.
   - Backend: `cd backend && uv run pytest path/to/test_file.py::test_name`
   - Frontend: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- path/to/file.test.ts`

3. **Implement the change (green).** Make the minimal code change needed to satisfy the tests.

4. **Confirm tests pass.** Re-run the same tests. If they pass, also run the full suite to check for regressions.
   - Backend: `cd backend && uv run pytest`
   - Frontend: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

5. **If tests still fail after implementation**, diagnose before continuing:
   - If the test assertion is wrong or tests the wrong thing, fix the test and restart from step 2.
   - If the implementation is incomplete or flawed, fix the implementation and re-run.
   - If the root cause is unclear after one round of debugging, stop and ask the user for guidance rather than guessing further.

### Timing-dependent and async bugs

When the bug involves a race condition, effect re-firing, or timing-sensitive async behavior, the standard red/green cycle still applies but the test requires extra steps to be deterministic:

- **Control external state explicitly.** Mock `WebSocket.readyState`, fake timers (`vi.useFakeTimers()`), or stub async dependencies so the test does not depend on real I/O timing.
- **Assert intermediate behavior, not just final state.** A race condition that manifests visually often leaves no trace in final rendered state — assert call counts (e.g., how many times `send` was called) or intermediate state transitions instead.
- **If the bug only reproduces end-to-end**, write the unit test to pin the invariant closest to the root cause (e.g., "join is sent exactly once per connection") and add a note that a Playwright integration test may be needed to catch regressions at the UI level.
- **If a test passes before any implementation change**, it is not isolating the race — add explicit synchronization (flush promises, advance timers) or tighten the assertion.

## Commit Conventions

Always commit with `--author="Claude_Bot <claude_bot@anthropic.com>"`. Write a concise subject line (≤72 chars) describing what changed and why. Add a body only when extra context is genuinely needed. Commit explicitly during the session with proper messages — do not rely on the Stop hook to capture work.

## Styling

All pages must follow the design system documented in `docs/style-guide.md`. Key points:

- Pure CSS with CSS custom properties only (no Tailwind)
- All color/typography tokens are in `frontend/src/styles/tokens.css`
- New page CSS files go in `frontend/src/styles/` and must be imported in `index.css`
- Use the component patterns from the style guide (cards, badges, buttons, alerts, modals, tables, sidebar) rather than inventing new ones

## Key Conventions

- AI persona configs go in dedicated prompt files (`docs/prompts/`), not inline in code
- All user-facing interfaces use WebSocket messaging
- Code execution must run in Docker containers, not on the host
