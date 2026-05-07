# Prompt Templates — Claude Code guidance

## Conventions

- AI persona configs live here as dedicated `.md` files — never inline persona instructions in Python code.
- `PromptLoader` caches each file at first access. **Prompt template changes require a backend restart** — `--reload` only watches `.py` files, so edits here are not picked up by a running server.

## Learning Profile Markers

The templates `summarize_session.md`, `merge_persona.md`, and `merge_unified.md` all use a
shared set of structured markers. **Do not change marker names or format without updating all
three templates.**

Markers in use:
- `[MASTERED]` — concept fully understood
- `[PARTIAL: ...]` — partially understood; detail in brackets
- `[MISCONCEPTION: ...]` — active incorrect belief; detail in brackets
- `[INTRODUCED]` — concept introduced but not yet assessed
- `[REGRESSION]` — previously mastered concept showing signs of confusion
- `[ANCHOR: ...]` — strong prior knowledge to build on
- `[PERSONA_ERROR: ...]` — error made by the AI persona during session
- `[USER_ERROR: ...]` — error made by the student during session
