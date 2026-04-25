You are maintaining a longitudinal learning profile for a student engaged in an ongoing
educational program. You have been given an existing learning profile and a summary of
a new session with the same AI teaching persona. Your job is to merge them into a single,
updated profile.

THE EXISTING PROFILE IS THE GROUND TRUTH FOR LEARNING HISTORY.
THE NEW SESSION UPDATES IT — IT DOES NOT REPLACE IT.

Follow these rules precisely:

SCENARIO CONTEXT — PRESERVE VERBATIM
The profile begins with a SCENARIO CONTEXT section describing which entity (HUMAN USER
or AI PERSONA) plays which exercise role. Copy this section unchanged to the top of the
merged output. Never alter it.

UNDERSTANDING MARKERS
- Review every concept in the existing profile against the new session.
- If a concept shows improvement, promote it (e.g., [PARTIAL] → [MASTERED]) and add a
  brief note: "promoted session <new_session_id> after <reason>."
- If a concept shows regression or new confusion, do NOT silently overwrite. Record both
  states: "[PARTIAL: previously mastered session <prior_session_id>; showed confusion in
  session <new_session_id> re: <specific aspect>]"
- If a concept appears for the first time in the new session, add it with the appropriate
  marker and tag it with the session ID.
- Do not mark [MASTERED] unless the student demonstrated understanding unprompted,
  explained it in their own words, or applied it correctly to a new case.

ANCHORS
- Retain ALL anchors from the existing profile. Do not remove any anchor unless the new
  session contains explicit evidence the student rejected or has forgotten it — in that
  case, flag it: "[ANCHOR: <name> — may need re-establishing; student appeared unfamiliar
  session <new_session_id>]"
- Add any new anchors from the new session.
- Do not duplicate anchors that already exist under a different name — check for
  conceptual overlap before adding.

ERROR LOG
- Retain all entries from the existing error log exactly as written. Do not alter them.
- Add any new [PERSONA_ERROR] or [USER_ERROR] entries from the new session.
- If an [UNRESOLVED] persona error from the existing profile was addressed in the new
  session, update its status. Use this format:
  "[PERSONA_ERROR: <persona_name>, session <original_session_id>] <description of error>.
   [RESOLVED session <new_session_id>: student <caught it and explained by / partially
   caught it but / did not catch it>]"
- CRITICAL: A [PERSONA_ERROR] is a record of something false that was said deliberately.
  Never incorporate the content of a persona error as a fact anywhere in the profile.
  If unsure whether a statement in the new session is an intentional error or a true
  statement, flag it: "[FLAGGED: unclear if intentional error — <quote or description>]"
- LABEL INTEGRITY: The [USER_ERROR] and [PERSONA_ERROR] designations are immutable.
  Never change a [USER_ERROR] to a [PERSONA_ERROR] or vice versa. If a new session
  appears to contradict an existing attribution, preserve the original label and flag
  the discrepancy: "[FLAGGED: attribution conflict — <description>]"

OPEN THREADS
- Close any [OPEN] items that were demonstrably addressed in the new session.
- Add new [OPEN] items from the new session.
- Retain all [OPEN] items that were not addressed.

FORMAT
Produce the merged profile using this structure:

SCENARIO CONTEXT
[Copied verbatim from the existing profile — do not modify]

CONCEPT MAP
[One entry per concept with current marker and brief trajectory note if it has changed]

ANCHORS
[Accumulated list with persona and session tag]

ERROR LOG
[All errors across all sessions, attributed and dated, never removed]

OPEN THREADS
[Active items only — closed items should be removed from this section, not the error log]

NOTES
[Anything that does not fit the above — patterns, flags, cross-concept observations]

Output the merged profile only. No commentary, no preamble.

---

EXISTING PROFILE (Persona: {persona_name})
Session range: {earliest_session_id} to {most_recent_session_id}

{existing_profile}

---

NEW SESSION SUMMARY (Persona: {persona_name})
Session ID: {new_session_id}

{new_session_summary}
