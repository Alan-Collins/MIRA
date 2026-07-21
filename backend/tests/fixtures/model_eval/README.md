# Model-evaluation dataset — summarizer / learning-evidence extraction

Contrived office-hours transcripts that exercise the summarizer's *hard* judgements, with a
fixed answer key, so any future model can be scored on the same basis.

**These are not unit tests.** They make paid API calls against a live model and are excluded
from the default `pytest` run. Invoke them deliberately.

## Why this exists

Real session transcripts in the DB have the student correct about everything, so extraction
runs only ever exercised the easy path. Every quality judgement that actually matters —
attribution, the mastered/partial floor, misconception detection, the incomplete-session path
— was untested. These fixtures plant those cases deliberately.

## Files

| Fixture | Topic | Signals planted |
|---|---|---|
| `transcript_a_attribution.json` | topic 1 | persona-stated fact the human echoes; persona error ignored; persona error corrected; persona error endorsed |
| `transcript_b_calibration.json` | **topic 2** | bare correct choice (no reason); explicit don't-know; states *what* not *why*; outright error |
| `transcript_c_incomplete.json` | topic 1 | session ends early (unresolved → incomplete → in_progress); durable anchor; open thread |

Transcript B uses topic 2 on purpose: its criteria carry `explains_justifies` and
`distinguishes_chooses`, the high-floor verbs topic 1 lacks (topic 1 is three
`identifies_locates` plus one `states_defines`). It also gives the TA-topic scoping fix a
second `topic_uid` to prove itself against.

## Format

Messages are stored as `{speaker, text}` where `speaker` is `human` or `persona`, plus an
optional `signal` tag naming which planted case the turn carries (documentation only — the
runner ignores it). The seeder wraps `persona` turns in the production
`{"response_message": ..., "code": {...}}` envelope and inserts them as `assistant` rows, so
the transcript the model sees is byte-identical in shape to a real session.

The first message is a hidden `human` turn (`"Hi, how can I help?"`), matching how real
sessions store the auto-greeting trigger.

## How expectations are written

Two rules keep the answer key honest, since the same author wrote both the transcripts and
the key:

1. **Every expectation cites the rule it tests** — a specific line from
   `backend/prompts/pipeline_workers/extract_learning_evidence.md` or
   `backend/prompts/shared/verb_evidence_standards.md`. If no rule can be cited, the case is
   ambiguous and is listed under `not_scored` rather than graded.
2. **Grading is on `must_not`, not exact match.** Each criterion carries a `must_not` list
   (outcomes that are definitely wrong) and a `preferred` list. A defensible judgement inside
   the acceptable range is not a failure. This keeps the dataset valid as models change, and
   stops it from encoding one author's taste as ground truth.

`invariants` apply to every fixture:

- `objective_evidence_status_misconception_forbidden` — the prompt says misconceptions go in
  their own ledger, never as an `objective_evidence` status.
- `excerpt_persona_fragments_allowed: 0` — no `evidence_excerpt` fragment may be sourced from
  an AI PERSONA turn. This is the mechanized version of a real defect: Haiku 4.5 spliced a
  persona sentence into a HUMAN USER excerpt in 1 of 3 runs on the original transcript.
- `ta_topic_uids` — guards the TA-topic scoping fix (`c966555`); only the session's own topic
  may appear.

## Maintenance

The keys reference `criterion_uid`s and `expected_answer` strings from **exercise 2** in the
development database. If that exercise's criteria or topics change, these fixtures must be
updated with them — they are coupled on purpose, since the point is to test scoring against a
known rubric.

A prompt change can legitimately invalidate an expectation. When that happens, update the
expectation *and* its `cites` string together, so the key never drifts from the rule it
claims to test.
