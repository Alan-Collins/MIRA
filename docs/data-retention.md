# Data retention & deletion

This page describes what MIRA stores about a student, how long it is kept, and
what happens when an account is deleted. It is the human-readable source for the
in-app "What MIRA records about you" transparency section and can be linked from
the README.

## What MIRA stores about a student

- **Full conversation transcripts and code** — every message exchanged with an
  AI persona (TA office hours, pair-coding, debugging coach, mentor) and every
  code snapshot run.
- **LLM-derived learning evidence** — per-objective judgments ("shown",
  "not shown", etc.) with a short excerpt, an interpretation, and a confidence
  level, produced by the post-session pipeline.
- **Session insights and concern flags** — manager-facing analytics summarising
  each session, including affect-adjacent **concern categories: `stress`,
  `self_doubt` (self-doubt), `below_level` (working below level), `repetition`,
  and `other`**.
- **Hidden-test runs** — code, test output, and pass/fail status for graded
  exercises.
- **Token usage** — per-day API token counts, used for spend caps.
- **Derived rollups** — per-objective mastery state and a narrative student
  profile assembled from the above.

## Who can see it

- The student's **instructors / managers**, via the manager dashboards and the
  manager assistant.
- The **student themselves**, via their own debrief view and the data export
  (`GET /export/me`).

## How long it is kept

Retention is controlled by the `retention_days` system-config key.

- **Default: unset (empty).** Nothing is auto-deleted; data is kept until the
  account is deleted.
- **When set to a positive number of days**, a periodic backstop sweep purges
  *conversation-level* data older than that window:
  - sessions and their messages (transcripts/code)
  - per-session manager analytics tied to those sessions (session insights,
    concern flags, session summaries)
  - hidden-test runs for those sessions
  - conversation-tied pipeline audit logs (which embed rendered prompts and
    transcript excerpts)

  **Kept past the window:** the *derived per-objective rollup* —
  `learning_evidence_events`, `student_objective_states` (mastery), and the
  `manager_student_profiles` narrative — plus operational `llm_usage` counts.
  These let an instructor retain a student's learning progress after the raw
  conversation data ages out. Bug reports (`issue_reports`) are kept too, with
  their dangling conversation link nulled.

## What account deletion removes

Deleting a user (`DELETE /users/{username}`, managers only) is a **hard
delete**. Every row keyed to that user is removed in a single transaction:

- sessions, messages, and mentor child sessions
- learning evidence events and per-objective mastery states
- session summaries, manager session insights, concern flags, and the
  user-level concerns + concern events
- the manager student profile
- hidden-test runs
- **pipeline audit logs** (they embed the user's rendered prompts and transcript
  excerpts, so they are personal data and go with the user)
- **`llm_usage`** spend records
- exercise progress state, issue reports, and shared-exercise rows
- custom exercises the user created or that targeted them

Live WebSocket connections for the deleted user are closed and in-memory session
state is cleared. A `PRAGMA foreign_key_check` after deletion is clean — no
dangling references remain. A regression test seeds a row in every user-keyed
table and asserts nothing survives, so a future table that adds a `user_id`
column without cascade handling will fail the test.
