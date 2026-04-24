# Step 5 — Supervisor Standalone Chat: Task Tracker

## Status Key: ✅ done | 🔄 in progress | 📋 pending

---

## Backend

### Storage
- ✅ Add `conversation_title TEXT` column to `schema.sql` (sessions table)
- ✅ Add migration for `conversation_title` in `sqlite.py`
- ✅ Add `ConversationMeta` dataclass and `list_conversations` / `update_conversation_title` / `set_conversation_title` to `base.py`
- ✅ Implement those methods in `sqlite.py`

### Persona & Registry
- ✅ Update `registry.py`: `supervisor-standalone-*` → kind `supervisor_standalone` (checked before `supervisor`)
- ✅ Add `build_supervisor_standalone_persona()` in `supervisor.py`
- ✅ Create `docs/prompts/supervisor_standalone_persona.md`
- ✅ Register `supervisor_standalone` in `build_default_registry()`

### Chat Service
- ✅ Add `supervisor_standalone` branch in `chat_service.on_chat_message()` (no transcript, broadcast reply)
- ✅ Fire auto-title background task after first assistant reply in supervisor_standalone sessions

### Conversations HTTP Router
- ✅ Create `backend/src/aibil/conversations/__init__.py`
- ✅ Create `backend/src/aibil/conversations/routes.py` with `GET /conversations` and `PATCH /conversations/{conv_id}`
- ✅ Register router in `server.py`

---

## Tests

### Backend
- ✅ `backend/tests/test_conversation_list.py` — 215 passed
- ✅ `backend/tests/test_auto_title.py` — 215 passed

### Frontend
- ✅ `frontend/src/components/supervisor/ConversationSidebar.test.tsx` — 303 passed
- ✅ `frontend/src/views/SupervisorStandaloneView.test.tsx` — 303 passed

---

## Frontend

### Utilities
- ✅ Add `getSupervisorStandaloneConvId(index)` to `frontend/src/lib/convId.ts`
- ✅ Add `supervisor-standalone` to `AppRoute` in `frontend/src/lib/navigate.ts`

### Components & Views
- ✅ Create `frontend/src/components/supervisor/ConversationSidebar.tsx`
- ✅ Create `frontend/src/views/SupervisorStandaloneView.tsx`

### Wiring
- ✅ Wire `supervisor-standalone` route in `App.tsx`
- ✅ Activate Supervisor Chat card in `UserHomeView.tsx`

### Styles
- ✅ Create `frontend/src/styles/supervisor-standalone.css`
- ✅ Import in `frontend/src/styles/index.css`

---

## Status: ✅ COMPLETE
All tasks done. Backend: 215 passed. Frontend: 303 passed.
