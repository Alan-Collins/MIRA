# Step 3 Bug Resolution Plan

This document is a standalone reference for a Claude Code session to understand and fix bugs
identified by reviewing the Step 3 implementation before UAT. It does not require any other
context beyond the file paths cited.

---

## Bug 1 — P1: Schema migration failure on existing databases

**UAT items at risk:** §5.3 (user_id stored on sessions), §2 (exercise CRUD), any WS connection

### Nature of the bug

`SqliteRepository.connect()` applies the schema via `executescript(schema)`:

```python
# backend/src/aibil/storage/sqlite.py:34-36
schema = SCHEMA_PATH.read_text(encoding="utf-8")
await self._db.executescript(schema)
await self._db.commit()
```

The schema uses `CREATE TABLE IF NOT EXISTS` for all tables. If `aibil.sqlite` was created before
Step 3, the `sessions` table already exists and its `CREATE TABLE IF NOT EXISTS` statement is
skipped entirely — the new `user_id TEXT` column is never added. The `exercises` table is similarly
never created.

Consequences on an existing database:
- First WS connection triggers `ensure_session`, which runs:
  ```sql
  INSERT INTO sessions (conv_id, kind, parent_conv_id, user_id, created_at) VALUES (?, ?, ?, ?, ?)
  ```
  This raises `aiosqlite.OperationalError: table sessions has no column named user_id`,
  crashing the WS handler.
- Any exercise endpoint hits `exercises` table which doesn't exist → `OperationalError`.

### Fix

Add an idempotent migration step to `SqliteRepository.connect()` in
`backend/src/aibil/storage/sqlite.py`, **after** the `executescript` call:

```python
async def connect(self) -> None:
    self._db = await aiosqlite.connect(self._db_path)
    await self._db.execute("PRAGMA foreign_keys = ON")
    schema = SCHEMA_PATH.read_text(encoding="utf-8")
    await self._db.executescript(schema)
    await self._db.commit()
    await self._apply_migrations()

async def _apply_migrations(self) -> None:
    """Apply additive schema changes that CREATE TABLE IF NOT EXISTS cannot handle."""
    try:
        await self._db.execute("ALTER TABLE sessions ADD COLUMN user_id TEXT")
        await self._db.commit()
    except Exception:
        pass  # column already exists — safe to ignore
```

`ALTER TABLE ... ADD COLUMN` is always safe to run: if the column already exists SQLite raises
`OperationalError: duplicate column name: user_id`, which we swallow. If the column was just added
by the `CREATE TABLE IF NOT EXISTS` (fresh DB), the ALTER is still called but immediately fails
(column already present), which is also caught and ignored.

There is no need to migrate the `exercises` table because `CREATE TABLE IF NOT EXISTS exercises`
handles fresh and existing databases correctly — it only fails to add columns to an existing table,
but the `exercises` table is brand-new in Step 3, so it will be created by `executescript` on any
database that didn't already have it.

**Test to add** (`backend/tests/test_sqlite_repo.py`):

```python
async def test_connect_adds_user_id_column_to_existing_sessions_table(tmp_path):
    # Simulate a pre-Step-3 database: create sessions table without user_id
    import aiosqlite
    db_path = tmp_path / "legacy.sqlite"
    async with aiosqlite.connect(db_path) as db:
        await db.execute(
            "CREATE TABLE sessions "
            "(conv_id TEXT PRIMARY KEY, kind TEXT NOT NULL, "
            "parent_conv_id TEXT, created_at TEXT NOT NULL)"
        )
        await db.commit()

    # connect() should migrate without raising
    repo = SqliteRepository(db_path)
    await repo.connect()

    # Inserting a session with user_id should now work
    session = await repo.ensure_session("main-abc", "student", user_id="alice")
    assert session.user_id == "alice"
    await repo.close()
```

---

## Bug 2 — P2: Edit form cannot clear nullable fields

**UAT items at risk:** §2.6 (edit exercise)

### Nature of the bug

`update_exercise` in `backend/src/aibil/exercise/routes.py` uses `exclude_none=True` when
building the update kwargs:

```python
# routes.py:112
fields = body.model_dump(exclude_none=True)
ex = await repo.update(exercise_id, **fields)
```

The frontend `handleSave` converts empty form strings to `null` before sending:

```typescript
// ExerciseConfigView.tsx:65-71
const body = {
  kind: KIND,
  title: form.title,
  description: form.description || null,
  topics: form.topics || null,
  manager_prompt: form.manager_prompt || null,
};
```

So when a manager clears the **Manager prompt** or **Description** fields and saves, the frontend
sends `manager_prompt: null`. The Pydantic model sets `manager_prompt=None`. Then
`exclude_none=True` drops it from `fields` entirely. `repo.update()` never touches that column.
The old value remains in the database, and the AI continues to use it.

Reproduce:
1. Create an exercise with Manager prompt "Do not ask about Bash."
2. Edit the exercise and clear the Manager prompt field.
3. Save. The API returns the exercise still with `manager_prompt: "Do not ask about Bash."`.

### Fix

**Option A (recommended):** Change `exclude_none=True` to `exclude_unset=True` in `routes.py`
and change the frontend to always send all editable fields (including explicit `null`).

In `backend/src/aibil/exercise/routes.py`, line 112:
```python
# Before:
fields = body.model_dump(exclude_none=True)
# After:
fields = body.model_dump(exclude_unset=False)  # i.e. plain model_dump()
```

This sends all four fields (`title`, `description`, `manager_prompt`, `topics`) to `repo.update()`
on every PUT, including `None` values for fields the user cleared. The `update()` method already
filters to the `allowed` set, so this is safe. `title` will always be a non-empty string because
the form field is `required`.

No frontend changes needed: the frontend already sends all four fields with `null` for empty ones.

**Test to add** (`backend/tests/test_exercise_routes.py`):

```python
def test_update_exercise_can_clear_manager_prompt(client: TestClient):
    token = _manager_token(client)
    ex_id = client.post(
        "/exercises",
        json={"kind": "ta_office_hours", "title": "T", "manager_prompt": "hint"},
        headers={"Authorization": f"Bearer {token}"},
    ).json()["id"]

    resp = client.put(
        f"/exercises/{ex_id}",
        json={"title": "T", "description": None, "topics": None, "manager_prompt": None},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["manager_prompt"] is None
```

---

## Bug 3 — P3: TA card flickers from inactive to active on page load

**UAT items at risk:** §3.1, §3.2

### Nature of the bug

In `frontend/src/views/UserHomeView.tsx`:

```typescript
const [taExercise, setTaExercise] = useState<ActiveExercise | undefined>(undefined);
// ...
const taActive = taExercise !== null && taExercise !== undefined;
```

On first render (before the `GET /exercises/active` response arrives), `taExercise` is `undefined`
and `taActive` is `false`. The card renders as inactive — greyed out, "Not currently active." badge
visible. When the response arrives, if there is an active exercise, the card instantly switches to
active and the badge disappears. On a slow connection or a hard refresh, this flash is clearly
visible.

UAT check 3.2 asks the tester to hard-refresh, which will expose this flicker. They may also see
the "Not currently active." badge briefly appear on the card before the correct state loads, which
could confuse them when evaluating 3.1 vs 3.2.

### Fix

Add an explicit loading state. While `taExercise` is `undefined` (still loading), render the card
in a neutral/loading state with no badge:

```tsx
// frontend/src/views/UserHomeView.tsx

const taLoading = taExercise === undefined;
const taActive = taExercise !== null && taExercise !== undefined;

// In JSX:
<div
  className={`card ${taLoading ? 'card--inactive' : taActive ? 'card--active' : 'card--inactive'}`}
  onClick={() => taActive && navigate('ta-office-hours')}
  role={taActive ? 'button' : undefined}
  aria-disabled={!taActive}
>
  <h3>TA Office Hours</h3>
  {taLoading && <p className="card__subtitle">Loading…</p>}
  {!taLoading && taExercise ? <p className="card__subtitle">{taExercise.title}</p> : null}
  <p>Practice explaining CS concepts with an AI teaching assistant.</p>
  {!taLoading && !taActive && <span className="badge">Not currently active.</span>}
</div>
```

The card stays visually inactive during loading (cursor not-allowed / greyed) but shows "Loading…"
instead of "Not currently active." — removing the false positive the UAT tester would otherwise see.

---

## Bug 4 — P3: No error feedback in ExerciseConfigView on failed API calls

**UAT items at risk:** §2.2 (create), §2.4–2.5 (activate), §2.6 (edit)

### Nature of the bug

`fetchExercises()`, `handleSave()`, and `handleActivate()` in
`frontend/src/views/ExerciseConfigView.tsx` do not check response status or catch errors:

```typescript
// No status check — a 401/500 is silently treated as an empty or broken response
async function fetchExercises(): Promise<Exercise[]> {
  const resp = await fetch(`/exercises?kind=${KIND}`, { headers: authHeaders() });
  return resp.json();  // if resp.ok is false, json() may return { detail: "..." }
}

async function handleSave() {
  // ...
  await fetch('/exercises', { method: 'POST', ... });  // failure is silently ignored
  setShowForm(false);                                   // form closes even on error
  setExercises(await fetchExercises());
}
```

Failure modes visible during UAT:
- If the session token expires mid-session, `fetchExercises` returns `{ "detail": "..." }` which
  is not an array → React will crash trying to map over it.
- `handleSave` closes the form even if the POST returned 4xx/5xx. The exercise won't appear in
  the list re-fetch, leaving the manager with no explanation.
- `handleActivate` silently fails on errors.

### Fix

Add response status checking and a simple error state. Minimum viable fix:

```typescript
// ExerciseConfigView.tsx — add error state
const [error, setError] = useState<string | null>(null);

async function fetchExercises(): Promise<Exercise[]> {
  const resp = await fetch(`/exercises?kind=${KIND}`, { headers: authHeaders() });
  if (!resp.ok) throw new Error(`Failed to load exercises (${resp.status})`);
  return resp.json();
}

// In useEffect:
useEffect(() => {
  fetchExercises()
    .then((data) => { setExercises(data); setLoading(false); })
    .catch((e) => { setError(e.message); setLoading(false); });
}, []);

async function handleSave() {
  // ...
  const resp = await fetch(url, { method, headers: authHeaders(), body: JSON.stringify(body) });
  if (!resp.ok) {
    setError(`Save failed (${resp.status})`);
    return;  // do NOT close the form
  }
  setShowForm(false);
  setExercises(await fetchExercises());
}

async function handleActivate(ex: Exercise) {
  const resp = await fetch(`/exercises/${ex.id}/activate`, { method: 'POST', headers: authHeaders() });
  if (!resp.ok) { setError(`Activate failed (${resp.status})`); return; }
  setExercises(await fetchExercises());
}
```

Render the error near the top of the page:
```tsx
{error && <p className="error-message">{error}</p>}
```

---

## Bug 5 — P4 (code quality, not user-facing): Dead parameter on `build_student_persona`

**UAT items at risk:** None — does not affect runtime behaviour.

### Nature

`build_student_persona(exercise)` in `backend/src/aibil/personas/student.py` accepts an `exercise`
parameter but ignores it:

```python
def build_student_persona(exercise: "Exercise | None" = None) -> Persona:
    return Persona(name="student", prompt_template="student_persona", prefill="{")
```

The exercise IS used correctly at render time in `chat_service.py` via `format_topics(exercise)`.
The `build_student_persona` parameter is therefore dead code. It misleads a reader into thinking
the persona somehow encodes exercise state.

### Fix

Remove the unused parameter:

```python
def build_student_persona() -> Persona:
    return Persona(name="student", prompt_template="student_persona", prefill="{")
```

No callers pass the argument (`registry.py` calls `build_student_persona()` with no args), so
this is a safe removal.

---

## Priority order for fixes

| # | Bug | Priority | UAT risk | Effort |
|---|-----|----------|----------|--------|
| 1 | Schema migration on existing DBs | P1 | Hard crash on WS connect | Low — add `_apply_migrations` to `sqlite.py` |
| 2 | Cannot clear nullable fields via Edit | P2 | Wrong behavior on edit | Low — change one line in `routes.py` |
| 3 | TA card loading flicker | P3 | Visual confusion on 3.1/3.2 | Low — add loading guard in `UserHomeView.tsx` |
| 4 | No error feedback in ExerciseConfigView | P3 | Silent failure hard to diagnose | Medium — add error state + checks |
| 5 | Dead `exercise` param on `build_student_persona` | P4 | None | Trivial |

Fix in order 1 → 2 → 3 → 4 → 5. Run `cd backend && uv run pytest` and
`cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` after each fix
to confirm no regressions.
