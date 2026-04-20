# Step 4 — Missing UAT Coverage

These scenarios are not covered by the existing UAT script. Each section follows the same format as the main UAT script. All tests assume the application is running (see Prerequisites in `uat_script.md`).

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

**Goal:** Verify the user's experience when they reload the page after the AI has written code that differs from the starter code.

*This section requires a Driver mode exercise with starter code configured (e.g., the "Linked List — Driver" exercise from section 1 of the main UAT script, with starter code set to `class Node: pass`).*

### C.1 — Code panel state after AI rewrites code and user reconnects

1. Activate the driver-mode exercise with starter code.
2. As user, navigate to the Pair Coding view.
3. Confirm the textarea shows the starter code (e.g., `class Node: pass`).
4. Send the message: `Write a Node class with value and next pointer.`
5. Wait for the AI to respond and for new code to appear in the textarea (it should differ from the starter code).
6. Note the code now visible in the textarea. Then reload the page (F5 / Cmd+R).

**Pass (current expected behaviour):** After reload, the textarea shows the **starter code** again, not the code the AI wrote. A note is shown or the user understands this is a known limitation.

**Fail (regression):** The page crashes, the code panel is completely blank when starter code was configured, or the code panel shows garbled content.

**Note:** Preserving AI-written code across page reloads is not implemented in step 4. The expected outcome is that the panel reverts to starter code. This test documents the current behaviour so that a future regression (e.g., the panel becoming blank or crashing) can be caught.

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
