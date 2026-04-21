# Step 9 — Settings Page and Change Password

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket over `/ws`.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

This step is **independent** of Steps 4–8 and can be implemented in any order relative to them.

## Your task

1. Add a **"Settings"** card to both the student home page (`UserHomeView.tsx`) and the manager home page (`ManagerHomeView.tsx`)
2. Clicking Settings navigates to a new `settings` route
3. The Settings page (`SettingsView.tsx`) has a **two-panel layout**: a left sidebar with category navigation and a main content panel. Currently only one category: "Account"
4. The "Account" category contains a **Change Password** form

The layout must be designed for future extensibility — more categories (e.g., "Notifications", "Appearance") should be addable by appending to the sidebar nav and adding a content component, without structural changes.

## First step

Create a `TASKS.md` file in the project root to track your progress. Whenever you update your todo list you **MUST** also update `TASKS.md`.

---

## Implementation details

### 1. Backend: change password endpoint

Add to `backend/src/aibil/auth/routes.py`:

```
POST /auth/change-password
```

- Requires authentication (any authenticated user, not just managers)
- Body: `ChangePasswordRequest { current_password: str, new_password: str }`
- Validate:
  - Verify `current_password` matches the stored hashed password for the current user. If not: return 400 with `{ detail: "Current password is incorrect" }`
  - `new_password` must be at least 8 characters. If not: return 422 validation error
- Hash `new_password` and update the user record
- Return 200 with `{ "message": "Password changed successfully" }`

Use the existing password hashing/verification utilities in the auth module.

### 2. Frontend: Settings card on home pages

**`frontend/src/views/UserHomeView.tsx`:** Add a "Settings" card alongside the existing exercise cards. The card should use the same card style as the other home page cards (as defined in `docs/style-guide.md`). Clicking it dispatches:
```typescript
window.dispatchEvent(new CustomEvent('aibil:navigate', { detail: 'settings' }))
```

**`frontend/src/views/ManagerHomeView.tsx`:** Same — add a Settings card.

### 3. Frontend: new settings route

In `frontend/src/App.tsx`, add `'settings'` to the route list and render `<SettingsView />` for it.

### 4. Frontend: `SettingsView.tsx`

Create `frontend/src/views/SettingsView.tsx`.

**Layout:** Two-panel, matching the design approach described below.
- **Left sidebar:** Fixed-width navigation panel listing settings categories. Each category is a clickable item. The currently selected category is visually highlighted.
- **Main panel:** Renders the selected category's content.

**CSS:** Create `frontend/src/styles/settings.css`. Import it in `frontend/src/styles/index.css`. Use CSS custom properties from `tokens.css` — do not use inline styles or Tailwind.

Suggested CSS class names (adapt to fit the style guide):
- `.settings-layout` — flex container, row direction
- `.settings-sidebar` — left column, fixed width (~200px), border-right
- `.settings-sidebar-nav` — list of categories
- `.settings-sidebar-item` — individual category link; add `.active` modifier for selected state
- `.settings-main` — right column, flex: 1, padding

**Categories (initial):** One category: "Account"

**"Account" category content:**

A Change Password form:
- Heading: "Change Password"
- Field: "Current Password" (type="password")
- Field: "New Password" (type="password")
- Field: "Confirm New Password" (type="password")
- Submit button: "Change Password"
- Client-side validation before submitting:
  - All fields required
  - New Password and Confirm New Password must match; if not: show inline error "Passwords do not match"
  - New Password must be ≥ 8 characters; if not: show inline error "Password must be at least 8 characters"
- On success: show a success message "Password changed successfully" and clear the form
- On 400 (wrong current password): show inline error "Current password is incorrect"
- On other error: show generic error "An error occurred. Please try again."

**Back navigation:** Include a "Back" button or link at the top of the Settings view that navigates to `user-home` (for students) or `manager-home` (for managers). To determine the user's role, read it from the JWT token or a local state — the role is stored in localStorage during login (check how `UserHomeView` and `ManagerHomeView` determine which home to show).

Alternatively, if role-based back navigation is complex, a simple "← Back to Home" that navigates to `user-home` is acceptable as a first pass (managers are also at `user-home` when they navigated from there — they can use the manager banner to return to manager home).

### 5. Extensibility note

The sidebar + main panel architecture is the only requirement for extensibility right now. Do not implement a search bar, collapsible sections, or sub-categories — these are possible future enhancements that the layout should not preclude.

---

## TDD workflow

Follow the TDD process in `CLAUDE.md`.

**Backend tests:**
- Test `POST /auth/change-password` with correct current password changes the password
- Test the new password is actually stored (verify by logging in with new password)
- Test `POST /auth/change-password` with wrong current password returns 400
- Test `POST /auth/change-password` with new password < 8 chars returns 422
- Test `POST /auth/change-password` requires authentication (returns 401 if not authenticated)

**Frontend tests:**
- Test Settings card appears in UserHomeView
- Test Settings card appears in ManagerHomeView
- Test Settings card navigates to `settings` route on click
- Test SettingsView renders sidebar with "Account" category
- Test selecting "Account" renders the Change Password form
- Test form validation: passwords not matching shows error
- Test form validation: short password shows error
- Test successful submit shows success message and clears form
- Test wrong current password shows inline error

Run backend tests: `cd backend && uv run pytest`
Run frontend tests: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Examples:

```
feat: add change-password endpoint
feat: add Settings page with two-panel layout and Change Password form
feat: add Settings card to student and manager home pages
```

## Before stopping

- Update `PROGRESS.md`
- All tests pass
- TypeScript compiles: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm run build`
