# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Running the Application

```bash
uv sync                    # Install dependencies (creates .venv automatically)
uv run backend.py          # WebSocket server on ws://localhost:8765
# Open app.html directly in a browser (no build step)
```

There is no test suite or build system. The project is a prototype with two files: `backend.py` and `app.html`. Dependencies are managed with `uv` via `pyproject.toml`.

## Architecture

AIBiL Learn is an educational web app where students practice CS concepts by interacting with AI personas in role-playing scenarios. A Python WebSocket backend mediates between the browser frontend and the Claude API.

### Communication Flow

Browser (app.html) <-> WebSocket <-> backend.py <-> Claude API (anthropic SDK)

Messages are JSON objects over WebSocket. The `conv_id` prefix determines routing: `main-*` goes to the student persona, `supervisor-*` goes to the supervisor persona. The frontend can open a supervisor chat as a popup window that connects on a separate `conv_id`.

### Prototype

`app.html` is a single-file SPA (no framework) with three panels: code/diff view, terminal output, and chat. `backend.py` handles two AI personas (both `claude-haiku-4-5`): a student persona using structured output and a supervisor persona that receives the student conversation as context. Code execution currently runs on the host via `subprocess.run()`.

### Learning Profile Markers

Prompt templates in `docs/prompts/` (`summarize_session.md`, `merge_persona.md`, `merge_unified.md`) use markers like `[MASTERED]`, `[PARTIAL: ...]`, `[MISCONCEPTION: ...]`, `[INTRODUCED]`, `[REGRESSION]`, `[ANCHOR: ...]`, `[PERSONA_ERROR: ...]`, `[USER_ERROR: ...]`, etc. All three templates depend on these markers — do not change marker names or format without updating all three.

## Design Roadmap

Only the TA office hours scenario is prototyped (`app.html` + `backend.py`). The full application includes:

- **User components**: TA office hours, pair coding, supervisor standalone chat
- **Manager components**: exercise configuration, system-wide settings, reporting/statistics
- **Infrastructure**: user authentication, manager/user roles, Docker-based code execution
- **Learning profile pipeline**: summarize session → merge into per-persona profile → merge into unified cross-persona profile. Prompt templates are in `docs/prompts/`.

See `docs/plan.md` for the full design spec and `docs/open_questions.md` for unsettled design choices.

## Key Conventions

- AI persona configs go in dedicated prompt files (`docs/prompts/`), not inline in code
- All user-facing interfaces use WebSocket messaging
- Code execution must run in Docker containers, not on the host
