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

## Section A — Filename Consistency

**Goal:** Verify that the filename shown in the code panel header matches the filename shown in the terminal stdin line.

### A.1 — Terminal stdin matches code panel filename

1. As manager, activate a Pair Coding exercise (any mode).
2. As user, navigate to the Pair Coding view.
3. Type the following in the code textarea:
   ```python
   print("filename check")
   ```
4. Click the "Run" button.
5. Observe both the code panel header badge (top-right of the code area) and the terminal stdin line that appears.

**Pass:** Both the header badge and the terminal stdin line show the same filename. For example, if the header shows `solution.py`, the terminal should show `python3 solution.py`.

**Fail:** The header badge shows `solution.py` but the terminal shows `python3 question.py` (or any other mismatch). This indicates the backend uses a different filename for code execution than the one displayed in the editor.

---

## Section B — Pair Coding Without Starter Code

**Goal:** Verify that a pair coding exercise with no starter code is handled correctly — the code panel starts empty and the user can write code from scratch.

### B.1 — Create a Pair Coding exercise without starter code

1. As manager, navigate to Exercise Configuration → Pair Coding tab.
2. Click "New exercise".
3. Fill in:
   - **Title:** `Navigator — No Starter`
   - **Description:** `Build something from scratch.`
   - **Mode:** `Navigator (AI guides)`
   - **AI competence:** `Medium — competent`
   - **Starter code:** *(leave completely blank)*
   - **Manager prompt:** *(leave blank)*
4. Click "Save".
5. Click "Activate" on the new exercise.

**Pass:** Exercise is saved and activated without error.

**Fail:** Save or activation fails.

---

### B.2 — Code panel is empty on join when no starter code is configured

1. With the `Navigator — No Starter` exercise active, log in as a user and navigate to the Pair Coding view.

**Pass:** The code textarea is completely empty when the view loads. No starter code appears.

**Fail:** The textarea contains text that was not configured as starter code, or an error appears.

---

### B.3 — User can write and run code from a blank panel

1. With the `Navigator — No Starter` exercise active, navigate to the Pair Coding view.
2. Click into the empty textarea and type:
   ```python
   x = 10
   print(x)
   ```
3. Click "Run".

**Pass:** The terminal shows `10` in stdout. No error about missing starter code.

**Fail:** The Run button is disabled, the terminal shows an error unrelated to the code, or the code panel is not editable.

---

## Section C — Reconnect After AI Has Written Code (Driver Mode)

**Goal:** Verify that AI-written code is preserved across a page reload in driver mode.

*This section requires a Driver mode exercise with starter code configured (e.g., the "Linked List — Driver" exercise from section 1 of the main UAT script, with starter code set to `class Node: pass`).*

### C.1 — AI-written code is restored on reconnect

1. Activate the driver-mode exercise with starter code.
2. As user, navigate to the Pair Coding view.
3. Confirm the textarea shows the starter code (e.g., `class Node: pass`).
4. Send the message: `Write a Node class with value and next pointer.`
5. Wait for the AI to respond and for the new code to appear in the textarea.
6. Note the AI-written code now visible in the textarea. Reload the page (F5 / Cmd+R).

**Pass:** After reload, the textarea shows the **AI-written code**, not the original starter code. The chat history is also restored.

**Fail:** The textarea reverts to the original starter code after reload, or the textarea is blank, or the page crashes.

---

## Section D — Multiple Driver Mode Turns (Code Evolution)

**Goal:** Verify that the code panel correctly updates through multiple back-and-forth turns with the AI in driver mode.

*Requires a Driver mode exercise to be active.*

### D.1 — Code panel updates with each AI response

1. As user, navigate to the Pair Coding view with a Driver mode exercise active.
2. Send the message: `Write a function that returns the square of a number.`
3. Wait for the AI to write code and for the terminal to run it.
4. Note the code in the textarea. Send the message: `Now modify it to return the cube instead.`
5. Wait for the AI to update the code.

**Pass:**
- After step 3, the textarea contains a squaring function.
- After step 5, the textarea is updated to contain a cubing function. The previous squaring code is replaced, not appended.
- The terminal re-runs the new code automatically and shows the updated output.

**Fail:** The code panel is not updated after the second AI response, the code is appended rather than replaced, or the terminal does not re-run the new code.

---

## Section E — Error State Behaviour When Switching Tabs

**Goal:** Verify that error messages from one tab do not persist confusingly when the user switches to another tab.

### E.1 — Error clears on tab switch

1. As manager, navigate to Exercise Configuration.
2. On the "TA Office Hours" tab, click "New exercise".
3. Leave the Title field blank and click "Save". The form should show a validation error (or submit and fail).
4. If a save-error banner appears (e.g., "Save failed"), do not dismiss it.
5. Click the "Pair Coding" tab.

**Pass:** The error message from the TA Office Hours tab is no longer visible after switching to the Pair Coding tab.

**Fail:** The error banner persists on the Pair Coding tab, giving the false impression that the Pair Coding view is in an error state.

---

## Section F — Tab Switch With Unsaved Form Changes

**Goal:** Verify that switching tabs while a form is open and partially filled in does not cause data to be saved unexpectedly or state to bleed across tabs.

### F.1 — Unsaved form is discarded when switching tabs

1. As manager, navigate to Exercise Configuration → TA Office Hours tab.
2. Click "New exercise" and type `Partially Typed` in the Title field. Do not click Save.
3. Click the "Pair Coding" tab.
4. Click the "TA Office Hours" tab.

**Pass:** The form is closed. The exercise list shows no "Partially Typed" exercise. No data was saved.

**Fail:** A "Partially Typed" exercise appears in the list, the partially filled form is still visible, or the application throws an error.

---

## Section G — Clearing a Field on Exercise Edit

**Goal:** Verify that editing an exercise to intentionally clear a previously set field (e.g., removing starter code) works correctly and persists.

### G.1 — Clearing starter code on edit saves correctly

1. As manager, ensure a Pair Coding exercise exists with starter code configured (e.g., the exercise from section 1 of the main UAT script).
2. Click "Edit" on that exercise.
3. Select all text in the Starter code textarea and delete it, leaving it blank.
4. Click "Save".
5. As user, navigate to the Pair Coding view.

**Pass:** The code textarea is empty when the view loads. The starter code that was previously configured no longer appears.

**Fail:** The old starter code reappears, or the exercise card still shows the old starter code value, or the save fails.

---

## Section H — Navigator Mode Competence Variation

**Goal:** Verify that the AI's guidance quality visibly reflects the configured competence level.

*Requires two Pair Coding exercises to be created: one with Low competence, one with High competence, both Navigator mode.*

### H.1 — Low competence AI asks for clarification and shows uncertainty

1. Create and activate a Navigator exercise with **Competence: Low**.
2. As user, navigate to the Pair Coding view.
3. Type the following in the textarea:
   ```python
   def add(a, b):
       return a + b
   ```
4. Send the message: `Is this implementation correct?`

**Pass:** The AI's response demonstrates uncertainty, asks a clarifying question, or points out a concern about edge cases in a tentative way. The AI does NOT present itself as highly confident.

**Fail:** The AI responds with high confidence and no uncertainty, suggesting the competence setting is being ignored.

---

### H.2 — High competence AI mentions edge cases and trade-offs

1. Create and activate a Navigator exercise with **Competence: High**.
2. As user, navigate to the Pair Coding view.
3. Send the message: `I want to implement a cache using a Python dict. What approach should I use?`

**Pass:** The AI's response proactively mentions trade-offs or edge cases (e.g., cache eviction, thread safety, memory limits). The response is specific and technically thorough.

**Fail:** The AI gives a generic, shallow answer with no mention of nuances, suggesting it is not behaving at high competence.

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
| A.1 | Terminal stdin matches code panel filename | | | |
| B.1 | Create exercise without starter code | | | |
| B.2 | Code panel empty when no starter code configured | | | |
| B.3 | User can write and run code from blank panel | | | |
| C.1 | AI-written code restored on reconnect (driver) | | | |
| D.1 | Code panel updates with each AI response | | | |
| E.1 | Error clears on tab switch | | | |
| F.1 | Unsaved form discarded on tab switch | | | |
| G.1 | Clearing starter code on edit saves correctly | | | |
| H.1 | Low competence AI shows uncertainty | | | |
| H.2 | High competence AI mentions edge cases | | | |
