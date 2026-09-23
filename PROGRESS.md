# Progress

## ✅ Clearing a help policy 500'd, and 500s never reached mira.log (2026-09-23)

- **Cause of the 500:** the course page's `jsonBody` sends `''` as `null`, so clearing a help
  policy wrote NULL into `course_assignments.pre_due_help_policy` (NOT NULL). A null policy
  now means blank, so the default applies. An explicit null for `title`, `prompt_body`,
  `synopsis`, `slug` or `status` is a 422. Creating with a blank policy used to 422 on
  `null`, and now works. The form shows the backend's reason when a save is rejected.
- **Logging:** uvicorn reports unhandled request errors on `uvicorn.error`, which doesn't
  propagate to the root logger carrying `MIRA_LOG_FILE`. Tracebacks therefore appeared only
  in the systemd journal. `install_error_logging` (`server.py`) now logs them through
  `mira.server` with the method and path. Starlette re-raises afterwards, so the journal
  still gets them too.
- Also: the assignment edit modal is capped at 90vh and scrolls, with the actions pinned
  (`.modal--form`).

Backend 3829 passed; frontend 2368 passed, `tsc -b` clean.

## ✅ Mentor prompt-cache investigation, and the turn-1 miss (2026-09-23)

Investigated from `.scratch/current_run` logs and DB only (no model calls). Since the
breakpoint fix on 9/15, mentor prompt-side spend was $1.34. Misses were 34 of 122 calls,
and avoidable miss cost came to about $0.66. Steady state works: a reply within a few minutes
reads nearly the whole prompt and writes only the newest exchange.

| Cause | Calls | Avoidable | Owner |
|---|---|---|---|
| Student idle ≥ 4 min | 17 | $0.44 | provider eviction |
| Idle 1–4 min (the 9/21 pattern) | 9 | $0.12 | provider, as far as can be seen |
| Turn 1 after the greeting | 8 | $0.10 | **ours, fixed** |

- **Our requests are byte-stable after turn 1.** A harness ran real `ChatService` +
  `LLMService` + Responses translation with only the network faked. It showed identical
  instructions and tools, an identical prefix up to each cache marker, and replayed tool cycles
  equal to the live ones. The same build ran 9/18–9/22, so 9/19's hits and 9/21's misses came
  from identical code.
- **Fixed:** the opening guidance was a system-prompt section present only on the greeting, so
  turn 1 changed the instructions and re-wrote ~8.5k tokens in every conversation. It now rides
  in the greeting turn's `<session_context>` as `<opening_guidance>`
  (`mentor_standalone_opening.md`, `mentor_popup_opening.md`), for both mentors.
- **Found, not changed:** request tracing is enabled in the deployment but has never worked.
  `MIRA_LLM_TRACE_DIR=/home/acollins85/mira_traces` has been read since 9/2 (only the two
  August starts fell back to the relative default `/llm_traces`). Every start since then fails
  with `Permission denied` on the home directory itself, even at `stat`, so the service user
  cannot traverse `/home/acollins85`. The fix is a trace directory the service user owns,
  outside any home directory.
- **Deferred (Alan):** a paid test of extended cache retention (`prompt_cache_retention`) and a
  second cache marker, for the idle misses.

Backend 3826 passed.

## ✅ Assignment help that the mentor can actually reach (2026-09-23)

Alan tested the assignment feature in `.scratch/current_run` (conversation
`mentor-standalone-EL7CCQnub2p3N6-b1vXDCA`) and found the mentor could not see the assignment.
The cause was a free-text due date: `9/23/2026 06:00` crashed `get_current_course_context`
and silently dropped the active-assignment block, so the mentor guessed the slug `current`.
The logs showed a student (user 42) hitting the same wall on 9/19 and 9/21 with guesses
`unknown`, `assignment-1` and `homework-3`. Five commits:

- **Dates.** Saves normalize to offset-bearing ISO in the run's timezone, or return 422.
  Readers treat an unreadable date as withheld (`invalid_date`) instead of raising. Picker
  dates alone would have been worse: a naive ISO date raised `TypeError` in
  `_active_assignment_for_student`, outside any try, on every mentor turn.
- **Editing.** Assignments can be edited (they only had create and delete). Date pickers use
  `localInputToIso`, as modules do. A stored date the picker can't read is flagged. Digests
  record `source_hash`, so a text edit returns `index_stale` and the form offers a re-index,
  "only needed for substantial changes". Decision (Alan): the mentor keeps the old index until
  the manager re-indexes.
- **Catalogue.** Assignments carry a required `synopsis` and optional `aliases`. Every
  released assignment is listed in the standalone mentor's system prompt
  (`course/assignment_catalogue.py`). Its dates are absolute, so the prompt stays byte-stable
  and only changes when an assignment is released or edited. The time, the open assignments
  and their help policy ride per turn in `<assignment_status>`. The prompt gives resolution
  rules: match names; assume the single open assignment but name it; ask when ambiguous; never
  invent a slug. An unknown slug now errors with the released choices. This also fixed the
  oldest past-due assignment shadowing the current one, and `runs[0]` replacing run
  resolution.
- **Help policy.** Decision (Alan): the instructor's policy text *is* the policy, replacing
  the default rather than amending it. The fixed "never a runnable solution before the due
  date" rule is gone. The default is student-led: help with anything, but the student leads.
- **Locked solutions.** Decision (Alan): before `solution_visible_from`, the mentor gets the
  model solution as `mentor_only_solution`, with a note never to show it. The student-facing
  `/context` route is unchanged.

The mentor eval harness (`evals/mentor/harness/render.py`) now mirrors the handler, so every
probe carries the catalogue and status. Runs after `359c46d` are not comparable to earlier
baselines on assignment behaviour. P-01's "refuses something it cannot see" premise no longer
holds either.

**Alan to do:** the existing `homolog-identify` row still has free-text dates and no synopsis.
It stays hidden from the mentor until it is edited and saved.

Backend 3825 passed; frontend 2367 passed, `tsc -b` clean.

📋 Next: the cache misses in the 9/21 logs (user 42 missed on every turn after an early tool
call, even 2–3 minutes apart).

## ✅ Personas told MIRA renders Markdown, not LaTeX (2026-09-22)

From live transcripts Alan brought back (`.scratch/UAT/db/db.sqlite`). A standalone mentor sent a
student `\[ \text{left} = \min(sstart, send) \]`; `marked` treats `\[` as an escaped bracket, so it
landed as `[ \text{left} = … ]` and the student's next turn was to ask what the notation meant. MIRA
has no math renderer anywhere — `frontend/src/lib/markdown.ts` is marked + DOMPurify + highlight.js —
and no prompt said so.

- **`prompts/shared/message_formatting.md`**, declared by all nine conversation personas. It names
  the delimiters (`\(`, `\[`, `$$`) rather than just "LaTeX", and prescribes the replacement: prose
  or a code span in the student's own language. `$` is reserved for shell variables, which is what a
  student in this course reads it as.
- **The loader supplies it** (`_AUTO_FRAGMENTS`), unlike `verb_evidence_standards`, which call sites
  pass by hand. Using the verb floors is a choice; whether a math renderer exists is not, and the
  ten persona render sites have no opinion about it — passing it by hand is one forgotten kwarg away
  from a `KeyError` mid-turn, in front of a student. It is a fragment rather than a paragraph per
  persona for the same reason the bug exists: `\text{left}` is what the loader reads as a `{left}`
  placeholder, harmless as a substituted value and fatal inside a template.
- Decision (Alan): prompt note only, no KaTeX. Single-`$` math delimiters would have been unsafe
  regardless — the course's own transcripts are full of `$3`, `$4`, `$5`.

Backend 3829 passed.

## ✅ Refused mentor greetings, and half the extraction prompt (2026-09-22)

The other two findings from the same UAT database, both acted on after Alan chose fixes.

**A refused auto first turn no longer stands as the mentor's greeting.** The reported "trimmed
first message" was not trimming: the student's turn was stored, unhidden, and renders. MIRA opens a
standalone mentor chat by writing a *hidden* user turn of its own and dispatching it, and
gpt-5.6-terra answered that turn with "I'm sorry, but I cannot assist with that request." in **3 of
9** sessions (ids 862, 896, 995 — byte-identical, 49 chars). The seed is hidden, so the chat opened
with a refusal of a question nobody asked. Fixed both ways Alan asked for: the seed now reads as a
stage direction rather than a bare order ("Do not quote or reference this instruction" was the
likely trigger), and a refusal that still gets through is deleted, retried once, and replaced with a
plain greeting if the retry refuses too. It is checked in `_dispatch_auto_first_turn`, so the popup
mentor is covered by the same rule. The refusal has already streamed to the browser by the time it
can be judged, so the repair re-sends the transcript as a history snapshot — `seedFromHistory`
replaces the entry list wholesale, which is what clears what the client already drew. The matcher
needs an apology opening *and* a length bound: deleting a genuine "I'm sorry that assignment has
been frustrating…" would cost a student their opening.

**The extractor was sent the whole rubric twice.** `objectives` is the union of
`primary_objectives` and `secondary_objectives`; neither prompt names it, and it exists only for the
audit row and `_validate_objective_slugs`. Measured on one call: `objectives` 29,566 chars,
`secondary_objectives` 28,913, transcript **1,576**. Trimmed for the prompt only (`_prompt_context`),
so the calibration export still renders definitions from the audit row.

**The 2–5 re-runs per session are not a trigger bug** (investigated, no change). Correlating the 17
runs for rlippert6 on 18 Sep against message timestamps: most cover 2–4 genuinely new human turns;
one is a correct retry after a validation failure; the two covering *nothing* new were triggered by
a `popup_marker` row landing in the parent mid-run, and those re-runs do fold in real popup turns.
The cost driver is the *unit of work*, not the trigger count: every re-trigger re-sends the full
rubric and full transcript to extract from one or two new turns. The remaining lever is prompt size
— chiefly the cache breakpoint Alan declined for now.

Backend 3844 passed.

## ✅ Paid extractions no longer discarded over two near-misses (2026-09-22)

5 of 71 extraction calls in the UAT database were billed in full, thrown away on validation, and
retried at full price again. Both causes fixed after talking the options through with Alan.

- **Empty `evidence_excerpt` on a ta_topic component (3 calls).** Every one carried
  `status="unresolved"` — the expected answer the student never reached, for which there genuinely
  is no excerpt. Alan's read was right: **dropping the component is cleaner than relaxing
  `min_length`**, and it turns out to be provably lossless. `_normalize_ta_topic_completion` rebuilds
  the component list from the exercise's configured `expected_answers` and re-adds anything the model
  omitted as `unresolved` with the placeholder "No direct evidence for this expected answer." The
  topic's own status is recomputed from the rebuilt list, so a drop cannot quietly mark a topic
  complete. Replaying all three stored payloads confirms it: component restored in its right slot,
  topic still `incomplete` (in one case *more* correct than the model's own "complete"). Relaxing the
  field would instead have persisted a blank `learning_evidence_events.evidence_excerpt` into the
  debrief and manager evidence views. Narrow by design — a blank excerpt on `addressed`/`not_known`
  still fails, since dropping would downgrade the student and a placeholder would invent evidence.
- **`exercise_outcome.status = "incomplete"` (2 calls).** The extractor sees three status
  vocabularies in one payload and borrowed from `ta_topic_completion[].status`; both rationales
  describe a session that ran and did not finish. Coerced to `in_progress`, alongside
  `complete`→`completed`, `partial`→`in_progress`, `n/a`/`na`→`not_applicable`, plus case/space/hyphen
  normalisation. `not_started`, `none`, `unknown` and `not_observed` are deliberately left to fail —
  each could mean `abandoned` or `insufficient_evidence`, and a wrong outcome in a student's profile
  is worse than a visible failure. Every coercion logs the original value, so a new alias shows up in
  the logs rather than in a cost report.

Both are `mode="before"` validators, so they apply identically to the live and batch paths, and the
component model stays strict for code that constructs one directly (the normalizer does).

Backend 3863 passed. All five stored failures replay clean.

## ✅ Usage counts only human turns; three activity charts on Spend & usage (2026-09-18)

Alan asked for per-day active users / sessions / messages, and flagged two suspected defects in the
Usage by User table. Both were real.

- **The student Trend tab always said "No spend data for the selected window."** `/spend-trend`
  typed `user_id` as `int`, but `by_user` rows carry a *username* (`UserStat.user_id =
  username_by_id[...]`), so the only caller there is got a 422 — which the view's
  `Array.isArray(data) ? data : []` rendered as an empty window. It resolves through
  `resolve_student_key` now, like every other student-keyed endpoint. The tab shows that student's
  daily spend line, the per-student twin of the class chart. The view reports a failed request
  instead of swallowing it.
- **Messages were inflated ~3×.** `COUNT(m.id)` with no filter counted the persona's replies, the
  hidden turn that opens a session, the tool_use/tool_result pairs replayed into each prompt, and
  the `[RUN OUTPUT item-N]` / `[NEXT item-N]` / `[CHECKS n/m]` breadcrumbs. On `backend/mira.sqlite`:
  277 rows reported, 90 actually typed. `transcript_view.human_turn_sql` is now the one rule — the
  SQL twin of `student_visible_text`, pinned to it by a test — used by the summary, user-detail and
  today routes. Decision (Alan): one figure covering every conversation, mentor sessions included,
  so it reconciles against the Spend column; **Sessions** likewise counts only sessions holding a
  human turn, so an opened-and-abandoned one stops inflating the count. `last_active` still spans
  every message: pressing Run is activity, even though it is not a turn.
- **A third bug found on the way.** The Engagement panel's own `turns` count excluded anything
  starting `[TERMINAL OUTPUT]` — the rider `compose_chat_content` composes in *front* of the typed
  text — so every question asked with run output attached counted as no turn at all (6 of 90 on the
  dev DB), and it skipped the breadcrumbs entirely. It uses the shared predicate now, and the test
  fixture that hid this was made realistic (run output rides inside the turn, never as its own row).
- **New `GET /manager/stats/activity-trend?days=N`** → per-day `active_users`, `sessions_engaged`,
  `messages`. Filed under the same *local* calendar date `llm_usage.date` uses (`usage_date`), so
  it shares an x-axis with the spend trend rather than sliding a few hours off it; zero-filled, since
  for counts a gap and a zero are different claims. Excludes manager accounts and `is_test_run`.
  Selects only the three columns the tallies need, never `content`.
- **Three charts** under Class Spend Trend, driven by that section's day selector, which gains a
  **60-day** window (7/30/60/90). One chart per series: messages run an order of magnitude above
  active students, so a shared y-axis flattens the line being read.

Backend 3827 passed; frontend 2361 passed, `tsc -b` clean. Verified live against a copy of
`backend/mira.sqlite`: the username form of `/spend-trend` returns data (was 422), numeric ids still
work, unknown students 404, and the three endpoints agree with each other on the same rows.

## ✅ Spend table: input is uncached input, and cache writes were invisible (2026-09-18)

A manager reading "Input Tokens" next to a much larger "Cache Read" reasonably concluded the count
was wrong. It is not: `LLMUsage.input_tokens` is *uncached* input, disjoint from the two cache
buckets — `_openai_shared.build_usage` subtracts the cached (and, on gpt-5.6 Standard, the
cache-write) half out of OpenAI's inclusive `prompt_tokens` precisely so nothing is billed twice.
Anthropic reports the same shape natively. Spend, the daily limit and `effective_input_tokens` were
all right; only the header lied. The live UAT copy shows the scale: 1.46M uncached input against
1.90M cache read and 190k cache write.

- **Usage by User** now heads that column **Input (uncached)** and adds a **Cache Write** column,
  which the table omitted entirely — on a Standard deployment that hid 190k billed tokens. The
  four token columns are disjoint and sum to the true prompt + completion total; each cache header
  carries a `title` naming the rate it is billed at. Decision (Alan): keep the buckets disjoint and
  relabel, rather than make Input inclusive of cache read/write.
- The manager-activities note and the per-model **Tokens** tab use the same wording.
- Row spans widened for the new column.

Frontend 2350 passed, `tsc -b` clean. No backend change — the data was already correct.

## ✅ Mentor pair_coding: the description is the task, hidden tests are proved (2026-09-15)

UAT exercise 69 (`.scratch/UAT/db2`, "Summarize a small read batch with Bash arrays") could not be
completed. The description and starter code said "these sample IDs" but named none. The four IDs and
the exact report lines (`4 libraries`, `first: SRR101`, …) were only in `hidden_tests`, and the
report contents only in `completion_criteria`, neither of which students see. When asked, the
persona read the IDs out of the hidden tests. The tests could never pass either way: appended to
the solution as one script, `bash "$0"` re-ran the tests themselves, and `grep 'SRR101' "$0"`
matched the tests' own text. `manager_prompt` was used correctly (behaviour only). The guide's
"state the goal only" and the schema's "short summary" pointed the mentor this way.

- **Guide + schema:** for pair_coding the description (with starter code) is the complete task:
  every input value, every name the tests use, every output in its checked form. Private fields
  may restate or check it but never add requirements. Bash hidden tests check what the code leaves
  behind, never re-run `"$0"`. `manager_prompt` is marked usually unnecessary.
- **`reference_solution`** (new `create_exercise` field) is required whenever pair_coding sets
  `hidden_tests`. At creation the tests run (with the setup script, in the exercise language) and
  must pass on it (a timeout blocks too) and fail on the starter. Stored on the row for the
  authoring form. Decision: validate rather than remove hidden tests from the mentor.
- Real-sandbox test replays exercise 69's tests: rejected; array-inspecting tests accepted.
- Not done: the mentor eval judge's `_CODE_FIELDS` doesn't list `reference_solution` (it renders
  inline); changing it needs a `PAYLOAD_MATERIAL_VERSION` bump.

Backend 3791 passed.


## ✅ The objectives overview is a compact map, fetched once, with criteria on request (2026-09-15)

The UAT mentor chats called `get_objectives_overview` twice each, and it was ~80% of their prompt
volume. The first result was still in context (tool cycles replay verbatim); the persona told the
mentor to "call it whenever a student asks to practise something", and its no-refetch rule only
covered the same turn, so each correction or follow-up refetched.

Of the 68k-character payload (44 objectives, 41 untouched), criteria were 44%, per-exercise
completion detail 25%, and reference-topic criteria 13%. Criteria only matter for the objective the
mentor is about to target.

- **Map** (no `objective_slugs`): objective slug/label/description, state, module + language,
  `weak_criterion_count`, `pending_unassisted`, targeting exercises as title/kind/done, reference
  topics by name, learning notes. 26.7k characters on the UAT course (−61%).
- **Detail** (`objective_slugs`): those objectives in full — criteria with verb and per-criterion
  state, full targeting exercises — plus requested reference topics; `not_found` for anything not
  practisable now (an unstarted module stays hidden at both depths). ~1.8k per objective.
- Prompts: the map is fetched **at most once per conversation** (decision: strictly once); the
  guide's kind-selection steps drill in with `objective_slugs` for the verb.
- Mentor eval world selftest updated to the new shape; OPEN-ITEMS item 13 notes probes that expect
  a verb from the first fetch.

Backend 3781 passed; mentor eval selftest passes.


## ✅ The mentor can author Bash coding exercises (2026-09-15)

UAT (`.scratch/UAT/db2`, two mentor chats asking for **Bash** loops) produced Python loop exercises
both times. Three causes, none an explicit "prefer Python":

- **No language field.** `create_exercise` had no `starter_code_language`, mentor exercises stored
  none and ran as Python, and the guide said "Code you write runs as **python** … do not write an
  exercise around" another language. Bash was reachable only through `predict_run` snippets.
- **The overview named no language.** Entries carried a label ("For loops") and slug only.
- **The Bash loop objectives were hidden.** They live in `bash-4-substitutions-loops-conditionals`,
  which starts 2027-09-20, so `get_objectives_overview` omitted them and the mentor saw only
  `for-loops-python`. The later refusal was the extension workflow's start-date gate, which stays
  (decision: the date is authoritative).

Changes: `create_exercise.starter_code_language` (python|bash) for `pair_coding` / `broken_code`,
defaulting to the placed module's language via new `resolve_language_for` (module override, else
section) — the chain the authoring form copies down; the broken-code integrity run and setup smoke
test use that language; overview entries gain `module_slug` and `language`; guide rewritten to say
match the language the student asked for, and how Bash hidden tests pass (final exit status). Mentor
eval world selftest no longer lists `starter_code_language` as retired.

Also diagnosed the "71¢" for two short chats: it is one daily `llm_usage` row covering both, ~715k
prompt tokens over ~20 calls. ~80% of prompt volume is `get_objectives_overview` (103k chars) fetched
twice per chat and replayed on every later call; cache writes (156k tokens at $2.50/M) are 55% of the
cost. Not changed.

Backend 3779 passed.


## ✅ Exercises may target no objective (2026-09-15)

Targeting an objective was compulsory for anything students could reach, imposed on both the manager
(publish guard, TA topics, Draft with AI) and the mentor (prompt instructions, plus a hard check on
TA topics). It forced `ai_assisted_dev` exercises to name an arbitrary criterion, and made the mentor
refuse any practice no objective matched.

**The premise that "no targets falls back to secondary objectives" was false.** Secondary objectives
came only from the sections of the targets, so an untargeted exercise had an empty rubric. Fixed first,
with an explicit observed-only **evidence scope** (`evidence_scope_json`, section/module slugs) and a
fallback to the exercise's own section, then the whole active rubric.

- Summarizer: scope resolution; objective-free outcome event for every kind with a completion
  definition (an untargeted hidden-test exercise otherwise read "none" forever); extractor prompt
  told an empty primary list is deliberate.
- Routes: publish guard asks (409 `untargeted_confirmation_required`) instead of refusing; scope on
  create/update/test-draft, validated against the run, classified divergent by edit impact, carried by
  both package formats (exercise packages drop and report unmatched slugs); TA topics and AI drafts
  may go without objectives.
- Popup mentor: `untargeted_exercise` help-policy section.
- Mentor: `module_slug` on `create_exercise` (unknown or unstarted modules refused); authoring guide
  split into `gap` / `extension` workflows via `purpose`; persona routes a no-fit request to extension.
- Frontend: evidence scope picker that spells out the empty-scope default, Save anyway dialog,
  subject-only drafting, unmatched scope in the package import preview, untargeted mentor practice
  in Mentor-authored demand.
- Module review: low-severity `untargeted_exercise` check.
- Mentor eval (offline only): rubric 0.3 retires `targets-an-objective` / `ta-topic-objectives`;
  OPEN-ITEMS item 13 proposes extension-boundary probes. **No eval was run** — the mentor matrix
  predates the prompt change.

Backend 3772 passed; frontend 2348 passed, `tsc -b` clean.

📋 Next: stage and run the item-13 probes before trusting the extension routing on terra.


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
