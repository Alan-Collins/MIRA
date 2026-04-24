# Step 6 — Manager Interfaces: Task Tracker

## Status Key: ✅ done | 🔄 in progress | 📋 pending

---

## Backend

- 🔄 Add `system_config` table to `schema.sql` + migration in `sqlite.py`
- 📋 Create `ConfigRepository` (`storage/config_repository.py`)
- 📋 Write `backend/tests/test_config_repository.py` (TDD red → green)
- 📋 Create `backend/src/aibil/manager/` package with `config_routes.py` and `stats_routes.py`
- 📋 Write `backend/tests/test_stats_routes.py` (TDD red → green)
- 📋 Add `PATCH /manager/users/{id}` route for role updates
- 📋 Modify `AnthropicClient` to accept `model` override per-call
- 📋 Modify `ChatService` to load model from `ConfigRepository`
- 📋 Register all new routers + `ConfigRepository` in `server.py`
- 📋 Run full backend suite — confirm green

## Frontend

- 📋 Add `system-config` and `reporting` routes to `navigate.ts` and `App.tsx`
- 📋 Write `SystemConfigView.test.tsx` (TDD red phase)
- 📋 Create `SystemConfigView.tsx`
- 📋 Write `ReportingView.test.tsx` (TDD red phase)
- 📋 Create `ReportingView.tsx`
- 📋 Write impersonation test additions to `UserHomeView.test.tsx`
- 📋 Add impersonation mode to `ManagerHomeView.tsx` and `UserHomeView.tsx`
- 📋 Add CSS for new views, update `ManagerHomeView.tsx` cards
- 📋 Run full frontend suite — confirm green

## Wrap-up

- 📋 Update `PROGRESS.md` and `Summary.md`

---

## Current stopping point
_Beginning backend schema + ConfigRepository._

## Next step if resuming
Start with `schema.sql` → `sqlite.py` migration → `ConfigRepository` → tests.
