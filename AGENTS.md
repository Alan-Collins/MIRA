# AGENTS.md

This repository supports both Claude Code and Codex. This file is the Codex-facing guide for
working effectively in this repo.

For subsystem-specific conventions, read the local `AGENTS.md` before changing code in that
area:

- `backend/AGENTS.md`
- `frontend/AGENTS.md`
- `backend/prompts/AGENTS.md`

If a task spans multiple areas, read each relevant local guide before making changes.

## How To Use This Guidance

- Treat the `AGENTS.md` files as durable project guidance, not task-specific notes.
- Prefer authoritative source files when this guide calls them out, rather than relying on broad
  directory scans alone.
- Use Markdown when giving multi-part requests, constraints, or success criteria.
- Put file paths, commands, and symbol names in backticks: `backend/src/mira/server.py`,
  `cd backend && uv run pytest`, `ChatService`.
- If a file must be read before work starts, say so explicitly.
- If a file is authoritative for a concept, call it the "source of truth".

## Project Overview

MIRA (Mentored Interactive Roleplay Assistant) is an educational web app where students practice
computer science concepts by interacting with AI personas in role-playing scenarios.

- The backend is a FastAPI application that manages auth, storage, orchestration, and LLM calls.
- The frontend is a React/Vite application that handles routing, chat, code editing, and manager
  workflows.
- The app uses WebSocket for real-time chat and code execution, and HTTP REST for auth, exercise
  management, reporting, and export.

### Communication Flow

```text
Browser (React/Vite) <-> WebSocket (`/ws`)   <-> FastAPI backend <-> LLM provider layer (mira/llm: Anthropic/OpenAI/plugin)
                     <-> HTTP REST endpoints  <-> FastAPI backend <-> SQLite
```

WebSocket message shapes are defined in `backend/src/mira/ws/protocol.py` and mirrored in
`frontend/src/lib/protocol.ts`.

## Key Locations

- `backend/src/mira/server.py` wires the FastAPI app, lifespan setup, and router mounting.
- `backend/src/mira/orchestration/chat_service.py` is the core conversation turn pipeline.
- `backend/src/mira/ws/protocol.py` is the backend source of truth for WebSocket payloads.
- `frontend/src/lib/protocol.ts` mirrors backend protocol types for the client.
- `frontend/src/App.tsx` is the top-level frontend router entrypoint.
- `backend/prompts/` contains persona and pipeline prompt templates used by the backend.

## Running The App

```bash
# Backend
cd backend
cp .env.example .env
uv sync
uv run uvicorn mira.server:app --host localhost --port 8765 --reload
```

```bash
# Frontend
cd frontend
npm install
npm run dev
```

Backend dependencies are managed with `uv`. Frontend dependencies are managed with `npm`.

## Testing

- Backend: `cd backend && uv run pytest`
- Frontend: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

When a change affects behavior that is testable, always us a TDD workflow:

1. Write or update the smallest useful test first.
2. Run the affected test and confirm it fails for the current code.
3. Implement the minimal code change required.
4. Re-run the affected test, then expand to a broader regression pass as needed.

If a change is purely cosmetic or documentation-only, a new test is usually unnecessary.

## LLM Roles

The backend makes two kinds of LLM calls:

- Conversation personas: `student`, `pair_coder`, `mentor`, `mentor_standalone`
- Pipeline workers: `summarizer`, `profile_screener`

Conversation personas are multi-turn and should use prompt caching. Pipeline workers are
single-shot background jobs and should not use caching.

## Commit Conventions

When making commits from Codex, use `--author="Codex <codex@localhost>"`.

Use a concise subject line that explains what changed. Add a longer body only when extra context,
tradeoffs, or follow-up details would help a future reader.

Always commit changes to code files that are not in git-ignored locations. Never end a session without committing your code changes.

When creating commits, always use `--author="Codex <codex@localhost>"`
