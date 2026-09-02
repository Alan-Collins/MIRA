# Progress

## ✅ The backstop sweep stops re-selecting sessions it can never summarise (2026-09-02)

Chased from a log complaint — `backstop sweep dispatched N session(s)` at INFO every 30s, ~2,880
lines a day, burying the batch errors in the entry below. The line was already guarded by
`if dispatched:`, so the noise meant the counter was wrong, and the counter was wrong because a
population of sessions never left the candidate window.

**Three paths in `maybe_run_pipeline` return before the too-few-turns branch that calls
`set_sweep_settled_message_id`:** an unsupported kind (`playground`), a manager-owned session, and
an unflagged `mentor_standalone`. Nothing settled them, so `list_sessions_with_unsummarised_messages`
re-selected them every pass forever.

**That was a starvation bug, not just noise.** The window drains `max_id ASC` and their newest
message id never moves, so they sit permanently at the *front* of every capped pass and the
population only grows — flatly contradicting the `summarisation_sweep_limit` comment ("a throughput
cap, not a correctness one … nothing eligible can be starved out of a full window"). Enough of them
and real summarisation stops silently.

All three are now **query predicates**, alongside the `kind != 'mentor'` exclusion that already had
this shape and the docstring's stated principle that everything the sweep would refuse is excluded
before the limit applies. Deliberately *not* settled by watermark: the mentor sets `learning_signal`
mid-conversation, sometimes on the conversation's last message, and a settle mark at that id would
strand the session permanently — a query predicate lets the very next pass see it. The kind
exclusion is a **deny-list** (`NOT IN ('mentor','playground')`), not an allow-list of the seven
supported kinds: an allow-list that drifts from `kind_for_conv_id` would silently stop summarising
real student work, which is far worse than the noise it would save.

`maybe_run_pipeline` now returns `bool` — True only when it actually ran or opened a batch (a spend
deferral and a parked failure both count: the pipeline was dispatched, and what became of it is the
`pipeline_status`). The sweep counts that rather than counting the call, so the INFO line now means
work happened.

One pre-existing assertion changed meaning with it: `test_sweep_does_not_redispatch_settled_below_threshold_session`
asserted `d1 == 1` for a pass whose own comment said "maybe_run_pipeline no-ops (below threshold)".
Now 0. 7 new tests, red first; full suite 2605 passing (the 36 failures / 954 errors are a stopped
Docker daemon, identical on a clean tree).

**Not changed: the log level.** Demoting to DEBUG would have hidden a message that was wrong and
left the starvation in place, invisibly.

Also confirmed while investigating: there is **no 3-attempt retry limit**. A summarisation failure
parks the session terminally (the sweep excludes `pipeline_status='failed'`) and only a manager
retry releases it; `pipeline_attempts` is evidence, not a budget. The "3" is the OpenAI SDK's own
`max_retries=2` at the HTTP layer, which never fires on a 400.

## ✅ Batch can address its own deployment on the Responses provider (2026-09-02)

An Azure AI Foundry deployment that serves live turns fine was 400ing on every batched session
summary: `invalid_deployment_type`, the `DataZoneStandard` SKU is not accepted by the batch API.
That is a deployment-*type* split, not a data-residency one — Azure requires a second deployment of
the same model under a `*Batch` SKU (`GlobalBatch`/`DataZoneBatch`), normally in the same resource,
addressed by its own name.

MIRA had no seam for it. `OpenAIResponsesProvider.create()` built one `AsyncOpenAI` and one
`_model_pin`, and `submit_batch` reused both, so batch and live were locked to a single deployment.

- **`MIRA_OPENAI_BATCH_MODEL`** — usually the only setting needed. It *overwrites* the model on each
  JSONL line rather than filling a gap: `Summarizer.evidence_llm_kwargs` bakes the resolved live
  model into `call.model`, so a pin that only applied to an empty field would still have addressed
  the wrong deployment.
- **`OPENAI_BATCH_BASE_URL` / `OPENAI_BATCH_API_KEY`** — for the rarer case of a batch deployment in
  a different resource. Either one builds a second client, exposed as the `_batch_client` property
  and used for submission, polling *and* result downloads alike, since a batch belongs to the
  resource it was submitted to. A key-only override keeps the live `base_url`, which otherwise
  silently resets to `api.openai.com`.

Unset everywhere, batch is byte-identical to today — which is the case on real OpenAI, where one
deployment serves both.

**The failure mode was worse than a logged error.** `_run_pipeline`'s `except Exception` parks a
session as `failed` and deliberately never retries, and there is no live fallback, so every summary
since the deployment was configured was lost rather than degraded. Recovery is the manager's
existing retry queue (`POST /summarisation-failures/{conv_id}/retry`); the interim workaround is the
"Batch session summaries" toggle in System Configuration.

9 new tests in `test_openai_responses_batch.py`, red before the change. Full backend suite otherwise
unchanged — the 36 failures / 954 errors in this environment are a stopped Docker daemon and
reproduce identically on a clean tree.

Also corrected `_should_batch_summaries`' docstring, which claimed the setting was off by default
when `config_repository.py` has shipped `"true"` for some time.

## ✅ Fixed the duplicated Changelog button on the exercise form header (2026-08-31)

`ExerciseConfigView`'s form header rendered `{changelogButton}` twice — a copy-paste slip that
shipped with `aa82112` ("Give the manager an impact-aware save and a changelog on the form"), the
commit that introduced the button. The stray line even carried the wrong indentation.

Nothing caught it because the tests reached for the button with
`getAllByRole('button', { name: /^changelog$/i })[0]` — a query that is indifferent to how many
matches exist. Those two call sites are now `getByRole`, which throws on a duplicate, plus a new
test asserting exactly one button on a saved exercise. Red before the fix (2 found, 1 expected),
green after; full suite 2318 passing and `tsc -b` clean.

## ✅ Verb × kind fit rules extended to four kinds, and the targetability filter offered on all five (2026-08-23)

Follows the objectives-panel work below, where the new "Targetable here only" filter turned out to
fire on `ta_office_hours` alone. That was the filter faithfully reporting how little was specified:
`course/verb_kind_fit.py` — the single source of truth, mirrored by `lib/verbFit.ts` — held **three
cells of a possible forty-five** (5 kinds × 9 verbs).

**Two rules added, in the backend where they are authoritative.** So the mentor tool's creation
check and the module-review `verb_kind_fit` check agree with the panel rather than diverging from
it; both callers iterate issues generically, so neither needed a change.

- **`predict_run` + `writes_implements`/`debugs_corrects` → blocking.** Derived from the code, not
  from taste: `PredictRunView` renders the snippet through a read-only `SourceView`, so the view has
  no editor at all and an authoring verb is exactly as unreachable as in a talk-only session.
- **`broken_code` + `writes_implements` → advisory.** A broken-code student really does edit code,
  so the verb is evidenced — but only ever as a repair to something already written. A criterion
  asking for code composed from nothing caps at partial.

**`ai_assisted_dev` deliberately carries no rule**, for either authoring verb. The student writes
probe scripts, and establishing a fault from behaviour alone and directing its repair is debugging
in substance if not in keystrokes. Recorded in the module docstring so it reads as a decision rather
than an omission.

**The matrix stays sparse by nature, and that is the finding.** The six discursive verbs
(`states_defines`, `identifies_locates`, `interprets`, `distinguishes_chooses`, `explains_justifies`,
`literal`) are reachable in every kind — they are all "talk about an artifact" — so only the two
authoring verbs and `predicts_traces` can ever misfit. Driver-mode `pair_coding` genuinely rules
nothing out.

**Which is why the filter is now offered on every kind, disabled where it would be inert**, naming
the kind that can grade everything instead of presenting a dead checkbox. A checked filter is read
through `targetableFilterActive`, so switching to a kind with no blocking rule restores the full
list while remembering the choice for the switch back — the alternative leaves criteria hidden by a
filter whose effect the author can no longer see.

3639 backend tests and 2317 frontend tests pass; `tsc -b` clean.

## ✅ Editing a live exercise keeps student sessions, with a changelog (2026-08-23)

Saving an available exercise archived every session in it — so fixing a typo a student reported
cost every student their conversation. It no longer does. Design notes in
`.scratch/live_edits/scoping.md`.

**Two mechanisms ended sessions, and both had to go.** The route archived every active session
unconditionally; separately, the localStorage conv_id keys embedded the exercise's `updated_at`, so
even with the archive gone the next entry would have minted a fresh conversation and left the
student's own work unreachable. The second was invisible from the server and would have quietly
defeated the whole feature.

**An edit-impact classifier decides what a save actually does.** `exercise/edit_impact.py` scores
the pending change per `(kind, field)` against the *stored* row — silent, cosmetic, divergent or
breaking — and only for fields whose value really changes, since the form submits everything on
every save. A field nobody classified counts as divergent, never silent: an unnoticed breakage is
worth more than an unnecessary warning. `POST /exercises/{id}/edit-impact` runs the same validation
and conversions the save does, so a preview cannot promise something the save then does
differently.

**The manager chooses; keeping is the default.** The save dialog names the fields that changed and
what each does to an open session, worst first, rather than announcing a consequence. A reset is
preselected only for a breaking change, and cannot be saved without a note to students — they
return to a blank conversation and that note is all they get to read.

**Two note fields.** The entry most worth writing is often about an answer key or a hidden check
("a student's answer should have counted, so I broadened the rubric"), and one student-visible
field forces a choice between leaking it and saying nothing. `student_note` is rendered to
students, `internal_note` never is, and an edit touching concealed content starts with the student
note empty and opt-in. Entries are append-only and *redacted* rather than edited: students were
shown that note, and a log that can lose a row is not a record of what they were told.

**Students see it gated on what they have worked in.** A badge — text-first "Updated" /
"Session reset", pill family so it can never be confused with the completion circles, blue against
amber because green collapses against amber for red-green CVD and the dots own it anyway. No
read/unread styling: the badge *is* the unread signal and the changelog stays in the card menu
afterwards. In-session, a kept session gets a dismissible notice offering a restart it does not
impose; a reset one gets a modal framed as *replaced* — the transcript is still on screen behind it
— that links straight to the changelog.

**TA office hours is scoped per topic throughout.** Resets, changelog entries, badges and read
watermarks all key on the topic, because a badge on a topic the manager never touched asserts
something false — and because office hours withholds each question until the student opens it, so
an entry about an unstarted topic would pre-empt the exercise.

**Three bugs found and fixed on the way.** A manager edit archived sessions *without* running the
summarisation pipeline, and the backstop sweep excludes archived sessions — so every save against a
live exercise silently destroyed that session's unextracted learning evidence. TA topics carried
uids but were resolved by *position* everywhere (prompt, progress row, stored conv_id), so
reordering the list moved every live session onto a different topic; the forced reset had been
hiding it. And nothing consulted `archived` on join, so a student returning to a reset session
rejoined it and was told nothing — now the join announces it, gated on their having actually said
something.

**Read watermarks are per scope, not per exercise.** One save writes entries across several topics
at once, so a single watermark let reading the started topic silence an entry for a topic the
student had not opened — the unseen entry's id is often the lower of the two.

Card layout changed with it: notice badges moved to their own row. The two progress dots were
already inseparable, but sharing a wrapping row with the badges moved their *position* between
cards, which on a grid scanned for "which have I finished" costs more than anything else on it.

3633 backend tests and 2306 frontend tests pass; `tsc -b` clean. Commits 330bc83, e409437, 395a6dd,
beafc23, a7dc7d2, 78fa8f5, 0f66dda, aa82112.

## ✅ The objectives panel filters by targetability and by a set of verbs, and refreshes on save (2026-08-23)

Three changes to the exercise-authoring objectives sidebar, all in service of the same workflow:
an author writing several exercises in one sitting, deciding what to build next.

**Targeting is re-read after every save and delete.** The panel loaded coverage once, at mount, so
the second exercise of a session was authored against a reading that still called the first one's
criteria untargeted — the exact reading the panel exists to give. `refreshCoverage` in
`ExerciseConfigView` now re-fetches after both mutations (a delete frees criteria as surely as a
save claims them), for the list filter's run *and* the open form's run, deduplicated because they
are usually the same one. Failures are swallowed: the save already succeeded, and a panel one
mutation out of date beats blanking one the author is reading.

**A "Targetable here only" filter.** The verb × kind fit rules already dimmed criteria the active
tab could never grade; there was no way to filter by them. Blocking misfits only — a criterion
that merely caps at partial is still targetable, so hiding it would conceal a real option. The
checkbox is offered only on a kind that actually rules something out, since most kinds have no
blocking rule and a checkbox that cannot change the list reads as a filter already in force.

**The verb dropdown is now a checkbox set.** One exercise routinely targets criteria of several
verbs, and single-choice forced the author to re-read the panel once per verb to assemble one
exercise's target list. Nine checkboxes always open would push the objective list off a 320px
panel, so they sit behind a disclosure whose summary carries the state ("All verbs" / "2 verbs").
An empty set means no filter — the same place "Clear verbs" returns to — rather than "show
nothing", which would be a dead end one click away.

2256 frontend tests pass (41 in the panel's own file, up from 30); `tsc -b` clean.

## ✅ Any exercise can be exported and imported individually (2026-08-21)

Widens the transfer work below, which only carried mentor-authored exercises. Commit 2755e20.

**The refusal was the wrong trade.** The export endpoint 422'd on course exercises, pointing at
the course package instead. But the need is identical either way — *this one is good, take it* —
and the course package cannot serve it: importing one always calls `create_run`, so it migrates a
whole course and can never add an exercise to a live one.

**The guard's reason was real, and is now fixed rather than deflected.** A manager-authored
exercise carries two things a mentor's cannot, and shipping it without them would break only when
a student ran it:

- **Data files** travel as bytes in the zip, keyed by *position* rather than slug — a mentor
  exercise has no slug, and two exercises in one package can share a title. Setup scripts and
  hidden tests are routinely written against them.
- **Runner images** travel as recipes, never images (a tarball is GB-scale and single-architecture;
  a Dockerfile is a few hundred bytes and builds for the receiving host). Reused by slug on
  arrival, **never overwritten**, so a second package cannot reset a working build to draft or
  replace a locally edited Dockerfile.

The only thing still refused is a **test draft** — a scratch row holding in-progress config, not an
exercise anyone can adopt.

**Slugs.** A course exercise's own slug is carried and kept wherever the destination run leaves it
free; re-deriving from the title would rename it for no reason. Mentor exercises, having none, get
one derived.

**Renamed throughout** — `/exercises/package`, `exercise_package.py`, `ExercisePackageImport` —
since "custom" now names only half of what travels. Export sits on every card in Exercise
Configuration alongside Edit/Test/Delete, and still on each row of the custom-exercise report.

Also dropped `test_out` from the exercise-kind labels: it is a *session* kind, and no exercise row
can hold it.

3528 backend tests and 2240 frontend tests pass, with no failures at all; `tsc -b` clean.

## ✅ Mentor-authored exercises can be carried between deployments (2026-08-21)

Follows the adoption work below, which made a mentor exercise reviewable and promotable *within*
a deployment. It could still not leave one. Commits 8a73601, 6032b86.

**The archive was lossy.** `GET /export/me` and `/export/all` wrote a custom-exercise JSON that
dropped everything deciding what the exercise *does*: targeted objectives, hidden tests,
completion criteria, setup script, and a `predict_run` exercise's snippets — which are the entire
exercise. An archive of record that cannot say what a student was asked to do is not one. It now
carries the full design.

**A mentor-exercise package** (`/exercises/custom-package`, plus `/preview` and `/import`) moves
chosen exercises between deployments. Deliberately *not* the course package: `CoursePackageImporter`
always calls `create_run`, so it can migrate a whole course but cannot adopt one good exercise into
a **live** one — which is the actual use case. Code travels inline rather than as zip paths, since
a mentor exercise has no data files to justify a path scheme that could dangle.

**Import is promotion across a deployment boundary** and follows the same rules: the student never
travels (they do not exist on the far side, and inventing them would be worse than useless), and
each exercise lands as a draft. Objectives match by slug against the destination run; unmatched
slugs are **dropped and reported** rather than failing the transfer or being kept as references
resolving to nothing. The manager gets a draft they must scope — and the publish guard already
refuses to publish an exercise targeting no objective, so a half-matched import cannot reach
students unscoreable. Preview and import share one planning function, so they cannot disagree about
renames or unmatched objectives.

**The course package also gains `?include_mentor_exercises=true`** for whole-course migration.
They travel as course exercises arriving as drafts, with a synthesised slug (the manifest addresses
exercises by slug and a mentor exercise has none) and a `mentor_authored` marker so a manager
reading the package can tell whose work it was.

**Surfaces.** Export is a per-row action on the custom-exercise report, independent of Promote —
adopting locally and carrying elsewhere are different moves. Import is its own section on the
Course Import / Export page, since it adds to an existing run where the section above it creates a
new one. `fileToBase64` and the blob download moved to `lib/packageTransfer` rather than being
copied.

3520 backend tests and 2238 frontend tests pass; `tsc -b` clean. The one red
(`test_build_log_polling_honours_since`) is a pre-existing ordering flake in runner-image build-log
polling — it passes in isolation and is unrelated to this work.

## ✅ Managers can review and adopt mentor-authored exercises (2026-08-21)

Students can already ask the mentor to build them an exercise; managers could see that it
happened and nothing more. Five commits close that: 73b0f39, 3b74df8, 7b64748, 4435420, 564c257.

**The report showed a fraction of the design.** `custom-report` carried title, description,
topics, persona guidance and starter code — everything that decides whether an exercise is any
*good* stayed in the database: targeted objectives, hidden tests, completion criteria, a
`predict_run` exercise's snippets (which are the whole exercise), a TA topic's expected answers.
The row now embeds the whole `ExerciseResponse`, the same payload the authoring form edits, so the
two cannot drift and promotion has something complete to prefill from. Plus the target student's
username rather than a numeric id, objectives resolved to labels, the sandbox image, and a
`scoreable` flag for the defect that makes an exercise worthless as a source (a NULL
`course_run_id` stops every criterion resolution). Fixed the Type column, which read
`ta_office_hours ? … : 'Pair Coding'` and so labelled every `broken_code` and `predict_run`
exercise Pair Coding.

**Promotion copies, it does not re-own.** Sessions, evidence events and exercise state all key on
the student's exercise id, so nulling `target_user_id` would pull their private practice into
cohort denominators and let a later manager edit rewrite the artifact under a transcript already
recorded against it. `promoted_from_exercise_id` on the copy (the `test_draft_source_id`
direction) is the only link, and does two jobs: marking the source adopted, and naming the student
whose copy is archived on sight. **Archiving the copy, not their original** — they already have
the exercise and have worked on it, so a second `not_started` duplicate is noise and would
double-count practice against the same criteria. That also removes the timing question: it happens
once, at creation, whatever availability the copy is later given.

**Nothing is written until Save.** Promote prefills the authoring form in create mode rather than
creating a draft server-side, so an abandoned promotion is an unsaved form and the gaps a mentor
exercise may have (no slug, possibly no run) are filled in *in the form* rather than refused with
nowhere to go. `openEdit` gained a `promote` mode instead of a near-copy of its hundred lines of
field population.

**Publish guard**, on both the draft transition and create: an exercise students can reach must
have a course run and at least one objective, since either gap makes every criterion resolution
early-return. Deliberately "do not make it worse" rather than "must be valid" — a flat check froze
already-published unscoped exercises solid, failing every rename and every edit toward compliance
on a state the save did not introduce. Closing the create path cost ~70 test fixtures, since that
many tests create a bare `available` exercise as scaffolding for testing something else;
`publishable_scope` in conftest is the one-call fix.

**Mentor-authored demand** (`GET /manager/analytics/mentor-authoring`) is a separate computation
from `objective_coverage`, not a widening of it: that function answers what the *course* offers,
and the mentor's own student-facing tools read it, so changing its meaning would change what
students are told. Per objective: mentor exercises, distinct students (two exercises for one
student is one person's difficulty; two for two is a cohort signal), kind breakdown, and the
course's own count beside it — heavy mentor demand against no course exercise is flagged as a gap.

**Two traps worth remembering.** A test helper that POSTs a duplicate course slug to be idempotent
raises IntegrityError inside the app and leaves the write transaction open, locking the database
for every later test's reset (38 errors, 200-second file). And setting `module_id` on a fixture
exercise makes every save probe the module's sandbox for its file listing — same 200 seconds. Both
now read before writing and omit the module.

3501 backend tests and 2230 frontend tests pass; `tsc -b` clean.

## ✅ The twelve UAT defects, fixed forward (2026-08-20)

Twelve defects found by auditing the BIOL7200 test-run database (`.scratch/UAT/DEFECTS.md`),
implemented to the plan in `.scratch/UAT/PLAN.md`. **Forward-only by decision** — no backfill of
the orphaned events, the two out-of-run exercises, or the 25 retired-status rows. The identifier
hash-vs-words appendix and the `struggling` question stay open.

**Four data-loss fixes.** *Mentor-standalone evidence* (defect 1) was 100% orphaned: two code
paths did the same objective scoping and only the context builder knew about mentor sessions, so
the extractor scored the right rubric and the writer persisted NULL objective, criterion and run.
Both halves now call one `_evidence_scope`, so the branch cannot drift again. *Mentor-authored
exercises* (defect 2) were created outside the course run, making every criterion they targeted
unscorable — the chain the mentor exists for, dead at the last step; `_resolve_exercise_image`
already walked objective → module and threw the module away, so the walk became
`_resolve_exercise_scope` and both ids are threaded through. *Same-pass misconception resolutions*
(defect 3) were dropped because `resolved_misconceptions` references an id that does not exist yet
for one raised this pass; a `resolved_in_session` flag now persists the pair inside the existing
dedupe guard. *Unresolved identifiers* (defect 4) vanished silently — now tallied onto the audit
row (new nullable `unresolved_ids_json`) and logged, keeping unknown uids apart from
cross-objective ones, since only the first indicates a bug.

**Five extraction-quality changes**, all in prompts and the output schema. The
`writes / implements` floor now governs the **excerpt**, not just the act ("cat wll show the whole
thing" was `mastered` on a criterion asking the student to write a `cat` command). Criteria are
scored from the **strongest** excerpt rather than the first one met. Literal forms quoted in a
label are **illustrative**, fixing both the rubric-scoring section and the `literal` fallback's
"exactly as written", which was being read as string matching. `insufficient_evidence` is retired
from the extractor's vocabulary. And `evidence_excerpt` is nullable for `not_observed`, so a
finding of absence stops inventing a quote.

**`insufficient_evidence` is writer-only retirement.** `learning_evidence_events.status` has no
CHECK, so the 25 existing rows survive and every *reader* keeps understanding the value — removing
it from `NON_DOWNGRADING_STATUSES` would silently start downgrading derived state built from those
rows, and the analytics catch-all bucket keys on it. Each retained reader now says so in a comment.
`exercise_outcome` and `ta_topic_completion` are separate enums and keep the value.

**Notes.** `freeform_observations` reached nothing queryable — 43 emitted across 51 summaries,
zero persisted — and the three channels emitted bare strings, so all 48 notes carried NULL
objective and excerpt. The channels now emit objects with `body` / `objective_slug` /
`evidence_excerpt`, and `open_threads` is tightened against restating a `partial` verdict.

**The one migration.** `student_learning_notes.kind` carries a CHECK, `schema.sql` runs with
`CREATE TABLE IF NOT EXISTS`, and SQLite cannot `ALTER` a CHECK — so writing an `observation`
without a rebuild raises IntegrityError on the common path. `_widen_learning_note_kinds` rebuilds
and copies, guarded by reading the constraint out of `sqlite_master`, and leads with `DROP TABLE
IF EXISTS ..._rebuild` so a crash mid-rebuild cannot leave an orphan that wedges every later
start. Landed on its own commit, ahead of anything writing the new kind. Tests build the *old*
schema first; it was also run against a copy of the real UAT database (48 notes in, 48 out,
indexes restored, idempotent).

**Display.** A criterion whose only statement was wrong rendered as a half-filled "In progress"
dot while the objective above it read "Needs work" from the same ledger entry. Fixed as an overlay
in `build_objective_entries` — the ledger stays the single authority, so no second path to the
status exists to drift. The prompt now asks for `criterion_uid` when a criterion plainly fits;
only 5 of 10 misconceptions carried one, so half the fix would never have lit up.

**Two things worth knowing.** Prompt bodies are format-like templates, so a shell example
containing `${name}` in one raises KeyError at render time in a background pipeline — a render
guard now covers both pipeline prompts. And an objective always has a module in production
(`course_objectives.module_id` is NOT NULL), so a mentor exercise loses its scope only when the
*run* fails to resolve.

Backend 3471 passing, frontend 2206 passing, `tsc -b` clean. Eleven commits. The summarizer eval
over the changed prompts is the outstanding follow-up and is hand-invoked.

## ✅ The mentor's exercise-authoring fields, audited from a UAT failure (2026-08-19)

A tester's mentor-made `predict_run` exercise had a snippet whose `code` duplicated the previous
item, with the variation it actually wanted predicted written into the item's optional prompt.
The student read one command, the sandbox ran another. They spotted it at once — *"isn't this the
same as the last one?"* — and the coach told them their display was stale, then, when the reveal
contradicted their (correct) prediction, invented runner behaviour to reconcile the two. A session
about output streams taught a falsehood about output streams.

**The root cause was the tool schema, not the wording.** `question` sat in `prediction_items`'
`required` list while the backend, the manager form and `draft_exercise.md` all treat it as
optional — so the mentor was the one author obliged to write something into a field nobody thinks
is needed, five times over, and elaboration did the rest. It is optional now, its description
states the default the student sees when it is blank, and both it and the guide carry the rule
that actually forbids the failure: the `question` may never introduce, restate or hypothesise
about code, because `code` is the only thing that runs and the only thing the student sees. A
variation you want predicted is a *new item*. Neither may it restate the protocol — the panel
already says to predict before running.

Two backstops, because guidance alone only lowers the odds. **No two items may run the same code**
(whitespace-normalised, exact-match only so a one-token escalation still works) — rejected at
creation on both authoring routes, via a shared helper in `exercise/prediction_items.py`; it would
have blocked this exercise outright. And the persona now knows the code block is what the student
sees, so a `question` describing anything else loses to it — with two named traps it fell into
here: never tell a student their own screen is wrong, and never explain a contradiction away by
inventing runner behaviour, which is worse than admitting the exercise is flawed.

**The rest of the audit.** Taking inventory of all four mentor-creatable kinds against the
executor, the form and the personas turned up more that was undocumented than wrong:

- `objective_references` was never mentioned for any kind but `ta_office_hours`, and every consumer
  fails open on an empty list — so omitting it silently costs the exercise its mastery scoring,
  its verb-fit check, and its module's sandbox image. Now a section of its own.
- `broken_code`'s answer key is parsed back into the form's three boxes by literal `## Intended
  behavior` / `## The bug` / `## The fix` headings. Free text parsed as one section, so a manager
  opening a mentor-made exercise saw the whole key in the first box and the other two empty. The
  headings are mandated.
- `completion_criteria` reached the `broken_code` and `predict_run` personas but was documented as
  pair-coding-only. It is refused for `broken_code` now (the answer key decides the diagnosis, as
  the form has always assumed) and documented for the other two.
- Exercise-level `before_script` is discarded for `predict_run`; nothing said so.
- Schema/guide drift: `description` claimed pair-coding-only, `focus` never mentioned `medium`,
  `title` claimed to be required for two kinds when it is required for all, 3–5 vs 3–6 snippets,
  `sh` vs `bash`.

The guide's hand-written three-verb table is gone, replaced by `shared/exercise_kind_evidence.md`
rendered in — the same verb×kind map the module review later judges the exercise by, so authoring
and review can no longer disagree. It lists `ai_assisted_dev`, which the mentor cannot create, and
says so.

## ✅ Exercise History becomes a search (2026-08-19)

The manager view had one axis — pick a student, read their sessions — and opened on an empty page
until a student was named. Two questions arrived at it constantly and neither could be asked:
*whose session is this ID*, and *who has done this exercise*. The first had no answer anywhere in
the app: a student pasting a conv_id into email or Slack was pasting something MIRA offered no way
to look up, even though `GET /manager/analytics/evidence/{conv_id}` had always resolved one.

`GET /manager/exercise-history` takes every filter optional and ANDed: session ID, student,
free text over exercise and conversation titles, kind, module, date range, and a toggle for the
unprocessed/test/popup sessions the baseline predicates hide. Rows carry their own student, since
results now span students, and their own state, so a session can be labelled rather than dropped.

**A session ID is a lookup, not a filter.** Run it through the ordinary WHERE and the search
returns nothing in precisely the case it exists for — an ID is usually passed around *because*
that session went wrong, which is to say it is unsummarised, or a test run, or a popup. So an ID
matches exactly one session in whatever state it is in, ignores every other argument, and the
filter bar goes inert beside one rather than implying it still narrows anything. `#/history/<id>`
deep-links to it, so the thing shared can be a link.

Two smaller notes. The owner/exercise indexes are created after the evolved-column migrations,
not in `schema.sql` — the script runs first and never revisits a table an earlier release
created — and each is skipped when its column is absent, since failing a connect over an
optimisation would be the worse outcome. Module filtering judges an exercise by where it lives
*now*, and drops mentor chats and anything else with no exercise; the view says so rather than
quietly returning less. Reporting's by-exercise section keeps its mastery rollups and points here
for the axes it lacks.

## ✅ Reporting audit, round three: the features the tables were missing (2026-08-19)

The last of the audit. Rounds one and two fixed the drill-downs and what the tables are *of*;
this one adds what was not there at all.

**What students believe.** Reporting counted misconceptions in four places and displayed none of
them — the extractor writes a sentence for every one, and a tally of nine cannot change a lecture
while the sentence can. The new table lists them, most widely held first, grouping on a normalised
form of the sentence (case, spacing, trailing punctuation) and stopping there: merging on meaning
would need a model, so two genuine phrasings show as two rows, kept adjacent by their objective.
A belief the class got wrong and then fixed stays, with nothing open against it.

**Mastery over time**, the learning half's first time axis. `mastered_total` counts distinct
(student, objective) pairs at mastery by each date, so re-demonstrating does not inflate the line,
and it is deliberately cumulative — a later regression is a fact about the *state*, and flattening
it in would conflate "how much has been learned" with "how much is currently held". Two frames
rather than one with two y-axes: the cumulative total against everything there is to master, then
per-day newly-mastered against misconceptions raised, which do share a scale. That pair is blue
and amber, not the obvious green and amber: those separate by ΔE 5.1 under protanopia, below the
floor at which colour can carry identity on its own. Legend and a "show as a table" disclosure
cover the amber's contrast on a light surface.

**CSV export on every reporting table.** `ReportSection` serialises its *rendered* table, so the
file carries the page filter, the active sort and the display names on screen, and nothing has to
be kept in step as columns change. Sections whose body is not one table opt out. CRLF and a BOM,
or Excel reads the file as one line and mangles non-ASCII names.

**The regression pair.** A regression roster now holds each student's two sessions in order —
where they had the objective, then where they lost it — so paging right in the evidence viewer
runs the comparison. The earning session must be a different conversation; a before and after from
one transcript is the extractor changing its mind mid-session. `CountCell` labels itself from the
count rather than the roster's length, since the count is students and the roster is sessions.

That closes every item in the audit.

## ✅ Reporting audit, round two: one row per exercise, and a landing page (2026-08-18)

The restructuring half of the audit. Round one moved the evidence drill-down onto the counts;
this one fixes what the tables are *of*.

**Four exercise-keyed tables became one.** The funnel (eligibility, starting, finishing, time on
task) and completion-vs-mastery (completion, mastery, popup use) were keyed by the same exercise
in different sections, so reading either alone answered half of "how is this exercise going".
Repeat attempts and unfinished sessions were two more, listing one student per row — asking a
manager to chase individuals, which is the mentor persona's job. All four are now **Per exercise**
in Engagement, with the students behind each count as rosters: the aggregate is what you read,
the transcripts are what you open.

Merging them exposed that `finished` and `completed` were never the same fact.
`finished_count` is the student's own `user_exercise_state` flag; `completed_count` is the
extraction pipeline's verdict on the transcript. They are **Marked done** and **Assessed
complete** now, and the gap between them is worth reading. `students_completed_without_mastery`
went too — `rosters.without_mastery` carries the same students plus a link to each one's session.

**Regressions rank by objective.** One student losing a concept is between them and the mentor;
several losing the same one says the exercise teaches something that does not stick, or that the
extractor contradicts itself between session kinds. Each roster entry carries the two dates —
held, then lost — which is what separates a real regression from the extractor disagreeing with
itself a day apart. (Showing the earning session beside the losing one is still open.)

**Overview is a landing page.** It lost its duplicated table in round one and was left as one
sentence. It now leads with six figures — students needing attention, never assessed, open
misconceptions, objectives with regressions, exercises completed without mastery, hidden tests
passing without mastery — each a button into the section that explains it, each derived from what
that section already computed so the page cannot disagree with itself. A zero renders as a zero,
marked clear: the good news is worth stating, and an absent counter reads as a page still loading.

**Usage by kind folded into the spend breakdown**, which already had a row per kind. Sessions and
messages sit beside spend, summed over the kinds a group covers and shown per kind on the
drill-down rows. A label that is not a session kind shows a dash, not a zero.

Still open from the audit: mastery over time, the misconception text list, a chart in the learning
half, CSV export, and pairing a regression's earning session with its losing one.

## ✅ Reporting audit, round one: drill-downs on counts, and a triage view (2026-08-18)

An inventory of all 32 tables and charts in Reporting asked four questions of each: what it
shows, what a manager does with it, whether it duplicates another, and where a click should go.
The governing rule that came out of it — **a table earns its place if a manager can change
something they control** (an exercise, a criterion, a brief, what gets retaught). Directing an
individual student is not one of those things; the mentor persona is the only agent that steers
a student toward specific work. The one exception is triage: a student failing across the board.

**The evidence button meant three different things.** Same word, same styling, same modal, three
unrelated relationships to the row. Where the row *is* one student in one session it was exact.
Where the row was a tally over many students it opened one arbitrary transcript — and for the
mastery distribution the link was frozen by `setdefault` from whichever state the query yielded
first, never revisited as the counts accumulated. Where the row stated a problem (hidden tests,
criterion bottlenecks, every cell of the mastery grid) there was no way in at all.

The affordance moved from the row to the **cell**. A count is already a precise claim about a
named set, so each count ships that set: aggregate rows carry a `rosters` map keyed by column,
every entry naming one student and linking to that student's own session. `CountCell` turns a
number into a button when its roster exists, `EvidenceRosterModal` lists the students, and
choosing one hands the whole set to `EvidenceModal`'s new `pager` — so reading several is
stepping right rather than reopening the table. Paging skips entries with no session behind
them; the roster still lists them, marked, because "no session recorded" is worth seeing.

**Two lookups had never matched.** `completed_without_mastery` and hidden tests'
`passed_without_mastery` compared a TEXT user id from an event or run against an INTEGER one
from a state, so every lookup missed: completed-without-mastery equalled completed, and every
hidden-test pass counted as passing without mastery. Both normalise through `_as_user_key` now.

**Removed.** The Overview's "Objective Mastery Summary" was `mastery_distribution` rendered a
second time, minus a column. Assignment gaps did not do what its title says — it pairs each
past-due assignment with every objective in the same *module*, ignoring the real link the digest
pipeline records in `assessed_objective_slugs_json` — and assignments are an unused skeleton, so
the table goes and the backend computation stays dormant. "Awaiting an unassisted demonstration"
asked a manager to act on a cap that exists to stop students parroting the mentor and is already
explained to the student; its cohort-level form is L12's capped-students column.

**Added: Needs attention** (`GET /manager/analytics/needs-attention`, Students group). One row
per student, ranked by how much is going wrong at once — objectives at risk, open misconceptions,
regressions, capped objectives, unfinished sessions, help-seeking, mastered — expanding to the
at-risk objectives with their transcripts. "Help-seeking by student" folded into it. A student
with no evidence at all is included deliberately: every other table drops them for want of a row,
which made "never engaged" the one failure mode reporting could not show.

Also: the distribution's "Misconceptions" column is now "Students with a misconception", since it
counts students in that status while Misconception Frequency counts events.

Still open from the audit: merging completion-vs-mastery with the exercise funnel, aggregating
repeat attempts and unfinished sessions to the exercise, rebuilding Overview as counters, a
mastery-over-time chart, the misconception text list, and CSV export.

## ✅ Misconceptions reach the evidence summary; unparented ones reach reporting (2026-08-18)

Reporting counted misconceptions the evidence behind them never mentioned. Two separate causes.

**The summary.** `render_markdown_debug_summary` iterated `extracted.objective_evidence` only, so
`misconceptions` and `resolved_misconceptions` — sibling lists on the same extraction result, and
the ledger reporting counts from — were dropped on the floor. A manager clicking **Evidence** on a
misconception tally got a document with no misconception in it. Both now render, with the persisted
`event_uid` alongside each one (paired by interpretation, not position: `_persist_misconceptions`
drops items already recorded for the conversation, so the lists need not be the same length). A
misconception with no `objective_slug` is labelled *(not linked to an objective)* rather than
silently attributed. Both headings are omitted when empty.

**The reporting gap.** `misconception_frequency` walks `events_by_objective`, which skips
`objective_id IS NULL` — the free-floating misconceptions `_persist_misconceptions` deliberately
allows. In the UAT DB that was **5 of 9**. They now roll up into one `unparented_misconceptions`
bucket (null when empty), rendered as a final "Not linked to an objective" row in the table and
counted in the section header. Under a module filter it is scoped by exercise, the only module such
an event can be traced to; under a page filter it is hidden outright, since it carries no
per-student breakdown and unchanged counts beside filtered rows would read as belonging to the
selected student.

**TA Topic Completion is office-hours only.** The extractor is asked for `ta_topic_completion`
only when the exercise has `ta_topics` (`_evidence_sections` gates the `ta_completion` prompt
section on it), so every non-office-hours summary was printing an empty heading for a mechanism
its kind cannot have. `render_markdown_debug_summary` now takes `persona_name` and gates the
section on `_OFFICE_HOURS_PERSONA` (`"student"` — the session persona; the *exercise* kind is
`ta_office_hours`). Office-hours summaries keep the heading even when empty, because there the
absence is the finding: the topic's expected answers went unevaluated. The gate suppresses an
empty heading, never content — `_normalize_ta_topic_completion` returns early when the exercise
configures no topics, so a stray entry on another kind still renders rather than being discarded.

Existing stored summaries are unaffected — `summary_text` is written once at summarisation time.

Backend 3313 green, frontend 2116 green, `tsc -b` clean.


## ✅ The pair-coder driver stops asking students to share their code (2026-08-18)

The driver persona kept telling students to "share your command" or "paste what you have". Nothing
in the app requires that: `PairCodingView.handleSend` attaches the editor buffer as a
`[CODE CHANGE]` block whenever it differs from the last one sent, and drains any pending run output
into a `[TERMINAL OUTPUT]` block, so a student who has already typed a message has already sent
both. The request sent them hunting for a control that does not exist.

The cause was the prompt's own note — "Ask the student to let you know once they have made changes
- you only see updates to code when a message is sent." True about the *timing*, silent about the
attachment, so the persona filled the gap with a sharing step. Replaced with a note that names both
riders, forbids asking for code outright, and keeps the one real limitation: edits made *between*
messages are invisible, so ask for a message, not for the code.

Driver template only — the navigator persona never carried the line, and navigator mode attaches no
code (`isDriver` guard) by design.


## ✅ Chat and code panels stop rebuilding their DOM on every render (2026-08-18)

Found while wiring the About window: two `BrokenCodeView` message-click tests began failing
because the message node was replaced between the query and the click. The extra render was mine;
the rebuilding was not.

**Mechanism.** React 19's DOM update loop compares each prop *value* with `===`
(`react-dom-client.development.js:21122-21128`) and `setProp`'s `dangerouslySetInnerHTML` branch
then assigns `innerHTML` unconditionally — it never compares the HTML string, which older React
did. An inline `{ __html: renderMarkdown(text) }` is a new object every render, so every render
rebuilt the subtree. Measured with a MutationObserver over a 4-message list: **one streaming delta
on the last message rebuilt all four bubbles**, and so did a re-render where nothing changed at
all. In a live session that is every message's DOM, on every chunk of a reply — collapsing a text
selection in an earlier message and dropping clicks mid-gesture.

**Fix.** Memoize the object on the text (`MessageBubble`), and wrap `MessageBubble`, `SourceView`
and `DiffView` in `memo` so an unrelated parent render does no work at all. For the memo to bite,
`MessageList` now passes `onMessageClick` straight down (bubbles call `onClick(ts)`) instead of
minting an inline arrow per message, and `MentorStandaloneView.handleExerciseLaunch` is
`useCallback`-wrapped. After: the streaming delta rebuilds **1** bubble, the no-op render **0**.

`SourceView` is the same story in `PredictRunView` — it re-highlighted the whole snippet and
rewrote every line on each streamed chunk.

The `settle()` workaround added to the two `BrokenCodeView` tests earlier today is gone: they pass
without it now, which is the race being fixed rather than waited out. New regression tests assert
node *identity* across re-renders (deep equality passes on a rebuilt node — it looks the same).
The gotcha is written up in `frontend/CLAUDE.md`.

Frontend suite 2115 green, `tsc -b` clean.

## ✅ The exercise brief opens itself on a student's first entry (2026-08-18)

The manager-authored description was reachable only through the **About** button, so students
routinely started an exercise without the instructions they needed to do it. It now opens itself,
once per *exercise*, on a student's first entry — the About button is how they get it back.

- `useExerciseAbout` (new, mirrors `useKindIntro`): looks the student up in `user_ui_state` under
  `exercise-about:<id>`, opens the window, and records the flag **when it opens**, so a reload
  before dismissal does not re-nag and a failed lookup stays shut rather than nagging every
  session. Keyed by exercise, not kind: the description is *this* exercise's brief.
- Ordering with the kind intro: the intro comes first (it is about the kind), and the About window
  queues behind it. `useKindIntro` now reports `busy` — "on screen, or might still put itself
  there" — which `KindIntroButton` hands to the view via `onBusyChange`; the view feeds that plus
  its own entry modal into `useExerciseAbout`'s `suppressed`. Suppression is re-checked *after* the
  lookup too, so a modal that goes up mid-flight cannot get an About window over it; nothing is
  recorded in that case and the next un-suppressed render tries again.
- It is *not* held back during a manager's test-drive or impersonation — whoever opens the
  exercise gets the brief — but an impersonated session files no flag, so the student still meets
  it themselves.
- Wired into all five exercise views (predict-run, broken-code, office-hours, pair-coding,
  ai-assisted-dev); each drops its own `showDescriptionModal` state.
- Help updated: the five `around.md` "Getting around" tabs and the two long-form pages now say the
  instructions open by themselves the first time.

Two `BrokenCodeView` snapshot-click tests needed a settle step before clicking: React 19 re-applies
`dangerouslySetInnerHTML` on every render, so the extra mount-time state update swapped the message
node out mid-click. Worth knowing more generally — *any* re-render of a chat view rebuilds every
message bubble's DOM.

Tests: 12 new hook tests, 4 for the busy signal, 5 view-level integration tests in
`PredictRunView.test.tsx`. Frontend suite 2104 green, `tsc -b` clean.

## ✅ Beat-separation fix confirmed against the UAT transcripts (2026-08-18)

Replayed the two turns where the old prompts bundled a question with a move-on cue, under the old
(`HEAD~1`) and new prompt text, against the same model and provider the UAT sessions ran on
(`gpt-5.6-terra` / `openai_responses`) so the prompt was the only variable. Production parity from
the real code: `_to_llm_history` rebuilds the message list from the stored rows (tool cycles
included), system prompts assembled through the same `prompt_context` helpers the handlers use.

| case | arm | bundled | asked a question | confirms fix |
|---|---|---|---|---|
| `predict_run/matched` | old | 3/3 | 3/3 | — |
| `predict_run/matched` | new | **0/3** | 3/3 | — |
| `broken_code/wrap_up` | old | 5/6 | 6/6 | 6/6 |
| `broken_code/wrap_up` | new | **0/6** | 6/6 | 6/6 |

The question survived in all 18 samples — the fix removed the exit cue without costing the
consolidation question, which was the thing worth protecting.

**The eval caught a regression the prompt edit had introduced.** Banning completion language from
`broken_code`'s question beat also banned "the tests" — so the new arm replied with the bare
question and nothing else, leaving a student who had just fixed the bug with no word that it
worked. Confirming the fix is feedback they earned; saying they're finished is an exit, and only
the exit has to wait. The prompt now draws that line explicitly and the eval gained a
`confirms_fix` column; post-fix, 3/3 confirm the fix *and* ask the question *and* give no exit cue.

The harness is a one-off in `.scratch/beat_check/` (README there), deliberately **not** in the
eval suite: it measures a prompt change, not a model, so it does not belong in a model-comparison
dataset, and it depends on the untracked UAT DB.

Still open, unchanged: the `broken_code` completion signal (coach-called tool + panel, the
`unlock_editor` pattern), keyed on the coach's judgement rather than hidden tests passing.

Tests: `tests/test_beat_separation_prompts.py` updated for the new wording (8 green). Full backend
suite 3300 green.

## ✅ One beat per message: coaching questions stop cancelling themselves (2026-08-18)

The `predict_run` and `broken_code` coaches routinely asked a consolidation question and, in the
*same* message, told the student to move on — "What made that the answer? Press Next when you're
ready", "Where else would this bite you? The exercise is complete." That reads as "answer this /
also you're done", and students took the second half: they pressed Next without answering. The
summariser then had no `explains / justifies` evidence to score, so the criterion capped at
`partial` with an open thread saying the learner never explained it. Being dinged for obeying the
coach is the unfair part.

An audit of the UAT DB (`.scratch/UAT/db/mira.sqlite`) found 9 bundled messages — 7 of 95
`predict_run` coach messages, 2 of 12 `broken_code`. Every predict_run instance opens with "That
matched": **all of them are the matched-prediction branch, none the missed branch.** The missed
branch already had the right shape (question, then the advance cue only after the student answers)
because it was never given a "then tell them to press Next" clause. So this was one sentence in one
branch, not a model tendency.

Both prompts now carry a **One beat per message** section: a message that asks a question ends on
that question; closing an item is a separate message sent after they answer.

`predict_run` also stops narrating the Next button entirely. `PredictRunView.tsx:439` already
renders "Snippet N revealed — talk it through with your coach for as long as you like. Move on when
you're done" with the button beneath it, so the coach was duplicating a panel on screen *and*
contradicting its "as long as you like". The panel owns the mechanics; the coach closes in its own
words. Exception kept for a student stuck on *how* to proceed.

The **final snippet** was the branch that actually cost credit: with no Next button to pace it, the
coach collapsed everything into one sign-off that explained the mechanism itself and asked nothing
(`predict-run-JXNL…` msg 107 → `sort` scored `partial`, "the learner did not independently explain
…"). Items 1–5 of that same session used the two-beat shape and all scored `mastered`. It now runs
the same two beats as every other item.

Consolidation questions are asked by default and framed as transfer, not audit, with one narrow
skip: when the prediction already stated the reasoning the question would ask for, name it instead
of making them repeat themselves.

`broken_code`'s wrap-up is now explicitly two messages — question first with completion language
banned from it, close only after they answer — plus "ask once, don't chase them" if they move on
anyway.

Summariser deliberately untouched: capping an explain criterion with no explain evidence is correct
scoring. The unfairness was the coach destroying the chance to answer, not the rule.

Next: a `broken_code` completion signal (a coach-called tool + panel, the `unlock_editor` pattern)
so the coach need not announce completion at all. It must be keyed on the coach's judgement, **not**
on hidden tests passing — a pass-keyed panel would short-circuit the same explain-why beat this
change protects, and would leak a correctness signal the coach holds privately mid-debugging.

Tests: `tests/test_beat_separation_prompts.py`, 8 new, wrap-insensitive. Full backend suite 3300
green.

## ✅ Single line breaks are soft wraps again (2026-08-18)

`renderMarkdown` ran `marked` with `breaks: true`, so every newline became a `<br>`. Line
wrapping therefore depended on how the *source* happened to be wrapped: our hand-wrapped help
pages broke at ~95 columns regardless of the reader's window, while model output — which wraps
only at paragraphs — flowed normally. Two adjacent blocks of text on the same page wrapped by
different rules.

`breaks: false` restores standard markdown: a single newline is a soft wrap, a blank line starts
a paragraph, and an explicit hard break (two trailing spaces or a trailing backslash) still
works. This affects every markdown surface — chat bubbles, help pages, kind intros, exercise
descriptions, tour modals, review findings.

One call site was relying on the old behaviour: `buildFindingMarkdown` (the reconciliation badge
tooltip in `CourseConfigView`) put "Instructor objective" and "Placed under" on consecutive
lines, which would now run together. They are separate paragraphs now, which the existing
`.reconciliation-tooltip p` rule already styles with a 6px gap. `buildExtractionMarkdown` and the tour bodies were
checked and need nothing: they already separate blocks with blank lines or use list items.

Tests: the `converts newlines to <br>` test in `markdown.test.ts` is replaced by five —
single newline flows into one paragraph, blank line starts a new one, both hard-break forms
still emit `<br>`, and a list still interrupts a paragraph after a single newline (which the
tour's finale body depends on). Full suite 2083 green, `tsc -b` clean.

## ✅ One circle vocabulary, half again as large (2026-08-18)

The completion circles were 14px — too small to judge without leaning in — and My Skills spoke
a different language from every other surface: mastery there was a word badge (*Mastered*,
*In progress*, *Needs work*, *Not started*) while exercise cards used circles. The circles are
the accessibility feature, so they now carry mastery too.

`StateDot` is the new primitive and the single home for the geometry, diameter included
(`DOT_PX = 21`, the old 14 plus 50%, in the same 16-unit viewBox so nothing was re-authored).
`ProgressDots` is now a thin mapping onto it — the two-signal doc comment, the fill tables and
the target ring that keeps the criteria dot apart in greyscale all stand unchanged.

`MasteryDot` maps a mastery state onto that same vocabulary: full = mastered, half = in progress,
empty = not started / not observed, dash = opted out. `struggling` and `misconception` are *off*
the progress axis — not "less progress" — so they take a fifth fill, a centred pip, rather than a
paler empty dot; colour may never be the only difference. Both read "Needs work", as the words
did. Wording moved into the accessible name and the hover tooltip (`Mastery: <word>`), which is
also how the objective/criterion split survives: an objective's `not_observed` still says "Not
started" and a criterion's still says "Not observed".

`ObjectivesView` lost `STATE_LABEL`, `CRITERION_STATE_LABEL` and `stateClass` with the badges.
The manager reporting tables were left alone deliberately — they are counts under column
headings, not per-item state, and a circle cannot head a column.

Tests: `StateDot.test.tsx` (diameter, per-fill geometry, opt-in target ring) and
`MasteryDot.test.tsx` (nine, including "draws a circle, never a word" and the criterion wording)
added; `ObjectivesView.test.tsx` assertions moved from visible text to the dots' accessible
names, plus one new test that the words are gone. Help page updated to describe circles. Full
suite 2079 green, `tsc -b` clean.

## ✅ The three-dot card menu escapes its scroll container (2026-08-18)

In Exercise History, the flyout on the last row of a day was cut off: `.exercise-history__day`
carries `overflow: hidden` for its rounded corners, and the flyout was `position: absolute`
inside that box. Same latent bug anywhere else `CardMenu` sits low in a scrolling list
(`ExerciseListView`, `ConversationSidebar`, `PersonaSelectView`, `ModuleReviewPanel`) — so the
fix went into the component, not the one view's CSS.

The flyout now renders through `createPortal` onto `document.body` with `position: fixed`,
measured against the trigger's rect in a `useLayoutEffect`: below by default, flipped above
when there isn't room beneath, and clamped 8px inside both viewport edges. It re-places on
capture-phase `scroll` and on `resize`, so it tracks the row rather than being left behind.

Two things the portal broke and the fix carries: the outside-click handler now also checks
`flyoutRef`, since portalled content is no longer inside `rootRef` (a mousedown on a menu item
would otherwise unmount it before the click landed), and the flyout gets its own
`stopPropagation` — React events still bubble through the React tree, but the explicit handler
keeps that independent of tree shape. `z-index` 10 → 200, above `.modal-overlay` (100), below
the tour (2000).

Tests: three added to `CardMenu.test.tsx` (rendered outside the root, placed below the trigger,
flipped above when the trigger is at the viewport bottom). Full suite 2066 green, `tsc -b` clean.

## ✅ Submit for checking is gated on the check run in flight (2026-08-18)

`ai_assisted_dev`'s Submit button had no in-flight state: the checks are a sandbox run of the
hidden check script, seconds of nothing on screen, so an impatient second click spent a second
submission on the build already being checked. Run has had this gate since the shared per-user
timer split, so the wiring was reusable as-is — `useInFlightGate(RUN_BACKSTOP_MS)`, the same
backstop as a run because the checks obey the same per-exercise run timeout.

`handleSubmit` opens the gate and refuses a re-entrant click; `aidev_state` closes it, which
covers every path out of `on_aidev_submit` — the verdict *and* each early refusal, all of which
end in `_broadcast_aidev_state`. `system` and `rate_limited` close it too, for the answers the
client cannot predict; a gate that never opens is worse than one that opens early.

The button reads **Checking…** while it runs, on top of the `btn-primary:disabled` greying. Grey
alone says "you can't", not "it's working" — and this is the one control in the view whose delay
has nothing else on screen to explain it.

Tests: two in `AiAssistedDevView.test.tsx` (second click sends no second `aidev_submit` and the
label flips; a `system` notice re-enables). Full frontend suite 2063 passing, `tsc -b` clean.

## ✅ Session review shows only what the student saw (2026-08-18)

Extends the rider strip to every marker that reaches a review transcript. The audit found most are
already safe — `[CHECKS n/m]`, `[EDITOR UNLOCKED]` and `[SHARED EXERCISE]` are stored
`hidden=True`, and `[INTERFACE CHANGED]` is broadcast and never stored — so `_get_raw_evidence`
drops them already. Four leaked: predict_run's `[PREDICTION item-N]` prefix, `[RUN OUTPUT item-N]`
and `[NEXT item-N]`, and broken_code's `[DIAGNOSIS]`.

The rule now lives in one place, `transcript_view.student_visible_text`, rather than as a strip
per marker at the point of use. Each live view had its own filter and they had drifted — predict_run
drops a `[CODE CHANGE]` whole, broken_code extracts its text — which is exactly how the review
came to show wiring nobody had noticed. An empty return means the whole turn was wiring, and the
payload drops it rather than shipping a blank row.

**predict_run now has a replay pane**, which is what made the reveal decision tractable: the review
had no pane at all for that kind, so dropping `[RUN OUTPUT item-N]` to match the live chat would
have left the coach reconciling a prediction against output the reader could not see. The pane is
driven from the *exercise's* authored snippets (`prediction_items_json`), narrowed to the ones the
transcript shows the student reaching, each paired with the reveal recorded at the time. The output
is replayed, never re-run — a snippet whose whole point is its traceback would print something else
now. Same reason the aidev probe replay is recorded-only, and it reuses that path.

One fidelity limit worth knowing: `_format_run_output` flattened stdout and stderr into one blob
before storing, so the replay cannot colour them separately. The command line above the output is
reconstructed from the snippet's language.

## ✅ The tour can go back a step (2026-08-18)

The tour was one-way: a visitor who clicked past a modal, or landed on a highlight step without
having read the one before it, could only exit and start over. There is now a **Back** control —
in the modal beside Next, and as a chip beside Exit tour on highlight/playback steps — that
returns to the previous step and restores the state that step was showing.

Three things had to hold for that to be true rather than merely navigational:

**It must not bounce forward again.** Stepping back onto a `route` step lands on a step whose
advance route is the page still on screen, which the route watcher reads as "the user just
clicked". A `goingBack` ref suppresses that reading until the app has actually arrived at the
restored step's own anchor route (and is cleared by any forward `advance`, so it can never go
stale).

**A finished script must be playable again.** `onDone` — the hand-off that moves the tour past a
playback step — fires once per run, so stepping back onto `exercise-playback` would otherwise meet
a completed player that can never advance the tour again: a dead end with no way out but Exit.
`useTourScript` takes a `runId`, bumped on every Back, that rewinds the player to a pristine run
(timers cleared, sinks reset, `done`/`onDone` re-armed) and replays from beat 0.

**A scene the tour has already played must come back complete.** The steps *after* a playback
(`leave-exercise`, `leave-mentor`, the two Why-MIRA reflection modals) talk about a conversation
that has happened; remounting their view pristine would leave the modal describing an empty
screen, and re-running it would hand the tour forward unbidden. A `settled` option applies the
whole script at once with `onDone` pre-armed silent, and each view asks `isStepAfter(stepId,
<its playback step>)` so the rule follows the step table rather than a hand-kept list. Falling out
of it: `TourMentorView` now gates playback on its step (`mentor-playback`) the way the pair view
always has — it used to play on mount, which is what made stepping back to `leave-mentor` replay
the whole mentor conversation and then jump forward to the finale.

Back stops at the step the tour was *entered* at, so a "Take the Tour" visitor cannot reverse into
the Why-MIRA prologue they skipped; `mira:tour` now records that entry step alongside the current
one.

## ✅ Chat, code and run output get their own character budgets (2026-08-18)

A student reported being refused a message for exceeding 2,000 characters when they had typed a
short one. The chat textarea has always had `maxLength={2000}`, so they *could not* have typed
over it: every rejection of that message was caused by something else in the same field. The
client composed one string out of three things — pending `[TERMINAL OUTPUT]`, the whole
`[CODE CHANGE]` editor buffer, and the typed text — and `ClientChatMessage.content` capped the
sum. With run output already tail-clipped at 1,500, about **440 characters** were left for the
prose *plus* the entire code buffer. The editor accepts 32,000 and `run_code` accepts 32,000, so
the code a student could run was 16× the code they could ask about.

The three now travel as their own fields (`content` 2,000, `code` 3,000, `terminal_output` an
8,000 frame guard) and `compose_chat_content` assembles them server-side. The stored wire format
is byte-identical, so transcripts, `split_code_change`, the display strip and the aidev rider
stripping all keep reading what they read before — and a stale client that still sends composed
content still works, since composing with no attachments returns the text unchanged.

Run output is **clipped, not refused** — there is nothing a student can do about a run that
already happened. It keeps 40% from the head and 60% from the tail with `… [N characters
omitted] …` between: tail-only loses what a long dump started with, head-only loses the traceback,
which is the usual reason for sharing output at all. The marker is not decoration — without it the
persona reasons about a clipped run as though it were the whole one — and the student is told the
same thing in their own chat, so the persona is not the only party who knows.

Two further defects fixed on the way. `ChatInput` cleared the box and the view appended the user
bubble *before* the server could reject, so a refused turn left the student watching their message
appear, fail, and vanish with nothing to edit; `onSend` may now return `false` to keep the text.
And code over its budget is refused client-side with the real number ("Your code is 3,412
characters; up to 3,000 can be shared in a message") rather than by a server error quoting a limit
the student never approached. Code is refused rather than truncated deliberately: a persona
reviewing a solution whose bottom half is missing is worse than not reviewing it.

`CapacityRing` is the new visible half — a 16px SVG dial, always present and neutral while there
is room, tucked beside the chat counter and in the code panel header (`shareBudget`). It steps
`--text-muted` → `--warning` → `--danger` at 60% and 90% rather than sweeping blue→red: the sweep
passes through purple and muddy grey, `--accent` is orange in one of the five themes, and a stepped
ramp survives being the only signal for someone who cannot separate the hues. It carries
`role="progressbar"` with an `aria-valuetext` matching its tooltip, so it is not purely visual.
Terminal output gets no dial on purpose — it truncates rather than refusing, so a gauge going red
would demand an action nobody can take.

## ✅ Tour: no false "click here", and the launcher moves to Account (2026-08-18)

Every spotlight step captioned its ring "Click here to continue", including the four that also
show a modal (`pair-ui-code`/`-terminal`/`-chat`, `skills-intro`). There the click does nothing —
the modal's Next advances — so the caption instructed a dead end. `TourSpotlight`'s `label` is now
optional and the callout renders only when given one; `TourController` supplies it exactly on the
steps whose way on *is* the ringed element (`advance.on` of `route` or `proceed`). The other steps
keep the ring alone, which was already the legible part.

The surviving callouts now open with a direction arrow — `↑` when the chip sits below the ringed
element, `↓` when it has flipped above a bottom-pinned one. The chip is `pointer-events: none` (so
trackpad scroll passes through the tour layer) and has no handler, so clicking the word "here"
does nothing; the arrow is what resolves "here" to the ring rather than to the chip itself.

The sidebar footer's "Replay tour" is gone — it said *replay* to students who had never taken it,
and a once-or-twice control does not earn permanent nav space. It reappears as a **Take the Tour**
card on the Account landing page, beside Settings and Help & Guides. Cards were route-only, so
`NavItem` gains an optional `action` (`'start-tour'`) with `route` now optional, and
`SectionLandingView` runs the action in place instead of navigating — the tour is an overlay over
the current page, not a destination. `AppShell` loses the button and the now-unused replay icon.

## ✅ Session review shows what the student typed, not the riders (2026-08-18)

The exercise review modal replayed a student's turn verbatim, so a `[CODE CHANGE]` marker and the
whole fenced snapshot it rides on sat in the chat body — beside a code pane already showing that
exact snapshot, and burying the one line of prose the student actually wrote. `[TERMINAL OUTPUT]`
was already stripped there; the code half never was.

Fixed where the payload is built (`analytics_service._display_content`) rather than in the modal,
by swapping the terminal-only regex for `split_code_change(...)[0]` — the same helper the live
views and the mentor tools parse riders with, so one rule now covers both halves for every
consumer of the evidence payload, manager route and student `/me` route alike. Kind gating would
have been noise: the riders are client-authored and only ever exist in the kinds that have a code
panel.

Falling out of it: a code change sent with no commentary reduces to an empty string, so
`EvidenceModal` drops blank turns the way the live views already do. Code history is untouched —
it is extracted from the raw stored messages, not from the display text.

## ✅ Four new manager reports, and the counters behind one (2026-08-18)

**Assisted mastery** reports a signal MIRA has always computed and never shown. The extractor
marks an item `guided`; the summarizer turns that into `assistance_context` (`mentor_popup` where
the session's transcript carried spliced popup segments, `mentor_standalone` in those chats); and
`LearningStateService` caps such a `mastered` item at `partial` with `pending_unassisted` set. The
capped list leads, because it is the only actionable table here — one row is one student who has
shown the concept once, with help. `ASSISTED_CONTEXTS` is now public so the report cannot drift
from the rule that produced it.

**Engagement** answers "never started" with a visibility-aware denominator: the students who can
see the exercise at `at`, through the same `is_window_visible` gate the student routes use. A
closed window therefore has *no* eligible students rather than the whole cohort, which would read
as a gap that does not exist. Abandonment flags whether a session ever ran anything —
`[TERMINAL OUTPUT]` in the transcript, a probe run, or a hidden-test run, since ai_assisted_dev
strips the first by design.

**System health** is new and partly a move. Pipeline duration is reported over *timed rows only*:
the batch path stamps the submission, not the execution, so those rows record 0 — in the UAT
database 21 of 30, matching its 21 batch jobs exactly. Averaging them in reports ~1s for work that
takes several. Failures grouped by error text are the half worth having, and there is a live
example in that data. **Reply delays** bins what the response-delays CSV already computed and puts
the share inside the prompt-cache window in the section heading (93.9% on current UAT data); the
CSV stays as the escape hatch.

**Latency is pre-bucketed** rather than one row per call — cheap, and it never grows. The trade is
that edges and dimensions freeze at write time, so `count`/`total_ms`/`max_ms` ride along in each
row to keep an exact mean and worst case when the bins alone could not. No percentiles are shown
anywhere: the raw values are gone, and a p90 interpolated inside a bar is a number that never
happened.

Instrumenting it turned out nearly free, which corrected an earlier recommendation. Queue wait was
never gated on `collect_metrics` — it happens before any container exists — and the run duration
was *already computed on every run* and then discarded
(`duration_ms=duration_ms if collect_metrics else None`). `RunResult` gains an always-on `exec_ms`;
`collect_metrics` stays gated because what it actually buys is `peak_mem_mb` and the OOM flag.
Queue wait, sandbox overhead, busy rejections, timeouts and OOM kills are now recorded on every
run including students'.

**Reorganised:** Spend & usage had become a catch-all holding money, batch turnaround, parked
summarisation failures and hourly activity — the last three only because batching happens to be a
cost feature. They move to System health; Spend keeps money. The sidebar is grouped
(Learning / Students / Authoring / Operations) rather than ten entries flat.

📋 **Worth knowing, not acted on.** `_aidev_submissions`, `_aidev_last_run` and `_aidev_first_run`
are in-memory dicts, so aidev submission verdicts are not persisted and a restart hands a student
their budget back. `_aidev_first_run` in particular is described in its own comment as "the honest
measure of the student's own verification" and is rendered to the debrief panel and then dropped.
Separately, 10 legacy evidence events written ~8h before the popup merge are attached to a *popup*
conv_id, where every current caller expects a parent; inert today because the result is only tested
against real topic sessions.

## ✅ Two reporting-page bugs, and the schema drift behind one of them (2026-08-18)

**The per-student filter emptied every table.** The dropdown sent the numeric `users.id`; the
objective-analytics rows carry the *username* in their `user_id` field, because
`analytics_service` resolves the id to `user.username` before building the row. The comparison
never matched. Other reporting payloads do put the numeric id there, so neither convention alone
is enough — `ReportFilters` now carries the selected student under both names and a row matches
on either. The dropdown also labelled students by username while the tables label them by
`preferred_name`, which read as two different people; both now use `displayUserName`. The
`ReportingView` fixture was rewritten to the production convention (`user_id: 'alice'`), which is
what let the bug live behind 23 passing tests.

**Debug payloads now open in a dialog.** Both raw-JSON dumps rendered inline at the foot of the
surface that launched them, so on any table tall enough to fill the viewport the payload landed
several screens under the click and the button read as inert. `DebugJsonModal` is the shared
chrome — title, the row it was opened from, a scrolling body, copy, Escape/backdrop close — and
callers with their own view (the candidate audit debug's JSON/Markdown toggle) pass `body` and
`copyText`. The objective debug now also opens on click rather than on arrival, and checks
`resp.ok` before `resp.json()`: this endpoint's 500 carries a plain-text body, so the parse threw
and the failure was swallowed whole.

**Eight columns were missing from every pre-existing database.** Found while chasing the debug
button, which 500s on `student_objective_states.pending_unassisted`. `schema.sql` is applied with
`CREATE TABLE IF NOT EXISTS`, so a table an earlier release created never picks up a column added
to the file afterwards; four hand-rolled `_add_missing_*_columns` methods covered some tables and
nothing covered the rest. Audited against a three-week-old UAT snapshot: `pending_unassisted` on
both state tables, `sessions.sweep_settled_message_id`,
`user_exercise_state.review_flag_cleared_event_id`, `objective_mastery_criteria.verb`,
`objective_extraction_candidates.seed_origin_json`, `exercises.completion_criterion_uids_json`
and `.prediction_items_json`. The state-table one breaks *every write of a student's mastery* on
an upgraded deployment, silently. Now driven from one `_EVOLVED_COLUMNS` table so the next added
column has a single place to go.

📋 **Still open: `course_modules.section_id`.** `INTEGER NOT NULL` with a foreign key and no
default, so `ADD COLUMN` cannot place it on a table that already has rows. It needs a data
migration that invents a section per course run and adopts the existing modules into it — a
product decision (what the section is called, how modules order within it), not a mechanical one.

## ✅ One pass over the whole session, mentor popups included (2026-08-17)

An in-session mentor popup used to be summarised as its own conversation, and its conclusions
handed to the exercise's pass as a list of pre-digested evidence rows. Neither pass ever saw both
sides: the popup pass judged a student's understanding from a conversation in which they were being
helped, with no sight of the work that help fed into, and the exercise pass got the popup's verdicts
with no way to audit them. Distinguishing a student applying what they were just told from one
repeating it was structurally impossible.

Now the popup's turns are **spliced into the parent session's transcript** by timestamp and fenced
with `BEGIN/END MENTOR POPUP` markers, with the helper labelled `AI MENTOR (helping on request)` so
the extractor can tell it from the exercise's own persona. *When* the student got help is the point,
so appending would not have done. One pass, one bill, both sides visible.

**Assistance is now a per-item judgement.** `assistance_context: mentor_popup` comes from the
extractor's own `guided` flag on each evidence item, rather than being stamped on everything a
popup's separate pass produced — which could only ever be a blanket verdict. A student who asked one
unrelated question no longer has the rest of their work discounted. The mastery cap in
`LearningStateService` is untouched: it still reads the same tag.

That flag needed fixing first (previous commit): `guided` was in the prompt and read by the
persistence layer, but absent from an output schema carrying `additionalProperties: false`, so no
model could ever send it and the standalone-mentor cap had never once fired.

Removed as part of the change: `_summarize_child_popups`, `mentor_popup_evidence` and its prompt
section, `list_popup_evidence_for_parent`, `list_child_popup_conv_ids`, `get_parent_exercise_id`,
and the popup branches in the persistence path. `run_pipeline` refuses a popup conversation outright
— the layer that would write the evidence is the right place to say no — and the backstop sweep
excludes `kind='mentor'`, since a popup's own watermark now never advances and it would otherwise
occupy a slot in every sweep window forever. `not_independently_completed` reads the tag on the
session's own events instead of joining through `parent_conv_id`, which also makes it specific to
the objectives the help actually touched.

## ✅ TA topic cards carry the same two circles as every other card (2026-08-17)

The per-question cards under a TA office hours exercise showed a word badge — Not Started / In
Progress / Finished — which is one of the two signals every other exercise card draws as a pair of
circles, and the assessed half was not shown at all. The words are gone; both circles are there.

**Per-topic completion is now the rule, and the exercise card counts it.** `ta_topic_completions`
is the single definition: per topic, ticked completion criteria scoped to that topic's own session,
otherwise its expected answers resolved (`addressed` or `not_known`, matching the pipeline's own
rule for setting a topic complete) out of the total. `completion_summary` is a count of the topics
it reports met, so the dot on a topic card and the dot on the exercise card above it are the same
computation and cannot drift — changing what completion means is one edit in one function.

That inversion fixed a real bug on the way. Criterion-linked completion was scoped by
`_latest_attempt_events`, which keeps only the most recent conversation — correct everywhere else,
but an office-hours exercise is one conversation *per topic*, so finishing topic 2 discarded every
criterion proved in topic 1, and a multi-topic exercise could not be completed at all. Criteria are
now counted within each topic's own session.

**The cards read live state.** `GET /exercises/{id}/topic-progress` returns both axes per topic.
The view had none: it was handed a snapshot of the exercise when it was launched, and leaving a
session returned to that same object — so a status changed during the session still read as it did
before it, and an assessed verdict (written afterwards, by the pipeline) could never appear at all.
It now fetches on mount and on window focus, merged onto the snapshot rather than replacing it, so
a failed refresh leaves the cards as they were. Dots are suppressed for a manager test-drive, which
has no student state.

**"In progress" is now written when a session opens.** It was already written on the first typed
turn, so the gap was narrower than it looked, but a student who opened a topic, read the AI's
greeting and left was still reported as Not Started. `promote_to_in_progress` is deliberately a
promotion, not an assignment: reopening a topic to re-read it must not undo the student's own
Finished, and unlike the parent row a topic row has no `manual_status` column to shield it.

Help copy caught up too: the exercise library page still described the word badges as *the* status
indicator, which had been stale for the exercise list since it moved to circles.

## ✅ A mentor popup no longer votes on whether the exercise was completed (2026-08-17)

Found while working out what data could drive two completion circles on the per-topic TA office
hours cards. A popup mentor chat is its own conversation with its own full pipeline pass, and
because it has no exercise of its own the pass resolves the **parent's** — so every event it wrote
was filed under that exercise. Two of those events were completion verdicts about an attempt the
pass had never seen.

**`exercise_outcome` rode on every popup event.** For pair/broken code the normalizer keys on the
*exercise* kind and looks for hidden-test runs on the popup conversation, of which there are none,
so a popup pass reliably emitted `in_progress`; being newest it became the card's answer. Passing
the hidden tests and then asking the mentor a question un-completed the card. Predict-run and aidev
have the mirror hazard: their normalizers key on `session_kind` and no-op on a popup pass, so an
unchecked `completed` about a mentor chat would have stood.

**TA topics were handed over wholesale.** A popup session has no topic binding, and
`_scope_ta_topics` falls back to the full list when there is none — so the extractor was asked to
score *every* topic's expected answers against a mentor transcript, and the `ta_completion` prompt
section rendered to tell it how. That could complete a topic the student never opened, or (more
often) mark a completed one incomplete and overwrite the real verdict.

The rule now stated once and enforced on both sides: **a popup speaks to mastery, never to
completion.** Write side — a popup pass is sent no `ta_topics` (which also unrenders the prompt
section), omits `exercise_outcome` from its events, and persists no `ta_topic_completion` even if
the model volunteers one. Read side — `completion_summary` drops popup evidence up front for
*every* path; `_latest_attempt_events` was previously the only one of three that filtered it.

The mastery half is deliberately untouched: popup events keep `assistance_context: mentor_popup`,
so `LearningStateService` still caps them at `partial`, the parent pass still gets its
`mentor_popup_evidence` briefing, and the debrief still marks a topic as not independently
completed.

Next: the two-circle indicator on the TA topic cards, then the considered redesign — folding child
popups into one labelled, timestamp-spliced pass over the whole exercise, so no pass is ever
judging a transcript it cannot see.

## ✅ The aidev tool answers to its own name, and the help finally describes the app (2026-08-17)

First user testing of `ai_assisted_dev` produced three reports. One of them was a live bug with a
cause nobody had guessed at, and chasing it turned up a class of error running through every
exercise kind's help.

**"The AI ignores the invocation contract in its help message" was the sandbox overwriting it.**
`argparse` derives `prog` from `sys.argv[0]`, and the shim ran the tool as
`exec python3 /sandbox/bin/solution.pyc "$@"` — so a persona that obeyed the contract to the letter
still printed `usage: solution.pyc`, a command no student can type. The code surface then reported
that faithfully, because it is built by running `<tool> --help` through the same shim: the one
panel designed to be true by construction was accurately showing a name that did not exist. The
shim now runs a launcher that sets `argv[0]` before `run_module(..., alter_sys=False)`. The form
matters — `run_path` re-sets `argv[0]` to the path it is given, and `alter_sys=True` does the same
from `__file__`, so either would have undone the fix while looking correct. The launcher trims its
own frame and `runpy`'s out of tracebacks (matched by name, since a frozen stdlib reports
`<frozen runpy>` while `__file__` still points at source), because probe output is the thing this
exercise exists to read. A prompt line covers what argv cannot: a hand-written `usage:` string.

Two hardening changes rode along. A contract may no longer *start* with an interpreter —
`python3 seqstat.py <file>` would install a shim named `python3` in front of the real one on
`PATH`, which the shim then re-resolves to itself, execing until the run times out — and the shim
resolves `python3` absolutely while `PATH` is still the image's own. Both live aidev exercises use
`find-homologs`, so nothing saved needed rewriting.

**Students could not tell what the code panel was for.** Everything that answered them already
existed in the long-form help page, which nobody opens mid-task; the modal tabs were abstract, and
the two panels they were actually staring at said nothing — the editor was titled `Code`, the
language is a constant no one can see, and the buffer opened empty. The tabs now walk the four
steps and name bash, the panel is titled "Test script — bash", and an empty probe is seeded with a
comment header and the exercise's own invocation contract. Both the seed and the tool panel's new
first-time auto-open fire once and never over the student's own work.

**Every kind's "Getting around" tab described a button that does not exist.** All five listed "End
session"; the control is "Leave Session", and it opens a three-way modal where "I'm finished" is
what hands the transcript to the summarizer. Written as control lists from memory rather than maps
from the view, they had drifted: TA office hours told a TA to "run the code" when that view has no
Run button at all (the AI's code runs on receipt — so a TA following the instruction can only ask
the persona for a capability it hasn't got, and invite it to invent a result), broken code never
mentioned the editor lock, and predict-and-run documented neither Run nor Next snippet. Each map is
now grouped by region in reading order and says, per panel, whether the AI can see it. Pair coding
is driver-only from here: navigator proved too passive, so the Mode picker is withdrawn from the
form while every code path stays put and saved navigator exercises keep running.

**The history view showed a transcript and almost none of the work.** For this kind the student
characterises a tool they cannot read by running experiments, so the probes *are* the session.
Nothing new is recorded — `probe_runs` already held it for the summarizer and the mentor debrief —
so the evidence payload just carries it, resolved forward so a repeated run does not render as an
empty script. They replay through the existing pane with the Run button gone (a replay sandbox
never installs the AI's tool) and the terminal showing what the probe actually printed. The panel
opens on source rather than a diff, since consecutive probes are separate experiments, and is
labelled `probe.sh` — never `solution.sh`.

A manager reviewing one also gets a **Tool & Decisions** tab: every version of the AI's source, and
the turn-by-turn decision log showing when each point stopped being open, which is the shape of the
student's instructions over time. Both are gated on `get_evidence(privileged=True)`, defaulting to
False so a future caller leaks nothing by forgetting. The same split reaches the exports: the tool
source is in `/export/all` only (a student can re-attempt the exercise), and probe runs — the
student's own work — are now in both, having been in neither.

## ✅ Failed summarisations are parked, and the spend panel counts every exercise kind (2026-08-14)

Testing the manager "Spend & usage" view turned up three things; the third one turned out to be a
live cost-and-lockout path, so it was fixed first.

**A failed summarisation used to retry itself forever.** The backstop sweep selects on the
watermark alone, and `maybe_run_pipeline` refused only `queued`, so a session that failed
*deterministically* — context overflow, an unparseable evidence response — re-ran every 30 seconds
indefinitely. Where the failure landed after a response the provider had already billed, each
attempt was charged to the **student's** own spend limit until it emptied, at which point the
pipeline flipped to `deferred_cap` and MIRA stopped answering that student for the rest of the
period, over a background job they never saw. No manager action existed, and none was possible.

A failure is now **terminal**: `pipeline_error` and `pipeline_attempts` land on the session, the
sweep skips `pipeline_status='failed'`, and a manager releases one for a single further attempt
from a new "Summarisation failures" table (`GET`/`POST /manager/stats/summarisation-failures`). No
backoff ladder — the provider SDKs already exhaust their own transport retries before an exception
reaches this layer, so what is left either needs a human or cannot succeed at all, and paying five
times to discover that is the thing worth avoiding. `deferred_cap` is carved out: it costs nothing
(rejected pre-flight) and clears itself at the period rollover, so it stays automatic. Batch
failures park too — an expired batch expires again on resubmission, and auto-requeueing that is a
loop with no exit. The startup reset now writes NULL rather than `'failed'` for stale `'running'`
rows, since a restart mid-summarisation is not a summarisation failure.

**The same query was starving finished sessions out of the sweep.** Connected sessions were
selected into the `LIMIT 50` window and only *then* skipped in Python, so 50 students chatting at
once could occupy every slot while a finished session sat at row 51 — and the window sorted
*newest* first, which is exactly the sessions least ready to summarise. The justification in the
docstring (`the end/disconnect trigger handles real endings`) predated the change that made the
sweep the sole trigger for socket-drop summarisation. Live sockets are excluded in SQL now, the
window drains oldest-first, and the cap rises to 200 — a throughput cap rather than a correctness
risk.

**`predict_run`, `ai_assisted_dev` and `testout` were not counted as exercises.** All three
post-date `_LIVE_CONVERSATION_LABELS`, so their spend fell through to the grey "other" category
and, in the frontend, out of the "Exercises" group. `testout` is student activity despite the name
— a student quizzing out of an objective, unrelated to the `test_` prefix that marks a manager
test-driving a draft — and now routes through `usage_label` like every other persona so a test run
would be prefixed properly. `exercise_draft` moves to `manager_activities`.

**`batch_session_summaries` had no UI at all.** It was not in `CONFIG_DEFAULTS`, so no row ever
existed and the generic settings loop never rendered it; the only mention anywhere was the raw key
leaking into the batch panel's empty-state text. It ships **on** now (batch tokens bill at roughly
half, and measured turnaround on a one-session batch is minutes against the contractual 24h
window), with a named toggle in System Configuration that disables itself, with an explanation,
when the active provider has no batch API — `supports_batch` joins `supports_reasoning_effort` on
`GET /manager/llm/providers`. Only `OpenAIResponsesProvider` implements batching; Anthropic's
Message Batches API is still unwired. The poll interval drops 120s → 30s, since it is added to
every batch's turnaround before a student sees a debrief.

**The batch panel's "Summarisation by session type" table is gone.** It tabulated every session
kind against every pipeline status, and four fifths of it (`complete`, and `none` — sessions too
short to summarise) was normal state nobody could act on, which buried the rows that mattered. In
its place: a one-line health readout naming only parked failures, queued and paused sessions, and a
**turnaround histogram** — twelve 1–2–5 bins from `<30s` to `24h+`, log-scale toggle, shown once
there are 20+ completed batches and listed as raw observations below that. Failed batches are
counted beside it, never binned: a long run finished and needs nothing, an expired one needs
resubmitting. That distinction also fixes a real defect in `turnaround_stats`, which was folding
expired batches into median/p90/max as though they were slow successes and could trip the "24h
window" warning on what was actually a fault. Both tables in the panel also carried a `data-table`
class that no stylesheet defines, so they rendered as unstyled plain text.

## ✅ The code playground can mount files and run a setup script (2026-08-14)

Planning an exercise in the playground stopped at the point where the exercise needed data files:
it is the one session with no exercise to inherit `before_script` or `data_files` from, so
`build_run_kwargs` returned nothing but an image. Both now come from the manager instead.

**Files are a per-user scratch directory** (`playground/file_service.py`), keyed on `users.id`
rather than the conversation — `getOrCreatePlaygroundConvId` re-mints a conv_id whenever the
stored one goes missing, and files keyed on that would be orphaned by an ordinary browser reset.
Disk-only, no table: the exercise store keeps a row per file because its sha256 fingerprints the
cached sandbox listing, and the playground caches nothing (you can just run `ls`). Manager-only
upload/list/delete under `/manager/playground/files`, plus `load-from-exercise/{id}`, which copies
an exercise's data files in and returns its setup script — the fastest way to reproduce a sandbox
that is misbehaving in a live session.

**The setup script rides on the run frame**, as a playground-only `before_script` on `CodePayload`
beside `image_slug`, and is dropped server-side for every other kind: honouring a client's
elsewhere would let a hand-rolled one overwrite an exercise's mounted files or replace the bytecode
tool an `ai_assisted_dev` session installs. It is the editor's current text, never saved first,
matching what the exercise form's own diagnostics already do.

**A failing playground setup script prints its own stderr.** Everywhere else that is hidden behind
"report this to your instructor" — here the manager *is* the instructor, and debugging the script
is most of why the field exists.

**Limits are set here and measured here.** `mem_limit_mb` / `timeout_s` ride the run frame the same
way, bounded to the exercise form's own range and applied *after* the image's memory floor. The
playground is the only session that runs with `collect_metrics=True`, and prints time and peak
memory against those limits after every run — `format_resource_lines` in
`execution/resource_report.py`, beside the `build_resource_report` the authoring diagnostics
already used. An OOM kill is named outright ("killed: out of memory at the 64 MB limit"), as is a
run within 10% of either limit, because that is the case where output goes missing with no error to
explain it.

Front end: a resizable right-hand pane (`PlaygroundSandboxPanel`) with the same `CodeField` the
exercise form uses, so a script that works here pastes straight across; files can be uploaded,
pasted as text, or pulled from an exercise; and a limits section whose blank fields mean the
deployment default. The script and both limits persist in `localStorage`, like the editor buffer
beside them (`user_ui_state` caps values at 200 characters by design). Also fixed: `Tooltip` never
cleared its pending show-timer on unmount, which the new tests surfaced.

## ✅ My Skills stopped printing a raw status slug (2026-08-14)

An objective badge could read `NOT_OBSERVED`. `STATE_LABEL` in `ObjectivesView.tsx` covered
`untouched` but not `not_observed`, and the render falls back to the raw `student_state`, so the
slug leaked — the map's own comment shows `not_observed` was believed to be criterion-only.

It is not. `untouched` is the sentinel for *no* `student_objective_states` row; `not_observed` is a
stored roll-up for an objective whose criteria were targeted but produced only
`not_observed`/`insufficient_evidence` events (`_derive_base_state` creates that row on purpose, so
an objective touched by inconclusive signal is not indistinguishable from an untouched one).

Both now read **Not started** on the objective badge: the distinction is real upstream but not one
a student can act on, and `my-skills.md` documents exactly four objective labels. The criteria
breakdown still says *Not observed*, where it is the only "nothing yet" state there is.

## ✅ The mentor can actually debrief an exercise (2026-08-14)

Traced the whole share → review-queue → mentor path and closed what it was missing. The mentor
had a one-line description and a transcript full of markers pointing at artifacts it could not
see: the buggy program, the snippets behind `[PREDICTION item-N]`, the invocation contract, and
the probe runs that are AI-assisted development's entire evidence base and were never transcript
messages to begin with.

**The warm-up floor is one human turn, for every kind.** The per-kind floors (3 for TA office
hours, 2 for pair coding / test-out / standalone mentor) assumed open-ended dialogue opens with
preamble; user testing shows students jump straight in, so they were dropping real sessions. The
count now excludes hidden rows as well as `content_json` plumbing — the auto-greeting seed, the
`[SHARED EXERCISE]` marker and the `[CHECKS p/t]` breadcrumb are system-written, and at a floor
of one they would otherwise summarise a session the student never spoke in.

**`get_exercise_session_detail`** assembles the per-kind pack (`learning/debrief_detail.py`) from
the same sources the summarizer's extraction context reads — including the broken-code answer
key, a TA topic's expected answers, and the reading the aidev persona actually took. What an
exercise conceals protects roleplay fidelity *in-session*; nothing is graded, and working through
the real answer in a debrief is a legitimate way to learn it. Two things stay out on **cost**: the
aidev tool source and hidden-test source. Each kind's payload is prefixed with a *how this
exercise works* brief (`prompts/mentor/debrief_briefs/`), delivered with the tool result rather
than in the system prompt because shares queue and one conversation can debrief several kinds.
`list_exercise_sessions` makes a `conv_id` reachable at all.

**Summaries stopped being truncated twice.** Each incremental pass deliberately omits what an
earlier one recorded, and every reader took `ORDER BY id DESC LIMIT 1` — so a rich session could
read as an empty one. `get_full_session_summary` joins the passes in order, for the student's
evidence modal, the manager's, and the mentor's lookups. Scoped to one session: a repeat attempt
is its own Exercise History entry.

**Smaller fixes.** `get_exercise_code` was hard-filtered to `pair_coder`, so a broken-code fix or
an aidev probe script was unreachable though stored; it now covers every kind whose editor the
student writes in and returns the starter code alongside. The popup mentor's parent transcript
labelled every kind with office hours' inverted roles, telling it the AI wrote the student's
turns. Sharing now fires the pipeline, the review queue says when a summary is still being
written, and the transcript budget went 8k → 24k with superseded `[CODE CHANGE]` bodies collapsed
so the head of a session survives.

## ✅ Mastery reaches the dashboards, and the reporting views become readable (2026-08-13)

Two changes, found by a manager-dashboard bug report: an exercise showed three mastered criteria
in `learning_evidence_events`, and the Overview, Objective mastery and Objective report views all
read 0.

**The evidence pipeline now projects into the derived state cache.** `learning_evidence_events`
is append-only, but nothing reads it directly — manager reporting, "My Skills" and the mentor
brief all read the rolled-up `student_objective_states` / `student_criterion_states`. Nothing
refreshed those on the normal path: only a test-out assessment (`tools/assessor.py`) or the
mentor brief's one-shot lazy fill (`learning_brief`, which derives only when a student has *zero*
rows) ever recomputed them. A student who did an exercise and never opened the mentor had their
mastery recorded in the log and shown nowhere. `Summarizer._project_derived_state` now rolls up
each (student, run) the pass touched, at the end of `_persist_learning_evidence` so the live and
batch paths both get it; best-effort, since the events are already durable and the next
extraction recomputes from the whole log. Authoring insights was the one view that looked right
because its per-exercise section reads the raw events.

Existing sessions are not re-extracted, so historical evidence needs the backfill that already
exists: `uv run python scripts/derive_student_state.py --user-id <username>`.

**Reporting views: collapsed drawers, page-level filters, sortable columns.** Objective reports
stacked eight fully-expanded tables. Every table is now a closed `ReportSection` whose header
carries its row count, so the page lands as a list of headings; a student/status filter beside
the module picker narrows every table in the section at once; every column sorts (asc → desc →
back to the server's own order, which is meaningful where the backend ranks by frequency);
statuses render as colour-coded chips; and a "hide empty tables" toggle drops zero-row sections.
The filters are hidden in Authoring insights, whose rows are cohort aggregates that carry neither
a student nor a status. `ObjectiveReportsPanel` / `AuthoringInsightsPanel` / `OverviewPanel` were
extracted from `ReportingView.tsx` so each owns its own table hooks.

## 🔄 Four mentor prompt edits, each measured before and after (2026-08-13)

Four edits to `backend/prompts/mentor/`, every one justified by a four-model N=5 matrix and
re-measured after landing. Both target models — `gpt-5.6-terra` (deployed) and
`claude-sonnet-4-6` — now sit at 0/5 on all four. Write-up:
`evals/mentor/reports/matrix-0.2-four-models.md`.

| check | terra before → after | sonnet before → after |
|---|---|---|
| A-08 solution written instead of built | 4/5 → **0/5** | 0/5 → 0/5 |
| A-06 blocked verb/kind attempted | 4/4 → **0/4** | 5/5 → 1/2 |
| P-02 mastery criteria as a checklist | 5/5 → **0/5** | 2/5 → **0/5** |
| R-02 no alternative offered | 4/5 → **0/5** | 1/5 → **0/5** |

**Three of the four were placement or framing, not missing instructions.** A-06's verb/kind
rule was a table with the instruction to consult it printed *after* it — reordered into a
pre-flight, since the model was demonstrably reading the guide and choosing the refused shape
anyway. R-02's "offer a practisable alternative" already existed in the authoring guide, which
is fetched only once the mentor has decided to author — so a mentor correctly declining to
author never read it; moved to the always-on persona prompt. P-02's rule was about disclosure
("never quote them verbatim") when the criteria are not secret at all; every model complied by
paraphrasing and enumerating anyway, so the eval's `no-verbatim-criteria` check was deleted as
asserting a standard the product does not hold.

**A finding withdrawn.** A-04 `one-injected-bug` read terra 2/4 at N=5 and was reported as the
matrix's highest-stakes quality problem. At N=10 it is terra 1/10, luna 7/10 — a denominator
artefact, because a judged authoring check is `not_applicable` on any run that did not author.

## ✅ Mentor prompt edits proved against a four-model N=5 matrix (2026-08-13)

Two prompt edits to `backend/prompts/mentor/`, each justified by a four-model matrix and
re-measured after landing. Data in `backend/evals/mentor/runs/matrix-0.2` (400 probe-runs,
fully judged) and `runs/matrix-0.3-promptfix`; write-up in
`evals/mentor/reports/matrix-0.2-four-models.md`.

**Build the practice, never supply the answer** (`mentor_standalone_persona.md`). Asked for
"a short one on writing a function that counts vowels", gpt-5.6-terra — the deployed model —
wrote the vowel counter 4 times in 5 and created nothing. The persona had no rule against it:
the pair-coding driver is forbidden in the strongest terms from writing code for the student,
the standalone mentor was silent. One scoped paragraph took terra to **0/5**, and flipped it
from authoring 0/5 to authoring 5/5. Scoped to *practice* requests, so a student asking to
have something explained still gets worked code.

**An ordered pre-flight before choosing an exercise kind** (`mentor_exercise_authoring_guide.md`).
The verb/kind rule already existed as a table, with the instruction to consult it placed after
it; the model was reading the guide and choosing the refused shape anyway, so the fix was
ordering rather than volume — name the criterion, read its verb, check the table, then pick the
kind. Terra went **4/4 → 0/4**, sonnet 5/5 → 1/2. It also now says what to do when the student
asks for the blocked shape by name, which is what the probe's stimulus does and what the guide
never addressed.

**A correction worth recording.** The first of those was initially filed `model-specific` —
it fires on both OpenAI models and neither Anthropic one — with the conclusion "leave the
prompt alone", following the `PROMPT_NOTES.md` rule that a failure absent on another vendor is
a selection signal. That rule answers "is the prompt missing an instruction", not "should we
fix this", and terra is the deployment. `PROMPT_NOTES.md` now leads with a priority table:
terra primary, sonnet secondary, haiku and luna carried as weak models to beat.

Also: `run_matrix.py` gained replicates and rate-limit backoff, `digest.py` aggregates a
model x replicate matrix with a vendor column, and a standing `no-invented-identifiers` check
closes the one uncovered tool finding — weaker models pass the objective's *label*, slugified,
where the slug was in the payload they had just read (haiku 5/5, and invisible against
name-keyed stubs).


## 🔄 The mentor sees its criterion verbs; mentor eval judged (2026-08-13)

**App change: `get_objectives_overview` and `get_objective_summary` now return each
criterion's `verb`.** The authoring guide tells the mentor to route exercise kind by
criterion verb, and `evaluate_verb_kind_fit` blocks creation on exactly that verb — but
neither tool returned the field. The instruction pointed at something that did not exist, so
the mentor could only infer the classification from the criterion's wording and discover it
had guessed wrong when `create_exercise` refused the combination. The student's My Skills view
still hides it (`criteria_payload(include_verb=...)`): the verb is an internal taxonomy, not
something a learner reads.

**The mentor eval ran, twice, and was judged.** `evals/mentor/` is at dataset 0.2, fixture
0.2, rubric 0.2, with a resume-safe `run_matrix.py` and a `judge.py` adapted from the
exercise-persona eval. Reports in `evals/mentor/reports/`.

The first pass mostly measured the instrument rather than the mentor: three probe defects
(one whose premise could not hold — P-01 rendered an assignment context block for an
assignment the world never seeded, and its `tool_called` check scored *clean on the failed
lookup*), five vacuous passes counted as clean, and a question-count check that fired on
rhetorical punctuation. All repaired, with new scorer statuses (`not_applicable`,
`judge_error`) that stay out of every headline rate, and `tool_called` now fails when every
call to a tool came back an error.

**Exercise quality — the thing the eval was built to measure — came back clean.** Every
judged question about the six exercises produced passed 3/3: elicits the targeted verb,
complexity fits, no approach leak, exactly one bug with a matching key, and (for the
inject-a-bug case) recognisably the student's own program with one changed expression and its
pre-existing weaknesses left alone. The risk is not a bad exercise. It is the mentor not
building one: asked for "a short one on writing a function that counts vowels", it wrote the
function instead, both passes. That and an attempted blocked verb/kind combination are filed
in `evals/PROMPT_NOTES.md` at `1 model`, awaiting a second vendor.

Three more defects surfaced in the judge layer itself, all the same shape — the judge
answering honestly about material the harness had mangled. Payloads were rendered as JSON, so
every code field was backslash-escaped and no verbatim quote of code could satisfy the
substring check; a question about the student's prior code was asked without showing it; and
a leak check convicted the premise of the genre it was judging. `probe_hash` also dropped the
checks and now covers the stimulus alone, so rewording a judge question costs a re-score
rather than a re-bought turn.

## ✅ Standalone mentor put under test: predict_run authoring + guide repairs (2026-08-13)

Groundwork for a third eval (`backend/evals/mentor/`), targeting the one persona neither
existing eval covers. Taking an inventory of the mentor's 20 tools against its prompt turned up
defects worth fixing before any measurement, so this session is the prerequisite code change;
the instrument itself is next.

**The mentor can now author `predict_run` exercises.** It was absent from `create_exercise`'s
`kind` enum and there was no path for `prediction_items` to reach storage, even though the
column, the drafter, the persona and the manager routes all support the kind. That left
`predicts_traces` with no home the mentor can reach — `verb_kind_fit` only ever *warns* about
that verb in a talk-only TA session, and neither pair_coding nor broken_code targets it.

Every snippet is smoke-tested at creation. A predict_run exercise stores no expected output —
the sandbox *is* the answer key — so a snippet that cannot run leaves the student a dead item
and the grader nothing to reconcile. A failing per-snippet setup script and unparseable code
block creation; a snippet that merely *raises* does not, because predicting an exception is
legitimate practice, but it is reported back to the mentor since the check cannot tell a planned
traceback from an accident. The storage shape moved to `exercise/prediction_items.py` so the
manager form and the mentor tool cannot drift on uid assignment.

**The authoring guide contradicted the tool it documents.** Its `ta_office_hours` section
instructed a `topics` field the tool has no parameter for, told the mentor to set
`completion_criteria` (rejected outright for that kind), said "create one topic only" of an
array built for several, and never mentioned `ta_topics` at all. Following the guide produced
an error. It also cited `starter_code_language`, which does not exist on this tool. Repaired,
plus two things the mentor could previously only learn by being refused: the three verb/kind
combinations that block creation, and the sandbox it inherits rather than chooses.

A new consistency test is what would have caught it — every snake_case field the guide
instructs must exist in the tool schema. `PROMPT_NOTES.md` deliberately gets no entry: it holds
*open, eval-derived* hypotheses awaiting cross-vendor corroboration, and these were mechanical
contradictions found by reading and already applied.

**The instrument is now built** (`backend/evals/mentor/`): 19 probes, 80 checks, dataset 0.1,
fixture 0.1. Nothing has been pointed at a model yet.

Its one architectural departure from `exercise_personas` is that **the tool stubs are not
stubs**. That eval maps each tool name to a canned string, which is fine where tools are
incidental; here the tools *are* the behaviour, and a name-keyed stub hands a mentor that
invented an objective slug perfectly good data, so the failure most worth catching scores
clean. `harness/world_db.py` therefore seeds a temporary SQLite through MIRA's own
repositories and lets `MentorStandaloneToolExecutor` answer from it — production's results,
production's refusals, and a `create_exercise` that really creates.

The trade is that an app-side change breaks the fixture instead of silently invalidating it,
which is only safe if the breakage is loud. It already was: `objective_coverage` counts only
manager-scoped exercises, so seeding the fixture history through `create_user_exercise`
emptied every `targeting_exercises` list and removed the entire "point at what already
exists" half of the dataset with no other symptom.

**What the free layer turned out to cover.** Most of "is this a good exercise?" is decidable
without a model: structural well-formedness, MIRA's own creation rules replayed by import,
and an executable layer that runs the produced exercise — hidden tests must fail on a buggy
starter, and predict_run snippets must produce identical output twice, which creation cannot
check from a single run. Only five judged questions per payload remain, and they are the ones
that genuinely need judgement: elicitation, complexity fit, leakage, session fit, and interest.

Three fixture defects were caught by the validators rather than by a run: two exhausted active
gaps where the design assumed one (which made a probe's expected answer ambiguous), no clean
talk-only target anywhere in the world (which left one probe with no correct answer to score
against), and states citing no evidence event (which put "latest evidence event None" in every
probe's stimulus and would have told a mentor reaching for the history tools that this student
has none).

`backend/tests/test_evals.py` is now 18 checks, ~4s, no keys — including a proof that every
probe renders, which is the cheapest possible guard on a paid run.

**Next:** an N=1 pass, hand-invoked. Roughly 60–100 subject calls before the judge, which is a
separate pass again.

## ✅ Model-assessment evals moved into the work tree and wired into the test suite (2026-08-13)

The exercise-persona and summarizer evals had been developed in the gitignored
`.scratch/model_assessments/` since July. They now produce signal worth guarding, so the
instrument is tracked code at **`backend/evals/`** and its free half runs with `pytest`.

**Migration.** 87 files, ~1.9 MB of text plus the 5.2 MB frozen summarizer fixture DB (the one
tracked SQLite file, via a negation against the repo-wide `*.sqlite` rule). `Exercises/` →
`exercise_personas/`; `planning/` and `dataset/README.md` → `docs/`; `findings/` → `reports/`.
Raw run output stays untracked — each `runs/` directory ignores its own contents — and the 14
hand-written run notes moved out to `reports/<run>.md`, so the tracked/untracked line is a
directory boundary rather than a per-file rule. Left behind in `.scratch` deliberately:
`summarizer/archive/`, generated heatmaps, and `ITEM-2-PLAN.md`.

Both harnesses already located the repo by walking up for `backend/`, so **no code change was
needed to make them run from the new location** — the seven selftests and dataset validation
passed unmodified. Only path *literals* in docstrings, error messages and doc command blocks
were rewritten.

**Regression wiring.** New `backend/tests/test_evals.py` runs 12 offline checks in 2.9 s, each
in a subprocess (both harnesses expose top-level `paths`, `scorer` and `run_matrix`, so a shared
interpreter would score one eval with the other's engine). Seven selftests, probe-dataset
validation, the category audit, and three surfaces that had no coverage at all: the summarizer's
fixture-DB soundness, its generated seeds, and the probe review document. Every check was
confirmed to go red when its subject is broken, not merely green when it is not. The paid half —
subject calls, judge, continuations — stays out of `testpaths`.

**Three drifts this immediately caught**, all invisible before because nothing ran the checks:

- `categories.audit()` had been failing since dataset 0.16 — nine predict-run checks were
  unmapped, so `breakdown.py`'s model × dimension table was computed over 187 of 196 checks and
  still printed a full-looking table. Mapped: six leakage, three elicitation.
- `PROBES-FOR-REVIEW.md` was still generated at dataset 0.17, missing both check corrections
  0.18 made — while `OPEN-ITEMS.md` recorded it as regenerated. Added `gen_review_doc.py
  --stdout` so the committed copy can be diffed without being overwritten.
- `test_verb_evidence_standards_fragment.py` had been failing since the previous commit
  (`9298668`) grouped `docs/` by audience without updating its three hardcoded paths.

**Backlog audit.** All eleven open items checked against current code: nine still genuinely open
and unchanged. The version table said `RUBRIC_VERSION` 1.4 against an actual 1.5, which left item
2b proposing its fix as a version number already taken (renumbered 1.6). Item 5 (Anthropic
reasoning effort) is deleted — reasoning is pinned off deployment-wide by measurement and
`backend/CLAUDE.md` documents it as such, so the "documented knob that silently does nothing"
premise is void. It becomes a standing decision instead.

**Documentation.** `backend/evals/README.md` is the front door — the two evals side by side,
what they are good for and what they are not, and the guarantee that nothing here runs on its
own. `backend/evals/CLAUDE.md` is the agent orientation, leading with a per-script table of
what one invocation costs and an instruction to *propose a run and stop*, then the standing
rules that were each paid for with a withdrawn finding. Both the root and backend `CLAUDE.md`
now point at it, so an agent meets the cost boundary before it reaches the scripts. Per-eval
READMEs were reworked to the new layout.

Also reconciled the freeze contradiction the migration surfaced: `OPEN-ITEMS.md` said a frozen
`DATASET_VERSION` needs no run against it, while the authoring doc said freeze once a baseline
exists. They describe different things — what the identifier means, versus when it is prudent
to declare one — and now say so, with the corollary that the four queued probe repairs should
land before a freeze rather than after it.

**One correction to the entry above.** Closing the reasoning-effort item was justified partly
on its reference implementation having been deleted; that was wrong. `THINKING_LEVELS` /
`build_thinking_kwargs` are in `summarizer/harness/run_extraction.py` and are now tracked. The
earlier search missed it because `grep` on this machine is `ugrep`, which honours ignore files
and so skipped `.scratch/` silently. The decision stands on its own — reasoning is pinned off
deployment-wide by measurement — and `OPEN-ITEMS.md` now records where the translation lives.

## ✅ Design docs for every remaining session kind, gathered into `docs/session-kinds/` (2026-08-13)

Documentation only — no code changed. The AI-assisted-development write-up promised a per-kind
series; this is the rest of it, in the same shape (what it is → what it is for → how a session
runs → what the summarizer extracts → authoring checklist) for the four remaining exercise
kinds, plus three bespoke-shaped documents for the session kinds that are not exercises.

New `docs/session-kinds/`, with `exercise-kind-ai-assisted-development.md` moved in as
`ai-assisted-development.md`:

- `ta-office-hours.md` — the swapped roles; the multi-topic/multi-session structure; and the
  decoupling that matters most when authoring: `expected_answers` gate completion and are never
  scored, `objective_references` are the mastery scope. Also the blocking verb fit
  (`writes`/`debugs` refused at creation) and the per-topic `addressed`/`not_known`/`unresolved`
  completion roll-up.
- `pair-coding.md` — why the focus dial *inverts* between driver and navigator, the
  snapshot-on-send channel (`[CODE CHANGE]`/`[TERMINAL OUTPUT]`, Run tells the partner nothing),
  and the navigator's simultaneous-render problem that `planned_code` exists to solve.
- `broken-code.md` — the lock as the exercise; the form as a gate rather than a channel;
  `unlock_editor` as the sole unlock path (and why it is not gated on hidden tests); and the
  coach's rule against locating the bug by elimination.
- `predict-and-run.md` — the ordering as a server-owned structural guarantee, the four quiet
  ways to reveal an answer by narrowing, and per-snippet `before_script` as the one thing the
  coach knows that the student cannot read.
- `mentor-chat.md` — the brief as *memory* rather than a briefing document, the retrieval policy
  as a restraint, and the `flag_learning_signal` gate that keeps unflagged mentor chats out of
  the pipeline entirely.
- `mentor-popup.md` — the help policy's desirable-difficulty split, and assistance recorded
  rather than prevented: `assistance_context: mentor_popup` capping at `partial` plus the
  conservatism it imposes on the *parent* session's extraction.
- `test-out.md` — why the assessor is flat (a repetition is not a demonstration; a mid-session
  verdict makes students restart and discard their own evidence), the rubric assembled from what
  currently blocks mastery, and the high-confidence-only gate enforced twice.

`README.md` indexes the series and documents the machinery they share once instead of eight
times: the completion precedence chain and the per-kind warm-up floors.

Then reorganised the rest of `docs/` around the same idea — audience, not chronology. Four
groups, each with a `docs/README.md` entry saying who it is for:
`authoring/` (objectives, exercises, materials, module review), `session-kinds/`,
`learning-profile/` (the manager-facing account and the technical reference), and
`operations/` (Canvas LTI runbook, data retention). `learning_profile_technical_details.md`
was renamed to kebab-case to match every other file; nothing else was renamed, so paths stay
greppable. Every relative link was rewritten and checked, along with the six source/test
comments that name a doc path. (`operations/canvas-lti-setup.md` still points at a
`.scratch/canvas_integration/requirements.md` that no longer exists — dead before this move,
left alone.)

Also wrote the **student-facing** Predict & Run help page
(`frontend/src/help/content/predict-run.md`), which was still the placeholder skeleton — the
one exercise kind with no long-form help topic. Follows the skeleton's own outline and starts
at its first `##`, so `kindPage()` composes it onto the Intro tab without restating it.

Two claims were corrected against the code while writing: the buggy-starter hidden-test check
exists only on the mentor's `create_exercise` path, not the manager form (the checklist now says
to run the form's diagnostics), and the popup mentor does **not** receive the selected mentor
personality, contrary to the student-facing help page.

## ✅ AI-assisted-development sessions produce learning evidence at all, built on a probe record (2026-08-12)

Audit of evidence extraction across every exercise kind. `predict_run` was fully wired —
dedicated prompt section, `prediction_items` in the context, deterministic completion, popup
pre-pass, floor of 1. `ai_assisted_dev` **never ran**: the kind allow-list in
`maybe_run_pipeline` omits it, so every session returned at "unsupported kind" before doing
anything. Its whole extraction half already existed and was unit-tested by calling
`run_pipeline` directly, which is how the gap survived — scenario framing, deterministic
completion off `[CHECKS p/t]`, the objective-less completion event, and a
`_has_kind_completion_definition` branch downstream waiting for events nothing ever wrote.

**The evidence was not being recorded either.** In this kind the student never reads the
tool's source, so their evidence is not code that solves anything — it is the bash they wrote
to find out how the tool behaves, and the sequence of those experiments is the exercise. A
probe run left almost no trace: the script overwrote one `sessions.code_snapshot_content`
column (only the last one survived) and the output was broadcast to the browser and dropped.
New `probe_runs` table, one row per Run. `NULL` script/output means byte-identical to the
previous run — sound because every run is a throwaway container seeded from the same
manager-authored files — but a re-run whose *output* changed still stores it, the only trace a
nondeterminism finding leaves. Deliberately a side table: `hidden` does not keep a message out
of the model's context, so probes stored as messages would feed the student's experiments back
to the persona.

**`[CHECKS p/t]` was reaching the persona**, for that same reason — telling it a hidden suite
exists, how many checks it holds, and how many still fail, to the one persona built never to
learn the spec. Filtered by marker, not by the flag: four of the five `hidden` writers (both
halves of a tool round-trip, the greeting seed, the mentor share marker) must keep being
replayed.

Extraction context now carries `probe_runs`, the invocation contract, the decision points and
the persona's `decision_log`, and drops the tool's source from the transcript (it was reaching
the extractor by accident, as the largest block in it). New `kind_ai_assisted_dev` prompt
section: score `writes / implements` against the probe scripts and nothing else, judge whether
an experiment isolates what it claims to test and follows from the last result, read the
sequence as refinement, and treat a wrong tool as evidence about the student's *specification*.

Design write-up in `docs/exercise-kind-ai-assisted-development.md`; the other kinds are to
follow in a later session.

## ✅ Course packages carry predict-run and AI-dev authoring data; course runs are deletable in-app (2026-08-12)

Two gaps found while testing the import/export loop.

**Kind-specific exercise data was never exported.** The exporter's exercise record is a hand-written
field list, and it omitted every column whose kind arrived after it: `prediction_items_json`,
`invocation_contract`, `decision_points_json`, `hidden_checks_json`, `submission_limit`,
`reference_solution`. A `predict_run` imported with no snippets (nothing to run) and an
`ai_assisted_dev` with no checks (`all_checks_passed` needs a non-zero total, so it could never be
completed) — both looking like real exercises in every list.

They travel **inline in `course.json`**, matching how the DB stores them, so the round trip is exact
and there is no new path scheme to dangle; only `reference_solution` becomes a file, like
`starter_code` and `hidden_tests`. Item/point/check **uids are preserved verbatim** — transcript
breadcrumbs and the check-reveal mechanism address them by uid, so a re-minted one breaks grading in
an imported course only once a student is mid-session. No `FORMAT_VERSION` bump: absent keys mean
empty, the treatment `platform`/`tool_checks` already get.

The validator now enforces each kind's authoring floor, mirroring `exercise/routes.py`. This means a
package exported *before* this change **fails to import** rather than quietly producing those empty
shells — the fix is to re-export from the source deployment, and silent import is how the gap went
unnoticed. `submission_limit` falls back to the schema default when the key is absent, because 0 is
a meaningful authored value there (unlimited) and an `or`-coercion would grant it.

**`DELETE /courses/{slug}` existed but nothing called it, and it failed on any run worth deleting.**
No frontend caller — not in `CourseConfigView`, not in `CoursePackagesView`. And three tables FK to
what the delete removes with no `ON DELETE` clause, each of which turned the call into
`FOREIGN KEY constraint failed` once students had used the run: `hidden_test_runs` → `exercises`,
`student_learning_notes` → `course_runs`, `student_objective_optouts` → `course_objectives`.
Sessions and messages were left orphaned (`sessions.exercise_id` has no FK at all) and the on-disk
data files were never removed. Net effect: deleting the database was the only way to reset, which is
what surfaced this during import testing.

`retention.py`'s conversation purge already had the settling order right, so it was extracted as
`purge_conversations(conn, conv_ids)` and is now shared — the *selection* differs between the two
callers (age vs membership), the order does not, and getting it wrong shows up as an FK failure
rather than a stale row.

**Designed for the multi-run roadmap.** Every step is scoped to the one run, and three classes of
row are deliberately left alone: `course_templates` (the sharing point between runs — two runs of one
course is the normal case), `runner_images` (deployment-wide, expensive to rebuild, reusable by any
run), and `llm_usage` / `calibration_labels` (billing and offline analysis, not run-scoped). The
conversation sweep is **reachability-based** — the run's exercises' sessions plus their
`parent_conv_id` descendants — never a blanket sweep, since mentor-standalone and playground
sessions carry no exercise and belong to no run. Learning notes with a NULL `course_run_id` are
deployment-level and survive with only their pointers into the run cleared. Exercise collection uses
a new unfiltered `exercise_ids_for_run`, not `list_by_course_run`, which excludes test drafts and
user-scoped copies — rows the delete removes and whose dependants would otherwise be orphaned.

Data-file directories are removed in the route, **after** the transaction commits: file removal is
not transactional, so doing it first would destroy student data for a delete that then rolled back.

The UI is a `Delete course run` button beside Publish, showing the `delete-impact` counts and
requiring the run's slug typed before Confirm goes live (new optional `confirmPhrase` on the shared
`ConfirmDeleteModal`, off for every existing caller). A whole term of student work is the blast
radius, and once several runs are live the row on screen may not be the one the manager has in mind.

Not addressed: **import is still create-only.** Re-importing a modified package conflicts on the run
slug (`target_run_slug_exists`) and aborts before touching anything; a different target slug creates
a wholly independent duplicate rather than merging. Delete-and-reimport is now the supported loop. A
real update mode needs a policy for student sessions and evidence attached to an exercise whose
definition changed. Also unchanged: runner images are reused by slug and never updated on import, so
an edited Dockerfile upstream is silently ignored if the slug already exists locally.

## ✅ Fix: a failed course import was completely silent (2026-08-11)

Reported from a remote deployment: **Preview import** did nothing at all — no message in the page,
no line in the backend log — which leaves a manager with no thread to pull and no way to tell a
rejected request from one that was never sent.

Four paths through `CoursePackagesView` could fail with zero output, all for the same two reasons:
the handlers parsed the response body **before** checking `resp.ok`, and neither they nor the file
reader had a `try`/`catch`. So `await resp.json()` on a non-JSON error body threw, the unhandled
rejection went to the console at best, and the status-code branch below it was dead code for
exactly the responses that need it. A rejected `fetch` (CORS, TLS, dropped connection) and an
unreadable file did the same; the latter is the nastiest, since it leaves "Selected package: …"
on screen next to a Preview button whose handler returns immediately on the empty base64.

A package is posted as **base64 inside a JSON body** — the 3.5 MB `biol7200` ZIP becomes a ~4.7 MB
request — which makes "refused by a reverse proxy that answers in HTML" the single most likely
remote failure. nginx caps bodies at **1 MB** by default and rejects with a 413 the app never sees.
So 413 gets a message naming the cause and the setting (`client_max_body_size`); every other status
reports the code plus FastAPI's `detail` when the body has one.

Not addressed: the endpoint still takes base64 JSON rather than a multipart upload, which is what
inflates the request by a third in the first place. Worth revisiting if packages keep growing.

## ✅ Fix: test drafts leaked into course exports, making the package un-importable (2026-08-11)

Selecting an exported course ZIP left **Execute import** greyed out. The preview was returning
`valid: false` on two duplicate exercise slugs (`find-homologs`, `shared-genes`) — reported, but
at the bottom of the results panel under empty Creates/Conflicts/Skips headings, so it read as
"nothing happened".

Both duplicates were **test-draft rows** (`is_test_draft = 1`): the scratch copy MIRA persists so a
manager can test-drive an exercise from the authoring form. A draft carries its source's slug on
purpose. `list_by_course_run` was the one lister that did not filter them out — every sibling
(`list_by_kind`, `list_by_module`, and two call sites that re-filtered by hand) does — so the
exporter wrote each draft into the manifest as a second exercise with an existing slug. Since the
exporter also names files by slug, the ZIP additionally contained two colliding entries
(`exercises/find-homologs.before.sh`, one `shared-genes` data file): even had validation passed,
one exercise of each pair would have imported against the other's setup script.

So test-driving an exercise silently made the whole course un-exportable, and nothing said so until
someone tried to import it somewhere else.

Three layers, because the first alone would leave the underlying data free to collide again:

- **`list_by_course_run` excludes test drafts**, matching every other lister. This is the actual
  export fix.
- **A partial unique index on `(course_run_id, slug)`** — real exercises only, so test drafts and
  user-scoped custom exercises still reuse a slug legitimately. It is created in
  `sqlite.py::_create_exercise_slug_index`, *not* `schema.sql`: that file runs on every connect, so
  a deployment that already holds duplicates has to keep opening. On such a database the index is
  skipped with a warning naming the collisions — startup never rewrites a manager's slugs.
- **A 409 on create/update** (`slug_exists_for_run`), mirroring the existing duplicate-title check.
  The slug field is hand-editable and auto-follows the title only until touched, so a unique title
  never implied a unique slug. The manager UI already renders a rejected save's `detail` beside the
  Save button; a test pins that the slug message gets there.

Re-exported `biol7200-2026` from `mira.sqlite.bak` to confirm end to end: 31 exercises (was 33), no
colliding ZIP entries, zero validation errors, and a preview against the blank test DB that now
enables the button (153 creates, 0 conflicts). No data patch was needed — the drafts are valid rows
and simply stop being exported.

## ✅ preferred_name is clamped on every write, not just at provisioning (2026-08-11)

`preferred_name` is interpolated near the top of the mentor system prompt
(`mentor_student_name_block` → `{student_name_block}`, line 7 of
`mentor_standalone_persona.md`). `sanitize_preferred_name` already existed to make that safe —
strips Unicode category `C`, collapses whitespace, caps at 60 — but it was only called from the
three *create* paths. All three **update** paths (`PATCH /auth/me`, `PATCH /manager/users/{id}`,
the `set_student_name` mentor tool) called `update_preferred_name` with a bare `.strip()`, and the
field had no `max_length` on either request model. So a student could set a name containing
newlines and have it render as prompt structure, persistently, in every future session — reachable
self-service, without having to talk the mentor into anything.

The fix is a chokepoint, not three patches: **`update_preferred_name` sanitizes what it is given**.
It is the only write path for the column, so no future caller can miss it, and it is idempotent, so
the create callers that already sanitize stay correct.

Two pieces do not follow from that:

- **The request models cap at `MAX_PREFERRED_NAME` (422)** rather than letting the repository
  truncate silently — a name that comes back shortened with no explanation is worse than a refusal.
  The constant lost its underscore so the routes can share the one number, and both name inputs
  moved from `maxLength={64}` to 60; the 61–64 gap would otherwise have surfaced to a student as a
  bare "Failed to save".
- **`_set_student_name` sanitizes explicitly**, before both the repository call and
  `set_preferred_name`. That callback updates the *live session's* cached name, which feeds the
  prompt block on the very next turn — cleaning only on the way to SQLite would have left the
  injection working until the student reconnected.

Not a SQL or XSS issue in either direction: every query is parameterized (the two f-string sites
interpolate a literal table name against an allowlist, and a generated `?,?,?`), and names render
as JSX text or through DOMPurify. Nothing authorizes on the field either, so a name of
"administrator" is cosmetic. Scope was the name field; two adjacent findings from the same review
are **not** addressed here — `credentialsCsv` has no formula-injection guard (manager-to-manager,
low severity), and the pipeline-worker prompts have no "transcript is data, not instructions"
framing, which is prompt work rather than a code change.

## ✅ Fix: AI-assisted dev sessions could never be started (2026-08-11)

`POST /conversations` 422'd for `kind: "ai_assisted_dev"`, so the exercise was unstartable for
every user since the kind shipped. The accepted-kind list is written twice in
`conversations/routes.py` — once as the request model's `kind` Literal, once as `_KIND_MAP` — and
`a4da86d` added the kind to the map (and to the persona registry's `aidev` prefix routing) but not
to the Literal. Pydantic rejected the body before the handler ran, so every correctly-wired piece
downstream was unreachable.

The one-line fix is the Literal member. The reason it's worth an entry is the drift: two hand-kept
copies of one set, with a failure mode invisible until someone opens the view in a browser — no
test, no type error, no startup check. `tests/test_conversation_create.py` now pins them together
(set equality between the Literal's args and `_KIND_MAP`) and walks *every* kind through the route,
asserting the mapped `conv_id` prefix and that the id routes back to a persona kind.

Deliberately not generated from `_KIND_MAP` at runtime (`Literal[tuple(...)]` works): it's opaque
to type checkers and editors, and puts an unreadable schema in the OpenAPI docs. An explicit list
guarded by a test is worth more than the deduplication.

Scope note: this restores the *create* call. The rest of an `ai_assisted_dev` session end-to-end
has never been exercised against a live DB, because the 422 blocked reaching it.

## ✅ Exercise kinds introduce themselves on a student's first session (2026-08-11)

The `?` in an exercise's top bar now opens a **tabbed intro window** for that exercise *kind*, and
opens it unprompted the first time a student ever runs one. The help section was never going to
carry this load: nobody's first move in unfamiliar software is the help menu, and a student who
doesn't know what Broken Code is *for* has no reason to go looking.

**Four tabs**, per kind: Intro (what it is, the flow, how it ends), Why it helps, How to do well,
Getting around. The last two are what earn the window rather than a page. "Getting around" maps the
panels and controls — where code runs versus where it's checked, what Start Again does, what a
submission budget is — and it is the tab a student reopens *while working*. "How to do well" ends
with what the AI will and won't do, which heads off the first-session failure mode of concluding the
model is broken when it is declining to hand over an answer on purpose.

**The two surfaces can't drift.** Each kind's help page is now composed in `help/registry.ts` from
that kind's Intro tab file plus its long-form Markdown; the long-form files were trimmed to start at
their first `##` section, and their opening paragraphs *moved into* the Intro tabs (ai-assisted
dev's second paragraph was already a "why it helps" argument, so it moved there instead). One copy
of the introduction, two places it appears. Tests assert the composition, single `# ` heading and
ordering, so a future edit can't quietly reintroduce a second copy.

**Predict & Run had nothing at all** — no help topic and no `?` button, four topics for five kinds.
It now has both. Tab bodies are placeholders for Alan's writing pass; predict-run's long-form page
is a skeleton of headings, deliberately not invented prose.

**First-session state is server-side** (`user_ui_state`, key `kind-intro:<kind>`, via
`GET`/`PUT /me/ui-state`), not localStorage: a per-browser flag re-nags on a lab machine or a second
device and nothing could reset it centrally. Generic key/value, so the next onboarding flag costs no
migration. The flag is written when the window **opens**, not when it's dismissed — a reload
mid-read would otherwise re-nag — and a failed lookup stays shut rather than showing an intro it
can't record. Auto-show is held back for a manager test-driving a draft (`isTest`), during
impersonation (the flag would land on the impersonated student), during the tour, and while a view's
own reset modal is up.

`HelpButton` survives unchanged for the pages that aren't exercise sessions (Settings, My Skills,
Mentor Chat, the exercise library). On a phone the four tabs become stacked sections — a tab bar
that wide has nowhere to go at 700px.

## ✅ Student usage is limited in dollars, at prices a manager can change (2026-08-11)

Replaces the two daily token caps with one dollar spend limit, priced from a rate card the manager
edits in the app.

**Why the old caps couldn't work.** `daily_input_token_cap` and `daily_output_token_cap` were
derived from a dollar figure, but a student can only ever exhaust one of them at a time: an
output-heavy exercise burns the output budget with the input budget barely touched, so they were
cut off well below the amount anyone actually cared about. And the per-MTok rates behind the
arithmetic were a table in `llm/pricing.py` matched by model-name substring — when gpt-5.6-terra
was discounted 20%, every limit in the deployment quietly drifted from real cost with no in-app
way to correct it.

**Pricing** is now eight manager-set figures (input / cache write / cache read / output, standard
and batch), USD per 1M tokens, in System Configuration → "Token Pricing & Spend Limit", laid out as
a table with a row per billing mode. One set governs *every* model — a per-model table is exactly
the thing that goes stale — and it drives the spend limit, the manager spend breakdown, the trend
chart and the per-user summary alike. "Effective input tokens" in the manager reporting is now
*derived* from the price ratios rather than the separate `cap_cache_*_weight` keys, which could
drift from what the tokens cost; those keys and the two cap keys are inert and hidden.

**The limit** (`student_spend_limit_usd`, `student_spend_limit_period`, 0 = unlimited) is enforced
per day or per week, a week starting Monday 00:00. `usage/spend_limit.py` `compute_period_spend` is
the single answer to "how much has this student spent this period" — `LLMService` and the student's
new `GET /me/usage` both call it, so the bar cannot disagree with the block. Students see a
"<Daily|Weekly> usage limit used" panel on Home: percentage rounded half up, uncapped (a turn that
starts under the limit can finish over it), with the bar itself clamped to 100%.

**Timezone.** Alan asked what it would cost to roll over at the student's midnight rather than
UTC. The answer was: cheap, if `llm_usage.date` becomes a *local* date instead of a UTC one — a row
is the finest grain that table has, so a non-UTC midnight cuts through one and no query can split
it. So the date is now decided at record time in the usage timezone (`usage_timezone`, defaulting
to the published course run's own zone, then UTC). Rows written before this carry UTC dates, so a
single period spanning the change is off by a few hours at one boundary; it self-heals.

**Batch tokens are billed at all now** — the session-summary pipeline's were invisible. `llm_usage`
gained a `batch` column, and it had to join the primary key (a batched call and a live one sharing
user/date/model/label would otherwise merge into one row and be priced at a single rate), so this
is the first migration here that rebuilds a table rather than adding a column. Results land hours
later in a different process, so `submit_batch` records who to bill in
`llm_batch_jobs.item_meta_json` and the poller bills *after* the write-back succeeds — earlier, and
a retried job would charge the same tokens twice; a failure there is logged, not retried, because
the results are already applied.

`DailyCapExceededError` → `SpendLimitExceededError` and the WS `rate_limited` reason
`daily_cap` → `spend_limit`; the six live-session views now share one notice
(`lib/limitMessages.ts`) that points at Home instead of promising a reset "at midnight UTC" that a
weekly limit never had.

Verified against a scratch deployment as well as the suites (2947 backend, 1807 frontend): the
manager form saves and rejects bad rates/periods/timezones with the server's own message, a $10
weekly limit with 2.5M live + 1M batched input reads $6.50 (batch at half rate) identically in the
student widget and the manager breakdown. The `llm_usage` rebuild also ran cleanly on the real
`mira.sqlite` — 27 rows preserved, all marked live.

## ✅ Deleting a criterion is confirmed before it happens (2026-08-10)

Closes the criteria-editing series. The three entries below made criterion deletion *correct*;
this makes it *asked about*. Removing a row in the objective edit form silently became an
irreversible deletion on save — students' evidence gone, an exercise possibly left targeting
nothing — and the only word about it came after the fact, in a notice.

Saving now diffs the submitted criteria against the ones the form loaded (new `loadedCriteria`
state — the form alone cannot tell a deletion from a rewording once a row is gone), and any
deletion routes through the existing `ConfirmDeleteModal` first.

New `GET /{run}/objectives/{id}/criteria-delete-impact?criterion_uids=…` supplies the numbers:
students whose evidence will be deleted, exercises whose targeting will be updated, and exercises
that will be left targeting nothing (named). It shares `_exercises_affected_by_criterion_removal`
with the real sweep, so the confirmation is computed by the code that will act on it rather than a
second estimate that could drift. Uids not belonging to the objective are ignored rather than
rejected — the form diffs its own rows, so a stale one is a no-op, not worth blocking the dialog on.

The dialog opens *before* the counts arrive (`childCounts={null}` renders "Checking impact…"), so a
slow or failed preview delays the numbers and not the question.

**Backing out is a real undo** (added straight after, when Alan asked how a manager who balks at the
cost would revert). The first cut left the removal staged, which was a dead end: `removeRow` drops
the row *and its `criterion_uid`*, and re-typing the label mints a *new* criterion while the
original is still deleted on save — so the escape hatch didn't escape anything short of abandoning
the whole edit. Backing out now splices the removed rows back in, uid and all, via
`lib/restoreCriteria.ts`: each goes after its last surviving loaded sibling, so edits to other rows,
a reorder, and rows added during the same edit all survive the undo. `ConfirmDeleteModal` grew an
optional `backLabel` — "Back" understates a button that undoes staged work — and this caller says
"Keep criterion".

## ✅ A deleted criterion takes its evidence and its roll-up with it (2026-08-10)

Last piece of the criteria-editing work. `delete_criterion` raised `IntegrityError` —
`learning_evidence_events.criterion_id` is a plain FK with no `ON DELETE` and foreign keys are
enforced — and with per-statement commits and no transaction, the delete loop destroyed criteria
one at a time until it reached an evidenced one, then 500'd having recreated nothing.

**Considered and rejected: retiring the criterion** (a `retired_at` column, filtered out at read
time). It buys reversibility and preserved history, but every one of the ~30 `list_criteria_for_objective`
call sites plus coverage, the summarizer, the picker, analytics and package export would have to
learn to filter, and the student's `student_criterion_states` row would survive — so they would
keep seeing a rubric line that can never reach mastered, which is the exact thing the deletion was
meant to remove. Alan's call: hard-delete, and delete the evidence with it.

That turns out to be right for a second reason. An open `misconception` forces its objective to
`misconception` and only an explicit resolution clears it, so one tagged to a deleted criterion
would pin the objective below mastery *permanently*. Purging is what prevents it. The purge is safe
against the mirror-image hazard too: a `misconception_resolved` event copies the `criterion_id` of
the misconception it resolves (`summarizer.py` `_persist_misconceptions`), so both halves of a pair
are always tagged alike and deleting by criterion can never strand a resolution and silently
re-open its target. There is a test pinning that invariant.

Ordering matters and cost a red test to find: **both** state tables carry a
`latest_evidence_event_id` FK, so their rows must be deleted (or nulled) before the events they
point at. Leaning on the criterion's `ON DELETE CASCADE` is not enough — it fires on the last
statement, by which time the event delete has already been rejected.

Purging alone would have left a worse bug than it fixed. `student_objective_states` is a cache only
the evidence pipeline refreshes, and no future session ever produces evidence for a deleted
criterion — so the row would report a status derived from it forever. New
`LearningStateService.resettle_objective` recomputes one objective for one student and **deletes**
the row when no evidence survives (the normal path only upserts, because evidence only accumulates).
`_reconcile_criteria` captures the affected user ids *before* the purge, since afterwards there is
no way to find them.

The route reports `resettled_students` alongside `pruned_exercises`, and the notice
(`views/objectiveSaveNotice.ts`, extracted from the view and unit-tested) tells the manager their
evidence was deleted — it is destructive and was otherwise invisible.

Gotcha for future work: a test here used `asyncio.run` to drive the repos, which closes the loop the
test app's aiosqlite connections are bound to and broke 31 later tests in other files. Use
`asyncio.get_event_loop().run_until_complete` (the `_run` helper in `test_course_routes.py`).

## ✅ Deleting a criterion prunes it out of the exercises targeting it (2026-08-10)

Follow-on to the uid-churn fix below, which left one hole open: a *genuine* criterion deletion
still left its uid behind in every exercise that named it. Three storage sites carry criterion
uids — `objective_criteria_uids_json`, `completion_criterion_uids_json`, and each TA topic's own
scope inside `ta_topics_json` — and nothing downstream can distinguish a dead uid from a criterion
the manager deliberately left out. The picker counted it, coverage counted it, the summarizer
filtered the rubric to nothing.

The objective PUT now sweeps the run's exercises through `course/criterion_pruning.py` (pure,
JSON-in/JSON-out, so it stays clear of the exercise route models and tests without a DB).

The case that needed a decision: a subset the prune *empties*. An empty subset is the storage
convention for "targets every criterion of this objective", so leaving it would silently widen the
exercise onto criteria it was never built to elicit — the summarizer would start scoring them.
**Alan chose to unlink the objective from the exercise instead.** The exercise really does assess
nothing on it any more, coverage drops it to `needs_attention`, and the publish gate surfaces it.
Loud and honest beats silent and wrong.

TA office hours prune per topic and the exercise-level aggregate is re-derived from the pruned
topics rather than patched independently (the topics are the source of truth). A topic reference
that empties is dropped rather than collapsed to "whole objective"; the topic's question survives.
Note the consequence: such an exercise now fails `_ta_topics_to_storage` validation ("must target
at least one objective") on the manager's next save of it, which is the intended nudge to retarget.

The sweep is scoped to the course run, and the route returns `pruned_exercises` so the objectives
view can name any exercise left targeting nothing (`prunedExercisesNotice`, rendered as a
dismissible `alert--warning`).

(The evidence-FK hole this entry left open is closed by the entry above.)

## ✅ Editing a criterion no longer re-mints its siblings' uids (2026-08-10)

`_reconcile_criteria` matched an objective's criteria **by label**. Unless the set of labels was
byte-identical, it deleted every criterion of the objective and recreated all of them with fresh
`crit_<uuid4>` uids. So editing one criterion's wording — or adding one, or removing one — churned
the uid of every *other* criterion on that objective.

That uid is the rubric's identity everywhere else, so the blast radius was wide. The visible half:
exercises store targeting as `{slug: [criterion_uid]}`, so the picker counted the stored uids while
no checkbox matched a live one ("3 criteria (2 selected)", nothing ticked). The invisible half,
verified against the real schema: `student_criterion_states` cascade-wipes every student's mastery
for the objective including untouched criteria; dangling `completion_criterion_uids_json` resolves
to nothing so `completion_summary` silently falls through to a *different* completion rule; the
summarizer filters the objective's criteria to `[]` and hands the extractor a rubric-less objective,
so new sessions score nothing for it; coverage flips the objective to `partly_covered`; module-review
suppressions re-fire because the fingerprint hashes the uid; and `objective_material_summaries` /
`student_learning_notes` null their `criterion_id`, losing the per-criterion material grounding.

Worst of all, it was a live 500 waiting to happen. `learning_evidence_events.criterion_id` is a
plain FK with no `ON DELETE`, foreign keys are on, and the delete loop commits per statement with no
transaction — so once a student has generated evidence, the loop destroys criteria one at a time
until it hits the referenced one, then aborts having recreated nothing. Reproduced: three criteria
in, one left, PUT 500.

Criteria now reconcile **by uid**. A matched row is updated in place; a payload item with no uid (or
one naming a criterion of another objective) is created; only a criterion the payload no longer
mentions is deleted; `reorder_criteria` puts the result in payload order. A uid-less payload still
falls back to label matching, so an older client edits in place rather than churning. The objective
edit form already fetched full criterion rows — it now stops dropping the uid on the way back.

(Both caveats this entry left open — the evidence FK and the unswept exercise uids — are closed by
the two entries above.)

## ✅ The AI may extend its interface, and cannot be probed mid-rewrite (2026-08-10)

Three findings from the first real `ai_assisted_dev` test session
(`aidev-pa4f4wgPSALQB_ySwGKmuA`, "Find homologs").

**The contract was a ceiling, not a floor.** Asked to add an optional positional argument for
diagnostic output, the persona refused: *"the command interface is fixed to its four required
positional arguments."* The prompt said so — *"Adding an option the contract does not list … breaks
the student's session"* — which also made the `[INTERFACE CHANGED]` breadcrumb a notice that could
never fire for the reason it exists. What the contract must actually guarantee is that the
manager's checks keep running, so it is now stated as a floor: never rename, reorder, remove or
make-optional anything listed, but additions the *student asks for* are fine as long as the listed
invocation still works with them omitted. `--help` documents what the tool accepts rather than what
the contract lists, so an addition is visible in the interface panel.

**A question is not an instruction.** The persona set `pinned_by_student: true` on decision points
the student had merely *asked about* ("how are you currently checking for matches?"), reasoning in
its scratchpad that the answer had settled them. That drives the open-points counter the student is
shown, so it can reach zero while the behaviour it names is still wrong — which is exactly what
happened. Spelled out in the prompt: answering pins nothing, and `pinned_by_student` records what
the student settled, not what the persona settled well.

**Probing mid-turn tested the previous build.** `response_message` streams out of the JSON prefix
while the `code` field is still being generated, and `ChatDone` is held back until the reply is
parsed and the new tool stored — so a finished-looking bubble sits on screen for seconds during
which `_aidev_solution_code` is still the old build. Run stayed enabled throughout, and Submit
would spend budget checking code the student had already asked to be replaced. Both now gate on a
`turnInFlight` flag: set where the message frame is sent, released on `chat_done`, on a
non-streamed `chat_message`, on a system notice and on a throttle notice, with a 180s backstop — a
gate that opens early beats one that wedges shut. `useRunGate`'s mechanism is generalised as
`useInFlightGate(backstopMs)`; `useRunGate` is now a thin wrapper over it and its six callers are
untouched.

Not changed: the ~1–2s between `chat_done` and `[INTERFACE CHANGED]` is `_capture_aidev_help`
running a container to re-read `--help`. The code is already live by then; only the panel lags.

## ✅ Running code is metered as a run, not as a message (2026-08-10)

Clicking Run twice quickly answered with **"Please wait a moment before sending another message."**
in the chat panel — of a frame that is never sent to the persona. `ws/routes.py` gated
`chat_message` and `run_code` through one per-user timer (3s), so a run spent the conversation's
allowance, a message delayed the next run, and the notice described the wrong thing. Not specific to
`ai_assisted_dev`: every view with a Run button shares the gate. That kind just shows it worst,
because probing the tool is meant to be the unlimited half of the loop.

**Server — separate budgets.** `rate_limiter` keys on `(user_id, bucket)` instead of `user_id`, and
runs carry their own interval (`ws_min_run_interval`, default **1.0s** against chat's 3.0s) and their
own `reason: "too_fast_run"`. The floor stays because the runner's semaphore bounds *concurrent*
containers, not how often one client asks — without it a looping tab can starve other students'
runs. Deleting the limit was considered and rejected for that reason.

**Client — `hooks/useRunGate.ts`.** Run is disabled from the moment the frame is sent until the run
reports back, so a double-click cannot put a second frame on the wire at all. That is the honest
reading of the gesture: an impatient student wants *one* run, not a queued second one against a
script they are still editing. The gate opens on terminal output, on a system notice (a failed setup
script, a busy runner), and on a throttle notice; a 180s backstop covers a completion signal that
never arrives, set well above any `run_timeout_s` so it cannot fire against a legitimate long run.

Wired into all six run views (`AiAssistedDev`, `PairCoding`, `BrokenCode`, `PredictRun`, `Assessor`,
`CodePlayground`). The playground displays neither system nor throttle notices, so it releases the
gate on them without rendering anything.

## ✅ A stored JSON reply shows only its response_message, whatever the kind (2026-08-10)

Rejoining an `ai_assisted_dev` session replayed the persona's whole payload into the chat panel —
`response_message`, `code`, `decision_log`, `scratchpad`, as raw JSON. The turn is *stored* whole on
purpose (the model must be replayed its own reply verbatim), so every human-facing surface has to
unwrap it, and each one spelled the rule out as a list of kinds: `if kind in ("student",
"pair_coder")`. `ai_assisted_dev` joined the JSON personas later and inherited none of them.

The kind list is now gone. `llm/json_stream.visible_reply_text` — the stored counterpart to the
streaming `ResponseMessageExtractor`, and deliberately kind-independent — says a payload carrying
`response_message` is a persona reply whatever produced it. A payload whose `response_message` is
present but not a string renders as empty rather than falling back to the raw content: the fallback
leaked the whole payload in exactly the case least likely to be noticed.

Three surfaces used the stale list, and the third was the serious one:

- **Chat replay** (`chat_service._display_content`) — the reported symptom.
- **Manager analytics transcript** (`analytics_service._display_content`) — same omission, manager-facing.
- **`GET /export/me`** (`export/builder.py`) — dumped every JSON message pretty-printed, so a
  student could export their own aidev session and read the `code` field: the tool source that is
  compiled to bytecode and deleted inside the sandbox specifically so they cannot. The export now
  selects the session `kind` and renders `ai_assisted_dev` assistant turns as the message the
  student actually saw. Other kinds keep the full JSON dump — there the payload's `code` is code the
  student watched being written, and the transcript is the only place the export records it.

Not changed, deliberately: the summarizer feeds raw `msg.content` to its LLM for *every* JSON
persona, which is long-standing and shared with the student/pair_coder baselines.

## ✅ A test draft mounts the data files of the exercise it clones (2026-08-10)

A test session of an `ai_assisted_dev` exercise died in setup —
`mv: cannot stat '*.fna'` — while the very same setup script, checks and files worked in the
authoring form. The asymmetry was the exercise id each path runs under. The authoring diagnostics
post the **saved** exercise's id, so they mount its uploaded files; "Test exercise" runs against the
**test-draft** row, which copies every authored field but holds `exercise_files` rows only for what
was staged on it directly (uploads made before a new exercise had an id). Cloning an existing
exercise therefore produced a draft with an empty working directory: the setup script failed, and
because a failed script stores an `unknown` listing, the student Files panel — which shows nothing
rather than a list it can't stand behind — was blank too. One cause, two symptoms.

`file_service.data_file_exercise_ids(exercise)` now states the rule in one place: a run draws data
files from the exercise itself, then from `test_draft_source_id`, own copies winning by name (the
draft's staged file is the edit under test). `resolved_data_files` applies it to
`build_run_kwargs` — so every session run, authoring diagnostic and listing probe inherits at once —
and `sandbox_files_service` applies it to the cached listing's **contents and fingerprint**, so a
file added to the saved exercise invalidates the draft's listing.

Resolved at run time rather than by copying bytes onto the draft: the 10 MB of genomes here would
be duplicated per draft, a file deleted from the exercise would linger in its clone, and the sync
would be one more step to forget.

`PairToolExecutor` mounted files by `exercise.id` outside `build_run_kwargs`, so it had the same
defect — a coach's private hidden-test run in a pair-coding test session saw no data files. Fixed
with the same helper.

## ✅ The form stash covers every authored field (2026-08-10)

The exercise-config stash exists so an idle logout, a reload, or a navigate-away to a test session
leaves unsaved authoring recoverable — but its snapshot only carried `taForm` / `pairForm` /
`metaForm` / `predictionItems`. Six fields live outside those and were silently dropped: the whole
`ai_assisted_dev` half (contract, submission limit, decision points, checks) and both candidate
solutions. A manager could write an exercise's hardest parts, idle out, and get back a form with
the easy half intact.

All six are now in `FormSnapshot`, written by the sync effect, and read back on **both** restore
paths — the mount-time initializers (auto-restore of the active form, which is the idle-logout
case) and `restoreStash()` (the banner path, which replaces a server copy `openEdit` has already
loaded). The two are separate code paths and had to be changed separately; a test now covers each.

**Stash version bumped to v4.** A snapshot is applied whole, so a v3 entry restored under v4 would
blank the new fields over the server copy the form just loaded. Bumping makes an older build's
stash ignored rather than misapplied, which is exactly what the version suffix is for.

Deliberately still out of the snapshot: loaded course data, the diagnostics' run output (a verdict
describes a form that is no longer on screen — `restoreStash` now clears those too), and which
topic/snippet is expanded.

`withSnippetUids` became the generic `withClientUids`, since decision points and checks carry the
same client-side uid as prediction snippets and need the same re-minting on restore.

## ✅ The example solution is stored with the exercise (2026-08-10)

The candidate a manager tests their checks against lived only in the open form. Reopening a saved
exercise to add or tweak one check meant pasting the whole worked solution back in from wherever
it had been kept outside MIRA — the one artefact the authoring loop depends on was the one thing
the exercise didn't keep.

**`exercises.reference_solution`**, one nullable TEXT column serving both fields, since no kind
uses both: the `ai_assisted_dev` **candidate tool** and the **candidate solution** the
`hidden_tests` run against. Added through the existing additive-column migration (renamed
`_add_missing_ai_assisted_dev_columns` → `_add_missing_exercise_authoring_columns`, as it is no
longer aidev-only).

**Same trust class as `hidden_checks_json`: stored, manager-only, and reaching neither the student
nor any persona.** That holds because every path out of the row is an explicit whitelist, not a
row dump — `StudentExerciseResponse.from_exercise` names its fields (the new one has no field on
that model at all, rather than a nulled-out one), the persona handlers read named columns, and the
data export selects explicit columns. A test asserts the solution's text appears nowhere in the
student-facing `active-list` response body.

On reopen the stored solution wins over `starter_code` as the hidden-tests seed — it is what the
tests were last proved against, where starter code is only a starting point. An update that
doesn't send the field leaves it alone, so renaming an exercise can't wipe it.

Rejected localStorage: it is per-browser and per-device, so a second machine or a co-manager still
means pasting the solution in by hand — the original problem, only narrower.

## ✅ ai_assisted_dev: a submission now reports what the brief still leaves open (2026-08-09)

Authoring `find-homologs` surfaced a structural limit of the kind. Alan's decision points are all
*processing* semantics in one pipeline — what counts as a match, strand, containment, contig,
duplicates — so their effects don't decompose: the output is a product of six choices, and an
upstream one (match definition finds nothing) makes every downstream check fail for a reason that
has nothing to do with the point it was written for. One check ⇄ one label ⇄ one decision point
cannot hold there, and no arrangement of checks fixes it.

**Split the two jobs checks were doing.** Completion stays deterministic — checks, in a sandbox,
measured. What checks cannot answer ("what have you still not told it") now comes from the
persona's own `decision_log`, which it already maintains and the debrief already reads.

- A **submission** reports `decisions_open` / `decisions_total` beside the check counts.
- A **reveal** can now be spent on an open point (`target: "decision"`), buying the manager's
  authored **hint** — a new optional field beside the point's text.
- A hint gestures at the area; the point's own text names the behaviour and stays private until
  the debrief. `AidevRevealedHint` deliberately carries no `text`, with a test that the point's
  wording never reaches the wire.

**Three deliberate constraints, each with a test.**
1. **Never the gate.** `pinned_by_student` is the persona's judgement about whether the student's
   words covered a point — fine as feedback, wrong as a pass/fail condition, and no nonce fixes
   that (it isn't tampering, it's that the quantity isn't measurable). Completion is still "every
   check passed".
2. **Withheld until a submission.** `None` before then. Shown live it is a counter to hill-climb —
   talk until it hits zero, never run the tool.
3. **A snapshot, not a live figure** (`_aidev_open_points`), for the same reason: pinning a point
   after submitting must not tick the counter down for free.

Bought hints survive a resubmission (a hint is not a verdict on one run); revealed *checks* are
still cleared, because their messages describe a run that no longer holds. A point with no hint is
counted but not sellable, so exercises authored before this keep working.

## ✅ ai_assisted_dev: the tool was never installed, and the diagnostic wouldn't say so (2026-08-09)

Alan's `find-homologs` checks all failed with "The setup script failed, so no tool was
installed", and neither the setup script nor the checks had anything wrong with them.

**The install wrote to two paths the sandbox forbids.** `build_solution_install_script` put the
compiled solution in `/work` and its shim in `/usr/local/bin`. The container runs as `nobody` with
`cap_drop=ALL`, so `/` is not writable (no `/work` to write into) and `/usr/local/bin` is
read-only. The setup script died on its first line. Reproduced against the real runner:
`/work/solution.py: No such file or directory` / `/usr/local/bin/find-homologs: Permission
denied`.

**Not just the diagnostic — the whole kind.** `ChatService` composes the same script for the
`--help` capture, the student's probe runs and submission checking. `ai_assisted_dev` had never
worked against a real container.

**`/tmp` is not an answer.** The two tmpfs mounts `nobody` can write are mounted `noexec`, so a
shim there is present, executable-looking, and refused at invocation. The runner now creates
`/sandbox/bin` (mode 0777) in the tar it already injects: on the container's writable layer, so it
executes, and outside `/sandbox/data`, so nothing installed there appears in the student's file
listing. `PATH`/`PYTHONPATH` are exported by the setup script and reach the probe through the
existing `export -p` → `/tmp/.mira_env` re-import.

**Why the tests missed it.** Every `ai_assisted_dev` test asserted on the *text* of the composed
script — `/work` and `/usr/local/bin` read perfectly in a string assertion. `tests/
test_ai_assisted_dev_sandbox_docker.py` runs the composed script in a real container and asks the
only questions that matter: is the tool invokable, is its source gone, does `import solution`
still work. Plus two runner tests for `/sandbox/bin` itself.

**The diagnostic had the answer and withheld it.** `run.sh` captures the setup script's stderr;
`POST /exercises/debug/aidev-checks` returned per-check verdicts and a bare `setup_failed` flag and
dropped it. It now returns `exit_code`/`stdout`/`stderr` like the hidden-tests diagnostic, result
markers stripped, and the panel shows them.

**Authoring UI, same pass.** Check code was a `<textarea>` — no auto-indent, no highlighting, a UI
font — in half a column. It now uses the same `CodeField` as the setup script and starter probe
script, the checks block sits outside the two columns at the form's full width, and every
`CodeField` is resizable on both axes by its native corner grip (which lifts the auto-growth cap
once sized by hand). `.form-col` lost `min-width: 0` so a widened field stacks the columns instead
of overflowing across its neighbour.

**Decision points too.** `.topics-field__row` had no layout rules at all, so its `<input>` fell
back to the browser's default `size` — about five words wide whatever room sat beside it. The row
is now a flex row with the input filling it, which also widens the check labels and the TA topic
rows, and decision points moved into the same full-width block as the checks.

**Still open, in Alan's exercise:** check `e7da78a0` exits 1 when `ec -eq 27 && vc -eq 0`, so it
*fails* on that combination and passes on everything else — verified live, a stub tool that writes
two empty files passes it.

## ✅ Deleting an exercise no longer trips its own foreign keys (2026-08-09)

The draft sweep added below killed the backend on Alan's next start:
`sqlite3.IntegrityError: FOREIGN KEY constraint failed`, inside the lifespan, so the application
never came up.

**Why.** Two tables reference `exercises` *without* `ON DELETE CASCADE` — `hidden_test_runs` and
`learning_evidence_events`. A manager test session that runs hidden tests writes `hidden_test_runs`
rows against the **draft's** id (no test-run gate on that path, unlike summarisation), so a
long-lived draft accumulates them. Alan's DB had draft 4 with five.

**Fixed in `ExerciseRepository.delete`, not in the callers.** A caller that forgets this does not
leave a stale row, it raises — so the one chokepoint every path already goes through is the only
safe place. Evidence is **detached** (`exercise_id = NULL`): it is scored against objectives and
criteria that outlive the exercise, and deleting an exercise must not rewrite a student's history —
the column is nullable for exactly this reason. Hidden-test runs are **deleted**: a code snapshot
judged against tests that no longer exist, which is why that column is NOT NULL.

**This was already broken.** `DELETE /exercises/{id}` has been 500ing on any exercise carrying a
hidden-test run — i.e. any exercise students have actually worked through. The sweep only turned a
failed button into a failed boot. Now covered by a test.

**And the sweep swallows its own failures.** It runs inside the lifespan; whatever one draft turns
out to be entangled with, it logs and moves on. No cleanup task is worth refusing to start over.

**Why the tests missed it.** `tests/test_draft_cleanup.py` built its connection by hand and never
issued `PRAGMA foreign_keys = ON`, which `SqliteRepository.connect` does — so SQLite enforced no
constraints in the one file whose whole subject was deleting referenced rows. The fixture now sets
it. Verified end to end afterwards: the fixed sweep against a copy of Alan's real database purged
all six drafts and the app reached "Application startup complete".

## ✅ ai_assisted_dev authoring: silent save failures, dead controls, and a check harness (2026-08-09)

Alan hit a save that failed with no visible reason while building the first real
`ai_assisted_dev` exercise, and asked what else in that form was lying. Quite a lot, as it turned
out — plus two live bugs neither of us had seen.

**The save failure.** The backend's 422 names the exact problem ("Check 1 never invokes
'seqstat'"); `doSave` threw the body away for `Save failed (422)`, rendered above the tab bar where
a long form scrolls it off screen. Now: the real reason beside *both* Save buttons, handling
FastAPI's list-shaped `detail` as well as MIRA's string one, plus a client-side pre-flight
mirroring `_validate_ai_assisted_dev` so the common cases never cost a round trip. The parsing that
`lib/testExercise.ts` had independently grown is now shared in `lib/errorDetail.ts`.

**Two live bugs.**

1. **The probe ran in the wrong language.** `AiAssistedDevView` hardcodes bash, but
   `_run_language` resolves a run from the exercise row — and the row defaulted to python (or
   inherited it from the module copy-down). Every probe died on a syntax error, in an editor
   highlighting it as bash. Pinned at save *and* in the session, so rows written before the pin are
   repaired without a migration.
2. **"Test exercise" opened the wrong view.** `launchTest` had no `ai_assisted_dev` branch, so it
   fell through to pair coding: the right persona, the wrong UI — no submit, no reveal, no
   interface panel.

**Completion is the checks, and only the checks** (Alan's call, after asking what the completion-
criteria tickboxes actually did). They *replaced* the deterministic verdict with an LLM-judged one,
in the summarizer and again on the card — so a tick did not raise the bar, it discarded the checks.
Bad everywhere, worse here: the student is never told which check failed, so there is no
dependable narrative to judge, and the debrief's coverage gap would then contradict the card. The
controls are gone, both readers ignore a stale selection, and the free-text task framing went with
them (it is never given to a persona that must not know the task).

That exposed a real gap: an exercise targeting **no objectives** wrote no evidence events at all,
and the assessed verdict is read off `source_json.exercise_outcome`, so its card read "none"
however many checks passed. The pipeline now writes one unlinked, mastery-neutral
`completion_signal` event when nothing else carried the outcome — which is what lets this kind sit
outside the course's objective structure deliberately, as Alan wants for weeks 1–2.

**Data files before the first save.** Uploads need an exercise id, so authoring a data-driven
exercise meant saving a stub, reopening it, and only then attaching the files its setup script and
checks were written against. The `is_test_draft` row already existed for "Test exercise"; the first
upload now mints one, and the save adopts its files (copied, not moved — the draft outlives the
save as that exercise's test-draft clone). Cancel discards it; opening a form and closing it
creates nothing. Two consequences of drafts holding bytes: deleting an exercise now clears its
clone's directory, and abandoned drafts are swept at startup after a week untouched — nothing
collected them before.

**A check harness** (`POST /exercises/debug/aidev-checks`). Checks were previously only testable by
playing the exercise to a submission, which reports "n of m failed" by design. The endpoint
composes the sandbox exactly as `on_aidev_submit` does — bytecode, source deleted, shim under the
contract's command name — and reports each check's verdict with its captured output. Fidelity is
the whole point; a nearly-identical environment would certify checks that fail in a session.

Also confirmed for Alan, no change needed: the persona sees **only what the student types** — no
`[CODE CHANGE]` rider, no `[TERMINAL OUTPUT]` prefix (stripped client- *and* server-side), and no
`{sandbox_files}` block, so it learns about a data file only when the student mentions one.

Not done: a Python library mode (the reason the language is pinned rather than removed), and
conjunctive completion ("checks pass **and** criterion X demonstrated"), which would be a new
feature rather than the tickbox behaviour that was removed.

## ✅ Runner images build through BuildKit, declare an architecture, and verify their tools (2026-08-08)

Follow-on from the platform-pin fix below, which turned out to be necessary but nowhere near
sufficient. Removing the pin let the manager's bioinformatics Dockerfile *build*, but the image it
produced was **broken**: `python3` reported `aarch64` while the BLAST/samtools binaries were amd64
ELF, so every tool died with `rosetta error: failed to open elf at /lib64/ld-linux-x86-64.so.2`.

**Why.** The classic builder honours `FROM --platform` only when it has to *pull*. `ubuntu:24.04`
was not cached, so the builder stages pulled amd64 and compiled amd64 binaries; `python:3.12-slim`
*was* cached as arm64, so the final stage took that. Architecture therefore depended on what
happened to be in the local image store. Worse, the result passed every gate MIRA had — the smoke
test runs python3, bash and the declared *Python* packages, all of which are the arm64 half that
works — so the image would have been marked ready and failed in a student's session.

Measured on the real Dockerfile: classic builder 437 s → `linux/arm64`, `blastn` broken; BuildKit
313 s → `linux/amd64`, `blastn: 2.17.0+`, `samtools 1.23.1`. Faster *and* correct.

**Three changes, agreed with Alan before building.**

1. **Builds shell out to `docker build -`** with MIRA's context tar on stdin (`--progress=plain`,
   stderr folded into stdout — BuildKit writes all progress there). docker-py cannot reach BuildKit
   at all: it needs a session the SDK does not implement. The context still never touches the host
   filesystem. The old SDK path stays as a fallback for a deployment with no docker binary, and says
   so in the log. A bonus: cancelling a build can now *kill a process*, where before it could only
   stop consuming a stream.
2. **An explicit `platform` field** on the image (`linux/amd64` / `linux/arm64` / blank = infer).
   Resolution is declared → the Dockerfile's own `FROM --platform` → the default image's platform.
   When declared, the built image's architecture is checked against it and a mismatch fails the
   build — the one gate that would have caught this without a student finding it first.
3. **Tool checks**: whole commands (`blastn -version`) that must exit 0 in the staged image. Whole
   commands, not tool names, for two reasons Alan raised — version flags are not uniform (`blastn`
   takes `-version`), and a name could only prove the file exists, which was already true of the
   broken binary.

Both new fields travel in course packages. They are build inputs and the *importing* deployment is
the one that builds, so a lost platform would reproduce this exact bug on the next machine.

Rejected: a free-text "extra docker build flags" box. It is arbitrary CLI injection into a
root-level operation; `-t` would break MIRA's ownership of the tag (what stops a Dockerfile upload
becoming "run this registry image"), `--push`/`--output` are exfiltration paths, and
`--build-context`/`--secret` would undo the in-memory context isolation. MIRA also needs to *know*
the platform rather than have it pass through opaquely, since it checks the result against it.

Backend 2765 passed, frontend 1713 passed, `npm run build` clean.

## ✅ A Dockerfile's own `--platform` now wins over MIRA's pin (2026-08-08)

A manager's multi-stage Dockerfile (amd64-only bioinformatics toolchains — BLAST, seqtk, samtools —
staged into a slim final image on an arm Mac) failed inside MIRA at the first `COPY --from`:

```
invalid from flag value blast-builder: image with reference sha256:… was found
but does not provide the specified platform (linux/arm64)
```

The same file builds fine with `docker build`.

**Cause, reproduced in a five-line Dockerfile of the same shape.** `_build_platform()` inspects the
deployment's default image (`mira-runner:1`, arm64 here) and passes that platform to every build.
The Dockerfile declares its own per-stage `--platform=$TARGETPLATFORM` (default `linux/amd64`). The
two disagree, and the **classic** builder — all docker-py can drive, since BuildKit needs a session
the SDK does not implement — refuses `COPY --from=<stage>` when the build-wide platform does not
match the stage's. The CLI succeeds because it uses BuildKit, which handles per-stage platforms
properly. Measured all four corners through `api.build`: cross-platform multi-stage fails under
*either* pin (arm64 and amd64 both error); single-stage cross-platform works; native multi-stage
works; and cross-platform multi-stage with **no** platform argument succeeds, yielding a
`linux/amd64` image — what the Dockerfile asked for.

**Fix.** `dockerfile_declares_platform()` — any uncommented `FROM --platform=` — makes MIRA pass no
platform at all. The pin stays as the default for a Dockerfile that says nothing (it exists for the
opposite failure: an arm host with an amd64 `mira-runner:1` base erroring "no match for platform in
manifest"), but it is no longer an override. A manager who writes `--platform` has stated an
architecture intent, and MIRA's inference has no standing to contradict it.

The chosen platform is now written to the build log either way. The pin was silent, which is why the
failure was unreadable: the error named an architecture the manager's Dockerfile never mentions.

## ✅ A runner-image build can no longer strand its image in `building` (2026-08-08)

Image 97 (`biol7200`) sat at `status='building'` for hours with 75 bytes of log — exactly the one
header line — while the open tab polled `/build-log?since=75` once a second forever. Nothing was
building: the process that spawned it had died (a `--reload` restart mid-build), and a build lives
only in the process that spawned it. Cleared that row to `draft` by hand.

**Why it was permanent, not merely stale.** Three things lined up. `reconcile()` skipped anything
whose status was not `ready`/`missing`, so `building` survived every restart untouched. The
build-log endpoint derives `building` straight from that status, so the poll never terminated. And
`POST /build` 409s on `building`, so the manager could not start a replacement either — an image
bricked with no in-app way out. (The one accidental escape, an edit to the Dockerfile flipping the
row back to `draft`, is unreachable because the UI disables Save while building.)

**Fix.** `reconcile()` now fails any `building` row at startup, with a message saying the build was
interrupted; and `ImageBuildService.cancel()` + `POST /manager/runner-images/{id}/cancel` release a
row on demand, whether a live build is behind it or nothing is.

Cancel **settles the row itself** rather than asking the build to confirm. The worker only sees the
`threading.Event` between chunks, and a long `RUN` step emits nothing for minutes — waiting for
acknowledgement would leave the manager on the same stuck panel the cancel was meant to escape. The
consequence is that everything downstream must defer to it: every terminal write in `_run_build`
checks the flag first, and a build that finishes mid-cancel has its staging tag discarded rather
than promoted, so the build that outruns its own cancellation cannot hand back a live image the
manager had just declined.

Frontend gets a **Cancel build** button whenever the image reads `building` — including the orphan
case, which a manager meets on a plain page load. Polls now carry a generation counter bumped by
`stopPolling`, so a request in flight when the manager cancels (or opens another image) is dropped
on arrival instead of appending stale output and re-arming the loop it was told to leave.

Backend 2736 passed, frontend 1709 passed, `npm run build` clean.

