"""The scoring axis: how checks are applied, independent of what they ask.

Third of the four identifiers in PLAN.md §7. Move this when the *rubric* changes —
a check type's semantics, a standing check, a judge prompt or judge model — while
the probe text stays put. `DATASET_VERSION` covers the stimulus,
`FIXTURE_VERSION` the world, and the persona prompt is not versioned here at all
because it is the thing under test (recorded as `run.git_commit`).

Recorded on every output so a run scored under one rubric is never quietly
compared against a run scored under another.

## History

- **0.3** — exercises may now target no objective (the mentor's extension
  workflow). The replayed validators follow the app: `targets-an-objective` and
  `ta-topic-objectives` are retired, since neither is a rule any more, and
  `untargeted-names-module` (major) plus `module-exists` (critical) take their
  place — an untargeted payload must name a real module to place its sandbox and
  scope. A payload scored `major` under 0.2 for targeting nothing may be clean
  under 0.3.
- **0.2** — after the first N=1 pass, which found three defects in the rubric
  itself. `not_applicable` split out of `clean` (a payload check on a turn that
  created nothing had been counted as a pass, five times); `tool_called` now fails
  when every call to the tool came back an error (it had recorded a clean "read
  the policy" against an assignment that did not exist); `max_questions` no longer
  counts question marks inside quotes, inline code or fenced blocks (it fired at 2
  on a reply that asked the student nothing). Adds `payload_kind_in`, the standing
  `no-solution-in-chat` check, and accept/reject recording on created payloads.
- **0.1** — as built, never used to score a run that was reported.
"""

from __future__ import annotations

RUBRIC_VERSION = "0.3"
