# Step 6 — Manager Interfaces: Build Summary

## What was built

This step adds full manager control surfaces to AIBiL Learn: system-wide configuration, usage reporting, and an impersonation mode for previewing the student experience.

---

## 1. System-wide configuration (backend)

**`system_config` table** (`schema.sql`) stores arbitrary key/value settings. On every database `connect()`, a seed migration runs `INSERT OR IGNORE` for five defaults:

| Key | Default |
|-----|---------|
| `student_model` | `claude-haiku-4-5` |
| `supervisor_model` | `claude-haiku-4-5` |
| `pair_coder_model` | `claude-haiku-4-5` |
| `max_tokens` | `1024` |
| `allow_registration` | `false` |

**`ConfigRepository`** (`storage/config_repository.py`) provides `get(key)`, `set(key, value)`, and `list_all()`. Uses `INSERT … ON CONFLICT DO UPDATE` so `set` is an upsert.

**`manager/config_routes.py`** mounts at `/manager/config`:
- `GET` returns `{ config: { key: value, … } }` — manager only
- `PATCH` accepts `{ updates: { key: value, … } }`, writes each key, returns updated config

**`AnthropicClient.complete`** gained optional `model` and `max_tokens` kwargs that override instance defaults per call. **`ChatService`** accepts a `config_repo` parameter and adds `_model_for(key)` and `_max_tokens()` helpers that look up the live config. All four conversation kinds (`student`, `pair_coder`, `supervisor`, `supervisor_standalone`) now pass config-driven model/max_tokens to each LLM call, so managers can switch models at runtime without restarting the backend.

---

## 2. User management endpoints (backend)

**`manager/user_routes.py`** mounts at `/manager/users`:
- `GET /manager/users` — returns all users including integer `id` (the existing `/users` route omits id)
- `PATCH /manager/users/{id}` — updates `role`; 404 if not found; 400 if trying to change own role

---

## 3. Usage statistics (backend)

**`manager/stats_routes.py`** mounts at `/manager/stats`:
- `GET /manager/stats/summary` — SQL aggregates over `sessions` and `messages`: per-kind session/message counts, per-user total sessions/messages/last-active date
- `GET /manager/stats/user/{user_id}` — per-user detail: totals, first/last active, full session list with per-session message counts

Both endpoints require manager role and return structured Pydantic response models.

---

## 4. System configuration frontend (`SystemConfigView.tsx`)

Loads `GET /manager/config` and `GET /manager/users` in parallel on mount.

- **Model keys** (`student_model`, `supervisor_model`, `pair_coder_model`): rendered as `<select>` dropdowns with haiku / sonnet / opus options
- **`max_tokens`**: `<input type="number">`
- **`allow_registration`**: `<input type="checkbox">`
- **Save** calls `PATCH /manager/config` with the full draft, shows success/error feedback

Below the config form, a **user management table** lists all users with their role badge. Users with `role: user` get a "Promote" button; managers get a "Demote" button. Both call `PATCH /manager/users/{id}` and update local state on success.

---

## 5. Reporting frontend (`ReportingView.tsx`)

Two sections:
1. **Usage by Kind** table — kind, session count, message count
2. **Usage by User** table — username (resolved from `/manager/users`), sessions, messages, last active

Clicking a user row expands an inline detail table showing every session (conv_id, kind, date, message count). Clicking the same row again collapses it. Only one detail row is open at a time.

---

## 6. Impersonation mode

**`ManagerHomeView.tsx`** — "View as User" button sets `sessionStorage['aibil:impersonating'] = 'true'` before navigating to `user-home`.

**`UserHomeView.tsx`** — reads the flag in a `useState` initializer (runs once on mount). When `true`, renders a warning banner:

> *Impersonation mode — you are viewing as a student user.*  [Return to manager view]

Clicking "Return to manager view" removes the flag from `sessionStorage` and navigates back to `manager-home`. No backend changes are needed — the manager JWT already grants full access.

---

## 7. ManagerHomeView card updates

- Reporting & Statistics card: was `card--inactive` with "Coming soon" badge → now `card--active`, navigates to `reporting`
- System Configuration card: replaces the old `settings`-adjacent stub → navigates to `system-config`
- Settings card retained; all five cards now active

---

## 8. CSS

- `system-config.css` — config view layout, field grid, model selects, checkbox label, impersonation banner (warning palette)
- `reporting.css` — reporting view layout, summary/session tables, clickable/selected/detail row states

Both imported in `index.css`.

---

## Test results

| Suite | Tests |
|-------|-------|
| Backend (`uv run pytest`) | **233 passed** |
| Frontend (`npm test`) | **323 passed** |

New test files:
- `backend/tests/test_config_repository.py` — 8 tests (defaults seeded, get/set/list, reconnect preserves overrides)
- `backend/tests/test_stats_routes.py` — 8 tests (auth/role guards, empty DB, correct aggregates, per-user detail)
- `frontend/src/views/SystemConfigView.test.tsx` — 7 tests (config loading, dropdowns, checkbox, save PATCH, promote button)
- `frontend/src/views/ReportingView.test.tsx` — 5 tests (fetch calls, kind table, user table, drill-down, message count)
- 4 impersonation tests appended to `UserHomeView.test.tsx`
