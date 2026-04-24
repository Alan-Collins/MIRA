# Step 6 — Manager Interfaces: Task Tracker

## Status Key: ✅ done | 🔄 in progress | 📋 pending

---

## Backend

- ✅ Add `system_config` table to `schema.sql` + migration in `sqlite.py`
- ✅ Create `ConfigRepository` (`storage/config_repository.py`)
- ✅ Write `backend/tests/test_config_repository.py` — 8 passed
- ✅ Create `backend/src/aibil/manager/` package with `config_routes.py`, `stats_routes.py`, `user_routes.py`
- ✅ Write `backend/tests/test_stats_routes.py` — 8 passed
- ✅ Modify `AnthropicClient` to accept `model` and `max_tokens` overrides per-call
- ✅ Modify `ChatService` to load model/max_tokens from `ConfigRepository` before each LLM call
- ✅ Register all new routers + `ConfigRepository` in `server.py`
- ✅ Full backend suite: **233 passed**

## Frontend

- ✅ Add `system-config` and `reporting` routes to `navigate.ts` and `App.tsx`
- ✅ Write `SystemConfigView.test.tsx` — 7 tests (TDD)
- ✅ Create `SystemConfigView.tsx` (model dropdowns, max_tokens input, allow_registration checkbox, user management table with Promote/Demote)
- ✅ Write `ReportingView.test.tsx` — 5 tests (TDD)
- ✅ Create `ReportingView.tsx` (per-kind summary table, per-user clickable rows with inline session detail)
- ✅ Add 4 impersonation tests to `UserHomeView.test.tsx` (TDD)
- ✅ Add impersonation banner to `UserHomeView.tsx`; "View as User" sets sessionStorage flag in `ManagerHomeView.tsx`
- ✅ Add `system-config.css` and `reporting.css`; update `ManagerHomeView.tsx` cards (Reporting + System Config now active)
- ✅ Full frontend suite: **323 passed**

## Wrap-up

- ✅ Update `PROGRESS.md`, `Summary.md`, `TASKS.md`

---

## Status: ✅ COMPLETE
All tasks done. Backend: 233 passed. Frontend: 323 passed.
