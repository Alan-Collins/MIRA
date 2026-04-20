# Step 4 — Pair Coding Scenario: User Acceptance Testing Script

## Prerequisites

Before starting, have the application running:

```bash
# Terminal 1 — backend
cd backend
cp .env.example .env          # set ANTHROPIC_API_KEY if not already set
uv run uvicorn aibil.server:app --host localhost --port 8765 --reload

# Terminal 2 — frontend
cd frontend
npm run dev                   # http://localhost:5173
```

You will need two accounts:
- A **manager** account (to configure exercises)
- A **user** account (to experience the learning scenario)

If accounts don't exist, create them via the `/register` endpoint or through an existing manager flow.

---

## Section 1 — Exercise Config: Pair Coding Tab

**Goal:** Verify that the Exercise Configuration view now has a Pair Coding tab and that Pair Coding exercises can be created, edited, activated, and deleted.

### 1.1 — Tab bar is visible

1. Log in as a manager.
2. Navigate to Exercise Configuration (from Manager Home).
3. Look at the top of the main content area.

**Pass:** Two tabs are visible: "TA Office Hours" and "Pair Coding". The "TA Office Hours" tab appears selected by default.

**Fail:** Only one section is shown, or the tabs are missing.

---

### 1.2 — TA Office Hours tab is unaffected

1. Verify you are on the "TA Office Hours" tab.
2. Confirm the exercise list and form look exactly as before (title, description, topics, manager prompt fields).

**Pass:** Existing TA exercises are listed. Creating/editing an exercise shows the original four fields (Title, Description, Topics, Manager prompt). No new fields appear.

**Fail:** TA exercises are missing, or new Pair Coding fields appear in the TA form.

---

### 1.3 — Create a Pair Coding exercise

1. Click the "Pair Coding" tab.
2. Click "New exercise".
3. Fill in the form:
   - **Title:** `Linked List — Driver`
   - **Description:** `Build a singly linked list together.`
   - **Mode:** `Driver (AI writes code)`
   - **AI competence:** `Medium — competent`
   - **Starter code:**
     ```python
     class Node:
         pass

     class LinkedList:
         pass
     ```
   - **Manager prompt:** `Keep explanations brief.`
4. Click "Save".

**Pass:** The new exercise appears in the Pair Coding list. The list card shows the title. No error message appears.

**Fail:** Save fails with an error, the exercise doesn't appear, or the form fields (Mode, AI competence, Starter code) are absent.

---

### 1.4 — Mode and competence are shown on the exercise card

1. After saving in 1.3, locate the exercise card for "Linked List — Driver".

**Pass:** A line below the description reads something like `Mode: driver · Competence: medium`.

**Fail:** Mode/competence are not displayed on the card.

---

### 1.5 — Edit a Pair Coding exercise

1. Click "Edit" on the "Linked List — Driver" exercise.
2. Change Mode to `Navigator (AI guides)` and Title to `Linked List — Navigator`.
3. Click "Save".

**Pass:** The card in the list now shows "Linked List — Navigator" and the meta line shows `Mode: navigator`.

**Fail:** Changes are not persisted, or the form doesn't pre-populate the existing values.

---

### 1.6 — Activate a Pair Coding exercise

1. Click "Activate" on the "Linked List — Navigator" exercise.

**Pass:** The card gains an "Active" badge. No other Pair Coding exercise shows "Active".

**Fail:** Activation fails, or the "Active" badge doesn't appear.

---

### 1.7 — Switching tabs clears the exercise list

1. While on the "Pair Coding" tab, click "TA Office Hours".
2. Then click "Pair Coding" again.

**Pass:** The Pair Coding exercise list reloads and shows the correct exercises each time. There is no bleed-over between tabs.

**Fail:** Wrong exercises appear after switching, or the list is empty when it should not be.

---

### 1.8 — Delete a Pair Coding exercise

1. Create a second Pair Coding exercise titled `Temp Exercise`.
2. Click "Delete" on it.
3. Confirm the deletion in the dialog.

**Pass:** The exercise disappears from the list. If it was active, the active-exercise warning is shown in the confirmation dialog.

**Fail:** Exercise is not removed, or no confirmation dialog appears.

---

## Section 2 — User Home: Pair Coding Card

**Goal:** Verify that the Pair Coding card on the user home page reflects the active exercise state.

### 2.1 — Card is inactive when no Pair Coding exercise is active

1. Using the manager account, ensure no Pair Coding exercise is active (delete all or deactivate by activating a different kind).
2. Log in as a user (or navigate to user home if already there).

**Pass:** The Pair Coding card shows a "Not currently active." badge. The card is visually dimmed. Clicking it does nothing.

**Fail:** The card is clickable when no exercise is active, or the badge is missing.

---

### 2.2 — Card is active when an exercise is activated

1. As manager, activate a Pair Coding exercise (e.g. "Linked List — Navigator" from section 1).
2. As user, refresh or navigate to user home.

**Pass:** The Pair Coding card shows the exercise title (e.g. "Linked List — Navigator"), loses the inactive badge, and is visually active. Clicking it navigates to the Pair Coding view.

**Fail:** Card still shows as inactive, the title doesn't appear, or clicking has no effect.

---

## Section 3 — Pair Coding View: Navigator Mode

**Goal:** Verify the AI acts as a text-only guide while the user writes code.

*For this section, ensure a Pair Coding exercise is active with Mode = Navigator.*

### 3.1 — View loads with editable code panel

1. As a user, navigate to the Pair Coding view.

**Pass:**
- A monospace editable textarea is visible in the left column where the code panel normally appears.
- The textarea is blank (or shows starter code if configured).
- A "Run" button is visible in the top bar.
- The terminal panel is visible below the code area.
- The chat panel is on the right.

**Fail:** The code area is read-only, or the view doesn't load.

---

### 3.2 — Starter code is pre-populated

*Requires the active exercise to have starter code configured.*

1. With the "Linked List — Navigator" exercise active (which has starter code), navigate to the Pair Coding view.

**Pass:** The textarea is pre-populated with the starter code from the exercise config.

**Fail:** The textarea is empty despite starter code being configured.

---

### 3.3 — User can type in the code panel

1. Click into the code textarea.
2. Type or edit some code (e.g. add `def append(self): pass` inside the `LinkedList` class).

**Pass:** The textarea accepts input. The text appears as typed. No page navigation or error occurs.

**Fail:** The textarea is read-only, or input is blocked.

---

### 3.4 — Sending a message bundles the current code

1. With some code in the textarea, type a chat message: `I added an append method — does it look right?`
2. Press Enter (or click Send).

**Pass:**
- The chat input clears.
- Your message appears in the chat panel (just the text you typed, not the bundled format).
- The AI receives both your message and the code. The AI's response discusses the code you provided (e.g. mentions `append`, linked list, etc.).
- The AI does **not** write any code back — it gives text guidance only (navigator mode).

**Fail:** The AI ignores the code and answers generically, or the AI writes code back to the panel.

---

### 3.5 — Empty code panel sends a plain message

1. Clear the code textarea entirely.
2. Type a chat message: `What should I do first?`
3. Send it.

**Pass:** The AI responds with text guidance. The AI's response does not contain `[CODE CHANGE]` or any reference to a code block that wasn't there.

**Fail:** The message is rejected when no code is present, or `[CODE CHANGE]` appears in an unexpected place.

---

### 3.6 — Run button executes the current code

1. Type valid Python code in the textarea:
   ```python
   print("Hello from pair coding!")
   ```
2. Click the "Run" button in the top bar.

**Pass:** Within a few seconds the terminal panel shows:
- A `stdin` line like `python3 solution.py`
- A `stdout` line with `Hello from pair coding!`

No chat message is sent. The AI does not respond.

**Fail:** Nothing happens when Run is clicked, the terminal shows an error unrelated to the code, or a chat message is sent.

---

### 3.7 — Run button executes code with a runtime error

1. Replace the textarea content with:
   ```python
   print(1 / 0)
   ```
2. Click "Run".

**Pass:** The terminal shows a `stderr` line containing `ZeroDivisionError`.

**Fail:** The error is silently swallowed, or the application crashes.

---

## Section 4 — Pair Coding View: Driver Mode

**Goal:** Verify the AI writes code while the user directs.

*For this section, activate a Pair Coding exercise with Mode = Driver.*

### 4.1 — AI response updates the code panel

1. Navigate to the Pair Coding view.
2. Send the message: `Write a Node class with a value and next pointer.`

**Pass:**
- The AI responds with a chat message explaining what it wrote.
- The code panel (textarea) is updated with the code the AI produced.
- The terminal runs the code and shows output (stdout/stderr).

**Fail:** The AI only responds with text and no code appears in the panel, or the code panel is not updated.

---

### 4.2 — AI does not ask the user to write code

1. Send a vague message: `Start working on the linked list.`

**Pass:** The AI produces code in the panel and explains its approach. It does not respond with "You should write..." or ask the user to implement something themselves.

**Fail:** The AI instructs the user to write code instead of writing it itself.

---

### 4.3 — Null code field is handled gracefully

1. Send a message that warrants a text-only reply: `Can you explain what a linked list is?`

**Pass:** The AI sends a chat message with an explanation. The code panel is **not** cleared or overwritten. No error appears.

**Fail:** The code panel is cleared, an error is thrown, or the page crashes.

---

## Section 5 — Session Persistence

### 5.1 — History is replayed on reconnect

1. Have a conversation (either mode) — send at least 2 messages and receive 2 replies.
2. Reload the page (F5 / Cmd+R).

**Pass:** The chat history is restored in the panel. Previous messages from both the user and "Pair Coder" are visible.

**Fail:** The chat is empty after reload.

---

### 5.2 — Code state is restored on reconnect

**Case A — No AI code written yet (first join):**

1. Navigate to the Pair Coding view with an exercise that has starter code configured.
2. Do not send any messages.
3. Reload the page.

**Pass:** The textarea shows the starter code after reconnect.

**Fail:** The textarea is empty after reload.

**Case B — AI has written code during the session (driver mode):**

1. Activate a Driver mode exercise with starter code.
2. Navigate to the Pair Coding view.
3. Send a message such as `Write a Node class.` and wait for the AI to respond and update the code panel.
4. Note the AI-written code now visible in the textarea. Reload the page.

**Pass:** The textarea shows the **AI-written code** after reconnect — not the original starter code.

**Fail:** The textarea reverts to the starter code or is empty after the AI has written code.

---

## Section 6 — Regression Check

### 6.1 — TA Office Hours scenario still works

1. As manager, ensure a TA Office Hours exercise is active.
2. As user, navigate to TA Office Hours.

**Pass:** The TA Office Hours view loads with the read-only code panel and the AI responds as a student persona. No regressions from step 4 changes.

**Fail:** The TA view is broken, the code panel is editable, or the AI behaves like a pair coder.

---

### 6.2 — Backend test suite

```bash
cd backend && uv run pytest
```

**Pass:** All tests pass (expected: 130).

**Fail:** Any test failure.

---

### 6.3 — Frontend test suite

```bash
cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test
```

**Pass:** All tests pass (expected: 200).

**Fail:** Any test failure.

---

## Summary Checklist

| # | Area | Pass | Fail | Explanation/Details |
|---|---|---|---|---|
| 1.1 | Tab bar visible in Exercise Config | | | |
| 1.2 | TA Office Hours tab unaffected | | | |
| 1.3 | Create Pair Coding exercise | | | |
| 1.4 | Mode/competence shown on card | | | |
| 1.5 | Edit Pair Coding exercise | | | |
| 1.6 | Activate Pair Coding exercise | | | |
| 1.7 | Tab switching reloads correct list | | | |
| 1.8 | Delete Pair Coding exercise | | | |
| 2.1 | User home card inactive when no active exercise | | | |
| 2.2 | User home card active when exercise activated | | | |
| 3.1 | Pair Coding view loads with editable panel | | | |
| 3.2 | Starter code pre-populated | | | |
| 3.3 | User can type in code panel | | | |
| 3.4 | Message bundles code in navigator mode | | | |
| 3.5 | Empty code panel sends plain message | | | |
| 3.6 | Run button executes code | | | |
| 3.7 | Run button shows runtime errors | | | |
| 4.1 | AI updates code panel in driver mode | | | |
| 4.2 | AI does not ask user to write code | | | |
| 4.3 | Null code field handled gracefully | | | |
| 5.1 | Chat history replayed on reconnect | | | |
| 5.2 | Starter code re-emitted on reconnect | | | |
| 6.1 | TA Office Hours scenario unaffected | | | |
| 6.2 | Backend test suite: 130 passed | | | |
| 6.3 | Frontend test suite: 200 passed | | | |
