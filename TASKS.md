# TASKS — Delete Exercise + Manager Return Banner

## Investigation

- [x] Confirm `frontend/src/styles/components.css` exists and whether it is already imported in `index.css`
- [x] Confirm `frontend/src/views/ExerciseConfigView.test.tsx` exists or needs to be created
- [x] Confirm `frontend/src/components/ManagerBanner.test.tsx` does not already exist

---

## Feature 1: Delete Exercise

### Backend — tests (write first, confirm red)

- [x] Add `test_delete_removes_exercise` to `backend/tests/test_exercise_repository.py`
- [x] Add `test_delete_nonexistent_is_silent` to `backend/tests/test_exercise_repository.py`
- [x] Add `test_delete_exercise_success` (204, exercise gone from list) to `backend/tests/test_exercise_routes.py`
- [x] Add `test_delete_exercise_not_found` (404) to `backend/tests/test_exercise_routes.py`
- [x] Add `test_delete_requires_manager` (403 for non-manager) to `backend/tests/test_exercise_routes.py`
- [x] Run new backend tests and confirm they **fail** (red)

### Backend — implementation

- [x] Add `async def delete(self, exercise_id: int) -> None` to `backend/src/aibil/storage/exercise_repository.py`
- [x] Add `DELETE /exercises/{exercise_id}` endpoint to `backend/src/aibil/exercise/routes.py` (204, 404, manager-only)
- [x] Run new backend tests and confirm they **pass** (green)
- [x] Run full backend suite and confirm no regressions: `cd backend && uv run pytest`

### Frontend — tests (write first, confirm red)

- [x] Add `test_delete_button_opens_confirmation_dialog` to `frontend/src/views/ExerciseConfigView.test.tsx`
- [x] Add `test_delete_active_exercise_shows_extra_warning` (active badge → warning text in dialog) to `ExerciseConfigView.test.tsx`
- [x] Add `test_delete_inactive_exercise_no_extra_warning` to `ExerciseConfigView.test.tsx`
- [x] Add `test_delete_confirm_calls_api_and_refreshes` (mocked DELETE + re-fetch) to `ExerciseConfigView.test.tsx`
- [x] Add `test_delete_cancel_closes_dialog` (no API call) to `ExerciseConfigView.test.tsx`
- [x] Run new frontend tests and confirm they **fail** (red)

### Frontend — implementation

- [x] Add `deleteTarget` state (`Exercise | null`) to `ExerciseConfigView.tsx`
- [x] Add `handleDeleteConfirm()` function to `ExerciseConfigView.tsx`
- [x] Add **Delete** button (`btn-danger`) to each `exercise-card__actions` in `ExerciseConfigView.tsx`
- [x] Add confirmation dialog (with active-exercise extra warning) to `ExerciseConfigView.tsx`

### CSS

- [x] Check/create `frontend/src/styles/components.css`; ensure it is imported in `index.css`
- [x] Add `.btn-danger` style to `components.css`
- [x] Add `.modal-overlay`, `.modal`, `.modal-actions` styles to `components.css`
- [x] Add `.warning-message` style to `components.css`

### Frontend — confirm tests pass

- [x] Run new frontend tests and confirm they **pass** (green)
- [x] Run full frontend suite and confirm no regressions

---

## Feature 2: Manager Return Banner

### Frontend — tests (write first, confirm red)

- [x] Create `frontend/src/components/ManagerBanner.test.tsx`
- [x] Add test: `renders return button when role is manager`
- [x] Add test: `renders nothing when role is user`
- [x] Add test: `return button navigates to manager-home`
- [x] Run new frontend tests and confirm they **fail** (red)

### Frontend — implementation

- [x] Create `frontend/src/components/ManagerBanner.tsx`
- [x] Create `frontend/src/styles/manager-banner.css` with `.manager-banner` styles
- [x] Add `@import './manager-banner.css';` to `frontend/src/styles/index.css`
- [x] Import and render `<ManagerBanner />` at top of `frontend/src/views/UserHomeView.tsx`
- [x] Import and render `<ManagerBanner />` before `<TopBar>` in `frontend/src/views/MainView.tsx`

### Frontend — confirm tests pass

- [x] Run new frontend tests and confirm they **pass** (green)
- [x] Run full frontend suite and confirm no regressions

---

## Verification

- [x] Run full backend test suite: `cd backend && uv run pytest` — 96 passed
- [x] Run full frontend test suite: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` — 187 passed
- [ ] Manual: create two exercises, delete non-active one → gone from list
- [ ] Manual: activate an exercise, delete it → active-exercise warning shown in dialog; confirm → list shows no active badge, user home shows "Not currently active"
- [ ] Manual: open delete dialog, click Cancel → no change
- [ ] Manual: log in as manager, click "View as User" → banner visible on user home page
- [ ] Manual: from user home (as manager), navigate to TA Office Hours → banner visible on chat page
- [ ] Manual: click "Return to Manager View" → lands on manager home page
- [ ] Manual: log in as regular user → no banner visible on any user page

---

## Commit

- [ ] Commit all changes with `--author="Claude_Bot <claude_bot@anthropic.com>"`
