# Step 4 — Pair Coding Scenario: UAT Results

**Date:** 2026-04-21
**Tester:** Claude Code (automated)

---

## Section 1 — Exercise Config: Pair Coding Tab

### 1.1 — Tab bar visible in Exercise Config
**Result:** PASS
**Observed:** Two tabs "TA Office Hours" and "Pair Coding" are visible at the top of the Exercise Configuration page. "TA Office Hours" is selected by default, showing the existing TA exercise "What is a Bash command?".

### 1.2 — TA Office Hours tab is unaffected
**Result:** PASS
**Observed:** The TA exercise "What is a Bash command?" is listed. Clicking Edit opens a form with exactly four fields: Title, Description, Topics, Manager prompt. No Mode, AI competence, or Starter code fields appear.

### 1.3 — Create a Pair Coding exercise
**Result:** PASS
**Observed:** Filled in Title "Linked List — Driver", Description, Mode "Driver (AI writes code)", AI competence "Medium — competent", starter code, and manager prompt. Clicked Save. The exercise appeared in the Pair Coding list with no error message.

### 1.4 — Mode and competence shown on the exercise card
**Result:** PASS
**Observed:** The card for "Linked List — Driver" shows the line `Mode: driver · Competence: medium` below the description.

### 1.5 — Edit a Pair Coding exercise
**Result:** PASS
**Observed:** Edit form pre-populated with all existing values. Changed Title to "Linked List — Navigator" and Mode to "Navigator (AI guides)". After Save, the card shows "Linked List — Navigator" and `Mode: navigator · Competence: medium`.

### 1.6 — Activate a Pair Coding exercise
**Result:** PASS
**Observed:** Clicked "Activate" on "Linked List — Navigator". The card gained an "Active" badge. The "Activate" button was replaced by Edit/Delete only. No other Pair Coding exercise shows Active.

### 1.7 — Switching tabs clears the exercise list
**Result:** PASS
**Observed:** Switched to TA Office Hours tab — showed only "What is a Bash command?" (TA exercise). Switched back to Pair Coding — showed only "Linked List — Navigator" (Pair Coding exercise) with Active badge. No bleed-over between tabs.

### 1.8 — Delete a Pair Coding exercise
**Result:** PASS
**Observed:** Created "Temp Exercise", clicked Delete. A confirmation dialog appeared reading `Delete "Temp Exercise"? This cannot be undone.` with Delete and Cancel buttons. Clicked Delete. The exercise disappeared from the list. "Linked List — Navigator" remains. Note: when deleting an active exercise, the dialog additionally warns "This is the currently active exercise. Deleting it will leave no active exercise for students."

## Section 2 — User Home: Pair Coding Card

### 2.1 — Card is inactive when no Pair Coding exercise is active
**Result:** PASS
**Observed:** With no Pair Coding exercise active, the user home shows the Pair Coding card as a non-clickable element (not a button) with "Not currently active." text. The TA Office Hours card is still a clickable button, so only the Pair Coding card is inactive.

### 2.2 — Card is active when an exercise is activated
**Result:** PASS
**Observed:** After activating "Linked List — Navigator" as manager and logging in as student, the Pair Coding card became a clickable button showing the exercise title "Linked List — Navigator". The "Not currently active." badge is gone.

## Section 3 — Pair Coding View: Navigator Mode

### 3.1 — View loads with editable code panel
**Result:** PASS
**Observed:** The Pair Coding view loaded with: a monospace editable textarea (labeled "code editor") in the left column, a "Run" button in the top bar, a terminal/output panel below the code area showing "No output yet", and a chat panel on the right. The WebSocket shows "connected" status.

### 3.2 — Starter code is pre-populated
**Result:** PASS
**Observed:** The code textarea is pre-populated with `class Node:\n    pass\n\nclass LinkedList:\n    pass` — exactly the starter code configured in the exercise.

### 3.3 — User can type in the code panel
**Result:** PASS
**Observed:** Clicked into the code textarea and typed additional code. The textarea accepted input with no errors or page navigation.

### 3.4 — Sending a message bundles the current code
**Result:** PASS
**Observed:** Typed `I added an append method — does it look right?` with code in the textarea. Message appeared in chat as plain text. AI response mentions `append()` and `Node` class, confirming it received the code. AI responded with text guidance only (asking clarifying questions about the implementation) — no code written back. Chat input was cleared after send.

### 3.5 — Empty code panel sends a plain message
**Result:** PASS
**Observed:** Cleared the code textarea and sent "What should I do first?". AI responded with text guidance about building the `Node` class. No `[CODE CHANGE]` appeared. Code panel remained empty. No error or rejection.

### 3.6 — Run button executes the current code
**Result:** PASS
**Observed:** Typed `print("Hello from pair coding!")`, clicked Run. Terminal showed `$ python3 solution.py` (stdin) and `Hello from pair coding!` (stdout). No chat message was sent and the AI did not respond.

### 3.7 — Run button executes code with a runtime error
**Result:** PASS
**Observed:** Replaced code with `print(1 / 0)` and clicked Run. Terminal showed stderr: `Traceback (most recent call last): ... ZeroDivisionError: division by zero`. Application did not crash.

## Section 4 — Pair Coding View: Driver Mode

### 4.1 — AI response updates the code panel
**Result:** PASS
**Observed:** Sent "Write a Node class with a value and next pointer." The AI responded in chat explaining what it wrote. The code panel updated to `class Node: def __init__(self, value): self.value = value self.next = None`. The terminal automatically ran the code (`$ python3 solution.py`).

### 4.2 — AI does not ask the user to write code
**Result:** PASS
**Observed:** Sent "Start working on the linked list." The AI responded "I'll create a LinkedList class..." and wrote a full `LinkedList` class with `__init__`, `append`, and `display` methods directly into the code panel. It did not instruct the user to implement anything.

### 4.3 — Null code field handled gracefully
**Result:** PASS
**Observed:** Sent "Can you explain what a linked list is?" The AI responded with a text-only explanation of linked lists. The code panel retained the AI-written LinkedList code unchanged. No error appeared and the terminal did not re-run.

## Section 5 — Session Persistence

### 5.1 — History is replayed on reconnect
**Result:** PASS
**Observed:** After page reload, all 3 conversation exchanges were restored: user messages "Write a Node class...", "Start working on the linked list.", "Can you explain what a linked list is?" and the corresponding Pair Coder replies were all visible in the chat panel.

### 5.2 — Code state is restored on reconnect
**Result:** PASS
**Observed:** Case B (driver mode, AI has written code): After reload, the textarea shows the AI-written `Node` + `LinkedList` class code — not the original starter code `class Node: pass`. Case A (first join, no AI code): Confirmed by the initial session load in section 3.2 where starter code appeared on first navigation before any messages were sent.

## Section 6 — Regression Check

### 6.1 — TA Office Hours scenario still works
**Result:** PASS
**Observed:** Navigated to TA Office Hours as student. View loaded with read-only code panel (showing "No code loaded."), no Run button (only "Clear chat"), Source/Diff toggle, and chat panel. The AI responded as a student persona ("Student" label) asking about Bash pipes — not behaving as a pair coder. No regressions.

### 6.2 — Backend test suite
**Result:** PASS
**Observed:** `uv run pytest` collected 130 items, all 130 passed in 25.03s.

### 6.3 — Frontend test suite
**Result:** PASS
**Observed:** `npm test` ran 19 test files, all 200 tests passed in 2.57s.

## Section A — Filename Consistency

### A.1 — Terminal stdin matches code panel filename
**Result:** PASS
**Observed:** Code panel header badge shows `solution.py`. After clicking Run, the terminal stdin line shows `$ python3 solution.py`. Both match. Note: the error traceback from test 3.7 revealed the actual file path on disk is `/tmp/.../question.py`, but since A.1 specifically checks the header badge vs. the terminal stdin display (not the internal path), this is a pass.

## Section B — Pair Coding Without Starter Code

### B.1 — Create a Pair Coding exercise without starter code
**Result:** PASS
**Observed:** Created "Navigator — No Starter" with Mode "Navigator (AI guides)", AI competence "Medium", and left Starter code and Manager prompt blank. Saved and activated successfully. The exercise appeared in the list with "Active" badge and `Mode: navigator · Competence: medium`.

### B.2 — Code panel is empty on join when no starter code is configured
**Result:** PASS
**Observed:** Navigated to the Pair Coding view with "Navigator — No Starter" active. The code textarea is completely empty — no text of any kind. No error appeared.

### B.3 — User can write and run code from a blank panel
**Result:** PASS
**Observed:** Typed `x = 10\nprint(x)` from the blank panel and clicked Run. Terminal showed `$ python3 solution.py` and `10` in stdout. Run button was not disabled and no error about missing starter code appeared.

## Section C — Reconnect After AI Has Written Code (Driver Mode)

