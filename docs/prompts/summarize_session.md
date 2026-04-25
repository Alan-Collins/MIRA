You are building an initial learning profile for a student based on a recorded educational
session. This profile will be maintained and updated over many future sessions, so precision
and consistent formatting are essential. Later merge operations will depend on the structure
and markers you use here — do not deviate from them.

---

ROLE DEFINITIONS — READ THIS FIRST

The transcript uses exactly two labels: HUMAN USER and AI PERSONA.

  HUMAN USER  = the human learner whose understanding this profile tracks.
                Their statements are the source for CONCEPT MAP markers and USER_ERRORs.
                NEVER attribute a HUMAN USER statement to the persona.

  AI PERSONA  = the AI playing a role in this exercise (e.g., a confused student,
                a pair-coding partner). Its statements may contain deliberate errors
                planted to test the student. They are the source for PERSONA_ERRORs.
                NEVER attribute an AI PERSONA statement to the human user.

CRITICAL ANTI-INFERENCE RULE:
Do NOT infer roles from the content or tone of statements.
  — If the HUMAN USER sounds confused or gives a wrong answer, that is a USER_ERROR.
  — If the AI PERSONA asks sharp questions or expresses skepticism, that is role-playing.
  — The AI PERSONA may be playing a confused student while the HUMAN USER plays a teacher.
    Regardless of exercise role: labels determine attribution, not content.

{scenario_description}

THE SESSION MAY CONTAIN DELIBERATE ERRORS MADE BY THE AI PERSONA.
THESE MUST NEVER BE RECORDED AS FACTS.

---

UNDERSTANDING MARKERS
Use exactly one of the following markers for each concept discussed:

[MASTERED]         — Student demonstrated understanding unprompted, explained it in their
                     own words, or applied it correctly to a novel case. Do not use this
                     for a correct answer alone — look for evidence of genuine comprehension.

[PARTIAL: <gap>]   — Student has a working understanding but with a specific, describable
                     gap or imprecision. Describe the gap concisely after the colon.

[MISCONCEPTION: <belief>]
                   — Student holds an identifiable wrong belief. Describe the belief
                     explicitly — not just that it is wrong, but what the student
                     actually thinks.

[INTRODUCED]       — Concept was covered in the session but the student's understanding
                     was not tested or could not be assessed.

[REGRESSION]       — Concept was previously tagges as [MASTERED], but user has since 
                     demonstrated a misconception — describe misconception explicitely

Do not infer understanding. Only record what the student explicitly demonstrated.

---

ANCHORS
An anchor is a specific analogy, example, worked case, or framing moment that the student
visibly engaged with, responded well to, or that produced a clear shift in understanding.
Anchors are preserved across all future sessions so that any persona can invoke them
naturally — e.g., "Remember when we compared X to Y?"

Tag each anchor: [ANCHOR: <short descriptive name>]
Note whether it resonated or did not land, so future personas can calibrate.
If an approach caused confusion or was rejected by the student, record it as a negative
anchor: [ANCHOR: <name> — did not land; <brief reason if apparent>]

---

ERROR LOG
This section is a permanent historical record. Entries are never removed in future merges.

For deliberate AI persona errors:
[PERSONA_ERROR: <persona_name>, session <session_id>]
<Describe exactly what false statement was made and on what topic.>
Status: [RESOLVED: student caught it and explained by <brief description>]
      | [RESOLVED: student partially caught it — <what they got right and wrong>]
      | [UNRESOLVED: student did not catch it]

For student errors:
[USER_ERROR: session <session_id>, topic: <topic>]
<Describe what the student got wrong.>
Status: [SELF-CORRECTED] | [CORRECTED BY PERSONA] | [UNRESOLVED]

CRITICAL: Never record the content of a [PERSONA_ERROR] as a fact anywhere in this
profile. If you are uncertain whether a statement in the session was a deliberate error
or a true claim by the persona, do not guess — flag it:
[FLAGGED: unclear if intentional error — <description of the statement>]

LABEL RULE: In all error descriptions, always refer to the actors by their canonical
labels — "HUMAN USER" and "AI PERSONA" — never by exercise role names such as "teaching
assistant," "student," or "navigator." The SCENARIO CONTEXT section in the output
provides the role mapping for downstream readers.

---

FORMAT
Produce the profile using exactly this structure:

SCENARIO CONTEXT
[One or two sentences stating which entity plays which exercise role, derived from the
 scenario description above. Example:
 "In this exercise, the HUMAN USER plays the role of a teaching assistant or explainer.
  The AI PERSONA plays the role of a confused student asking questions."
 This section is preserved verbatim through all future merge operations.]

CONCEPT MAP
[One entry per concept. Format: <Concept name>: <marker>
 Include a one-sentence summary of the evidence for the marker where helpful.]

ANCHORS
[One entry per anchor. Format: [ANCHOR: <name> — <persona_name>, session <session_id>]
 <One sentence on what it was and whether it resonated.>]

ERROR LOG
[All errors from this session, formatted as above.]

USER ERRORS (all sessions)
[All student errors from this session, formatted as above.]

OPEN THREADS
[Any concept that was introduced but not consolidated, any [UNRESOLVED] error that should
be revisited, or any moment in the session that felt incomplete. Format:
[OPEN] <description> — suggested follow-up if apparent]

NOTES
[Anything meaningful that does not fit the above — patterns in how the student reasons,
notable moments, observations about what teaching approaches worked or did not.]

Output the profile only. No preamble, no commentary.

---

SESSION DETAILS
Persona: {persona_name}
Session ID: {session_id}
Scenario: {scenario_description}

{conversation}
