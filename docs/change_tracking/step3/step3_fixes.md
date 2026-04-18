# Step 3 Bug Fixes

This document records the five bugs fixed after the initial Step 3 implementation. For each bug
it describes the observed failure, the root cause, and the exact code change made.

---

## Fix 1 — Schema migration failure on existing databases

**Affected UAT:** §5.3 (user_id on sessions), any WebSocket connection (§4, §6.2–6.4)

### Before

`SqliteRepository.connect()` applied the schema with `executescript(schema)`. Every table is
declared `CREATE TABLE IF NOT EXISTS`, which silently skips tables that already exist. On any
database created before Step 3, the `sessions` table existed without the `user_id` column that was
added in Step 3. The new column was never created.

When a WebSocket client connected, `ensure_session` ran:

```sql
INSERT INTO sessions (conv_id, kind, parent_conv_id, user_id, created_at) VALUES (?, ?, ?, ?, ?)
```

This crashed every connection with `sqlite3.OperationalError: no such column: user_id`, making the
chat completely unusable on any non-fresh database.

### Fix

Added `_apply_migrations()` called at the end of `connect()`. It runs
`ALTER TABLE sessions ADD COLUMN user_id TEXT` inside a `try/except`; if the column already exists
SQLite raises `OperationalError: duplicate column name`, which is caught and ignored.

**File:** `backend/src/aibil/storage/sqlite.py`

```python
async def _apply_migrations(self) -> None:
    try:
        await self._db.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT")
        await self._db.commit()
    except Exception:
        pass  # column already exists
```

**Test added:** `backend/tests/test_sqlite_repo.py::test_connect_migrates_existing_sessions_table`

---

## Fix 2 — Edit form cannot clear nullable fields

**Affected UAT:** §2.6 (edit exercise)

### Before

`update_exercise` in `routes.py` built the update dict with:

```python
fields = body.model_dump(exclude_none=True)
```

The frontend converts empty form strings to `null` before sending (e.g. `manager_prompt: null` when
the field is cleared). Pydantic set `manager_prompt=None` on the model. `exclude_none=True` then
dropped it from `fields` entirely, so `repo.update()` was never called with that field and the old
database value persisted unchanged.

A manager who created an exercise with a Manager prompt, then edited it and cleared the prompt
field, would find the old prompt still active after saving.

### Fix

Changed `body.model_dump(exclude_none=True)` to `body.model_dump()` (no filtering). All four
editable fields are now always passed to `repo.update()`, including `None` values that explicitly
clear a column.

**File:** `backend/src/aibil/exercise/routes.py`, line 112

```python
# Before:
fields = body.model_dump(exclude_none=True)
# After:
fields = body.model_dump()
```

**Test added:** `backend/tests/test_exercise_routes.py::test_update_exercise_can_clear_manager_prompt`

---

## Fix 3 — TA card shows "Not currently active." before fetch completes

**Affected UAT:** §3.1, §3.2

### Before

`UserHomeView` initialised `taExercise` as `undefined`:

```typescript
const [taExercise, setTaExercise] = useState<ActiveExercise | undefined>(undefined);
const taActive = taExercise !== null && taExercise !== undefined;
```

On the first render (before the `GET /exercises/active` response arrived), `taExercise` was
`undefined` so `taActive` was `false`. The JSX rendered:

```tsx
{!taActive && <span className="badge">Not currently active.</span>}
```

This meant the "Not currently active." badge was always visible for a brief moment on every page
load or hard refresh, even when an active exercise was about to be fetched. A UAT tester hard-
refreshing (as §3.2 instructs) would see a false "Not currently active." badge flash before the
correct exercise title appeared.

### Fix

Added a `taLoading` flag derived from `taExercise === undefined`. The badge and subtitle are gated
on loading being complete.

**File:** `frontend/src/views/UserHomeView.tsx`

```tsx
const taLoading = taExercise === undefined;
const taActive  = taExercise !== null && taExercise !== undefined;

// In JSX:
{taLoading && <p className="card__subtitle">Loading…</p>}
{!taLoading && taExercise ? <p className="card__subtitle">{taExercise.title}</p> : null}
{!taLoading && !taActive && <span className="badge">Not currently active.</span>}
```

While the fetch is in flight the card shows "Loading…" and no badge. After the fetch resolves the
card shows the correct state.

**Test added:** `frontend/src/views/UserHomeView.test.tsx` (new file, 3 tests)

---

## Fix 4 — No error feedback in ExerciseConfigView on API failures

**Affected UAT:** §2.1 (initial load), §2.2 (create), §2.4–2.5 (activate), §2.6 (edit)

### Before

Three functions in `ExerciseConfigView.tsx` made fetch calls without checking `resp.ok`:

- `fetchExercises()` called `resp.json()` unconditionally. A 401/403 response returns
  `{"detail": "..."}` rather than an array; `setExercises` received a non-array and React crashed
  on the subsequent `.map()` call.
- `handleSave()` called `setShowForm(false)` unconditionally after the POST/PUT, even if it
  returned 4xx/5xx. The form closed with no error shown and the exercise did not appear in the list,
  leaving the manager with no explanation.
- `handleActivate()` silently ignored failures; the list would re-fetch and look unchanged.

### Fix

Added an `error` state variable. All three functions now check `resp.ok` and set the error on
failure. `handleSave` returns early (keeping the form open) on error. The error message is rendered
above the toolbar.

**File:** `frontend/src/views/ExerciseConfigView.tsx`

Key changes:
```typescript
// fetchExercises — throws on non-ok instead of silently returning bad data
if (!resp.ok) throw new Error(`Failed to load exercises (${resp.status})`);

// handleSave — returns early, form stays open
if (!resp.ok) { setError(`Save failed (${resp.status})`); return; }

// handleActivate — shows error instead of silently ignoring
if (!resp.ok) { setError(`Activate failed (${resp.status})`); return; }

// In JSX, above the toolbar:
{error && <p className="error-message">{error}</p>}
```

**Tests added:** `frontend/src/views/ExerciseConfigView.test.tsx` — three new tests in the
`ExerciseConfigView — error handling` describe block.

---

## Fix 5 — Dead parameter on `build_student_persona`

**Affected UAT:** None

### Before

`build_student_persona(exercise=None)` accepted an `exercise` argument but ignored it entirely,
always returning the same `Persona`. No caller passed the argument. The parameter was dead code that
implied the persona depended on the exercise at construction time, when in fact the exercise is used
at render time via `format_topics(exercise)` in `chat_service.py`.

### Fix

Removed the parameter.

**File:** `backend/src/aibil/personas/student.py`

```python
# Before:
def build_student_persona(exercise: "Exercise | None" = None) -> Persona:
# After:
def build_student_persona() -> Persona:
```

No test change needed (behavior is identical; no callers passed the argument).
