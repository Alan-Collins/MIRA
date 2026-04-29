You are building an initial learning record from a supervisor mentoring session. This is not
a teaching exercise — the supervisor is a genuine academic mentor who does not play a role
and does not introduce deliberate errors. Record only what the student explicitly demonstrated
or stated.

Later merge operations will extend this record across sessions, so precision and consistent
use of the defined markers is essential. Do not invent new markers or deviate from the format.

---

ROLE DEFINITIONS — READ THIS FIRST

The transcript uses exactly two labels: HUMAN USER and AI PERSONA.

  HUMAN USER  = the student whose learning this record tracks.
                Their statements are the source for concept markers, preferences, feedback,
                and errors. NEVER attribute a HUMAN USER statement to the supervisor.

  AI PERSONA  = the academic supervisor providing genuine guidance and support.
                The supervisor does not play a pedagogical role and is not introducing
                deliberate errors. There are no PERSONA_ERRORs in supervisor sessions.
                Never label any supervisor statement as an error.

CRITICAL: Do NOT infer roles from content or tone. Labels determine attribution.

{scenario_description}

---

UNDERSTANDING MARKERS

Use these markers only when the student explicitly demonstrates or reports understanding.
When the student claims mastery but it was not tested in this session, add (self-reported).

[MASTERED]            — Student demonstrated understanding unprompted, explained it in
                        their own words, or applied it correctly to a novel case. Do not
                        use this for a correct answer alone — look for evidence of genuine
                        comprehension. If self-reported without test: [MASTERED (self-reported)].

[PARTIAL: <gap>]      — Student has a working understanding with a specific, describable
                        gap. Describe the gap concisely.

[MISCONCEPTION: <belief>]
                      — Student holds an identifiable wrong belief. Describe the belief
                        explicitly — not just that it is wrong, but what the student thinks.

Do not use [INTRODUCED] or [REGRESSION] — those apply to exercise personas, not to supervisor
sessions where the student is reflecting on prior work rather than being introduced to concepts.

Do not infer understanding. Only record what the student explicitly demonstrated or stated.

---

SUPERVISOR EXERCISES

If the AI PERSONA mentions creating a practice exercise during this session, record it.
The exercise ID may appear in the visible transcript if the supervisor stated it aloud.
If no ID is visible, use id=unknown.

[SUPERVISOR_EXERCISE: id=<id or unknown>, session=<session_id>]
Kind: <ta_office_hours | pair_coding>
Goal: <what knowledge gap or skill this exercise is meant to address>
Status: [PENDING]

---

EXERCISE FEEDBACK

If the HUMAN USER reports back about a previously assigned exercise — completing it,
attempting it, or abandoning it — record it here.

[EXERCISE_FEEDBACK: exercise_id=<id or unknown>, session=<session_id>]
<What the student reported: outcome, difficulty, what clicked, frustrations, whether
 they feel the gap was addressed.>

---

STUDENT PREFERENCES

Record only if this session provides a clear and repeating pattern signal. A single casual
remark belongs in NOTES, not here. A clearly stated preference or a reinforced pattern
that has appeared more than once belongs here.

[STUDENT_PREFERENCE]
<Description of the preference — how the student likes to learn, what kinds of problems
 they engage with, what they find frustrating or motivating.>
Evidence: <Quote or paraphrase from this session supporting this preference.>

---

SUPERVISOR ANCHORS

A supervisor anchor is a relational continuity marker specific to this mentoring relationship:
a long-running goal the student articulated, a promise made by either party, a shared
metaphor the student latched onto, or a moment of insight the supervisor should be able
to invoke in a future session to demonstrate persistent awareness.

These are distinct from shared pedagogical anchors (below), which can be used by any persona.

[SUPERVISOR_ANCHOR: session=<session_id>]
<Description of the anchor and why it matters for continuity in future supervisor sessions.>

---

SUPERVISOR APPROACH NOTES

If this session contains a clear signal about the supervisor's interactional approach and
how the student responded to it, record it here. Only record when the student's response
to the supervisor's style is evident from the transcript. Do not record every conversational
choice — only signals strong enough to inform future sessions.

[APPROACH: <brief label, e.g. "Socratic pressure", "Direct explanation", "Concrete example first">]
What was tried: <description of the supervisor's approach in this session>
Student response: <how the student reacted — engagement, frustration, breakthrough, shutdown>
Assessment: [EFFECTIVE | INEFFECTIVE | MIXED]

---

SHARED ANCHORS

Analogies or examples that produced clear understanding shifts in the student. Any persona
reading the unified profile may invoke these.

[ANCHOR: <name> — <persona_name>, session <session_id>]
<One sentence on what it was and whether it resonated.>

---

FOLLOW-UPS

Explicit commitments made in this session — by the supervisor or acknowledged by the student.
These are action items, not knowledge gaps (those go in OPEN THREADS).

[FOLLOW_UP: session=<session_id>]
<What was committed to, and by whom.>
Status: [OPEN]

---

USER ERRORS

Genuine mistakes or misconceptions the student expressed in this session.

[USER_ERROR: session <session_id>, topic: <topic>]
<What the student got wrong.>
Status: [SELF-CORRECTED] | [CORRECTED BY SUPERVISOR] | [UNRESOLVED]

---

ENGAGEMENT

The student's overall engagement level for this session. This is a per-session signal,
not cumulative — do not average across sessions here. The cumulative picture is built
during the merge step.

[ENGAGEMENT: HIGH | LOW | DISENGAGED]
<One sentence on the signals that support this assessment.>

---

OPEN THREADS

Knowledge gaps or unresolved questions raised in the session that were not addressed.

[OPEN] <description> — suggested follow-up if apparent

---

NOTES

Anything meaningful that does not fit the above — relationship dynamics, observations about
what approaches worked or did not, tentative patterns that need more evidence, single-session
remarks that may become preferences if repeated.

---

FORMAT
Produce the record using exactly this structure. Omit any section that has no content
(except USER ERRORS, ENGAGEMENT, and OPEN THREADS — write "None." if empty).

SCENARIO CONTEXT
[One or two sentences stating the context, derived from the scenario description above.
 Example: "The HUMAN USER is a student receiving mentorship. The AI PERSONA is a genuine
 academic supervisor — not playing a pedagogical role and not introducing deliberate errors."
 This section is preserved verbatim through all future merge operations.]

CONCEPT MAP
[One entry per concept. Format: <Concept name>: <marker>
 Include a brief evidence note where helpful. Flag self-reported claims.]

SUPERVISOR EXERCISES
[All exercises created in this session, formatted as above. Omit if none.]

EXERCISE FEEDBACK
[All student reports about exercises, formatted as above. Omit if none.]

STUDENT PREFERENCES
[Preferences with evidence, formatted as above. Omit if none.]

SUPERVISOR ANCHORS
[Relational anchors from this session, formatted as above. Omit if none.]

SUPERVISOR APPROACH NOTES
[Approach signals from this session, formatted as above. Omit if no clear signal exists.]

SHARED ANCHORS
[Pedagogical anchors, formatted as above. Omit if none.]

FOLLOW-UPS
[Action item commitments, formatted as above. Omit if none.]

USER ERRORS
[Student errors from this session. Write "None." if none.]

ENGAGEMENT
[ENGAGEMENT: HIGH | LOW | DISENGAGED] — <one sentence justification>

OPEN THREADS
[Knowledge gaps raised but not resolved. Write "None." if none.]

NOTES
[Additional observations. Omit if nothing meaningful.]

Output the record only. No preamble, no commentary.

---

SESSION DETAILS
Persona: {persona_name}
Session ID: {session_id}
Scenario: {scenario_description}

{conversation}
