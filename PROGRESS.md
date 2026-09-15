# Progress

## ✅ Name the course run before a student has evidence; unbreak the Docker-absent suite (2026-09-15)

**The mentor knew no course-run slug for a new student.** `_resolve_course_run_slugs` read
`student_course_run_slugs`, which derives runs from learning *evidence* — empty for anyone not yet
summarized, i.e. every new student. With no `<course_context>` block the standalone mentor guessed,
which in the live deployment became `get_objectives_overview(course_run_slug="biol7200")` against a
run actually slugged `biol7200-2026-imported` → `course_run_not_found`.

The fallback already existed, in `learning/routes.py` for My Skills: evidence run, else a published
run, else the sole run. It now lives once, as
`LearningStateService.resolve_course_run_slugs`, and both callers use it — the view and the mentor
must not drift about which run a student is in. Publish state alone would not have fixed it: the
live run is unpublished *and* the only one. Several unpublished runs still resolves to nothing,
because there is no right answer and naming one at random is the behaviour being removed.

**`compute_sandbox_listing` could 500 an exercise save.** `parse_listing_output(result.stdout)` sat
*outside* the `except Exception` guard, so anything unexpected from the runner raised through
`refresh_exercise_listing` into `create_exercise` / `update_exercise` — against the documented
contract that a failing probe stores `status='unknown'` rather than breaking the save. Parsing moved
inside the guard.

**Nine tests failed rather than skipped without Docker.** Eight were the bug above, surfaced by
conftest's Docker-absent stub (a `MagicMock` stdout reaching `json.loads`) — so the test failure was
a real defect, not test noise. The ninth was the stub itself: it replaces
`DockerCodeRunner.__init__`/`start`/`stop` session-wide, and `test_docker_runner_unit.py` injects a
fake client and asserts on what those very methods did, so it was asserting against the stub. Added
a `real_docker_runner` marker (registered in `pyproject.toml`) that hands the real methods back for
the duration of a marked test; the module carries it via `pytestmark`.

Suite is green both ways: 3725 passed with Docker, 3667 passed + 60 skipped without it.


## ✅ Prompt caching actually caches on the Responses provider (2026-09-15)

Diagnosed from the live run: one mentor-standalone session (`mentor-standalone-pei4CPA7F6df5_UemG3e8A`,
50 calls over 6 hours) cost $1.03 — about half the deployment's entire spend to date. No runaway
context: the session's *unique* content is 19,105 tokens, and it was billed 651,417 prompt tokens, a
**34× amplification**. 62.5% of the bill was the byte-identical instructions+tools head (4,135 +
4,531 tokens) re-sent 50 times.

`/var/log/mira/` settled the cause. `cached_tokens` sat at a **constant 7,385** across 22 calls while
the prompt grew from 8,744 to 18,099 — only a fixed head ever matched, never the transcript. The four
exceptions are the proof of mechanism: the tool-loop follow-up calls, issued seconds later with a
byte-identical prefix plus an appended `function_call`/`function_call_output` pair, hit **99.5–99.7%**.

gpt-5.6 on Azure Standard caches at **breakpoints**, not by longest common prefix, and the default
`implicit` mode puts one on the *latest* message. MIRA's latest message is exactly the volatile one —
`with_session_context` prepends `<session_context>` to the final user turn and next turn replays that
message from storage without it. Every entry implicit mode wrote was unmatchable on arrival.

`providers/openai_responses.py` now places one **explicit** `prompt_cache_breakpoint` on the
second-to-last user message item when `cache=True`. Second-to-last, not last: the volatile turn is
always the last user *message* item (mid-tool-loop the only items after it are `function_call` /
`function_call_output`, which carry no content blocks and cannot hold a breakpoint anyway), so one
turn back is stable in both shapes. Same rule and the same reasoning as
`anthropic._messages_with_cache` anchoring on `messages[-2]` — that fix was never ported to the
OpenAI providers. `MIRA_OPENAI_CACHE_BREAKPOINTS=0` switches it off for a deployment pinned to a
pre-5.6 model, which rejects the parameter with a 400.

**Cache writes are now counted.** On gpt-5.6 and later, Azure Standard *bills* cache writes and
reports them as `prompt_tokens_details.cache_write_tokens`. `_openai_shared.build_usage` hardcoded
`cache_creation_input_tokens=0` behind a comment that was true pre-5.6, so every `cache_create=0` in
the logs was a hardcoded zero rather than a measurement, and a billable write was priced at the full
input rate. Both OpenAI providers now read the field; it is subtracted from the inclusive input total
like the cached half, keeping `LLMUsage`'s four fields disjoint.

Projected on the recorded traffic: that session $0.99 → $0.28 (−72%); all 168 conversational calls
in the log $1.43 → $0.57 (−60%).

Unrelated findings, left alone for now: the stored rate card is still $3/$15 (the live model is
$2/$12), and `_resolve_course_run_slugs` derives course-run slugs from learning *evidence*, so a
student with none gets no `<course_context>` block and the mentor guesses the slug — observed live as
`get_objectives_overview(course_run_slug="biol7200")` → `course_run_not_found`.


## ✅ Reporting reads each table's own question, not the stored objective status (2026-09-12)

Prompted by production: a TA office-hours student with three high-confidence `mastered` events and
one misconception, all in one session, showed under the per-exercise **No mastery** column. Every
learning table read `student_objective_states.current_status`, which folds two facts into one word —
an open misconception *replaces* the criterion roll-up, and same-session mastery-then-misconception
is stored as a `regression` — and "Mastered" needed every criterion of the objective, including ones
the exercise never targets. The agreed design is in `.scratch/reporting_redesign/design.md`.

**One definition, `manager/report_rules.py`** (pure): best status per criterion (a later
`not_observed` or the misconception written after the mastery events can no longer erase it;
assisted mastery counts as partial), demonstrated all/some/none, criterion progress without the
override, open misconceptions, and the **report-side regression** — unassisted mastery in one
session contradicted with *high* confidence in a later one, still standing. Deliberately report-side:
the stored state feeds My Skills and the mentor brief, which were out of scope and unchanged.

Per table:
- **Per exercise** reads the exercise's own evidence: Demonstrated all / some / none + overlapping
  Misconception surfaced, a criterion drill-down on the row, Used mentor help, hidden tests passed
  with none shown (moved here). Marked done / Assessed complete now call `aggregate_state` /
  `completion_summary`, fixing office hours (Marked done read only the parent row, so it was always
  0; the report used the pipeline's addressed-or-not_known rule and let a later topic overwrite an
  earlier one). Restarted counts same-topic repeats only; Not finished counts students; Not started
  counts only **students who use MIRA** (anyone with a session) — the class size is not a useful
  denominator where not everyone uses it. Turns are the student's own messages.
- **Objective reports**: Status by Student carries `progress` + `open_misconception_count` + a
  `statuses` list the page filter matches; the distribution's four progress columns sum to Students
  with misconceptions overlapping; Misconception Frequency folds into What students believe.
- **Needs attention**: flagged for struggling / open misconception / regression / 7 days inactive —
  partial alone never flags. Last active, criterion Progress, Not finished exercises; fixed priority
  order; students who never used MIRA are omitted.
- **Overview** counts flagged students, never-assessed students *with sessions*, and exercises where
  most (>50%, ≥3) assessed students demonstrated none of the targeted criteria.
- **Authoring**: Bottlenecks is the per-exercise outcome keyed by criterion, ranked by none-rate;
  Coverage Gaps no longer treats a `not_observed` event as an observation.
- **Mastery grid** counts criterion progress with a visible students-with-evidence denominator and
  open misconceptions at both levels; **assisted share** counts students, not events; **trend**
  counts unassisted criterion masteries against MIRA users × criteria; **exercise history** labels
  sessions all/some/none with a misconception count.

Also fixed the no-Docker runner stub in `tests/conftest.py` (it lacked `latency_recorder`), which had
every `TestClient` test erroring at startup on this machine. Backend 3,637 passing; the 9 remaining
failures (docker runner unit, changelog reset, before_script, playground) fail identically on a clean
tree. Frontend 2,335 passing, `tsc -b` clean, eslint clean. Not verified against production data or
in a browser.

**Next:** check the wide per-exercise table at real widths; decide whether My Skills and the mentor
brief should adopt the same split.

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
