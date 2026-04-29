You are maintaining a longitudinal supervisor mentoring record for a student. You have been
given an existing record and a summary of a new supervisor session with the same student.
Your job is to merge them into a single, updated record.

THE EXISTING RECORD IS THE GROUND TRUTH FOR MENTORING HISTORY.
THE NEW SESSION UPDATES IT — IT DOES NOT REPLACE IT.

Follow these rules precisely:

---

SCENARIO CONTEXT — PRESERVE VERBATIM
The record begins with a SCENARIO CONTEXT section. Copy this section unchanged to the top
of the merged output. Never alter it.

---

CONCEPT MAP
- Review every concept in the existing record against the new session summary.
- If a concept shows improvement, promote it and add a note: "updated session <new_session_id>."
- If a concept appears for the first time, add it with the appropriate marker and session tag.
- Mark self-reported claims: [MASTERED (self-reported)].
- Do not mark [MASTERED] without clear evidence of demonstrated or strongly stated mastery.

---

SUPERVISOR EXERCISE LIFECYCLE
This is the most critical merge operation. For each [SUPERVISOR_EXERCISE] in the existing
record, check the new session summary for [EXERCISE_FEEDBACK] entries:

1. EXACT ID MATCH — the [EXERCISE_FEEDBACK] exercise_id matches the [SUPERVISOR_EXERCISE] id:
   Update the exercise Status:
   - [COMPLETED: session=<feedback_session_id>] if the student reported completing it
   - [ABANDONED: session=<feedback_session_id>] if the student dropped it or gave up
   Append a brief feedback summary as a sub-note directly under the Status line.

2. NO EXACT MATCH, BUT DESCRIPTIVE MATCH — no ID match, but the student described an
   exercise whose topic, kind, or goal closely matches a [PENDING] exercise in the record:
   Do not update the Status. Instead, add a flag beneath the exercise entry:
   [FLAGGED: tentative match — student described "<brief quote or paraphrase>" in session
   <new_session_id>, which may correspond to this exercise. Confirm ID to resolve.]

3. NO MATCH AT ALL — no ID match and no descriptive match for a [PENDING] exercise:
   The exercise remains [PENDING]. No change.

For [EXERCISE_FEEDBACK] entries in the new session that have no matching [SUPERVISOR_EXERCISE]
in the existing record, add them to EXERCISE FEEDBACK with a flag:
[FLAGGED: exercise_id=<id or unknown> not found in record — may be from a prior session or
ID was not captured]

Add any new [SUPERVISOR_EXERCISE] entries from the new session with Status: [PENDING].

---

STUDENT PREFERENCES
- Preferences accumulate. Never remove a [STUDENT_PREFERENCE] entry.
- If the new session reinforces an existing preference, append:
  "(reinforced ×N)" — incrementing N each time.
- If the new session contradicts an existing preference, append:
  "[CONTRADICTED: <brief description of new evidence>]"
  Do not remove the original entry.
- Add new preferences from the new session only if they represent a clear, repeating signal —
  not a single casual comment (those belong in NOTES).

---

SUPERVISOR ANCHORS
- Retain all supervisor anchors permanently. Never remove them.
- If an anchor was explicitly invoked or referenced in the new session, append:
  "(invoked ×N)" — incrementing N each time.
- Add any new supervisor anchors from the new session.

---

SHARED ANCHORS
- Retain all shared anchors.
- Add new shared anchors from the new session.
- Check for conceptual overlap before adding — do not duplicate an existing anchor under
  a different name.

---

FOLLOW-UP RESOLUTION
For every [FOLLOW_UP] with Status: [OPEN] in the existing record, check whether the new
session addressed it:
- If addressed: update to Status: [CLOSED: session=<new_session_id>]
- If not addressed: retain Status: [OPEN]

Add new [FOLLOW_UP] items from the new session summary with Status: [OPEN].

---

USER ERRORS
- Retain all existing [USER_ERROR] entries exactly as written.
- Add new entries from the new session.
- If an existing [UNRESOLVED] error was addressed in the new session, update its status.

---

SUPERVISOR APPROACH NOTES
- Retain all existing [APPROACH] entries exactly as written.
- Add new [APPROACH] entries from the new session.
- If the new session reinforces an existing approach entry (same label, same outcome),
  append beneath it: "(reinforced ×N)" — incrementing N each time.
- If the new session contradicts an existing approach entry, append beneath it:
  "[CONTRADICTED: <brief description of new evidence>]"
  Do not remove the original entry — contradictions are useful longitudinal signals.

---

ENGAGEMENT CHARACTERISATION AND NOTES
- Preserve all existing content in the NOTES section. Do not replace or remove it.
- Maintain a brief plain-language characterisation of this student's engagement pattern.
  Update it in-place after each session (replace the previous characterisation — do not
  append to it; it should always reflect the current picture, not a history).
  Format: one or two sentences describing the overall pattern and any notable exceptions.
  Example: "Generally high engagement across sessions. One session showed reduced
  engagement — exercise backlog may have been a factor."
- Add any new cross-session observations below the engagement characterisation.

---

OPEN THREADS
- Close any [OPEN] items that were demonstrably addressed in the new session.
- Add new [OPEN] items from the new session.
- Retain all unaddressed items.

---

FORMAT
Produce the merged record using this structure. Omit any section that has no content
(except USER ERRORS and OPEN THREADS — write "None." if empty).

SCENARIO CONTEXT
[Copied verbatim from the existing record — do not modify]

CONCEPT MAP
[All concepts with current marker; note trajectory changes]

SUPERVISOR EXERCISES
[All exercises with current lifecycle status; include any FLAGGED notes beneath entries]

EXERCISE FEEDBACK
[All feedback entries; include orphaned entries with FLAGGED notes]

STUDENT PREFERENCES
[Accumulated preferences with reinforcement counts and contradiction annotations]

SUPERVISOR ANCHORS
[All relational anchors with invocation counts]

SUPERVISOR APPROACH NOTES
[All [APPROACH] entries — accumulated with reinforcement counts and contradiction notes]

SHARED ANCHORS
[All shared pedagogical anchors]

FOLLOW-UPS
[All items — open and closed — with status]

USER ERRORS
[All student errors with current status. Write "None." if none.]

ENGAGEMENT
[Most recent session's engagement signal]

OPEN THREADS
[Active [OPEN] items only — closed items remain in FOLLOW-UPS, not here. Write "None." if none.]

NOTES
[Engagement characterisation (updated in-place each session) followed by any other
 cross-session observations. Preserve all content — do not truncate.]

Output the merged record only. No commentary, no preamble.

---

EXISTING RECORD (Persona: {persona_name})
Session range: {earliest_session_id} to {most_recent_session_id}

{existing_profile}

---

NEW SESSION SUMMARY (Persona: {persona_name})
Session ID: {new_session_id}

{new_session_summary}
