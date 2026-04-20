# Step 4 — Issue Fix Report

---

## Issue 1: Terminal filename does not match the code panel filename

**Confirmed real.** `_handle_code_emission` in `chat_service.py` (line 215) derived the filename as `"question.py"` / `"question.sh"` while `EditableCodePanel` always displays `"solution.py"` / `"solution.sh"`.

**Changes:**
- `backend/src/aibil/orchestration/chat_service.py` — changed `"question.py"` → `"solution.py"` and `"question.sh"` → `"solution.sh"` in `_handle_code_emission`.
- `backend/tests/test_chat_service_pair.py` — added three new tests asserting the `code_update` filename and terminal stdin line both use `"solution.py"` / `"solution.sh"`.

**Test results:** 3 new tests red before fix, all green after. Full suite: 125 → 130 passing (net increase includes later issues).

---

## Issue 2: Starter code language is hardcoded to Python

**Confirmed real.** `on_join` in `chat_service.py` emitted `CodeUpdate(language="python", ...)` unconditionally regardless of the exercise's actual starter code language.

**Changes:**
- `backend/src/aibil/storage/exercise_repository.py` — added `starter_code_language: str | None = None` field to `Exercise` dataclass; extended `_row_to_exercise`, all `SELECT` statements, `create()`, and `update()` allowed fields.
- `backend/src/aibil/storage/sqlite.py` — added migration `ALTER TABLE exercises ADD COLUMN starter_code_language TEXT`.
- `backend/src/aibil/exercise/routes.py` — added `starter_code_language` to `ExerciseResponse`, `CreateExerciseRequest`, `UpdateExerciseRequest`, and the `create_exercise` handler.
- `backend/src/aibil/orchestration/chat_service.py` — `on_join` now derives `lang = exercise.starter_code_language or "python"` and uses it in the `CodeUpdate`.
- `backend/tests/test_chat_service_pair.py` — added `starter_code_language` param to `_make_exercise`; added two new tests for bash language emission and `None` falling back to Python.

**Test results:** 2 new tests red before fix, all green after.

---

## Issue 3: AI-written code is lost when the user reconnects

**Confirmed real.** `ChatService._code_state` is an in-memory dict; on reconnect `on_join` only emitted `exercise.starter_code`, discarding any code the AI had written during the session.

**Changes:**
- `backend/src/aibil/storage/base.py` — added `save_code_snapshot` and `get_code_snapshot` to the `ConversationRepository` protocol.
- `backend/src/aibil/storage/sqlite.py` — added migration for `code_snapshot_language` and `code_snapshot_content` columns on `sessions`; implemented `save_code_snapshot` and `get_code_snapshot` on `SqliteRepository`.
- `backend/src/aibil/orchestration/chat_service.py` — `_handle_code_emission` calls `self._repo.save_code_snapshot(...)` after each emission; `on_join` calls `self._repo.get_code_snapshot(...)` and emits the snapshot if present, falling back to `starter_code` otherwise.
- `backend/tests/test_chat_service_pair.py` — added `save_code_snapshot`/`get_code_snapshot` to `FakeRepo`; added two new tests: one confirming the snapshot is restored on reconnect, one confirming the fallback to starter code when no snapshot exists.

**Test results:** 1 new test red before fix, both green after.

---

## Issue 4: `build_pair_coder_persona` accepts but silently ignores `exercise` and `competence` parameters

**Confirmed real.** The function body used only `mode`; `exercise` and `competence` were accepted but discarded. The call site carried `# type: ignore[arg-type]`.

**Changes:**
- `backend/src/aibil/personas/pair_coder.py` — removed `exercise` and `competence` parameters; removed unused `TYPE_CHECKING` import block.
- `backend/src/aibil/orchestration/chat_service.py` — updated call to `build_pair_coder_persona(mode)`, removing the `# type: ignore` comment.
- `backend/tests/test_pair_coder_persona.py` — updated all six persona tests to call `build_pair_coder_persona("driver")` / `build_pair_coder_persona("navigator")`; removed the now-unused `_make_exercise` helper and `Exercise` import.

**Test results:** 6 tests red before fix (wrong arg count), all green after.

---

## Issue 5: `update_exercise` route passes all fields on every PUT, including unset ones

**Confirmed real.** `body.model_dump()` serialised absent optional fields as `None`, so a partial `PUT` body (e.g. `{"title": "x"}`) would overwrite `description`, `topics`, `manager_prompt`, etc. with `None`.

**Changes:**
- `backend/src/aibil/exercise/routes.py` — changed `body.model_dump()` → `body.model_dump(exclude_unset=True)` in the `update_exercise` handler.
- `backend/tests/test_exercise_routes.py` — added `test_partial_update_does_not_erase_unset_fields` which sends `{"title": "Updated"}` and asserts `description` and `topics` are preserved.

**Test results:** 1 new test red before fix, green after.

---

## Issue 6: `build_default_registry()` does not register a `pair_coder` persona

**Confirmed real.** `build_default_registry()` only registered `"student"` and `"supervisor"`; calling `registry.resolve("pair-abc")` raised `KeyError: 'pair_coder'`.

**Changes:**
- `backend/src/aibil/personas/registry.py` — imported `build_pair_coder_persona`; added `"pair_coder": build_pair_coder_persona("driver")` to `build_default_registry()`.
- `backend/tests/test_pair_coder_persona.py` — added two tests: `test_default_registry_resolves_pair_conv_id` and `test_default_registry_pair_coder_has_driver_prefill`.

**Test results:** 2 new tests red before fix (KeyError), green after.

---

## Issue 7: Switching tabs in `ExerciseConfigView` does not clear the error message

**Confirmed real.** The `useEffect` on `activeTab` called `setLoading(true)` and `setShowForm(false)` but not `setError(null)`, leaving error banners from a previous tab visible.

**Changes:**
- `frontend/src/views/ExerciseConfigView.tsx` — added `setError(null)` to the tab-switch `useEffect`.
- `frontend/src/views/ExerciseConfigView.test.tsx` — added a new `describe` block "tab switching" with one test confirming the error is cleared after switching tabs.

**Test results:** 1 new test red before fix, green after.

---

## Full Test Suite Results

### Backend

```
130 passed in 24.75s
```

### Frontend

```
Test Files  19 passed (19)
Tests  200 passed (200)
```

All issues addressed. No regressions.
