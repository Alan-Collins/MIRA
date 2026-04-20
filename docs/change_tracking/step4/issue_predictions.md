# Step 4 — Predicted Issues

---

## Issue 1: Terminal filename does not match the code panel filename

**Severity:** Medium — visible to every user in every run

### What happens

The terminal panel shows a `stdin` line like `python3 question.py`, but the `EditableCodePanel` header badge always reads `solution.py`. A user sees two different filenames referring to the same code file, which is confusing and looks like a bug.

### Technical cause

`_handle_code_emission` in `chat_service.py` (line 215) derives the filename as `"question.py"` or `"question.sh"`:

```python
filename = "question.py" if language == "python" else "question.sh"
```

This filename is placed in the `CodeUpdate` message and also used to build the terminal `stdin` line (`python3 question.py`). However, `PairCodingView` ignores the filename field in `CodeUpdate` — it only reads `content` and `language`. `EditableCodePanel` then derives its own filename from the language value:

```typescript
function filenameFor(language: Language): string {
  if (language === 'python') return 'solution.py';
  if (language === 'bash') return 'solution.sh';
  return 'solution.txt';
}
```

The TA office hours flow is not affected because `CodePanel` (read-only) renders whatever filename arrives in the `CodeUpdate`. Only pair coding is affected because `EditableCodePanel` ignores the filename.

### How to fix

The simplest fix is to make `_handle_code_emission` use `"solution.py"` / `"solution.sh"` as the filename so that the terminal `stdin` line matches the panel header. Alternatively, `PairCodingView` could read `msg.filename` from `CodeUpdate` and pass it down, but deriving the filename locally from the language is cleaner. Changing the backend filename constant in `_handle_code_emission` to `"solution.py"` / `"solution.sh"` is the one-line fix.

---

## Issue 2: Starter code language is hardcoded to Python

**Severity:** Medium — breaks completely if a bash exercise is configured with starter code

### What happens

If a manager creates a Pair Coding exercise with bash starter code, the code panel will display and execute it as Python. Clicking Run will attempt to execute the bash script with `python3`, which will immediately fail with a syntax error.

### Technical cause

In `chat_service.py`, the `on_join` handler for `pair_coder` sessions always emits starter code with `language="python"` regardless of its actual content:

```python
await ws.send_json(
    CodeUpdate(filename=filename, language="python", content=exercise.starter_code).model_dump()
)
```

The `Exercise` dataclass has no `starter_code_language` field. The frontend receives `language: "python"` and sets `codeLanguage` to `"python"` accordingly. When the user later runs the code, it is executed with `python3`.

### How to fix

Add a `starter_code_language` column to the `exercises` table (`TEXT`, default `"python"`) and expose it through `Exercise`, `ExerciseResponse`, `CreateExerciseRequest`, and `UpdateExerciseRequest`. Add a language selector to the Pair Coding exercise form in `ExerciseConfigView`. Pass the language through to the `CodeUpdate` in `on_join`. Until then, all starter code must be Python.

---

## Issue 3: AI-written code is lost when the user reconnects (page reload)

**Severity:** High — silent data loss after any page reload in driver mode

### What happens

In driver mode the AI writes code that populates the `EditableCodePanel`. If the user reloads the page, the panel reverts to the configured starter code (or is empty if no starter code is configured). Any code the AI wrote during the session that differed from the starter code is silently lost.

### Technical cause

`ChatService._code_state` is an in-memory Python dict that holds the most recently emitted code per `conv_id`. It is never persisted to the database and is wiped on any process restart or page reload that creates a new server-side session. On reconnect, `on_join` emits the `exercise.starter_code` (hardcoded), not the last known code state.

The conversation history in SQLite contains the AI's `response_message` text but not the code itself, so the code cannot be reconstructed from history on reconnect.

### How to fix

Persist the most recent code per conversation in a new `code_snapshots` table (or as a dedicated column on `sessions`). On reconnect, look up the stored snapshot and emit it as a `CodeUpdate` instead of (or in addition to) the starter code. An alternative is to scan the persisted message history for the most recent assistant turn in driver mode and re-emit its code, but a dedicated snapshot is cleaner.

---

## Issue 4: `build_pair_coder_persona` accepts but silently ignores `exercise` and `competence` parameters

**Severity:** Low — code quality; not a runtime failure, but may mask future mistakes

### What happens

The function signature of `build_pair_coder_persona` accepts three parameters (`exercise`, `mode`, `competence`) but the function body only uses `mode`:

```python
def build_pair_coder_persona(
    exercise: "Exercise",
    mode: Literal["driver", "navigator"],
    competence: Literal["low", "medium", "high"],
) -> Persona:
    prefill = "{" if mode == "driver" else None
    return Persona(name="pair_coder", prompt_template="pair_coder_persona", prefill=prefill)
```

The `exercise` and `competence` arguments are completely discarded. The call site in `chat_service.py` also has a `# type: ignore[arg-type]` comment because `exercise` can be `None` at runtime, which does not match the `Exercise` type annotation.

The actual mode/competence-aware behavior comes from `chat_service.py` rendering the prompt template with those values directly — the persona builder is just setting the prefill. Because the rendering is done correctly in `chat_service.py`, the AI's behaviour is actually correct. The issue is purely a misleading API that could cause a future developer to assume these parameters do something in the persona object.

### How to fix

Remove the `exercise` and `competence` parameters from `build_pair_coder_persona` since they are not used, and remove the `# type: ignore[arg-type]` comment from the call site. Change the call to `build_pair_coder_persona(mode)`. Update the tests in `test_pair_coder_persona.py` to stop passing those arguments.

---

## Issue 5: `update_exercise` route passes all fields on every PUT, including unset ones

**Severity:** Low — not triggered by the current frontend, but a correctness bug in the API

### What happens

The `PUT /exercises/{id}` route uses `body.model_dump()` without `exclude_unset=True`, so a client that sends a partial update body (e.g. only `{"title": "New Title"}`) will have all omitted optional fields serialised as `None` and written to the database, erasing previously stored values for `description`, `manager_prompt`, `topics`, `mode`, `competence`, and `starter_code`.

```python
fields = body.model_dump()          # all absent fields become None
ex = await repo.update(exercise_id, **fields)
```

The current frontend avoids this because `handleSave` always includes every form field, so no data is accidentally nulled out. Any direct API client or future code path that sends partial updates would trigger data loss.

### How to fix

Change the route to use `body.model_dump(exclude_unset=True)` so that only explicitly-provided fields are included in the update. This is the standard Pydantic pattern for partial updates.

---

## Issue 6: `build_default_registry()` does not register a `pair_coder` persona

**Severity:** Low — latent `KeyError` risk if the registry is extended to handle pair coding sessions

### What happens

`build_default_registry()` creates a registry containing only `"student"` and `"supervisor"`. `kind_for_conv_id` can return `"pair_coder"` for any `conv_id` that starts with `"pair"`. If `PersonaRegistry.resolve()` is ever called with a pair conv_id, it raises a `KeyError` because `"pair_coder"` is not in `self._by_kind`.

The current code avoids this because `on_chat_message` calls `build_pair_coder_persona()` directly for pair sessions rather than routing through `self._personas.resolve()`. But this is an implicit assumption that will break if the routing logic is ever centralised.

### How to fix

Register a default `pair_coder` persona in `build_default_registry()`, or ensure `PersonaRegistry.resolve()` falls back gracefully for unknown kinds instead of raising `KeyError`.

---

## Issue 7: Switching tabs in `ExerciseConfigView` does not clear the error message

**Severity:** Low — UX confusion

### What happens

If a save or delete operation fails while on the TA Office Hours tab, an error message is displayed. Switching to the Pair Coding tab leaves the error banner visible even though it belongs to a different context. A manager could mistakenly believe the new tab is in an error state.

### Technical cause

The `useEffect` that fires on tab switch calls `setLoading(true)` and `setShowForm(false)` but does not call `setError(null)`:

```javascript
useEffect(() => {
    setLoading(true);
    setShowForm(false);
    fetchExercises(activeTab)...
  }, [activeTab]);
```

### How to fix

Add `setError(null)` to the tab-switch effect so the error is cleared when the user moves to a different tab.
