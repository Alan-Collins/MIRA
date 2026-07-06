Each exercise **kind** (and, for pair coding, its **mode**) can only produce certain
kinds of student evidence. An exercise formally targeting a criterion whose verb the kind
cannot elicit satisfies the publish coverage link yet never gathers evidence for it — the
criterion caps at `partial` or stays *not observed* forever. Judge each targeted criterion
against what the exercise **actually asks the student to do**, using the fit below.

## Verb × kind fit

Read this as "which kinds can produce *mastered*-level evidence for a criterion of this
verb". A ✓ means the kind is a natural fit; ✗ means it structurally cannot reach the
verb's mastered floor (best case `partial`); ~ means possible but only if the task is
deliberately designed for it.

| verb | TA office hours | pair coding (driver) | pair coding (navigator) | broken code | predict & run |
|---|---|---|---|---|---|
| `states_defines` | ✓ | ~ | ✓ | ~ (the intent) | ✗ |
| `writes_implements` | ✗ | ✓ | ✗ (AI writes → caps at `partial`) | ✓ (the fix step) | ✗ (snippets are read-only) |
| `predicts_traces` | ✗ | ~ (needs a spoken pre-run prediction) | ✗ | ~ (tracing to find the bug) | ✓ (purpose-built) |
| `identifies_locates` | ~ | ~ | ~ | ✓ (locate the bug in a given artifact) | ~ |
| `interprets` | ~ | ~ | ~ | ✓ (read the failing output) | ✓ (post-run reconciliation) |
| `distinguishes_chooses` | ✓ | ✓ | ✓ | ~ | ✗ |
| `explains_justifies` | ✓ | ✓ | ✓ | ✓ ("why does the bug cause this") | ~ |
| `debugs_corrects` | ✗ | ~ | ✗ | ✓ (purpose-built) | ✗ |
| `literal` | judge the label's named behaviour against what the kind actually lets the student do |

## What each kind can and cannot demonstrate

**TA office hours (the student teaches).** The AI plays a confused student; your student is
the teacher. The evidence is sustained explanation in the student's own words — the only
kind that forces extended articulation. *Strong for* `states_defines`, `explains_justifies`,
`distinguishes_chooses`. *Cannot* produce `writes_implements` or `debugs_corrects` evidence:
the student writes no code.

**Pair coding — driver (student writes, AI guides).** Required for `writes_implements`;
also good for `debugs_corrects` and for `predicts_traces` when the task demands a spoken
prediction *before* each run. Higher `focus` = more independent demonstration (low focus
risks the student echoing the AI).

**Pair coding — navigator (AI writes, student directs).** The student authors no code, so a
`writes_implements` criterion **can only reach `partial`** (the assisted-demo cap) — never
target a writes criterion here. Navigator elicits what the student *articulates*:
`distinguishes_chooses`, `explains_justifies`, `states_defines` grounded in the live
artifact. The `focus` dial is **inverted**: `low` makes the AI reliant on the student and
*maximizes* signal; `high` lets the student coast.

**Broken code (diagnose, then fix).** The student gets one runnable program with exactly one
planted bug and must state intent → bug → fix before correcting it. *Purpose-built* for
`debugs_corrects`; naturally elicits `predicts_traces` (tracing), `identifies_locates`
(finding the bug), `interprets` (reading the failing output), `explains_justifies` (why the
bug causes the symptom), and `states_defines` (the intent). *Poor for* writing a solution
from scratch, or any criterion unrelated to the single planted bug — the bug must sit *on
the concept* the criterion covers, or the criterion is never exercised.

**Predict & run (predict output, then reveal).** The student commits a written prediction of
each snippet's output — in chat, before running — and only then is the real output revealed.
The before-the-reveal ordering is a **structural guarantee**. *Purpose-built* for
`predicts_traces`; secondary `explains_justifies` / `interprets` mined from post-run
reconciliation. *Cannot* produce `writes_implements` evidence (snippets are read-only) and is
poor for anything needing sustained articulation. A snippet only exercises a criterion when a
*plausible-but-wrong mental model predicts the wrong output* for that criterion's concept.

## The common failure to catch

The canonical hole: an exercise formally targets a `writes_implements` "define a Python
class" criterion, but the actual task only asks the student to write an `if`/`else` script,
or routes the writing to the AI (navigator). The coverage link is satisfied; the criterion
will never receive evidence. Weigh the criterion's verb and concept against the exercise's
real content — description, starter code, hidden tests, prediction snippets, manager prompt —
not against the objective label it is filed under.
