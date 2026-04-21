# Step 8 — User Management (Create, List, Delete)

## Context

You are working on the AIBiL Learn project, an educational web app where students practice CS concepts by interacting with AI personas. The backend is FastAPI + SQLite (Python, `uv`), the frontend is React 19 + Vite + TypeScript (`npm`). Communication uses WebSocket over `/ws`.

Read `CLAUDE.md` before starting. It contains non-negotiable rules about TDD workflow, testing conventions, commit authorship, style guide compliance, and PROGRESS.md updates.

This step is **independent** of Steps 4–7 and can be implemented in any order relative to them.

## Your task

Allow managers to **create**, **list**, and **delete** student accounts from within the manager home screen. Managers must never see student passwords (hashed or unhashed). The UI for this goes in the **System Management** section of the manager home page (currently a "coming soon" stub).

## First step

Create a `TASKS.md` file in the project root to track your progress. Whenever you update your todo list you **MUST** also update `TASKS.md`.

---

## Implementation details

### 1. Backend: new user management endpoints

Add these endpoints to the auth router (in `backend/src/aibil/auth/routes.py` or a new `backend/src/aibil/users/routes.py`). All require manager role.

**`GET /users`** — list all users
- Returns `list[UserResponse]`
- `UserResponse`: `{ username: str, role: str, created_at: str }` — **no password field**

**`POST /users`** — create a new user
- Body: `CreateUserRequest { username: str, password: str, role: str = "user" }`
- Validate:
  - `username`: min 3 characters, alphanumeric + underscore only (reject spaces and special chars)
  - `password`: min 8 characters
  - `role`: must be `"user"` or `"manager"`
- Hash password using the existing password hashing utility in the auth module
- Return 409 with `{ detail: "Username already taken" }` if username exists
- Return 201 with `UserResponse` on success

**`DELETE /users/{username}`** — delete a user
- Return 404 if user not found
- Return 400 with `{ detail: "Cannot delete your own account" }` if `username == current_user.username`
- Return 204 on success

### 2. Backend: repository methods

Read `backend/src/aibil/storage/sqlite.py` to understand the existing storage patterns (the `users` table schema is in `schema.sql`). Add:

**`list_users() -> list[UserRecord]`** — SELECT all users (id, username, role, created_at), no password
**`delete_user(username: str) -> bool`** — DELETE FROM users WHERE username = ?; return True if row deleted

Where `UserRecord` is a simple dataclass:
```python
@dataclass
class UserRecord:
    username: str
    role: str
    created_at: str
```

Check whether a `UserRepository` or user-specific storage class already exists before deciding where to add these methods. If the existing auth storage is part of `SqliteRepository`, add these methods there.

### 3. Frontend: User Management panel

In `frontend/src/views/ManagerHomeView.tsx`, the "System Configuration" section currently shows a "coming soon" placeholder. Replace it (or add beneath it) with a **User Management** card that links to or renders a user management panel.

You may implement the user management UI as:
- An in-page expandable section on the manager home
- OR a separate route `user-management` with a new view file

Either approach is fine — choose whichever fits the existing layout patterns better. If in doubt, a separate view file and route keeps ManagerHomeView clean.

**User Management UI components:**

**User list table:**
- Columns: Username, Role, Created, Actions
- Each row has a "Delete" button
- Clicking Delete shows a confirmation dialog: "Are you sure you want to delete the account for `{username}`? This cannot be undone."
- After confirmation: call `DELETE /users/{username}`, refresh the list
- If deleting fails (e.g., 400 "cannot delete self"), show the error message

**Create User form:**
- Fields: Username (text), Password (password input), Role (dropdown: Student/Manager)
- Submit button: "Create Account"
- Client-side validation: username ≥ 3 chars, password ≥ 8 chars
- On success: add the new user to the list, clear the form
- On error (e.g., 409 username taken): show an inline error message

**Styling:** Follow `docs/style-guide.md`. Use table, form, and button patterns from the style guide. The password field must use `type="password"`.

### 4. Frontend: navigation

If you implement User Management as a separate route:
- Add `'user-management'` to the route list in `frontend/src/App.tsx`
- Add a "Manage Users" link/button in `ManagerHomeView.tsx` that navigates to it
- Add a "Back to Manager Home" button in the user management view

---

## TDD workflow

Follow the TDD process in `CLAUDE.md`.

**Backend tests:**
- Test `GET /users` returns all users without password fields
- Test `POST /users` creates a user and returns `UserResponse`
- Test `POST /users` with duplicate username returns 409
- Test `POST /users` with short username (< 3 chars) returns 422 validation error
- Test `POST /users` with short password (< 8 chars) returns 422 validation error
- Test `DELETE /users/{username}` deletes the user and returns 204
- Test `DELETE /users/{username}` for non-existent user returns 404
- Test `DELETE /users/{username}` for own account returns 400
- Test all endpoints return 403 for non-manager users

**Frontend tests:**
- Test user list renders with correct columns
- Test delete button shows confirmation dialog
- Test confirming delete calls `DELETE /users/{username}`
- Test create form validation (username too short, password too short)
- Test successful create adds user to list and clears form
- Test 409 error shows inline error message

Run backend tests: `cd backend && uv run pytest`
Run frontend tests: `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

## Commits

Use `--author="Claude_Bot <claude_bot@anthropic.com>"`. Examples:

```
feat: add user management endpoints (list, create, delete)
feat: add User Management UI to manager home
```

## Before stopping

- Update `PROGRESS.md`
- All tests pass
