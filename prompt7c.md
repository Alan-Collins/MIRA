# Step 7c — Frontend Controls & Manager Visibility

## Context

Steps 7a and 7b are complete. The summarization pipeline is fully wired:
- `EndSession` is already defined in `backend/src/aibil/ws/protocol.py` and `frontend/src/lib/protocol.ts`.
- The `EndSession` handler in `backend/src/aibil/ws/handler.py` already triggers the pipeline.
- `ProfileRepository` is at `request.app.state.profile_repo`; the unified profile is stored with `persona_name = "unified"`.

This step adds the user-facing "End Session" button and the manager-facing profile viewer.

## Task

### 1. End Session button — `MainView.tsx` and `PairCodingView.tsx`

Add an "End Session" button to both views. When clicked it should:
1. Send `{ type: 'end_session', conv_id: convId }` via the existing `send()` hook (same pattern as `archive_session` calls in both files).
2. Call `navigate('user-home')` (imported from `../lib/navigate`, already used in both files).

Use the `btn-danger` button style from `docs/style-guide.md`. Place the button in the `<TopBar>` children slot — both views already pass children to `<TopBar>` in their active-session render branch (see the existing `Start Again` / `Run` buttons for the pattern).

### 2. Manager API route — add to `backend/src/aibil/manager/user_routes.py`

Add a new endpoint to the existing `user_routes.py` file (prefix `/manager/users`):

```
GET /manager/users/{user_id}/profile
```

- Protect with `Depends(require_role("manager"))` — identical to every other route in that file.
- Call `await request.app.state.profile_repo.get_profile(user_id, "unified")`.
- Always return HTTP 200 with body `{ "profile_text": <str> | null }`.

Response model:
```python
class ProfileResponse(BaseModel):
    profile_text: str | None
```

### 3. Learning Profile tab — `frontend/src/views/ReportingView.tsx`

The user detail section is an inline expanded row rendered when `selectedUserId === row.user_id` (lines 142–171). Currently it shows only a session table. Add a tab strip that switches between a **"Sessions"** tab (existing session table, unchanged) and a **"Learning Profile"** tab.

The "Learning Profile" tab should:
- Fetch `GET /manager/users/{user_id}/profile` with `authHeaders()` when the tab is first selected (lazy — do not fetch on row expand).
- Display `profile_text` inside a `<pre className="profile-text">` block.
- Show a loading state while fetching and a `"No profile yet."` message when `profile_text` is `null`.

Add a CSS rule for `.profile-text` in the existing reporting stylesheet:
```css
.profile-text {
  white-space: pre-wrap;
  font-family: var(--font-mono);
  font-size: var(--text-sm);
  background: var(--surface-2);
  padding: var(--space-3);
  border-radius: var(--radius-sm);
  margin: 0;
}
```
Use token names from `docs/style-guide.md` — adjust if the exact variable names differ from what is defined in `frontend/src/styles/tokens.css`.

## Testing

Follow the TDD workflow in `CLAUDE.md`: write tests first, confirm red, implement, confirm green, run full suite.

### Frontend

Add to **`frontend/src/views/MainView.test.tsx`**:
- "End Session button sends `end_session` message" — assert `send` is called with `{ type: 'end_session', conv_id: <id> }`.
- "End Session button navigates to user-home" — assert `navigate` is called with `'user-home'`.

Add the same two tests to **`frontend/src/views/PairCodingView.test.tsx`** (or create it if it does not exist, following `MainView.test.tsx` conventions).

### Backend

Add to **`backend/tests/test_manager_routes.py`** (create if it does not exist, following the aiosqlite + FastAPI `TestClient` pattern used in other route tests):
- `test_profile_returns_null_when_absent` — no profile row exists; endpoint returns `{ "profile_text": null }`.
- `test_profile_returns_text_when_present` — insert a `learning_profiles` row with `persona_name = "unified"`; endpoint returns the correct `profile_text`.
- `test_profile_requires_manager_role` — a user-role token receives 403.

### Run full suites after green
```bash
cd backend && uv run pytest
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
```
