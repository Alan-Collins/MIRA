# Progress

## Completed ✅

### RENAME: AIBiL → MIRA and supervisor → mentor

**Package rename**
- Renamed Python package `backend/src/aibil/` → `backend/src/mira/`
- Updated `pyproject.toml`: `name = "mira"`, `packages = ["src/mira"]`
- Updated all Python imports `from aibil.` → `from mira.`
- Updated env var names: `AIBIL_*` → `MIRA_*` (config.py, .env, .env.example, all test files)
- Updated `.claude/settings.json` SessionEnd hook: `uvicorn mira.server`

**Persona rename: supervisor → mentor**
- Renamed files: `personas/supervisor.py` → `mentor.py`, all `supervisor_*_persona.md` → `mentor_*`, test files
- Renamed frontend: `SupervisorView.tsx` → `MentorView.tsx`, `SupervisorStandaloneView` → `MentorStandaloneView`, `SupervisorButton` → `MentorButton`, `components/supervisor/` → `components/mentor/`
- Renamed CSS: `supervisor-standalone.css` → `mentor-standalone.css`; updated all CSS class names
- Conv ID prefixes: `supervisor:` → `mentor:`, `supervisor-standalone:` → `mentor-standalone:`
- Config keys: `supervisor_model` → `mentor_model`, `supervisor_personality` → `mentor_personality`
- Storage keys: `aibil:*` → `mira:*` throughout frontend
- Custom event: `aibil:navigate` → `mira:navigate`
- Display strings: "AIBiL Learn" → "MIRA - Mentored Interactive Roleplay Assistant"

**Tests: 387 backend passing, 415 frontend passing**

### Mentor persona pipeline improvements (this session)

**Prompt templates**
- `docs/prompts/summarize_mentor_session.md` — added structured `MENTOR APPROACH NOTES` section with `[APPROACH:]` entries (label, what was tried, student response, assessment)
- `docs/prompts/merge_mentor.md` — added APPROACH NOTES merge rules (accumulate, reinforce with ×N counts, track contradictions); replaced session-ID tracking with plain-language engagement characterisation; fixed NOTES preservation
- `docs/prompts/merge_unified.md` — added `MENTOR SESSION NOTES` extraction from mentor_standalone profile into unified profile (so mentor reads its own behavioural history at runtime)
- `docs/prompts/mentor_standalone_persona.md` — full rewrite with three template variables: `{personality_description}`, `{student_name_block}`, `{learning_profile}`; added explicit profile-reading guide, MENTOR_ANCHOR/STUDENT_PREFERENCE/MENTOR SESSION NOTES usage instructions, reworked exercise creation guidance

**Personality variants**
- `docs/prompts/personalities/warm.md` — Dr. Avery (warm, collegial)
- `docs/prompts/personalities/formal.md` — Professor Whitfield (precise, professional)
- `docs/prompts/personalities/socratic.md` — Dr. Mercer (Socratic, demanding)
- `docs/prompts/personalities/mentor.md` — Dr. Solis (rigorous mentor-coach)

**Backend**
- `storage/schema.sql` / `auth/models.py` / `auth/repository.py` — `preferred_name TEXT` column on users table; migration via `ALTER TABLE` in `initialize()`; `get_preferred_name`, `update_preferred_name` methods
- `auth/routes.py` — `PATCH /auth/me` accepts `preferred_name`; `GET /auth/me` now fetches fresh from DB (not stale JWT)
- `manager/user_routes.py` — `GET /manager/users` returns `preferred_name`; `PATCH /manager/users/{id}` accepts optional `preferred_name` update without clobbering role-only patches
- `storage/config_repository.py` — `mentor_personality: warm` default config key
- `personas/prompt_loader.py` — `prompts_dir` property
- `orchestration/chat_service.py` — `set_student_name` tool registered for mentor standalone; `_load_personality_block()` reads config and loads personality file; `preferred_name` fetched on `on_join` and injected as `{student_name_block}`; `user_repo` parameter wired through
- `server.py` — passes `user_repo=user_repo` to `ChatService`

**Frontend**
- `SettingsView.tsx` — `PreferredNameForm` component (GET/PATCH `/auth/me`)
- `SystemConfigView.tsx` — `PERSONALITY_OPTIONS` + `mentor_personality` rendered as a dropdown with four named options
- `UserManagementView.tsx` — uses `GET /manager/users` (has `preferred_name`); inline preferred-name editing per row with save/cancel

**Tests**
- Backend: 374 passing (up from 335)
- Frontend: 415 passing (up from 394)

## Current task 🔄

None — session complete.

## Next tasks 📋

- Try out the four personality variants and tune if needed
- Consider adding CSS for the inline preferred-name edit field in the user management table
- See `docs/open_questions.md` for other unresolved design decisions
