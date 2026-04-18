# UAT Summary — Step 3 Implementation

This document maps UAT script items (`docs/uat_step3.md`) to the code changed in Step 3.
Use it to quickly locate the source of any UAT failures.

---

## UAT §1 & §2.8 — Manager home navigation / back nav

**UAT items:** 1.1 (Exercise Configuration card active), 2.8 (Back nav returns to manager home)

| File | What changed |
|------|-------------|
| `frontend/src/views/ManagerHomeView.tsx` | "Exercise Configuration" card changed from `card--inactive` (Coming soon) to `card--active`; `onClick` calls `navigate('exercise-config')` |
| `frontend/src/lib/navigate.ts` | Added `'exercise-config'` to the `AppRoute` union type |
| `frontend/src/App.tsx` | Added `case 'exercise-config': return <ExerciseConfigView />` to the route switch |
| `frontend/src/views/ExerciseConfigView.tsx` | Back button calls `navigate('manager-home')` |

---

## UAT §2.1–2.9 — Exercise Configuration page (CRUD + activate + error handling)

**UAT items:** 2.1 (empty state), 2.2–2.3 (create), 2.4–2.5 (activate), 2.6 (edit title),
2.7 (clear nullable field), 2.8 (back nav), 2.9 (error feedback on save failure)

**Primary file:** `frontend/src/views/ExerciseConfigView.tsx`

Key logic:
- On mount: `GET /exercises?kind=ta_office_hours` with Bearer token → populates list; throws and shows error message on non-ok response
- Empty state: renders `<p>No exercises yet.</p>` when `exercises.length === 0 && !showForm`
- **Create:** `POST /exercises` with body `{ kind: 'ta_office_hours', title, description, topics, manager_prompt }`, then re-fetches list; form stays open and shows error on failure
- **Edit:** `PUT /exercises/{id}` with same body shape, then re-fetches list; empty form fields send `null` to explicitly clear nullable columns; form stays open and shows error on failure
- **Activate:** `POST /exercises/{id}/activate`, then re-fetches list; shows error message on failure
- Active badge: rendered when `ex.is_active === true`; **Activate** button rendered only when `!ex.is_active`
- Error state: `<p className="error-message">` rendered above toolbar when any API call fails
- Form labels are `Title`, `Description`, `Topics`, `Manager prompt` (relevant for test selectors)

**Backend endpoints** (`backend/src/aibil/exercise/routes.py`):
- `POST /exercises` — 201, manager only
- `GET /exercises?kind=` — 200, manager only
- `PUT /exercises/{id}` — 200 or 404, manager only; uses `body.model_dump()` (no `exclude_none`) so `null` values explicitly clear nullable fields
- `POST /exercises/{id}/activate` — 200 or 404, manager only
- `GET /exercises/active?kind=` — 200 (`null` or exercise object), any authenticated user

**Storage** (`backend/src/aibil/storage/exercise_repository.py`):
- `set_active(exercise_id, kind)` — sets `is_active=1` for the given id, `is_active=0` for all others of the same kind in one transaction

**Schema** (`backend/src/aibil/storage/schema.sql`):
```sql
CREATE TABLE IF NOT EXISTS exercises (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  description TEXT,
  manager_prompt TEXT,
  topics TEXT,            -- newline-separated
  is_active INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
```

---

## UAT §3 — User home: active exercise reflection

**UAT items:** 3.1 (no active exercise → card greyed out), 3.2 (active exercise → title shown)

**Primary file:** `frontend/src/views/UserHomeView.tsx`

Key logic:
- On mount: `GET /exercises/active?kind=ta_office_hours` with Bearer token
- State: `taExercise` is `undefined` while loading, `null` if API returns `null`, or `{ title, ... }` if active
- `taLoading = taExercise === undefined` — true during the in-flight fetch
- `taActive = taExercise !== null && taExercise !== undefined`
- **While loading:** card shows `<p class="card__subtitle">Loading…</p>` and no badge; click is a no-op
- When inactive (fetch resolved, no active exercise): card has `card--inactive`, `aria-disabled`, shows `<span class="badge">Not currently active.</span>`; click is a no-op
- When active: card has `card--active`, renders `<p class="card__subtitle">{taExercise.title}</p>`, click calls `navigate('ta-office-hours')`

**Backend endpoint:** `GET /exercises/active?kind=ta_office_hours` in `exercise/routes.py` — returns FastAPI `None` (serialised as JSON `null`) when no active exercise exists.

---

## UAT §4 — Dynamic persona (topics + manager prompt)

**UAT items:** 4.1 (exercise topics used), 4.2 (manager prompt constrains behaviour), 4.3 (fallback to defaults)

| File | What changed |
|------|-------------|
| `backend/src/aibil/personas/student.py` | `format_topics(exercise=None)` — if `exercise.topics` is set, splits on `\n` and uses those; otherwise uses hardcoded `TOPICS` list |
| `backend/src/aibil/orchestration/chat_service.py` | `on_join` loads `exercise_repo.get_active('ta_office_hours')` and stores result in `self._session_exercise[conv_id]`; `on_chat_message` calls `format_topics(exercise)` and appends `exercise.manager_prompt` to the system prompt if set |

Key `chat_service.py` logic (student branch of `on_chat_message`):
```python
exercise = self._session_exercise.get(conv_id)
system = self._prompts.render(persona.prompt_template, topics=format_topics(exercise))
if exercise and exercise.manager_prompt:
    system += f"\n\n{exercise.manager_prompt}"
```

**Important:** The exercise is captured at `on_join` time, not per-message. If the active exercise changes while a session is open, the session continues with the exercise that was active when it joined. A fresh session (new conv_id) picks up the new active exercise.

The `ExerciseRepository` is passed into `ChatService` as `exercise_repo` (optional, defaults to `None` for backward compatibility in tests). It is wired up in `backend/src/aibil/server.py`.

---

## UAT §5.1–5.2 — API auth enforcement

**UAT items:** 5.1 (`/exercises/active` accessible to users), 5.2 (list blocked for non-managers)

- `/exercises/active` uses `Depends(require_auth)` — any valid token passes
- `/exercises`, `POST /exercises`, `PUT /exercises/{id}`, `POST /exercises/{id}/activate` all use `Depends(require_role("manager"))` — returns 403 for non-managers, 401 for no token

Both dependencies are in `backend/src/aibil/auth/middleware.py` (unchanged).

---

## UAT §5.3 — user_id stored on sessions

**UAT items:** 5.3 (sessions table has user_id = username after joining)

| File | What changed |
|------|-------------|
| `backend/src/aibil/storage/schema.sql` | Added `user_id TEXT` column to `sessions` (nullable) |
| `backend/src/aibil/storage/base.py` | `Session` dataclass gains `user_id: str \| None = None` |
| `backend/src/aibil/storage/sqlite.py` | `ensure_session` accepts and stores `user_id`; `get_session` reads it; `_apply_migrations()` ensures the column is added to databases created before Step 3 |
| `backend/src/aibil/ws/routes.py` | Decodes JWT at connection time; passes `user.username` as `user_id` to `handler.dispatch` |
| `backend/src/aibil/ws/handler.py` | `dispatch(ws, raw, user_id=None)` forwards `user_id` to `chat_service.on_join` |
| `backend/src/aibil/orchestration/chat_service.py` | `on_join` accepts `user_id` and passes it to `repo.ensure_session` |
| `frontend/src/lib/protocol.ts` | `JoinMessage` gains optional `user_id?: string \| null` |
| `frontend/src/views/MainView.tsx` | Join message includes `user_id: getUsername()` |

The authoritative `user_id` comes from the JWT (decoded in `ws/routes.py`), not from the client-sent `user_id` field. The frontend sends it as well, but the backend ignores the client field and uses the JWT value.

**Important — existing database migration:** If `aibil.sqlite` was created before Step 3, `connect()` runs `ALTER TABLE sessions ADD COLUMN user_id TEXT` to add the missing column. Without this, any WebSocket connection on a pre-existing database would crash with `OperationalError: no such column: user_id`.

---

## UAT §6 — Regression (unchanged behaviour)

These features were not modified; failures indicate an unintended side effect:

| Feature | Primary files |
|---------|--------------|
| Login / JWT | `backend/src/aibil/auth/` (unchanged) |
| Supervisor chat | `backend/src/aibil/orchestration/chat_service.py` (`on_chat_message` supervisor branch, unchanged) |
| Code execution | `backend/src/aibil/execution/` (unchanged); `frontend/src/components/code/` (unchanged) |
| Clear chat | `chat_service.on_chat_cleared` (unchanged); `frontend/src/views/MainView.tsx` `handleClearChat` (unchanged) |
| WebSocket connection | `backend/src/aibil/ws/routes.py` — only change is decoding user before accepting, not after; existing rejection logic (code 4001) is preserved |
