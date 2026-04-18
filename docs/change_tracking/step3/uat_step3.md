# UAT Script — Step 3: TA Office Hours Exercise Configuration

## Setup

Start both servers before running any checks.

```bash
# Terminal 1 — backend
cd backend
cp .env.example .env          # if not already done; set ANTHROPIC_API_KEY
uv run uvicorn aibil.server:app --host localhost --port 8765 --reload

# Terminal 2 — frontend
cd frontend
npm run dev
```

Open **http://localhost:5173** in a browser. Open browser DevTools (F12) → Network tab,
so you can inspect API calls where noted.

Default credentials seeded at startup:
- **Manager:** username `admin`, password `changeme`
- **User:** any account you create, or use the admin account in "View as User" mode

---

## Section 1 — Manager home: Exercise Configuration card

### 1.1 Exercise Configuration card is active and clickable

**Steps:**
1. Navigate to http://localhost:5173
2. Log in as `admin` / `changeme`
3. Observe the Manager home page card grid

**Success:** The "Exercise Configuration" card element has CSS class `card--active` and a `role="button"` attribute. It does NOT have `aria-disabled="true"` and contains no `<span class="badge">` with text "Coming soon". Clicking it navigates to a new page titled "Exercise Configuration".

**Failure:** Card has class `card--inactive`, has `aria-disabled="true"`, shows a "Coming soon" badge, or clicking does nothing.

---

## Section 2 — Exercise Configuration page

### 2.1 Page loads and shows empty state

**Steps:**
1. From the Manager home, click **Exercise Configuration**

**Success:** Page loads with a "New exercise" button and a message indicating no exercises exist (e.g., "No exercises yet.").

**Failure:** Page errors, shows a spinner forever, or shows phantom exercise entries.

---

### 2.2 Create a new exercise

**Steps:**
1. On the Exercise Configuration page, click **New exercise**
2. A form appears. Fill it in:
   - **Title:** `Python Fundamentals`
   - **Description:** `Core Python concepts for beginners`
   - **Topics** (one per line):
     ```
     The difference between mutable and immutable types
     How list comprehensions work
     What a decorator does
     ```
   - **Manager prompt:** `Keep your questions focused on Python only. Do not ask about Bash.`
3. Click **Save**

**Success:**
- Form disappears
- The exercise `Python Fundamentals` appears in the list
- The exercise's list item has class `exercise-card` but NOT `exercise-card--active`; no `<span class="badge badge--active">` is present for it
- No page errors in the console

**Failure:** Form submits but exercise does not appear; console shows a network error; page crashes.

---

### 2.3 Create a second exercise

**Steps:**
1. Click **New exercise** again
2. Fill in:
   - **Title:** `Bash Basics`
   - **Topics:**
     ```
     The difference between single and double quotes in Bash
     How pipes work
     What stdin, stdout, and stderr are
     ```
3. Click **Save**

**Success:** Both `Python Fundamentals` and `Bash Basics` appear in the list. Neither list item has class `exercise-card--active` and neither contains a `<span class="badge badge--active">`.

**Failure:** Second exercise does not appear, or first exercise disappears.

---

### 2.4 Activate an exercise

**Steps:**
1. Click **Activate** on `Python Fundamentals`

**Success:**
- `Python Fundamentals` list item has class `exercise-card--active` and contains `<span class="badge badge--active">Active</span>`
- `Bash Basics` list item does NOT have `exercise-card--active` and has no `badge--active` element
- There is exactly one `badge--active` element in the list

**Failure:** Both items have `exercise-card--active`, neither does, or the page errors.

---

### 2.5 Activate a different exercise deactivates the first

**Steps:**
1. Click **Activate** on `Bash Basics`

**Success:**
- `Bash Basics` list item has class `exercise-card--active` and contains `<span class="badge badge--active">Active</span>`
- `Python Fundamentals` list item does NOT have `exercise-card--active`; it has no `badge--active` element and shows an "Activate" button

**Failure:** Both items have `exercise-card--active` simultaneously.

---

### 2.6 Edit an exercise — update title

**Steps:**
1. Click **Edit** on `Python Fundamentals`
2. Verify the form pre-fills with the existing title, topics, and manager prompt
3. Change the title to `Python Fundamentals — Updated`
4. Click **Save**

**Success:**
- Form closes
- Exercise appears in the list with the new title `Python Fundamentals — Updated`
- Topics and other fields are preserved

**Failure:** Form opens blank (pre-fill missing); title does not update after save; other fields are wiped.

---

### 2.7 Edit an exercise — clear a nullable field

**Steps:**
1. Click **Edit** on `Python Fundamentals — Updated`
2. Verify the **Manager prompt** field is pre-filled with `Keep your questions focused on Python only. Do not ask about Bash.`
3. Clear the **Manager prompt** field (select all and delete)
4. Click **Save**
5. Click **Edit** on `Python Fundamentals — Updated` again

**Success:**
- Form closes after save
- Re-opening the form shows the **Manager prompt** field is empty (not the old text)

**Failure:** After saving with an empty Manager prompt, re-opening the form still shows the old prompt text. This would indicate the clear was not persisted.

---

### 2.8 Back navigation

**Steps:**
1. Click **Back** on the Exercise Configuration page

**Success:** Returns to the Manager home page.

**Failure:** Navigates to wrong page, or produces an error.

---

### 2.9 Error feedback on save failure

> **Note:** This check requires temporarily breaking the API. The easiest way is to stop the backend server mid-session.

**Steps:**
1. On the Exercise Configuration page, click **New exercise**
2. Fill in a title and click **Save** while the backend is unreachable (stop the server just before clicking Save, or use browser DevTools → Network → set offline mode)

**Success:**
- The form remains open (it does not close)
- An error message appears on the page (e.g. "Save failed (…)" or a network error)
- No phantom exercise appears in the list

**Failure:** The form closes silently; no error message is shown; the exercise does not appear in the list and the manager has no indication of what went wrong.

---

## Section 3 — User home: active exercise reflection

### 3.1 TA card shows "Not currently active" when no exercise is active

**Steps:**
1. Go to the Exercise Configuration page and confirm no exercise is currently active (or deactivate all by activating neither — you cannot directly deactivate, so create a fresh state by restarting the backend with a clean DB, **or** simply proceed after step 2.5 above where `Bash Basics` is active and skip to 3.2)

> **Shortcut for this check:** From the manager home, click **View as User**. Before any exercise is active the TA card must be inactive. If you have already activated one, use the API directly:
> ```
> curl -s http://localhost:8765/exercises/active?kind=ta_office_hours \
>   -H "Authorization: Bearer <your-token>"
> ```
> If the response is `null`, proceed with this check.

**Steps (if no active exercise):**
1. Click **View as User** from the manager home (or log in as a regular user)
2. Observe the TA Office Hours card

**Success:** Immediately after navigation, the TA Office Hours card subtitle text is "Loading…" (the
card class may be transitional). Once the fetch resolves (typically under one second), the card has
class `card--inactive`, `aria-disabled="true"`, and contains a `<span class="badge">` with text
"Not currently active." The card does NOT have `role="button"`.

**Failure:** Card has class `card--active` or `role="button"` when no exercise is active. Also a
failure if "Not currently active." is present in the DOM *before* "Loading…" has appeared (loading
guard missing — the card skipped straight to the inactive state without a loading phase).

---

### 3.2 TA card shows exercise title when an exercise is active

**Steps:**
1. Ensure `Bash Basics` is the active exercise (from Section 2.5 above)
2. Click **View as User** from the manager home (or log in as a regular user and hard-refresh the page)
3. Observe the TA Office Hours card

**Success:** Immediately after the hard refresh, the card subtitle text is "Loading…". Once the fetch
resolves, the card has class `card--active`, a `role="button"` attribute, no `aria-disabled`
attribute, and a `<p class="card__subtitle">` whose text is `Bash Basics`.

**Failure:** After load, card has class `card--inactive` or `aria-disabled="true"`; subtitle is
missing or contains the wrong exercise name; "Not currently active." appears at any point when
`Bash Basics` is active.

---

## Section 4 — Dynamic persona: exercise topics and manager prompt

> This section requires a live Anthropic API key in `.env`.

### 4.1 Student asks only about topics defined in the active exercise

**Pre-condition:** `Bash Basics` is the active exercise, with topics: pipes, stdin/stdout/stderr, single vs double quotes.

**Steps:**
1. From the User home, click the TA Office Hours card
2. Send the opening message: `Hi, I'm here for office hours.`
3. Observe the student's first reply

**Success:** The student's opening question is about one of the three Bash topics (pipes, stdin/stdout/stderr, or quoting). It does **not** ask about Python topics such as decorators, list comprehensions, or type hints.

**Failure:** The student asks about a Python topic; or the student produces an error/JSON parse failure.

---

### 4.2 Manager prompt constrains student behaviour

**Pre-condition:** `Python Fundamentals — Updated` is the active exercise. Its manager prompt says "Keep your questions focused on Python only. Do not ask about Bash."

**Steps:**
1. Go back to Exercise Configuration and activate `Python Fundamentals — Updated`
2. Return to User home (hard-refresh if needed)
3. Click the TA Office Hours card
4. Send a few messages, or click **Clear chat** then try a fresh session

**Success:** The student only asks about Python topics (mutability, decorators, list comprehensions). Even if you steer the conversation toward Bash, the student declines or redirects back to Python.

**Failure:** The student asks about Bash topics; manager prompt appears to have no effect.

---

### 4.3 Default topics used when no exercise is active

**Pre-condition:** No exercise is active (restart the backend with a fresh SQLite file, e.g., `AIBIL_DB_PATH=/tmp/fresh.sqlite uv run uvicorn ...`).

**Steps:**
1. Log in and go directly to the TA Office Hours URL (bypass the greyed-out card by navigating manually if needed, or temporarily set `taActive` to true in the source)

> **Easier alternative:** Check the backend logs. When no exercise is active, the log from `chat_service.py` will show `exercise=None`; when one is active it will show the exercise id.

**Success:** Without an active exercise the student asks about the hardcoded default topics (list vs tuple, type hints, `if __name__ == '__main__'`, etc.).

**Failure:** Student asks about exercise-specific topics even when none is active; or errors out.

---

## Section 5 — API checks (curl / DevTools)

These checks verify the HTTP API behaves correctly for non-manager users and unauthenticated requests.

### 5.1 `GET /exercises/active` is accessible to regular users

**Steps:**
1. In DevTools Network tab, reload the User home page
2. Look for a request to `/exercises/active?kind=ta_office_hours`

**Success:** The request returns HTTP 200 (with a JSON body that is either `null` or an exercise object).

**Failure:** Request returns 401 or 403.

---

### 5.2 `GET /exercises` (list) is blocked for regular users

```bash
TOKEN=$(curl -s -X POST http://localhost:8765/auth/login \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"changeme"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")

# Create a regular user first via the API (or use an existing one)
# Then get a regular-user token and try:
curl -s http://localhost:8765/exercises?kind=ta_office_hours \
  -H "Authorization: Bearer $TOKEN"
# (This uses the manager token — should return 200 with a list)

# Without a token:
curl -s -o /dev/null -w "%{http_code}" http://localhost:8765/exercises?kind=ta_office_hours
```

**Success:** Unauthenticated request returns `401`. Manager token returns `200` with a JSON array.

**Failure:** Unauthenticated request returns `200` or `404`.

---

### 5.3 `user_id` is stored on sessions

```bash
# Connect via WebSocket (use wscat or a browser session), then inspect the SQLite DB:
sqlite3 backend/aibil.sqlite "SELECT conv_id, kind, user_id FROM sessions ORDER BY rowid DESC LIMIT 5;"
```

**Success:** After completing a TA Office Hours session as `admin`, the sessions table row shows `user_id = 'admin'`.

**Failure:** `user_id` column is `NULL` for sessions created after this update.

---

## Section 6 — Regression checks

These verify that existing features still work after the changes.

### 6.1 Login still works for both roles

**Steps:** Log out, log back in as `admin`. Verify you land on Manager home.

**Success:** Login succeeds, correct landing page shown.

### 6.2 Supervisor chat still opens

**Steps:**
1. Log in, go to TA Office Hours, send a message
2. Click **Ask supervisor**
3. Verify the supervisor popup opens and can respond

**Success:** Popup opens; supervisor responds to a message.

### 6.3 Code execution still works

**Steps:**
1. In TA Office Hours, send a message that prompts the student to show code (e.g., "Can you show me an example?")
2. Wait for a reply that includes Python or Bash code
3. Verify the code appears in the code panel and terminal output appears

**Success:** Code panel populates; terminal panel shows output.

### 6.4 Clear chat still works

**Steps:**
1. Send a message in TA Office Hours
2. Click **Clear chat** and confirm
3. Verify the chat history is empty

**Success:** Chat clears; terminal and code panels also clear.
