# MIRA documentation

Four groups, by what you are trying to do.

## Authoring a course — [`authoring/`](authoring/)

For course managers setting up and running a course.

| Doc | What it covers |
|---|---|
| [Learning objectives & mastery criteria](authoring/authoring-learning-objectives.md) | **Start here.** The contract everything else reads from: how to phrase an objective, the verb vocabulary, and what makes a criterion gradeable. |
| [Writing effective exercises](authoring/authoring-exercises.md) | What makes an exercise produce real evidence, which kind suits which verb, wiring completion to criteria, and driving the AI drafter. |
| [Course materials & assignments](authoring/course-materials-and-assignments.md) | What MIRA does with uploaded notes, readings, briefs and solutions, and every lever over how they are processed. |
| [AI module review](authoring/module-review.md) | The single pre-flight pass over a finished module: will students actually be observed mastering its objectives? |

## What students do — [`session-kinds/`](session-kinds/)

One design document per kind of session a student can be in: what it is, what it exists for,
how it works end to end, and what the summarizer takes out of it. Covers the five exercise
kinds plus the two mentor surfaces and test-out. Start at its
[index](session-kinds/README.md), which also records the machinery they share.

## What MIRA records — [`learning-profile/`](learning-profile/)

| Doc | What it covers |
|---|---|
| [The learning profile](learning-profile/the-learning-profile.md) | For managers: how what you author turns into a per-student record, and how that record feeds the student view, the mentor, and analytics. |
| [Technical details](learning-profile/learning-profile-technical-details.md) | For maintainers: the event ledger, the derived tables, and the payload shapes each consumer is assembled into. |

## Running a deployment — [`operations/`](operations/)

| Doc | What it covers |
|---|---|
| [Canvas LTI 1.3 setup](operations/canvas-lti-setup.md) | Operator runbook for launching MIRA from a Canvas course with single sign-on. |
| [Data retention & deletion](operations/data-retention.md) | What MIRA stores about a student, how long it is kept, and what account deletion does. |

---

Developer-facing conventions live next to the code they govern, not here: `CLAUDE.md` at the
repo root, `backend/CLAUDE.md`, `frontend/CLAUDE.md`, and `backend/prompts/CLAUDE.md`.
