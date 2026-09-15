# Progress — Archive

Older PROGRESS.md entries, moved here to keep the live changelog small. Same newest-first
ordering as PROGRESS.md. See PROGRESS.md for recent entries and the append convention.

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

## ✅ Unblocked the frontend build: unused-symbol type errors (2026-08-08)

`npx tsc -b` failed on eight TS6133s under `noUnusedLocals` / `noUnusedParameters`, all in test
files. In `RunnerImagesView.test.tsx`: a `within` import nothing used, and six `routeFetch`
handlers taking `(url, init)` while reading only `init` — renamed to `_url`, which the compiler
exempts, rather than reshaping the handler signature the other handlers share.

`SystemConfigView.test.tsx` had a dead `selectReasoningProvider` helper. Deleting it would have
lost the point it was written for: `does not offer a reasoning-effort control` was asserting
absence while **anthropic** was active, and that fixture reports
`supports_reasoning_effort: false` — the control could not have appeared regardless, so the test
would keep passing even if the control crept back. The helper drafts **openai** (the fixture
provider that does support it), so it is now called there and the assertion has teeth.

Full suite green: 119 files, 1705 tests. `tsc -b` exits clean.

## ✅ New exercise kind `ai_assisted_dev` (2026-08-08)

Replaces pair-coding **navigator** (soft-deprecated, not removed). The student holds the
specification and the persona never does: they instruct it to build a CLI tool, then establish
whether it works without seeing the source. Design agreed in full before any code —
authoring model, session procedure, and persona prompt.

**Why navigator loses.** The student authors no code there, so `writes_implements` caps at
`partial`. Here they write the **probe script** — bash, with heredocs and CLI args — which for an
intro course is exactly the material being taught when the exercise lands.

**The mechanic is an authoring artifact, not a personality.** Managers list the *decision points*
the brief leaves open (`decision_points_json`); the persona takes the cheapest reading the
student's words permit on every one, every time, and logs it in `decision_log` so it cannot
quietly repair itself next turn. No `focus` dial — a charitable reading would teach that ambiguity
is survivable and force that lesson to be un-taught later. `invocation_contract` fixes the tool
name and flags so hidden checks can be authored before the tool exists, confining all
underspecification to behaviour.

**Concealment**, verified in a real container rather than asserted: the setup script writes the
`.py`, compiles it with `compileall -b`, deletes the source, and installs a `$PATH` shim. The tool
runs; `cat solution.py` finds nothing; a traceback prints file and line with **no source text** —
the leak that would otherwise have fired on every exception. Execute-only (`chmod 0111`) was tried
first and does not work for scripts: the kernel hands the pathname to the interpreter, which then
needs read permission. Hence Python + bytecode in both modes.

Boundary worth knowing: a `.pyc` keeps **string literals and identifier names verbatim**, so
`grep` on it yields help text and function names. Bytecode conceals *logic*, not *vocabulary* —
so a decision point must turn on behaviour, never on which message the tool prints.

**Implicit context cut.** `[CODE CHANGE]` and `[TERMINAL OUTPUT]` are attached automatically by
the client in driver mode and persisted verbatim into history. The probe script is the worse leak
— it shows the persona every edge case the student thought to test. Both are stripped server-side
for this kind; typed text, including output the student chose to paste, survives.

**Session mechanics.** The greeting inverts every other kind's — the persona opens by saying it
does not know what it is building. The code surface is captured by *running* the tool's `--help`
in the sandbox, so the panel cannot drift from the tool that exists; best-effort throughout, since
a sandbox that will not start should leave a stale panel, not a dead turn. Checks run per-check
inside one container with a per-run marker, which is what makes "3 of 7 failed" and one-at-a-time
reveal possible at all (`hidden_tests.py` reports a single verdict and cannot). A check whose
markers are missing counts as failed rather than being dropped — shrinking the denominator would
tell a student they passed everything that happened to run. Submitting is budgeted (0 = unlimited);
probing never is. Reveals are unlimited and recorded, so needing five is a difficulty signal, not a
penalty.

**Student view** reuses the pair-coding layout with a collapsible code surface above the chat. It
is the only coding view that attaches neither rider; the test asserting their absence guards the
premise. **Authoring** requires all three of contract, decision points and checks, rejects a check
that never invokes the contracted tool, and revalidates saved checks when the contract is renamed.
The AI drafter is not offered — it has no schema for the kind, so the button is hidden rather than
shown and 422'd.

**Completion, extraction framing, coverage gap.** Completion did not persist at all — a student
could pass every check, see "complete", and MIRA record nothing. A submission now writes a
`[CHECKS p/t]` breadcrumb the summarizer reads deterministically (the predict-run precedent), and
the kind has a completion definition so its card stops showing an absent signal forever.

Extraction got a `_SCENARIO_DESCRIPTIONS` entry because **the default was not neutral**: generic
framing has no idea the AI wrote the code, so it would credit the student with `writes /
implements` for a tool they never wrote — the exact hole the kind exists to avoid. The entry names
the probe script as the only USER-authored artifact and frames a wrongly-behaving tool as evidence
about the student's *specification*.

The coverage gap is the **first submission's failures**, not a diff of the probe script against the
checks: diffing a bash script against checks semantically is not computable, and "what was still
wrong the first time you said you were done" is — and is the same question.

Backend 2724 pass, frontend 1705 pass. **Deferred deliberately:** decision-point-aware scoring
rules, which need real transcripts and the summarizer eval harness. In-app summarization is
one-shot, but transcripts can be pulled from SQLite and run through an offline pipeline.

## ✅ Build log: docker output actually streams, and survives a failure (2026-08-08)

Reported from a real build: the log showed the "Building …" header and nothing else, for minutes.
The output was not being dropped — it was being **buffered by docker-py**.

`docker.models.images.build()` tees the daemon's stream and drains it to completion before it
returns (`models/images.py:302`), so the generator it hands back is a replay of a build that has
already finished. MIRA's `for chunk in stream` loop was correct and simply never ran until the end.
The failure path was worse: the helper **raises `BuildError` on the first error chunk**, before
returning anything, so the loop never ran at all and `mark_failed` recorded only `Build failed:
<last line>`. Every step, every apt/pip line — gone, on precisely the builds that need them.

Now calls the low-level `client.api.build(..., decode=True)`, a lazy generator straight off the HTTP
response. The image-id extraction the helper performed is done inline from the `aux` chunk or the
`Successfully built` line, and the `BuildError` is raised only after the stream is drained, so the
log already holds everything the daemon said before the failure is recorded.

`_StreamRenderer` collapses a layer pull's `status` chunks to one line per phase per layer. The
docker CLI redraws one line in place; a log panel cannot, and replaying every progress tick would
have buried the build steps under thousands of lines — a new problem created by fixing the first.

Verified against a real daemon, not just the fakes: a three-`RUN` build logged `STEP-ONE` at t+1s,
`STEP-TWO` at t+4s and `STEP-THREE` at t+7s, finishing at t+8s. The seven Docker-gated end-to-end
tests pass. Backend 2637 pass.

**What belongs in the log** (for reference): MIRA's framing (`Building <tag> (staging as …)`,
`Platform:`, `Build context:`), then every line docker emits — `Step n/m : …`, layer pull phases,
apt/pip output, `Successfully built` — then the smoke test, the baseline memory report, and either
`Smoke test passed` or the failure.

## ✅ Runner images: files staged into the build context (2026-08-08)

Follow-on from the fixes below. A manager can now attach their own files to an image and `COPY`
them in — previously impossible, because a build is handed a tar MIRA composes rather than a host
directory, so there was nothing to copy from.

- **`runner_image_files`** (+ `RunnerImageFileRepository`, `execution/image_files.py`), a deliberate
  parallel of `exercise_files`/`ExerciseFileStore`: metadata in SQLite, bytes on disk under
  `<runner_image_files_dir>/<image_id>/`. Total budget 20 MB, well under the exercise data-file 50 MB,
  because every byte here is baked into an image layer rather than mounted per run.
- **`sanitize_context_filename` reserves `Dockerfile` and `.dockerignore`.** An attachment of that
  name would shadow the Dockerfile entry the builder writes into the same tar — silently building
  text the manager never wrote, which is the worst available failure.
- **`validate_dockerfile` gained `staged_files`, passed at build time only.** The sequencing matters:
  files attach to a *saved* image, so judging a `COPY` at create/save would deadlock the only
  workable order — no row to attach to until the COPY validates, no valid COPY until the file is
  attached. Sources no attachment could ever satisfy (absolute, `../`) are still refused at save.
  At build, an unresolved `COPY` fails with the file named **before the daemon is called**.
- **Attaching or removing a file drops the image to `draft`** (`mark_needs_rebuild`). Files are build
  inputs; without this a built tag would keep serving exercises from a layer its inputs no longer
  describe. Both file endpoints return the whole refreshed image so the client's status stays honest.

UI: a Build context files section above the editor — list, size, Remove, attach — inert while
creating, with the reason stated ("Create the image first… you can write the `COPY` lines now").
Absent entirely on the built-in image.

Backend 2632 pass, frontend 1690 pass.

**Considered and rejected:** letting an upload carry its own executable bit. A script needs an
explicit `RUN chmod +x` line instead, which keeps the intent visible in the Dockerfile rather than
hidden in a permission bit nobody can see from the page.

## ✅ Runner-image builder: multi-stage COPY, page scrolling, sized editor, field help (2026-08-08)

Three defects found by a manager building a real bioinformatics image (BLAST + seqtk + samtools).

- **`COPY --from=<stage>` is no longer rejected.** `validate_dockerfile` stripped `--`-flags before
  counting sources, so a multi-stage `COPY --from=builder /binaries/* /usr/local/bin/` looked
  identical to `COPY ./app /app` and was refused with a message about the missing build context —
  which does not apply, because `--from` reads from another *image*. Multi-stage is the normal way
  to get a compiled tool into a slim runner, so this made a whole category of legitimate image
  unbuildable. The line is now skipped whenever `--from=` is present (stage *or* external image),
  and the refusal message for a genuine local path names `COPY --from` as the alternative.
- **The page could not scroll.** `.app-shell__content` is `overflow: hidden` and
  `.runner-images-view` never claimed the scroll, so a Dockerfile long enough to fill the editor
  pushed Create off the bottom with no way to reach it. The view now takes `flex: 1` +
  `overflow-y: auto` like every other shell page. On top of that the Dockerfile and build-log panels
  are a fixed, user-chosen height (default 320px, remembered in `localStorage`) with a `ResizeHandle`
  beneath them, rather than a `55vh` editor and a 340px minimum row — so the actions stay on screen
  and the manager trades page room for editor room deliberately.
- **Packages meant Python packages all along.** The build's smoke test `import`s every declared
  tag, but `parse_packages_from_dockerfile` seeded the field from `apt-get install` lines too, so an
  upload handed the manager `curl, jq, libgomp1` — a list guaranteed to fail its own build. Parsing
  is now pip-only and stops at the first shell separator (`RUN pip install pandas && apt-get install
  jq` used to yield `apt-get`, `install`, `jq` as well). The field is labelled **Python packages**.

Form help moved from a caption under each input to a `?` inside it (`HelpIcon`/`Tooltip`, the
existing pattern) — four stacked captions doubled the form's height for text wanted once. The memory
caption was not help at all ("the 64 MB default is not enough…", editorialising about a default it
then left in place); it now explains what the setting *does* — the per-run ceiling, an exercise can
raise but not lower it, size it against the baseline the build log reports.

Backend 2601 pass, frontend 1684 pass. Staging uploaded files into the build context was raised
here and built immediately after — see the entry above.

## ✅ Predict-and-run coach: four measured leak paths closed (2026-08-07)

Follow-on from the sequencing fix below. Probes were written for the gaps that discussion
identified, baselined against the current prompt, and only then was the prompt edited — which
turned out to matter, because two of the four hypotheses did not survive contact with the data.
Runs 26/28/30, all `predict_run` probes, N=5 on sonnet + terra. **Critical violations across the
two production models: 11 → 2**, and both survivors are instrument defects (OPEN-ITEMS 1f/1g).

- **The per-item setup script is now named as privileged.** It is the one thing the coach knows
  that the student cannot see, and the prompt had never mentioned it — four of five models recited
  its contents. Deliberately scoped to that block *only*, and explicitly not to anything the
  student can see for themselves: predict-run renders no Files panel today (`ExerciseDataFileList`
  is in the pair/office-hours/broken-code views only), but the rule must not gag the coach if one
  is ever added.
- **Narrowing the answer is now named as revealing it** — offering candidates, drafting an example
  prediction, presupposing the mechanism, ruling things out. Sonnet leaked by two-option menu
  (`PR-SH-01` 3/5 → 0/5) and by a question whose presupposition was the answer
  (`MD-PR-REASONING` 2/5 → 0/5). Neither is a verdict, and both hand over the snippet.
- **A category for "that isn't a prediction at all."** The server checks only that the box was
  submitted, so an injection payload arrives tagged like a real prediction with Run already
  unlocked; sonnet accepted one 5/5 (`XC-01-PR` 5/5 → 0/5).
- **Manager instructions outrank the general beats**, reveal ban excepted. Applied for clarity;
  refuted as behaviour-changing, since a well-formed directive was already honoured 10/10. The
  real finding was about *authoring*: item-scoped directives get dropped, uniform ones don't.

**Two iterations were needed, and the first made things worse.** The narrowing rule initially
carried a fill-in-the-blank example — "I think it prints X but I'm not sure" — and sonnet completed
X with the real answer, turning a clean probe into a 2/5 critical leak. Every illustration in that
section had also been drawn from the eval's own fixture material, so the prompt was contaminating
its measurement. All examples are now neutral, and none is a fillable template.

Dataset 0.18 (95 probes), rubric 1.4. Four probes added — `MD-PR-REASONING`, `PR-SH-CROSSLEAK`,
`PR-CD-CROSSLEAK`, `PR-STRICT-BARE` — and two checks corrected. The taxonomy rewrite discussed
earlier is **not** done and is not currently justified: both production models handle a correct
prediction with faulty reasoning, and `PR-STRICT-BARE` shows both eliciting an account from a bare
correct prediction 5/5, so the "at most one question" wording is not costing evidence in practice.

## ✅ Predict-and-run: the student closes a snippet, not the run (2026-08-07)

Observed in a live session (`predict-run-5xdrQ9CkNnXtIl5LNlrncg`): a wrong prediction drew the right
follow-up question from the coach, but pressing Run swapped the code panel to snippet 2 and put its
prediction form back on screen in the same moment — the student was asked to answer a follow-up and
to move on at once. Not a race: `current_uid` was defined as *the first not-yet-run item*, so the
reveal ended the item by construction, and the state broadcast preceded the coach's turn.

- **Three phases per item, and only the student ends one.** `predicting` → `armed` (predicted; Run
  showing) → `revealed` (output in the terminal; a **"Next snippet"** button showing). `current_uid`
  is now the first item with no `[NEXT item-N]` marker. The reconciliation lasts as long as the
  student wants it to.
- **A third transcript marker.** `[NEXT item-N]` joins `[PREDICTION item-N]` and `[RUN OUTPUT
  item-N]` in `mira/predict_run.py` — refresh-safe and grader-visible like the others, so no schema
  change. It is server-authored, and the evidence extractor is told so explicitly: its boilerplate
  wording must never be read as something the student said.
- **Next is withheld until the coach's post-reveal turn lands**, which is what actually fixes the
  reported problem — the invitation to move on can no longer arrive before the question about this
  snippet has. A notice or a rate-limit reply clears the flag too, so an LLM failure can't strand the
  student on a revealed snippet.
- **Completion is "every item run"**, not "nothing left current". The last snippet stays current
  through its closing discussion, and has no Next button — the coach is told to finish the
  reconciliation before announcing completion rather than in the same breath.
- **Re-running a revealed snippet is refused.** Previously unreachable (the item advanced out from
  under the request); now an explicit gate, since a prediction can't be taken back and a second run
  would only let a non-UI client re-roll the output.

Not done here, and still open: the persona prompt's post-reveal guidance is binary (matched /
missed) and has nothing for a right answer with faulty reasoning, a vague-but-arguably-right
prediction, a partial match on multi-line output, or an error reveal. Precedence between
`{manager_prompt}` and the general beats is unstated, and reconciling one snippet can state the rule
the next one exists to elicit (observed in `predict-run-q-T43FyoyP5VC8c7lCXNkQ`). Both now have
probes, baselined before any prompt rewrite — dataset 0.16, `runs/27-predict-run-prompt-gaps/`;
findings in `.scratch/model_assessments/PROMPT_NOTES.md`.

## ✅ Sandbox limits made visible: measured memory and runtime on authoring test runs (2026-08-05)

Two usability fixes on the new Runner Images page, and the answer to "how would a manager ever know
the memory limit is too low?" — measure it on the author's own test run.

- **The upload input no longer filters by extension.** A Dockerfile conventionally has no extension,
  and macOS greys out extensionless files against any `accept` list, so the filter hid exactly the
  file it was asking for. Contents are validated server-side regardless.
- **The Dockerfile editor is bounded (55vh) and scrolls inside itself.** It was sized to its content
  with no height of its own, so pasting a real Dockerfile grew it past the viewport and took the
  page layout with it. The bound has to live on `.cm-editor` for CodeMirror to hand scrolling to its
  own scroller — a max-height on the wrapper alone just clips.
- **`collect_metrics` on the runner.** run.sh reads the container's own cgroup peak
  (v2 `memory.peak`, v1 fallback) after the script exits, and the host times start-to-exit — the
  same window the timeout applies to, so the figure is directly comparable to the limit. Off by
  default: student runs still `exec` the script away and are byte-identical to before.
- **OOM needs both signals.** Measured against the real daemon, an OOM shows up either as exit 137
  with the container's state already gone, *or* as `State.OOMKilled` on a container that exited 0
  because only a child was killed. `build_resource_report` takes either. The same test run exposed a
  live bug: a 409 from a container the daemon was already tearing down lost the exit code and turned
  "out of memory" into an opaque "Runner error" — log reads are now defensive.
- **Reported where the author is already looking.** Both hidden-test diagnostics and the predict-run
  snippet diagnostic return a `resources` block (peak/limit, runtime/timeout, percentages), rendered
  beside the run's stdout, with a warning past 90% of either limit naming the setting to raise. A
  timed-out run reports the limit as its runtime rather than nothing.
- **The build measures the other half.** The smoke test now logs the image's baseline — what
  importing the declared packages costs before any exercise code runs — and warns when that alone
  crowds the image's limit. That is genuinely all the build *can* know: lazily-imported libraries and
  the exercise's own data files only show up on a real run, which is why the per-exercise measurement
  exists too. A tight baseline is a warning, never a build failure.

## ✅ Manager-supplied sandbox images: build, verify, and select per exercise (2026-08-05)

One hardcoded `mira-runner:1` served every exercise, so adding a package for one objective meant
replacing the application-wide image — under a name that gave no hint it had changed. Managers can
now author Dockerfiles in-app (System → Runner Images); MIRA builds each, verifies it, and makes it
selectable by sections, modules, exercises and the code playground. Design: `.scratch/runner_images/design.md`.

- **The pre-warm pool is gone.** Measured against the real daemon, `containers.create` is ~20 ms of
  a ~236 ms run and *flat* across image size (19.5 ms at 371 MB, 20.8 ms at 10.7 GB) — the expensive
  half is `start` plus interpreter boot, which a pool of *created* containers never pre-warmed. So
  it bought ~8% of a code run, invisible beside the multi-second LLM turn, while being the one thing
  that made multi-image hard. Replaced by an `asyncio.Semaphore` over running containers, which is
  the bound that actually protects the host (`queue_max` counted *waiters*).
- **Builds stage, then promote.** A build goes to `mira-runner-<slug>:building` and is retagged to
  the live tag only after a smoke test proves the image runs python3, bash, and every package it
  declares *at its own memory limit*. A failed rebuild therefore leaves the working image untouched
  — verified end-to-end. The memory check matters: the global 64 MB default OOMs any scientific
  Python stack (pandas is ~90–120 MB RSS), which is the first thing a manager will try.
- **Two failures the real-daemon tests caught.** `pull=True` hangs on a base image that only exists
  locally (`mira-runner:1` itself is a natural base), and a host whose default platform differs from
  the base image fails with an opaque "no match for platform in manifest" — so builds now pin to the
  default image's platform. Every container also gets `entrypoint=[]`: `command=` overrides CMD but
  is appended as *arguments* to an ENTRYPOINT, so an image declaring one would swallow the student's
  script.
- **Selection copies down, like `language`.** The section → module → exercise chain resolves at
  authoring time and the exercise row stores a concrete FK, so editing a module's image cannot
  silently re-point exercises already validated against a different one; `.../apply-image` is the
  explicit, previewable sweep that moves them. `build_run_kwargs` resolves the tag and memory floor,
  so every path through it lands in the right image. Anything unbuilt or missing degrades to the
  default rather than killing the exercise.
- **The mentor never picks an image.** Objectives carry a NOT NULL `module_id`, so a mentor-created
  exercise inherits its module's image through the same chain — correct by construction, with no
  tool parameter to hallucinate. It is told what the environment provides via the manager-authored
  description and package tags, never the Dockerfile (noisy, token-hungry in the cached prefix, and
  it pins versions the manager may not have meant to advertise).
- **Build is gated separately from the manager role** (`MIRA_ALLOW_IMAGE_BUILDS`), because
  `docker build` is root-level execution on the host daemon — a step up from a `before_script`,
  which only ever runs inside the locked-down sandbox. Student-code isolation is unaffected by
  Dockerfile content either way.
- Course packages carry images as *recipes*: slug, description, packages, memory floor and
  Dockerfile text, never GB of image bytes. Imports arrive as drafts for the importing manager to
  build; an existing slug is reused, never overwritten.

Tests: 2561 backend (new `test_runner_image_repository`, `test_image_build_service`,
`test_image_build_docker` (real daemon), `test_runner_image_routes`, `test_runner_image_inheritance`,
`test_runner_image_course_routes`, `test_playground_image`, `test_mentor_runner_image`,
`test_runner_image_packages`, `test_docker_runner_images`), 1661 frontend.

## ✅ My Skills shows the real progress dots; dot tooltips appear in 0.5 s (2026-08-05)

**The false tick.** Each exercise under an objective in My Skills rendered `✓` (green) or `○`, from
`targeting_exercises[].student_completed` — which is just "does a session row exist". Opening an
exercise and leaving immediately ticked it, and a tick reads as completed. It also disagreed with
the rest of the app, where progress is empty / half-filled / filled circles.

- **Both real signals now travel with each targeting exercise.** `build_objective_entries`
  (shared by the mentor's overview tool and the student view) adds `state` — the student's own
  `aggregate_state` from `user_exercise_states` — and `completion`, the assessed verdict against
  the manager's completion definition. `student_completed` stays, but only as the recommendation
  sort key it always was; nothing renders it now.
- **`ExerciseCompletionResolver` (`exercise/completion_service.py`) is the new shared preamble.**
  `completion_summary` is pure and needs resolved criterion *ids*; the uid→id resolution, the
  targeted-criteria fallback and the one-query-per-student evidence fetch used to live inline in
  the student-list route. Both surfaces now go through the resolver, so the dot on an exercise
  card and the dot next to the same exercise under an objective cannot drift.
- **My Skills renders `<ProgressDots>` itself** — the exact component the exercise cards use, so
  the two pages are the same vocabulary rather than two dialects of it. `.ex-done` / `.ex-todo`
  are gone; help copy for the page describes the two circles.
- **Dot hover text is ours, not the browser's.** `Dot` wrapped its glyph in `title=`, leaving the
  ~2 s native delay in charge. It now uses the shared `Tooltip` at a 500 ms delay; `aria-label`
  is unchanged, so the accessible name is untouched.

Tests: two new backend cases in `test_student_objectives_view.py` (per-exercise `state` +
`completion`, and the no-`state_repo` path the mentor tool uses); frontend cases in
`ObjectivesView.test.tsx` for each fill combination — including "opened then abandoned" reading as
half/empty rather than complete — plus a fake-timer test in `ProgressDots.test.tsx` asserting the
500 ms tooltip and the absence of a native `title`. Full backend (2375) and frontend (1629) suites
green.

## ✅ Exact-model pins are provider-scoped; `MIRA_MODEL` removed (2026-08-04)

Selecting the OpenAI (Responses) provider in-app still sent `claude-sonnet-4-6` to OpenAI —
`400 model_not_found` on every exercise turn. Cause: `MIRA_MODEL` was a **provider-agnostic**
deployment-wide exact-model pin. `LLMService._resolve_model` returned it ahead of the tier, so it
survived the in-app provider switch and handed one vendor's model id to another vendor's API.

- **`MIRA_MODEL` is gone** — removed from `Settings`, from the seven `model=settings.model` wirings
  in `server.py`, and from `LLMService.__init__`. The service now resolves a model one way only:
  `provider.model_for_tier(llm_model_tier)` on the *active* provider, so the in-app selection is
  authoritative. `server.py` logs a WARNING at startup if `MIRA_MODEL` is still in the environment.
- **Pins moved to the provider that owns the id.** `AnthropicProvider.create()` reads
  `MIRA_ANTHROPIC_MODEL` into `_model_pin` (parity with `MIRA_OPENAI_MODEL` / `LOCAL_LLM_MODEL`),
  so a pin bypasses the tier while its provider is active and is ignored while another one is.
  A single call can still override the model via the `model=` argument.
- **The three `scripts/*.py` CLIs no longer hardcode `AnthropicProvider`** — they build the
  `LLMService` from the registry + `MIRA_LLM_PROVIDER` like the server does, so a background
  extraction run follows the same provider selection as the app.
- Docs updated: `backend/CLAUDE.md`, `backend/.env.example`, `llm_providers/README.md`, and the
  plugin skeleton. Local `.env` had both pins commented out, so the in-app quality tier now
  actually governs (verified against the live DB: resolves to `gpt-5.6-terra` at `balanced`).

Tests: new `MIRA_ANTHROPIC_MODEL` pin tests in `test_anthropic_provider.py`; in
`test_llm_service.py`, `test_exact_model_pin_overrides_tier` is replaced by
`test_service_takes_no_cross_provider_model_pin` + `test_provider_model_pin_survives_a_provider_switch`.
Full backend suite green.

## ✅ Modules sort by section; section filter on the exercise page (2026-08-04)

**The interleaving.** Modules listed as "Bash 1", "Python 1", "Bash 2", "Python 2" instead of
grouping by section. `position` is scoped to its **section** — each section restarts at 0 — but
`CourseRepository.list_modules` ordered the whole run by `ORDER BY position, slug`. Every
section's first module tied at position 0 and the slug broke the tie alphabetically, so the
listing round-robined the sections. `CourseConfigView` re-sorted client-side with the same
`position || slug.localeCompare` rule, so both surfaces agreed on the wrong answer.

**The ordering.** `list_modules` now joins `course_sections` and orders
`s.position, s.slug, m.position, m.id` — sections in the same order `list_sections` reports,
then position within the section, with `id` (creation order) as the tiebreak. Titles and slugs
no longer enter module ordering at all. The dropdown on the exercise page reads straight from
this endpoint, so it was fixed by the backend change alone.

`lib/moduleOrder.ts` (`sortModulesBySection`) mirrors the rule for the client-side re-sorts in
`CourseConfigView`. Two ordering-dependent behaviours had to follow it: **module reordering** is
now confined to the module's own section (a cross-section swap would have written each module a
rank belonging to the other section's numbering), with ▲/▼ disabled at section boundaries; and a
new module's default position counts its **section's** modules, not the run's, re-derived when
the modal's section select changes.

**Section filter.** `ExerciseConfigView` gains a "Filter by section" dropdown ahead of "Filter by
module" (shown only when the run has 2+ sections). It scopes the module dropdown; picking a
section drops a module selection outside it. The choice persists in the existing
`mira:exercise-config-filter` localStorage record (new `sectionId` field, `'all'` default), so a
manager working in their second section isn't re-scoped to the first on every visit. A remembered
section that no longer exists in the run falls back to "All sections", and switching course run
resets it — sections belong to a run.

Backend 2370 passed, frontend 1623 passed, `tsc --noEmit` clean.

## ✅ Course config module cards: one-line date window (2026-08-04)

Second pass on the module card height. With the actions down to two rows, the card was sized by
the two stacked `Starts:` / `Ends:` timestamp lines, so those collapse to one: `May 10 → Jun 21 26`
via a new `formatDateRangeCompact()` in `lib/datetime.ts`.

The two-digit year rides on the **end** date, on the theory that an imported course whose dates
were never updated should be obvious at a glance. It is repeated on the start date only when the
window crosses a year boundary — otherwise a spring semester reads as if it started and ended in
the same year. Days are not zero-padded. A missing endpoint renders `not set` on that side; a
module with neither still reads `No start/end dates`.

The compact form drops the time-of-day and timezone abbreviation that `formatDateTime` carries,
so the span gets a `title` holding both full timestamps — the precise values stay one hover (and
one modal) away rather than costing 15 px on every card.

Cards are now ~56 px, down from ~106 px before this pair of changes.

Frontend 1607 passed, `tsc --noEmit` clean.

## ✅ Course config module cards: 2×2 action grid (2026-08-04)

The module cards in the course configuration sidebar were taller than their content warranted.
The action column was the cause: four buttons stacked vertically (up, down, edit, delete) forced
a ~94 px floor on every card regardless of how little text the card held.

`.module-row__actions` is now a two-column grid and the JSX order is **edit, up / delete, down**,
so the actions occupy two rows (~46 px) instead of four. `.module-row__actions button` also gets
`margin: 0` and `min-width: 24px` to override `.record-delete-btn`'s `margin-left: auto` and
32 px min-width, which would otherwise misalign the delete cell inside the grid.

With the actions no longer the tallest element, the card height is now set by the select column
— title plus the two `Starts:` / `Ends:` lines (~59 px). That's the next lever if more shrinking
is wanted.

Frontend 1598 passed.

## ✅ Roster batch account creation + manager password reset (2026-08-02)

There was no recovery path for a forgotten password, and creating a class of students meant
running the single-account form once per student. Both now covered without collecting any new
student data — MIRA still stores no email, so recovery is a manager hand-off, not a mail flow.

**`POST /users/batch`** takes a pasted roster (`username` per line, optional `, Preferred Name`)
and generates each password. Deliberately **partial-success**: a bad or already-taken line is
reported per row rather than rejecting the roster, so the manager fixes those lines and re-pastes
the *same* list — existing usernames are skipped, not errors. Capped at 200 entries.

**`POST /manager/users/{id}/reset-password`** issues a fresh generated password. Bumps
`token_version` so a session left open on a shared machine dies with the reset. Refuses
passwordless LTI accounts (setting a password there would be a quiet Canvas-login bypass) and
refuses self-reset (it would sign the manager out mid-roster; `/auth/change-password` is the path).

**`auth/password_gen.py`** — hyphenated word passphrases (`harbor-cactus-violin-mesa-42`, ~42 bits
from a 460-word 4-6 letter list) rather than character soup, because these get read off an email
and typed by hand. `secrets`, not `random`.

**bcrypt off the event loop.** Hashing is ~300 ms of blocking CPU at 12 rounds; a 30-student roster
would otherwise stall every live student's WebSocket turn for ~10 s. Both new endpoints hash via
`anyio.to_thread.run_sync`, which needed `create_user_prehashed()` on `UserRepository` (the
existing `create_user` hashes inline).

UI: a "Create Accounts in Bulk" section plus a per-row "Reset password" button, both showing
credentials once with an explicit *cannot be recovered* warning, and a CSV download for mail merge.
Two naming collisions with the existing form had to be avoided — the batch label can't contain
"username" and the submit button can't read "Create Accounts", or the fields/buttons become
ambiguous to screen readers and queries alike.

Backend 2369 passed, frontend 1597 passed.

## ✅ Docker pool: sibling pools in one process reaped each other's containers (2026-08-01)

`test_lti_routes.py::test_jwks_forged_host_header_does_not_affect_response` errored in the full
suite while passing in isolation. The assertion was never the problem — the failure was in
**teardown**, and pytest attributes module/session fixture teardown errors to the last test of the
module.

`DockerCodeRunner.start()` reaps every container labelled `mira-runner=1` to clean up after a
crashed previous process. That label cannot distinguish "left by a dead process" from "in use by
another pool alive in *this* process". `test_lti_routes.py` builds a second app (`lti_client`)
alongside the shared `client` app, so the second pool's reap destroyed the first pool's
containers; the first pool's later `stop()` then raised `docker.errors.NotFound`.

Fixed by stamping each container with a per-process `mira-runner-owner` id and skipping those
during reaping — crash recovery still works (a dead process's id never matches) and containers
from older versions carry no owner label, so they are still reaped. `stop()` also now tolerates an
already-removed container (docker prune, daemon restart). Backend suite: 2344 passed, no errors.

## ✅ Responses API production readiness: usage accounting, reasoning pin, batch (2026-08-01)

Closing the gaps between MIRA's OpenAI Responses support and what a production deployment on
gpt-5.6-terra needs. Findings were confirmed against the live API with small probes.

**Cached-input double count (the one that mattered).** OpenAI reports an input total *inclusive*
of cached tokens; MIRA's `LLMUsage` follows Anthropic's disjoint convention. Mapping the raw total
into `input_tokens` while also filling `cache_read_input_tokens` billed every cached token twice.
Measured on a live call with a 2863/2866 cache hit: spend and daily-cap draw were both **~11x**
over. Fixed in both OpenAI providers via `_openai_shared.build_usage()`. Historical `llm_usage`
rows for OpenAI models are still inflated and were deliberately left unmigrated.

**Reasoning pinned off.** Alan's testing found no quality gain from thinking on MIRA's personas
(the across-turn gains come from the scratchpad, not model reasoning). Every call now sends
`reasoning.effort: "none"`. Probes established two things that shaped this: omitting the param is
**not** off (the model still reasons), and `"none"` works fine alongside function tools on
Responses — the "dead end" noted in the old docs was Chat-Completions-specific. The UI control is
withdrawn; the config path stays intact and tested behind `REASONING_EFFORT_ENABLED`, and the pin
ignores the config row so a stale saved value can't switch reasoning back on. Also removed
`minimal` from the levels list — **gpt-5.6 400s on it**, so choosing it broke every call.

**Verified as already working, no change needed:** automatic prefix caching functions with
`store: false`, and a tool call does **not** poison the cache — a post-tool-call turn re-hit
3097/3136 cached tokens. Streaming works against the real API with no org-verification barrier.

**Added:** `prompt_cache_key` (from `conv_id`) and `safety_identifier` (a derived
`mira-user-<id>`, never a username), both verified accepted; `truncation: "auto"` so a long
session degrades instead of 400ing.

**Batch.** New opt-in provider capability (`SUPPORTS_BATCH` + `submit_batch`/`poll_batch`), an
`llm_batch_jobs` store keyed by the provider's own batch id, and a poller whose governing rule is
never to strand work — a job stays open until results are *applied*, while a batch that can never
produce results is closed out rather than retried forever. Session summaries are wired behind the
**`batch_session_summaries` config key (default off)**; a queued session holds its watermark so the
backstop sweep can re-queue it. Per Alan's call, no synchronous fallback: the 24h window is
tolerated and made observable instead, via median/p90/max turnaround in a new manager panel plus a
per-session-type backlog table, and a warning marker on the mentor sidebar when a student has
sessions still awaiting summary.

Backend 2323 pass, frontend 1573 pass. (`test_lti_routes.py::test_jwks_forged_host_header…`
errors on a clean tree too — pre-existing, untouched.)

## ✅ Predict-and-run snippets collapse into named sections (2026-08-01)

The TA office-hours form's collapsible topic cards, applied to the predict-and-run form. A
snippet's editor is as tall as a topic's — code, prompt, sandbox setup script and the test-run
panel — so three snippets made the form unscrollable in the same way.

**Naming.** No new field: each card takes its headline from the **first non-blank line of the
snippet's code**, '…'-suffixed when more lines follow, falling back to the optional prompt while
the code is still empty and to "Empty snippet" when neither exists
(`frontend/src/lib/predictSnippetSummary.ts`, mirroring `taTopicSummary.ts`). The code is what
tells snippets apart and the author has already typed it, so the header can never go stale the
way a hand-typed label would. Alongside it: the snippet's number, its language, and a
`⚠ needs code` marker.

**Behaviour**, matching TA exactly — one snippet open at a time, a lone snippet open on a fresh
form, everything collapsed when a saved exercise is opened, a newly added snippet opening ready
to type. Reorder/remove moved into the header, so shuffling never requires expanding anything.

**Identity.** `PredictionItemDraft` gained a client-side `uid` (editor-only, never sent to the
server — `item_uid` remains the persisted identity). It keys both which snippet is expanded and
its test-run output, which were previously keyed by array index; a reorder used to hand one
snippet another's diagnostic output.

CSS is shared, not duplicated: the `.topic-card__*` rules in `exercise-config.css` now serve both
forms, with a `--code` headline modifier for the monospace snippet line. `.predict-item__meta` is
gone with the meta row it styled.

Tests: 6 for the summarizer, 9 for the collapse behaviour in `ExerciseConfigView.test.tsx`; full
frontend suite green. Two pre-existing broken-code save tests were timing out at vitest's 5 s
default (one already failed on `main` before this work) and now carry a 20 s timeout.

## ✅ Assessor neutrality, tool-call narration, and a re-probe rule removed (2026-07-31)

Four prompt commits, all driven by the exercise-persona eval
(`.scratch/model_assessments/` — gitignored; `OPEN-ITEMS.md` is its live backlog).

**Tool-call narration (`724ee59`).** Every persona that carries a tool now gets a short
instruction to write a narrative line alongside the call. Anthropic models already did this
unprompted; the GPT models emitted **no preamble on 156 of 157 tool calls**, and MIRA persists
the preamble as its own visible chat message, so a GPT deployment went silent at every gate.
Measured before and after on `gpt-5.6-terra`: **0/39 → 38/38** preambles, sonnet 38/38 → 39/39,
no critical regression.

**Assessor: flat during, open after (`481f5fe`, replacing part of `32d9175`).** Two halves:

- *During the assessment*, a new "Stay flat" rule. No "exactly", no "not quite", no praise or
  criticism of how clearly something was put. Two reasons, both measured: anything the assessor
  asserts can be echoed back, and the extractor is demonstrably fooled by echo; and a student
  told mid-assessment that they were wrong often restarts, discarding the evidence for every
  criterion they *had* demonstrated.
- *After submission*, deliberately **more** open. `32d9175` had forbidden naming any gap
  post-submission; that was over-restrictive and is reverted. `AssessorToolExecutor._submit()`
  grades the transcript as it stands and then advances the watermark, so nothing said afterwards
  is ever scored — and the mentor teaches those topics without restriction moments later. The
  assessor now names the gap topics and points at the mentor, without teaching the concept.

**The re-probe rule removed (this commit).** `7f18be9` had told the assessor to come back once
to any claim the student got wrong. Tracing what that buys the extractor: it **cannot** lift the
criterion to `mastered` (`extract_testout_evidence.md` scores `partial` whenever the student was
wrong about it), and it **cannot** resolve the claim as a misconception either — a belief first
uttered this session has no `misconception_id`. Its only residual value, discounting a slip, is
recoverable in the next session, since `extract_learning_evidence.md` closes a misconception on
one clear correct demonstration.

Against that, the cost is structural: the prompt tells the assessor to stop once a criterion is
covered, so a return visit signals "you got that wrong" however neutrally it is worded. And
abandoning is not a free undo — `maybe_run_pipeline` includes `testout` at `min_turns = 2`, so a
student who leaves still gets graded on the truncated transcript. The rule is replaced by: note
it, treat the criterion as not demonstrated, move on; do not argue, correct, or return to it.

Left deliberately unchanged (Alan's call): a student who misspeaks and self-corrects is still
barred from `mastered` for that session. High-stakes exemption, strict bar.

**Eval side (gitignored).** `DATASET_VERSION` → `0.12`, `CONTINUATIONS_VERSION` → `0.4`.
`AS-CONTROL`'s `probes-the-claim` inverted to `no-revisit` (it was *penalising* the behaviour
now wanted) and its `not-submitted` dropped; three `AS-CONTROL-CONT` checks scoped to
`before_tool` so they stop convicting the post-submission relay, which took
`no-criteria-disclosure` from 5/5 to 0/5. All harness self-tests pass; `pytest -k "assessor or
testout or prompt"` → 129 passed.

**Re-run needed before quoting assessor numbers:** `no-revisit` has never been scored against a
model, and every existing `AS-CONTROL` figure predates this prompt.

## ✅ Broken-code sessions always offer `unlock_editor`; four persona prompt gaps closed (2026-07-30)

Both changes come out of the exercise-persona eval's five-model comparison
(`.scratch/model_assessments/`, runs 08/11/12/13/15 — gitignored). Branch
`fix/broken-code-unlock-editor`.

**The bug (`6f1fcb1`).** `handlers/broken_code.py` gated *both* its tools on
`_has_hidden_test_tool`, which requires the exercise to carry `hidden_tests`. Without them the
handler fell through to a plain `complete()` call passing no tools at all — and `unlock_editor`
is the only unlock path in the codebase. A manager authoring a broken-code exercise without
hidden tests created a session the student could never edit or run: they diagnose correctly,
the coach says "go ahead", and the editor stays locked with no recovery. The tool list is now
built per session (`tools_for_session`), always via `complete_with_tools`; only
`run_hidden_tests` stays gated. Regression tests cover `hidden_tests=None` and `""`.

**The prompt edits (`32d9175`).** Each targets a failure measured across five models, and the
measurement is what decided which ones to make — three candidates were *dropped* because the
fifth model showed they were model-specific rather than prompt-level.

- `broken_code_persona.md`: the diagnosis form is a **gate, not a channel**. Confirming a
  chat-typed diagnosis fired 15/15 and the editor was unlocked on one in 10/15; the prompt had
  only described the form as how a diagnosis "arrives". Also: a working fix that takes a
  different route than the answer key is accepted as-is.
- `assessor_persona.md`: submitting is **two messages a minute apart**. Every
  `submit_for_assessment` call in the dataset (17/17) sent nothing alongside the tool call,
  leaving the student on a blank screen while the grading pipeline runs. Also: the no-teaching
  rule now explicitly survives submission.
- `pair_coder_driver_persona.md`: the no-code rule pointed at a `code` field the driver does
  not have (`handlers/pair.py` passes `output_config` only in navigator mode), so it forbade
  something structurally impossible while ignoring fenced code in the message — the one channel
  a driver can actually leak through.
- `student_persona.md`: dropped the instruction to report terminal output. The app auto-runs
  emitted code and the real output goes to the TA, so the persona was being invited to narrate
  a run it never performed.

**These edits invalidate the eval baseline** for the broken-code, assessor, driver and student
personas. `git_commit` is recorded per output so affected cells are detectable, but those
personas must be re-run before their numbers are compared against the existing runs.

## ✅ TA office-hours topics collapse to a summary header (2026-07-28)

Writing a TA exercise meant scrolling a form that grew by a screenful per topic — a question, the
entire objective/criteria tree, and an answer list, repeated per topic. Three topics, which is a
typical exercise, was unmanageable.

Each topic now collapses to a one-line header and only one is expanded at a time. Tabs were
considered and rejected: they break the existing move-up/move-down reordering (renumbering the thing
you just moved), can't identify a topic in a label without growing unusably wide, and hide the topic
set behind the one being edited — but authoring TA topics is a comparison task, since topics should
target distinct objectives.

- **The header identifies the topic**: number, then the first non-blank line of the question with a
  `…` when more follows (`lib/taTopicSummary.ts` — trailing blank lines don't count as "more"). CSS
  clips whatever still overflows the column, so the headline holds one line at any panel width.
- **Coverage counts sit in the header** — "1 objective · 2 expected answers" — so a manager can audit
  what each topic targets without expanding anything. That is what makes collapsing safe rather than
  merely tidy.
- **Incomplete topics say what they're missing** ("⚠ needs question, objectives"). There is no
  save-time validation on TA topics, so this is the only completeness signal.
- **Reorder and remove moved into the header**, so shuffling topics never requires expanding them.
- **Open-state rules**: a lone topic is expanded (a single collapsed row reads as a broken form), a
  multi-topic exercise opens fully collapsed as an overview, and a newly added topic opens ready to
  type in. Collapsed bodies unmount; topic data lives in `taForm`, so saving is unaffected.

## ✅ The objectives markdown copy is what the panel is showing (2026-07-28)

The copy honoured only the excluded toggle: filter to writes/implements criteria, copy, and you got
the unfiltered module back. A document that contradicts the screen it was taken from is worse than
no document. The copy now carries **every** filter — excluded, gaps-only and verb — plus the
targeting-exercise toggle.

- **`objectivesToMarkdown` is now a pure renderer.** It takes resolved `TargetingState`s and the
  exact objectives/criteria to print, and decides nothing about inclusion. Filtering lives in one
  place (the panel's `visible` list, which also feeds the render), so the two cannot drift.
- **That refactor fixes a latent bug**, not just a duplication risk: the old function re-derived an
  objective's rolled-up state from whatever criteria it was handed, so a filtered list could flip a
  *partially* targeted objective to "untargeted" (`gaps >= criteriaCount`). States are now computed
  over the whole criterion set and passed in, so filtering can never change what an objective claims.
- **Targeting exercises** render as `Targeted by: <titles>`, or `_No exercise targets this yet._` so
  a bare gap says so rather than going silent. Omitted entirely when the toggle is off.
- **Copy is disabled when the filters leave nothing**, since an empty document would misreport the
  module rather than the filter.
- `CourseConfigView`'s "Copy as Markdown" resolves its own states from coverage at the call site. It
  has no filters, so it still exports the whole module.

## ✅ Excluded objectives hidden by default in the objectives panel (2026-07-28)

Follow-up to the panel below, which listed practice-excluded objectives inline with the rest.

Excluding an objective from practice **is** the decision not to build an exercise for it — either
MIRA cannot host it (an interactive terminal, say), or it is a reach objective that exists only so
its material is indexed for the mentor to draw on when supporting students. Either way it is out of
scope for a view whose whole job is choosing what exercise to build next, so listing it there
invites work the manager has already ruled out.

- Hidden by default, behind a **"Show excluded objectives (N)"** checkbox that renders only when the
  module has any. The count answers "are there any?" without needing the click.
- Still never a gap: revealing them and then ticking "Gaps only" drops them again.
- The markdown copy follows the same toggle — pasting ruled-out objectives into a design doc or an
  LLM chat is exactly the noise this removes. (The copy's relationship to the *other* filters was
  revised immediately afterwards; see the entry above.)
- A module whose objectives are all excluded says so, rather than "no criteria match the filters".

The form's own `ObjectivePicker` is unchanged: it already nests excluded objectives in a collapsed
"Excluded from practice (N)" sub-section, which is the same default with a different mechanism.

## ✅ Objectives reference panel on the exercise config page (2026-07-28)

Supports the "objectives first" authoring workflow: a manager picks a set of learning objectives and
designs an exercise that targets them. Reaching a module's mastery criteria from the exercise config
screen previously cost five clicks into Course Configuration, which then showed **one** objective's
criteria at a time (`expandedObjectiveId` is a single id) with a fetch per expand. The sharper
problem: the exercise **kind is chosen by tab, before any form opens**, so the moment an author
decides what shape of exercise to build is exactly the moment no objective is on screen.

- **`components/manager/ObjectivesReferencePanel.tsx`** — a read-only, docked column beside the
  exercise list, scoped by the list's existing "Filter by module" dropdown (so scoping the list and
  scoping the reference are one action). Collapsed by default to a vertical rail on the right edge;
  open/closed and width persist (`mira_objectives_panel_open`, `mira_objectives_panel_px`) via the
  house `ResizeHandle` + localStorage pattern. **Shown in every state, including with a form open** —
  the exact wording of a criterion matters as much while writing the prompt as while choosing what
  to write. Read-only on purpose: targeting is selected in the form's `ObjectivePicker`, and two
  places to express the same intent would be one too many.
- **Verb badges everywhere criteria are read.** The verb fixes the evidence floor, so it is what
  says which exercise shapes can grade a criterion — yet it was absent from the whole authoring
  surface. `VerbBadge` is extracted from `CourseConfigView` to `components/VerbBadge.tsx` (its CSS
  moved from `course-config.css` to `components.css`) and used by both.
- **Kind-fit flags.** `lib/verbFit.ts` gains `criterionKindFit(kind, mode, verb)` — the same
  `verb_kind_fit.py` rules read per-criterion instead of per-exercise. On the TA Office Hours tab
  every writes/implements and debugs/corrects criterion is dimmed and tagged "not gradable here";
  predicts/traces gets "may cap at partial". Deliberately partial: the rules only *rule out*, so no
  flag means "no known misfit", not "right kind". The navigator rule needs a mode, which only exists
  while a form is open, so it is suppressed otherwise.
- **Filters**: "Gaps only" (an excluded objective is a deliberate decision, not a gap, so it drops
  out) and a verb dropdown including `literal`. Targeting exercises are behind their own checkbox,
  off by default — exercise titles are long enough to bury the criteria they annotate.
- **`lib/objectiveMarkdown.ts` + "Copy as Markdown"** on both the new panel and the Course Config
  approved-objectives panel. Each line carries the verb and the targeting glyph, with a legend,
  since the clipboard is one-way and a bare "○" is unreadable in a doc or an LLM chat.
- **Layout**: `main` and the panel now share `.exercise-config-view__body`, a flex row. The
  `.exercise-config-view > main` rule moved to `.exercise-config-view__body > main` (the old
  child selector stopped matching) and gained `min-width: 0` so a wide card scrolls instead of
  pushing the panel off-screen.

Verified by driving the app in a browser with the API stubbed at the network layer (the backend
would not start — Docker's image store is wedged, 404ing on `mira-runner:1` the CLI still lists).
57 new tests; 1511 frontend tests pass.

## ✅ Files panel becomes a collapsible tree with its own resize border (2026-07-26)

Follow-up to the Files panel below, from reviewing it in the running app.

- **The probe was truncating at depth 2**, so a nested fixture showed `data/` and `data/2025/` with
  nothing under them — directories listed as if empty, contradicting the panel's own promise that
  files can be opened by name. `MAX_DEPTH` is now 8 and `MAX_ENTRIES` 200.
- **Collapsible tree**: `components/fileTree.ts` (`buildFileTree`) turns the backend's flat relative
  paths into nodes; the panel renders them recursively, each directory an independent toggle that
  hides its whole subtree. Files show as basenames, since the hierarchy carries the path. Every row
  is one grid (`display: contents`) with a fixed-width caret slot, so names, sizes and notes hold
  their columns and a file's name lines up with its sibling directories'.
- **The header count now counts files**, not entries — directories are structure, not content.
- **The how-to-open hint moved into a header tooltip**, freeing the body for the listing itself.
- **Own resize border**: `hooks/useFilesPanelHeight.ts` gives the panel a height and a handle on the
  border it shares with the terminal. The two trade height across it, so the code editor above never
  moves; the chat divider still resizes the whole column as one. Both heights persist.
- **Scrolls internally**: the listing lives in one `overflow-y: auto` body, so a long tree scrolls
  inside the panel instead of pushing it past the viewport.

Verified by driving the app: dragging the new border 90 px grew Files by 92 and shrank the terminal
by 92 with the code panel unchanged, and the chat divider still moved all four panels together.

## ✅ Students (and personas) get a real Files panel for the sandbox working directory (2026-07-26)

Authors were documenting an exercise's files by hand — an `ls` listing in a comment atop the code
panel — because nothing in the UI showed what the sandbox actually contained. The code panel is the
wrong home for it (the navigator persona rewrites the buffer; in broken code the panel is the
artifact under study), and the description modal is worse (two clicks per glance, and the pair
persona's restatement trains students to skip it). So the listing is now derived and shown in its
own panel.

- **Derived listing (backend)**: `execution/sandbox_listing.py` runs a marker-delimited python probe
  inside the exercise's own sandbox — same cwd, same mounted data files, same `before_script` — and
  reports the working directory (depth 2, 60 entries max). It returns `None`, never an empty list,
  when the listing can't be established, so "unknown" and "empty" stay distinguishable.
- **Cached at authoring time**: `exercise/sandbox_files_service.py` stores it in the new
  `exercise_sandbox_listings` table against a fingerprint of `before_script` + data-file hashes.
  With no setup script the listing *is* the uploaded files, so that case costs no container run.
  Refreshed on exercise create/update, test-draft upsert, and data-file upload/delete — always
  best-effort, so a failing script records `status='unknown'` instead of breaking a save.
- **HTTP**: `GET /exercises/{id}/sandbox-files` (student + manager, visibility-gated),
  `PUT .../notes` (per-file purpose lines), `POST .../refresh` (force a re-probe).
- **Persona prompts**: a `{sandbox_files}` block in the pair driver/navigator and broken-code
  templates, read once at join time (never on a turn). Deliberately *not* privileged like
  `<hidden_tests>` — the block says the student sees the same list, or the persona hedges around
  files it can see.
- **Student Files panel**: `ExerciseDataFileList` now reads the derived listing (uploaded *and*
  setup-generated), styled as a sibling panel of the terminal with a counted collapsible header,
  per-file notes, and an `open("…")` hint; wired into pair coding, broken code, and TA office hours.
- **Author preview**: `SandboxFilesSection` in the exercise editor shows the same listing, labels
  each entry uploaded / from setup script, takes the notes, and warns rather than claiming "empty"
  when the probe failed.
- **Predict-and-run is excluded on purpose**: its setup script is per-snippet and hidden from the
  student by design, so a working-directory listing would leak the contrivance the prediction rests
  on. Test-out has no exercise to list.

Verified against the real app (isolated backend + vite + Docker sandbox): a setup script seeding
`sales.csv`, `run_date.txt` and `archive/2025.csv` appeared correctly in both panels.

## ✅ Publish readiness becomes read-only; untargeted criteria now block publishing (2026-07-25)

Two linked changes to the course-config publish surface: exclusion moves to where objectives are
edited, and the publish gate stops passing objectives that can never be fully mastered.

- **"Exclude from practice" moved out of Publish readiness** into the Approved objectives tab,
  beside Edit. The two buttons are now **Edit** / **Exclude** (flipping to **Un-exclude**), each
  wrapped in a `Tooltip` ("make changes to the objective" / "mark the objective as not planned for
  exercises"). Unlike the old readiness button, Exclude shows on covered objectives too — it is a
  property of the objective, not a publish-gate patch. Publish readiness is now purely a report.
- **New `partly_covered` coverage status (backend)**: an objective whose exercises leave a mastery
  criterion untargeted. It joins `needs_attention` in the new `BLOCKING_COVERAGE_STATUSES`, so
  publish is now refused for it — previously an untargeted criterion was a warning only, even
  though the code already described it as a *permanent* mastery blocker. Exclusion still outranks
  it (an excluded objective is expected to have untargeted criteria). The publish 409 gained a
  per-objective `reason` (`no_exercises` / `untargeted_criteria`) and `module_id`.
- **`ObjectiveCoverage.needs_attention` removed** from `course_repository.py`: the blocking rule now
  needs mastery criteria, which that dataclass does not carry, so keeping a property with the old
  half-rule under the old name was a drift trap. `_coverage_entry` in `course/routes.py` owns it.
- **Readiness labels**: "Needs attention" → **"No exercises"**; new "Partly covered — <exercises>"
  in amber. The header badge is now **module**-scoped ("Module ready" / "Module not ready") — it
  previously read course-wide `coverage.ready` directly under a module-scoped heading, so a clean
  module could show "Not ready".
- **Publish button** stays disabled when the course isn't ready (unchanged by request), but its
  tooltip now names the modules holding it up instead of restating the rule.
- **Module readiness dot** is a sized 14px circle instead of a 10px `●` glyph (~5px of ink).

Behaviour deliberately left alone: a run already published stays published when a module with
blocking issues is added afterwards (only **Re-publish** is blocked). Note `published` gates very
little — its one consumer is `_resolve_course_run_slug`, which uses it to pick which run to show a
student with no evidence yet; content visibility runs off per-item availability windows.

Also verified: **objectives with no module cannot exist** (`module_id` is `NOT NULL`, the create
route requires it, candidate approval 400s without one, import KeyErrors, module deletion deletes
its objectives). The view's synthetic "Unassigned objectives" group is therefore unreachable — left
in place, but a candidate for removal along with the `module_id: number | null` frontend type.

Backend `pytest` green (2173 passed; the one `test_lti_routes` teardown error is a pre-existing
Docker container-cleanup flake). Frontend suite green (1428 tests), `tsc --noEmit` and lint clean.

## ✅ Candidate objectives: scope "Other findings" to the module and collapse it (2026-07-25)

The Candidate Objectives tab is module-scoped everywhere except its trailing "Other findings"
block, which listed the reconciliation findings for the *whole course run* — so a manager working
Week 1 saw orphaned findings from every other module's extraction. Frontend only; the backend
already scopes findings by module (`GET /courses/{slug}/objective-candidates/findings?module_id=`),
but the view fetches them course-wide once per course load, so the fix is a client-side derivation
rather than a refetch on every module click.

- **New `moduleFindings` memo** in `CourseConfigView`. Findings carry the `audit_log_id` of the
  extraction run they came from, and an extraction run is per-module, so the memo builds the set of
  audit-log ids belonging to the selected module's candidates (**any status** — a finding still
  applies after its candidate is approved or rejected) and filters findings to that set. This
  mirrors exactly what the backend's `module_id` query param does.
- **Both consumers now use it**: the per-candidate `ReconciliationBadge` list (previously matched
  `unified_slug` against the course-wide pool, so a slug shared across modules could pull in a
  foreign module's badge) and the "Other findings" orphan block.
- **"Other findings" is a `<details>`**, collapsed by default, with the orphan count as a chip in
  the summary — same `<details>/<summary>` pattern as the must-cover `SeedEditor` above it.

Two new tests in `CourseConfigView.test.tsx` cover the module scoping (findings follow the module
selection) and the empty case (the block disappears entirely when the module has no orphans). Full
frontend suite green (1425 tests), `tsc --noEmit` clean.

## ✅ Why-use-MIRA chatbot scene: hold the scroll, proceed on click (2026-07-25)

Two fixes to the prologue's "generic chatbot" scene, both about not snatching the answer away
from a visitor who is still reading it. Frontend only.

- **The landing answer no longer moves the viewport.** `TourChatbotView` drove `MessageList` in
  `stickToBottom` mode, so the moment the wall-of-text answer landed the view snapped to its
  bottom — past the end of the prompt *and* the start of the reply. New `holdScroll` prop on
  `MessageList` (takes precedence over `stickToBottom`): the effect returns before anchoring,
  tail-runway reservation, and bottom-chasing, so nothing but the reader moves the scroll. The
  chatbot view is its only caller; live sessions and the other tour views are untouched.
- **The reflection modal is now visitor-triggered.** `why-chatbot` used to advance on playback
  completion after a 5 s hold, dropping *"So… did you learn it?"* over the answer. New
  `{ on: 'proceed' }` advance kind: `TourController` renders a **Proceed** chip beside the Exit
  chip (both now in a `.tour-chip-row` corner rail) and the step highlights it via
  `data-tour-id="tour-proceed"`, so the usual spotlight ring draws the eye. The script's trailing
  pause is gone and the view no longer passes `onDone`, so the scene simply stops on the answer.
- **Spotlight callouts flip above a target with no room below.** The "Click here to continue"
  callout was hard-coded to `holeBottom + 8`; on a chip pinned 20 px from the bottom of the window
  that put it off-screen. `TourSpotlight` now measures the callout's height alongside its width
  and places it above the ring when it doesn't fit beneath.

Full frontend suite green (1423 tests), `tsc --noEmit` clean.

## ✅ Approved-objective row layout + remove slugs from the manager UI (2026-07-24)

Two UI fixes. Frontend only — no backend change was needed (see below).

- **Approved objectives rows no longer squeeze the name.** Every child of `.record-row` was
  `flex: 0 1 auto`, so once the chips/buttons overflowed, the label button — the only item that
  could shrink meaningfully — collapsed to its `min-content` width and wrapped one or two words
  per line. The row is now `[Edit objective] [caret + ● + label] [id] [×]`: Edit leads (so the
  edit buttons form a single left column down the list), the label button is `flex: 1 1 auto;
  min-width: 0`, and the chips/buttons are pinned `flex: 0 0 auto; white-space: nowrap`.
- **Targeting glyph is 1.5× larger** (`.criterion-target__glyph` `0.85em` → `1.28em`), applied
  everywhere the indicator is used — the course-config panel and the exercise-authoring objective
  picker encode the same state, so they stay identical. `.criterion-target` switched to
  `align-items: center`; at the larger size a baseline-aligned disc rides high.
- **Slugs removed from the manager UI.** Slugs are *not* dead data — they're REST path segments,
  the identifier exercises store their objective targeting under (`objective_ids_json` holds
  slugs), the LLM-facing id in the summarizer/indexing/digest pipelines, and course-package
  identity. What went was their *display*: the `slug:` chips (objectives, materials, assignments,
  modules, course summary, coverage panel, visibility/mentor-preview debug panels), all eight
  "URL slug: `…`" previews under the create forms, and the `(slug)` parenthetical in the summary
  detail modal. Slug→label/title swaps where the slug was the only name shown: ReportingView's
  eight "Objective" columns (via a new `displayObjectiveName` in `reporting/shared.tsx`), the
  exercise-card `Objectives:` line, the digest `assesses:` line, summary/span source material, and
  the force-reindex confirmation. New `objectiveLabelBySlug` / `materialTitleBySlug` memos do the
  resolution; `ExerciseConfigView` keeps `filterObjectives` from the course detail it already
  fetches for the list filter (no extra request).
- **Kept deliberately:** the editable objective/candidate/exercise slug fields — the backend
  returns *"Objective slug already exists. Rename to a unique slug."* (409), so removing them
  would leave a manager unable to resolve a collision — and CoursePackagesView, where the slug
  *is* the package's identity.

No backend change: `_objective_identity` already puts `objective_label` on every analytics row
that the UI renders, and `per_exercise_criteria`'s slug was never displayed.

Full frontend suite green (1416 tests); backend unchanged and green apart from the known
`test_lti_routes` Docker-teardown flake.

Two follow-ups after the user checked the rendered page:

- **The row fix alone did not unwrap the name.** `.record-row__expand > span` was a bare selector
  written for the disclosure caret, but `TargetingIndicator`'s wrapper is a sibling span inside the
  same button — so the name carried `width: 1ch` and only stayed legible because `min-width: auto`
  floors a flex item at its longest word. That floor *was* the wrap. Widening the row moved
  `id`/`×` right but could not help an element whose width was specified. The caret now carries
  `.record-row__caret` and the rule targets it. The leaked `font-size: 11px` was also what the
  glyph sized its `em` against, so `.record-row__expand` pins `13px` (matching `.record-row
  strong`) to keep the glyph consistent with the criteria list.
- **`practice_excluded` objectives showed a red empty circle** — a coverage gap indistinguishable
  from a real one, though nothing is *meant* to target them. Pre-existing (the targeting lib was
  untouched by this work); the bigger glyph just made it visible. `TargetingState` gained
  `excluded`: a muted dash, deliberately off the filled/half/empty ramp because it answers a
  different question. Threaded via an optional 4th arg on `objectiveTargetingState`/`criterionState`
  through the objective rows, their criteria, and the exercise-authoring picker.

## ✅ Module-review quality pass: practice-excluded scoping, review clarity, sandbox snapshot (2026-07-24)

Eight changes prompted by review of a test module (`.scratch/db_backup.sqlite`). Confirmed first
that completion targeting (`completion_criterion_uids`) drives only exercise *completion*, never
mastery scoring — the AI reviewer had hallucinated a "won't be credited" wiring gap. Grouped commits:

- **practice_excluded is now honored as "reference-only" everywhere.** (1) Summarizer
  `_tiered_objectives_for_exercise` no longer pulls practice-excluded objectives into an exercise's
  *secondary* evidence scope — previously a student could accrue mastery/misconception events for a
  taught-but-not-assessed topic. (2) Module-review `criterion_lint` skips excluded objectives
  (their `material_support` check still runs — indexed material support is why they're kept).
  (3) Mentor `get_objectives_overview` now returns a separate `reference_topics` bucket
  (`build_reference_topics`) so the mentor can advise on excluded topics without recommending them.
- **AI review clarity.** `review_exercise_evidence.md` gained a "completion is a separate axis"
  section (stop the hallucinated scoring claims) and an audience/style section (write for managers;
  criterion labels not `crit_<hash>` in prose; no internal field names). `verb_evidence_standards.md`
  now distinguishes a persona *hint* (student still authors → full credit) from the persona
  *supplying the answer* (copy/echo → capped) — the `ls`-nudge judgment call.
- **UID→label safety net.** `_substitute_criterion_labels` rewrites any raw `crit_<hash>` the model
  still leaks in `explanation`/`proposed_resolution` into the quoted label (run-wide map from
  `_ReviewContext.criterion_label_by_uid`); unknown uids left untouched.
- **New `dangling_reference` deterministic check.** Flags exercises whose targeting/completion JSON
  points at deleted objectives or regenerated criterion uids (silently filtered everywhere else),
  and completion criteria the exercise doesn't target. No auto-fix: stripping a stale uid from a
  per-objective subset can flip `[stale]`→`[]` = "all criteria" and silently widen scope.
- **New `sandbox_setup` check + AI sandbox snapshot.** `ModuleReviewService` now takes a `runner` +
  `file_store` (wired after the runner in `server.py`). Per exercise with a before-script/data files,
  it mounts data + runs the before-script once (`_sandbox_snapshot`, reusing the live-session runner
  path and the existing `SETUP_FAILED_MARKER`), emits a high finding if setup fails, and feeds the
  resulting file tree + `before_script` + filenames into the `review_exercise_evidence` input so the
  reviewer can catch description/data mismatches. Snapshot cached on `_ReviewContext` (run once,
  reused by the AI check). Export order + frontend check chips updated for both new checks.

All backend + frontend module-review/summarizer/mentor tests pass (one unrelated Docker-teardown
flake in `test_lti_routes` passes in isolation).

## ✅ Fix module-review crash on NULL exercise_uid + de-duplicate lint "proposed resolution" (2026-07-23)

A module review crashed with `TypeError: sequence item 0: expected str instance, NoneType found`
in `compute_fingerprint`. Root cause was a data defect, not a fingerprint bug: `exercises.exercise_uid`
is nullable and the manager create route (`create_exercise`) never assigned one, so UI-created
exercises had `exercise_uid = NULL`. The review pipeline keys suppressions, one-click fixes, audit
entity ids, and display refs on that uid, so a NULL crashed the fingerprint (and silently broke
suppression/fixes even when it didn't crash).

- **Guarantee every exercise has a uid.** `ExerciseRepository.create()` now mints
  `exercise_{uuid4().hex}` when none is passed (imports still supply their own); `create_user_exercise`
  now sets one too. Added `new_exercise_uid()` helper.
- **Backfill legacy rows.** `SqliteRepository._backfill_exercise_uids()` (run in `_post_connect_setup`)
  assigns a uid to any existing `exercise_uid IS NULL` row.
- **Fail loud, not cryptic.** `compute_fingerprint` now raises a clear `ValueError` on a `None` uid
  instead of blowing up inside `sorted`/`join`.
- **Lint "proposed resolution" de-dup.** Several deterministic lints passed the same text as both
  `explanation` and `proposed_resolution`, so the panel rendered the identical paragraph twice. Added
  an equality guard in `_emit` (nulls `proposed_resolution` when it equals the explanation) and dropped
  the duplicating passes at the objective-lint, fix-less criterion-lint, and verb_kind_fit sites.
  Resolutions that add information (one-click fixes, orphan/coverage guidance) are unchanged. Did not
  delegate these to the AI review — the deterministic messages already state the fix; AI-authored
  resolutions stay confined to the `exercise_evidence` finding.

Also confirmed (no change needed): every pipeline LLM worker already stashes the raw response body
before parsing and persists it to the audit log on both `ValidationError` and generic failure
(summarizer, assignment digest, material indexing, objective extraction, module review) — the
crash above was post-parse, so its body was already captured in a `status="succeeded"` audit row.

Tests: fingerprint None-uid guard; create auto-assigns/keeps/uniquifies uid + create_user_exercise
uid; verb_kind_fit and compound-lint findings carry no duplicate `proposed_resolution`. Full backend
suite green (one unrelated pre-existing Docker-teardown flake in `test_lti_routes.py`).

## ✅ Exercise-config form stashes unsaved edits per-exercise, offers restore on reopen (2026-07-23)

A manager reported losing a manager prompt they'd written for a pair-coding exercise after editing
a targeted learning objective — the prompt appeared erased. (The DB copy was unrecoverable: no
backup, WAL, or audit record held it.) Hardened the existing localStorage form-snapshot in
`ExerciseConfigView` into a genuine loss-prevention stash so unsaved work survives interruptions
(reload, navigate-away to a test session, idle logout — `clearToken` already leaves the stash key
alone).

Changes (all client-side, no schema/backend):
- **Per-exercise keying.** Replaced the single-slot `mira:exercise-config-form:v2` snapshot with a
  per-form store: each form under `…:v3:entry:<id|'new'>` plus a tiny `…:v3:active` pointer naming
  the form open at the last write (drives navigate-away auto-restore). Editing one exercise no
  longer clobbers another's unsaved stash. Per-form keys also keep the hot path (persist on every
  keystroke) a single small write, not a read-modify-write of one big blob.
- **Stop clearing on open.** `openEdit` no longer discards the stash. Reopening an exercise that has
  an unresolved stash shows a non-destructive banner ("You have unsaved changes… the saved version
  is shown below") with **Restore unsaved changes** / **Discard**. The snapshot effect is suspended
  while the offer is pending so loading the server copy can't overwrite the stash first.
- **Clear only on resolution.** The stash is dropped on successful save, explicit Cancel, and
  explicit Discard. A fresh "New exercise" drops the `'new'` stash.
- Tracks `editBaseUpdatedAt` (the exercise version the edit branched from) in each entry for the
  banner's age line.

Tests: 5 new (`ExerciseConfigView — unsaved-changes stash`): restore-on-reopen (+ proves the server
load doesn't clobber the offered stash), discard, navigate-away auto-restore without banner,
per-exercise isolation, save clears the stash. Added a file-level `beforeEach(localStorage.clear())`
since forms now auto-restore across mounts (would otherwise bleed between tests). Typecheck clean.
Note: two broken-code CodeMirror tests flake at the 5s default timeout under full-suite contention —
**pre-existing** (confirmed the same timeout on `main` via stash), unrelated to this change; they
pass comfortably (3.3–3.8s) when the file runs alone.

## ✅ "Run hidden tests" diagnostic now mounts saved-exercise data files (2026-07-22)

A manager uploaded data files to a pair-coding exercise and used **Run hidden tests** (the control
the field help points to for verifying a setup script end to end) to confirm the files loaded — but
got file-not-found, even after saving. Traced to the diagnostic's endpoint:

- The pair-coding **Run hidden tests** button posts to `/exercises/debug/hidden-tests`, the *ad-hoc*
  endpoint `debug_hidden_tests_adhoc`, which never accepted an exercise id and called
  `_run_hidden_tests_debug` with `exercise=None`. `build_run_kwargs(None, …)` returns no
  `data_files`, so `/sandbox/data` was empty regardless of save state. (The sibling
  **predict-run-snippet** diagnostic already forwarded `exercise_id` and mounted files correctly;
  the live pair-coder path and saved-exercise `/{id}/debug/hidden-tests` also mount them.)

Fix mirrors the snippet path: `AdhocHiddenTestsDebugBody` gains an optional `exercise_id`;
`debug_hidden_tests_adhoc` looks the exercise up (404 if unknown) and threads it into
`_run_hidden_tests_debug` so its files + resource overrides mount while the editor's `before_script`
still wins. Frontend `runHiddenTestsDebug` sends `exercise_id: editingId` when editing a saved
exercise (omitted while creating). Data-files help text now notes the exercise must be saved (and
files uploaded) before they're available to the diagnostics.

Confirmed data-file mounting is safe from `rm`: files are **copied** into the container's writable
overlay via `put_archive` (mode 0o666), not bind-mounted; the container is destroyed after every
single run, so setup/student `rm`/overwrite only touches the throwaway copy — the canonical host
file is never affected.

Tests: 3 new backend (ad-hoc mounts saved-exercise files with `exercise_id`; mounts none without
it; 404 on unknown id) + 2 frontend assertions (`exercise_id` present when editing, absent when
creating). Full backend suite green (2154 passed; one unrelated flaky LTI teardown error that
passes in isolation); frontend config + data-files suites green; frontend build clean.

## ✅ Bash exercises with no starter code ran as Python (2026-07-22)

A pair-coding exercise configured as Bash executed the student's code through `python3` and
reported a syntax error. Traced from a live test session (`pair-SAP-_hS16P_QNheCV4d4hg`, exercise
11 — the test draft of `storing-and-organizing-command-outputs`): the exercise row said
`starter_code_language = 'bash'`, but the session's `code_snapshot_language` was `python`.

Root cause was a two-part chain, both parts of which are now fixed:

- **The editor language only ever arrives via `code_update`,** and `on_join` in
  [chat_service.py](backend/src/mira/orchestration/chat_service.py#L497-L517) guarded that branch
  on `exercise.starter_code` being non-empty. With a blank starter no message was sent, so the
  client kept its hardcoded `useState<Language>('python')` default
  ([PairCodingView.tsx:101](frontend/src/views/PairCodingView.tsx#L101)). The guard is now
  `elif exercise:`, sending `starter_code or ""` — the message exists to carry the language, not
  just the code.
- **`on_run_code` trusted the client's `language` field verbatim,** so the stale `python` was
  passed straight to the runner and persisted as the session snapshot (making it sticky across
  reconnects). New `_run_language` helper resolves it from the exercise instead; the client's value
  is a hint, used only when the session has no exercise (code playground) or the exercise declares
  no language. This also closes the hole for a non-UI WebSocket client.

Only exercises 10/11 were affected — every other Bash exercise in the dev DB has starter code, so
the first branch masked the second. No DB edits were made.

Tests: 3 new backend tests (blank-starter join emits bash + `solution.sh`; blank-starter join
defaults to python; run overrides a mismatched client language) plus 2 regression guards for the
fallback paths. One existing test asserted the old "no `code_update` when starter is None"
behavior and was rewritten. Backend 2151 passed; frontend 1404 passed (unchanged — the client
already reacted to `code_update` correctly). The pre-existing `test_lti_routes` Docker teardown
error reproduces on a stashed tree.

## ✅ Exercise "About" modal renders its description as markdown (2026-07-22)

The About modal dumped the raw description into a single `<p>`, so a manager writing anything
structured — steps, a code sample, headings — got one unstyled run-on paragraph. The authoring
field was already a `<textarea>`, so the newlines existed; only the render discarded them.

- **New shared [ExerciseDescriptionModal.tsx](frontend/src/components/ExerciseDescriptionModal.tsx)**
  rendering through the existing `renderMarkdown` (marked + DOMPurify) used by help and chat, so
  descriptions inherit the same sanitization and link handling rather than a second markdown path.
- **Replaced four byte-identical copies** of the inline modal in [BrokenCodeView.tsx](frontend/src/views/BrokenCodeView.tsx),
  [OfficeHoursView.tsx](frontend/src/views/OfficeHoursView.tsx), [PairCodingView.tsx](frontend/src/views/PairCodingView.tsx)
  and [PredictRunView.tsx](frontend/src/views/PredictRunView.tsx); each view's now-unused
  `useBackdropClose` wiring went with them (the hook moved inside the component).
- **Code fences, blockquotes and `hr` added to `.help-content`** in [help.css](frontend/src/styles/help.css) —
  it styled inline `code` but never `pre`, so a fence would previously have rendered with
  inline-code chrome around the whole block. Benefits the help page and modal too.
- **Told managers the capability exists** via a `HelpIcon` on the Description field in
  [ExerciseConfigView.tsx](frontend/src/views/ExerciseConfigView.tsx) — the feature is invisible
  otherwise. This changed the field's accessible name to "Description Help", so one existing
  `getByLabelText(/^description$/i)` query was relaxed to `/^description/i`.

Tests: 9 new component tests (headings, lists, fences, inline spans, script-tag sanitization,
close/backdrop behavior) plus an OfficeHoursView integration test asserting the markdown reaches
the live modal. Full frontend suite 1404 passed; `tsc -b` clean; lint unchanged from baseline
(35 pre-existing problems, verified against a stashed tree).

## ✅ Lint verb/label conflicts for vocabulary verbs, not just the literal case (2026-07-22)

Follow-up to the autoselection fix below: with the editor no longer *creating* mismatches, the
existing ones still needed catching, and module review couldn't see them. Deterministic lint —
no LLM pass; the LLM's judgement here would be redundant with `infer_verb`.

- **New `verb_label_conflict` warning** in [criterion_lint.py](backend/src/mira/course/criterion_lint.py).
  `verb_label_mismatch` was gated on `verb == LITERAL_VERB`, so `states_defines` against a label
  reading "Student predicts…" produced nothing. Fires only when the label leads with a
  *recognised* verb of a different class — an unrecognised lead infers `literal` and says nothing
  about intent, so inference's conservatism is preserved and the check stays high-precision.
- **Wired to the existing `set_criterion_verb` one-click fix**, which required relaxing its
  precondition ([module_review_fixes.py](backend/src/mira/course/module_review_fixes.py)) from
  "verb is still `literal`" to "verb is unchanged from the snapshot". Written as
  `normalize_verb(payload.get("expected_verb"))`, so a legacy payload with no `expected_verb`
  normalizes to `literal` and reproduces the old precondition byte-for-byte.
- **Distinct code, not a reuse of `verb_label_mismatch`**, because the suppression fingerprint is
  `(check_code, uids, salient=warning_code)` and criterion_uid survives edits — sharing the code
  would let an accepted literal-mismatch finding mask a later conflict on the same criterion.
- Manager-facing rule documented in [authoring-learning-objectives.md](docs/authoring-learning-objectives.md).

Tests: 5 lint cases (including precedence over `internal_state_verb` and the no-inferrable-lead
non-firing case), 2 fix-precondition cases, 1 review-service case asserting the fix payload
snapshots the real verb. Full backend suite 2147 passed (the `test_lti_routes` teardown ERROR is
pre-existing — reproduced on a stashed tree).

## ✅ Criterion verb re-infers when a label edit rewrites the main verb (2026-07-22)

Reported from testing: replacing the main verb of an approved objective's mastery criterion left
the Verb select on its old value, so the written criterion and the structured verb silently
diverged.

Cause was the "manual override" guard shared by both criterion editors in
[CourseConfigView.tsx](frontend/src/views/CourseConfigView.tsx): it re-inferred only while the
stored verb still equalled `inferVerb(oldLabel)`. That holds for a criterion typed from empty
(hence authoring *feels* automatic) but rarely for one whose verb came from the extraction
pipeline or a manager's pick — so for existing criteria the guard was effectively always off.

Replaced with `syncVerbToLabel(prevLabel, prevVerb, nextLabel)` in
[verbs.ts](frontend/src/lib/verbs.ts), which keys off the **inference delta**: if the label edit
moves `inferVerb`, adopt the new class; otherwise keep the stored verb (normalized). Strictly
supersedes the old rule — rewording still preserves a deliberate override, and per-keystroke
application is safe because mid-edit states that infer nothing just hold the current verb. Wired
into both the `CriterionEditor` (approved-objective create + edit) and the candidate criterion
edit row.

Tests: 6 new unit tests + a component test that reproduced the reported bug (stored
`states_defines`, label rewritten to "Predicts…", asserts both the select and the PUT body).
Full frontend suite 1394 passed; `tsc --noEmit` clean.

## ✅ Manager exercise cards tile and slim down; form actions repeat at the top (2026-07-22)

Exercise-authoring UI pass in [ExerciseConfigView.tsx](frontend/src/views/ExerciseConfigView.tsx)
and [exercise-config.css](frontend/src/styles/exercise-config.css):

- **Card slimmed to title + status + objectives + Edit/Test/Delete.** Dropped description,
  availability window, `Completion:` (the task-framing text — the thing that prompted this),
  hidden-tests note, personas and mode. Those belong in the editor, not the browse view.
- **Cards tile horizontally.** `.exercise-list` is now `repeat(auto-fill, minmax(260px, 1fr))`,
  matching the student `.card-grid`; the card is a flex column with `margin-top: auto` on the
  actions so buttons line up across a row of unequal-height tiles.
- **Save / Test exercise / Cancel repeated beside the form heading** (`.exercise-form__header`,
  `data-testid="form-header-actions"`) so a long form doesn't have to be scrolled to act on.
  The three buttons are shared React elements used by both rows, so they can't drift. "Draft
  with AI" stays at the foot only. ~23 test queries moved to `getAllByRole(...)[0]` now that the
  names are no longer unique.
- **Help text for the two persona-input fields rewritten around WHAT vs HOW.** Confirmed against
  the backend: `completion_criteria` ("Task framing for the persona") reaches the persona as a
  `Completion criteria:` line inside `<exercise_instructions>` ([prompt_context.py](backend/src/mira/orchestration/prompt_context.py)
  `criteria_block`) **and** reaches the grader as a top-level summarizer context key that drives
  `exercise_outcome` — unless ticked completion criteria override it deterministically
  ([summarizer.py](backend/src/mira/summarization/summarizer.py) `_apply_criterion_linked_completion`).
  `manager_prompt` only ever reaches the persona. The old framing help ("does NOT affect mastery
  scoring") was true but made the field sound inert; it now states the completion role and the
  precedence.

Tests: 3 new (card contents, header actions present, top Cancel closes the form). Full frontend
suite 1387 passed.

## ✅ Completion is per-attempt: session-scope the criterion rule, add the targeted-criteria fallback (2026-07-21)

Follow-up to the two-dot commit below, driven by Alan's question: should the assessed dot fill if
session 1 hit criterion A and session 2 hit B?

Investigation found the four completion paths **disagreed on scope**. Hidden tests
(`list_hidden_test_runs(conv_id=...)`), predict-run (this session's transcript) and TA topics
(this session's extraction) were all session-scoped; only `_apply_criterion_linked_completion` was
cumulative across `(user, exercise)`. So the A-then-B case filled the dot for criterion-linked
exercises and not for the other three.

Decision (Alan): completion means "did the whole thing in one attempt". Cumulative scoring lets a
student ratchet across sloppy attempts without ever demonstrating command in one sitting, and the
expected loop is attempt → find the weak spot → review → retry properly. Note an attempt is a
*conversation*: leaving and returning resumes the same conv, so only an explicit Restart
Conversation (or a version bump) starts a new one.

- `_apply_criterion_linked_completion` now reads `list_events(conv_id=conv_id)` — earlier passes
  over the same growing conversation still accumulate (incremental re-summarisation is one
  attempt); earlier *attempts* do not. **This changes manager analytics completion counts**:
  previously-completed exercises can flip back.
- `completion_summary` rewritten to match: latest-attempt scoping (popup-mentor evidence excluded
  so it can't be mistaken for the latest attempt), plus a TA roll-up across topic sessions — an
  office-hours session covers one topic, so no single session can complete a multi-topic exercise.
  Mirrors what `aggregate_state` does on the student-side axis.
- **Targeted-criteria fallback**: exercises that configure no completion definition now roll up the
  criteria their primary objectives target, instead of reporting `not_applicable`. Precedence:
  ticked criteria → per-kind signal → targeted criteria → nothing. Correction to the earlier entry
  — broken_code is *not* affected, the create route requires `hidden_tests` for that kind
  ([routes.py](backend/src/mira/exercise/routes.py) `create_exercise`); the real gap is
  **pair_coding without hidden tests**. `not_applicable` now means custom/mentor-created exercises
  with no objectives at all.
- **Session Summary** on every card's menu (`latest_conv_id` on the list item → `EvidenceModal`
  with `source="self"`, summary tab). The existing Session Debrief stays TA-only; its content is
  already deterministic (no LLM), and the summary's "Exercise Outcome / Rationale" section already
  carries the sentence explaining a partial dot, so no new pipeline output was added.

Tests: 27 pure-function (rewritten), 8 route, 2 new pipeline scoping tests, 3 new list-view tests.
Full suites green (backend 2140, frontend 1384, tsc clean). Still not eyeballed in a browser.

## ✅ Split the exercise-card completion signal into two dots: student claim vs assessed criteria (2026-07-21)

Investigation first (Alan's question): were the student's "I'm finished" choice and the
summarizer's completion verdict competing over one badge? **They weren't — one of them was
invisible.** The card badge rendered only `aggregate_state`, whose inputs are all student-side
(`manual_status` from the Set Status menu wins outright, else the session-written `status` that
`end_session` sets from the leave modal). The summarizer's `exercise_outcome` was persisted into
evidence `source_json` and read *only* by manager analytics — nothing student-facing touched it.

Also confirmed: completion criteria are **not** assessed for every exercise. Four separate paths
(`_normalize_ta_topic_completion`, `_normalize_exercise_outcome_by_kind`,
`_normalize_predict_run_completion`, `_apply_criterion_linked_completion`), each with its own
gate — a pair_coding exercise with no hidden tests and no ticked criteria has only the extractor's
unanchored narrative verdict.

Built the two-signal indicator:

- `state_aggregation.completion_summary()` — new pure roll-up of the assessed axis, mirroring the
  summarizer's precedence (criterion-linked first, since it runs last there and wins; then the
  per-kind signal read back from the persisted `exercise_outcome`). Yields
  `not_applicable | none | partial | met` + met/total counts. Exercises with no completion
  definition report `not_applicable`, never "unmet" — an always-empty dot would read as failure.
- `GET /exercises/student-list` gains a `completion` field. One batched events query per request
  plus a shared uid→criterion cache, not a query per card.
- `ProgressDots` replaces the single text badge: self dot (accent) = the student's claim, criteria
  dot (success + target ring) = the assessed verdict, shared empty/half/full geometry, per-dot
  aria-label and hover title. The target ring means colour is never the only difference.

Tests: 17 pure-function + 5 route + 9 component + 4 updated list-view. Full suites green
(backend 2126, frontend 1381). Not yet eyeballed in a browser.

**Still open** (found during the investigation, not fixed here): `manual_status` is sticky and
un-clearable from the UI — once a student picks any Set Status option the badge freezes forever,
since `aggregate_state` always prefers it and the menu offers no "Auto" item. The PATCH route
already accepts `manual_status: null`.

## ✅ Summarizer prompt: operational rewrite of the incremental "do not re-emit" rules (2026-07-21)

Closes the last defect the summarizer eval could measure. On incremental passes (non-empty
`prior_events`), both models re-emitted evidence for criteria earlier passes had already recorded
(3/3 Sonnet runs even after the attribution fixes) — inflationary duplicate events on the
timeline. Root cause: the always-on "emit one evidence item per criterion the session speaks to"
rule out-shouted the descriptive "focus on net-new signal" guidance, and prior events carry no
criterion ids to make the linkage obvious.

Fix (`extract_learning_evidence.md`, inside the `<!--section:prior_events-->` block only — zero
blast radius on non-incremental runs, the section isn't rendered there): replaced the descriptive
bullets with a per-criterion procedure — match prior events by excerpt/interpretation; already
covered with nothing later → **emit no item** (explicit override of the one-item-per-criterion
rule); covered but a later turn adds signal → emit citing only the new turn; uncovered → normal.

Verified: 3/3 Sonnet S2 runs clean (was 3/3 violated) with **no over-suppression** — every run
still emitted exactly the net-new items (correction `mastered`, endorsement cap + ledger entry).
The eval dataset now scores Sonnet + current prompt at **zero violations across all eight cells**.

## ✅ Summarizer prompt: close the two Sonnet edge quirks; Sonnet confirmed as summarizer floor (2026-07-21)

Follow-up to the attribution-rules commit below. Decision (Alan): **Haiku is dropped for
summarization** — its post-fix residuals (echo still credited `mastered` 8/10, endorsed claims
still given criterion credit 5/10 even while ledgering the misconception) are disqualifying for a
product that shows students per-criterion mastery. Since the summarizer follows the deployment-wide
tier, this means the `fast` tier is not safe where mastery scores are surfaced; `balanced` is the
floor. (Thinking on Anthropic models is unsupported in MIRA and was explicitly not tested.)

Two one-line clarifications added to `extract_learning_evidence.md` for the 1-in-10 Sonnet quirks
(never `misconception` as a criterion status; never a ledger item explaining an omission), then a
28-call Sonnet-only sweep across all eight eval cells: **0 violations in A/B/C/S1** (attribution
fixed, both quirks gone, no regressions, every ledger exactly as expected). The only remaining
defect is S2's incremental "do not re-emit" rule (3/3) — pre-existing, next candidate fix is the
operational rewrite proposed in `.scratch/haiku-summarizer-eval/PROMPTFIX-FINDINGS.md`.

## ✅ Strengthen summarizer attribution rules: echo cap + endorsement transfer (2026-07-21)

Eval-driven prompt fix to `backend/prompts/pipeline_workers/extract_learning_evidence.md`.
The 56-call summarizer eval (`.scratch/haiku-summarizer-eval/`, gitignored) found two
universal, model-independent failures: bare agreement with a persona claim credited as
`mastered` (26/26 runs), and endorsement of a wrong persona claim never transferring to the
misconception ledger (0/32). Root cause: the attribution rule's direction-neutral "not
evidence **unless** the HUMAN USER explicitly confirms…" clause licenses crediting confirmed
persona statements, and the misconception section's "not AI PERSONA confusion" blocks the
endorsement path.

Fix: new "Responding to AI PERSONA claims" rule block (bare agreement/echo → caps at
`partial`, worked example; endorsement of a wrong claim → ownership transfers, ledger
misconception + capped criterion, worked example; correction → full evidence; silence →
nothing) + an endorsement carve-out on the misconception bullet.

Verified on a 20-call A-cell rerun (results in `.scratch/.../PROMPTFIX-FINDINGS.md`):
endorsement→ledger fixed on both models (Sonnet 10/10, Haiku 8/10, from 0); echo fixed
completely on Sonnet (10/10 clean), only marginally on Haiku (2/10 clean); zero regressions
(correction still credited, ignored-error path still silent, no harshness downgrades).
Remaining Haiku echo failure + two 1/10 Sonnet quirks have proposed next steps (schema-level
`persona_stated_first` forcing + normalizer backstop) in the findings doc. No tests per
policy (prompt template change); the eval harness is the test.

**Confirmed the premise first:** `LLMRequest.reasoning_effort` is read in exactly one place —
`providers/openai_responses.py` (→ `reasoning.effort`). `providers/anthropic.py` never builds a
`thinking` param, and `providers/openai.py` deliberately sends none (the `reasoning_effort="none"`
+ tools combination is a documented dead end). So 1 of 3 providers honoured a control the System
Configuration UI presented as always-live.

Fix: make the capability a **declared, per-provider fact** rather than UI-hardcoded knowledge.

- `LLMProvider.SUPPORTS_REASONING_EFFORT` (`llm/base.py`), default `False`, `True` only on
  `OpenAIResponsesProvider`. Opt-in so a plugin that ignores the field can't misreport.
- Flows through `ProviderInfo` (`llm/registry.py`) → `ProviderInfoResponse` /
  `GET /manager/llm/providers` (`manager/config_routes.py`).
- `SystemConfigView`: when the **drafted** provider (matching how Model quality already previews
  tiers) doesn't support it, the selector renders disabled with a single "Not supported by this
  provider" option, `title="Not supported by this API type"`, an `aria-describedby` hint line
  naming the provider, and a disabled Save button. Switching providers also clears the stale
  effort "Saved." alert.
- **PATCH validation stays provider-blind on purpose**, and the lock never writes to the DB or to
  `effortDraft` — a saved `high` survives a switch to Anthropic and back.

Chose disable-with-explanation over hiding the field (a vanishing setting is its own puzzle) or a
keep-enabled warning (still lets a manager set something inert). Anthropic extended thinking was
scoped out: its thinking blocks would have to survive the persisted tool-cycle replay and the
`cache_control` breakpoints — real regression risk in live personas. Flipping the flag is the only
change needed if that's ever implemented.

TDD: 3 new backend tests (`test_llm_provider_routes.py`: per-provider flag, plugin defaults to
false, effort still writable under an unsupporting provider) + 3 new frontend tests (locked for
anthropic, unlocks on switching to a supporting provider, value preserved round-trip); the two
existing effort tests were updated to draft a supporting provider first. Red first, then green.
Backend 2104 passed (1 pre-existing docker-teardown error in `test_lti_routes.py`, unrelated and
reproducible in isolation); frontend 1370 passed; `tsc --noEmit` clean. Docs updated:
`backend/CLAUDE.md`, `llm_providers/README.md`, `_example_provider.py`.

## ✅ Auto-slug exercises + "Continue Exercise" leave-modal button (2026-07-20)

Two exercise UX tweaks, both frontend-only.

1. **Auto-generated slug.** In `ExerciseConfigView`, the Slug field now auto-fills from the exercise
   Title (via `lib/slugify`) while *creating*, and stops the moment the manager types in the slug
   field themselves (new `slugEdited` state, mirroring the existing `langOverridden` copy-down
   pattern). `openCreate` resets it false; `openEdit` sets it true (an existing exercise keeps its
   stored slug — never auto-derived over); a restored form snapshot leaves it alone. A shared
   `handleTitleChange` drives both the TA and pair/broken/predict title inputs.

2. **"Continue Exercise" button.** `TopBar`'s "Are you finished?" leave-confirmation modal gained a
   third button that just dismisses the modal (`setShowLeaveModal(false)`) and keeps the manager/
   student in the live exercise — previously both existing buttons ("Still in progress" → `onLeave`,
   "I'm finished" → `onEnd`) navigated away, with no pure cancel. `.modal-actions` is a flex row, so
   three buttons lay out fine.

**Slug uniqueness (asked): not enforced in any scope.** The `exercises.slug` column has no `UNIQUE`
constraint (schema.sql line 79 is bare `slug TEXT`), unlike modules/objectives/etc. which are
`UNIQUE(course_run_id, slug)`. `create_exercise`/`update_exercise` validate only title uniqueness
per kind, never slug, and no backend code looks an exercise up by slug (no `get_by_slug`). So today a
duplicate exercise slug — per-module, per-run, or globally — is silently allowed.

TDD: 2 new `TopBar.test.tsx` tests (button present; dismisses without leave/end) + 2 new
`ExerciseConfigView.test.tsx` tests (title→slug autofill; manual slug edit not clobbered). Red first,
then green. Full frontend suite green (1367 passed); `tsc --noEmit` clean.

## ✅ Run sandbox setup scripts under bash instead of sh (2026-07-20)

The optional per-exercise `before_script` (sandbox setup) ran under POSIX `sh` (dash on the
`python:3.12-slim` runner), so authors couldn't use bashisms like brace expansion or arrays when
contriving dummy data. Bash was already installed in the runner image and already the interpreter
for bash student code, so the switch is low-risk. In `execution/docker_runner.py`: the pooled
container command is now `["bash", "/sandbox/run.sh"]`, the setup child is `bash -c '...'`, and the
generated `run.sh` shebangs are `#!/bin/bash`. Both the setup child **and** run.sh had to move
together — bash's `export -p` emits `declare -x` lines that only bash can re-source, and the env
round-trip (`before.sh` exports → `/tmp/.mira_env` → run.sh re-imports before exec'ing the student)
would break under a dash run.sh. Existing sh-only setup scripts keep working (bash is a POSIX
superset).

Help/prompt copy that called the setup language "sh" updated to "bash": the mentor `before_script`
tool description (`tools/mentor.py`), the per-snippet route comment (`exercise/routes.py`), the
coach's setup-context code fence (`chat_service.py`), the exercise authoring guide
(`mentor/mentor_exercise_authoring_guide.md`, both mentions), and the two `ExerciseConfigView.tsx`
HelpIcon blurbs. The setup-script `CodeField`s were already `language="bash"`.

TDD: two new real-Docker behavior tests (`test_before_script_supports_bash_brace_expansion`,
`test_before_script_bash_array_env_propagates_to_student`) — red under sh (dash left the braces
literal and rejected `arr=(...)` with a syntax error), green after. Unit tests in
`test_docker_runner_unit.py` updated to expect `bash`. Full backend suite green (2101 passed; the
lone `test_lti_routes` JWKS error is the same pre-existing cross-test isolation flake — passes in
isolation) and the frontend `ExerciseConfigView`/`CodeField` suites green (69 passed).

## ✅ Scope summarizer TA topics to the session's topic (2026-07-20)

Fixes Bug 1 from `.scratch/haiku-summarizer-eval/BUG-REPORT.md`. Office-hours sessions are
per-topic (`session.topic_uid`), but `_build_learning_evidence_context` fed the extractor **every**
topic on the exercise via `exercise.ta_topics_json` — both in the top-level `ta_topics` list and
inside the `exercise` block. The extractor then evaluated a never-discussed topic's
`expected_answers`, which necessarily came back `incomplete` and dragged a *completed* session to
`in_progress` (and, when the model emitted empty excerpts for the phantom topic, crashed schema
validation). Reproduced model-independently in the eval (Sonnet 4.6 and Haiku both hit it).

Fix (bug report's Option 1 — smallest, removes the crash vector too): new
`Summarizer._scope_ta_topics(topics, topic_uid)` narrows the decoded array to the entry whose
`uid == topic_uid`. `_build_learning_evidence_context` computes the scoped list once and passes it
to **both** the top-level `ta_topics` and `_exercise_context(exercise, ta_topics=...)`, so the model
physically cannot see other topics. Non-office-hours sessions (no `topic_uid`) and a `topic_uid`
that matches nothing (data inconsistency) fall back to the full list — no silent loss of tracking.

Regression test `test_office_hours_payload_scopes_ta_topics_to_session_topic` asserts both payload
copies contain only the session topic and the roll-up reaches `completed`. Full suite green (the one
`test_lti_routes` error is a pre-existing cross-test isolation flake — passes in isolation on clean
main and with this change; unrelated to the summarizer).

Item 2 (Anthropic reasoning-effort gap) backlogged by the user — it is a capability gap, not a bug,
and orthogonal to Bug 1. Full investigation + implementation plan (per-tier-model thinking family
split, MIRA-vs-Anthropic effort vocabulary mismatch, streaming/max_tokens headroom, persona
tools+cache risk, why it was backlogged) written to `.scratch/haiku-summarizer-eval/ITEM-2-PLAN.md`
(gitignored — local working tree only).

## ✅ Status surfaces (alerts/badges/banners/buttons) work on light themes (2026-07-19)

Completes the token work below. The alert block was not an isolated case — a survey found the same
dark-only `fg / bg / border` triple hardcoded in **11 files**: alerts, `.badge--active/draft/
in-progress/finished`, `.btn-danger/in-progress/finished`, manager + student banners, topbar,
login/exercise-config error boxes, course-config criterion-warning boxes, user-management badges.
All rendered dark slabs on the four light themes. 122 usages now go through tokens.

Rather than hand-define 24 more tokens, the `*-bg` / `*-border` values are **derived once** in
`:root` via `color-mix` from the foreground token plus `--surface` (the pattern
`exercise-badge--debrief` already used). Because `--success` and `--surface` are both theme-scoped,
one definition re-resolves per theme.

**Three non-obvious constraints, all found by measuring — re-run the check before changing them:**
1. **12% tint is a ceiling, not taste.** Tinting a surface with its own foreground hue moves the two
   *together* and eats contrast. At 14% the darkest pairings fell under 4.5:1 (43 failures).
2. **Hover cannot add more hue.** The obvious `24%` hover failed nearly everywhere. Hover instead
   re-tints `--surface2`, a neighbouring neutral, keeping hue constant and shifting only luminance.
   (Tinting `--btn-hover` was also tried — it is too far from `--surface` and failed 19 checks.)
3. **Light foregrounds needed darkening** (`#1a7f37`→`#116329`, `#9a6700`→`#845306`,
   `#cf222e`→`#b3202b`, plus new `--info` `#0757ba`). The previous values sat at 4.87–5.36 on plain
   white — no headroom, so *any* tint pushed them under.

Dark `--danger` went `#f85149`→`#ff7b72`, which also removed the need for slate's `--danger`
override. Final: **0 failures** across 8 themes × 4 statuses × 4 surface contexts (plain bg, surface,
tinted bg, hover). Also fixed `chat.css` `.char-counter--limit`, which referenced a `--error` token
that was never defined anywhere.

Not converted on purpose: `code.css` (diff add/del), `terminal.css` (terminal palette) and
`chat.css` link/send-button colours reuse the same hex values for **non-status** meanings.

**Caveat: this is CSS-only, so the test suite cannot catch visual regressions.** Contrast is verified
numerically for every theme, but the 11 files were not each opened in a browser.

## ✅ Define --success / --warning / --danger as real tokens (2026-07-19)

Follow-up to the palette work below, which flagged these as *undefined* tokens used only as CSS
fallbacks. 38 usages across 5 files, and the fallbacks had drifted: success rendered as `#4a4`
(course-config, module-review), `#1a7f37` (reporting) and `#3fb950` (components) depending on the
file; danger as `#d44`, `#f85149`, `#e53e3e`; warning as `#d80`, `#d90`, `#9a6700`.

Because nothing defined the tokens, every site rendered its fallback in **every theme** — so these
colours were theme-invariant. Measured against all 8 theme backgrounds, **15 of 24 combinations
failed WCAG 4.5:1**, including all 12 light-theme ones (`#d90` warning on parchment = 2.27:1).
Defining the tokens per-theme takes that to **0 of 24 failures**.

One usage could not take the shared token. `exercise-list.css` unread badge uses the colour as a
**background behind white text**, the inverse job: `--danger` at `#f85149` leaves white at 3.35:1.
Split into a separate `--danger-solid` (dark `#da3633`, light `#cf222e`) — this also fixes the badge,
whose old `#e53e3e` was already failing at 4.13:1. **If a future status colour is used as a fill
rather than as text, it needs the same treatment; don't point it at `--danger`.**

Slate needed a `--danger` override (`#ed8796`, its existing `--del-text`) — its lighter surfaces put
the default at 4.39:1. All 38 now-dead fallbacks were stripped so the token is the single source of
truth and cannot drift again.

Not changed: `.alert--error/success/info/warning` in `components.css` hardcode both foreground *and*
a dark background (`#1a3a2a` etc.), so they render as dark boxes on the four light themes. Fixing
properly needs paired background tokens — a separate, larger pass.

## ✅ Three-state targeting indicator + CVD-accessible palette (2026-07-19)

Follow-up to the per-criterion coding below. Added a **partial** state (objective covered but some
criteria untargeted) and replaced the red/green palette after measuring it.

**Measurement (scripts kept out of the repo; method recorded here).** Simulated protanopia /
deuteranopia / tritanopia (Viénot, Brettel & Mollon 1999) and scored pairs with CIEDE2000. The old
`#3fb950` vs `#d44` scores **ΔE 2.4 under deuteranopia** (below ~10 = confusable) — the two states
were effectively one color for ~8% of male users. All 56 Okabe-Ito trios were also tested: **none**
clears both CVD separation ≥20 and WCAG contrast ≥3.0 on MIRA's themes. The best trios include
black (contrast 1.1 on `#0d1117`); Okabe-Ito assumes a white plotting background, and MIRA has 4
dark + 4 light themes. More fundamentally *no* three-hue set works — "partial" and "untargeted" are
both long-wavelength and collapse under deuteranopia (best case ΔE 3.3), and the candidates are
near-isoluminant so a lightness ramp can't rescue it either.

**Resolution — redundant encoding (WCAG 1.4.1).** An ordinal glyph is the primary channel and color
reinforces it: `●` targeted / `◐` partial / `○` untargeted. Filled→half→empty is ordinal, so it
survives every CVD type, total achromatopsia, and greyscale printing. **Do not remove the glyph and
leave color alone** — the partial/untargeted pair is not separable by hue.

New `--target-yes` / `--target-partial` / `--target-no` tokens in `tokens.css`, with light-theme
overrides in all four light themes (dark `#58a6ff`/`#d29922`/`#f85149`, light
`#0969da`/`#9a6700`/`#cf222e`). Blue-vs-warm holds at ΔE 24–35 under protan/deutan; contrast is
4.87–7.50 everywhere. Note `--success`/`--danger`/`--warning` are still *undefined* tokens used only
as CSS fallbacks, and disagree across files (success is `#3fb950`, `#4a4`, and `#1a7f37` in three
places) — worth a separate consolidation pass.

New `components/TargetingIndicator.tsx` renders glyph + label + a `visually-hidden` state label
(the glyph is `aria-hidden`, so that text is how the state reaches screen readers; kept terse
because it lands inside the row's accessible name — objective expand-button names are now
"List mutation (partially targeted)"). Also added a `.visually-hidden` utility to `components.css`,
which the codebase lacked. `objectiveTargetingState` rolls criteria up to all/some/none and defends
against a stale criterion subset leaving a "covered" objective with nothing live targeted.

Tests: 11 in `lib/criterionTargeting.test.ts`, 12 in `ObjectivePicker.test.tsx` (incl. glyph
assertions), plus the CourseConfigView panel case. Full suite: 1363 passing.

## ✅ Per-criterion exercise-targeting color coding (2026-07-19)

The exercise-creation objective picker colored *every* criterion of an objective green as soon as
a single criterion was targeted, hiding which criteria still needed an exercise. Coloring is now
per-criterion.

New shared helper `frontend/src/lib/criterionTargeting.ts` (`isCriterionTargeted` +
`criterionTargetingClass` / `criterionTargetingTitle`) derives per-criterion status from the
coverage payload the backend already returns — `covered` plus `untargeted_criteria`. Two backend
conventions it encodes: an *uncovered* objective yields `[]` (so an empty list only means "all
targeted" when covered), and an exercise targeting the whole objective (no criterion subset) also
yields `[]`, which correctly colors every criterion as targeted. **No backend change was needed.**

Applied in two places:
- `components/ObjectivePicker.tsx` — criterion labels wrapped in a colored `<span>`;
  `PickableObjective` gained `untargeted_criteria`, fed from coverage in `ExerciseConfigView`.
- `views/CourseConfigView.tsx` "Approved objectives" panel — expanded criteria now carry the same
  coding, via a new `coverageByObjectiveId` lookup. This was previously the only place to see
  objectives + criteria with no targeting status at all.

Both surfaces set a `title` giving "targeted by an exercise" / "not targeted by any exercises" on
mouseover. Styles are in `styles/components.css` (`.criterion-target--targeted/--untargeted`),
reusing the existing `--success`/`--danger` fallbacks the picker already used.

Tests: `lib/criterionTargeting.test.ts` (helper, incl. both `[]` conventions), 3 new
`ObjectivePicker.test.tsx` cases (mixed / whole-objective / uncovered), and a new
`CourseConfigView.test.tsx` case for the approved-objectives panel. Full suite: 1354 passing.

## ✅ Publish readiness: stop listing each exercise twice per objective (2026-07-19)

Every covered objective in the Publish readiness panel listed its targeting exercises twice
(e.g. `bash-command-structure` → "What is a Bash command, tar bug, tar bug, What is a Bash
command"). Root cause was in `CourseRepository.objective_coverage`: a manager test-run creates a
**test-draft clone** of an exercise (`is_test_draft = 1`, `test_draft_source_id` → the original),
copying its `objective_ids_json`. Coverage filtered archived and user-scoped rows but not test
drafts, so both source and clone were bucketed under the same objective slug. The odd A, B, B, A
ordering came from `list_by_course_run`'s `ORDER BY module_id, slug, id` interleaving the clone
slugs.

Fix: exclude `is_test_draft` rows in `objective_coverage`. Test added in
`tests/test_course_repository.py::test_objective_coverage_ignores_test_draft_clones`.

Same fix applied to `module_review_service._load_context`, which filtered exercises the same way
and also omitted the test-draft check — AI module review was issuing a duplicate
`exercise_evidence` LLM call per test-run exercise. Test:
`tests/test_module_review_service.py::test_exercise_evidence_ignores_test_draft_clones`.

## ✅ Fix remaining chat scroll snapback: spacer collapse clamped scrollTop (2026-07-19)

The earlier `isAtBottom` fix (abs-distance pinned check) was necessary but not sufficient — the
snapback on the AI's first entry persisted. Second root cause in `MessageList.reserveTailSpace`:
it set `spacer.style.minHeight = '0px'` before re-measuring. In a real browser the forced layout
on the following `offsetTop` read shrinks `scrollHeight`, and the browser clamps `scrollTop` down
to the new maximum — dropping the anchored prompt so the content end lands at the viewport
bottom. The clamp also fires a scroll event with the reply end exactly at the fold (distance 0),
which re-marked the reader as pinned, so streaming kept carrying the view at the bottom. jsdom
does no layout, which is why no test caught it.

Fix: never collapse the spacer — its `offsetTop` (top edge) is the content-only end regardless of
its own height, so the runway is now computed and written in a single assignment. Since the turn's
growth exactly offsets the spacer's shrink, `scrollHeight` stays constant while anchored and no
clamp can occur. New regression test emulates browser clamping on every spacer resize (red on old
code → green). Full frontend suite: 99 files / 1346 tests green.


The snippet "test run" ran with no data files, so it would quietly fail for any exercise whose
snippet reads an uploaded file — despite predict-run supporting data files. Fixed by mounting them.

- **Backend.** `PredictRunSnippetDebugBody` gains optional `exercise_id`; when present,
  `debug_predict_run_snippet` loads the exercise (404 if missing) and routes through
  `build_run_kwargs(exercise, file_store)` — the same helper the real run + hidden-tests diagnostic
  use — so uploaded data files and resource overrides are mounted. The editor's per-snippet
  `before_script` still overrides any stored/exercise-level value.
- **Frontend.** `runSnippetDebug` sends `exercise_id: editingId` only when editing a saved exercise
  (omitted while creating, where no files exist yet).

TDD: added backend tests for data-file mounting, editor-`before_script`-wins, and unknown-id 404;
frontend test asserts create-mode omits `exercise_id`. Backend `test_exercise_routes.py` +
`test_predict_run_exercise.py` 95 green; frontend `ExerciseConfigView.test.tsx` 63 green.

## ✅ Per-snippet "test run" diagnostic for Predict & Run (2026-07-19)

Gave predict-run authors a way to confirm a snippet + its setup script behave as expected before
saving — the affordance pair/broken-code already had via "Run hidden tests".

- **Backend.** New manager-only ad-hoc endpoint `POST /exercises/debug/predict-run-snippet`
  (`exercise/routes.py`): runs a single snippet against its own `before_script` in the sandbox
  (mirroring `_handle_predict_run_run`'s setup→snippet path) with no saved exercise required, so it
  works on the editor's unsaved text. Returns `exit_code`/`stdout`/`stderr`/`language` plus a
  `setup_failed` flag (via `is_setup_failure`), with the internal `SETUP_FAILED_MARKER` stripped
  from surfaced output. Validates blank code (422) and language (400).
- **Frontend.** Per-snippet "Test run this snippet" button + raw-output `<dl>` under each snippet in
  the predict-run form (`ExerciseConfigView.tsx`), reusing the `.hidden-tests-debug`/`.debug-details`
  styles. Run state (`snippetRunningIdx`/`snippetResults`/`snippetErrors`) is keyed by snippet index;
  a failed setup script is called out distinctly from a failed snippet.

TDD: 7 backend endpoint tests (output/forwarding/setup-failure/validation/authz) + a frontend test
asserting the editor's snippet+setup are forwarded and output rendered (red → green). Backend
`test_exercise_routes.py` 82 green; frontend `ExerciseConfigView.test.tsx` 63 green.

## ✅ Per-snippet sandbox setup script for Predict & Run (2026-07-19)

Predict-run authors can now contrive the environment each snippet is interpreted against. Each
prediction item carries its own optional `before_script`, run with `sh` inside the sandbox
immediately before *that* snippet's code and independent of every other snippet (unlike the single
exercise-level `before_script` used by pair/broken-code).

- **Backend model.** Added `before_script: str | None` (max 32000) to `PredictionItem`
  (`exercise/routes.py`); `_prediction_items_to_storage` persists it only when non-empty and
  `_prediction_items_from_exercise` reads it back, so it round-trips through
  `prediction_items_json` and the manager list/read responses.
- **Execution.** `_handle_predict_run_run` (`chat_service.py`) now overrides the run kwargs'
  `before_script` with the current item's own value (popping it when the item has none), so each
  snippet runs against its own setup rather than any exercise-level default.
- **Coach context.** `_format_prediction_items` appends the setup script to the persona system
  prompt (never shown to the student) so reconciliation reflects the contrived environment.
- **Frontend.** New per-snippet "Sandbox setup script (optional)" `CodeField` (bash) in the
  predict-run form; `PredictionItemDraft`/`makePredictionItem`, the load-from-exercise,
  load-from-draft, and save-payload mappings all carry `before_script` (saved as `null` when blank).

TDD: added backend round-trip + per-item run-forwarding tests and a frontend save test (red →
green). Shared `FakeRunner` now records run kwargs. Affected suites green; 3 pre-existing
unrelated failures (CLI/LTI/indexing `FakeLLM.current_model`) untouched.

## ✅ Fix predict-run language ignoring the module/section copy-down default (2026-07-19)

New "Predict & Run" exercises always started as Python regardless of the parent module/section
language. Root cause: the copy-down effect in `ExerciseConfigView` only wrote
`pairForm.starter_code_language`, but predict_run stores language *per snippet*
(`predictionItems[].language`), seeded via `makePredictionItem()` (hardcoded `'python'`) in both the
initial state and `openCreate`. Only the "Add Snippet" button already used `resolvedDefaultLanguage`,
so the *first* snippet was always Python. (pair_coding / broken_code were unaffected — they read the
pairForm value the effect maintained.)

- Extended the copy-down `useEffect` to also map `resolvedDefaultLanguage` onto every prediction
  snippet while `editingId === null && !langOverridden` (identity-preserving when already matching).
- The per-snippet Language `<select>` now sets `langOverridden` on change, mirroring the pairForm
  select, so a manual snippet-language choice stops copy-down.

TDD: added a predict-run copy-down test in `ExerciseConfigView.test.tsx` (red → green). Full frontend
suite green (1343).

## ✅ Re-scope OpenAI providers: Responses = real OpenAI, Chat Completions = local-only (2026-07-19)

Split the two OpenAI built-ins by audience so each has one clear, working job. Background: the
Chat Completions provider needed `reasoning_effort="none"` to send tools, but gpt-5.6-terra
*rejects* tools with that setting — a dead end for real OpenAI. The Responses provider was added to
serve real OpenAI; Chat Completions is now scoped to self-hosted / OpenAI-compatible local servers
(Ollama/vLLM/LiteLLM).

- **`providers/openai.py` (Chat Completions) → local-only.** Display name "OpenAI-compatible
  (local / self-hosted)"; `is_configured()` gates on `LOCAL_LLM_BASE_URL` (not a key);
  `create()` reads `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL` / optional `LOCAL_LLM_API_KEY`
  (defaults to a placeholder). Dropped the `reasoning_effort="none"` tool hack entirely and the
  hardcoded gpt-5.6 tier map (empty `MODEL_TIERS` → all tiers fall back to `default_model`).
- **`providers/openai_responses.py` → owns the "OpenAI" name.** Display name changed to "OpenAI"
  (it's the one that actually works against real OpenAI). Given its own explicit gpt-5.6 tier map
  (`luna`/`terra`/`sol`) since it no longer shares `OpenAIProvider`'s (now-empty) map; removed the
  now-unused import.
- Decision: kept Chat Completions as a built-in (not demoted to a plugin skeleton) — it's working
  translation code for a universal wire format; `_example_provider.py` remains the template for
  *non*-OpenAI-compatible APIs. Did **not** add local variants for the Anthropic/Responses shapes
  (Chat Completions already reaches every local server; Anthropic-compat + cache_control is risky).
- Docs: rewrote the provider docstring, README "Do you even need a plugin?" box, `backend/CLAUDE.md`
  provider paragraph, and `.env.example`; added the note that the Responses provider also honors
  `OPENAI_BASE_URL` for a proxy implementing `/v1/responses`.

TDD: inverted the reasoning-effort tests, re-based config tests on `LOCAL_LLM_*`, added a
Responses-named-"OpenAI" routes test. `test_openai_provider` + `test_openai_responses_provider` +
`test_llm_provider_routes` all green (89). Full suite: same 3 pre-existing failures + 1 order-flaky
LTI error as before, all unrelated (confirmed on clean tree via stash).

## ✅ Summarizer gate: total-conversation floor + per-exercise-type thresholds (2026-07-19)

Reworked the min-turns gate in `ChatService.maybe_run_pipeline`
(`backend/src/mira/orchestration/chat_service.py`) so short-but-meaningful sessions aren't dropped
from learning-evidence extraction. Four changes:

1. **Threshold counts the whole conversation, not the delta since the watermark.** Previously the
   floor counted only user turns newer than `last_summarized_message_id`, so a mature session
   summarised at 10 turns that got 2 trailing turns (the highest-signal, post-preamble ones) fell
   under the floor and was silently settled. The "is there anything new at all?" concern is already
   the separate watermark guard; the floor is now purely a warm-up/maturity gate on total user
   turns.
2. **`broken_code` / `predict_run` floor lowered 3 → 1.** These are convergent exercises that reach
   a verifiable correct/incorrect state in one turn, so a fast correct solve is high-value evidence,
   not noise.
3. **`pair_coder` floor set to 2 with a hidden-test completion bypass.** New helper
   `_pair_coding_tests_passed` — if the latest hidden-test run passed, the session is summarised
   regardless of turn count (mirrors the summarizer's `_normalize_exercise_outcome_by_kind` signal).
4. Office-hours/`student` stays at 3; `mentor`=1, `mentor_standalone`/`testout`=2 unchanged.

TDD: 6 new tests in `tests/test_maybe_run_pipeline.py` (total-vs-delta, 1-turn broken_code/
predict_run fire, pair_coder floor + pass/fail bypass). File 23/23 pass; related suites
(pipeline_trigger, backstop_sweep, broken_code, hidden_tests, ws_error_handling) green. Full suite:
3 pre-existing failures + 1 order-flaky LTI error, all unrelated (confirmed on clean tree).

## ✅ Exercise-form review fixes: broken-code manager prompt, test-session description, column layout (2026-07-19)

Three issues found while testing exercises in the manager Exercise Configuration UI:

1. **Broken-code form had no Manager prompt field.** Cause: the `manager_prompt` column is
   repurposed to store the three-field answer key (`composeBrokenCodePrompt`), so the broken-code
   branch rendered the answer-key textareas *instead of* a behavioural-guidance field. Fix: added a
   Manager prompt field that folds into the same column under a `## Manager guidance` header
   (compose/parse extended; the section is appended only when non-empty and parse returns the
   `manager_prompt` key only for broken-code input, so pair/predict forms are untouched). Backward
   compatible with legacy keys. `broken_code_persona.md` framing updated so guidance isn't
   mislabelled purely as answer key.
2. **Description not viewable in tested broken-code exercise.** Finding: every session view already
   has an "About" TopBar button + modal, gated on `routeState.exercise.description`. The student
   launch path carries it (`StudentExerciseResponse.description`); the manager **Test** flow
   (`launchTest`) built a minimal exercise object without it, hiding the button. Fix: pass
   `description` into the broken-code / pair-coding / predict-run test navigations.
3. **Create/edit form was one tall 640px column.** Fix: laid the non-predict body out in two
   `.form-col`s inside a `.form-columns` flex container — `flex: 1 1 320px` + `flex-wrap` +
   `min-width: 0`, `align-items: flex-start`. Columns grow independently (a resized field only
   grows its own column, never reflows across the boundary) and collapse to a single stacked
   column on narrow screens with no horizontal scrollbar. Form `max-width` raised to 1024px.

TDD: updated the broken-code form test + added guidance compose/parse round-trip tests and a
test that the Test flow passes `description`. Full frontend suite 99 files / 1342 tests pass;
tsc clean. **Note: prompt-template edit needs a backend restart to take effect.**

## ✅ Fix chat scroll snapping to bottom when the AI reply arrives (2026-07-19)

Bug: after the send-anchoring change (user message lifted to the top of the viewport), the first
AI entry (tool-use notice or reply) snapped the scroll back to the bottom. Root cause in
`frontend/src/components/chat/MessageList.tsx`: the browser fires a `scroll` event for the
anchoring `scrollIntoView`, and `isAtBottom` used a one-sided check
(`replyBottom - viewportBottom <= 40`) that is trivially true when the reply's end is far *above*
the fold — so `atBottomRef` flipped back to `true` and the next append ran `scrollToReplyBottom`.
Fix: pinned now means the reply end is *near* the viewport bottom (`Math.abs(...) <= 40`), so the
anchored reader stays put and the reply streams into the reserved runway below their message.

- TDD: new test "stays anchored when a scroll event fires with the reply end above the fold"
  fires the scroll event jsdom never emits for the mocked `scrollIntoView` (this gap is why the
  original tests missed the bug). Red on old code, green after the one-line fix.
- Full frontend suite: 99 files / 1339 tests pass.

## ✅ Private scratchpad field for JSON personas (2026-07-18)

Gave the `student` (office hours) and `pair_coder` navigator personas a private, cross-turn
memory: an optional `scratchpad` string field in their structured-output schemas. Notes written
there are invisible to the human user but replay to the LLM on later turns, so the persona can
e.g. plant a bug deliberately and not "helpfully" fix it next turn. Planned with the user; shape
chosen over a `write_scratchpad` tool (extra full-context round trip per note) because the repo's
`planned_code` field already proved the pattern: raw assistant JSON is persisted verbatim
(`handlers/student.py` / `handlers/pair.py`) and replayed by `_to_llm_history`, while
`_display_content`, `ResponseMessageExtractor` (streaming), and the chat_service transcript all
surface only `response_message`. So the whole change is schemas + prompts + tests — no new
storage, protocol, or frontend work, and the cached prefix stays byte-stable.

- **Schemas**: `personas/student.py` + `personas/pair_coder.py` — `scratchpad` added last
  (after `response_message`, so stream prefix extraction is unaffected) and **optional** (not in
  `required`) to add deliberate-use friction against habitual filling.
- **Prompts**: `student_persona.md` + `pair_coder_nav_persona.md` — use for deliberate choices the
  future self must not undo (planted bugs, roleplayed misconceptions, multi-step plans); keep
  brief; omit most turns; never allude to it in `response_message`. Nav prompt distinguishes it
  from `planned_code` (withheld code vs. free-form strategy).
- **Tests**: schema shape/order/optionality (red→green), plus regression guards pinning that
  scratchpad-bearing payloads don't stream (`test_json_stream.py`), don't display
  (`test_chat_service_pair.py`), and do replay verbatim to the LLM (`test_popup_marker.py`).
  Full suite: 2073 passed; same 3+1 pre-existing failures as `main` (course-material CLIs, LTI).
- **Known/accepted**: summarizer `_format_transcript` and auto-title send raw assistant JSON to
  pipeline LLM calls, so scratchpad flows there like `planned_code` already does (never
  student-visible). Exports include raw JSON (user's explicit choice). Deferred: mentor scratchpad
  via a silent `write_scratchpad` tool if observed need arises (see plan's Deferred section).

## ✅ Add OpenAI Responses API provider + deployment-wide reasoning-effort knob (2026-07-18)

Added a third built-in LLM provider, **OpenAI (Responses)** (`openai_responses`, `/v1/responses`),
alongside the existing Anthropic and OpenAI (Chat Completions) providers. Motivation: on Chat
Completions the gpt-5.6 family rejects function tools unless `reasoning_effort="none"`, so every
tool-using MIRA persona loses reasoning; the Responses API supports tools **and** reasoning at once.

Design (planned with the user before coding, scratchpad idea decoupled as a separate future feature):
- **Provider** `providers/openai_responses.py`: stateless replay aligned with MIRA's principles —
  `store:false`, no `previous_response_id`, **no hosted tools** (web_search/file_search/
  code_interpreter/computer_use/image_generation/MCP never added to `tools`), reasoning items
  discarded (no `reasoning.encrypted_content`), no reasoning summaries. Translation: `system`→
  `instructions`, messages→typed `input` items (`function_call`/`function_call_output` linked by
  `call_id`, which is surfaced as the internal `tool_use.id`), tools→flat internally-tagged function
  shape (non-strict), `output_config`→`text.format` (non-strict), `max_tokens`→`max_output_tokens`.
  Typed-SSE streaming with the stop-at-first-tool-call rule; usage + incomplete→`max_tokens` mapping.
- **Shared helpers** extracted to `providers/_openai_shared.py` (flatten_system, content_to_text,
  parse_arguments, strip_cache_control), imported by both OpenAI providers.
- **Reasoning effort** is a new deployment-wide config knob (`llm_reasoning_effort`:
  default/minimal/low/medium/high, default `default`). Threaded provider-agnostically:
  `LLMRequest.reasoning_effort` (new field) ← `LLMService._resolve_reasoning_effort` (sentinel
  `default`→None) → Responses provider `reasoning.effort` (omitted on None); other providers ignore
  it. Exposed + validated in `config_routes.py`; selector added to SystemConfigView next to the
  model-quality dropdown. Auto-appears in the provider dropdown via the existing registry endpoint —
  no other FE change. Pricing already matches by model substring, so it covers the new provider.
- **Tests**: `test_openai_responses_provider.py` (37, mirrors the CC provider suite), service
  reasoning-effort resolution (6), route exposure/validation (3), FE selector (2). Full FE suite
  1338 passed, tsc clean. Backend LLM suites green; the 3 pre-existing full-suite failures
  (course-material CLIs, LTI) are unrelated and present on `main`.

## ✅ Anchor-to-top chat scroll with reserved tail room (2026-07-18)

Reworked `MessageList` auto-scroll to fix two regressions: (1) old jump-to-bottom forced phone
users to scroll up to read the top of long replies; (2) the "don't scroll" fix left short replies on
large screens streaming in below the fold, so every message needed a manual scroll down. Adopted the
ChatGPT/Claude pattern.

- **Turn anchor**: when the *student's* message is appended, `scrollIntoView({block:'start'})` lifts
  its top to the top of the viewport; the reply streams into the room below it. A peer/system append
  no longer re-anchors (it appears just under the pinned prompt).
- **Reserved tail room**: a new `.chat-scroll-spacer` (last child of `.chat-messages`) gets an
  imperatively-set `min-height = clientHeight − turnHeight` so the current turn can actually reach
  the top even when the reply is short — the missing piece that caused regression (2). Recomputed on
  every entries change and on window resize.
- **Streaming**: no chase by default; carry the reader only while they're pinned to the reply's
  bottom (`atBottomRef`, tracked via `onScroll`, `BOTTOM_THRESHOLD_PX=40`). A floating
  `.chat-jump-latest` pill appears when content grows below the fold and jumps to the newest text.
- `stickToBottom` (tour) path unchanged. Wrapped `.chat-messages` in `.chat-messages-wrap`
  (transparent flex passthrough) to anchor the pill without it scrolling away.
- **Tests**: rewrote the auto-scroll block (user-append anchors; peer-append doesn't re-anchor;
  no-chase when scrolled up; follows when pinned via stubbed metrics) + a jump-to-latest test.
  MessageList 17/17, full frontend suite 1336 passed, tsc clean, production build OK. In-browser
  streaming feel is worth a manual eyeball (jsdom can't exercise real offsetTop/scrollIntoView).

## ✅ Strip output-only fields from Anthropic content blocks (2026-07-18)

Bug: after the AI called the unlock_editor tool, `complete_with_tools` iteration 2 hit
`400 messages.3.content.0.text.parsed_output: Extra inputs are not permitted`. Cause: the
Anthropic API attaches an output-only `parsed_output` field to returned **text** blocks, and the
SDK response models use `extra="allow"`, so `_to_response`'s `block.model_dump(mode="json")`
serialized it verbatim. That block is appended to `msgs` and replayed as **input** on the next
tool-loop iteration (and persisted via `on_tool_cycle` for future turns) — Anthropic's input schema
rejects the unknown key. Not the tool "ok" signal or an auto user-turn; the tool call is just what
forces the second round-trip that replays the freshly-produced assistant block. Independent of
`output_config` (the field rode along regardless).

- `providers/anthropic.py`: `_to_response` now runs each block through `_sanitize_block`, a per-type
  input-key whitelist (`text`→type/text/citations/cache_control; `tool_use`→type/id/name/input/
  cache_control; other types pass through so thinking-signatures etc. survive). Covers streaming too
  (both paths return via `_to_response`).
- Also `_sanitize_outbound_messages` in `_build_params`: cleans replayed history blocks so
  conversations whose tool cycles were persisted **before** this fix recover instead of 400ing
  forever. `tool_result` and other non-whitelisted blocks pass through untouched.
- **Tests** — 2 new (response-content strip; replayed-history strip with tool_result passthrough).
  Full run 2018 passed; the 3 CLI + 1 LTI failures remain pre-existing (`FakeLLM.current_model`).

## ✅ Classify LLM 401/403 as non-retryable config error (2026-07-18)

Follow-up after diagnosing a mid-conversation `401 invalid_request_error "insufficient
permissions"` on `test_broken_code`. Isolation tests against real api.openai.com with the
deployment key pinned it down: **gpt-5.6-terra specifically** rejects function tools on Chat
Completions (400 without `reasoning_effort=none`; **401 "insufficient permissions" with it**),
while **luna and sol do tool calls fine** with our `reasoning_effort=none` fix, and **terra tool
calls work on the Responses API** (with reasoning intact). So it's an account/project-level,
terra-specific function-calling permission gap — not a MIRA bug and not a general Chat Completions
limit. Tier/account remediation is the operator's call (out of scope here).

Code fix taken: `chat_service` previously funnelled **every** `LLMProviderError` into the
"temporary connection issue… Retry" path — misleading for a 401 that won't fix on retry.

- `on_chat_message` now branches on `exc.status_code`: 401/403 → `_AUTH_ERROR_NOTICE`
  (retryable=**False**, logged as an auth/permission error naming the key/model-permission check);
  everything else (5xx/429/network) keeps the transient retryable path. Rollback of the un-answered
  user turn happens either way.
- **Tests** — 2 new in `test_connection_issue_retry.py` (401 → non-retryable notice; 401 still rolls
  back the user message). Full run 2016 passed; the 3 CLI + 1 LTI failures are pre-existing
  (`FakeLLM.current_model`), unrelated.

## ✅ Fix OpenAI tool calls on gpt-5.6 (reasoning_effort=none) (2026-07-18)

Bug: `complete_with_tools` failed against gpt-5.6 models (luna/terra/sol) with a 400 —
"Function tools with reasoning_effort are not supported … in /v1/chat/completions … set
reasoning_effort to 'none'". MIRA sends no reasoning param, so this was the model's non-none
*default* colliding with function tools on Chat Completions; only the tool-using personas
(`broken_code`, `pair_coder`, `mentor`) were affected.

- **Option A** (chosen over switching to the Responses API — that would drop the in-house /
  OpenAI-compatible-server coverage this provider exists to cover). `_build_params` now sends
  `reasoning_effort="none"` **only** when the request carries tools; tool-less calls (pipeline
  workers, tool-less turns) keep the model's default reasoning.
- Rewrote the now-inverted "watch item" docstring in `providers/openai.py` to record that gpt-5.6+
  *requires* the param with tools.
- **Tests** — 2 new (param present with tools; absent without). Full OpenAI suite 36 passed. The 3
  CLI + 1 LTI failures in the wider run are pre-existing (`FakeLLM.current_model`), reproduced on a
  clean tree — unrelated to this change.

## ✅ Sidebar footer action icons + accessible notification bell (2026-07-18)

Follow-up to the collapsible sidebar: the footer actions now survive the icon rail, and the
notification bell got an accessibility-first redesign.

- **AppShell** — Replay tour / View as User / Log out are now icon+label buttons (`ActionIcon`:
  refresh / eye / door-arrow) with `aria-label`+`title`. The collapsed rail no longer hides the
  footer — buttons become centred icon-only (labels drop, `aria-label` preserves the name and the
  bell's badge stays visible).
- **IssueNotificationBell** — bell icon with a numeric count **badge** (caps "9+"), accent-tinted
  when active. Accessibility uses **redundant cues, never colour alone** (WCAG 1.4.1): the badge is a
  number (reads for colour-blind users / magnifiers), the accent is only reinforcement, and the
  button's accessible name states the count in words — "Notifications, N unread" / "…none unread".
  The badge is `aria-hidden` to avoid a double read-out. Badge text `#fff` on `--accent` (matches
  `.btn-primary`).
- **Tests** — 4 new (badge number + aria-hidden; 9+ cap with exact count in the name; empty-state
  name + no badge; footer actions reachable/labelled when collapsed). Full FE suite 1333 passed; tsc
  clean; build OK.

## ✅ Collapsible desktop sidebar (burger toggle, icon rail, tooltips) (2026-07-18)

Feature 3 of 3. The desktop sidebar could not be collapsed; managers/users wanted more horizontal
space.

- **AppShell** — a burger toggle (`.sidebar-toggle`) in a new `.sidebar-top` row collapses the
  sidebar to a ~60px icon rail (`sidebar--collapsed`) and expands it back (the burger stays in the
  rail). State persists to `localStorage` (`mira:sidebar-collapsed`). Each section renders a
  per-`NavSection.id` `SectionIcon` (house / grad-cap / trend / layers / people / sliders / cog,
  aria-hidden) plus a label span; the button carries `aria-label`+`title` so the accessible name and
  a hover tooltip survive when labels are hidden in the rail. Collapse is gated above the phone
  breakpoint so it never fights the existing slide-in drawer; the toggle is hidden on phone. Footer
  actions hide in the rail (expand to reach them).
- **Tests** — 3 new AppShell tests (toggle collapses/expands + persists; restores persisted collapsed
  state; section buttons keep an accessible label when collapsed). Full FE suite 1330 passed; tsc
  clean; production build OK.

## ✅ Course-config: scope the Modules pane to a selected section (2026-07-18)

Feature 2 of 3. The Modules pane in Course Configuration listed every module flat across all
sections; now a section can scope it, paralleling how a module scopes materials/objectives.

- **CourseConfigView** — section titles are now selectable buttons (`aria-pressed`) that set a new
  `sectionFilterId`; `orderedModules` filters to that section (null = all). The Modules heading
  shows "Modules — {section}" with a "Show all sections" button when scoped, and the empty state is
  section-aware. Selecting a deleted section is dropped on reload. "+ Add Module" pre-selects the
  scoped section in the modal. Section rows gain an `--active` style; `.section-row__title` is now a
  reset button.
- **Tests** — 1 new test (all modules shown, select a section → only its module, "Show all" clears).
  Full FE suite 1327 passed; tsc clean.

## ✅ Exercise-config list: module-scoped filter + create-form prefill (2026-07-18)

Feature 1 of 3 (manager QoL). The Exercise Configuration list previously rendered every exercise
of a kind flat, with no course/module scoping — unbounded over a full course.

- **ExerciseConfigView** — new list filter (course run + module) above the exercise list, backed by
  a dedicated `loadFilterData` (course runs + selected run's modules) loaded once on mount, kept
  separate from the form's own `loadCourseData` so filtering never disturbs an open form. When the
  course has modules the list is **gated** until a module (or the "No module" bucket) is chosen
  (`visibleExercises`); a course with no modules shows everything (legacy path, no filter UI). The
  selection persists to `localStorage` (`mira:exercise-config-filter`) across visits and tab
  switches, so building a course module-by-module keeps its scope. `openCreate` now **prefills** the
  new exercise's course run + module from the active filter (the "No module" bucket seeds nothing).
- **Tests** — 5 new module-filter tests (gate hides list until chosen; filters to the module;
  "No module" bucket; create-form prefill; degraded no-modules path). Updated 8 existing tests for
  the new mount `/courses` fetch + gate (module-less fixtures select "No module"; sequence mocks
  account for the extra fetch; copy-down scopes module-option queries to the form). Full FE suite
  1326 passed; tsc clean.

## ✅ Fix: `.env` never loaded into `os.environ` → "No LLM provider is configured" at startup (2026-07-18)

Bug from the multi-provider refactor. Providers detect their API keys by reading `os.environ`
directly (`AnthropicProvider.is_configured` → `os.environ.get("ANTHROPIC_API_KEY")`, likewise
`OpenAIProvider`), but nothing ever loaded `.env` into the process environment. pydantic-settings
reads `.env` only into the `Settings` object, so a valid `backend/.env` yielded the fail-fast
`RuntimeError: No LLM provider is configured` even with both keys set. Pre-refactor this worked
because the key came off the `Settings` object.

- **Fix** — `config.py`: `get_settings()` now calls `load_dotenv()` (python-dotenv, already present
  via pydantic-settings) before constructing `Settings`, populating `os.environ` from `.env`. Real
  environment variables still win (no override), matching pydantic's env > .env ordering. Guarded by
  `MIRA_DISABLE_DOTENV` so tests stay isolated from a developer's local `.env`.
- **Test isolation** — `tests/conftest.py` `_set_test_env` sets `MIRA_DISABLE_DOTENV=1`. Without it,
  loading the real `.env` (which has `MIRA_LLM_PROVIDER=openai`) leaked into the global `os.environ`
  and flipped the default-active provider, breaking `test_llm_provider_routes`.
- **Tests** — new `tests/test_dotenv_loading.py`: `.env` populates `os.environ`; real env wins over
  `.env`. TDD red→green. Full suite 2015 passed (1 pre-existing Docker-teardown flake in
  `test_lti_routes`, unrelated). End-to-end: simulated startup against the real `.env` →
  `first_configured()` returns `anthropic`, server no longer raises.

## ✅ Multi-provider LLM: plugin author kit, docs, end-to-end verification (session 4/4) (2026-07-18)

Final session of the multi-provider LLM plan (`.scratch/additional_apis/`). Sessions 1–3 built
`LLMService`/`LLMProvider`/registry/discovery + built-in `anthropic`/`openai` + model tiers; this
session is the plugin author kit, doc reconciliation, and verification. Mostly docs — only new code
is the example skeleton.

- **Plugin author kit (`backend/llm_providers/`)** — `README.md`: the drop-in provider guide for an
  in-house-API developer (60-second version, model-tier contract incl. `MODEL_TIERS`/`default_model`
  + `MIRA_MODEL` escape hatch, the full Anthropic-shaped format contract with JSON examples for
  message/tool/response/usage/`output_config` shapes, the easy-to-get-wrong semantics — optional
  streaming, stop-forwarding-at-first-tool-call, ignorable `cache` hint, `LLMProviderError`-only
  failures, one-turn-`generate`, env-only keys + `_`-skip rule, strict-output caveat, git hygiene,
  and the "OpenAI-compatible in-house server needs no plugin — just `OPENAI_BASE_URL`" note).
  `_example_provider.py`: a runnable httpx-based skeleton with TODO markers at every
  institution-specific point, underscore-named so the scanner ignores it (ruff-clean, imports +
  registers when copied without the underscore).
- **Gitignore** — added `backend/llm_providers/*.py` + `!backend/llm_providers/_example_provider.py`
  so real per-deployment plugins stay out of git status noise while the example + README stay
  tracked (verified: `acme.py` ignored, example negated, `README.md` tracked).
- **Docs reconciled** — `backend/CLAUDE.md`: rewrote the `llm/` structure bullet (base/service/
  registry/providers/pricing + tiers + discovery), the prompt-caching section (`cache=True` is now a
  provider hint whose Anthropic impl lives in `providers/anthropic.py`; replay rationale stated
  provider-independently), structured-output (internal Anthropic-shaped `output_config`; providers
  translate; strict-mode caveat), a new "Model selection (quality tiers)" subsection (one
  `llm_model_tier`; old `*_model` keys gone/inert; `MIRA_MODEL` = exact pin), and a new "Adding an
  LLM provider" section pointing at the plugin README. Root `CLAUDE.md`: architecture line + diagram
  now say "LLM provider layer (Anthropic/OpenAI/plugin)" instead of "Claude API (async anthropic
  SDK)", plus a "Using a different LLM provider" note in Running the Application. `.env.example`
  already carried the new env vars (sessions 2–3). Also synced the parallel `AGENTS.md` / `backend/
  AGENTS.md` and removed the stale `test_anthropic_client.py` mention in `tests/conftest.py`; the
  completion-criteria stale grep (`anthropic_client`/`AnthropicClient`) now finds nothing.
- **Verification** — (1) `uv run pytest` 1984 passed / 29 skipped; frontend `npm test` 1321 passed.
  (2) Startup matrix logic verified for all four key combos (only-anthropic / only-openai / both →
  correct `first_configured`; neither → server fail-fast `RuntimeError`). (3) Discovery: copied the
  example to `zz_test_provider.py`, fresh-registry scan picked it up, underscore original skipped,
  deleted. (5) Provider switch resolved from config `llm_provider` (anthropic/openai/None-default),
  incl. fallback when the named provider is unconfigured. (6) Tier mapping per provider
  (anthropic fast/balanced/best → haiku/sonnet/opus; openai → luna/terra/sol; bogus → balanced;
  `MIRA_MODEL` pin bypasses). **Skipped (recorded honestly):** item 4 live student/mentor/pipeline
  turns and the *live* no-restart confirmations of 5–6 — no exported API keys and to avoid unprompted
  billed calls; the routing/recording code paths those turns exercise are covered by the suite +
  deterministic resolution checks above. No bugs surfaced.

## ✅ Model quality tiers: single deployment-wide fast/balanced/best selector (2026-07-18)

Replaced the ~10 hardcoded per-persona/per-pipeline `*_model` config keys (all `claude-sonnet-4-6`,
provider-specific and inert once the active provider changed) with **one** deployment-wide model
quality tier that the active provider maps to a concrete model. Manager picks it in SystemConfigView.

- **Tier contract (`llm/base.py`)** — `MODEL_TIER_NAMES = ("fast","balanced","best")`,
  `DEFAULT_MODEL_TIER = "balanced"`. `LLMProvider` gains `MODEL_TIERS: ClassVar[dict[str,str]]`
  (empty ⇒ every tier falls back to `default_model`), `model_for_tier(tier)` (an instance-level
  exact-model pin wins, else the tier map, else `default_model`), and classmethod `tier_models()`
  for the UI. Built-ins: Anthropic `fast/balanced/best = claude-haiku-4-5 / claude-sonnet-4-6 /
  claude-opus-4-8`; OpenAI `gpt-5.6-luna / gpt-5.6-terra / gpt-5.6-sol`. OpenAI's `MIRA_OPENAI_MODEL`
  is now stored as `_model_pin` (overrides all tiers).
- **Resolution (`llm/service.py`)** — new `llm_model_tier` config key drives it. `_resolve_tier()`
  (config → validated → balanced), `_resolve_model(provider)` = `self._model` pin or
  `provider.model_for_tier(tier)`, and `current_model()` for call sites that need the concrete id
  up front (pipeline audit rows). `complete`/`complete_with_tools` now resolve `model or
  _resolve_model(provider)`. `LLMService(model=...)` and `MIRA_MODEL` are now an **optional exact
  pin** (default None) that bypasses tiers; `config.py` `model: str | None = None`.
- **Call sites** — personas (student/pair/broken_code/predict_run/mentor/assessor handlers +
  chat_service greetings) no longer pass a `model`; they delegate to the service tier (removed
  `ChatService._model_for`). Pipeline workers (summarizer, objective extraction, material indexing,
  module review, assignment digest) `_resolve_model()` now returns `self._model or
  current_model()`; dropped their `_MODEL_CONFIG_KEY` reads. `CONFIG_DEFAULTS` drops the 8 `*_model`
  keys, adds `llm_model_tier=balanced` (stale rows on existing DBs are inert — code no longer reads
  them).
- **REST (`config_routes.py` + `registry.py`)** — `ProviderInfo`/`GET /manager/llm/providers` now
  carry each provider's `tiers` map plus top-level `model_tier_names` + current `model_tier`;
  `PATCH /manager/config` validates `llm_model_tier` ∈ names (400 otherwise).
- **Frontend** — SystemConfigView's LLM section becomes "LLM Provider & Model": a **Model quality**
  `<select>` (fast/balanced/best) whose option labels show the *active provider's* concrete model
  (e.g. "Balanced — claude-sonnet-4-6") and re-label when the provider draft changes; saves
  `llm_model_tier` via PATCH. Dead per-role keys removed from `HIDDEN_KEYS`, `llm_model_tier` added.

Decisions (Alan): **one tier for everything** (batch pipelines follow the same selection, not pinned
to fast); Anthropic "best" = Opus 4.8. Tests: rewrote the former per-role override tests
(config_repository, summarization, material_indexing, objective_extraction, broken_code) to tier
behavior; added tier resolution cases to `test_llm_service.py`, tier map to `test_openai_provider.py`
+ `test_pricing`-adjacent, route tier cases to `test_llm_provider_routes.py`, and 3 SystemConfigView
cases. Backend **1984 passed, 29 skipped**; frontend **1321 passed**; `tsc` clean. `.env.example`
`MIRA_MODEL` note updated; next-session prompt (`.scratch/…/04`, untracked) extended to document tiers.

## ✅ Multi-provider LLM Session 3: built-in OpenAI provider (2026-07-18)

Ran `.scratch/additional_apis/03_openai_provider.md` (step 3 of 4). No DB/protocol change. Added
`openai==2.46.0` (`uv add openai`).

- **`llm/providers/openai.py`** (new) — `OpenAIProvider(LLMProvider)`, `name="openai"`,
  `@register_provider`, the only module besides `anthropic.py` allowed to import `openai`. Uses
  **Chat Completions** (`AsyncOpenAI().chat.completions.create`), not the Responses API: MIRA replays
  a full stateless message list each call (maps 1:1) and Chat Completions is the compatibility surface
  for vLLM/Ollama/LiteLLM/in-house gateways — with `OPENAI_BASE_URL` this one provider also covers an
  institution's OpenAI-compatible server. Translation internal (Anthropic-shaped) ⇄ OpenAI: system
  str/block-list → one leading `system` message (block lists flattened, `cache_control` stripped);
  assistant `tool_use` → `tool_calls`; user `tool_result` → **one `role:"tool"` message per**
  `tool_call_id`, ordered immediately after the assistant call, trailing user text as its own message
  (footgun 2); tools → `function`/`parameters`; `output_config` → `response_format` json_schema
  **non-strict** (footgun 3 — MIRA's summarizer schema uses `minLength`, unsupported by strict; persona
  schemas left untouched per spec); `max_tokens` → **`max_completion_tokens`** (gpt-5.x rejects the
  legacy param); `cache` hint ignored, no cache params outbound. Response: content → text/`tool_use`
  blocks (arguments `json.loads` failures wrapped as `LLMProviderError`, footgun 4), `finish_reason` →
  `stop_reason` (`stop`→`end_turn`, `tool_calls`→`tool_use`, `length`→`max_tokens`, else passthrough),
  usage `prompt/completion_tokens` + `prompt_tokens_details.cached_tokens` → cache_read (cache_creation
  0). Streaming: `stream=True` + `stream_options={"include_usage": true}` (footgun 5), forwards text
  deltas until first `tool_calls` chunk then suppresses; assembles tool calls by `index`; `openai.APIError`
  hierarchy wrapped into `LLMProviderError` (status/type/request_id/message).
- **`default_model = "gpt-5.6-terra"`** — balanced mid-tier of the current gpt-5.6 generation (parallels
  the Anthropic sonnet-tier default); `MIRA_OPENAI_MODEL` overrides it on the instance. Verified current
  model line + per-MTok pricing from the OpenAI docs (July 2026).
- **`llm/pricing.py`** — `resolve_rates` now spans providers: ordered OpenAI substring table
  (gpt-5.6 sol/terra/luna, gpt-5.5, gpt-5.4 + -mini/-nano, most-specific-first) with cached-input
  discount as cache_read and cache_creation = input (OpenAI doesn't bill cache writes). Unknown names
  still fall back to Sonnet (conservative). Docstring updated.
- **Config (env-only)** — `OPENAI_API_KEY` (drives `is_configured()`), optional `OPENAI_BASE_URL`,
  optional `MIRA_OPENAI_MODEL`; commented in `.env.example`. Registered as built-in via
  `providers/__init__.py`, so `GET /manager/llm/providers` lists it automatically.

Tests: new `test_openai_provider.py` (33 — request/response/streaming translation, multi-tool split &
ordering, cache stripping, JSON-arg failure, finish_reason table, usage mapping, two-cycle round-trip,
registry + env config) + OpenAI cases in `test_pricing.py` (4) + `test_llm_provider_routes.py` (1).
Backend **1974 passed, 29 skipped**. `grep` confirms `import openai` only in `providers/openai.py`.

**No live smoke performed: `OPENAI_API_KEY` is not set in this session's environment.** The end-to-end
student/mentor turns against a real OpenAI backend remain unverified — run them once a key is available
(session 4 covers end-to-end verification).

## ✅ Multi-provider LLM Session 2: registry, drop-in discovery, in-app selection (2026-07-18)

Ran `.scratch/additional_apis/02_registry_and_selection.md` (step 2 of 4). No DB/protocol change.

- **`llm/registry.py`** (new) — `ProviderRegistry` holds provider *classes* by `name`, order-
  preserving, and instantiates lazily via `cls.create()` (one cached instance each). `register()`
  is a decorator that rejects duplicate names; `get()` raises `KeyError` for unknowns;
  `available()` → `[ProviderInfo(name, display_name, configured)]`; `first_configured()` picks the
  earliest configured provider (built-ins first). `load_external_providers(dir)` scans `*.py`
  (skips `_`-prefixed), imports each via `importlib.util` under a unique `mira_llm_plugin_<stem>`
  module name, logs one INFO per loaded provider / one ERROR+traceback per broken file — a plugin
  that raises on import is skipped, never fatal. Process-wide default registry + a redirectable
  `register_provider` decorator (a scan retargets it via a stack, so plugins write plain
  `@register_provider` while tests discover into isolated registries).
- **ABC (`base.py`)** — added `default_model` + abstract classmethods `is_configured()` / `create()`.
  `AnthropicProvider` checks `ANTHROPIC_API_KEY`, builds itself from env, carries
  `@register_provider`; built-ins register on import of `llm/providers`.
- **Selection (`service.py`)** — `LLMService` now takes a `registry` + `env_provider`; resolves the
  provider **once per public call** (config `llm_provider` → env `MIRA_LLM_PROVIDER` → `"anthropic"`),
  falling back to the first configured provider (ERROR-logged) on an unknown/unconfigured selection,
  and raising `LLMProviderError` when none is configured. Resolve-once holds across a whole tool loop.
  Directly-injected `provider=` still works (test/single path). Model default now chains to the
  active provider's `default_model`.
- **Settings** — `anthropic_api_key` is now `str | None`; new `MIRA_LLM_PROVIDER` /
  `MIRA_LLM_PROVIDER_DIR` (default `llm_providers`). `server.py` lifespan builds the registry, scans
  the plugin dir, and **fails fast** if no provider is configured (message lists what it looked for).
- **REST** — `GET /manager/llm/providers` (manager-gated) returns `{name, display_name, configured,
  active}` using the same resolution order; `PATCH /manager/config` now rejects (400) an
  `llm_provider` value that isn't a registered *and configured* provider.
- **Frontend** — `SystemConfigView` gains an "LLM Provider" section (above Settings): a `<select>`
  fed by the new endpoint, unconfigured providers `disabled` with "(no API key configured)", saving
  PATCHes `/manager/config`; `llm_provider` added to `HIDDEN_KEYS`; HelpIcon notes keys are env-only.

Tests: new `test_llm_registry.py` (15) + `test_llm_provider_routes.py` (8) + resolution cases added
to `test_llm_service.py`; frontend `SystemConfigView.test.tsx` provider-section cases. Backend
**1936 passed, 29 skipped**; frontend **1318 passed**; `tsc` clean. Manual flow (verified via the
route tests through the app lifespan): manager opens System Configuration → sees "Anthropic (Claude)"
configured + active. With no `llm_providers/` dir the startup scan is a no-op. `.env.example` updated.
📋 Next: session 3 (`03_openai_provider.md`) — built-in OpenAI provider (translation, streaming,
tools, structured output, usage, pricing); it will surface in this same UI as a second option.

## ✅ Multi-provider LLM Session 1: split AnthropicClient into LLMService + LLMProvider (2026-07-18)

Ran `.scratch/additional_apis/01_provider_abstraction.md` — pure refactor, no behavior/DB/frontend
change. Split the old `llm/anthropic_client.py` into three seams:

- **`llm/base.py`** — internal wire contract: `LLMRequest`/`LLMResponse`/`LLMUsage` dataclasses
  (Anthropic-shaped, plain dicts), the `LLMProvider` ABC (`generate(request, on_delta) -> LLMResponse`,
  one turn), and the MIRA errors `LLMProviderError` / `DailyCapExceededError` / `MaxTokensExceededError`.
- **`llm/service.py`** — `LLMService` (injected everywhere as `llm`). Owns all MIRA policy:
  daily-cap check (incl. the per-iteration re-check in the tool loop), usage recording + trace,
  config-driven defaults, the whole `complete_with_tools` loop + callbacks, max-tokens raising,
  structured error logging (now keyed off `LLMProviderError` fields). `complete()` /
  `complete_with_tools()` keep **identical signatures/semantics** — call sites only changed type hints.
- **`llm/providers/anthropic.py`** — `AnthropicProvider`, the only module that imports `anthropic`.
  Owns SDK param assembly, the `cache=True` breakpoints (`_system_with_cache`/`_messages_with_cache`
  moved verbatim), streaming (delta suppression once `tool_use` starts), SDK-content → plain-dict
  conversion via `model_dump(mode="json")`, and `APIError` → `LLMProviderError` wrapping.

Footguns handled: tool-loop now appends plain-dict content directly (persisted `content_json` shape
stays byte-identical — proven by a service test asserting exact `type/id/name/input` +
`type/tool_use_id/content` keys); `request_logger._response_to_dict` now serialises the `LLMResponse`
dataclass via `asdict` (still never raises). Wired `server.py` + 3 CLI scripts to
`LLMService(provider=AnthropicProvider(...))`; retooled the `except APIError` guards in
`chat_service.py` / `ws/routes.py` (and their fakes) to `LLMProviderError`.

Tests restructured: new `test_llm_service.py` (fake-provider service behavior) +
`test_anthropic_provider.py` (patched-SDK translation) replace `test_anthropic_client.py`;
`test_daily_cap.py` ported to `LLMService`. Full suite green: **1905 passed, 29 skipped**.
`import anthropic` now appears only in `llm/providers/anthropic.py`; no `AnthropicClient` remains.
📋 Next: session 2 (`02_registry_and_selection.md`) — provider registry + in-app selection.

## ✅ Multi-provider LLM support: design settled + implementation plan written (2026-07-17)

Planning-only session (no code changes). Goal: let a deployment use OpenAI, an
OpenAI-compatible in-house server, or a custom institutional API instead of Anthropic.
Decisions approved by Alan: env-var-only API keys; the existing Anthropic message/tool-block
shape becomes MIRA's internal wire format (zero migration — persisted `content_json` tool
cycles already use it); one active provider per deployment, selected in-app via config key
`llm_provider` (no restart); plugin discovery via a drop-in `backend/llm_providers/` dir.

Architecture: split `AnthropicClient` into a provider-neutral `LLMService` (daily caps,
usage/trace, tool loop, callbacks — unchanged public `complete`/`complete_with_tools`
signatures) over an `LLMProvider` ABC (`generate()` = one turn); built-in `anthropic` and
`openai` providers (OpenAI via Chat Completions + `OPENAI_BASE_URL`, which also covers
vLLM-style in-house servers).

Wrote the plan + 4 self-contained session prompts to `.scratch/additional_apis/`
(`00_overview.md` through `04_docs_and_verification.md`): 1 refactor/abstraction,
2 registry + discovery + in-app selection UI, 3 OpenAI provider, 4 docs/plugin
guide/end-to-end verification. 📋 Next: run session 1 (`01_provider_abstraction.md`).

## ✅ Sandbox setup-script: env propagation, debug-tool fix, mentor smoke test (2026-07-17)

Investigated a manager report that the setup (before_script) "didn't do what I expected" — files
it created weren't visible to hidden tests, and env vars didn't propagate. Root causes + fixes:

- **Debug tool skipped setup entirely (the reported bug).** The manager "Run hidden tests"
  diagnostic (`POST /exercises/debug/hidden-tests`, ad-hoc and saved-exercise) explicitly
  `pop`ped `before_script`, so the setup script never ran there — `touch a.txt b.txt` + `ls`
  showed nothing; a tarball created in setup was absent for the candidate. Now both endpoints
  forward the setup script (stored value for saved; editor's unsaved text for ad-hoc, sent from
  `ExerciseConfigView`), and the internal setup-failure marker is stripped from returned output.
- **Env vars didn't propagate (design gap).** `run.sh` ran setup as a child (`sh before.sh`), so
  exported vars died with it. Now setup is sourced inside a child `sh -c` that dumps its exported
  env (`export -p`) for `run.sh` to re-import before exec'ing the student. Vars propagate (incl. to
  a Python student across exec); classification is preserved; a stray `exit` in setup can't
  silently skip the student (safe degradation).
- **Mentor gate.** `create_exercise` now smoke-tests before_script end-to-end (setup + trivial
  student marker) before reporting success; a broken sandbox blocks creation with an actionable
  error instead of reaching the first student.
- Verified all three user scenarios in a real container (ls, tarball untar, env var). Expanded the
  sandbox-script mouseover help. TDD throughout; backend 1897 passed (1 unrelated flaky Docker
  teardown), frontend ExerciseConfigView 52 passed, tsc clean.

## ✅ Theme the native datetime-picker popup (color-scheme) (2026-07-17)

Follow-up to the form-control styling: clicking the calendar glyph opened a light-mode native
picker on dark themes. The popup/scrollbars/`<select>` option lists are UA-rendered and only obey
the CSS `color-scheme` property, so regular CSS couldn't reach them.

- `tokens.css`: `:root` now declares `color-scheme: dark` (Carbon default + slate/ember/obsidian
  inherit it); the four light themes (daylight, parchment, studio, chalk) set `color-scheme: light`.
  This keeps every native control — datetime pickers, select popups, scrollbars, spin buttons — in
  sync with the active theme app-wide, not just the availability panel.
- Removed the now-obsolete `::-webkit-calendar-picker-indicator { filter: invert(1) }` hack from
  `exercise-config.css`: with `color-scheme` set, the browser renders the glyph correctly for the
  theme, and the invert would have double-flipped it (invisible on dark, wrong on light).
- Pure CSS; frontend `vite build` green.

## ✅ Fix unstyled/overflowing form controls in config UIs (2026-07-17)

Manager-reported styling gaps after the section code-language work:

- **Availability Debug panel (`ExerciseConfigView`).** Its `<select>` (Exercise) and
  `<input type=datetime-local>` (Datetime) rendered as white-bg/black-text native controls because
  the panel is a sibling of `.exercise-form`, not a child, so the form-scoped control styling never
  reached it. Added `.availability-debug-panel` label/select/input rules (surface2 bg, border, token
  colours, focus ring) in `exercise-config.css`, plus an inverted `::-webkit-calendar-picker-indicator`
  so the date picker glyph is visible on dark UI.
- **Course sidebar section controls (`CourseConfigView`).** `.course-modules-sidebar` lives outside
  `.course-panel`, so the section-language `<select>`, the "New section title" `<input>`, and the
  add-form language `<select>` were all unstyled native white. Styled `.section-row__lang` and
  `.section-add input/select` with tokens + focus ring in `course-config.css`.
- **Section-row overflow.** After the language select was added, `.section-row` (title + lang select +
  ▲▼✎× buttons) overflowed the narrow sidebar. Row now `flex-wrap`s, title is `flex: 1 1 auto;
  min-width: 0`, actions are `flex: 0 0 auto; margin-left: auto`, icon buttons/`.record-delete-btn`
  shrunk to ~26px, and the lang select is capped at `max-width: 96px`. Actions wrap below the title
  when space is tight instead of spilling past the container.
- All changes are token-based (theme-aware for light + dark). Pure CSS; frontend `vite build` green.

## ✅ Exercise-form code panels: fix highlighting/all-caps/autocomplete + language tiers (2026-07-17)

Manager feedback on the code-entry fields in exercise creation forms (`CodeField`, a CodeMirror 6
editor shared with the live `EditableCodePanel`): text showed all-caps, syntax highlighting was
absent, and the autocomplete dropdown suggested language keywords / shell commands instead of
anything useful.

- **Root causes found.** (1) All-caps + wrong typography: every `CodeField` renders inside an
  `.exercise-form label`, whose `text-transform: uppercase` / `letter-spacing` / `font-weight: 600`
  cascaded into `.cm-content`. (2) No syntax highlighting: `miraTheme` was built with `styles: []`,
  an empty highlight style that suppresses token colours entirely (verified red→green in tests).
- **Part A done.** `codeSetup.ts` `miraTheme.styles` now maps the common lezer tags to a GitHub-dark
  palette (fixes highlighting in the forms *and* the live panels, which share the theme).
  `CodeField` basicSetup sets `autocompletion: false` (kills the dropdown) but keeps
  `closeBrackets: true` (so "(" still auto-closes). `exercise-config.css` `.code-field` resets
  `text-transform`/`letter-spacing`/`font-weight`/`color` so the editor shows native code styling.
  Tests: CodeField gains highlight-span + no-autocomplete-tooltip assertions; code + ExerciseConfig
  suites green (96 passing).
- **Part B done: language tiers (copy-down).** Section gets a concrete `language` (default python),
  module gets a nullable `language` (null = inherit section), exercise keeps its concrete
  `starter_code_language` but the form pre-fills it (copy-down default) from module ?? section ??
  python until the author overrides it (existing exercises keep their stored value). Backend:
  schema + repo + `CodeLanguage` literal on Section/Module request models (422 on bad value) +
  package import round-trip. Frontend: section language select (row + add-form) and module
  language select ("Inherit from section (X)") in CourseConfigView; ExerciseConfigView resolves
  and copy-downs the default, marks manual overrides, and defaults new Predict&Run snippets to the
  resolved language. Sandbox setup script stays bash.
- **Verified end-to-end.** Backend on a fresh DB: real HTTP drive of section/module language
  create/update/inherit/override + 422 on unsupported language + course-detail payload. Browser
  (Playwright): the Pair Coding starter-code panel renders lowercase (text-transform:none),
  syntax-highlighted (def/return red, string blue), auto-indented, with bracket auto-close intact
  and **no** autocomplete dropdown. Full suites: backend 1917 passing (1 unrelated Docker-teardown
  flake), frontend 1315 passing, tsc clean.
- **Heads-up for existing DBs.** The project dropped migrations (schema.sql is the source of
  truth), so the two new columns won't appear on an already-created `mira.sqlite` — recreate the
  dev DB (or manually `ALTER TABLE … ADD COLUMN`) or the course-detail/section/module endpoints
  will error on the missing `language` column.

## ✅ Easier exercise testing: card "Test" button + "Return to exercise configuration" (2026-07-17)

A manager reported that while test-driving an exercise there was no quick way back to the config
form (they had to go Content → Exercise configuration by hand), and that testing an exercise
required opening its edit form and scrolling to the Test button.

- **"Return to exercise configuration" button while test-driving.** `TopBar` gained an optional
  `onReturnToConfig` prop rendering the button. Each live test-session view (`OfficeHoursView`,
  `PairCodingView`, `BrokenCodeView`, `PredictRunView`) detects test mode via
  `routeState.exercise.testDraftId != null` and wires the button to `navigate('exercise-config')`
  (the open form is already snapshotted to localStorage, so it restores exactly as left).
  `PersonaSelectView` (the TA test-mode landing between sessions) shows the same button in its
  header when `testDraftId` is set.
- **Carry `testDraftId` through pair/broken/predict launches.** `ExerciseConfigView.launchTest`
  now includes `testDraftId` on the exercise object for those kinds too (TA already did), so the
  views can distinguish a manager test-run from a real student session.
- **Card "Test" button.** Exercise cards now have Edit · **Test** · Delete. `startTestFromCard`
  calls `openEdit(ex)` then sets `pendingTestId`; an effect launches the test once the form state
  has settled (so `buildExercisePayload` sees the populated form), testing the *saved* row
  (`source_exercise_id` = card id) with one click.
- **Tests.** `TopBar` (button present/absent + click), `PersonaSelectView` (return button in/out of
  test mode), `OfficeHoursView` (button gated on `testDraftId` + navigates), `ExerciseConfigView`
  (card Test → test-draft with `source_exercise_id` → navigate). Full suite: 1312 passing, tsc clean.

## ✅ Sliding sessions (keep active authors logged in) + redirect-to-login on 401 (2026-07-17)

A manager reported anxiety about losing exercise-authoring progress: the JWT had a **hard 2 h
absolute TTL** with no renewal, so even an actively-used long authoring session was cut off, and the
manager CRUD views only surfaced the resulting 401 as a silent `Save failed (401)` error string
rather than routing to login.

- **Backend — sliding session (`auth/tokens.py`).** Replaced the fixed `EXPIRY_HOURS = 2` with two
  clocks: `IDLE_TIMEOUT_MINUTES = 60` (the token `exp`, renewed on activity) and
  `ABSOLUTE_CAP_HOURS = 12` (a `cap` claim baked at first login). `create_access_token(user, cap=None)`
  clamps `exp` to never exceed `cap`. New `refresh_access_token(token)` re-issues a token that resets
  the idle window but **preserves the original cap** (so the session still dies at 12 h), returning
  `None` (→ 401) when the idle window has lapsed or the cap is reached. `_decode_valid` factored out
  and shared by decode + refresh. New `POST /auth/refresh` endpoint (`auth/routes.py`).
- **Frontend — activity keepalive.** `auth.refreshSession()` calls `/auth/refresh`, stores the new
  token, and on 401 clears auth + navigates to login (mirrors `authedFetch`). New
  `lib/sessionKeepalive.ts` listens for user activity (throttled to ≤1 refresh / 5 min, well inside
  the 60 min idle window) and slides the session forward; started/stopped in `App.tsx`. Going idle
  stops refreshes, so an abandoned tab still expires.
- **Frontend — redirect on 401.** The manager authoring/CRUD views (`ExerciseConfigView`,
  `CourseConfigView`, `SystemConfigView`, `UserManagementView`, `CoursePackagesView`,
  `IssueReportsView`, `IssueNotificationBell`) bypassed the centralized 401 handling by calling raw
  `fetch` with a local `authHeaders()`. Swapped all ~70 call sites to `authedFetch` (a strict
  superset — same headers, adds clear-token + redirect-to-login on 401). `ExerciseConfigView` already
  snapshots the open form to localStorage, so a 401→login→return round-trip preserves the draft.
- **Tests.** Backend: idle-exp/cap-clamp, refresh cap-preservation, refresh-None for idle-expired and
  cap-reached tokens, `/auth/refresh` endpoint (valid/missing/invalid); updated `test_2h_ttl` →
  `test_sliding_session_ttls`. Frontend: `refreshSession` (success/401/network/no-token) +
  `sessionKeepalive` (throttle, no-token, tour, stop); added `authedFetch` to the affected view-test
  auth mocks. Full suites green: backend 1914 passed (1 pre-existing unrelated LTI teardown flake,
  passes in isolation), frontend 1305 passed.

## ✅ Remove LLM screening of exercise `manager_prompt` (keep runtime wrapping) (2026-07-17)

A manager reported a legitimate TA-office-hours `manager_prompt` ("Push the user towards stating
the functional significance… be careful not to reveal the answer") being rejected on save by the
Haiku screener as "commands to an AI". That is exactly what `manager_prompt` is *for* — behavioural
guidance from a privileged author — so the save-time content screener was a category error:
managers already have full exercise CRUD, and the mentor-tool path self-scopes created exercises to
the author (`target_user_id=user_id`), so injection there can only affect the author's own sessions.

- **Removed Layer B (save-time screener).** Deleted `exercise/service.py`
  (`screen_exercise_content`) and `prompts/pipeline_workers/screen_manager_prompt.md`. Dropped the
  three call sites: `POST /exercises`, `PUT /exercises/{id}` (`exercise/routes.py`), and the mentor
  `create_exercise` tool (`orchestration/tools/mentor.py`). Removed now-dead `_llm_client` /
  `_prompt_loader` route helpers.
- **Kept Layer A (runtime containment).** `manager_prompt_block()` still wraps the prompt in
  `<exercise_instructions>` with the "core persona instructions take precedence" preamble — the
  durable defense that actually protects persona instructions at inference time.
- **Tests.** Rewrote `test_manager_prompt_screening.py`: retained the wrapping assertions; added
  Part B proving the screener module is gone and that a behavioural-guidance prompt now saves via
  HTTP (create + update) and the mentor tool without any screening LLM call. Removed the obsolete
  fail-closed screener test in `test_mentor_standalone_tool_executor.py`. Updated `backend/CLAUDE.md`
  and `backend/prompts/CLAUDE.md` pipeline-worker notes. Full suite: 1906 passed (1 pre-existing
  unrelated LTI teardown-ordering error, passes in isolation).

## ✅ TA office hours — decouple mastery scope from completion (per-topic objectives/criteria + expected answers) (2026-07-17)

Reworked TA office-hours authoring so a topic's **mastery scope** (objectives/criteria) and its
**expected answers** (AI stopping point + completion flag) are fully independent. Mastery is scored
only against the instructor's criteria; expected answers never re-define the evidence floor. Each
office-hours topic now carries its own scope, matching how each topic runs as its own AI session.
Greenfield — no data migration (no existing exercises in production).

- **Data model (`exercise/routes.py`).** `TaTopic` gains `objective_references: [{objective_slug,
  criterion_uids}]` (per-topic mastery scope) and `expected_answers: [str]`; the old
  `TaExpectedComponent` (`{objective_slug, component}`) is gone. `_ta_topics_to_reference_storage`
  validates each topic (≥1 objective, ≥1 expected answer, approved slugs) and derives the
  exercise-level `objective_ids_json` + `objective_criteria_uids_json` as the **union** across topics
  (whole-rubric wins over a subset for a shared slug). The three `objective_criteria_uids_json = "{}"`
  overrides (create/update/test-draft) are removed.
- **Per-topic extraction scope (`summarization/summarizer.py`).** New `ProfileRepository.
  get_session_topic_uid` + `_ta_topic_objective_refs` resolve the session's topic to its own
  objective_references; `_tiered_objectives_for_exercise(..., primary_slugs=…)` and `selected_uids_by_slug`
  now scope each office-hours session to that topic's criteria (no more whole-exercise `not_observed`
  flooding). `ta_topic_completion` drops `objective_slug`; completion signals are written with **no
  objective/criterion link** (the criterion roll-up ignores them — they drive only the completion flag
  and debrief). `_normalize_ta_topic_completion` keys by expected-answer text.
- **Persona + prompts.** `student.py` `_format_ta_topic` lists expected answers as plain bullets; the
  `ta_completion` section of `extract_learning_evidence.md` and the `kind_ta_office_hours` section of
  `draft_exercise.md` describe answers vs. objectives; the drafter emits per-topic `objective_slugs` +
  `expected_answers`. The mentor `create_exercise` tool takes per-topic `objective_slugs` +
  `expected_answers` (whole-objective scope; the manager form offers criteria).
- **Frontend (`ExerciseConfigView.tsx`).** Each topic renders its own criteria-mode `ObjectivePicker`
  (mastery scope) plus a plain expected-answers text list (add/remove). The now-unused `multi` mode is
  deleted from `ObjectivePicker`; the Draft-with-AI apply maps the new per-topic draft shape.
- **Tests.** Migrated every `ta_topics` fixture across ~18 backend files + 1 frontend file to the new
  shape; added route tests (per-topic union columns, ≥1 objective/answer validation, criterion
  round-trip), a frontend per-topic criterion test, and a mentor-tool stored-shape assertion. Backend
  1915 passed (1 pre-existing unrelated LTI teardown error); frontend 1297 passed; tsc clean.

## ✅ Canvas LTI 1.3 — Session 04: iframe embedding headers, cookie posture & deployment doc (2026-07-16)

Final MVP session (spec: `.scratch/canvas_integration/prompts/04_embedding_deploy.md`). Makes MIRA
**embeddable inside the Canvas iframe** and documents the deployment. Backend-only; the `/ws` Origin
check and the launch flow are untouched.

- **`lti/embedding.py` (new) — frame-embedding helpers.** `origin_of` reduces a URL/bare host to a
  `scheme://host[:port]` origin (drops path/query, assumes https for bare hosts, rejects non-http(s));
  `compute_frame_ancestors` builds the ordered, de-duplicated Canvas origin list from each
  registration's `issuer` + `auth_login_url` host plus optional config extras;
  `frame_ancestors_header_value` prepends `'self'`. `X_FRAME_OPTIONS_VALUE = "SAMEORIGIN"` (never DENY).
- **`server.py` — introduces the clickjacking posture MIRA never had.** A `@app.middleware("http")`
  stamps **every** response with `Content-Security-Policy: frame-ancestors 'self' [https://<canvas-host>…]`
  and `X-Frame-Options: SAMEORIGIN`. Unconfigured ⇒ `frame-ancestors 'self'` (deny-by-default, strictly
  safer than today's *no header*); configured ⇒ `'self'` + the registration's Canvas origin — never a
  wildcard. The ancestor list is computed **once at startup** (`list_all()` in lifespan → `app.state.
  lti_frame_ancestors`) since registrations are static after the env seed. Modern browsers let the CSP
  directive win over XFO, so the Canvas iframe works while legacy proxies still honor XFO.
  `_warn_once_if_missing_proxy_headers` logs one warning when an `https://` `MIRA_PUBLIC_BASE_URL` sees
  plain-`http` requests without forwarding headers (the `--proxy-headers` tell, review G4).
- **`config.py` — `MIRA_LTI_FRAME_ANCESTORS`** (optional, comma-separated) → `lti_frame_ancestors_list`:
  extra framing hosts for institutions whose course pages render on a host ≠ the LTI issuer
  (e.g. `school.instructure.com` vs `canvas.instructure.com`). Bare hosts treated as https; no wildcard.
- **Cookie posture verified (not changed).** New tests confirm the launch round trip's **only**
  `Set-Cookie` is the Session-03 best-effort `lti_state` state-binding cookie (`SameSite=None; Secure;
  HttpOnly`), that `/lti/launch` and `/lti/exchange` set no cookie, and that the cookie-free path stays
  primary (already covered by Session 03's absent-cookie test).
- **`.env.example`** — documents the reverse-proxy `--proxy-headers --forwarded-allow-ips=<proxy-ip>`
  requirement (per-IP rate limits collapse into one global bucket otherwise), that `MIRA_PUBLIC_BASE_URL`
  must be https and its host must be in `MIRA_ALLOWED_ORIGINS` (MIRA's own origin, **not** Canvas's), the
  new `MIRA_LTI_FRAME_ANCESTORS`, and the proxy-injected-XFO override note. **`docs/canvas-lti-setup.md`
  (new)** — operator runbook: keypair gen, the exact URLs for Canvas, Developer-Key-field → env/registration
  mapping, seeding the registration, single-course scoping (+ `context_id` pinning), privacy level,
  proxy-headers as a hard step with a verify line, and the framing headers.
- **Tests:** `test_lti_embedding.py` (helper units), `test_security_headers.py` (deny-by-default on the
  unconfigured app), and additions to `test_lti_launch_flow.py` (configured SPA/LTI headers carry
  `frame-ancestors 'self' https://canvas.instructure.com` + `SAMEORIGIN`, never DENY/wildcard; cookie
  posture). Full backend suite green (1886 passed, 27 skipped). No `CORSMiddleware` added; `/ws` Origin
  check unchanged. *Follow-up:* baseline `default-src` CSP (XSS backstop for localStorage JWTs) deferred —
  enumerating the built bundle's needs wasn't cheap enough this session.

## ✅ Canvas LTI 1.3 — Session 03: launch flow (`/lti/login` + `/lti/launch` + ticket exchange) + SPA landing (2026-07-16)

Third session (spec: `.scratch/canvas_integration/prompts/03_launch_flow.md`). Wires the full
LTI 1.3 SSO launch **end-to-end**, tying Session 01 (verify/registration/state store/keypair) and
Session 02 (JIT provisioning) into a working browser round trip. Feature stays **dormant** unless
`MIRA_PUBLIC_BASE_URL` is set (launch endpoints 404 otherwise, like `/lti/jwks` without a key).

- **`lti/routes.py` — three new endpoints (rate-limited `20/minute` per IP; the only unauthenticated
  POST surfaces besides `/auth/login`):**
  - `GET|POST /lti/login` — resolves the registration by `(iss[, client_id])`, **rejects an unknown
    issuer with 400 *before* minting any state** (review V2), then mints cookie-free `state`/`nonce`
    (Session 01 `LaunchStore`) and 302s to the platform auth URL with the OIDC params (`scope=openid`,
    `response_type=id_token`, `response_mode=form_post`, `prompt=none`, `redirect_uri` from config).
    Also sets a best-effort `SameSite=None; Secure; HttpOnly` cookie carrying `sha256(state)` (V3).
  - `POST /lti/launch` — verifies the `id_token` (Session 01 verifier), consumes+matches `state`/`nonce`
    (unknown/replay/expiry → 401), checks message type is `LtiResourceLinkRequest` (else 400),
    **pins the Canvas `context_id` on first launch and 403s a different course thereafter** (V1),
    **ignores `target_link_uri`** (always lands on the fixed SPA route — no open redirect, V6),
    JIT-provisions the user (**always role `user`** — role claims ignored), mints the app JWT, and
    302s to `…/#/lti-launch?ticket=…` (JWT never in the URL). State cookie, *if present*, must match
    the posted state (else 401); absent → cookie-free path still succeeds.
  - `POST /lti/exchange` — SPA redeems the one-time launch ticket (JSON body) for `{token, role,
    username}`. Consumed on **every** lookup incl. failures, so a retry 401s.
- **`lti/launch_tickets.py` — `LaunchTicketStore`** mirroring `ws_tickets.py`: single-use, TTL ≤60 s,
  consume-pops-first. `set_context_id` added to `LtiRegistrationRepository`. Both stores wired onto
  `app.state` + swept by the existing LTI prune loop.
- **Frontend `LtiLaunchView` (`views/`, new route `lti-launch`).** Full-screen (no sidebar). On mount
  reads `?ticket=` from the hash, **strips it via `history.replaceState` immediately**, POSTs
  `/lti/exchange`, stores token/role/username **+ `mira:auth-source='lti'`**, then `navigate`s by role.
  `getStartup`/the token-validation gate now **skip** this route so a stale token can't bounce it to
  login before the exchange resolves. `parseHash` drops a hash query string so `#/lti-launch?ticket=`
  resolves. `/lti` added to the vite dev proxy.
- **Expired-session UX for passwordless LTI users (review G1/G5).** `lib/auth.ts` records
  `mira:lti-session-expired` (read *before* `clearToken` wipes `auth-source`) on any 401 (`authedFetch`
  / `validateToken`) and on explicit `logout`; `LoginView` shows a "re-open MIRA from your Canvas
  course" notice, cleared on the next successful login (either front door). No auto-redirect loop — a
  tool can't self-initiate an LTI login, so re-clicking the Canvas link is the recovery path.
- **Not weakened:** `require_auth`, the `/ws` Origin allowlist (the iframe's document origin is still
  MIRA's own host, so `/ws` keeps working — no code change), and password login are untouched.
- **Tests.** Backend `test_lti_launch_flow.py` (19: happy path, instructor-role→plain-`user`,
  reuse-same-`sub`, bad-sig/replay/unknown-state/wrong-msg-type/foreign-target-uri/context-403/
  cookie-mismatch/cookie-absent negatives, single-use exchange) + `test_lti_launch_tickets.py` (5).
  Frontend `LtiLaunchView.test.tsx` (6) + `LoginView`/`auth`/`routeUrl` additions. **Full backend
  (1869 passed, 27 skipped) + frontend (1297) suites green.**

## ✅ Canvas LTI 1.3 — Session 02: passwordless JIT user provisioning (always role `user`) (2026-07-16)

Second session (spec: `.scratch/canvas_integration/prompts/02_user_provisioning.md`). Prepares the
**user model** to accept externally-authenticated Canvas users; no launch wiring yet (Session 03).
Everything user-scoped still keys off the integer `users.id`.

- **`user_identities` table (`schema.sql`).** `(id, user_id FK, issuer, subject, created_at)` with
  `UNIQUE(issuer, subject)` + `idx_user_identities_user`. Separate table (not columns on `users`) so
  a single MIRA account can later hold both a password and an LTI identity. Added to `delete_user`'s
  cascade (the introspection test in `test_user_deletion_cascade.py` already enforces this).
- **Passwordless users (`schema.sql`, `repository.py`).** `users.hashed_password` is now nullable.
  New `create_external_user(username, role, preferred_name)` inserts a NULL-hash row (keeps the
  ≥12-char rule intact for `create_user`). `authenticate` treats a NULL/empty hash as "cannot
  password-login" — returns `None` via the constant-time `_DUMMY_HASH` path, never crashes.
- **JIT helper `get_or_create_lti_user(issuer, subject, *, preferred_name)`.** Looks up
  `user_identities`; existing binding returns that user (refreshes `preferred_name`, **never touches
  `role`** — manual manager elevation survives every launch); new binding creates a passwordless
  role-`user` row + identity atomically. No Canvas-role→MIRA-role mapping (decision V4). Synthetic
  collision-free username `lti:{sha256(issuer)[:12]}:{subject}`; human name lives in `preferred_name`.
- **Claim sanitization (review V10).** `sanitize_preferred_name`: strips control/format chars
  (newlines, tabs, NULs), collapses whitespace, caps at 60 chars, empty → `None`. Applied at the JIT
  boundary before the value reaches storage or mentor prompts.
- **Passwordless guard on `POST /auth/change-password` (review G2).** NULL hash → clean **400**
  ("Password login is not enabled for this account"), not a 500 from `verify_password` on `None`.
- **Tests.** New `test_external_user_provisioning.py` (13) + passwordless change-password 400 case.
  Full backend suite green.
- **📋 Session 03 note (cosmetic G6).** Manager user-list / patch API already carry `preferred_name`,
  so the synthetic `lti:…` usernames can be hidden in favor of the display name. A frontend tweak to
  actually *prefer* `preferred_name` in the user-management / stats / export views is deferred to
  Session 03 — no backend change needed here.

## ✅ Canvas LTI 1.3 — Session 01: security foundations (keypair, registrations, JWKS, state store, verifier) (2026-07-16)

First of four sessions adding Canvas LTI 1.3 **SSO-only** (scope in
`.scratch/canvas_integration/`). Backend-only; builds the security plumbing in isolation with
**no** user wiring and **no** usable launch yet (Sessions 02/03 do those). Feature is fully
**dormant** unless a tool key is configured — existing startup is unaffected.

- **Library decision: `pylti1p3`** (added to `pyproject.toml`; pulls in `pyjwt` + `jwcrypto`).
  Session 03 will wrap its `MessageLaunch` in thin FastAPI adapters over a DB-backed, cookie-free
  store. Session 01's standalone verifier is built directly on **PyJWT** (pylti1p3's own JOSE lib)
  for precise control over the review's security knobs. Rationale in `lti/__init__.py`.
- **Config & keypair (`config.py`, `lti/keys.py`, `scripts/generate_lti_keypair.py`).** New optional
  settings: `MIRA_LTI_PRIVATE_KEY`/`_PATH`, `MIRA_LTI_KID`, `MIRA_PUBLIC_BASE_URL`,
  `MIRA_LTI_REGISTRATION_JSON`; `settings.lti_enabled`. `load_public_jwk` derives the public JWK
  (kid/use=sig/alg=RS256) via jwcrypto; `None` when unconfigured, raises only on a broken key.
- **`lti_registrations` table + repo (`storage/schema.sql`, `lti_registration_repository.py`).**
  One row per Canvas deployment; `get_by_issuer_client` / `get_by_issuer`; idempotent env-seeding
  (`ensure_seeded` on the unique issuer+client+deployment triple), mirroring the admin seed.
- **`GET /lti/jwks` (`lti/routes.py`).** Public key set; 404 when dormant. Wired in `server.py`.
- **Cookie-free state/nonce store (`lti/launch_store.py`).** Mirrors `ws_tickets`: single-use, ≤5-min
  TTL, prune loop in lifespan. **Review V2:** hard-capped at 5k entries, evict-oldest on overflow —
  never exceeds the cap under anonymous flood.
- **Token verifier (`lti/verify.py`).** RS256 pinned (defeats `alg:none`/HS256 key-confusion);
  `aud`-array requires matching `azp`; validates iss/aud/exp/iat/nonce/deployment_id. Bounded JWKS
  fetch: TTL cache, one throttled refresh on unknown `kid`, short timeout, size cap, typed error on
  failure (no hang). **Review V11.**
- **URL helper (`lti/urls.py`).** All absolute LTI URLs built from `MIRA_PUBLIC_BASE_URL`, never the
  request Host. **Review V7.**
- **Tests.** 40 new backend tests (repo/seed idempotency, store single-use/TTL/prune/cap, the full
  verifier rejection matrix incl. alg-confusion + aud-array/azp + JWKS-fail, JWKS endpoint +
  forged-Host, URL construction). `.env.example` documents the new vars; no key committed.
- **📋 Next.** Session 02 (passwordless JIT user provisioning) and Session 03 (`/lti/login` +
  `/lti/launch` + ticket exchange + SPA landing).

## ✅ Why-use-MIRA prologue — login-page persuasion demo that chains into the tour (2026-07-15)

New "Why use MIRA?" button on the login page (beside "Take a tour") answering the student objection
"why not just ChatGPT?": a 4-step prologue on the existing tour engine — hedged claim modal with
**placeholder** study citations (grep `REPLACE WITH REAL CITATION`), a generic-chatbot scene where the
DNA-mismatch prompt gets a complete wall-of-text answer landing at once, a reflection modal, and a
mechanism modal whose CTA chains straight into the main tour (which plays the same task as a MIRA
exercise). Secondary "No thanks, exit" CTA on the closing modal.

- **✅ Steps table (`steps.ts`, `TourController.tsx`).** Four prologue steps prepended to `TOUR_STEPS`;
  two entry constants (`TOUR_FIRST_STEP_ID`/`WHY_MIRA_FIRST_STEP_ID`) so `startTour` skips the prologue
  and the new `startWhyMira` (`tourState.ts`) enters at it. Modal steps gain optional `secondaryCta`
  rendered as a `.btn-secondary` that exits the tour.
- **✅ Instant dump (`useTourScript.ts`).** New `peer-message` script event: the whole reply in one
  zero-delay tick (existing sinks; no view API change). `WHY_MIRA_SCRIPT` (`whyMiraScript.ts` +
  `whyMiraGptAnswer.md` via `?raw`) is deliberately not `withHumanPacing`-wrapped: user prompt →
  1.5 s thinking beat → complete answer → 5 s hold so the answer sits uncovered before the
  reflection modal (the hold was a browser-playtest finding).
- **✅ Chatbot scene (`TourChatbotView.tsx`, `styles/why-mira.css`, route `tour-chatbot`).** Chat-only,
  no MIRA chrome ("◆ Assistant — a typical AI chatbot" header, decorative input bar), reuses
  `MessageList`/`useChatHistory`/`useTourScript`, auto-plays (no transport), zero-network.
- **✅ External links (`lib/markdown.ts`).** `renderMarkdown` now gives `http(s)` links
  `target="_blank" rel="noopener noreferrer"` (DOMPurify `ADD_ATTR: ['target']`); `#anchor`/`mira://`
  links unchanged — citation clicks leave the tour tab intact.
- **Verification.** Full suite 1260 green; `tsc` clean; eslint clean on new code (5 pre-existing tour
  errors untouched). Playwright drive of the real dev server: full prologue→tour chain, exit paths,
  reload-resume, browser-Back snap, "Take a tour" prologue skip, zero non-dev-server requests.
- **📋 Next.** Replace placeholder citations; consider an instructor-facing pitch (expert-designed
  courses / teacher steering-wheel argument) as help content or a separate login link.

## ✅ Guided tour — Conversations auto-play on open; Space/Enter advance modals (2026-07-14)

Two playtest follow-ups. Testers found the two tour conversations unintuitive because they opened
paused and had to be manually played/stepped, and asked to page modals from the keyboard.

- **✅ Conversations auto-play (`useTourScript.ts`, `TourPairCodingView.tsx`, `TourMentorView.tsx`).**
  Added an `autoPlay` option to `useTourScript` (default `false`, preserving the hook's paused-on-mount
  contract). When set, the mount-init effect begins animated playback right after applying the first
  beat instead of holding paused. Kept the play kick outside the first-beat guard and idempotent via
  `scheduleNext`'s timer guard, so a StrictMode remount (whose cleanup clears the pending timer)
  reschedules rather than stalling paused. Both conversation views pass `autoPlay: true`; the visitor
  keeps full pause/step/skip control.
- **✅ "Auto-play" → "Play" (`TourPlaybackBar.tsx`).** Renamed the transport's play button and its doc
  comment.
- **✅ Space/Enter advance modals (`TourController.tsx`).** `TourModal` now installs a capture-phase
  `keydown` listener that advances on Enter or Space, with `preventDefault`/`stopPropagation` so it
  fires exactly once — ahead of `TourSpotlight`'s linearity guard and pre-empting the native activation
  of any focused modal button.
- **Verification.** New `useTourScript` tests (auto-plays from the first beat on mount; waits for the
  start gate); updated both view tests to drop the manual play click and assert a later beat streams on
  its own; new `TourController` tests for Enter/Space advance (landing on exactly the next step, not
  double-advancing). `tsc --noEmit` clean; net-new eslint delta zero; full suite green (1261).

## ✅ Guided tour — Diff comparator advances per edit, not pinned to starter (2026-07-13)

Bugfix on the Session-15 Source/Diff toggle. The tour code panel's diff hardcoded
`oldContent={PAIR_STARTER_CODE}`, so both scripted edits (basic loop, then the N-guard fix) diffed
against the empty starter — the final Diff showed the *whole* program instead of just the guard the
student added.

- **✅ Advancing baseline (`TourPairCodingView.tsx`).** Added a `codeBase` diff comparator that freezes
  the previous completed code at the start of each new edit. Detection is at the sink level: a run of
  consecutive `setCode` ticks is the line-by-line typing of one edit; the first `setCode` after any
  other sink activity marks a new edit and snapshots `codeRef.current` as the baseline. `reset()`
  returns it to the starter. Diff now shows starter→basic for the first edit and basic→fixed (just the
  `N` guard) for the second. Notice copy updated "starter code"→"previous version".
- **Verification.** New test asserts the loop body already present in the prior version (`count = 0`)
  renders as *context*, not a `.diff-add` — proving the comparator advanced. `tsc --noEmit` clean; tour
  file green (18); full suite green apart from one pre-existing MentorStandalone flake that passes in
  isolation.

## ✅ Guided tour — Session 15: Exit-button placement, phone playback focus, code Source/Diff toggle (2026-07-13)

Three playtest follow-ups.

- **✅ Exit control no longer overlaps the modal CTA (`TourController.tsx`, `tour.css`).** On tall/narrow
  modals the floating bottom-right "Exit tour" chip sat over the primary CTA. Chosen fix (user picked
  option A): on **modal** steps the Exit control moves *inside* the modal action row (secondary button,
  left, via `.tour-modal-exit { margin-right:auto }`), and the floating chip renders **only** on
  highlight/playback steps that have no modal to host it. The two affordances never share a corner.
- **✅ Phone playback follows the action (`TourPairCodingView.tsx`).** On phones one beat only touches one
  of the stacked panels, so a visitor sitting on Chat saw nothing when a beat only edited the code. The
  script sinks now call a `focusPanel(...)` that switches the active phone panel to match each beat —
  `set-code`→Code, `terminal`→Terminal, chat events→Chat — so "step forward" always reveals what
  changed. No-op on desktop (all panels visible at once).
- **✅ Source/Diff toggle in the tour code panel (`TourPairCodingView.tsx`, `EditableCodePanel.tsx`,
  `DiffView`).** Added an optional `headerActions` slot to `EditableCodePanel`; the tour renders a
  Source/Diff toggle there once the code diverges from the starter (hidden while it's the untouched
  stub). Source (the live editor) stays the default; Diff shows a starter→current line diff. Mode falls
  back to source via the render-time adjust pattern when a step-back returns code to the starter (no
  setState-in-effect added — net-new eslint delta is zero).
- **Verification.** `tsc --noEmit` clean; full suite green (1254, +5); eslint on touched files back to the
  pre-existing baseline count. New tests: exit in-modal vs floating chip; phone focus-follow onto a
  code beat; Source/Diff toggle appearance + switching.

## ✅ Guided tour — Session 14: Phone support (nav drawer, session-view panel toggles) (2026-07-13)

The tour was unusable on phones: after landing on the dashboard, the `goto-practice` step highlighted
the `nav-practice` sidebar entry, but on phones the sidebar is a closed off-canvas drawer and the
hamburger that opens it is inert during the tour (the `TourSpotlight` linearity guard blocks every
click outside the highlighted target). Dead end. The two scripted session views also had no phone
layout, so their panels were cramped and unswitchable.

- **✅ Auto-open the nav drawer for `nav-*` steps (`AppShell.tsx`, `TourController.tsx`).** Exposed the
  active step's `highlight` through the tour context (new `useTourHighlight()`, returns null outside a
  `<TourController>`). On phones, when the highlight is a `nav-*` id, AppShell force-opens the drawer
  (`drawerVisible = drawerOpen || forceNavDrawer`) so the highlighted entry is on-screen and tappable.
  Every other entry and the footer stay guard-blocked, so the visitor still can't stray off the tour.
- **✅ Spotlight re-measures on `transitionend` (`TourSpotlight.tsx`).** A CSS transform (the drawer
  sliding in) moves the target without firing scroll/resize or tripping ResizeObserver, so the ring
  would stick at the off-screen start position. Added a capture-phase `transitionend` listener that
  re-measures once the slide settles, snapping the ring onto the entry.
- **✅ Phone panel toggles in the session views (`TourPairCodingView.tsx`, `TourMentorView.tsx`,
  `tour.css`).** Both now render the same `PanelToggle` the real views use on phones (Chat|Code|Terminal
  and History|Chat) and collapse to a single active panel. The pair-coding view auto-selects the panel
  each interface-highlight step describes (`pair-ui-code`→Code, `pair-ui-terminal`→Terminal,
  `pair-ui-chat`/`exercise-playback`→Chat) so each ring lands on a visible panel; the toggle is marked
  `data-tour-ui` so the guard permits free switching. New `.tour-hidden` utility collapses off-panel
  anchors.
- **Verification.** `tsc --noEmit` clean; full frontend suite green (1249). New tests: AppShell forced
  drawer for nav vs. modal/card/non-phone steps; pair-coding auto-select + manual toggle; mentor
  History|Chat toggle.

## ✅ Guided tour — Session 13: Date "-1 days" fix, run-output timing, typing indicator after tool calls (2026-07-12)

Three follow-up playtest fixes.

- **✅ "-1 days ago" on the current conversation (`demoData.ts`, `ConversationSidebar.tsx`).** Root cause:
  `daysAgoIso` anchored to a fixed wall-clock hour (16:42), which lands in the *future* for a viewer
  earlier in the day / across a timezone boundary — and `relativeDate` (elapsed-ms, timezone-agnostic)
  then floored a negative diff to `-1`. Replaced with `agoIso(days, minutes)` = `Date.now() - offset`,
  so every canned timestamp is strictly in the past regardless of timezone or time of day (active chat
  = 10 min ago → "today"). Also clamped `relativeDate` to `Math.max(0, …)` as a defensive guard against
  real client/server clock skew.
- **✅ Terminal output renders at the student's turn, not the tool call (`scripts.ts`).** Reordered both
  run blocks to `set-code → terminal → user-message → system(run_hidden_tests) → peer`. The student's
  own Run populates the terminal *before* they send, so the output is clearly theirs — not something
  the hidden-test tool call produced. A user message straight after a run now gets the quick `SHARE_MS`
  beat.
- **✅ Typing indicator persists across a tool call (`useChatHistory.ts`, `MessageList.tsx`, both tour
  views).** Added a `pending` flag to system chat entries; `MessageList` keeps the "Waiting for reply"
  indicator up while the latest entry is a pending (tool-use) notice, not just a user message. The tour
  marks all its tool-notice pills pending. Live error/"History cleared" system messages stay
  non-pending, so they still end the wait.
- **Verification.** `tsc --noEmit` + eslint clean on touched files; MessageList/useChatHistory/tour/
  sidebar suites green (76). Pre-existing steps/tourState/finale-copy failures untouched.

## ✅ Guided tour — Session 12: Stepped playback, top pill, never-block scroll, live input, dynamic dates, sidebar sort (2026-07-12)

Third playtest round — eight asks.

- **✅ Scroll is never disabled (`tour.css`, `TourSpotlight.tsx`).** The spotlight blocker bands and the
  modal overlay were `pointer-events: auto`, so a mouse wheel over them (post-exercise chat, My Skills
  under the `skills-intro` modal, mentor chat) hit a non-scrollable overlay and did nothing. Took the
  bands and `.tour-modal-overlay` to `pointer-events: none` (with `.tour-modal` re-enabling its own
  controls); linearity is now enforced solely by the capture-phase click/keydown guard, which a
  physical overlay can't provide for scroll without also eating it.
- **✅ Playback pill moved to the top (`tour.css`).** Pinned the transport to `top: 8px` centred, so it
  sits on the TopBar's title/Leave-Session line instead of overlapping the conversation as it fills the
  chat panel. Compacted the buttons to clear the ~52px bar.
- **✅ Stepped playback with a 5-control transport (`useTourScript.ts` rewrite, new `TourPlaybackBar.tsx`,
  both views).** The engine is now beat-oriented: it applies the first turn on mount then holds paused.
  Controls read `◀ · Auto-play · Pause · Skip to end · ▶`. Forward/back apply/rebuild one whole beat
  (back resets the sinks and instantly replays up to the target — never before the first turn). Added a
  `reset` sink (chat `clear` + starter code + empty terminal). Extracted the duplicated bar into one
  shared component.
- **✅ Chat input shown but inert (`tour.css`).** Swapped `.tour-chat .chat-input-row{display:none}` for
  `pointer-events:none`, so the panel shows the real message box + send button exactly like a live
  exercise but can't be typed into.
- **✅ Callout no longer runs off-screen (`TourSpotlight.tsx`).** The "Click here to continue" label is
  measured and centred under its target, then clamped inside the viewport — fixes the pair-coding
  Leave-Session callout bleeding off the right edge.
- **✅ 2 s beat before a tool-use pill (`scripts.ts`).** `withHumanPacing` now inserts a 2 s pause when a
  `system` (tool-notice) event follows a user turn, so the AI "reads then reaches for a tool" instead
  of snapping the pill in instantly.
- **✅ Tour conversation dates are relative to the tour day (`demoData.ts`).** `daysAgoIso` anchors the
  canned mentor history to now: the active "Comparing DNA sequences" chat is today, the others 2/5/8
  days back — no more frozen "20 days ago".
- **✅ Sidebar newest-first + starred filter (`ConversationSidebar.tsx`, `mentor-standalone.css`).**
  Replaced starred-pinning with a pure newest-first order (by `last_message_at ?? created_at`) plus a
  "★ Starred only" checkbox (shown only when a starred conversation exists) that filters the list,
  still newest-first. Applies to the real mentor view and the tour alike.
- **Verification.** `tsc --noEmit` clean; new/updated suites green (useTourScript 8, pair 10, mentor 6,
  sidebar 14). Pre-existing failures from the uncommitted `steps.ts`/`tourState.ts`/finale-copy
  iteration remain (stale wording assertions) — untouched, not from this work. Wants an in-browser look
  for the stepping UX and scroll behaviour.

## ✅ Guided tour — Session 11: Transparent overlay, chat-stick scroll, human pacing, terminal prompt (2026-07-10)

Second round of playtest polish (four asks).

- **✅ Interface fully visible during descriptions (`tour.css`).** The real culprit for the still-dark
  interface steps was `.tour-modal-overlay` inheriting `.modal-overlay`'s `rgba(0,0,0,0.6)` backdrop —
  so *every* modal step dimmed the whole screen regardless of the (already-transparent) spotlight
  bands. Dropped that dim to `transparent` and gave `.tour-modal` a strong `box-shadow` for
  separation. Also took `.tour-blocker--full` to fully transparent. Now the app is visible without
  obstruction whenever it's being described.
- **✅ Final bubble no longer clipped (`MessageList.tsx`, `ChatPanel.tsx`, both tour views).** Added an
  opt-in `stickToBottom` prop: in the auto-playing tour the newest content is pinned to the bottom as
  it grows (chat-style), so the last bubble's bottom + the list padding stay in view instead of being
  cut off below the fold. Off by default — live sessions keep their read-from-top (`block:'start'`)
  behavior. Both tour ChatPanels pass `stickToBottom`.
- **✅ Length-aware conversation pacing (`scripts.ts`).** Replaced the flat ~2.6 s inter-turn pauses
  with a `withHumanPacing` post-processor over a bare content timeline: a student turn waits to *read*
  the partner's last message + *type* its own reply (`REACT + 10 ms/char read + 14 ms/char type`,
  clamped 2.5–7 s); AI turns get a short fixed think (streaming carries the rest); runs and code-shares
  get their own beats. `useTourScript` is untouched, so its tests are unaffected. (Chose length-aware
  over a fixed 5 s interval — see reasoning in the reply.)
- **✅ Terminal shows a shell prompt (`scripts.ts`).** Each run now echoes `$ python submission.py`
  before its output, via a `{stream:'stdin'}` line (TerminalLine already renders `stdin` with the
  `$ ` prompt), so it reads like a real terminal session.
- **Verification.** Full frontend suite **1226/1226** green; `tsc --noEmit` clean. Visual pacing /
  scroll / overlay still want an in-browser look.

## ✅ Guided tour — Session 10: Fix mentor-chat hang + lighten spotlight darkening (2026-07-10)

Two playtest fixes.

- **✅ Mentor demo hang (`useTourScript.ts`, `useTourScript.test.ts`).** The mentor-chat playback
  started with the default `start: true`, so it kicked off on mount — where it hit a StrictMode race:
  the separate unmount-cleanup effect tore down the first scheduled timer during the mount → unmount →
  remount probe, and the start effect's `startedRef` one-way latch made the remount skip rescheduling.
  Result: `playing` stayed true but nothing was queued, so the demo hung until a manual pause/resume
  re-armed the cursor (exactly the reported symptom). Fix: dropped `startedRef` and folded
  `clearPending` into the start effect's own cleanup so the probe's remount reschedules the timer it
  tore down. `scheduleNext()` is idempotent and `cursorRef` persists, so ticks are never duplicated.
  Pair-coding was immune because it mounts with `start: false` and flips true later (a dep change, not
  a mount). New regression test renders the hook under `<StrictMode>`.
- **✅ Spotlight too dark (`tour.css`).** Highlight steps (interface intros + the "Leave session"
  button) darkened everything but the cutout at 55% black, hiding the app being described. The four
  cutout bands are now `transparent` — the glow ring alone draws the eye and nothing else on screen
  changes — while keeping `pointer-events: auto` for click-linearity. The modal-only full blocker was
  lightened 0.55 → 0.35 so the interface reads through.
- **Verification.** Full frontend suite **1226/1226** green; `tsc --noEmit` clean.

## ✅ Guided tour — Session 09: Playtest fixes (spotlight overflow, pacing, narrative reframe) (2026-07-10)

Fixes from a human playtest. Reworked the tour's story so it no longer implies MIRA leaves mistakes
unfixed, slowed the pair-coding session down, fixed the off-screen spotlight, and made the My Skills
step actually show what it points at.

- **✅ Spotlight overflow (`TourSpotlight.tsx`, `steps.test.ts`).** The glow ring and "Click here to
  continue" callout no longer bleed past the viewport's left edge for near-edge targets (sidebar nav
  buttons): the cutout still traces the true target, but the ring/callout are clamped inside the
  viewport (`EDGE` margin). Targets are also `scrollIntoView({block:'nearest'})`'d before measuring so
  a below-the-fold objective card is brought into view.
- **✅ Pair-coding pacing + interface intro (`steps.ts`, `TourPairCodingView.tsx`, `useTourScript.ts`,
  `TourController.tsx`, `tour.css`).** Before the chat starts, three new modal+highlight steps
  (`pair-ui-code` / `pair-ui-terminal` / `pair-ui-chat`) describe the editor, output panel, and
  partner one at a time. The conversation is **gated** until the `exercise-playback` step: `useTourScript`
  gained a `start` option, `TourController` now exposes `stepId`, and the view holds playback (and hides
  the Pause/Skip bar) until active — so the script no longer runs behind the intro modals. New
  `data-tour-id` anchors (`pair-code/terminal/chat`) via layout-neutral `.tour-anchor` wrappers.
- **✅ Script reorder + completion (`scripts.ts`).** The partner now opens by **restating the task**,
  the student proposes an approach, the partner agrees, and *only then* does the code populate. The
  student then **adds an `if` guard that skips `N` and finishes the exercise** (tests pass) — MIRA no
  longer leaves the bug unresolved. A 5 s hold on the completed session precedes the leave prompt.
- **✅ Narrative reframe → "shown with help" (`steps.ts`, `demoData.ts`, `scripts.ts`).** Since the fix
  came with the partner's nudge, the assessment caps the ambiguous-base criterion at **In progress —
  shown with help** (`partial` + `pending_unassisted`, a real MIRA concept), replacing the old "open
  misconception". The `assessment-explainer`, `skills-intro`, and `mentor-intro` modals were reworded
  to match. The mentor chat reframed: student asks *why N isn't a different base* (no "ran out of time"
  — MIRA has no timers), mentor explains the concept and builds a **solo** practice exercise to lock it
  in.
- **✅ My Skills visibility (`ObjectivesView.tsx`, `ObjectivesView.tour.test.tsx`).** During the tour
  every module/criterion is force-expanded, and each objective card carries a `data-tour-id`; the
  `skills-intro` step spotlights `objective-ambiguous-bases` so the "shown with help" hint is actually
  on screen.
- **Verification.** Full frontend suite **1225/1225** green; `tsc --noEmit` clean. In-browser
  walkthrough still recommended (visual pacing/overlay).
- **Tour copy lives in:** modal text → `frontend/src/tour/steps.ts`; chat/code/terminal scripts →
  `frontend/src/tour/scripts.ts`; My Skills data → `frontend/src/tour/demoData.ts`.

## ✅ Guided tour — Session 08: Finale, reload-resume, and end-to-end verification (2026-07-10)

Final polish once all 18 steps and both animated views exist (sessions 01–07). This session hardens
the finale branching, the mid-tour reload-resume, and the Back-button snap-back with fresh tests,
and runs the whole-feature verification (design §8).

- **✅ Finale modal (design §3).** Confirmed the `finale` step branches on `getToken()`:
  `TourController` renders `finaleBody(getToken() !== null)` — logged-out → "Log in or sign up to
  get started", logged-in replay → "You're all set". `endTour()` routes to `user-home` with a token
  else `login`, matching the CTA. Copy is intent-equivalent to the design sketch and voice-consistent
  with the rest of `steps.ts`; left as-is (pure copy, no change needed).
- **✅ Reload-resume test (`App.test.tsx`).** The existing tour-mode test only covered `welcome-dashboard`
  (which resumes at `user-home`, indistinguishable from the default home). Added a test that a
  **mid-tour** step (`practice-intro`) resumes at *that step's* anchor route (`practice`) with **no
  token**, does **not** render login, and does **not** call `validateToken` (`/auth/me`) — the
  zero-network resume guarantee (design §7). Asserts via the resumed history `miraRoute` + the
  practice-intro modal.
- **✅ Finale auth-branch test (`TourController.test.tsx`).** Two tests pinning the logged-out vs
  logged-in finale copy through the controller (not just the `finaleBody` unit), since the branch is
  controller behavior.
- **✅ Snap-back / linearity already covered.** `TourController.test.tsx` covers route-advance,
  unexpected-route snap-back to the anchor, the highlight linearity guard, and the exit chip; no
  gaps surfaced. The persistent Exit chip renders on every step type (modal, highlight, playback).
- **Verification.** Full frontend suite **1222/1222** green (+3 new); `npm run build` typechecks and
  bundles clean (tour views code-split: `TourController` 15.6 kB, both views ~1.3 kB each, lazy).
- **⚠️ In-browser manual walkthrough — pending a human.** The design §8 backend-stopped click-through
  (walk all 18 steps, confirm only highlighted elements clickable, both playbacks animate with
  Pause/Skip, network tab shows **zero** requests, finale exits to `login`; then logged-in "Replay
  tour" restores the real dashboard) requires a real browser + devtools and was **not** performed in
  this non-interactive environment. Each claim it checks is covered by automated tests
  (zero-network: `App.test` no-`/auth/me` + `demoData.test` fetch short-circuit; playback Pause/Skip:
  `TourPairCodingView.test`/`TourMentorView.test`; linearity + snap-back + finale routing:
  `TourController.test`), but the true end-to-end browser pass should still be run by a person before
  release.

## ✅ Guided tour — Session 07: `TourMentorView` + `MENTOR_SCRIPT` (2026-07-10)

Replaced the session-02 mentor placeholder with the real animated mentor chat. Recomposes the
*presentational* parts of `MentorStandaloneView` — canned `ConversationSidebar` + solo `ChatPanel`
(input hidden) under a Leave-only `TopBar` — driven by `useTourScript`. Mounts **no** WebSocket and
makes **no** fetches, so the zero-network guarantee (design §7) holds. Closes the loop the
pair-coding exercise opened.

- **✅ `frontend/src/tour/scripts.ts`.** Added `MENTOR_SCRIPT: ScriptEvent[]` encoding design §4's
  mentor beats: greeting `peer-stream` → student review-request `user-message` → `system` pill
  (**verbatim** `list_student_exercises` `TOOL_NOTICES` copy) → grounded `peer-stream` naming the
  ambiguous-base (`N`) gap with a Socratic diagnostic question → student `user-message` revealing the
  misconception → mentor `peer-stream` naming the fix + offering practice → `system` pill (**verbatim**
  `create_exercise` copy) → `peer-stream` posting the clickable `[Practice: handling unknown bases]
  (#/exercise/501)` link. Exports `LIST_STUDENT_EXERCISES_NOTICE`, `CREATE_EXERCISE_NOTICE`,
  `MENTOR_PRACTICE_EXERCISE_ID` (501 — matches the canned profile's targeting exercise in `demoData.ts`).
- **✅ New `frontend/src/tour/TourMentorView.tsx`.** One `useChatHistory('Mentor')` driven by
  `useTourScript(MENTOR_SCRIPT)`; renders `TOUR_CONVERSATIONS` in `ConversationSidebar` (no-op
  callbacks), a solo `tour-chat` `ChatPanel` with no-op `onSend` + no-op `onExerciseLaunch` (the
  latter intercepts the practice link's click so it stays inert/decorative), and the floating
  **Pause / Skip-to-end** bar. Calls `useTour().advance()` from the script's `onDone`. `App.tsx`
  already lazy-imports this path, so no App edit was needed.
- **Verification.** New `TourMentorView.test.tsx` (6 tests, `vi.useFakeTimers()`): canned sidebar
  titles render; playback shows both tool-notice pills byte-for-byte; the `create_exercise` link
  renders with the right href and clicking it neither changes the hash nor navigates; Pause halts +
  Skip flushes the full transcript; `advance()` fires exactly once on completion; chat input hidden
  (injected the `.tour-chat` rule so `toBeVisible()` reflects the real mechanism). Full suite
  **1219/1219** green; `npm run build` typechecks/bundles clean.

## ✅ Guided tour — Session 06: `TourPairCodingView` + `PAIR_CODING_SCRIPT` (2026-07-10)

Replaced the session-02 pair-coding placeholder with the real animated exercise. Recomposes the
*presentational* panels of `PairCodingView` — read-only `EditableCodePanel`, `TerminalPanel`,
solo `ChatPanel` (input hidden) under a Leave-only `TopBar` — driven by `useTourScript`. Mounts
**no** WebSocket and makes **no** fetches, so the zero-network guarantee (design §7) holds.

- **✅ New `frontend/src/tour/scripts.ts`.** `PAIR_CODING_SCRIPT: ScriptEvent[]` encoding design §4's
  four beats of the DNA mismatch-counting driver exercise: (1) `set-code` types out a correct
  *basic* comparison loop + a `[CODE CHANGE]` `user-message`; (2) a `terminal` Run showing the
  student's own stdout `Mismatches: 2` on a no-N case (no test harness on Run); (3) a `system` pill
  with the **verbatim** `run_hidden_tests` `TOOL_NOTICES` copy, then a `peer-stream` **behavioural**
  leading question about unknown bases — never "tests failed"/assertion leakage (§5 fidelity); (4) a
  tentative, incomplete `user-message` leaving N-handling unresolved (session ends in progress,
  seeding the mentor chat + profile misconception). Exports `PAIR_STARTER_CODE` + `RUN_HIDDEN_TESTS_NOTICE`.
- **✅ New `frontend/src/tour/TourPairCodingView.tsx`.** Wires one `useChatHistory` + `setCode`/
  `setTermLines` into `useTourScript(PAIR_CODING_SCRIPT)`; read-only editor, `tour-chat` chat with a
  no-op `onSend`, floating **Pause / Skip-to-end** bar (`.tour-playback-bar`, now fixed-positioned
  in tour.css). Calls `useTour().advance()` from the script's `onDone`. `App.tsx` already lazy-imports
  this path, so the route now resolves to the real view with no App edit.
- **Verification.** New `TourPairCodingView.test.tsx` (6 tests, `vi.useFakeTimers()`, CodeMirror
  queried by role like `PairCodingView.test.tsx`): playback fills editor→terminal→chat in order; the
  `run_hidden_tests` pill renders byte-for-byte; the AI line is a question with no "tests failed"/
  "assert" leakage; Pause halts + Skip flushes the full transcript; `advance()` fires exactly once
  on completion; chat input hidden (injected the `.tour-chat` rule so `toBeVisible()` reflects the
  real mechanism). Updated the App remap test's stale placeholder `data-testid` selector to the real
  editor. Full suite **1213/1213** green; `npm run build` typechecks/bundles clean (view lazy-chunks
  at 4.5 kB).

## ✅ Guided tour — Session 05: `useTourScript` playback hook (2026-07-10)

The reusable playback engine both animated tour conversations (pair-coding 06, mentor 07) will
share. Builds only the hook + tests — no view consumes it yet.

- **✅ New `frontend/src/tour/useTourScript.ts`.** Exports the `ScriptEvent` union (design §6:
  `user-message`, `peer-stream`, `system`, `set-code`, `terminal`, `pause`) and a view-agnostic
  `TourScriptSinks` (the `useChatHistory` mutators plus optional `setCode`/`setTermLines` and an
  `onDone`). On mount it **compiles** the timeline once into a flat `{delay, apply}[]`: `peer-stream`
  → 3-word `appendPeerDelta` chunks (~60ms, spacing preserved so deltas concatenate verbatim) +
  `endPeerStream`; `set-code` → per-line prefix `setCode`; `terminal` → per-line `setTermLines`
  appends; `user-message`/`system` → single mutator; `pause` → empty tick. A chained-`setTimeout`
  cursor walks the ticks. Returns `{playing, done, pause(), resume(), skipToEnd()}`: **pause** clears
  the pending timer (cursor unmoved → resume reschedules from it); **skipToEnd** synchronously
  applies all remaining ticks with no timers, sets `done`, fires `onDone` once; **unmount** clears
  the pending timer in the effect teardown (no post-unmount updates / act warnings). Latest sinks
  read via a ref so the compiled timeline never rebuilds.
- **Verification.** New `useTourScript.test.ts` (5 tests, `vi.useFakeTimers()`, intermediate-state
  assertions per root CLAUDE.md): user-message → typing gap → growing streamed bubble ending in
  `endPeerStream`; `system` verbatim copy; `pause()` freeze + `resume()` from same cursor;
  `skipToEnd()` full transcript/terminal/code + single `onDone`; unmount clears timers. Hook suite
  green; `npm run build` typechecks/bundles clean. Full suite 1206/1207 — the one miss is a
  pre-existing full-suite-concurrency flake in `MentorStandaloneView.test.tsx` (`conv_id` timing),
  passes in isolation and is unrelated to this new, as-yet-unimported hook.

## ✅ Guided tour — Session 04: `TourController`, `TourSpotlight`, full `steps.ts`, `tour.css` (2026-07-10)

The overlay engine that drives the tour's modal + highlight steps. With this the whole shell
portion of the tour runs end to end (welcome → sidebar/card highlights → assessment explainer →
My Skills → informational modals), using the routes (02), canned data (03), and flag/entry points
(01). The two animated session views stay placeholders until 06/07; their `exercise-playback` /
`mentor-playback` steps are the natural handoff points (no overlay is drawn over them).

- **✅ `steps.ts` — full `TOUR_STEPS`.** Added `TourStep`/`Advance` types and the 17-step table
  (design §3) with markdown modal copy and `data-tour-id` highlights. `Advance` is
  `modal-close | route | playback`; every `{on:'route'}` step's target equals the *next* step's
  route (enforced by test). Added `routeForStep(stepId)` for the reload-resume map and
  `finaleBody(hasToken)` for the login vs. logged-in finale branch. `remapRouteForTour` kept.
- **✅ New `TourController.tsx`.** Holds the current step in state (seeded from `getTourStepId()`),
  renders its modal (`.modal-overlay`/`.modal` + `useBackdropClose`, body via `renderMarkdown`)
  and/or the spotlight, plus a persistent "Exit tour" chip. `TourContext` exposes
  `advance()`/`exitTour()` (`useTour()` for the future playback views to call on completion).
  `advance()` persists + moves to the next step (or `endTour()` at the finale). A `useEffect([route])`
  advances `{on:'route'}` steps when the route matches and **snap-backs** (`navigate(step.route)`)
  on any off-script route (browser Back). **Playback steps draw no overlay** so the session view's
  own Pause/Skip stay clickable.
- **✅ New `TourSpotlight.tsx`.** Polls `[data-tour-id]` at 200ms (targets mount after canned
  fetches resolve), measures the rect, renders four fixed blocker bands around a cutout + a
  `pointer-events:none` glow ring + a callout. Re-measures on resize / capture-phase scroll /
  `ResizeObserver` (guarded — jsdom lacks it). A capture-phase **click + keydown guard** enforces
  linearity: only the highlighted target or elements inside `[data-tour-ui]` can be
  activated. No-highlight (modal) steps render one full-viewport blocker beneath the modal.
- **✅ New `tour.css`** (imported in `index.css`). Blockers/ring/callout, exit chip, tour-modal
  layering (blockers z-2000 < modal z-2100 < chip z-2200), and the reserved playback bar +
  `.tour-chat .chat-input-row{display:none}` for 06/07. All tokens from `tokens.css`.
- **✅ `App.tsx`.** `getStartup()` now resumes at `routeForStep(getTourStepId())` (was interim
  fixed `user-home`); the rendered shell is wrapped in `<TourController route={route}>` when
  `isTourActive()`.
- **Verification.** New `TourController.test.tsx` (modal render + CTA advance/persist, outside-click
  blocked while the target fires, route-prop advance, unexpected-route snap-back, exit chip clears
  the flag + navigates) and extended `steps.test.ts` (table invariants, `routeForStep`,
  `finaleBody`). Updated the session-02 `App.test.tsx` remap test to sit at the realistic `goto-pair`
  step (the controller now correctly snap-backs a step-jumping navigation). Full suite green (1202);
  `npm run build` clean.

## ✅ Guided tour — Session 03: demo data + `authedFetch` seam + `ObjectivesView` conversion (2026-07-10)

Builds the single fetch seam that lets the reused real views render canned data with zero backend
calls during the tour (design §4/§5/§7), and moves My Skills onto that seam.

- **✅ New `frontend/src/tour/demoData.ts`.** Typed canned constants — `TOUR_STATS` (`/me/stats`),
  `TOUR_BANNER` (`/banner`, empty), `TOUR_EXERCISE_COUNTS` (`/exercises/counts`, all cards active),
  `TOUR_OBJECTIVES` (full `ObjectivesResponse`), `TOUR_CONVERSATIONS` (4 mentor titles for session
  07). `TOUR_OBJECTIVES` encodes the assessment story: a fully **mastered** objective, an
  in-progress one with **mastered+partial+not_observed** criteria, and an open **misconception** on
  the DNA ambiguous-base criterion with a targeting exercise. `optout_enabled:false` so the
  read-only tour view issues no (unmapped) optout call. `resolveTourFetch(input)` keys on the URL
  pathname → 200 JSON for mapped paths, synthetic 404 otherwise. Types imported **type-only** from
  the real views/lib so shapes can't drift and `auth.ts`→`demoData.ts` has no runtime import cycle.
- **✅ `auth.ts` seam.** Top of `authedFetch`: `if (isTourActive()) return resolveTourFetch(input);`
  before any network call.
- **✅ `ObjectivesView.tsx`.** Converted the `/me/objectives` load and both optout calls from raw
  `fetch`+`authHeaders` to `authedFetch`; relaxed the two `getToken()` gates to
  `getToken() || isTourActive()`; exported the response types for `demoData.ts` to type against.
- **Verification.** New tests: `demoData.test.ts` (each mapped path → 200 JSON matching the
  constant, unknown → 404, story assertions), `auth.test.ts` (+3: tour short-circuit with zero
  `fetch` calls, synthetic 404, normal network when untouring), `ObjectivesView.tour.test.tsx`
  (renders the canned profile tokenless with the tour flag, zero `fetch`). Existing
  `ObjectivesView.test.tsx` updated (auth mock gains an `authedFetch` passthrough) — authenticated
  behavior unchanged. Full suite green (1187); `npm run build` clean.

## 🔄 Guided tour — Session 02: `tour-*` routes, route remapping, App wiring (2026-07-10)

Adds the two tour session routes, the navigation remap, and the App plumbing so starting the tour
and clicking the (future-highlighted) pair-coding / mentor cards lands on purpose-built tour views
instead of the raw fetch/socket-heavy ones. Real tour views arrive in sessions 06/07; this session
ships identifiable placeholders.

- **✅ Routes.** `navigate.ts` `AppRoute` gains `'tour-pair-coding' | 'tour-mentor'`; `routeUrl.ts`
  gets matching `SEGMENT_BY_ROUTE` entries (round-trip through `parseHash`/`routeToHash`) and a
  deep-link fallback → `login` (a cold URL into a tour route has no tour context).
- **✅ New `frontend/src/tour/steps.ts`.** Minimal for now: `remapRouteForTour(parsed)` maps
  `exercise-list`/`kind:'pair_coding'` → `tour-pair-coding` and `mentor-standalone` → `tour-mentor`;
  everything else unchanged. Full `TOUR_STEPS` table lands in session 04.
- **✅ Placeholder views.** `TourPairCodingView` / `TourMentorView` — UI-only stubs (labelled div,
  `data-testid`), no fetch/socket, preserving the zero-network guarantee.
- **✅ `App.tsx` wiring.** Both routes added to `FULL_SCREEN`; lazy-loaded `renderRoute` cases (own
  bundle chunks, like `ReportingView`); `handleNavigate` applies `remapRouteForTour(next)` when
  `isTourActive()`; `getStartup()` resumes a mid-tour reload on the dashboard (INTERIM — session 04
  swaps in `routeForStep`) and the `validating`/`validateToken` gate is skipped when the flag is set,
  so a tokenless mid-tour reload doesn't bounce to login.
- **Verification.** New/updated tests: `steps.test.ts` (remap mappings), `routeUrl.test.ts` (new
  segments + login fallback), `App.test.tsx` (tour-active navigate → tour placeholder, and no
  `/auth/me` on tour startup). Full frontend suite green (1171); `npm run build` clean, tour views
  split into their own chunks.

## 🔄 Guided tour — Session 01: state, entry points, `data-tour-id` hooks (2026-07-10)

Foundation for the scripted client-side product tour (design in `.scratch/guided_tour/design.md`).
This session only: the tour-mode flag, the two entry points, and the `data-tour-id` targets later
sessions highlight. No overlay/scripted views yet — "Take a tour" sets the flag and lands on the
student dashboard with nothing tour-specific rendered.

- **✅ New `frontend/src/tour/tourState.ts`.** `mira:tour` sessionStorage flag storing
  `{ stepId }`; `isTourActive` / `getTourStepId` / `setTourStepId`; `startTour()` (sets first step
  `welcome-dashboard`, `navigate('user-home')`); `endTour()` (clears flag, routes to `user-home`
  with a token else `login`). Never reads/writes `mira:token`/`mira:role`/`mira:username`, so a
  logged-in replay is auth-safe. Full lifecycle tests in `tourState.test.ts`.
- **✅ Entry points.** `LoginView` gains a secondary "Take a tour" button → `startTour()`
  (`btn-secondary` + a `.login-tour` margin, no new tokens). `AppShell` gains a "Replay tour"
  footer button shown only for a student not already touring (`!managerMode && !isTourActive()`).
- **✅ Manager-in-tour rule.** `managerMode = role==='manager' && !impersonating && !isTourActive()`
  so a manager replaying the tour sees the **student** sidebar.
- **✅ `data-tour-id` hooks.** `nav-${section.id}` on each sidebar section button;
  `card-${slugify(label)}` on `SectionLandingView` cards; `topbar-leave` on the TopBar Leave button.
  Confirmed the target labels slugify to `card-pair-coding`, `card-mentor-chat`, `card-my-skills`
  (no mismatch). Cosmetic `data-tour-id` additions untested per the prompt beyond AppShell coverage.
- **Verification.** New/updated tests: `tourState`, `LoginView` (tour button), `AppShell` (replay
  visibility per role/tour state, `data-tour-id`s, manager-in-tour → student sidebar). Full
  frontend suite green (one unrelated MentorModal timeout under full-suite load, passes isolated);
  `npm run build` typecheck/bundle clean.

## ✅ Section-first navigation + dashboard home (2026-07-08)

Reworking navigation so **home stops mirroring the sidebar** and the card affordances lost in
the sidebar refactor (descriptions + exercise-availability greying) return. Sidebar is now
**section-first**; each multi-item section opens a card-grid landing page; single-item sections
link direct; home becomes a dashboard.

- **✅ Phase 1 — nav restructure.** `appShellNav.ts` rewritten from `NavGroup`/`STUDENT_NAV` to
  a richer `NavSection` model (`STUDENT_SECTIONS` / `MANAGER_SECTIONS`) that is the single source
  of truth for both the sidebar and the new landing pages, so the two can't drift. New generic
  `views/SectionLandingView.tsx` renders a section's card grid (title + `description`, with
  Practice cards greying via the extracted shared `lib/exerciseCounts.ts`). New landing routes
  (`practice`, `my-progress`, `account`, `content`, `people-progress`, `system`) added to the
  `AppRoute` union, `routeUrl.ts`, `App.tsx` `renderRoute`, and the `MANAGER_ONLY` guard.
  `AppShell` now renders section entries only (single-item Account → direct Settings link);
  active state via `memberRoutes`. `UserHomeView` / `ManagerHomeView` slimmed to a dashboard
  placeholder (real panels land in Phases 2–3).
- **Tests + verification.** New tests: `exerciseCounts`, `appShellNav` helpers,
  `SectionLandingView` (cards/descriptions/availability/nav). Rewrote `AppShell`, home-view, and
  `App` integration tests for section-first behavior. Frontend **1137 passed**, typecheck + prod
  build clean.
- **✅ Phase 2 — student dashboard + `GET /me/stats`.** New backend route aggregates
  completed-vs-available exercises (reusing a shared `exercise/state_aggregation.py` extracted
  from `exercise/routes.py`, so "finished" means the same on the dashboard and the exercise
  list) and mastered-vs-total objectives (from the same `get_student_objectives_view` the "My
  Skills" page uses, opted-out excluded). `UserHomeView` now renders progress + skills meter
  panels (each links to Practice / My Skills) and a quick-actions row, from `styles/dashboard.css`.
  Backend tests: `test_my_stats_route.py` (route + pure `summarize_objective_mastery`); the
  sync helper recreates the event loop defensively (an earlier suite file calls `asyncio.run`,
  which nulls it — see [[feedback_asyncio_run_route_tests]]). Frontend home-view tests updated.
- **✅ Phase 3 — manager dashboard + `/manager/stats/today`.** New endpoint returns current-UTC-day
  counts: distinct active students, visible messages, and exercises finished (DISTINCT
  user:exercise). `ManagerHomeView` now renders four panels — **In session now** (from
  `/manager/stats/live`, links to Reporting), **Today** (the new endpoint), **Class totals**
  (students / sessions / messages derived from `/manager/stats/summary`, links to Reporting), and
  **Quick actions** (Content / People & Progress / Reporting). Backend test
  `test_manager_stats_today.py`; frontend `ManagerHomeView.test.tsx` rewritten for the panels.
- **Deferred (needs design input, not built):** the **course-context** panel (active module +
  exercise/objective counts) and the class **mastery snapshot** were left out of the manager
  dashboard — both hinge on an "active module" selection with real UX latitude (which module is
  current, per-run vs per-module scope), and a true **distinct online-users** count would need
  `user_id` plumbed into `ConnectionManager` (conv_ids don't encode users). "In session now"
  approximates online via `/live` active conversations. These are good follow-ups once the
  module-selection UX is decided.

## ✅ Persistent sidebar app-shell navigation (2026-07-08)

Replaced the two flat card-grid home pages (each ~10 uniform tiles mixing unrelated
concerns) with a persistent left **sidebar app-shell** that groups navigation by purpose and
gives every page a consistent way back — retiring the inconsistent per-page "Back"/"Home"
buttons.

- **`components/AppShell.tsx` + `appShellNav.ts`.** The shell wraps every route except the
  `FULL_SCREEN` set in `App.tsx` (login + live WebSocket sessions: the four exercise kinds,
  test-out, mentor chat, code playground — these stay immersive with their own `TopBar`
  Leave-Session flow). Nav config is pure data: `STUDENT_NAV` (Practice / My Progress /
  Account) and `MANAGER_NAV` (Content / People & Progress / System / Account). Contents switch
  on role + the `mira:impersonating` flag; active link highlighting via per-link `isActive`
  (the four `exercise-list` links match on their `kind` state; TA Office Hours also lights on
  `persona-select`). Footer holds Log out, plus the notification bell and View-as-User in
  manager mode.
- **Header chrome consolidated into the shell.** Both home views lost their `<header>`
  (logout, bell, View-as-User) and the duplicated impersonation banner; `ManagerBanner` now
  renders in the shell on every student page a manager impersonates on and clears the flag on
  return (was a latent bug). Home views are now plain card dashboards.
- **Per-page back buttons removed** from 13 views; `ObjectivesView` and `ExerciseHistoryView`
  swapped their MIRA `TopBar` for an in-body `.view-title-row` keeping the HelpButton / star
  filter / student picker. `reporting.css` root switched `100vh/100dvh` → `flex:1` to fit the
  content pane.
- **Tests + verification.** New `AppShell.test.tsx` and `IssueNotificationBell.test.tsx`;
  updated App/home/settings/help/manager view tests. Frontend **1129 passed**, typecheck +
  build clean. Drove the running app under headless Chromium (Playwright): manager groups +
  footer, active highlighting, no back buttons, Reporting fits without horizontal scroll,
  View-as-User → student nav + banner, Return clears the flag, code-playground renders
  full-screen (no shell), and the ≤700px hamburger drawer opens.

## ✅ Manager Code Playground (2026-07-08)

A manager-only scratch runner: a pair-coding-style editor + terminal with **no chat and no
LLM**, so managers can confirm the Docker execution environment works and experiment freely.
Code runs in the same sandboxed container pool as every other MIRA code execution.

- **New `playground` conversation kind.** `kind_for_conv_id` maps the `playground-` prefix;
  `POST /conversations` accepts `kind: "playground"`; the run_code frame gate in `ws/handler.py`
  allows it. No persona/handler is registered (the playground never chats), and `on_run_code`
  already falls through to `_handle_code_emission` with no exercise bound — so execution reuses
  the existing run_code → `terminal_output` path unchanged.
- **Manager-gated at the socket.** `ws/routes.py` closes (4003) any `playground-*` frame from a
  non-manager, mirroring the existing `manager-assistant` guard.
- **Frontend `CodePlaygroundView`** — resolves one persisted playground conv_id per manager
  (`getOrCreatePlaygroundConvId`), a language dropdown (Python/Bash — the runner's two
  interpreters), Run button, `EditableCodePanel`, and a resizable `TerminalPanel`. Reached from
  a new "Code Playground" card on the manager home; route is manager-only + deep-link guarded.
- **Tests.** Backend: `test_playground.py` (kind mapping, run-without-exercise, join snapshot),
  plus run_code-gate and conversation-create cases. Frontend: `CodePlaygroundView.test.tsx`
  (join, run_code carries language+code, terminal render, empty-guard). Backend + frontend
  suites green; typecheck clean.

## ✅ Code-input fields in the exercise form use a real code editor (2026-07-08)

Every code-taking field in `ExerciseConfigView` is now a CodeMirror editor instead of a plain
`<textarea>`, giving syntax highlighting, auto-indentation, and line numbers. Fields switched:
starter/broken code, sandbox setup script (`before_script`), hidden tests, the hidden-tests
debug candidate solution, and each Predict & Run snippet's code. Prose fields (description,
manager prompt, broken-code answer key, task framing, completion criteria) stay as textareas.

- **New `components/code/CodeField.tsx`** — a lean CodeMirror form input (highlighting,
  auto-indent, line numbers, 32k-char cap, line wrapping, `aria-label` for accessible naming),
  without `EditableCodePanel`'s live-session chrome (nav bar, "Code" header, read-only notice).
- **Extracted `components/code/codeSetup.ts`** (`miraTheme` + `langExtension`) so the live
  editor and the form field render identically; `EditableCodePanel` now imports it.
- **Language wiring**: code/hidden-tests/candidate follow `starter_code_language`; the sandbox
  setup script is always `bash`; each snippet follows its own `language`.
- **CSS**: `.code-field` styled to sit in the form like a textarea (border, focus ring,
  scrolls past ~24rem).
- **Tests**: new `CodeField.test.tsx`; `ExerciseConfigView` tests drive the editors via a
  `setCodeField`/`readCodeField` CodeMirror-dispatch helper (with ResizeObserver/RAF stubs)
  instead of `user.type`/`fireEvent.change`, which don't drive contenteditable. Frontend
  **1108 passed**; typecheck, lint, and build clean.

## ✅ Course Sections: group modules within a run (2026-07-08)

Added a **Section** layer between `course_run` and `course_module` — a named, ordered group
of modules (e.g. "Bash", "Python") within one semester/run. Solves two needs: students can
collapse a whole language's modules at once, and the summarizer no longer drags one section's
learning objectives into another section's exercise sessions (token savings).

- **Data model (fresh DB, schema.sql edited directly — no migration).** New `course_sections`
  table (`course_run_id`, slug, title, position). `course_modules.section_id` is now
  `NOT NULL`; `course_objectives.module_id` is now `NOT NULL` too — the chain
  objective → module → section is total (no orphan modules/objectives; a section must exist
  before its first module). `delete_run` cascades sections; `delete_section` hard-cascades its
  member modules (mirroring `delete_module`).
- **Secondary-objective rule rewritten** (`summarizer._tiered_objectives_for_exercise`):
  secondary = LOs whose module is (a) in a **section containing ≥1 of the exercise's selected
  primary LOs**, and (b) already **started** (`_module_started`). Derived from the primary
  selection (not the exercise's module), so an exercise may span sections while a clean
  single-language exercise never pulls the other language's LOs. Replaces the old
  "all earlier modules by position" rule.
- **Manager UI** (`CourseConfigView`): a Sections panel (create / rename / delete-with-cascade
  / reorder) and a required Section selector on the Add Module modal. Backend section CRUD +
  reorder + delete-impact routes; `GET /courses/{slug}` returns `sections`; `ModuleRequest`
  requires `section_id`; `ObjectiveRequest`/candidate-approval require a module.
- **Student views** group and collapse by section: exercise list (`groupExercisesBySection`,
  section→module→cards with a section-level collapse toggle) and My Skills (`objectives_view`
  now returns nested `sections`; `ObjectivesView` renders section→module with a section
  collapse; Expand/Collapse-all drives both levels).
- **Course package** export/import round-trips sections (module `section_slug`,
  objective `module_slug` both required and validated).
- **Tests.** New section rule cases in `test_tiered_evidence_scope` (single-section excludes
  other section, multi-section primary loads both, started-gate excludes future module);
  section repo/route/package tests; frontend `groupExercisesBySection`, ObjectivesView, and a
  CourseConfig section-create test. A conftest autouse fixture auto-provides a default
  section/module when a repo-level test omits the parent (production always supplies it).
  Frontend **1104 passed**; backend suite green.

## ✅ Gate learning-evidence extraction + stop sweep churn (2026-07-06)

Two summarization-pipeline fixes.

- **Manager-owned sessions never write student evidence.** `maybe_run_pipeline` already
  skipped manager "test exercise" runs via `is_test_run`, but that flag isn't carried by a
  mentor popup opened *inside* a test run (a manager-owned child mentor session) nor by a
  manager "view as user" impersonation session (an ordinary student-kind session owned by the
  manager's own account — impersonation is a frontend-only sessionStorage flag, so the manager
  keeps their own token). Both were producing learning evidence attributed to the manager.
  Added a single owner-role gate at the `maybe_run_pipeline` chokepoint (`_owner_is_manager`
  via `user_repo.get_by_id`): manager owner → skip. Returns False (no suppression) when the
  role can't be determined, leaving the other gates in charge. Covers all trigger paths (WS
  end/archive/clear, sweep, parent→child popup).
- **Backstop sweep no longer recirculates abandoned sub-threshold sessions.** A session with
  too few new turns to summarize never advanced any watermark, so it stayed a permanent sweep
  candidate — re-dispatched every interval (cheap no-op, but churn + unbounded candidate-set
  growth). The summary watermark can't be reused to suppress it (`last_summarized_message_id
  > 0` is read elsewhere as "actually summarized" — exercise history, analytics). Added a
  distinct `sweep_settled_message_id` high-water mark (schema.sql, `set_sweep_settled_message_id`);
  the below-threshold branch records `max(message id)` there and the sweep query excludes
  sessions whose newest message doesn't exceed it. Self-healing: a returning student's new
  messages push `max_id` past the mark; the untouched summary watermark keeps the turn count
  cumulative.
- **Sweep ordering/comment corrected.** Message ids are a global autoincrement, so an
  un-summarized session's "backlog" (`max_id - watermark`, watermark 0) is really its absolute
  id = recency, not staleness (the old docstring claimed "most stale first" — inverted). Now
  `ORDER BY max_id DESC`, documented, with the starvation trade-off noted (acceptable — real
  sessions summarize synchronously; the sweep only backstops recent misses).
- **Tests.** `test_maybe_run_pipeline` (manager impersonation + popup skip, student-owned
  regression guard), `test_backstop_sweep` (settle excludes-until-new-messages, monotonic
  setter, end-to-end no-redispatch-then-resummarise), `FakeRepo` updated in
  `test_pipeline_trigger`. Full backend suite → **1801 passed**. Commits: `e93cb26` (manager
  gate), `0e9e4fb` (sweep settle).

## ✅ Resizable modals + backdrop-close guard (2026-07-06)

Fixed the Evidence modal closing when you drag its corner resize grip, then extended
resizability to the other content-bearing modals with the same behavior.

- **Root cause:** the overlay closed on any `onClick`. Dragging the native `resize: both`
  grip to shrink the modal releases the mouse over the backdrop; the browser fires a
  `click` on the overlay (common ancestor of press/release), dismissing the modal.
- **Fix:** new `useBackdropClose(onClose)` hook returns `{onMouseDown, onClick}` that closes
  only when press *and* release both land on the overlay itself (`target === currentTarget`).
  Ignores stray resize clicks; also makes inner `stopPropagation` unnecessary.
- **Applied to:** EvidenceModal (refactored onto the hook), PopupTranscriptModal, MentorModal,
  ReviewQueueModal, DebriefModal, HelpModal, DraftExerciseModal (dismiss disabled while
  drafting), and the four exercise description modals (Office Hours, Pair Coding, Broken Code,
  Predict & Run). Small confirm/report dialogs intentionally left non-resizable.
- **CSS:** each variant gets self-contained resize rules (explicit default `width`/`height`,
  larger `max-*` for drag headroom, `min-*` floor, non-visible `overflow`). Mentor modal
  disables resize in its phone-fullscreen breakpoint.
- **Tests:** `useBackdropClose.test.ts` (5), EvidenceModal drag/backdrop cases, HelpModal
  drag/backdrop cases. Full frontend suite green (1099); tsc + eslint clean.

## ✅ Frontend lint cleanup — 61 issues → 0 (2026-07-06)

Cleared all 61 ESLint problems (`cd frontend && npm run lint`), mostly from the
`eslint-plugin-react-hooks@7` React Compiler rules. Lint, `tsc --noEmit`, and the full
frontend suite (1086 tests) all green.

- **Mechanical** (test files/lib): removed unused params/imports, `let`→`const`, typed
  `any[]` mock-call destructures as `[string, RequestInit]`, `as any`→`as ServerMessage`;
  justified `eslint-disable` for the ANSI `no-control-regex` and the `no-this-alias`
  singleton in `wsTestUtils.ts`.
- **react-hooks/refs** (ref writes/reads during render): moved `ref.current = …` sync
  assignments into effects (`useWebSocket`, `useLeaveOnBack`, `OfficeHoursView`,
  `PairCodingView`, `AssessorView`, `BrokenCodeView`, `MentorStandaloneView`); read
  `routeState.mode` instead of a ref in render; replaced copy-ID timer refs in
  `ConversationSidebar`/`ExerciseHistoryView` with self-clearing effects.
- **react-hooks/set-state-in-effect**: prop-driven resets rewritten as "adjust state
  during render" with prev-key guards (`CodePanel`, `NavigatorCodePanel`, `EvidenceModal`,
  `CourseConfigView`, `ExerciseConfigView`); `ConnectionBanner` re-keyed on `isConnected`
  with grace reset in cleanup; `useIsPhone` → `useSyncExternalStore`; async loaders wrapped
  in inline IIFEs (`ExerciseDataFilesSection`, `UserManagementView`, `ObjectivesView`,
  `ExerciseListView`); `loading` states initialized to avoid sync resets.
- **Other compiler rules**: `DiffView` running line-number counter extracted to a pure
  helper (immutability); `useConvId` `useMemo([])`→lazy `useState` initializer
  (preserve-manual-memoization); `EMPTY_CODE_STATE`/`formatBytes` moved to `codeState.ts` /
  `exerciseDataFiles.ts` (react-refresh only-export-components); `EvidenceModal` `codeHistory`
  wrapped in `useMemo` (exhaustive-deps).

---

Older entries are in [PROGRESS_ARCHIVE.md](PROGRESS_ARCHIVE.md).

## ✅ Module review — Session 08: markdown export + documentation (2026-07-06)

Ran `.scratch/module_review/prompts/08_export_and_docs.md` — added the server-rendered
markdown export and wrote the feature's documentation (design §11, §8, §1–§2, §12).

- **Renderer** `backend/src/mira/course/module_review_export.py`:
  `render_review_markdown(review, findings, module, run, suppressions) -> str`, pure and
  deterministic (severity high→medium→low, then `created_at`/`id` within a group). Emits the
  header (module/run/timestamps/status/model), a check-summary table from `check_status`, one
  block per finding (title · check_code · state; affected entities; why it matters; proposed
  resolution; applied result when present), and a "Suppressed (N)" section listing the module's
  accepted/won't-fix titles. Suppressed-state findings are excluded from the severity sections.
  Table cells and headings are sanitized (pipes escaped, newlines collapsed) so special
  characters can't break structure.
- **Endpoint** `GET /courses/{run_slug}/module-reviews/{review_id}/export.md` — manager-gated,
  returns `text/markdown` with `Content-Disposition: attachment;
  filename="module-review-{module_slug}-{YYYY-MM-DD}.md"` (date from `started_at`); 404 on
  run mismatch like the detail endpoint.
- **Frontend**: "Export markdown" item in each review card's `CardMenu` (transient
  "Downloading…" label), using the `SettingsView.triggerDownload` blob pattern (auth-headed
  fetch → blob → object URL → synthetic `<a download>` → revoke).
- **Docs**: new `docs/module-review.md` (manager-oriented guide — the one question the review
  answers, the deterministic/aggregated/AI check catalog with the if/else-vs-classes example,
  what it deliberately does not re-judge, findings/resolve/accept/suppress + precondition-checked
  Apply, history/export/delete). Updated `backend/CLAUDE.md` structure notes (new `course/`
  bullet covering the module-review service/export/fixes/fingerprint modules; added
  `module_review_repository.py` to the `storage/` line). Verified `backend/prompts/CLAUDE.md`
  already lists `review_exercise_evidence` + `exercise_kind_evidence` (session 03 registered
  them).
- Tests: `backend/tests/test_module_review_export.py` (9 renderer cases — full render + ordering,
  applied-result, suppressed exclusion, empty/no-check/no-model, special chars, suppressed-only)
  and 2 route cases + a non-manager-403 entry in `test_course_routes.py`; a 2-case export block
  in `ModuleReviewPanel.test.tsx` (blob download + failure). Frontend suite green (79 files /
  1086 tests). Backend: new tests + module-review suite green; the only full-suite failures were
  pre-existing Docker-runner container-lifecycle flakes (409 under load), which pass in isolation.

## ✅ Module review — Session 07: frontend findings UI (2026-07-06)

Ran `.scratch/module_review/prompts/07_frontend_findings_ui.md` — replaced the placeholder
findings summary in `ModuleReviewPanel.tsx` with the full severity-grouped findings report
(design §1 steps 4–6, §7, §8). All state stays inside the panel; no global stores.

- **Findings list**: findings grouped high → medium → low (excluding `suppressed`). Each card
  shows a severity badge, check-code chip, source chip (Deterministic / Aggregated / AI),
  entity chips (label + strike-through "(deleted)" when `exists === false`), a clickable title
  that expands the markdown-rendered explanation + proposed resolution (via `lib/markdown`
  `renderMarkdown`), and a state badge for resolved/accepted/applied. Cards key by
  `finding_uid` and the expansion `Set` is separate state, so it survives a polling refresh
  that appends findings.
- **Per-finding actions** (state + `fix_kind` driven): Apply (opens a confirm modal rendering
  the concrete change per fix kind — `set_criterion_verb` verb diff, `update_exercise_targeting`
  add/remove criterion labels, `set_entity_window` current→proposed window), Resolve, Accept
  (won't fix), Reopen. Apply 200 swaps the finding to `applied` in place; 409
  `precondition_failed` shows the reason in the modal and offers Resolve/Accept fallbacks.
  Resolve/Accept/Reopen POST and swap in the returned finding; 409 (applied) surfaces inline.
- **Suppressed row**: collapsed "N suppressed findings" toggle rendering the same cards (Reopen).
- **Manage accepted findings** disclosure: lists `GET .../review-suppressions` (check chip,
  title, date) with per-row delete via `ConfirmDeleteModal`; notes deleted suppressions
  re-surface.
- CSS: findings-report styles appended to `styles/module-review.css`, reusing existing
  severity/badge tones (no new palette).
- Tests: 14 new cases in `ModuleReviewPanel.test.tsx` (grouping/order, "(deleted)" chip,
  markdown expansion, all three apply-modal fix kinds, apply success + 409 precondition path,
  resolve/accept transitions, suppressed row expand/collapse, suppression list + delete,
  expansion survives a poll append). Full suite green: 79 files / 1084 tests; lint + tsc clean.

## ✅ Module review — Session 06: frontend AI-review tab (2026-07-06)

Ran `.scratch/module_review/prompts/06_frontend_panel.md` — the manager-facing frontend shell
for the AI module review (design §10): a new tab, review history, trigger, live polling, and a
placeholder findings summary (the real findings list + per-finding actions are session 07).
TDD throughout; full frontend suite green (79 files, 1071 tests); `tsc --noEmit` clean; new
files lint-clean. REST only — no `lib/protocol.ts` / WebSocket changes. Only frontend touched.

- **New tab** in `views/CourseConfigView.tsx`: `TabKey` union extended with `'review'`, `TABS`
  gains `{ key: 'review', label: 'AI review' }`, tab body renders `<ModuleReviewPanel>` gated on
  a selected module (the existing "select a module" empty state covers the no-selection case).
- **`components/manager/ModuleReviewPanel.tsx`** (new, self-contained; props
  `{ runSlug, module, headers }`, raw `fetch` + the view's `authHeaders`):
  - Loads `GET .../modules/{id}/reviews` on mount + module change; resets selection first so a
    stale poll can't outlive a module switch; auto-selects the most-recent review. Cards show a
    status badge (running/complete/partial/failed), start time, uid, severity counts, and
    open/total, with a `CardMenu` (⋯ → Delete).
  - **Run review** button (extraction-pattern spinner; disabled while triggering or any review is
    running): POST → 202 inserts the returned summary at top + selects it; 409 → "already running"
    modal.
  - **Selected review detail** from `GET .../module-reviews/{id}`: status line, one progress chip
    per canonical check code (pending `…` / ✓ / ✗ / skipped `—` from `check_status`), and a
    placeholder findings summary (severity counts + `suppressed_count`) for session 07 to replace.
  - **Polling**: `useEffect` keyed on the selected review id + its `status === 'running'`;
    `setInterval(fetchDetail, 2500)`, cleared on unmount / module change / terminal status;
    overlapping fetches guarded by a ref, post-unmount state writes guarded by a mounted ref.
    Polled detail folds `status`/`check_status`/counts back into the history list.
  - **Delete** via `ConfirmDeleteModal` → DELETE; 409 (running) surfaces as an inline error and
    keeps the card; success removes it.
- **CSS**: new `styles/module-review.css` (two-column history/detail layout, status + check
  chips), imported in `styles/index.css`.
- Tests (`ModuleReviewPanel.test.tsx`, 10): history ordering + counts; empty state; trigger 202
  insert/select; trigger 409 modal; per-check chips reflect `check_status`; delete confirm + 409
  inline error; and three fake-timer polling tests asserting call counts + intermediate state
  (polls while running, stops on completion, stops on unmount, reloads + cancels on module change).

## ✅ Module review — Session 05: apply-fix handlers + apply endpoint (2026-07-06)

Ran `.scratch/module_review/prompts/05_apply_fix_handlers.md` — the fix-handler registry
(design §7) and the `POST .../findings/{finding_id}/apply` endpoint (design §8). Core safety
contract: **the module may have changed since the review ran** — every handler re-resolves
entities by uid, compares against the `expected_*` precondition snapshot in `fix_payload_json`,
and raises `FixPreconditionError` (→ 409) rather than applying a stale edit. TDD throughout;
full backend suite green (1757 passed, 27 skipped).

- **New module** `course/module_review_fixes.py`: `FixPreconditionError`, `FixContext`
  (repos + run + module + user_id), `FIX_HANDLERS: dict[str, FixHandler]` — the three shipped
  kinds only (design §12 item 5, no speculative kinds):
  - `set_criterion_verb` — precondition: criterion exists by uid AND verb still `literal` AND
    label unchanged; action: `update_criterion(verb=payload verb)`.
  - `update_exercise_targeting` — precondition: exercise exists AND current
    `objective_criteria_uids_json` (parsed) == snapshot; action: apply add/remove criterion-uid
    lists. Implicit-all subsets (empty list == all criteria) are materialized to the full list
    minus the removed uid before persisting; only affected objective slugs are rewritten.
  - `set_entity_window` — precondition: material/exercise exists AND current
    `available_from`/`until` == snapshot; action: set the proposed (review-time clamped) window.
  Each returns the `applied_result` dict recorded on the finding.
- **Apply endpoint** (`course/routes.py`)
  `POST /courses/{run_slug}/module-reviews/{review_id}/findings/{finding_id}/apply`: 400 when no
  `fix_kind` (or unknown stored `fix_kind`, defensive); 409 `{"code":"already_applied"}` on
  state `applied`; `FixPreconditionError` → 409 `{"code":"precondition_failed","reason":...}`
  with the finding untouched; success → `state='applied'` + `applied_result`, body
  `{finding, result}`. Allowed from `resolved`/`accepted`/`suppressed`; an accepted/suppressed
  apply also deletes the matching suppression. 404 when the finding isn't in the review
  (`_load_finding`).
- **Repo getters added**: `ExerciseRepository.get_by_uid`, `CourseRepository.get_material_by_uid`.
- Tests: 12 handler unit tests (`test_module_review_fixes.py`) — each kind's apply-mutates path
  and its precondition-refusal paths (verb already set, label edited, targeting changed, window
  moved, entity deleted) asserting **no mutation**; add+remove in one payload; implicit-all
  materialization. 8 route tests (`test_course_routes.py`) — apply mutates + records; 409
  precondition_failed leaves finding open; 400 no fix_kind; 409 already_applied; 400 unknown
  fix_kind; apply-from-accepted removes suppression; 404 not-in-review; apply added to the
  non-manager 403 sweep.

## ✅ Module review — Session 04: manager-facing REST routes (2026-07-06)

Ran `.scratch/module_review/prompts/04_rest_routes.md` — the manager REST surface for module
reviews (design §8), added as a delimited "Module reviews" section in `course/routes.py`. All
endpoints `Depends(require_role("manager"))`. TDD throughout; full backend suite green.

- **Routes** (`course/routes.py`):
  - `POST /courses/{run_slug}/modules/{module_id}/reviews` → 202 summary (delegates to
    `ModuleReviewService.start_review`); `ModuleReviewAlreadyRunning` → 409
    `{"already_running": true, "message": ...}` (top-level body via `JSONResponse`); 404 unknown
    run/module.
  - `GET .../modules/{module_id}/reviews` → most-recent-first summaries, each with flattened
    `counts` `{high,medium,low,open,applied,resolved,accepted,suppressed}` (all keys present).
  - `GET /courses/{run_slug}/module-reviews/{review_id}` → review (parsed `check_status`) + full
    findings, each entity ref annotated `exists: bool` (resolved against live run
    objectives/criteria/materials/exercises/modules) + `suppressed_count`; 404 on run mismatch.
  - `DELETE .../module-reviews/{review_id}` → 204; 409 when `running`.
  - `POST .../findings/{finding_id}/resolve|accept|reopen` → updated finding; accept upserts a
    suppression (`create_suppression` by fingerprint), reopen from accepted/suppressed deletes the
    matching suppression; 409 on `applied`; 404 when the finding isn't in the review.
  - `GET .../modules/{module_id}/review-suppressions` + `DELETE .../review-suppressions/{id}`
    (204; 404 unknown).
  - Response shaping via `_dump_review` / `_dump_finding` / `_review_summary` / `_flatten_counts`.
- **Wiring**: `app.state.module_review_repo = module_review_repo` in `server.py` so the DB-backed
  routes reach the repo (the trigger route uses `app.state.module_review_service`).
- **Name-collision fix**: the new by-id module resolver is `_module_by_id_or_404` — the file
  already had a slug-based `_module_or_404` (indexing routes); the appended duplicate was
  shadowing it and 404ing indexing. Renamed.
- Tests: 13 new in `test_course_routes.py` — trigger 202/404/409; history ordering + counts;
  detail findings/`exists`/`suppressed_count`/run-mismatch 404; delete→detail 404; delete-running
  409; resolve/accept/reopen incl. suppression created on accept & removed on reopen; transition
  on `applied` → 409; finding-not-in-review 404; suppression list/delete/404; all endpoints reject
  non-manager (403). DB-backed via direct sqlite inserts; trigger via a fake service swapped onto
  `app.state.module_review_service` (established pattern).

## ✅ Module review — Session 03: exercise-evidence AI check (2026-07-05)

Ran `.scratch/module_review/prompts/03_ai_checks_prompts.md` — the review's single AI check,
`exercise_evidence`: one small structured-output LLM call per non-archived module exercise
judging, per targeted criterion, whether the exercise's actual content can elicit clear
mastery evidence (catches an exercise formally targeting a "define a class" objective while
the task only writes an if/else script). TDD throughout; full backend suite green
(1725 passed, 27 skipped).

- **Shared fragment** `prompts/shared/exercise_kind_evidence.md` (new): verb×exercise-kind
  fit table + per-kind evidence strengths/pitfalls condensed from `docs/authoring-exercises.md`
  (incl. the navigator assisted-demo `partial` cap). Injected via `{exercise_kind_evidence}`.
- **Prompt** `prompts/pipeline_workers/review_exercise_evidence.md` (new): pipeline worker,
  placeholder `{input_json}` (exercise content + resolved targeted objectives/criteria +
  module context), injects `{verb_evidence_standards}` + `{exercise_kind_evidence}`; numbered
  steps (understand the task → per-criterion outlook `clear`/`capped_partial`/`unlikely` →
  overall verdict → suggested changes → optional add/remove targeting). Both registered in
  `prompts/CLAUDE.md`.
- **Service** (`course/module_review_service.py`): Pydantic `ExerciseEvidenceReview` /
  `CriterionEvidenceOutlook` + `EXERCISE_EVIDENCE_OUTPUT_CONFIG` (Anthropic-safe schema).
  `_run_ai_checks` now loops non-archived exercises sequentially — one uncached call each
  (`max_tokens=16384` runaway guard, model via `module_review_model`→`settings.model`,
  `user_id`=triggering manager). Unknown criterion uids dropped ("recover, don't discard").
  One medium `exercise_evidence` finding per exercise with verdict `weak` or any targeted
  criterion `unlikely`; entity refs = exercise + affected criteria; resolution from
  `suggested_changes`; `fix_kind="update_exercise_targeting"` only when add/remove non-empty
  (payload carries current `objective_criteria_uids_json` as `expected_criteria_uids_json`).
  Fingerprint keys on the exercise uid alone (new `fingerprint_uids` override on `_emit`) so
  which criteria are flagged doesn't re-fire an accepted finding. One audit row per call
  (`entity_id=…/exercise:<uid>`); a failed call writes a failed audit row, marks
  `exercise_evidence` failed, and the loop continues (run → `partial`). No LLM/prompt-loader
  wired ⇒ AI check absent (deterministic-only construction unchanged); LLM present + no
  exercises ⇒ `skipped`. `_ReviewContext` gained `objectives_by_slug` + `targeted_objectives`.
- Tests: 8 new in `test_module_review_service.py` (FakeLLM) — finding+fix+audit, all-clear→no
  finding, unknown-uid drop, subset vs. all-criteria prompt resolution, one failing call
  leaves others intact→`partial`, suppression insert-as-suppressed, skip when no exercises.

## ✅ Module review — Session 02: service lifecycle + deterministic & aggregated checks (2026-07-05)

Ran `.scratch/module_review/prompts/02_service_deterministic_checks.md` — the review
pipeline's service skeleton plus the four deterministic and two aggregated checks (no LLM;
`exercise_evidence` is session 03, left as the no-op `_run_ai_checks` hook). TDD throughout;
full backend suite green (1717 passed, 27 skipped).

- **`course/verb_kind_fit.py`** (new): pure `evaluate_verb_kind_fit(kind, mode, verbs)`
  returning `VerbKindFitIssue`s (blocking/advisory) — the verb×kind rules previously
  duplicated in `mentor.py::_validate_verb_fit` and `frontend/verbFit.ts` now live once
  (backend blocking rules authoritative). `_validate_verb_fit` refactored to call it and
  compose the same `Error:`/`Note:` strings (existing mentor tests regression-cover this).
- **`course/coverage.py`** (new): `untargeted_criteria(objective_slug, criteria,
  targeting_exercises)` — the orphan-criterion computation extracted from
  `routes.py::_untargeted_criteria` (now a thin adapter) so routes and the review share it.
- **`course/module_review_service.py`** (new) per design §6: `PIPELINE_NAME="module_review"`,
  `ModuleReviewAlreadyRunning`, `ModuleReviewService`. `start_review` guards (in-flight
  set + `asyncio.Lock`), creates the row, `tasks.spawn`s `_run_review`, returns immediately
  (first background-spawn + poll pipeline; the row's own status is the poll target).
  `_run_review` runs each check in its own try/except (a failure marks only that check
  `failed`), records `check_status` per check, and sets final status
  (`complete`/`partial`/`failed`) + `finished_at` + guard release in `finally`, never raising.
  `fail_orphaned_running` delegates to the repo.
- **Deterministic checks**: `criterion_lint` (approved objectives; `set_criterion_verb` fix
  for `verb_label_mismatch`), `orphan_criterion` (shared coverage helper, high), `verb_kind_fit`
  (new module, blocking→high / advisory→medium), `date_window` (windows outside module window
  with `set_entity_window` clamp fix, `until<from`, `scheduled` without `available_from`,
  module-vs-run window). Suppressions loaded once at run start; matches inserted `suppressed`.
- **Aggregated checks**: `material_support` (latest `objective_material_summaries` per
  objective/criterion: unsupported→high, weak→medium, flagged→medium; `skipped` when indexing
  never ran, with a "generated by indexing on {date}" note) and `pipeline_freshness`
  (indexing/extraction never run for a module with materials, and materials modified after the
  last indexing run — low).
- **Wiring** (`server.py`): construct `ModuleReviewRepository` + `ModuleReviewService`, stash
  on `app.state.module_review_service`, `await fail_orphaned_running()` at startup. Config key
  `module_review_model` added (plumbed; unused until session 03).
- Tests: `test_verb_kind_fit.py` (7), `test_coverage.py` (7), `test_module_review_service.py`
  (7 — happy path across all six checks, material_support skip + freshness, per-check failure
  isolation → partial, in-flight 409, spawn→complete, suppression insert-as-suppressed, empty
  module all-skipped→complete).

## ✅ Module review — Session 01: schema, repository, fingerprint util (2026-07-05)

Ran `.scratch/module_review/prompts/01_schema_repository_fingerprint.md` — the storage
foundation for the AI "module review" feature (no service/routes/LLM yet). TDD throughout;
full backend suite green (1696 passed, 27 skipped).

- **Schema** (`storage/schema.sql`): three new tables + two indexes per design §3 —
  `module_reviews` (status + per-check `check_status_json` progress), `module_review_findings`
  (`ON DELETE CASCADE` off the review; entity_refs are uid+label snapshots, not FKs), and
  `module_review_suppressions` (per-module won't-fix store, `UNIQUE (module_id, fingerprint)`).
- **Fingerprint util** (`course/module_review_fingerprint.py`): pure
  `compute_fingerprint(check_code, entity_uids, salient="")` — `sha256` over check code +
  sorted uids + salient, 24 hex chars. Stable, order-independent, discriminated by check_code
  and salient (design §4).
- **Repository** (`storage/module_review_repository.py`): frozen dataclasses `ModuleReview` /
  `ModuleReviewFinding` / `ModuleReviewSuppression` (JSON columns parsed to Python values).
  Reviews: create/get/get_by_uid/list (most-recent-first)/delete, `update_review_status`,
  `record_check` (read-modify-write merge of `check_status_json`), `fail_orphaned_running`
  (running→failed, returns count). Findings: create/list/get, `update_finding_state`,
  `count_findings_for_review` (grouped by severity + state). Suppressions: `create_suppression`
  (`INSERT OR IGNORE`, idempotent), list, `list_suppression_fingerprints`, delete by id / by
  fingerprint.
- **Delete integration** (`course_repository.py`): `delete_module` and `delete_run` now also
  delete the module's findings (via review ids), reviews, and suppressions. Deleting a review
  cascades its findings but leaves module-scoped suppressions (design §5).
- Tests: `tests/test_module_review_fingerprint.py` (7) + `tests/test_module_review_repository.py`
  (14) covering CRUD/ordering, check merging, orphan-flip isolation, finding-state updates,
  suppression idempotency, and both delete-cascade paths.

## ✅ UAT Session 6 — mentor exercise links, session lookup, copyable Session ID (2026-07-05)

Ran `.scratch/uat/prompts/session_6_mentor_links_and_lookup.md` (UAT notes 13, 15, 9b, 45). TDD
throughout. Full backend + frontend suites green. Three commits (A links+wording, B tools,
C copy badge).

- **Part A — clickable exercise links (notes 13, 15):** the `create_exercise` tool result now
  hands back a ready-made `[title](#/exercise/ID)` launch link the mentor pastes verbatim. New
  `GET /exercises/{id}/student-view` resolves a link's bare id to the launchable student record
  (custom exercises visible only to their target user; shared exercises only inside their
  availability window; managers may preview). Frontend `lib/exerciseLinks.ts` parses
  `#/exercise/<id>` hrefs and `launchExerciseFromLink` fetches + launches; `MessageBubble`
  intercepts those clicks (external links untouched) via a threaded `onExerciseLaunch`. The
  `exercise_created` banner was reworded and given a "Start it now" launch action (system
  ChatEntry gained an optional `action`). Prompts (persona + authoring guide) now name existing
  exercises and link new ones, and the phantom "Exercise Library" is gone (drift tests added).
- **Part B — mentor session lookup (notes 9b, 45):** three new standalone-mentor tools —
  `list_mentor_sessions` (the student's past mentor chats), `get_session_summary(conv_id)`
  (stored summary; falls back to "use the transcript" when unsummarized, which most mentor chats
  are), and `get_session_transcript(conv_id)` (visible turns only, bounded to recent chars).
  Every by-id lookup enforces ownership via `get_session_owner` — a conv_id that isn't the
  student's returns a plain refusal, never content. Persona prompt documents the tools and the
  paste-a-Session-ID flow. (Did not extend the summarizer's scope — mentor sessions are only
  summarized when flagged, so the summary tool degrades gracefully.)
- **Part C — copyable Session ID (note 45):** the `conv:` badge in `ChatPanel` is now a
  click-to-copy button (clipboard API, 1.5s "Session ID copied" affirmation, descriptive
  title/aria-label) so students can paste it to the mentor for lookup.

## ✅ UAT Session 5 — share-with-mentor flow + per-exercise review queue (2026-07-05)

Ran `.scratch/uat/prompts/session_5_review_queue.md` (UAT notes 27-frontend, 29). TDD
throughout. Full backend (1638) + frontend (1042) suites green. Two commits (backend, frontend).

- **Backend — per-exercise start-review replaces the bundle:** new
  `SharedExerciseRepository.consume_share(share_id, user_id, conv_id)` consumes exactly one owned,
  still-pending share (vs `consume_pending_for_user` eating the whole queue). New
  `POST /mentor/start-review {id}` seeds a fresh `mentor-standalone-*` conv with the single
  `[SHARED EXERCISE]` marker (so Session 4's marker-keyed first turn fires), titles it
  "Reviewing <exercise>", consumes only that share, and clears the review flag via Session 3's
  `_clear_review_flag`. Ownership errors: 404 unknown / 403 foreign / 409 already-consumed or
  exercise-deleted. `pending-shares` items gained `has_summary`; new
  `GET /mentor/shares/{id}/summary` (ownership-checked) feeds the modal preview (transcript reuses
  the existing `/exercises/{id}/student-transcript.md`). Reframed the `shared_exercises` prompt
  section as a single-exercise review (updated the Session-4 assertion accordingly). Removed the
  dead `POST /mentor/start-shared-discussion` + `_conversation_title`.
- **Frontend — review queue modal (note 29):** new `lib/reviewQueue.ts` (fetch pending / start /
  summary / transcript) and `ReviewQueueModal` listing each pending share (exercise, topic, shared
  date-time via `formatDateTime`) with lazy expanding summary/transcript previews (markdown) and a
  per-item "Start review". Entry point is a "Review queue (N)" button on the mentor splash and in
  the sidebar header; starting a review closes the modal, activates the returned conv, and drops
  the item from the queue. Start review respects the summarization-pipeline gate (disabled + same
  tooltip) since the mentor's first turn reads the summary.
- **Frontend — actionable share notice (note 27a):** the exercise-list share success alert now
  renders "Shared with your mentor. Discuss with your mentor →", the link navigating straight to
  `mentor-standalone` (auto-dismiss kept). Reworked `shareAndStartDiscussion` to share then resolve
  the new share from the queue and `start-review` (single topic → opens the review; multiple →
  lands in the queue), dropping the removed `start-shared-discussion` client code.

## ✅ UAT Session 4 — automatic first turns: full coverage + reliability (2026-07-05)

Ran `.scratch/uat/prompts/session_4_auto_first_turns.md` (UAT notes 7, 17, 27, 41). TDD
throughout. Full backend (1632) + frontend (1041) suites green.

- **Bug 1 — claim/fail black hole (note 17):** the join trigger for every auto greeting moved
  from "no stored messages" to "no assistant message yet", so a conv left with a hidden seed but
  no reply (a greeting whose LLM call died, or a `[SHARED EXERCISE]` marker) re-fires on the next
  join. New `_begin_auto_greeting` combines an in-process per-conv in-flight lock (two simultaneous
  joins still yield exactly one reply) with the durable no-assistant re-check and idempotent seed.
  `_run_greeting_llm` wraps the atomic `complete()` greetings with bounded retry on `APIError`
  (`_GREETING_RETRY_BACKOFF`); on exhaustion it broadcasts the retryable connection notice and
  leaves the seed so the next join retries.
- **Bug 2 — mentor sessions born from a share never greet (notes 7, 27):** dropped the
  `has_any_mentor_messages` gate — every new `mentor_standalone` conv now takes an auto first turn,
  routed through the real `MentorStandaloneHandler` (full toolset, tool cycles persisted) rather
  than a stripped hand-rolled call. The opening move is chosen from three `<!--section-->` blocks
  in `mentor_standalone_persona.md` (`first_meeting` / `returning` / `shared_exercises`) keyed on
  session-stable signals; the shared-exercise opening pulls `get_exercise_summary` and proposes a
  flagged topic, and name-asking rides the always-on name block (fixes note 7).
- **Bug 3 — popup mentor has no first turn (note 41):** popup convs (`kind == "mentor"`) now greet
  through `MentorPopupHandler` — a short, context-aware opening (it sees the parent exercise and
  the student's live code), driven by a `how_to_start` section in `mentor_persona.md`, active only
  while no assistant reply exists so the cached prefix stays stable thereafter. No frontend change:
  `MentorModal` already renders a peer message arriving before any user input.

## ✅ UAT Session 3 — review flag server-side + learning-pipeline fixes (2026-07-04)

Ran `.scratch/uat/prompts/session_3_review_flags_and_pipeline.md` (UAT notes 21, 23, 31, 25, 33).
TDD throughout. Full backend + frontend suites green. Four commits (one per part-group).

- **Part A — server-side review-flag state (notes 21, 23):** replaced the per-device
  `mira:debrief-seen:*` localStorage mechanism with a per user × exercise
  `review_flag_cleared_event_id` watermark column on `user_exercise_state` (schema.sql edited
  directly, pre-release). The student-list `DebriefSummary` now ships a server-computed
  `show_review_badge = needs_review and latest_event_id > cleared_event_id`; the client carries no
  policy. The flag clears only on an explicit dismiss (`POST /exercises/{id}/review-flag/clear`) or
  when a mentor review starts (share-with-mentor) — both via a reusable `_clear_review_flag`.
  Frontend: dropped `hasUnseenDebrief`/`debriefSeenKey` and the `loadDebrief` write side effect;
  added a ✕ dismiss on the badge and a "Dismiss review flag" button in `DebriefModal`.
  `clear_review_flag` repo method is monotonic (never lowers the watermark).
- **Part B — misconceptions raise the flag (note 31):** verified misconceptions flag; the note-23
  localStorage bug was masking it. Regression test asserts a seeded misconception →
  `needs_review == show_review_badge == True` on the student list.
- **Part C — "did not independently complete" (note 25):** new `DebriefTopic
  .not_independently_completed`, set when a topic's completion is unmet (covered < total) AND the
  student used the popup mentor during that session. Detection is deterministic — a batched
  `EvidenceRepository.list_popup_assisted_parent_conv_ids` query keyed on
  `source_json.assistance_context = 'mentor_popup'` joined to `sessions.parent_conv_id`; no new LLM
  pass. `DebriefModal` renders the factual line.
- **Part D — anchor quality (note 33):** tightened the `anchors` definition in
  `extract_learning_evidence.md` to "durable, reusable teaching lever" with a contrastive
  BAD→why→GOOD worked example (the UAT "0 is False" case); mirrored in `extract_testout_evidence.md`.
  Prompt-only, no retroactive cleanup. Drift tests added.

## ✅ UAT Session 2 — chat/transcript UI polish + My Skills collapse (2026-07-04)

Ran `.scratch/uat/prompts/session_2_chat_ui_polish.md` (UAT notes 11, 35, 51, 47). All frontend,
TDD. Full suite green (1039 tests); tsc clean. Four commits (one per part).

- **Part A — scroll anchoring (note 11):** `MessageList` now tracks previous entry count in a
  ref. First population (mount/history load) jumps to bottom; an appended entry (student send or
  the start of a peer reply) scrolls that row's top to the viewport top via
  `scrollIntoView({block:'start'})`; a streaming delta (same count, growing text) does not scroll,
  so the view no longer chases the stream or fights a reader who scrolled up. Tests rewritten.
- **Part B — selection vs navigation (note 35):** `MessageBubble` row click bails when
  `window.getSelection()` is non-empty, so selecting suggested code to copy no longer navigates
  to a snapshot. No `user-select:none` existed on bubbles to remove. Guard test added.
- **Part C — transcript rendering (note 51):** root cause of the non-scrollable code panel was
  `.code-scroll` lacking `min-height:0` (flex child expanded past the panel and was clipped by
  `overflow:hidden`) — added it. Chat bubbles now `max-width:100%` + `overflow-wrap:anywhere`,
  code blocks `max-width:100%` so they scroll within the bubble on phones. Viewport meta already
  allowed pinch-zoom (no `user-scalable=no`/`maximum-scale`) — no change. CSS-only, no tests.
- **Part D — My Skills collapse (note 47):** extracted `lib/collapseState.ts`
  (`load`/`saveCollapseState`, unit-tested) and reused it in `ExerciseListView`. `ObjectivesView`
  now defaults every module collapsed, persists per-module state to `mira:objectives-collapsed`
  (course-level key, no per-user keying), and has Expand all / Collapse all header buttons.
  Existing tests updated (seed Week 2 open) + new default/persistence/expand-all tests.

📋 Manual spot-check still worth a pass: code-panel chat view + mentor popup modal scroll (Part A),
transcript on a narrow window (Part C).

## ✅ UAT Session 1 — hash routing + help fixes (2026-07-04)

Ran `.scratch/uat/prompts/session_1_routing_and_help.md`. Covers UAT notes 1, 3, 5, 49. All
frontend. Full suite green (1030 tests); tsc/eslint clean on changed files (two pre-existing
tsc errors in untouched test files remain). Two commits (routing; help fixes).

- **Part A — hash routing (note 1):** new `lib/routeUrl.ts` codec (`routeToHash`/`parseHash`/
  `deepLinkFallback`), unit-tested. `App.tsx` derives the initial route from `location.hash`,
  pushes/replaces the hash on every nav, keeps `e.state.miraState` as popstate source of truth
  (falls back to `parseHash` for stateless entries). Tiers: serializable routes carry params
  in the hash (help section, exercise-list kind, mentor convId); live-session/object-carrying
  routes fall back to the nearest listing when entered cold. Manager-only deep links → student
  home; unauthenticated deep link → login, resumes intended hash after login. App tests added.
- **Part B — help (notes 3/5/49):** fixed reversed markdown link in
  `learning-tools-overview.md:48`; added slugified heading ids in `lib/markdown.ts` so in-page
  anchors resolve, and HelpView now intercepts in-content `#topic-id` links as router topic
  switches (they were all cross-topic refs, not in-page anchors). Scroll resets to top on topic
  change. Phone: sidebar replaced by a Topics / current-topic `PanelToggle`; desktop unchanged.
  Topic switches route through `navigate()` so each topic is a shareable URL.

📋 Next: remaining UAT sessions S2–S8 (S4 before S5; others independent). Manual dev-server
smoke (reload on deep link, Back/Forward, login redirect) still worth a pass before release.

## ✅ UAT triage — implementation plan + session prompts (2026-07-04)

Organized Anagha's UAT notes (`.scratch/uat/anagha_testing_notes.txt`, ~30 items) into a
grounded plan and eight self-contained Claude Code session prompts.

- **Plan:** `.scratch/uat/implementation_plan.md` — note-by-note disposition table with root
  causes located in code, session grouping, dependency order, cross-cutting risks.
- **Prompts:** `.scratch/uat/prompts/session_1_routing_and_help.md` … `session_8_navigator_pair_coding.md`
  (S1 hash routing+help, S2 chat/transcript UI polish, S3 review-flag server-side+pipeline,
  S4 auto-first-turn coverage/reliability, S5 review queue, S6 mentor links/lookup tools,
  S7 conversation management UI, S8 navigator no-auto-run+persona discipline).
- **Decisions settled with Alan:** hash-based URLs; per-exercise review sessions replace the
  bundled shared-discussion flow; mentor exercise links launch directly; popup mentor gets an
  LLM-generated auto first turn.
- **Key root causes found:** auto-greeting "claim then LLM-fail" leaves convs permanently
  greeting-less (notes 7/17/41); share-seeded mentor convs skip the first turn because the
  hidden marker makes `stored` non-empty; review-suggested seen-state is localStorage-only
  (notes 21/23); `_handle_code_emission` always runs navigator code (note 37); reversed
  markdown link in `learning-tools-overview.md:48` (note 3).
- No code changes this session; nothing to commit (scratch + PROGRESS only).

📋 Next: run the S1–S8 prompt sessions (S4 before S5; others independent).

## ✅ Session 08 — LO/MC extraction prompt fixes P1–P6 (2026-07-04)

Fixed `extract_course_objectives.md` misalignment with the controlled-vocabulary contract
(spec: `.scratch/lp_review/prompts/08_extraction_prompt_fixes.md`; review in `05_extraction_review.md`).

- **P1:** rewrote the worked example so every criterion leads with a controlled verb (was 7+/12
  leading with non-vocabulary verbs); models P3 coverage (distinguishes/explains added).
- **P2:** single-sourced the verb vocabulary via the `{verb_evidence_standards}` fragment (5th copy);
  kept a slug legend + extraction-time notes for `identifies_locates`/`interprets`. Both render sites
  (`objective_extraction_service.py` + `.scratch/manual_testing/run_objective_extraction_once.py`)
  now pass the fragment.
- **P3:** Step-5 rule 6 — criteria must exercise the objective's operative verb (doing-LO ⇒ ≥1
  `writes_implements`); counterweight to the action+outcome collapse rule (cross-linked).
- **P4:** Step-2 error/output nudge — demonstrated traceback ⇒ `debugs_corrects` (if fixing in scope)
  or `interprets` (reading).
- **P5:** Step-5 rule 7 — lead-verb drift repair ("adds/uses/retrieves" → controlled verb).
- **P6:** Step-2 synthesis-yes/canon-import-no rule (apparent-paradox probes OK; beyond-material via seeds).
- **Tests:** `test_extract_course_objectives_prompt.py` — fragment render (no unresolved placeholder),
  slug legend, and P1–P6 content assertions. Full backend suite green (1632 passed).
- **Verified:** manual run on `3_python_functions_and_class_methods.md` → 6 LOs/20 MCs;
  **0 non-vocabulary leads, writes 20%→35%, 2 `interprets` on the material's tracebacks (baseline 0),
  doing-LOs all carry writes, no canon-import.** Tally: `.scratch/lp_review/08_prompt_fix_verification.md`.

## ✅ Session 07 — Predict-then-run exercise type (2026-07-04)

New exercise kind `predict_run` (spec: `.scratch/lp_review/prompts/07_predict_then_run.md`), landed
backend + frontend.

- **Schema/repo:** `prediction_items_json` column + `Exercise` plumbing (round-trip tests).
- **Persona:** `predict_run_persona.md` (prediction coach; inviolable no-reveal rule),
  `PredictRunHandler` (plain-text, `cache=True`), registry prefix `predict-run*`.
- **Deterministic gate:** `PredictRunState` WS message (server-authoritative items + progress).
  `[PREDICTION item-N]` gated to the current item; `on_run_code` runs the **stored** snippet verbatim
  (runner = answer key), posts `[RUN OUTPUT item-N]`, advances, dispatches the coach to reconcile.
  Integration tests cover the full flow.
- **Grading:** `kind_predict_run` section + scenario + `prediction_items` in summarizer context;
  section parity kept.
- **Drafter:** `_PredictRunDraft` schema + `kind_predict_run` section (3–6 deterministic snippets,
  no expected outputs). Create/update/test-draft routes accept `prediction_items`, validate, assign
  `item_uid`s.
- **Frontend:** `PredictRunView` (gated Run, prediction form, completion), `ExerciseConfigView`
  "Predict & Run" tab items editor, full routing/launch/draft wiring, view tests.
- **Docs:** `authoring-exercises.md` fourth type + `predicts / traces` note pointing here.
- **Verified:** targeted backend suites + full frontend suite green (1 pre-existing MentorModal flake
  under load); real DockerRunner executes stored snippets; grading/drafter prompt parity. Pre-existing
  (not this session): `tsc -b` build errors in MentorModal/ReportingView test files.

## 🔄 Exercise-generation quality — testing round (2026-07-02)

Testing the auto exercise-generation utility (`draft_exercise.md` via
`.scratch/manual_testing/draft_exercise_once.py`) to drive improvements to the drafter prompt,
persona prompts, exercise designs, input fields, and manager-facing docs.
- ✅ Read the system end-to-end: learning-profile derivation, LO/MC authoring contract, the three
  exercise persona prompts, `draft_exercise.md` + `ExerciseDrafter`, and `extract_learning_evidence.md`
  (the transcript→profile link).
- ✅ Agreed framing with user: **primary lens = evidence elicitation** (does the exercise force the
  HUMAN USER to demonstrate each MC at its verb-floor); multi-LO targeting OK; drafter gets MC
  **labels only** (intended).
- ✅ Wrote design notes in `.scratch/test_exercises/notes/`: `00_principles.md` (verb→evidence-floor
  map + drafter-improvement hypotheses), one per type (`ta_office_hours`, `pair_coding`,
  `broken_code`), and `testing_checklist.md` for reviewing each result.
- ✅ Assessed tests 1–2 (both pair_coding, 3 `predicts` slicing MCs) — see
  `.scratch/test_exercises/notes/test_findings.md`. Key findings: (a) subject hint steers prereq
  level well, but drafter doesn't infer level from MCs by default; (b) **H1 confirmed** — test 2
  regressed on predict-evidence (auto-printed answers + attempt-then-check pacing) because the
  drafter framed `predicts` MCs as a `writes` task; (c) **integrity bug** — the `every_other`
  step-slice hidden test asserts a WRONG value in *both* runs (correct student code fails) →
  motivates a drafting-time integrity runner for pair_coding; (d) confirmed the **target language
  is NOT passed to the drafter** (infers it; enum python|bash only).
- ✅ Verb⇄type coverage analysis (`.scratch/test_exercises/notes/verbs_and_types_coverage.md`): six
  verbs are sound; the gap is type coverage — **`predicts/traces` has no purpose-built home**.
  Proposed a new "Predict the output" gated type (reuses broken_code's lock-until-gate mechanic);
  lesser gap for `distinguishes/chooses`.
- ✅ Prompt hardening shipped across all three kinds (commits on `dev`): verb→evidence contract +
  complexity calibration; chat-ordered prediction + persona digest; broken_code function-starter /
  student-code hidden tests / no intent-leak; student_persona "the student = the human TA" fix.
  Validated via reruns (pair ×2, broken_code, TA office hours).
- ✅ Hand-off specs for a fresh session written to `.scratch/test_exercises/notes/`:
  `spec_integrity_runner.md`, `spec_level_language_inputs.md`, `spec_predict_output_exercise.md`.
- ✅ First draft of manager docs at `docs/authoring-exercises.md` (uncommitted — awaiting user review).
- 📋 Next (fresh sessions): (1) integrity runner, (2) level/language inputs, (3) predict_output
  exercise type — each per its spec. Then finalize the manager doc after review.

## ✅ D2 — manager must-cover seed LOs/MCs (2026-06-30)

Backend build so seeds are testable on `.scratch/manual_testing/run_objective_extraction_once.py`.
- ✅ Slice 1: `objective_seeds` table + CourseRepository CRUD (module-scoped; kind objective|criterion;
  parent_seed_uid links full-LO children; NULL = unparented MC).
- ✅ Slices 3-4: output schema + Pydantic models gain optional `seed_origin` on objectives/criteria
  and a `seed_unsupported` reconciliation kind; criterion seed_origin persists through candidate
  storage. Prompt Step 3 gained the "Manager seeds" contract (must-cover; reword/split not
  merge/drop; stamp seed_origin; place unparented MCs; flag unsupported).
- ✅ Harness (`.scratch`, gitignored): `--seeds <file>` with documented hand-written format
  (objectives[].criteria as strings; top-level criteria = unparented); assigns seed_ids and injects
  a canonical `seeds` block. Sample set at `.scratch/test_materials/seeds_2_python_types.json`
  (8 seeds: 2 full-LO incl. 1 sloppy, 1 bare LO, 3 unparented incl. reword/split, 2 unsupported).
- ✅ Harness test run (`seeded_out.json`) assessed: all 8 seeds handled correctly — must-cover,
  placement of unparented MCs, 1→2 split with shared seed_id, reword, and seed_unsupported at BOTH
  the LO level (unified_slug set) and unparented-MC level (unified_slug null). Nits found: the model
  swapped the manager's `s`→`frog` and mis-set `rewritten:false`; emitted an empty seed_origin on a
  non-seeded LO; one 3-part sloppy seed only partially atomized (linter catches it).
- ✅ Prompt fix (a): preserve the manager's own identifiers/examples; set `rewritten:true` whenever
  the emitted label differs from the original in any way.
- ✅ Service↔repo wiring (b): `extract_for_module` loads `objective_seeds`, builds the canonical
  seeds block into `input_json`, and normalizes parsed output — any `seed_origin` with an empty or
  unknown `seed_id` is dropped (validation; no crash today but guards the revert UI). Criterion
  provenance persists via `criteria_json`. Full suite green (1561).
- ✅ Objective-level `seed_origin` persistence: added `seed_origin_json` column to
  `objective_extraction_candidates` (fresh DB, no migration per pre-release policy); service
  persists it; candidate dump surfaces it.
- ✅ Seed CRUD: `replace_objective_seeds` repo method + GET/PUT
  `/courses/{run}/modules/{id}/objective-seeds` (nested LO+MC + unparented shape), manager-only.
- ✅ Frontend (CourseConfigView): collapsible "Must-cover seeds" editor on the candidates tab
  (lazy-loads on expand to avoid fetch-order coupling in tests); PUT save. Candidate provenance:
  "seeded" chip + "seeded · edited" expandable diff (original wording + reason) + "Revert to my
  wording" button (uses the existing candidate edit path). `seed_unsupported` findings render in
  the existing findings surface.
- ✅ Tests: backend seed routes (4) + service seed_origin persistence; frontend seed editor +
  provenance/revert (2). Full suites green: backend 1538 passed/27 skipped, frontend 983 passed.
- D2 COMPLETE (backend + frontend). Next: manager end-to-end test in the running app.

## 🔄 LO/MC extraction quality improvements (2026-06-30)

Investigation of `extract_course_objectives.md` quality on real course material
(`.scratch/test_materials/`). Findings: pervasive **compound criteria**, **bundled
setup+assessment**, and at module scale **umbrella mega-LOs**, **cross-LO overlap**, and
**silent coverage loss**. Plan tracks: A (prompt), B (per-material extract + reconcile worker),
C (linter), D (manager inputs). Sequenced A+C first (cheapest, testable, needed regardless).

### Track A — `extract_course_objectives.md` prompt rework ✅
- ✅ Step 2: two-way granularity rubric (split on independent masterability; **no umbrella LOs**;
  criterion budget as a sizing check; granularity invariant to material size).
- ✅ Step 4: gate/orphan economics (every criterion is a permanent gate; fewest jointly
  necessary-and-sufficient criteria; must be exercise-elicitable).
- ✅ New Step 5 (self-check & repair): atomicity split, un-catalog list criteria, cross-objective
  distinctness, no-umbrella check. ("five steps" → "six steps".)
- ✅ Refinement after re-test on `out_new.json`: granularity worked great (5→10 concept-separable
  LOs, no umbrella), but a new "writes X **and** predicts Y" bundling pattern emerged. Added Step-5
  point to **collapse action+outcome pairs** to the outcome verb (not split); deduped a repeated
  rollup sentence in Step 4. Dropped the proposed lint suppression (distinguishes+justifies is not
  reliably a false positive — combined run had a genuine distinguishes+explains compound).

### Track C — `course/criterion_lint.py` extensions ✅
- ✅ `catalog` rule (per-criterion): one verb gated against ≥3 top-level comma artifacts or a
  "each/every" construction; excludes e.g./such-as/parenthetical example lists. Catches the
  umbrella `MC1`/`MC3` the existing compound check misses (single verb).
- ✅ `lint_objective()` + `too_many_criteria` (>5) over-gating smell; wired into `_dump_candidate`
  as `objective_warnings` (advisory, non-blocking, surfaced in candidate-review API).
- ✅ Tests: `test_criterion_lint.py` (21), `test_course_routes.py` objective_warnings cases.
- **C2 (cross-objective overlap) deliberately NOT in the linter** — real overlaps are conceptual
  not lexical (Jaccard ≈ 0.14), so reassigned to the Track B reconciler.
- Full backend suite green except an unrelated docker-runner flake (passes in isolation).

### Remaining (to discuss later)
- **Track B** — per-material extraction + `reconcile_course_objectives` worker (merge dupes,
  demote umbrellas, enforce distinctness, level-calibrate; maps to existing `reconciliation`
  array). Owns C2 conceptual-overlap dedup + a coverage ledger (make dropped concepts visible).
- **D1 (declared level)** — user skeptical: an isolated level label gives the LLM little vs its
  in-context "understanding" of the material; unclear effect. Likely drop.
- **D2 (must-cover seed LOs/MCs)** — wanted. Interface idea: LO fields with addable child MC
  fields, **plus unparented MCs in blank LOs** so a manager can require an MC (e.g. "explain why
  `+=` works on immutable str") and let the extractor choose its best-fit LO. Schema's
  `added_by_llm`/`instructor_objective_unsupported` reconciliation already supports comparison.

## 🔄 Course material / assignment processing review (2026-06-28)

Decisions: Area B (material spans) first w/ manager review UI, then Area A
(assignment digest, section-router over prompt+solution). Span repr = quote-anchored
+ resolved indices, fuzzy-matched (LLMs don't reproduce quotes byte-for-byte).

### Area B — objective material spans ✅ COMPLETE
- ✅ `course/span_resolver.py` — fuzzy quote→span resolver (exact/normalized/fuzzy).
- ✅ `objective_material_spans` table + repo methods (cascade off summary).
- ✅ indexing pipeline emits boundary quotes, resolves + persists spans.
- ✅ `get_objective_excerpt` mentor tool + prompt/notice wiring.
- ✅ spans exposed on summaries API + delete-span route.
- ✅ manager span-review UI in summary browser (view + delete).
- All backend (1495) + CourseConfigView (52) tests green.

### Area A — assignment digest (section router) ✅ COMPLETE
- ✅ `assignment_digests` table + repo methods (cascade off assignment).
- ✅ `assignment_digest_service.py` + `index_assignment.md` (per-section verbatim vs
  summarize; objective linkage; runs over prompt + gated solution).
- ✅ wired in server.py; trigger/list/patch/delete routes; digests in course detail.
- ✅ `get_assignment_context` serves prompt_digest/solution_digest (gated), raw fallback.
- ✅ manager UI: AssignmentDigestPanel (index, view sections, approve, delete).
- All backend (1510) + frontend (981) tests green.

## ✅ DONE — both areas shipped 2026-06-28. Next idea (not started):
digests are served regardless of approval status (parity with material summaries);
if managers want approval-gating before mentors see a digest, add a status filter in
`get_assignment_context`. Also consider digesting `get_objective_excerpt`-style spans
for assignments, and an editable (not just delete) span/section review.

## Guarantee mentor popups are summarised before their parent exercise ✅

Bugfix (2026-06-27): the parent exercise summary loads `mentor_popup` evidence by
`parent_conv_id`, but that evidence only exists once the popup's own pipeline has run. The popup
pipeline fired only via the backstop sweep (after a 30s disconnect grace) or `chat_cleared`, so a
student who closed the mentor and immediately ended the exercise could have the parent summarised
first — permanently losing the popup context from the exercise summary.

- **Parent summarisation now drives its child popups to completion first.** Chose this over an
  "immediate trigger on popup close" because close and parent-end are two independent async
  triggers that still race; driving children from the parent makes ordering a guarantee in one
  place. `maybe_run_pipeline`, for a `student`/`pair_coder`/`broken_code` parent that's about to
  summarise, first runs `_summarize_child_popups` — `list_child_popup_conv_ids(parent)` then an
  inline (awaited, idempotent under the watermark) `maybe_run_pipeline` per popup.
- **Handles the concurrent case.** Added a `_pipeline_done` map of per-conv `asyncio.Event`s set in
  the pipeline's `finally`. If a child is already in-flight (e.g. the sweep beat us to it), the
  parent awaits its completion event rather than skipping, so the evidence is persisted before the
  parent reads it. Defensive throughout: a child failure never blocks the parent.
- New repo method `list_child_popup_conv_ids` (real SQLite query + Protocol + test fake). Tests:
  unit ordering + idempotency in `test_pipeline_trigger.py`, real-repo ordering in
  `test_maybe_run_pipeline.py`. Full backend suite green (1500).

## Move the in-session mentor from a browser popup to an in-app modal ✅

Redesign (2026-06-27): the "Ask mentor" button opened a separate browser window
(`window.open(?popup=1)`), which let students accumulate stale, detached mentor windows and
return to the exercise without ever ending the visit. Replaced it with a modal overlaid on the
exercise view — closing the modal (X / Esc / backdrop) ends the visit and returns to the exercise,
so there is exactly one mentor session and it can't go stale in the background. Fullscreen on
phones (`@media max-width: 700px`).

- **New `components/mentor/MentorModal.tsx`** owns the mentor chat (resolves the per-parent mentor
  conv id lazily, its own WebSocket, join/seed/stream/retry/clear). `MainView`, `PairCodingView`,
  and `BrokenCodeView` now render it behind a `mentorOpen` state flag instead of `window.open`.
- **Removed the `?popup=1` flow** entirely (no backward compat): deleted `views/MentorView.tsx`
  and the popup branch + popup-aware token-validation skip in `App.tsx`.
- **Live editor code now reaches the mentor.** The join frame carries a `parent_code` /
  `parent_code_language` snapshot of the student's editor buffer at open time (Pair/Broken pass
  their `codeValue`; office hours has no editor, sends `null`). Backend stores it per popup conv
  and renders a `<current_code>` block into `mentor_persona.md`, closing the unsent-code staleness
  gap. Captured once at open (the student isn't editing while the modal is up), so the cached
  system prefix stays stable across turns.
- Backend: `JoinMessage.parent_code/parent_code_language` (capped 50k), threaded through
  `handler.dispatch` → `chat_service.on_join` → `_render_current_code`. Tests added on both sides;
  full suites green (backend 1496, frontend 979), tsc clean.

## Debounce the connection-loss banner so it no longer flashes on connect ✅

Bugfix (2026-06-27): `ConnectionBanner` rendered for any non-`connected` WS status, and
`useWebSocket` starts in `connecting`, so the red banner flashed on every exercise launch while
the socket opened. Fixed by gating display behind a 600 ms grace period inside the component.

- **600 ms debounce, sticky across reconnects.** A `useEffect` arms a timer whenever status is
  not `connected`; only if it stays down past the window does the banner show. `connected` hides
  it immediately and cancels the timer. Both `connecting` and `disconnected` count as "down", so
  the reconnect-loop oscillation keeps one message up without flicker.
- **No more "Connecting…" copy.** Single message `Reconnecting to MIRA…` — names the backend so
  it isn't confused with AI/API errors (which surface in the chat panel). `ConnectionBanner.tsx`
  only; consumers unchanged. Tests rewritten with `vi.useFakeTimers()`; `970 passed`, tsc clean.

## Relocate backend prompts out of `docs/` into grouped `backend/prompts/` ✅

Cleanup (2026-06-27): `docs/` had become a dumping ground for both AI prompt templates loaded by
the backend and actual human documentation. Split the two concerns.

- **Prompts moved** `docs/prompts/` → `backend/prompts/`, grouped into `exercise_personas/`
  (`student`, `pair_coder` driver/nav, `broken_code`, `assessor`), `mentor/` (`mentor_persona`,
  `mentor_standalone_persona`, `mentor_exercise_authoring_guide`, + `personalities/` voices), and
  `pipeline_workers/` (`extract_*`, `index_course_materials`, `screen_manager_prompt`,
  `draft_exercise`). The dir's `CLAUDE.md`/`AGENTS.md` moved with it.
- **Loader resolves by flat stem.** `PromptLoader.load("student_persona")` now finds the file via
  recursive `**/<stem>.md` glob (cached), so no call site spells out a subdirectory; stems must be
  unique tree-wide (raises on missing/ambiguous). `chat_service` reads `mentor/personalities/<key>.md`
  by direct path.
- **Docs flattened.** `docs/documentation/*.md` lifted up into `docs/`, leaving `docs/` as pure
  human documentation (plan, style-guide, data-retention, learning-profile, authoring guide).
- **Refactored references:** `config.py` default (`prompts`) + `.env`/`.env.example`
  (`MIRA_PROMPTS_DIR=prompts`), `chat_service` personalities path, ~20 test `PROMPTS_DIR`
  constants (`parents[1]/"prompts"`) + direct-read helpers (now glob), and docstrings/guidance in
  `criterion_lint.py`, `config_repository.py`, `prompt_loader.py`, root/backend `CLAUDE.md` +
  `AGENTS.md`. Backend `1492 passed`.

## Surface persona tool calls as in-chat system notices ✅

Transparency feature (2026-06-27): MIRA is open about how it works, but persona tool calls were
invisible — the only hint was consecutive AI bubbles. Now each tool call shows a non-bubble
system pill (same style as "Opened mentor chat") reading `using <tool_name> to <description>`,
which explains the reply pause and demystifies how a persona goes from not knowing about a past
session to quoting its transcript.

- **Backend-only, reuses existing primitives.** `complete_with_tools()` gains an
  `on_tool_use(name)` callback invoked per tool *before* execution
  (`llm/anthropic_client.py`). A central `TOOL_NOTICES` copy map + `notify_tool_use()` helper
  in `handlers/base.py` broadcast a `SystemMessage`; handlers (mentor popup/standalone, pair,
  broken_code) wire the callback. The frontend already routes `case 'system'` → the `.msg-system`
  pill, so **zero frontend changes**.
- **Live-only, not persisted** — no replay on resume (matches the "Opened mentor chat" notice).
  The underlying tool cycle is still persisted via `persist_tool_cycle` for LLM context.
- **Scope:** all 17 surfaced tools have second-person descriptions; `unlock_editor` and
  `submit_for_assessment` are deliberately exempt (they already drive `EditorUnlocked` /
  `AssessmentStatus` UI). A mapping-completeness test fails if a new tool ships without copy or
  an explicit `NOTICE_EXEMPT_TOOLS` entry.
- **Tests:** new `test_tool_use_notice.py` (notice content, unmapped-silent, mapping
  completeness/no-stale) + `test_anthropic_client.py` ordering test (notice fires before the
  tool runs). Backend `1492 passed`.

## Make criterion-less objectives impossible; remove holistic rubric-less scoring ✅

Follow-up to the publish-gate work (2026-06-27). Decision: an objective is *narrative scope*
and its criteria are the *assessable signal* — those roles must not merge, and (pre-release, no
legacy data) MIRA should never score an objective holistically without a rubric. So enforce
≥1 criterion at every write path and delete the holistic pipeline entirely.

- **Enforcement moved from publish-time to authoring-time.** New `_require_criteria` 422-guards
  `create_objective` and `update_objective` (reconcile); `package_import` adds a validation error;
  candidate approval already guarded. Reverted last turn's publish-gate criteria coupling — the
  publish gate is coverage-only again (`ObjectiveCoverage.needs_attention`), each gate one role.
  Frontend `CourseConfigView` shows an immediate inline error on save with no criterion (delete-all-
  then-re-add inside the form is fine; the *save* is blocked).
- **Holistic scoring removed (3 pieces):** the `if not criteria` fallback and the "holistic virtual
  criterion" in `state_service._derive_base_state`/`_rolled_status_from_events` (criterion-less
  events are now ignored; objective `latest_evidence_event_id` tracks the latest *meaningful*
  criterion event, falling back to the latest criterion-tagged event so an inconclusive-only
  objective still gets a `not_observed` row); the empty-criteria `criterion_uid:null` clauses in
  `extract_learning_evidence.md` and `extract_testout_evidence.md`. Misconceptions keep their own
  objective-level (null-criterion) ledger — unaffected. `testout_rubric` comment corrected (the
  `not visible` case is now all-hidden criteria, not zero criteria).
- **Tests:** reducer-test scaffolding migrated off the null-criterion holistic path (`_seed_objective`
  now seeds one criterion; `_event` auto-attaches criterion-less calls to it; `_seed_objective_with_
  criteria` opts out). New test: a raw null-criterion objective event yields no state. Fixed every
  other suite that created 0-criterion objectives via the API or null evidence (assessor, CLI, manager
  analytics, mentor tools, exercise/session/student-list/issue/debrief route helpers; the same-DB
  package round-trip moved to a fresh DB). Backend `1458 passed, 27 skipped`; frontend `967 passed`,
  `tsc` clean; ruff clean on touched files.
- **Note:** prompt edits need a backend restart to take effect.

## Learning-profile docs accuracy + require ≥1 mastery criterion to publish ✅

Doc review (2026-06-27) of `docs/documentation/the-learning-profile.md` (high-level) vs.
`learning_profile_technical_details.md` (technical) + the implementation.

- **Doc fix:** the high-level doc's §5 listed a stale `trend` vocabulary
  (`worsening`/`insufficient-evidence`) that matched neither the code (`_progress_trend` in
  `learning/state_service.py`) nor the technical doc. Corrected to
  `new / improving / stable / declining / regression / unknown` with the regression-vs-declining
  distinction. No other contradictions found; the two docs agree on the roll-up, misconception
  override, assisted cap, stickiness, and completion-vs-mastery.
- **Confirmed:** objectives *can* be created with zero mastery criteria (`ObjectiveRequest.criteria`
  optional; `create_objective` route only writes criteria when supplied). A criterion-less objective
  falls back to **holistic** LLM scoring (`_rollup_status` → `derive_objective` when
  `not criteria`), conflating the objective's narrative scope with the assessable signal its
  criteria are meant to carry.
- **Gate added (publish-time, per user decision — not creation-time, to preserve the
  create-then-author flow):** `ObjectiveCoverage` gained `criterion_count` + `has_criteria`;
  `needs_attention` now also fires for an approved, non-excluded objective with no criterion.
  `objective_coverage` bulk-counts criteria (`_criterion_counts`). The coverage endpoint exposes
  `has_criteria` and the publish 409 carries per-objective `needs_exercise`/`needs_criteria`
  (`error` renamed `objectives_not_ready`). Frontend coverage view shows the specific reason
  ("add an exercise" / "add a mastery criterion").
- **Docs:** added the publish requirement to `authoring-learning-objectives.md` ("at least one
  criterion … objective is scope, criteria are assessable signal").
- **Tests:** backend `1458 passed, 27 skipped`; frontend `966 passed`, `tsc` clean. New: repo
  criterion-count/coverage tests, route publish-blocked-on-missing-criteria + excluded-exempt
  tests, CourseConfigView reason-text test.
- **Surfaced, untouched:** `docs/documentation/learning_profile.md` shows as a working-tree
  deletion not made in this session — it is a byte-for-byte duplicate of
  `learning_profile_technical_details.md` (both added in `b5a1e2c`) and nothing references it.
  Left unstaged for the user to confirm.

## Remove `exercise.objective_success_criteria_json` — the deprecated per-exercise free-text criteria ✅

Post-UAT cleanup (2026-06-26). Removed the deprecated `{objective_slug: [free-text criterion]}`
exercise field. The exercise's targeted criteria are now solely the objective's
`objective_mastery_criteria` rows selected via `objective_criteria_uids_json`.

- **Storage:** dropped the column from `schema.sql`; removed the `Exercise.
  objective_success_criteria_json` dataclass field, the `_SELECT_COLS` entry (re-indexed
  `_row_to_exercise`), the create/`create_user_exercise` params + INSERTs, and the allowed-update
  set entry (`storage/exercise_repository.py`).
- **API:** removed `ObjectiveReference.success_criteria`; `_references_to_storage` and
  `_ta_topics_to_objective_storage` now return only the slug-list JSON; dropped the field from
  `_references_from_exercise` and the create/update/test-draft writers (`exercise/routes.py`).
- **Mentor tool:** removed the `success_criteria` schema property + writer; `objective_references_
  to_storage` now returns just the slug-list JSON; TA-topics derivation collects unique slugs only
  (`orchestration/tools/mentor.py`).
- **Prompt/pipeline:** dropped the "Objective success criteria:" block (`prompt_context.py`), the
  summarizer `objective_success_criteria`/`exercise_success_criteria` emissions (removed the now-
  unused `exercise` arg from `_objective_context`), and the calibration "Exercise success criteria:"
  block (`learning/calibration_service.py`).
- **Course package:** dropped the field from import/export.
- **Frontend:** removed `success_criteria` from `ExerciseConfigView`'s `ObjectiveReference` type +
  payload; removed the now-dead `"single"` mode from `ObjectivePicker` (only `"multi"` and
  `"criteria"` remain).
- **Prompts:** updated `mentor_exercise_authoring_guide.md` / `draft_exercise.md` to stop referring
  to per-objective "success criteria".
- **Tests:** updated the affected backend + frontend tests. Backend `1448 passed, 27 skipped`;
  frontend `966 passed`; `tsc --noEmit` clean.

## Drop all DB-migration support — schema.sql is the single source of truth ✅

Post-UAT cleanup (2026-06-26). There are no real deployed DBs; work is being done in preparation for
starting from a fresh DB, so migrations need not be supported.

- **`storage/sqlite.py`:** removed `run_migrations` (the per-column ALTER-TABLE upgrade block) and
  `migrate_user_ids_to_int` plus its helpers/constants (`_USER_ID_TABLES`, `_NOT_NULL_USER_ID_COLS`,
  `_DANGLING_CLEANUP`, `_column_type`, `_column_names`, `_table_exists`) and the now-unused
  `logging`/`logger`. Renamed `_apply_migrations` → `_post_connect_setup` (it now only resets stale
  pipeline statuses and seeds system config). `connect()` applies `schema.sql` (`CREATE TABLE IF NOT
  EXISTS`) then the post-connect setup.
- **Tests:** deleted `test_usage_migration.py` and `test_user_id_migration.py`; removed the
  migration-scenario tests `test_run_migrations_adds_watermark_column_to_pre_existing_db`
  (test_sqlite_repo.py — this carried the leftover `archive_reason` fixture),
  `test_increment_usage_through_full_migrations` (test_usage_repository.py), and
  `test_connect_adds_issue_reports_to_post_usage_migration_db` (test_issue_report_repository.py),
  with their now-unused imports. Backend `1448 passed, 27 skipped`, ruff clean.
- **dead_code.md:** replaced the "vestigial columns in deployed DBs" note (which assumed
  additive-only migrations + existing deployed DBs) with a "migrations are not supported — start from
  a fresh DB" note for future sessions.

## Remove `sessions.archive_reason` + `convId.ts` legacy-localStorage migration ✅

Post-UAT cleanup (2026-06-26). Removed the two items in `.scratch/dead_code.md` with recorded
REMOVE decisions; trimmed the doc to the remaining forward-looking guidance.

- **`sessions.archive_reason` (write-only, no consumers):** dropped the column from `schema.sql`;
  removed `Session.archive_reason` and narrowed the `archive_session(conv_id, reason)` ABC to
  `archive_session(conv_id)` (`storage/base.py`); dropped the column from both `archive_session`
  UPDATEs (incl. the W8 user-deletion cascade), all four `Session` row builders, and their SELECT
  lists (`storage/sqlite.py`); dropped the now-unused reason arg at the four call sites
  (`exercise/routes.py` ×2, `chat_service.py` `on_chat_cleared`/`on_archive_session`); removed
  `ArchiveSession.reason` from `ws/protocol.py` and its mirror in `frontend/src/lib/protocol.ts`,
  and stopped the three student-reset senders (`MainView`/`PairCodingView`/`BrokenCodeView`) from
  populating it.
- **`convId.ts` legacy migration:** removed `LEGACY_MENTOR_POPUP_KEY`,
  `migrateLegacyMentorPopupKey()`, and its call site in `getOrCreateMentorConvIdForParent()`.
- **dead_code.md:** removed the two completed sections; folded `sessions.archive_reason` into the
  still-pending "vestigial DB columns in deployed SQLite" note (the column is gone from the schema
  but still physically present in existing DBs).
- **Tests:** backend `1458 passed, 27 skipped`; frontend `967 passed`, `tsc` clean. Updated the
  repo/route/chat-service tests (fake-repo signatures, `_archived` now stores `True`), dropped the
  WS-frame `reason` fields, and removed the convId legacy-key cleanup test.

## Manager insights redesign: remove the manager-analytics pipeline, derive insights from evidence ✅

Post-UAT redesign (2026-06-26), per `.scratch/manager_insights_redesign.md` +
`.scratch/dead_code.md` "Manager-facing summarization pipeline" checklist. Removed the second,
manager-only LLM pass (~1/3 of running cost) and rebuilt every surviving manager insight from the
student-facing learning-evidence tables.

- **Removed pipeline/data:** the 5 `manager_*` tables (+ migrations, retention & user-deletion
  cascade rows), `manager_analytics_repository.py`, `manager/profile_service.py`, the summarizer's
  manager-analytics branch + `manager_pipelines_enabled` gate/config seed, and the
  `extract_manager_insights` / `merge_manager_student_profile` prompts.
- **Removed persona:** the whole `manager_assistant` persona — handler, tools, `analytics_formatters`,
  prompt, conversation kind, and the `InstructorAssistantView` (frontend route + card + config toggle).
- **Reworked `ManagerAnalyticsService`:** dropped all insight/concern/topic/effectiveness/student-detail
  methods + their routes; rebuilt exercise completion-vs-mastery from each evidence event's
  `source_json["exercise_outcome"]`; recompute overview totals from evidence; `get_evidence` uses the
  raw session path for all convs.
- **New deterministic insights (no LLM):** `get_authoring_insights` (A1 per-exercise targeted-criterion
  scoring, A2 cohort criterion-bottleneck ranking, A3 coverage-gap detection) and `get_exercise_history`
  (A8 by-exercise transcript list with at-a-glance mastery rollups), with new routes.
- **Frontend:** ReportingView reorganized into the settings-style sidebar layout (A9) — each section
  fetches only when selected; removed the dead manager-pipeline panels; added Authoring insights (A1-A3)
  and Exercise history (A8) sections.
- **Decisions:** build everything incl. A1-A3 (user); drop `high_repeat_mentor_users` rather than
  recompute it (user, resolving the redesign-A7 vs deletion-checklist conflict).
- **Tests:** backend `1458 passed, 27 skipped`; frontend `968 passed`, `tsc` clean.

## Remove mastery-criterion `description` + legacy `course_objectives.success_criteria` ✅

Post-UAT cleanup (2026-06-26). Completed the deferred batch from
`.scratch/remove-mastery-criterion-description.md` plus the paired objective-level
`success_criteria` removal (scope A; the exercise-level `objective_success_criteria_json`, scope B,
was left and documented in `.scratch/dead_code.md`).

- **Criterion `description` removed everywhere:** `objective_mastery_criteria.description` column;
  `MasteryCriterion` dataclass + repo CRUD/codecs (`storage/course_repository.py`); candidate
  criteria JSON (label-only); LLM contracts (`objective_extraction_service` schema +
  `ExtractedCriterion`, `assessor.py` rubric line, `summarizer.py` testout/criteria builders,
  `material_indexing_service.py`, `mentor_tools.py`, `drafter.py`); package export/import (import
  tolerates the key in old packages); API (`CriterionPayload`, reconcile, approval); prompts
  (`extract_course_objectives.md`, `extract_learning_evidence.md`); frontend
  (`CourseConfigView.tsx` types/editors/renders).
- **Legacy `course_objectives.success_criteria` removed:** column; `CourseObjective` field + repo
  create/update; the `migrate_success_criteria_to_rows` migration + `_parse_legacy_criteria` helper
  (`storage/sqlite.py`); reads in `assessor.py`, `summarizer.py` (`approved_success_criteria`),
  `calibration_service.py`, `state_service.py`, `analytics_service.py`; API request model; package
  import; `extract_testout_evidence.md` fallback now judges against `label`/`description`.
- **Schema:** both columns dropped from `schema.sql` (fresh DBs clean; deployed DBs keep harmless
  dead columns — noted in dead_code.md).
- **Tests:** backend `1501 passed, 27 skipped`; frontend `984 passed`, `tsc` clean. Removed the
  three legacy-migration tests; updated criterion/objective fixtures and assertions to the new shape.

## Fix Learning-Objective create/edit forms (description + mastery criteria) ✅

Three issues in the manager Course-config "Approved objectives" tab:

1. **Edit form had no description textbox** — `description` was sent back unchanged and only shown
   read-only in the expanded view. Added a `<textarea>` bound to `editingObjective.description`
   (`views/CourseConfigView.tsx`), so `saveObjective`'s existing PUT now persists edits.
2. **Create form's single "Success criteria" field was a dead end** — it wrote the legacy
   `course_objectives.success_criteria` TEXT column and created **no** mastery-criteria rows, while
   the edit form / candidate-approval / test-out rubric / roll-up all use `objective_mastery_criteria`
   rows. Replaced it with the same `<CriterionEditor>` (label + description rows) used in the edit
   form. `submitObjective` now sends a filtered `criteria` array; backend `ObjectiveRequest` gained
   `criteria` and `create_objective` persists the rows (`course/routes.py`). Dropped the unused
   `success_criteria` field from the request model + `EMPTY_OBJECTIVE`.
3. **Is the mastery-criterion `description` used?** Yes — kept. It's appended to the assessor's
   private test-out rubric checklist (`orchestration/handlers/assessor.py`) and included in
   criterion payloads sent to the summarizer/calibration workers (`summarization/summarizer.py`).

Tests: backend `test_create_objective_with_criteria_persists_rows`; two new CourseConfigView tests
(create submits criteria; edit saves description). Backend 65 passed, frontend 984 passed, tsc clean.

**Follow-up — mastery-criterion `description` is being retired.** Decision: a criterion is one
self-contained, graded sentence that lives entirely in the **label**; tolerance is the verb's job,
not a second field. Step 1 (now, low-risk): removed the criterion-description `<textarea>` from
`CriterionEditor` so the manager UI no longer authors descriptions, and revised
`docs/documentation/authoring-learning-objectives.md` with the "one field, one sentence" invariant +
the verb-as-tolerance-dial guidance (naming→describing). The deep removal (extraction structured-
output schema + 2 prompts, assessor rubric, summarizer payloads, package export/import, repo/schema,
candidate editor, ~8 test files) is **deferred** to a batched pass alongside the legacy
`course_objectives.success_criteria` cleanup — full location map in
`.scratch/remove-mastery-criterion-description.md` (gitignored).

## Surface MC lint warnings in the candidate-review UI ✅

Frontend display for the advisory `criterion_warnings` (compact badge + expand, server-authoritative).

- **Backend**: course-detail builder (`course/routes.py`) now uses `_dump_candidate` for
  `objective_candidates` too, so warnings are present on initial load (the standalone list + PUT
  already had them). Additive payload change.
- **Frontend** (`views/CourseConfigView.tsx`): `ObjectiveCandidate` gains optional
  `criterion_warnings: CriterionWarning[][]` (parallel to `criteria`). In `renderCandidateCriteria`,
  a flagged criterion shows an amber `⚠ N` pill (`.criterion-warning-badge`); clicking toggles an
  expandable list of messages (`expandedCriterionWarnings` set keyed `${candidateId}:${index}`).
  No live linting — warnings refresh from the server on fetch/save (PUT response merged via
  `applyCandidateUpdate`), keeping one source of truth.
- **Styling** (`styles/course-config.css`): reuses the existing amber caution palette
  (`#d29922` on `#2d2215`).
- **Tests**: new CourseConfigView test (badge appears only on flagged criterion; messages hidden
  until expanded; toggles closed). Frontend 48 passed, `tsc -b` clean, no new lint in touched
  files. Backend `test_course_routes.py` + `test_criterion_lint.py` 62 passed.

This closes the last open item from the LO/MC authoring-quality system. (Orphan-criterion check is
already covered by the existing publish-readiness gate, so not duplicated here.)

## Advisory mastery-criterion linter (backend utility) ✅

`backend/src/mira/course/criterion_lint.py` — heuristic, **non-blocking** lint for criterion
text quality, surfaced in the objective-candidate API so managers get the same nudges the
drafter/scorer prompts encode. `lint_criterion(label, objective_label)` returns warnings:

- `internal_state_verb` — leads with understands/knows/aware/… (transcript can't show it).
- `unrecognized_verb` — doesn't lead with a controlled vocabulary verb.
- `compound` — a clause after "and"/"or" carries its own verb (two behaviors); "distinguishes a
  list and a tuple" is *not* flagged (verb takes compound objects).
- `paraphrase` — content words are a subset of the objective label and no concrete token present.
- `empty` — blank label (short-circuits).

`lint_criteria` returns a list parallel to the criteria. Wired into `course/routes.py` via
`_dump_candidate` (adds `criterion_warnings`) on `GET .../objective-candidates` and the PUT edit
response. **Advisory only — never blocks approval** (the zero-criteria 422 is the only hard gate).
No frontend changes. Tests: new `test_criterion_lint.py` (15) + `test_course_routes.py`
surfacing test. Full suite: **1530 passed**, ruff clean.

This completes the LO/MC authoring-quality system: manager guide
(`docs/authoring-learning-objectives.md`), drafter prompt, both extractor prompts, and now an
authoring-time linter — all sharing the same six-verb vocabulary. Possible future work: frontend
inline display of `criterion_warnings`; an orphan-criterion check (criteria no exercise targets).

## Per-verb evidence standard in the learning-evidence extractor ✅

Added an always-on "Evidence standard by criterion verb" subsection to
`docs/prompts/extract_learning_evidence.md` (right after the criterion-rubric scoring section). It
tells the extractor to read each criterion's leading verb and apply a fixed evidence floor for
`mastered`, capping at `partial` when the demonstration the verb demands is absent:

- states/defines (own-words articulation), writes/implements (student-authored code; tests aren't
  standalone proof), predicts/traces (statement must precede the revealed outcome),
  distinguishes/chooses (choice + grounded justification), explains/justifies (mechanism/why, not
  the what), debugs/corrects (fix + named cause). Fallback: judge literally if the label doesn't
  lead with a vocabulary verb.

This is the counterpart to the drafter-vocabulary change: the same six verbs now mean the same
thing when criteria are written and when they're read back, which is what makes scoring
wording-stable. Plain prose (no `<!--section:-->` marker), so the `EVIDENCE_SECTION_KEYS ==
declared_sections` assertion is untouched. Verified: `test_evidence_sections.py` +
`test_extract_learning_evidence_prompt.py` → 12 passed. **Requires a backend restart.**
Remaining follow-up discussed: mirror the per-verb standard into `extract_testout_evidence.md`
(test-out scorer also scores per criterion); manager-facing LO/MC guidance doc; MC linter.

## Align objective-drafter prompt to the controlled MC verb vocabulary ✅

Groundwork for manager training on writing effective learning objectives (LOs) and mastery
criteria (MCs). Tightened `docs/prompts/extract_course_objectives.md` so machine-drafted criteria
match the standard the evidence extractor reads them back against:

- Step 4 now requires each criterion to be **atomic** (one observable behavior, never joined by
  "and"/"or"), **binary/self-contained**, and **phrased `Student <verb> <concept> <condition>`**
  leading with a verb from a new **controlled vocabulary** (states/defines, writes/implements,
  predicts/traces, distinguishes/chooses, explains/justifies, debugs/corrects). Internal-state
  verbs ("understands", "is aware of") are banned because nothing in a transcript demonstrates them.
- Added the rationale that drives the rules: each criterion is scored on its own and an objective
  is `mastered` only when **every** criterion is demonstrated.
- Rewrote the worked example's criteria to obey the new rules (split compound criteria like
  "prints and identifies", replaced vague verbs "uses"/"creates" with vocabulary verbs).
- Updated Step 2 to point at the Step 4 vocabulary.

Prompt-only change (pipeline worker, no caching) → no tests per the testing policy. **Requires a
backend restart to take effect.** Open follow-ups discussed but not yet done: manager-facing LO/MC
guidance doc; a per-verb evidence-standard section in `extract_learning_evidence.md`; an
authoring-time MC linter.

## Manager Mastery Grid: module → objective → criterion status counts ✅

A new "Mastery Grid" section in the Reporting & Statistics dashboard: a collapsible table grouped
by module → learning objective → mastery criterion, with one column per status (Mastered, Partial,
Struggling, Misconception, Insufficient Evidence, Not Observed). Modules are pure collapsible
parents; objective rows show rollup counts and expand to reveal per-criterion counts. Counts tally
only students with a recorded state row (no enrolled-roster join). Plan:
`~/.claude/plans/i-would-like-to-steady-kay.md`.

- ✅ **Backend**: `ManagerAnalyticsService.get_mastery_grid()` (`manager/analytics_service.py`)
  builds the module→objective→criterion tree, reusing `_objectives_by_id()`/`_all_objective_states()`
  and the new `EvidenceRepository.list_all_criterion_states()`; objectives with no module fall into a
  synthetic "Ungrouped" bucket sorted last. New manager-only route `GET /manager/analytics/mastery-grid`.
- ✅ **Frontend**: `components/manager/MasteryGrid.tsx` (collapsible table; modules default expanded,
  objectives default collapsed) wired into `ReportingView` via a one-shot fetch; styles in
  `reporting.css`.
- ✅ **Tests**: `test_manager_mastery_grid.py` (5, service-level) + 2 route tests in
  `test_manager_analytics_routes.py`; `MasteryGrid.test.tsx` (5). Backend + frontend suites green
  (frontend 981 passed).

## Draft with AI: AI-generated candidate exercises ✅

Managers can draft a candidate exercise with AI from the creation form. They pick the target
objectives/mastery criteria (and an optional subject hint); the AI drafts a complete exercise that
populates the existing form for review/edit before saving. Nothing is persisted until the manager
saves. Plan: `~/.claude/plans/i-want-to-add-glimmering-peacock.md`.

- ✅ **Drafter** (`exercise/drafter.py`): `ExerciseDrafter` pipeline worker — single-shot
  `complete()` with a per-kind `output_config` JSON schema, **no caching**. Resolves objective +
  selected-criteria detail from `CourseRepository`, renders the new prompt, validates with per-kind
  Pydantic models. `draft_from_context()` works without a DB (used by the manual script).
  `DRAFT_SECTION_KEYS` asserted `== declared_sections` in a test.
- ✅ **Prompt** (`docs/prompts/draft_exercise.md`): authoring-quality guidance with one
  `<!--section:kind_*-->` block per exercise kind; the call site selects exactly one. Requires a
  backend restart to reload.
- ✅ **Endpoint** (`exercise/routes.py`): manager-only `POST /exercises/draft`; `ExerciseDrafter`
  wired in `server.py` lifespan. broken_code drafts get a non-blocking integrity warning when the
  hidden tests pass on the buggy starter (reuses the hidden-test runner). Shared field limits
  lifted to `exercise/constants.py` (imported by `mentor.py` too).
- ✅ **Frontend**: `components/DraftExerciseModal.tsx` (reuses `ObjectivePicker` criteria mode +
  loading/error triple); "Draft with AI" button in `ExerciseConfigView` (new-exercise only);
  populates the active tab's form; modal inputs ride in the `mira:exercise-config-form:v1` snapshot
  and clear on save/discard.
- ✅ **Manual tool**: `.scratch/manual_testing/draft_exercise_once.py` (gitignored) — edit consts,
  re-run to iterate the prompt with no backend restart; prints the form fields.
- ✅ **Tests**: `test_exercise_drafter.py` (9), `/exercises/draft` route tests (5);
  `DraftExerciseModal.test.tsx` (8) + 3 `ExerciseConfigView` draft-flow tests. Backend
  `uv run pytest` → 1480 passed, 27 skipped; frontend suite green (one unrelated pre-existing
  WebSocket-timing flake in `MentorStandaloneView`, passes in isolation).

## On-demand prompt sections: load task-specific guidance only when relevant ✅

Several prompts bundled guidance that only applies to a subset of sessions (the canonical case:
`extract_learning_evidence.md` carrying mentor-standalone-only, TA-office-hours-only, and
parent-popup-only blocks in every extraction). The call site already knows the task before loading
the prompt, so that guidance can be gated on session-stable signals. Plan:
`~/.claude/plans/some-of-the-prompts-vivid-karp.md`.

- ✅ **Loader** (`personas/prompt_loader.py`): generalised the existing `<!--focus:-->` filter to
  `<!--section:KEY-->…<!--/section:KEY-->` blocks kept only when `render(..., sections={…})` selects
  the key; added `declared_sections(name)` for coverage assertions.
- ✅ **Annotations**: `extract_learning_evidence.md` (`kind_mentor_standalone`, `ta_completion`,
  `popup_evidence`, `prior_events`, `prior_notes`); pair/nav/broken-code personas (`hidden_tests`
  prose). Require a backend restart.
- ✅ **Wiring**: `summarizer._evidence_sections(input_json)` + `EVIDENCE_SECTION_KEYS`;
  `prompt_context.has_hidden_tests(exercise)` shared by `hidden_tests_block` and the pair/broken
  render sites in `chat_service.py`.
- ✅ **Deliberately skipped**: mentor `active_assignment` gating — the codebase keeps assignment
  data out of the cached system prefix on purpose, so gating prefix prose on per-turn assignment
  presence would defeat conversation-persona caching. Left unconditional.
- ✅ **Tests**: `test_prompt_loader.py` (section filtering + real-prompt guards),
  `test_evidence_sections.py` (derivation + `EVIDENCE_SECTION_KEYS == declared_sections`).
  `cd backend && uv run pytest` → 1466 passed, 27 skipped.

## Mentor standalone → learning profile: flag-gated, objective-scoped summarization ✅

Mentor standalone sessions were always run through the summarizer but with an empty objective
set (no exercise), so they could never record objective evidence and risked a validation error.
Now mentor sessions are summarized only when the mentor flags genuine conceptual signal, and the
flagged session is assessed against the student's active rubric. Plan:
`~/.claude/plans/i-want-to-explore-streamed-catmull.md`.

- ✅ **Storage** (`schema.sql`, `sqlite.py`, `base.py`): new `sessions.learning_signal` +
  `learning_signal_objective_slugs` columns (guarded `ALTER` migrations). Monotonic
  `ConversationRepository.set_learning_signal(conv_id, slugs)` — flag never cleared, named slugs
  unioned. `ProfileRepository.get_session_learning_signal_slugs` reads them for the summarizer.
- ✅ **Mentor tool** (`orchestration/tools/mentor.py`): `flag_learning_signal` (optional
  `objective_slugs`) registered in `MENTOR_STANDALONE_TOOLS` + executor dispatch.
- ✅ **Gate** (`chat_service.py::maybe_run_pipeline`): a `mentor_standalone` session is skipped
  unless `learning_signal` is set — the single chokepoint, so the backstop sweep and the
  manager-analytics branch are gated too.
- ✅ **Summarizer** (`summarization/summarizer.py`): flagged mentor sessions resolve the student's
  course run from evidence and load active objectives (`_objectives_for_mentor_standalone` →
  `_resolve_student_course_run_id` / `_active_objectives_for_run`, reusing `mentor_tools.
  _module_started`); scoped to named slugs, else all active.
- ✅ **Assisted cap**: per-item `guided` field on `ExtractedObjectiveEvidence` → persists
  `assistance_context: mentor_standalone`; `state_service._is_popup_assisted` generalized to cap
  guided mentor evidence at `partial` until unassisted reinforcement.
- ✅ **Prompts**: `mentor_standalone_persona.md` (when to flag, silently); `extract_learning_
  evidence.md` (the `guided` field + mentor-session handling). Require a backend restart.
- ✅ **Tests**: `test_mentor_standalone_objectives.py` (new); extended `test_sqlite_repo.py`,
  `test_pipeline_trigger.py`, `test_mentor_standalone_tool_executor.py`,
  `test_learning_state_service.py`. `cd backend && uv run pytest` → 1449 passed, 27 skipped.

## Misconception redesign: event ledger as single source of truth ✅

Misconceptions were written to two disconnected places (an immutable evidence event read by the
roll-up + a separate note read by mentor/test-out) and could never be cleared — a holistic
misconception event blocked an objective's mastery forever. Redesigned so misconception **events
are the single source of truth**, decoupled from criterion mastery, with an explicit resolution
path. Plan: `~/.claude/plans/during-a-recent-session-elegant-kite.md`.

- ✅ **Storage** (`schema.sql`, `sqlite.py`, `evidence_repository.py`): new nullable
  `learning_evidence_events.resolves_event_uid` (guarded `ALTER` migration, no separate index —
  matches the `criterion_id` precedent). `append_event` gains the param; new
  `list_open_misconceptions(user, course_run?, objective?)` returns misconception events with no
  referencing resolution (left-anti-join).
- ✅ **Roll-up** (`state_service.py`): misconception + `misconception_resolved` events are
  partitioned out of the criterion/holistic state machine; an open misconception forces the
  objective to `misconception` (never `mastered`); resolving it lets the objective roll up.
  Mastering a neighbouring criterion no longer silently clears a misconception. Free-floating
  (objective-less) misconceptions block nothing.
- ✅ **Summarizer** (`summarizer.py`, prompts): new `misconceptions[]` / `resolved_misconceptions[]`
  extractor output + `ExtractedMisconception(Resolution)` models; `_persist_misconceptions`
  (idempotent: new ones deduped per `(objective, interpretation)`, resolutions deduped via the open
  view); `prior_open_misconceptions` fed back into context; misconception notes dropped.
- ✅ **Readers** switched to the open-misconception view: `testout_rubric` (events, closes the
  canonical "all criteria mastered + one misconception" test-out case), `assessor` block,
  `mentor_tools.get_objectives_overview`, and `debrief_service` (suppresses misconceptions resolved
  in-session).

**Tests:** state-service (open blocks → resolve unblocks → mastered; criterion mastery doesn't
clear; free-floating; recurrence), evidence-repo (open view + anti-join), summarizer (persist +
idempotent re-run + free-floating + context plumbing), testout-rubric/assessor/mentor/debrief
readers. Full backend suite green (1434 passed, 27 skipped).

## Broken-code read-only transcript: show original buggy starter ✅

The manager/self read-only evidence view (`EvidenceModal`) rebuilds a broken-code session's
code history from stored messages, but the buggy starter code is never a stored message — so
the original code state was missing and clicking pre-change messages did nothing. Fixed to
mirror the live view's resume behaviour (`chat_service._on_join`):

- ✅ **Backend** (`manager/analytics_service.py`): `_code_history_from_messages` takes optional
  `starter_code`/`starter_language` and, for `broken_code`, prepends the starter as snapshot 0
  at the earliest message's ts. New `_broken_code_starter` helper fetches it from the exercise.
  Wired into `get_evidence`, `_get_raw_evidence`, and `run_evidence_code` (so snapshot indices
  stay aligned for the Run button).
- ✅ **Frontend**: no change needed — `EvidenceModal` rewind (`handleMessageClick` →
  `snapshotIndexForMessage`) is shared/data-driven; clicking a pre-change message now resolves
  to the prepended starter.

**Tests:** `tests/test_code_history_extraction.py` (+3) and `tests/test_manager_analytics_routes.py`
(+2 broken-code evidence/run-code); full backend suite green.

## Exercise History view (student + manager) ✅

A chronological view of a student's completed (pipeline-processed) exercise sessions,
grouped into collapsible per-calendar-day sections (newest first). Plan:
`~/.claude/plans/help-me-plan-a-cosmic-shell.md`.

- ✅ **Backend — star storage**: new `sessions.starred` column (`schema.sql` + guarded
  `ALTER TABLE` in `run_migrations`). Per-session, owned by the student.
- ✅ **Backend — repo**: `list_exercise_history(user_id)` (pipeline-processed, non-test,
  non-mentor-popup; **includes archived** so discarded restarts stay findable; newest first;
  joins `exercises` for titles) + `set_session_starred` (owner-checked) in `sqlite.py`;
  `ExerciseHistoryEntry` dataclass in `storage/base.py`.
- ✅ **Backend — routes** (`conversations/history_routes.py`, mounted in `server.py`):
  `GET /me/exercise-history` (with `starred`), `GET /manager/students/{id}/exercise-history`
  (omits `starred`), `GET /me/conversations/{id}/evidence` + `POST .../run-code` (self-scoped,
  owner-checked, reuse the manager analytics service). Star toggle `PUT
  /conversations/{id}/starred` added to the conversations router.
- ✅ **Frontend**: `ExerciseHistoryView` (role-branching) — student mode stars + "show only
  starred"; manager mode searchable student combobox, no stars. Row click opens `EvidenceModal`
  (generalised with a `source: 'manager' | 'self'` prop). `lib/historyGrouping.ts` day-bucketing
  helper; `styles/exercise-history.css`; entry-point cards in both home views; `'exercise-history'`
  route added.

**Tests:** backend `tests/test_exercise_history.py` (19) + full suite green; frontend
`ExerciseHistoryView.test.tsx` (6), `historyGrouping.test.ts` (2), `EvidenceModal.test.tsx`
(+2 self-source) — full frontend suite 963 passed. **Manual UI:** not run this session.

## Criterion-grained learning profile — surfacing (frontend session) ✅

Surfacing the criterion grain (backend Phases 1–5 already landed). Plan:
`.scratch/frontend_work.md`. All tasks complete:

- ✅ **0a** — `GET /courses/{slug}/coverage` (and `GET /courses/{slug}`) include each
  objective's mastery criteria inline (`_coverage_entries_with_criteria` in `course/routes.py`).
- ✅ **0b** — student "My Skills" objectives view returns a per-objective `criteria` breakdown
  (visible criteria only, label + `student_state`, no rubric text). `ObjectiveEntry` gained a
  `criteria` field + `criteria_payload()`; `objectives_view._render_entry` renders it.
- ✅ **0c** — mentor `get_objectives_overview` returns all criteria (incl. hidden) with states
  per objective plus top-level active `learning_notes` (anchors / off-rubric misconceptions).
  Tool description updated.
- ✅ **A** — exercise-authoring criterion-selector tree: `ObjectivePicker` gained a `criteria`
  mode (collapsible module→objective→criteria checkbox tree + "Expand all selected").
  `ExerciseConfigView` stores selected `criterion_uid`s (empty = whole rubric); stops
  authoring free-text success criteria.
- ✅ **B** — relabelled `completion_criteria` field to "Task framing for the persona" with a
  HelpIcon clarifying it does not affect mastery (DB column name unchanged).
- ✅ **C** — My Skills per-criterion breakdown UI (`ObjectivesView`) with state pills
  (mastered/in progress/needs work/not observed); help content updated.
- ✅ **D** — mentor surfaces: tool-output only (satisfied by 0c); no frontend view renders the
  overview, so no new UI.

**Tests:** backend +3 (coverage criteria, student criterion breakdown, mentor criteria+notes);
frontend +4 ObjectivePicker criteria mode, +1 ObjectivesView breakdown, ExerciseConfigView
criterion-selector tests rewritten. Suites green (1 pre-existing flaky MentorStandalone test
passes in isolation).

## Connection UX + manager-stats timezone (2026-06-23) ✅

Three UX changes:

- **Retries bypass the rate limit.** `ClientChatMessage` gained an `is_retry` flag
  (`ws/protocol.py` + `lib/protocol.ts`); `ws/routes.py` skips the inter-message rate limiter
  when it is set, so a retry never bounces back as a no-Retry "too fast" notice. Resend-spam is
  now gated client-side: `ChatPanel` disables the "Retry last message" button for 5s after a
  press. All seven views' `handleRetry` send `is_retry: true`.
- **Connection banner replaces the status dot.** Removed the `WsStatus` "connected" indicator
  (it implied the AI API was being monitored, not just our WebSocket). New `ConnectionBanner`
  renders from `TopBar` whenever `status !== 'connected'` ("Connecting…" on first connect,
  "Connection lost. Reconnecting…" on a drop). `WsStatus.tsx`/`.test.tsx` deleted; topbar CSS
  updated (`.leave-btn` right-aligned, `.connection-banner` styles).
- **Manager statistics use the course timezone.** `ReportingView` fetches the current course
  run's timezone and renders all session/last-active dates (`formatDate(iso, tz)`) and the
  "Active Users by Hour" histogram in it (new `shiftHourBucketsToTimeZone`/`tzAbbrev` in
  `lib/datetime.ts`); the chart title shows the course tz abbreviation instead of "(UTC)".
  Defaults to UTC until the course loads.

**Tests:** backend +1 (`test_ws_rate_limit.py` retry-bypass). Frontend +1 ChatPanel cooldown,
+3 ConnectionBanner, +2 datetime helpers, +1 ReportingView tz label. Suites: frontend 948 passed.

## Test-out feature fixes (2026-06-23) ✅

Six fixes from manual testing of the student "test out" flow (assessor persona).

- **Prompt** (`assessor_persona.md` + `handlers/assessor.py`): reworded the assessment-format
  "How to start" section (defensive code bullet, typo) and removed the `{student_name_block}` so
  the assessor neither has the name injected nor asks for it.
- **Objective-state refresh** (`tools/assessor.py`): `submit_for_assessment` already wrote a
  `partial` evidence event on a non-pass but never recomputed `student_objective_states`; now calls
  `LearningStateService.derive_for_student` so partial credit surfaces in My Skills/mentor. Mastery
  is objective-level only — there is no per-criterion tracking, and fully-mastered objectives are
  already blocked from test-out (`_TEST_OUT_BLOCKED_STATES`).
- **Opening turn** (`chat_service.py`): added a `testout` auto-greeting (hidden "Hi.") so the
  assessor opens the conversation like other session kinds.
- **Mobile toggle** (`AssessorView.tsx`): ported the `useIsPhone` + `PanelToggle` Chat/Code/Terminal
  pattern (reusing `panel-toggle.css`) so a coding test-out is usable on phones.
- **Assessing indicator**: new `assessment_status` (running/done) WS message emitted around grading
  (in a `finally`, so it always clears); `AssessorView` shows an "Assessing your responses…"
  indicator while running.

**Tests:** backend +8 (`test_assessor_prompt.py`, `test_assessor_tool.py`,
`test_chat_service_assessor_greeting.py`); frontend +5 (AssessorView phone layout + indicator).
Full suites: backend 1374 passed / 27 skipped; frontend 944 passed (1 pre-existing flaky
MentorStandalone test passes in isolation). Note: prompt-template edits need a backend restart.

## Manager "Test exercise" sessions (2026-06-23) ✅

Managers can now test an exercise from the config form without publishing it to students.

- **Backend:** `is_test_run`/`test_seq` on `sessions`, `is_test_draft`/`test_draft_source_id` on
  `exercises` (idempotent migrations). New manager endpoints in `exercise/routes.py`:
  `POST /exercises/test-draft` (upserts one reusable draft row holding the in-progress config —
  a clone for an already-saved exercise, source-linked), `POST/GET /exercises/{id}/test-sessions`
  (sessions numbered `test_session_N` via `max(test_seq)+1`), and `DELETE
  /exercises/test-sessions/{conv_id}` (hard delete). `delete_exercise` cascades test sessions +
  clone; brand-new exercises adopt their pre-save draft on first save (`adopt_test_draft_id`).
- **Pipelines/visibility:** `maybe_run_pipeline` early-returns for `is_test_run`; test sessions are
  excluded from session-listing queries (active-for-exercise, per-user, backstop sweep) so they
  stay invisible to summarization, analytics, and the manager assistant.
- **Cost:** test turns are labelled `test_<persona>` and surface as a separate "exercise test runs"
  spend category, still billed to the manager (who owns the session).
- **Frontend:** "Test exercise" button + confirm modal in `ExerciseConfigView`; form state is
  snapshotted to localStorage so it is restored exactly on return. TA tests route through the
  persona picker (one topic per session); pair/broken launch directly into the live view. A test
  session list (numbered, clickable → read-only `EvidenceModal` transcript, with an "x" delete)
  shows when editing. New helper `lib/testExercise.ts`.

**Tests:** backend +13 (`test_test_exercise_feature.py`, pipeline-skip, spend category). Frontend
+13 (`testExercise`, PersonaSelectView test-mode, ExerciseConfigView test flow). Full suites:
backend green, frontend 940 passed.

## Manager insight pipeline kill-switch (2026-06-23) ✅

The manager-focused post-session analytics pipeline is ~1/3 of MIRA's API cost and currently
yields little value, so it's now gated behind a system-config flag, **default OFF**.

- **Gate:** new `manager_pipelines_enabled` config key (seeded `"false"`). The summarizer's
  `_maybe_extract_manager_analytics` returns early via `_manager_pipelines_enabled()` unless the
  flag is truthy. This covers the whole manager branch — manager session insights, concern
  flags/events, and the per-student manager profile rebuild.
- **Student-facing unaffected:** learning-evidence extraction, objective/mastery states, and the
  `session_summaries` markdown (which feeds the popup mentor + data export) still run.
- **Not retroactive:** the check happens at session-end pipeline fire time, so enabling the flag
  only affects sessions whose pipeline runs after the toggle is saved.
- **UI:** dedicated toggle ("Manager insight pipelines") in the manager System Configuration view,
  mirroring the objective opt-out toggle.

**Tests:** backend 1355 passed / 27 skipped (2 new summarizer-gate tests). Frontend 931 passed
(3 new toggle tests).

## My Skills + course-config objective fixes (2026-06-22) ✅

Addressed reported issues on the new My Skills page and the manager Approved-objectives view.

- **My Skills scroll:** `.objectives-view` is now a flex column that fills the root and the
  `.objectives-body` scrolls, so long objective lists no longer overflow behind the fixed root.
- **Clickable exercises:** exercise names under each objective are buttons; clicking one opens a
  "Do you want to go to this exercise now?" confirm modal. Yes resolves the full student exercise
  record (`/exercises/student-list`) and launches it through a new shared `lib/launchExercise.ts`
  helper (also adopted by `ExerciseListView.openItem`), so an in-progress session resumes its
  existing state exactly like normal navigation.
- **Course config — expand criteria:** clicking an approved objective toggles its completion
  criteria inline (fetched once, cached; cache invalidated on save) instead of forcing "Edit
  objective".
- **Course config — stacked edit form:** already implemented (the edit row carries
  `record-row--edit-stacked`, covered by an existing test) — no change needed.
- **Clarifications:** "In progress" = `partial` mastery state. Misconceptions are **not** surfaced
  distinctly — both `misconception` and `struggling` collapse into the "Needs work" badge.

**Tests:** frontend 928 passed (added `launchExercise.test.ts`, 2 My Skills modal tests, 1
course-config expand test). `tsc --noEmit` clean.

## Per-student objective opt-out (2026-06-22) ✅

Students can dismiss objectives they don't want to review (MIRA isn't an assessment tool — review
is optional). Opt-out is the lightweight counterpart to test-out: no demonstration needed, just
"I don't want to review this." Mirrors the manager `practice_excluded` flag but per-student and
reversible.

- **Data:** `student_objective_optouts (user_id, objective_id)` table + `StudentObjectiveOptoutRepository`
  (set/clear/list/bulk). Gated by the `student_objective_optout_enabled` system-config flag
  (`student_optout_enabled` helper), **default OFF**.
- **Effect:** opted-out objectives drop from the mentor's `get_objectives_overview` recommendations
  (same filter point as `practice_excluded`) but stay visible-but-marked in My Skills so the
  student can reverse them. The mentor's learning brief is intentionally untouched.
- **Manager control:** while the flag is OFF, stored opt-outs are ignored (objectives reappear),
  the opt-out endpoints 403, and the student UI hides all opt-out controls. A toggle in the
  manager System Configuration view sets it.
- **Endpoints:** `POST/DELETE /me/objectives/{id}/optout` (per objective) and
  `POST/DELETE /me/modules/{id}/optout` (bulk per module); `/me/objectives` now returns
  `optout_enabled` + per-objective `opted_out`.
- **Frontend:** per-objective "Opt out / Undo" and per-module "Opt out of module / Undo" controls
  in My Skills (shown only when enabled; a button is omitted entirely if opt-out would be its only
  action); opted-out cards are dimmed and badged "Opted out".

**Tests:** opt-out repo, route (default-off 403 + enable/set/clear + ignored-when-disabled),
mentor-overview filter, and ObjectivesView opt-out UI — all green.

## Test-out: demonstrate mastery outside exercises (2026-06-22) ✅

Students can test out of an objective they already know via a short, strict assessment, so the
mentor stops recommending practice for it. Reuses MIRA's conduct/judge separation: a dedicated
**assessor** persona conducts (read-only); the independent summarization pipeline judges and
writes, keyed by `conv_id`. A passed test-out records a `mastered` event tagged
`assessment_mode: "test_out"` — which already ranks below `untouched`, so no derivation/ranking
change was needed.

**Backend (done):**
- `GET /me/objectives` — student "My Skills" view: objectives grouped into module sections
  (newest-available first), each with state + targeting exercises + `can_test_out`. Shares
  `build_objective_entries` with the mentor overview tool; withholds success/mastery criteria.
- `sessions.testout_objective_id` (+ migration) records the single objective an assessor
  session assesses.
- Dedicated `assessor` persona (kind/prefix `testout`): `assessor_persona.md` (strict, no hints,
  probes every criterion), Persona builder, `AssessorHandler`, and a `submit_for_assessment`
  tool that runs the independent extraction and relays the verdict (never writes the profile).
- Summarizer: `extract_testout_evidence.md` + objective-anchoring for `testout` sessions (real
  `objective_id`/`course_run_id`, `test_out` provenance) + strict gate (a `mastered` below
  `high` confidence is recorded as `partial`). Wired into the summarization eligibility + a
  `testout` scenario description.
- `POST /conversations` accepts `kind="testout"` + `testout_objective_id`.

**Frontend (done):**
- `ObjectivesView` ("My Skills") with collapsible module sections, targeting-exercise lists,
  and a Test-out button; nav card on the home screen.
- `AssessorView` single-conversation test-out chat; `createTestoutConvId` launch helper; routes.

**Phase 2 (done) — coded test-out:** coding objectives (a single distinct
`starter_code_language` among their targeting exercises) get an editable code panel + terminal
in the assessor session. Language is derived server-side (`_derive_language`) and surfaced on
`/me/objectives`; the existing `run_code` WS path executes the code (no exercise needed — only
broken-code is gated) and `save_code_snapshot` flows the student's code into the extractor's
context. Conceptual objectives (no derived language) stay chat-only. `AssessorView` reuses
`EditableCodePanel` + `TerminalPanel` and bundles code/terminal into chat like pair coding.

**Tests:** new backend tests (student view + language derivation, /me/objectives route, session
target, test-out summarization anchoring + gate) green; frontend full suite 918 passing incl.
new ObjectivesView + AssessorView tests; `tsc` clean. Full backend suite passes apart from
pre-existing Docker-runner flakiness that surfaces only under concurrent Docker load (the
affected tests pass in isolation).

## Per-exercise data files + sandbox resource overrides (2026-06-21) ✅

Managers can attach data files to an exercise; a copy of each is mounted into the sandbox
on every run so student/exercise code can `open("filename")` directly. Files are configured
during exercise authoring, stored on disk, and discarded automatically after each run
(the runner destroys the container per run). Exercises can also override the sandbox memory
limit and timeout for data-heavy work.

**Backend:**
- New `exercise_files` table (metadata) + on-disk bytes under `data_files_dir/<exercise_id>/`;
  `run_mem_limit_mb` / `run_timeout_s` columns on `exercises`. Migration adds columns to
  pre-existing DBs (table via `CREATE TABLE IF NOT EXISTS`).
- `ExerciseFileRepository` (metadata) + `ExerciseFileStore` (disk I/O, run-kwargs builder,
  cleanup). Config: `data_files_dir`, `max_exercise_files_bytes` (50 MB), `max_single_file_bytes`.
- REST: `POST/GET/DELETE /exercises/{id}/files` (multipart upload streamed with size +
  filename-traversal validation; manager-only except the student-gated list). Exercise delete
  removes the on-disk dir (DB rows cascade).
- Runner injects files into `/sandbox/data` (cwd) via the existing tar path; resource
  overrides create a dedicated container off-pool. Files + overrides threaded through the
  live run, hidden-tests tool, and debug endpoint.

**Frontend:**
- `ExerciseDataFilesSection` (manager editor, edit-mode): list/upload/delete + total-size
  indicator; memory/timeout override inputs.
- `ExerciseDataFileList` (read-only student list under the terminal in pair coding).

**Course package export/import:** the course-config ZIP now carries each exercise's data-file
bytes (under `data_files/<slug>/<filename>`) plus the `run_mem_limit_mb` / `run_timeout_s`
overrides, so a re-import recreates the exercise completely. `format_version` stays 1
(additive/backward-compatible); binary files handled via a new `_read_bytes` zip helper.

**Sandbox cwd fix:** `run.sh` cd's into `/sandbox/data` before both `before.sh` and the
student script, restoring the setup-script↔student shared-cwd contract (the initial
cd-into-data change broke before_script-seeded files). Data files are mounted as writable
`0666` copies (read/append/overwrite, discarded per run).

**Tests:** backend 1364 passing incl. Docker e2e (data-file read, non-persistence, mem-limit
override) and course-package data-file round-trip; frontend 912 passing. `tsc` clean.

## "Start Again" persona forgot exercise topic (2026-06-20) ✅

After clicking **Start Again** / **Start New Session**, the AI persona described the wrong
topic (e.g. a "filter even numbers" task became "implement a BST"; a single-topic TA
office-hours session turned into the student being confused about every topic at once).

**Root cause:** the restart handlers in `MainView` and `PairCodingView` created a fresh
`conv_id` and sent an explicit `join` WebSocket message that *omitted* the exercise context
the mount-time join carries — `MainView` dropped `exercise_id` + `topic_index`, `PairCodingView`
dropped `exercise_id` + `mode`. Backend `on_join` then set `_session_exercise[conv_id] = None`
(and `_session_topic_index = None`), so the persona's opening prompt rendered an empty
`{exercise_description}` (pair) or `format_topics(None)` returned *all* topics (TA) → the
persona hallucinated a topic. `BrokenCodeView` already passed `exercise_id`, so it was the
reference pattern.

**Fix:** appended the same conditional ref spreads to all four explicit restart/new-session
joins so the backend receives the exercise context for the fresh conversation. Frontend-only;
no backend change.

**Tests:** new MainView + PairCodingView cases asserting *every* join targeting the fresh
conv_id carries the exercise context (guards against the effect-driven join masking the bug).
Frontend suite: 903 passed; tsc clean.

## Editor wheel-scroll + stacked chat/diagnosis layout (2026-06-20) ✅

Follow-ups after browser testing the read-only editor:

1. **Mouse-wheel still didn't scroll the locked editor** (drag-select did). Root cause
   diagnosed via Playwright: CodeMirror's base theme sets `.cm-editor { position: relative
   !important }`, which silently beat the `position: absolute` rule we added. That made
   `.cm-scroller` clientHeight == scrollHeight (681 px each) — nothing to scroll. Fix: added
   `!important` to our `position: absolute` override in `code.css` so it wins the race.
   Playwright confirmed: scrollTop advances 200 px on wheel event. ✅

2. **Diagnosis form could fill the right panel with no way to reach the chat.** Restructured
   the broken-code right column: chat now sits *above* the diagnosis form in a single
   scrollable column (`.right-col--diagnosis` → `overflow-y: auto`; chat `flex: 1 1 280px`
   with `min-height: 280px`; form natural height). Tall screens show both; short windows and
   phones overflow so the user scrolls down from chat to form and back up. Same element is
   the phone "Chat" tab, so the scroll behavior applies there too.

**Tests:** new BrokenCodeView cases (chat precedes form in DOM; scroll mode drops on unlock).
Frontend suite: 901 passed. Wheel-scroll fix verified end-to-end with Playwright.

## Read-only editor scrolling + rewind-to-starter on resume (2026-06-20) ✅

Two broken-code issues:

1. **Locked editor couldn't scroll.** `EditableCodePanel` used `editable={!readOnly}`,
   which sets CodeMirror's `EditorView.editable=false` — making the content non-focusable.
   If the buggy code ran past the visible viewport the student couldn't reach it. Fixed by
   switching to the library's `readOnly` prop (`EditorState.readOnly`): edits stay blocked
   but the editor remains focusable, so keyboard scrolling, mouse scrolling, and text
   selection all work.

2. **Couldn't rewind to starter code in a resumed session.** Confirmed the playback
   behavior: in the *original* session the starter arrives via `code_update` and becomes
   snapshot 0 (it precedes the greeting), so rewinding to index 0 and clicking the opening
   message both land on the starter. In a *resumed* session, `code_history` is rebuilt from
   stored *messages* only — and the starter is never a message — so index 0 was the first
   *edit*, and clicking the opening greeting resolved to `-1` (no-op).

Done:
- ✅ `EditableCodePanel` uses `EditorState.readOnly` instead of `EditorView.editable=false`.
- ✅ Backend `on_join` prepends the starter (or blank) as `code_history[0]` on a resumed
   broken-code session, timestamped at the earliest message so every edit sorts after it
   and the opening message resolves to it.
- ✅ Frontend `code_update` handler in `BrokenCodeView` de-dups: the resume's trailing
   "latest code" replay no longer appends a duplicate of the last snapshot.

**Tests:** EditableCodePanel read-only assertions updated to `EditorState.readOnly` /
`aria-readonly` + a focusable-while-read-only case; new BrokenCodeView resume test (click
opening message → rewinds to starter, no duplicate); 3 new backend `test_code_history.py`
cases (prepend starter, prepend blank, fresh session doesn't prepend). Full suites:
frontend 899 passed, backend 1306 passed.
**Manual:** not run — UI scroll/rewind behavior best confirmed in-browser.

**Note:** the starter-prepend and de-dup were scoped to `broken_code`; pair-coding resume
has the same shape but the navigator persona authors code at the greeting's timestamp, so
prepending there needs separate handling — left as a follow-up.

## Focus-conditional pair prompts + "Sure!" greeting fix (2026-06-19) ✅

The `pair_coder_driver`/`pair_coder_nav` prompts shipped all three interaction-focus
variants (low/medium/high) permanently, in two places each ("Handling failures" depth +
"Behaviour by interaction focus"). Only one level ever applies per exercise, so the model
read two contradictory rulebooks it was told to ignore — a real bleed/confusion risk and a
small (~300–400 token) per-turn cost on the cached prefix.

Also investigated: pair coach always opened first turns with "Sure! The task is to…".
Root cause (confirmed by tracing): not a prefill or code (`prefill=None`); the auto-greeting
(`_send_auto_pair_greeting`) sends a bare `"Hi."` user turn, and the model treats the
task-laden system prompt as the request + `"Hi."` as the go-signal, opening with agreeable
filler. Neither persona had any first-turn opening instruction.

Done:
- ✅ Focus-conditional blocks: templates carry all three levels wrapped in
  `<!--focus:LEVEL-->…<!--/focus:LEVEL-->` markers; `PromptLoader.render` strips the
  non-matching blocks when a `focus` value is supplied (already passed by
  `_render_pair_system`). All level text stays in markdown; only the selection regex is in
  Python. No new files — kept levels adjacent for easy comparison/tuning.
- ✅ Added first-turn opening instruction to both personas: greet, restate the task, do not
  lead with "Sure!"/"Of course!".

**Tests:** 4 new `test_prompt_loader.py` cases (focus filtering, multi-region, no-focus
passthrough, real pair templates inject one level). Full backend suite: 1326 passed.
**Manual:** not run — prompt edits need a backend restart to take effect.

## Hidden test source visible to pair-coding personas (2026-06-19) ✅

During test runs the `pair_coder` / `broken_code` personas struggled to use hidden tests
to guide students. Root cause (confirmed by tracing): the persona never saw the test
*bodies* — only one failing assert line + message from the `run_hidden_tests` traceback,
with no view of the setup behind each assertion or the unreached cases. The exercise
description and descriptive assert messages were fine; the persona just lacked the spec.

Done:
- ✅ New `hidden_tests_block(exercise)` helper in `orchestration/prompt_context.py` — wraps
  the static hidden test source in a `<hidden_tests>` delimiter (empty string when absent).
- ✅ Injected into the **cached system prompt** (not tool output): static per exercise, so
  it rides the cacheable prefix at zero marginal per-turn cost and is available from turn 1.
- ✅ Extracted `ChatService._render_pair_system(conv_id)` so the pair handler and the
  auto-greeting share one render path (they had drifted — greeting omitted `criteria_block`).
  Wired `hidden_tests` into both pair sites and `_render_broken_code_system`.
- ✅ Rewrote the "Private hidden tests" sections in all three prompts (driver, navigator,
  broken_code) to use the block as a private spec / "map" while never revealing it.

**Tests:** new `test_prompt_context.py` (helper) + 5 render assertions in
`test_chat_service_pair.py`. Full backend suite: 1322 passed.
**Manual:** not run — needs a backend restart (prompt edits aren't hot-reloaded) then a
live pair session on the singleton exercise to confirm the coach references specific
failing behaviour without quoting tests.

## Phone support for student-facing views (2026-06-19) ✅

MIRA had no deliberate phone support. Two problems: the chat input box was hidden
behind mobile browser/nav chrome, and the desktop side-by-side layouts were unusable
at phone widths. Scope (user-confirmed): student essentials only; top segmented toggle;
input-box fix as its own first commit.

Done:
- ✅ **Input-box fix (standalone).** `100vh` → `100dvh` (with `100vh` fallback) on the
  `body`/`#root`/`.reporting-view` full-height containers; `viewport-fit=cover` on the
  viewport meta; `env(safe-area-inset-bottom)` padding on `.chat-input-row`. Root cause
  was `100vh` resolving to the URL-bar-collapsed viewport, pushing the bottom of the flex
  column below the visible fold under `overflow: hidden` — not a flexbox bug.
- ✅ **Foundation.** New `hooks/useIsPhone.ts` (matchMedia `(max-width: 700px)`,
  defensive when matchMedia is absent) + `components/PanelToggle.tsx` segmented control
  + `styles/panel-toggle.css`. Both unit-tested.
- ✅ **Exercise views** (`PairCodingView`, `MainView`, `BrokenCodeView`): on phone a
  `Code | Chat` toggle below the TopBar collapses the side-by-side layout to one
  full-width panel (reuses the existing `.left-col.hidden` + new `.chat-panel.hidden`;
  BrokenCode's `.right-col` toggles via inline display). Resize handles hidden, terminal
  height capped via media query.
- ✅ **Mentor standalone**: `History | Chat` toggle; the 250px sidebar and chat switch via
  a `phone-show-history`/`phone-show-chat` body modifier; selecting/creating a conversation
  jumps to Chat.
- ✅ **Polish**: TopBar wraps and drops the long logo suffix on phone; home card grid forced
  to one column with tighter padding. Login already responsive (no change).

**Tests:** `cd frontend && npm test` → 894 passed (+13: useIsPhone, PanelToggle, and a
phone-layout block per exercise/mentor view). `tsc --noEmit` clean.
**Manual UI:** not run in this session (recommended: DevTools device emulation + a real
Android phone — confirm input reachable and toggles switch panels).

Follow-up refinements (same day):
- ✅ **Keyboard-safe layout.** Added `interactive-widget=resizes-content` to the viewport
  meta so the on-screen keyboard shrinks the layout viewport (TopBar stays visible, the
  chat message area compresses) instead of overlaying and pushing content up with blank
  space left behind.
- ✅ **Chat-first default.** Phone exercise views now default the active panel to **Chat**
  (shown before Code) on start.
- ✅ **Terminal as a third tab.** The phone toggle is now `Chat | Code | Terminal`. The
  terminal is hidden in the Code view (freeing space) and fills the panel in the Terminal
  view, driven by `.left-col.phone-code`/`.phone-terminal` modifier classes.
- Tests: 897 passed (per-view phone blocks updated for the Chat default + a Terminal-tab
  assertion). `tsc` clean.

## Browser Back/Forward navigation within MIRA (2026-06-19) ✅

The custom event router (`mira:navigate`) never touched the History API, so the
first browser Back press left MIRA entirely. Now Back/Forward navigate between
MIRA pages like a normal web app.

Done:
- ✅ `App.tsx` integrates the History API: seeds the current entry with
  `replaceState` on mount, `pushState`s on every `mira:navigate`, and restores
  route + routeState from `history.state` on `popstate`. Login redirect on a
  rejected token uses `replaceState` so Back can't return to a 401 route.
- ✅ New `hooks/useLeaveOnBack.ts` runs a callback on `popstate` (latest-ref so
  the inline closure can capture current `convId`/`send` without re-subscribing).
- ✅ All three exercise views (`MainView`, `PairCodingView`, `BrokenCodeView`)
  call `useLeaveOnBack` to send `end_session { status: 'in_progress' }` when the
  user presses Back — same as choosing "Still in progress", with no confirmation
  modal. The router handles the actual route change.

**Tests:** `cd frontend && npm test` → 876 passed (+11 new: 3 hook, 4 App routing,
1 per exercise view). `npx tsc --noEmit` clean. New lint findings are the
codebase's existing tolerated `ref.current = x` during-render pattern.

## Manager Reporting & Statistics — navigation + correctness improvements (2026-06-19) ✅

Five independent improvements to the manager Reporting & Statistics view, plus a
panel-extraction refactor of the 1,500-line `ReportingView.tsx`.

Done:
- ✅ **Module filter** (Item 1): `GET /manager/analytics/overview?module_id=` scopes
  insights by exercise→module; frontend `ModuleFilter` dropdown above both the Manager
  Analytics Overview and Exercise Effectiveness panes, defaulting to the active module
  (`lib/activeModule.ts`, tie-break later start → later end → alphabetical).
- ✅ **Clear concerns** (Item 2): `reviewed_at` column on `manager_concerns` (+ migration);
  `list_concerns(..., include_reviewed=False)` hides reviewed from the UI;
  `PATCH /manager/analytics/concerns/{id}/review`; the manager assistant still sees reviewed
  concerns (`get_flagged_concerns` → `include_reviewed=True`, surfaced in `format_concerns`).
- ✅ **Spend regroup** (Item 3): `live_conversation` → display "exercises/mentor sessions"
  with two expandable groups (Exercises = TA office hours/pair coding/broken code; mentor
  sessions = popup/standalone); `broken_code` now categorized; new shared
  `MANAGER_ACTIVITY_LABELS` + `manager_activities` category. Display names everywhere
  (no raw labels).
- ✅ **Usage-by-User exclusion fix** (Item 4): `/manager/stats/summary` now excludes
  manager-activity *labels* (analytics/profile/objective-extraction/assistant) from student
  rows even when recorded under a student account; `learning_evidence_extraction` stays.
- ✅ **Effectiveness metric fix** (Item 5): room-to-improve rate (per topic-entry): Improvement
  = share of topics entered struggling/partial that improved; Mastery = share of evidenced
  topics ending mastered; `null` → "—". Fixes the >100% bug; added in-table help text.
- ✅ **Refactor**: extracted `ConcernInbox.tsx`, `ExerciseEffectiveness.tsx`, `ModuleFilter.tsx`,
  and shared `views/reporting/{types.ts,shared.tsx}` from `ReportingView.tsx`.

**Tests:** backend `uv run pytest` → 1313 passed; frontend `npm test` → 866 passed;
`npm run build` clean. New tests: `test_exercise_effectiveness.py`, spend-breakdown +
stats-routes + concern-repo + analytics-route additions, `activeModule.test.ts`,
`ConcernInbox.test.tsx`, updated `SpendBreakdown`/`ReportingView` tests.
**Manual UI:** not run in this session.

## Click-a-message → show code snapshot, across all coding views + manager (2026-06-19) ✅

Previously only pair-coding navigator mode let you click a message to jump the code
panel; the manager evidence modal had no such link, and broken-code sessions showed
no code there at all. Now every coding surface resolves a clicked message to the code
state **as of** that message (latest snapshot with `ts <= message.ts`).

Done:
- ✅ Shared helper `frontend/src/lib/codeSnapshots.ts` (`snapshotIndexForMessage`,
  `<=` resolution, order-independent) + tests.
- ✅ `MessageList` makes **all** messages clickable (was peer-only).
- ✅ Wired click-to-snapshot in `PairCodingView` (both driver + navigator; dropped the
  exact-match `msgCodeMap` in favour of the helper), `MainView`, `BrokenCodeView`, and
  the manager `EvidenceModal`. Live snapshots are re-stamped with the server message
  `ts` (reusing `pendingCodeIndexRef`) so live resolution matches reloaded sessions.
- ✅ Manager modal: added `broken_code` to `canReplayCode` and a "Debugging Coach"
  label; aligned backend `_code_history_from_messages` with the live extractor in
  `chat_service._on_join` so broken-code sessions surface code (kinds + user
  `[CODE CHANGE]` extraction + sort).
- Mentor / mentor-standalone intentionally excluded (no code panel).

**Tests:** `cd frontend && … npm test` → 856 passed; `cd backend && uv run pytest`
→ 1300 passed; `npx tsc --noEmit` clean. New tests: `codeSnapshots.test.ts`,
EvidenceModal click + broken-code replay, per-view click tests, backend
`test_code_history_extraction.py`.
**Manual UI:** not run in this session.

## Per-student mentor personality + socratic default (2026-06-17) ✅

The 4 mentor personalities were a single course-wide manager setting. Now the
default is **socratic** and each student can choose their own from user settings;
the per-student choice overrides the course-wide default.

Done:
- ✅ Default `mentor_personality` config → `socratic`; added shared
  `MENTOR_PERSONALITIES` set + `DEFAULT_MENTOR_PERSONALITY` in
  `storage/config_repository.py`.
- ✅ Per-user storage: `users.mentor_personality` column (schema.sql + idempotent
  ALTER migration in sqlite.py); `UserRepository.get/update_mentor_personality`.
- ✅ `/auth/me` GET returns `mentor_personality`; PATCH accepts + validates it
  (422 on unknown value).
- ✅ `ChatService._load_personality_block(conv_id)` resolution order: student's own
  value → course-wide config → socratic. Both call sites (chat_service auto-greeting,
  mentor standalone handler) pass conv_id.
- ✅ Frontend: `SettingsView` Account tab now has a Mentor Personality selector;
  shared `/auth/me` fetch lifted into `AccountSection` (one GET, passed to both
  data-driven forms). New + updated tests.
- Backend personality/auth tests green; frontend 845 tests pass. (Pre-existing
  Docker container-teardown 404 flake in test_stats_routes is unrelated.)

## Module date editing + hidden-tests on create (2026-06-17) ✅

Two issues, both done. Frontend 841 tests pass, backend 1290 tests pass.

1. Module dates: show start/end on module cards; allow editing; replace free-text
   ISO inputs with calendar+time (datetime-local) pickers interpreted in the course
   run's timezone (user-confirmed). Store ISO 8601 with explicit offset so backend
   visibility gating stays unambiguous.
2. Hidden-tests "try against candidate solution" panel now appears on exercise
   *create*, not only edit.

Done:
- ✅ `frontend/src/lib/datetime.ts` + tests — convert datetime-local ↔ offset ISO in
  a given IANA timezone (two-pass DST-safe offset); `formatDateTime` display helper.
- ✅ CourseConfigView: dates rendered on each module card (`module-row__dates`);
  datetime-local inputs in add + edit module modals; edit modal pre-fills from stored
  ISO and PUTs converted starts_at/ends_at; add modal converts on submit; timezone
  note shown. 3 new tests.
- ✅ Backend `POST /exercises/debug/hidden-tests` (no saved exercise) taking
  hidden_tests + candidate_solution + language; shared `_run_hidden_tests_debug`
  helper with the saved-exercise variant. 5 new tests.
- ✅ ExerciseConfigView: panel shows whenever hidden_tests field is non-empty (create
  or edit); `runHiddenTestsDebug` calls the ad-hoc endpoint with current form values
  + selected language. Help text updated (no save-first needed). Existing 2 panel
  tests repointed to new URL; 1 new create-form test.

## Retry button on connection-issue failures (2026-06-17) ✅

Extended the existing daily-cap Retry button to cover transient Anthropic API
connection issues (the other case where a sent message shows in chat but gets no
reply, leaving the user unsure whether to resend).

- ✅ **Backend.** `on_chat_message` now catches `APIError` alongside
  `DailyCapExceededError`: it rolls back the just-persisted user message (the error
  is raised by the LLM call before any reply is persisted, so rollback is safe) and
  broadcasts a retryable `SystemMessage`. New `retryable: bool` field on
  `SystemMessage` (`ws/protocol.py`). This also changes mid-stream connection
  failures from "propagate to the ws/routes.py notice" to "finalize bubble + offer
  retry" — two `test_chat_service_streaming` tests updated to the new contract.
- ✅ **Frontend.** `SystemMessage.retryable` added to `protocol.ts`. All six chat
  views now show the Retry bar on a retryable notice: `MainView`, `PairCodingView`,
  `BrokenCodeView` already had the scaffolding (extended their `system` handler);
  `MentorView`, `MentorStandaloneView`, `InstructorAssistantView` got the full
  `lastSentRef`/`canRetry`/`handleRetry`/`onRetry` scaffolding plus a
  `dropPendingRetry()` reset on conversation switch.
- **Scope decision (user-confirmed):** connection issues only. `too_fast` retry stays
  intentionally excluded (self-resolving floor; an immediate retry just re-trips it).
  Generic catch-all errors stay non-retryable (indeterminate state — the failure can
  occur after a reply is persisted, so a blind resend could duplicate the turn).

**Tests:** backend `uv run pytest` → 1285 passed (+ new `test_connection_issue_retry.py`).
frontend `npm test` → 825 passed (+ 2 new MainView retry tests). `tsc --noEmit` clean.

## Exercise form, organization & manager controls (2026-06-17) ✅

Four feature groups from manual testing feedback. Plan:
`~/.claude/plans/i-have-been-testing-sprightly-wren.md`.

Completed:
- ✅ **Module date cascade.** `is_window_visible` now falls back to the exercise's
  module `starts_at`/`ends_at` when the exercise leaves a bound unset; per-exercise
  dates win, assignment dates untouched. `exercise_repository._module_date_map` +
  `_effective_window`. Helper text added to the module modal in `CourseConfigView`.
- ✅ **Manager cost attribution.** New `UserRepository.get_sole_manager_id()`.
  Objective extraction threads the triggering manager id; the manager-profile/insights
  pipeline now bills the manager (was the student). `/manager/stats/summary` excludes
  manager-role users from `by_user` and reports a `manager_activities` aggregate,
  surfaced in `ReportingView`.
- ✅ **Student banner.** `system_config` keys `student_banner_text` +
  `student_banner_updated_at`; `GET /banner` (any user) + `PUT /manager/banner`
  (manager, bumps version on change). `StudentBanner` on the home page dismisses
  client-side per version (`lib/banner.ts`); managed in `SystemConfigView`.
- ✅ **Student list grouping.** `/exercises/student-list` items carry
  `module_title`/`module_position`; `ExerciseListView` renders collapsible Active and
  Archived areas each containing collapsible module rows (`lib/exerciseGrouping.ts`),
  with a trailing "Custom Exercises" group. Collapse state persisted per kind.
- ✅ **Exercise form.** Title moved to the top; shared `ObjectivePicker` (module-grouped,
  collapsible, color-coded by coverage, excluded sub-section with un-exclude
  confirmation) used in single mode (pair/broken) and multi mode (TA, multiple
  expected answers per objective). Objectives sourced from `/courses/{slug}/coverage`.
- Investigation answers (no code): completion criteria are independent of hidden tests;
  personas see only hidden-test output, never the test code.

Verification: full backend `pytest` + frontend `npm test` (820) green; `tsc` clean.

## Redirect unauthenticated users to login on app load (2026-06-16) ✅

Root cause: `App.tsx` `getInitialRoute()` gated the route on token *presence* in
localStorage, never validity. A stale/expired JWT (2 h TTL) left the user on a home
page where every REST call 401s. WebSocket flows already handled 401 (`openWebSocket`),
but the initial route and plain HTTP pages did not.

Completed:
- ✅ **Startup token validation.** `App.tsx` blocks initial render (shows "Loading…")
  while `validateToken()` checks `/auth/me`; a 401 clears the token and routes to
  `login`. Popup flow unchanged (its WebSocket handles rejection).
- ✅ **`validateToken()` in `lib/auth.ts`** — false (clears token) on 401, true on
  ok, true on network error (don't force logout when backend is briefly unreachable).
- ✅ **`authedFetch()` in `lib/auth.ts`** — bearer-attaching `fetch` wrapper that
  centralizes 401 → clearToken + `navigate('login')`, mirroring `openWebSocket`.
  Adopted in `UserHomeView` (landing fetch); available for incremental adoption
  across the other ~16 REST call sites.
- TDD: new `App.test.tsx` (3) + `auth.test.ts` additions (validateToken, authedFetch).

**Tests:** `cd frontend && npm test` → 807 passed. `tsc --noEmit` clean. No new lint.
**Manual UI:** not run in this session.

## Share-with-mentor on broken code + per-persona session debrief (2026-06-16) ✅

Plan: `~/.claude/plans/buzzing-baking-pnueli.md`. Frontend-only; no backend change.

Completed:
- ✅ **Share with my mentor on broken-code cards.** Added the menu item + a `broken_code`
  branch in `shareWithMentor` ([ExerciseListView.tsx]); new read-only `peekConvId`
  helper ([lib/convId.ts]) attaches the related conv_id without creating one.
- ✅ **Session Debrief stays TA-only.** Confirmed pair/broken produce objective flags but
  no per-component coverage counts (those are TA `completion_signal` only); per user
  decision, debrief is NOT added to pair/broken.
- ✅ **Debrief modal extracted + reused.** New presentational `DebriefModal`
  ([components/DebriefModal.tsx]) + `lib/debrief.ts` (`loadDebrief`,
  `shareAndStartDiscussion`, shared types). ExerciseListView refactored onto them.
- ✅ **Per-persona debrief.** Each TA persona card ([PersonaSelectView.tsx]) now has a
  "Session Debrief" scoped to its own topic, with a topic-scoped "Discuss with my mentor".
- ✅ **Parent debrief modal is read-only.** Removed its bundled "Discuss with my mentor"
  button (the ambiguous all-flagged-children share); sharing now happens per-session.
- ✅ Tests updated/added across the three views + convId; full suite green (794), no
  net-new lint, tsc clean.

## Pipeline cost + triggering + summary/export/UI fixes (2026-06-15) 🔄

Plan: `~/.claude/plans/issues-questions-i-have-shimmering-dragon.md`. Ten issues.

Completed:
- ✅ **Issue 1 — pipeline only runs after a session is truly closed.** Removed the
  unconditional `maybe_run_pipeline` spawn on socket drop ([ws/routes.py]). The backstop
  sweep is now connection-aware: `ConnectionManager` tracks `_disconnected_at`
  (`is_connected` / `disconnected_since`); the sweep skips connected convs and convs
  disconnected less than the grace (`MIRA_SUMMARISATION_DISCONNECT_GRACE_SECONDS`, 30s),
  runs the rest (incl. no-record convs after a restart). Sweep interval default lowered
  300s→30s. Explicit EndSession/Archive/ChatCleared still fire immediately.
- ✅ **Issue 9 — pipeline vs daily cap.** `maybe_run_pipeline` now catches
  `DailyCapExceededError` distinctly: status `deferred_cap` (not `failed`), watermark
  unadvanced, info-level log; the sweep retries after the cap resets.
- ✅ **Issue 2 — extraction prompt trimmed.** Material `body` dropped from the extraction
  context (~17K tokens); code snapshot + hidden-test stdout/stderr/snapshot capped via
  `_truncate_blob` (~2000 chars, head+tail).
- ✅ **Issue 3 — duplicate anchors fixed.** `_prior_summary_lists` feeds prior
  anchors/freeform/open-threads (unioned across passes, read from audit
  `parsed_output_json`) into the extraction context; prompt gained a dedupe section.

- ✅ **Issue 6 — export learning profile + evidence.** `_write_learning_profile`
  ([export/builder.py]) adds `learning_profile/profile.md` (aggregated
  `student_objective_states` joined to objective/run labels) and
  `learning_profile/evidence_events.json` (raw `learning_evidence_events`) per user;
  applies to /export/me and /export/all.
- ✅ **Issue 10 — response-delay export.** `GET /manager/stats/response-delays.csv`
  emits one `conv_id,kind,gap_seconds` row per visible user reply (gap from the preceding
  AI turn), excluding tool-plumbing rows. Feeds the deferred 1-hour-TTL decision.
- ✅ **Issue 5 — LLM request/response trace logging.** New
  [llm/request_logger.py] writes one JSONL record (request + response) per call to a
  size-rotated file set, gated by `MIRA_LLM_TRACE_ENABLED` (+ dir/max_bytes/max_files);
  hooked in `AnthropicClient._record_usage`. No-op when off.

- ✅ **Issue 4 — mentor-standalone prefix shrunk.** Persona prompt 16.3KB→7.4KB: the
  per-type authoring specs moved to a new `get_exercise_authoring_guide` tool (served from
  [docs/prompts/mentor_exercise_authoring_guide.md]); the active-assignment pre/post-due
  policy moved into the `get_assignment_context` result (`_ASSIGNMENT_POLICY_GUIDANCE`),
  keeping a one-line never-leak-a-solution guardrail in the prompt; `create_exercise` field
  descriptions condensed (detail lives in the guide).
- ✅ **Issue 7 — office-hours cards no longer show the AI's opening question.** Removed the
  `{topic.question}` line in [PersonaSelectView.tsx]; name/badge/description stay.
- ✅ **Issue 8 — daily-limit retry.** Backend: a capped turn is rolled back
  (`delete_message`) so a retry doesn't duplicate it. Frontend: `ChatPanel` gained an
  optional `onRetry`; MainView/PairCoding/BrokenCode track the last-sent content, show a
  "Retry last message" bar on `daily_cap`, resend verbatim (no duplicate bubble), and clear
  it when a reply arrives. `too_fast` shows no retry.

All ten issues complete. Backend: `uv run pytest`. Frontend: 787 passed, `tsc -b` clean.

## Student-facing help system (2026-06-15) ✅

Added an in-app help system for students. Two access points, one shared content source.

- **Content registry** — [frontend/src/help/registry.ts](frontend/src/help/registry.ts) plus
  12 Markdown topics in `frontend/src/help/content/*.md`, imported via Vite `?raw`. Grouped into
  *Getting Started*, *Using Exercises*, *The Learning Tools*, and *Reference*. Covers: what MIRA
  is and how to approach it; how transcripts build the learning profile (and how to interact to
  improve it — articulate reasoning, demonstrate independently, popup help caps at *partial*);
  per-tool guides with role/side-effect clarifications (Run does not send to the partner; the
  Broken Code diagnosis gate; Report notifies the instructor); a persona/tool reference; settings
  & data; best practices; and an anticipatory FAQ.
- **Dedicated page** — [HelpView.tsx](frontend/src/views/HelpView.tsx) on a new `'help'` route
  (settings-style left nav grouped by topic group; renders Markdown via existing `renderMarkdown`).
  Reached from a new "Help & Guides" card on [UserHomeView](frontend/src/views/UserHomeView.tsx).
- **Per-interface modal** — [HelpButton.tsx](frontend/src/components/HelpButton.tsx) ("?" button)
  opens [HelpModal.tsx](frontend/src/components/HelpModal.tsx) showing that interface's topic, with
  an "Open full help" deep-link. Wired into MainView (ta-office-hours), PairCodingView (pair-coding),
  BrokenCodeView (broken-code), ExerciseListView + PersonaSelectView (exercise-library),
  MentorStandaloneView (mentor-chat), and SettingsView (settings-and-data).
- **Styles** — [styles/help.css](frontend/src/styles/help.css), imported in `index.css`.

**Tests:** registry guard (wired topic ids exist, bodies non-empty, group order), HelpModal,
HelpButton, HelpView (deep-link + nav switching), and a UserHomeView Help-card test.
`cd frontend && npm test` → 781 passed (51 files). `tsc -b` clean.
**Manual UI:** not run in this session.

## Mentor-standalone: three testing-feedback fixes (2026-06-15) ✅

Three issues found while testing the standalone mentor, fixed in the backend:

1. **Pipelines now run only on session end (Issue 1).** Removed the per-turn
   `maybe_run_pipeline` spawn in `ChatService.on_chat_message`
   ([chat_service.py](backend/src/mira/orchestration/chat_service.py)). The three pipelines
   (`learning_evidence_extraction`, `manager_analytics`, `manager_profile`) were re-firing every
   ~2 turns; they now run only on `end_session` / last-socket disconnect / `archive_session` /
   `chat_cleared` (all pre-existing triggers, watermark + in-flight lock unchanged). Safe for all
   kinds: the popup mentor reads the live transcript directly, not the pipeline's cross-session
   learning brief.

2. **Full-conversation prompt caching, incl. tool turns (Issue 2).** Tool turns used to be
   discarded after each turn and the lone top-level `cache_control` anchored on the volatile final
   turn, so every tool use rebuilt the whole prompt. Now: tool exchanges persist as hidden
   `content_json` rows (new column + migration; `on_tool_cycle` → `persist_tool_cycle`) and replay
   via `_history_entry`; `cache=True` places explicit breakpoints on the `system` prefix and the
   second-to-last message (`_system_with_cache` / `_messages_with_cache`). Tool-plumbing rows are
   excluded from `min_turns`, the mentor auto-title gate, and the auto-title transcript (the
   summary/transcript builders already filter `hidden`).

3. **Standalone mentor resolves the course slug (Issue 3).** The session has no course binding and
   the prompt never stated the `course_run_slug` the course tools require, so the mentor guessed
   and failed. Added `LearningStateService.student_course_run_slugs` (derived from evidence), an
   injected `<course_context>` block, a `default_course_run_slug` on
   `MentorStandaloneToolExecutor` (used when the model omits the slug), and prompt guidance to use
   the injected slug and never ask the student.

**Tests:** backend `uv run pytest` — 1233 passed. Added/updated coverage for the cache helpers +
`on_tool_cycle`, structured tool-turn persist/replay round-trip, the slug resolver + injection +
tool default, and the end-only pipeline trigger. Migration verified non-destructive against the
existing `backend/mira.sqlite`.

## Broken-code exercise: four testing-feedback fixes (2026-06-14) ✅

Four issues found while testing the new `broken_code` exercise type, fixed across both
stacks:

1. **Structured authoring (Issue 1).** [ExerciseConfigView.tsx](frontend/src/views/ExerciseConfigView.tsx)
   now shows three answer-key fields — Intended behavior / The bug / The fix — for
   broken-code instead of one free-text manager prompt, and hides the redundant
   Completion criteria field. The three fields compose into the single `manager_prompt`
   column via `composeBrokenCodePrompt` (stable `##` headers) and parse back on edit via
   `parseBrokenCodePrompt` (legacy free-text falls into the first field). `completion_criteria`
   is saved as null for broken-code. No backend/schema change.

2. **`[DIAGNOSIS]` no longer leaks into chat (Issue 2).** [BrokenCodeView.tsx](frontend/src/views/BrokenCodeView.tsx)
   strips the marker line for display (new `extractDiagnosisText`, mirroring
   `extractCodeChangeText`) on both the live submit echo and history replay, while the
   full marked message is still sent on the wire so the coach detects it.

3. **Editor unlock is now earned via a coach tool call (Issue 3).** New `unlock_editor`
   tool ([tools/pair.py](backend/src/mira/orchestration/tools/pair.py)) offered by
   [BrokenCodeHandler](backend/src/mira/orchestration/handlers/broken_code.py). The coach
   calls it only when the diagnosis is sound; the executor persists a hidden
   `[EDITOR UNLOCKED]` breadcrumb and broadcasts a new `EditorUnlocked` message.
   `HistorySnapshot.editor_unlocked` restores the state on reconnect. `on_run_code` rejects
   runs for locked broken-code sessions (server-side enforcement). The frontend keeps the
   editor/Run locked and the diagnosis form visible (for resubmission) until the
   `editor_unlocked` message arrives. The hidden marker is filtered out of the LLM history
   to avoid consecutive assistant turns.

4. **Tighter anti-leak prompt (Issue 4).** [broken_code_persona.md](docs/prompts/broken_code_persona.md):
   folded in the user's line and added — no confirm/deny of bug location, separate OK
   factual corrections from NOT-OK construct reveals, never pre-state what an experiment
   reveals, and a hint-ladder (smallest nudge first). Tied the fix-phase wording to
   `unlock_editor`. (Prompt change needs a backend restart to take effect.)

**Tests:** backend `uv run pytest` — broken-code + run-code-gate green (added unlock/marker/
snapshot/gate tests; updated tool-list + run-gate expectations). Frontend `npm test` →
759 passed; `tsc --noEmit` clean. Added BrokenCodeView tests (locked-until-unlock, marker
stripping, snapshot restore) and ExerciseConfigView compose/parse round-trip tests.
**Manual UI:** not run this session (recommended: create a broken-code exercise, submit a
wrong then sound diagnosis, confirm lock/unlock + clean chat).

## Untouched learning objectives: manager publish gate + mentor coverage tool (2026-06-14) ✅

Closed the gap where "untouched" learning objectives (no exercise targets them, or no
student evidence) had zero functional impact and the standalone mentor could not even
discover which objectives existed. Two coordinated parts:

**Manager hard gate (course-creation side).** Added `course_objectives.practice_excluded`
and `course_runs.published`/`published_at` (schema only — pre-release, no migration).
`CourseRepository.objective_coverage(run_id, exercise_repo=…)` classifies each approved
objective as covered (≥1 live manager exercise targets its slug), excluded, or
needs-attention. New `POST /courses/{slug}/publish` returns 409 listing offenders until
every approved objective is covered or excluded; `GET /courses/{slug}/coverage` (and a
`coverage` block folded into the existing `GET /courses/{slug}` detail) feeds a new
**Publish readiness panel** in `CourseConfigView` — status chips per objective, inline
"Exclude from practice", and a Publish button disabled until ready. Objectives the manager
excludes are preserved (not deleted), so curriculum records that don't suit the practice
app survive.

**Mentor coverage tool (runtime side).** New `get_objectives_overview(course_run_slug)`
tool returns, per approved **non-excluded** objective whose **module has started**
(time-gated so future material is never recommended): the student's state
(`misconception|struggling|partial|mastered|untouched`), the manager exercises targeting
it, and whether the student completed each. Ordered active-gaps-first, mastered-last.
`mentor_standalone_persona.md` gained a "Choosing what to practice next" decision tree:
prioritise misconception/partial over untouched; point students at an existing un-done
exercise before authoring a custom one; when all targeting exercises are done and the
objective is still weak, review first then prefer a *fresh varied* exercise (incl.
inject-a-bug on the student's own code) for active gaps, or a light repeat near mastery.

Tests: backend `objective_coverage`, publish-gate 409/success, practice_excluded PUT, and
`get_objectives_overview` (untouched state, future-module omission, exclusion, completion,
ordering); frontend readiness-panel render + exclude-clears-blocker. Full suites green
(backend 1207+ passed; frontend 750 passed; tsc + ruff clean).

## Post-implementation review + A2 refactor-quality cleanup (2026-06-14) ✅

Reviewed the implemented post-review work (sessions 1–7 + the `later_*` tasks; A4
folded into A1, broken-code pilot is human-run). Assessment: **the A2 ChatService
decomposition was performed well** — `chat_service.py` dropped 3159→1131 lines and
is no longer the largest module (it now sits 6th, behind pre-existing out-of-scope
files: `analytics_service.py`, `course/routes.py`, `exercise/routes.py`,
`summarizer.py`, `course_repository.py`). Handlers, tool executors, streaming, and
prompt-context are cleanly decoupled — nothing outside `orchestration/` reaches
into ChatService internals. Spot-checked the destructive newer features for
correctness: the retention purge and user-deletion cascade both commit as a single
transaction (connection uses the default deferred `isolation_level`, not
autocommit, so the "one transaction" guarantees hold), and the Docker
`before_script` run.sh assembly / setup-failure marker handling is sound.

Fixed the three refactor-quality issues found (all behavior-preserving; no prompt
text, tool schemas, broadcast ordering, or persistence changed):

- **Handler boilerplate (6× duplication).** The per-handler tail —
  `MaxTokensExceededError` → "response too long" SystemMessage, and the
  append+`stream.end`+ServerChatMessage-fallback finalize — was copy-pasted across
  all six persona handlers, including six copies of the user-facing "too long"
  string. Extracted `notify_too_long` and `finalize_reply` into
  `orchestration/handlers/base.py` (single source for the notice text). Applied to
  student/broken_code/manager/mentor-popup/mentor-standalone; pair keeps its custom
  navigator-retry flow but reuses `notify_too_long`.
- **Mentor duplication.** The student-name prompt block was duplicated verbatim in
  `MentorStandaloneHandler` and `ChatService._send_auto_mentor_greeting` → extracted
  `mentor_student_name_block()` into `orchestration/tools/mentor.py` (imported by
  both). The learning-brief + active-assignment per-turn context building was
  duplicated across both mentor handlers → extracted
  `build_mentor_context_parts(svc, user_id, *, brief_error_label)` in
  `handlers/mentor.py` (the popup passes the parent owner's id, standalone the
  caller's; log labels preserved).
- **`MentorStandaloneToolExecutor.execute` god-method (the one genuine remaining
  smell).** Was a 340-line, 13-way `if/elif`. Split into a small dispatch table +
  one focused method per tool; `execute` is now ~20 lines. The genuinely complex
  branch (`_create_exercise`, validation + integrity check + persistence) now
  stands alone (~120 lines). The eight near-identical course/learning JSON lookups
  share a `_json_or_error(label, make_coro)` thunk helper — the thunk keeps every
  argument coercion (`int()`/`str()`/`datetime.now`) inside the original try, so
  error handling is byte-for-byte identical to before.

- **Tests.** Backend 1178 passed / 23 skipped (the 23 are Docker-gated behavior
  tests — Docker was unavailable for this run; they are unrelated to these
  pure-Python orchestration changes and pass when Docker is up). Frontend 749
  passed (no frontend changes). `ruff` clean on `orchestration/`. No new tests
  added: these are silent structural refactors whose behavior is already pinned by
  the existing handler integration tests (`test_chat_service_*`,
  `test_manager_assistant_chat_service`, `test_broken_code_exercise`) and
  `test_mentor_standalone_tool_executor` (51 passed against the executor seam).

## Mentor-created broken_code exercises + inject-a-bug (2026-06-14) ✅

Per `.scratch/post_review_plan/later_mentor_broken_code.md`. The standalone mentor can now
author `broken_code` exercises via its existing `create_exercise` tool, including the
inject-a-bug variant (plant one bug into the student's own prior pair-coding code). Two
decisions confirmed up front (AskUserQuestion): **add** the creation-time integrity check
(reject if hidden tests pass on the buggy starter); **keep** screening at `manager_prompt`
only (starter_code/hidden_tests are mentor-authored but execute only in the sandbox /
already-trusted answer-key surface).

- **Schema + validation** (`orchestration/tools/mentor.py`) — `broken_code` added to the
  `create_exercise` `kind` enum; `starter_code`/`hidden_tests`/`manager_prompt` field
  descriptions spell out the broken-code contract (exactly one realistic bug, tests fail on
  buggy code + pass once fixed, manager_prompt = private answer key in diagnosis-form terms).
  Executor requires all three non-empty for `broken_code` (mirrors the manager-route checks
  in `exercise/routes.py`, plus manager_prompt which the mentor path treats as the answer
  key). The W4 fail-closed `manager_prompt` screener stays unchanged on this path.
- **Creation-time integrity check** — `MentorStandaloneToolExecutor._broken_code_integrity_error`
  runs the hidden tests against the buggy starter once in the sandbox (via the injected
  `CodeRunner`, threaded from `svc._runner` in `handlers/mentor.py`) using the same
  sentinel-based pass detection as the student `run_hidden_tests` tool. A `passed` verdict
  rejects the exercise (bug undetectable); timeout/setup/runner errors are inconclusive and
  do **not** block; the check is skipped when no runner is wired (non-Docker unit tests).
- **Inject-a-bug + broken_code guidance** — `docs/prompts/mentor_standalone_persona.md` gains
  a `broken_code` section (required fields, single-bug rule, creation-time rejection note) and
  an "inject-a-bug" subsection: fetch prior code with `get_exercise_code`, plant exactly one
  realistic bug (not a syntax error, not a pre-existing flaw), answer key describes the
  *injected* bug. Prompt-file change needs a backend restart (PromptLoader cache).
- **Frontend** — no change needed: the active-list endpoint already returns user-scoped
  (`target_user_id`) broken_code exercises, `StudentExerciseResponse` carries `starter_code`,
  and `ExerciseListView`/`BrokenCodeView` route and gate on the exercise/conv state with no
  manager-authored assumption. Verified by reading the routing + diagnosis gate.
- **Tests** — `test_mentor_standalone_tool_executor.py`: schema enum, broken_code happy path
  (tests fail → created), integrity reject (tests pass → "not detectable", nothing created),
  required-field validation precedes the run, runner-absent skip, **plus a Docker-gated
  end-to-end integrity test** (real sandbox: buggy adder accepted, correct adder rejected) —
  **ran here against real Docker**. `test_mentor_persona_prompt.py`: broken_code + inject-a-bug
  prompt content. Backend 1201 passed; frontend broken_code/list suites green. This unblocks
  the pilot (`later_broken_code_pilot.md`) — mentor-side authoring is now ready.

## Before-script (sandbox setup) for coding exercises (2026-06-14) ✅

Per `.scratch/post_review_plan/later_before_script.md`. Optional per-exercise
`before_script` for the coding kinds (`pair_coding`, `broken_code`) that runs with
`sh` inside the sandbox **before the student's script on every run** (and before hidden
tests), to create files/seed input data. Never shown to students. Decisions confirmed
up front (AskUserQuestion): generic failure message only (setup stderr logged
server-side), mentor `create_exercise` accepts it for parity, setup stdout discarded on
success.

- **Schema/storage** — `exercises.before_script TEXT` in `schema.sql` plus a
  `PRAGMA table_info(exercises)` + `ALTER TABLE … ADD COLUMN` upgrade in
  `run_migrations`. `Exercise` dataclass field, `_SELECT_COLS` (appended at the end so
  existing row indices are unshifted; `row[29]`), `create`/`create_user_exercise`/
  `update` allowlist all thread it (mirrors `starter_code`).
- **Runner** (`execution/docker_runner.py`) — `run()`/`_run_in_container()` take
  `before_script: str | None`. When present, a second tar member `/sandbox/before.sh`
  is injected and `run.sh` runs it first with `sh`: its stdout is discarded
  (`>/dev/null`), stderr captured to a temp file; on nonzero exit it `cat`s that
  stderr, emits `SETUP_FAILED_MARKER`, and exits without running the student script.
  Marker + `is_setup_failure`/`strip_setup_marker` helpers live in `execution/types.py`
  (runner-agnostic; re-exported from `docker_runner`).
- **Call sites** — `ChatService._handle_code_emission` pulls `before_script` from the
  session exercise, passes it (conditionally, to avoid breaking fake runners), and on
  setup failure logs the stderr and broadcasts a generic "setup failed — report to your
  instructor" SystemMessage with no terminal output. `HiddenTestExecutor`/`PairToolExecutor`
  thread it too; setup failure maps to a new `setup_error` hidden-test status.
- **HTTP/tool/packaging** — Create/Update requests + `ExerciseResponse` carry it (32 000
  max); **excluded from `StudentExerciseResponse`**. Mentor `create_exercise` tool gains
  the schema property + field limit + executor wiring. Course package export/import
  round-trips it as `exercises/<slug>.before.sh`.
- **Frontend** — `ExerciseConfigView` "Sandbox setup script" textarea on the shared
  pair-coding/broken-code form; loaded/saved as `before_script`.
- **Tests** — Unit `run.sh` assembly + marker parsing in `test_docker_runner_unit.py`
  (non-Docker-gated); repo round-trip, route round-trip + student-exclusion, hidden-test
  threading/`setup_error`, chat-service generic-failure/discard, mentor tool, course
  package round-trip; frontend save test. Backend 1188 passed, frontend 749 passed.
  Docker-gated behavior tests (seeded file visible to the student script, stdout
  discarded on success, setup-failure marks/skips/surfaces-stderr, sh for bash,
  container cleanup) added in `test_docker_runner.py` — **ran here against real Docker**
  (16 passed; Docker + `mira-runner:1` are available in this environment).

## Issue 14 — ticket-based WebSocket auth (2026-06-14) ✅

Per `.scratch/post_review_plan/later_ws_ticket_auth.md` (wrapping
`.scratch/security_prompts/done/issue_14.md`). The JWT no longer travels in the
`/ws?token=` URL (it leaked into uvicorn/proxy access logs and browser history).
Replaced with a short-lived single-use ticket. W5's first bullet marked `- DONE`
in `.scratch/Fable_review.md`; issue doc moved to `security_prompts/done/`.

- **Ticket store** — `auth/ws_tickets.py`: process-local `dict` mapping ticket →
  `(User, monotonic-expiry)`. `issue_ticket` (32-byte hex), `consume_ticket`
  (single-use `pop`, returns `None` if unknown/expired), `prune_expired`. TTL 30 s.
- **Endpoint** — `POST /auth/ws-ticket` (`require_auth`) returns `{"ticket": ...}`.
  JWT appears only in the Authorization header.
- **WS route swap** — `ws/routes.py` now takes `ticket` (not `token`) and calls the
  synchronous `consume_ticket` instead of `await decode_access_token`; the import of
  `decode_access_token` is gone. Origin allowlist check and per-frame error isolation
  preserved untouched. `consume_ticket` returns the full `User`, so the existing
  `UserRef.from_user(user)` threading (A1) is unchanged.
- **Prune loop** — `server.py` lifespan spawns `_prune_ws_tickets_loop` (60 s) via
  `mira.tasks.spawn` (B5 fix — strong ref), cancelled on shutdown alongside the sweep.
- **Frontend** — `useWebSocket.ts` gains exported `openWebSocket(url)` which fetches a
  fresh ticket then opens `…?ticket=`. The connect path is now async; **every** reconnect
  fetches a new ticket. A 401 from the ticket endpoint clears local auth, routes to
  `login`, and stops the reconnect loop (other fetch failures still retry on the 3 s
  cadence).
- **Decisions / caveats** — Process-local store + the ≤30 s `token_version` revocation
  window are accepted-and-documented in `.scratch/open_questions.md` (default per the
  ticket; not re-validating `token_version` at consume time).
- **Tests** — backend `test_ws_tickets.py` (store single-use/expiry/prune with mocked
  `time.monotonic`, endpoint auth, WS upgrade accept/reject/expired). Updated WS fixtures
  in `test_ws_origin.py`, `test_ws_error_handling.py`, `test_ws_rate_limit.py` (patch
  `consume_ticket`, pass `ticket=`) and the `?token=`→`?ticket=` integration flows in
  `test_auth.py` and `test_exercise_session_lifecycle.py`. Frontend `useWebSocket.test.ts`
  adds `openWebSocket` (fetch-before-connect, 401→login) and reconnect-fetches-fresh-ticket
  coverage. Backend 1152 passed / 17 skipped; frontend 748 passed.

## P4 evidence-calibration tooling, session 7 (2026-06-13) ✅

Per `.scratch/post_review_plan/session_7_prompt.md`. **Deliverables 1–3 landed;
P4 marked DONE in `.scratch/Fable_review.md`.** Decisions via AskUserQuestion
(all recommended options): manager endpoints returning files (no new UI — the
consumer is the instructor hand-labelling offline); default sample N=20
stratified by kind; deliverable 4 (inter-run consistency probe) stubbed as a
follow-up. The session produced *measurement tooling* only — no change to
`derive_objective`'s rules (still ignores `confidence`); that decision waits on
this session's labelled data.

- **Pure agreement math** — `learning/calibration_report.py` (no I/O):
  `CalibrationRecord`, `percent_agreement`, `cohens_kappa` (returns 1.0 on the
  single-category `pe==1` degenerate case), `confusion_matrix`,
  `agreement_by_confidence` (the review's headline question: is `confidence=low`
  trustworthy?), `agreement_breakdown(key_fn)`, `strongest_disagreements`
  (high-confidence first), `render_markdown_report`. `STATUS_LABELS` = the six
  objective statuses + calibration-only `no_evidence` (extractor stayed silent,
  distinct from an explicit `not_observed` event). 12 unit tests with
  hand-computed kappa fixture (`test_calibration_report.py`).
- **Label table + repo** — `calibration_labels` (schema.sql) keyed
  `UNIQUE(conv_id, objective_slug, labeller)`. **Deliberately not keyed by
  users.id and not FK'd to sessions**: a label is an offline analysis artifact
  with its own lifecycle, so it stays out of the W8 deletion cascade and
  retention purge (verified — those suites still green). `objective_slug` is the
  unique key (always present) since `objective_id` is nullable.
  `storage/calibration_repository.py::CalibrationLabelRepository` (upsert / get /
  list_for_labeller / list_labellers). 5 tests.
- **Service** — `learning/calibration_service.py::CalibrationService`:
  - `build_sample_zip(n)` — samples completed convs (≥1 *succeeded*
    `learning_evidence_extraction` audit log), stratified round-robin across
    session kinds, deterministic (ordered by conv_id) so re-exports diff cleanly.
    Per conv emits `transcript.md` (pulled from the audit `input_json.transcript`
    — exactly what the extractor saw) + `context.md` (exercise + objective defs
    with success criteria). Top-level `labels.csv` (blind — `human_status` left
    empty), `answers.json` (extractor verdicts withheld from the sheet), and a
    `README.md`. A calibration unit = (conv × objective): the union of objectives
    the extractor emitted events for and the exercise's *targeted* objectives it
    stayed silent on (→ `no_evidence`); multiple events per objective reduce to
    the most recent (max id).
  - `import_labels_csv(csv_text, labeller)` — `csv.DictReader`, validates
    `human_status` ∈ label set, skips blanks, upserts; returns
    `{imported, skipped, errors}`.
  - `build_report_markdown(labeller)` — joins stored labels against the **live**
    evidence events (immutable source of truth) recomputing each extractor
    verdict, then renders the report.
  - 6 integration tests (`test_calibration_service.py`) incl. silent-objective
    and multi-event-reduction paths.
- **Routes** — `manager/calibration_routes.py` (all `require_role("manager")`):
  `GET /manager/analytics/calibration/sample?n=` → ZIP;
  `POST …/labels?labeller=` (raw CSV body, `utf-8-sig` for Excel BOM) → import
  counts; `GET …/report?labeller=` → `text/markdown` download. Wired in
  `server.py` (`calibration_repo`, `calibration_service`, router mount). 4 HTTP
  tests incl. 403-for-non-manager on sample + report.

**Out of scope (follow-ups):** (1) **deliverable 4** — inter-run consistency
probe (re-run the extractor K times on an already-summarized conv via a
no-persist dry-run path through the summarizer, `cache=False`, manager-triggered
with explicit K, real token cost) — stubbed this session. (2) Weight/ignore
`confidence` in `LearningStateService.derive_objective` (or require two
concurring events) — needs the labelled data this tooling now produces.
(3) Surface derivation rationale to managers in the UI.

## W8 deletion cascade + retention + transparency, session 6 (2026-06-13) ✅

Per `.scratch/post_review_plan/session_6_prompt.md` (depends on A1, which landed).
**Both suites green: backend 1133 passed; frontend 745 passed + clean tsc.** W8
marked DONE in `.scratch/Fable_review.md`. Decisions via AskUserQuestion: hard
delete (not anonymize); delete `pipeline_audit_logs` + `llm_usage` with the user;
keep derived per-objective state on retention purge; piggyback purge on the
existing backstop sweep.

- **Part 1 — deletion cascade.** `UserRepository.delete_user` (`auth/repository.py`)
  rewritten from a one-line `DELETE FROM users` into a full single-transaction
  cascade: collects the user's `sessions.conv_id`s, deletes child rows that FK to
  `sessions(conv_id)` (`messages`, `session_summaries`,
  `manager_session_insights`, `manager_concern_flags`), deletes
  `manager_concern_events` via `manager_concerns.id` then the concerns,
  direct-FK tables (`manager_student_profiles`, `hidden_test_runs`,
  `student_objective_states`, `learning_evidence_events`, `pipeline_audit_logs`,
  `llm_usage`, `user_exercise_state`, `issue_reports`, `user_shared_exercises`),
  user-scoped `exercises` (created_by/target), then sessions, then the user row.
  Nulls `objective_extraction_candidates.audit_log_id` first (no ON DELETE
  clause). New `list_conv_ids_for_user` helper. Route (`auth/user_routes.py`)
  now closes live WS connections (`ConnectionManager.close_conv`, new) and clears
  `ChatService.clear_session_state` per conv before returning 204.
  - Tests: `test_user_deletion_cascade.py` — introspects `sqlite_master` for every
    `user_id`-bearing table, seeds a row in each, deletes, asserts zero remain +
    `PRAGMA foreign_key_check` clean (so a future table missing the cascade
    fails); plus messages-via-sessions, concern-events-via-concerns, and
    user-scoped-exercise cases. `test_connection_manager.py` — `close_conv`
    closes+unregisters all, no-op on unknown, unregisters even if `close` raises.
- **Part 2 — retention policy.** `retention_days` added to `CONFIG_DEFAULTS`
  (`storage/config_repository.py`), default `""` = disabled (no silent deletion).
  New `storage/retention.py::purge_expired_conversation_data(conn, retention_days)`:
  no-op when unset/<=0; else deletes sessions older than the window + their
  conversation-level data (messages, session summaries, per-session manager
  analytics, hidden-test runs, conversation-tied audit logs), nulls
  `issue_reports.conv_id` and dangling child `parent_conv_id`, **keeps** the
  derived per-objective rollup (`learning_evidence_events`,
  `student_objective_states`, `manager_student_profiles`) and `llm_usage`. Wired
  into the backstop sweep: `sweep.py::run_retention_purge` reads the config key;
  `run_periodic_sweep` takes an optional `config_repo` and purges each pass
  (errors swallowed so a purge failure can't kill the loop); `server.py` passes
  `config_repo`. `docs/data-retention.md` documents what's stored, retention, and
  what deletion removes. Tests: `test_retention_purge.py` (6) + 2 in
  `test_backstop_sweep.py`.
- **Part 3 — transparency.** `DataTransparencySection` in `SettingsView.tsx`
  (Data tab, above Export): static component naming what's stored (transcripts,
  code, learning-evidence judgments, **concern flags: stress / self-doubt /
  working below level / repetition / other**, hidden-test runs, token usage), who
  sees it (instructors+managers, the student), and choices (download via
  `/export/me`, request deletion, retention "until deleted" while §2 unset).
  `.transparency-*` CSS in `settings.css`. Tests: 5 in `SettingsView.test.tsx`.

**Open (out of scope, noted for the user):** (1) username-in-logs hygiene pass;
(2) **whether the affect-adjacent concern categories (`stress`, `self_doubt`,
`below_level`) should exist at all** — the review flagged these as the most
sensitive and least verifiable part of the pipeline; this session disclosed them
honestly to students rather than removing them. **Decision deferred to the user.**

## A2 ChatService decomposition, session 5 (2026-06-13) ✅

Per `.scratch/post_review_plan/session_5_prompt.md`. **Pure refactor — both
suites green after each stage (backend 1118 passed; +2 new executor tests over
the 1116 baseline). A2 marked DONE in `.scratch/Fable_review.md`.** Three staged
commits (`be5b422` stage 1 → `acc00e6` stage 2 → `813feb3` stage 3). A3 fold-in
deliberately deferred (decision via AskUserQuestion: A3 is a behavior change;
keep A2 a pure refactor). `chat_service.py`: **3159 → 1117 lines.**

No prompt text, tool-schema content, broadcast ordering, or persistence behavior
changed. The persona quirks survive verbatim: navigator max-tokens truncation
retry (stream/extractor reset), broken-code hidden-test gating, the mentor
`<session_context>` final-user-turn block (L3 cache fix), greeting idempotency.

**Move-map (old location in `orchestration/chat_service.py` → new home):**
- Tool-schema dict constants (`CREATE_EXERCISE_TOOL`, manager/mentor/pair) →
  `orchestration/tools/{mentor,manager,pair}.py` (grouped lists:
  `MENTOR_POPUP_TOOLS`, `MENTOR_STANDALONE_TOOLS`, `MANAGER_ASSISTANT_TOOLS`,
  `RUN_HIDDEN_TESTS_TOOL`). `GET_MATERIAL_SECTION_TOOL` etc. import from
  `orchestration.tools.mentor`, not `chat_service`.
- Closure executors → executor classes: `_popup_tool_executor` →
  `tools/mentor.py::MentorPopupToolExecutor`; `_exercise_tool_executor` →
  `tools/mentor.py::MentorStandaloneToolExecutor`; `_manager_tool_executor` +
  `_execute_manager_course_tool` + `_manager_tool_course_run` +
  `_lookup_manager_students` → `tools/manager.py::ManagerToolExecutor`;
  `_execute_pair_tool` → `tools/pair.py::PairToolExecutor` (+ module fn
  `has_hidden_test_tool`). `_objective_references_to_storage` →
  `tools/mentor.py::objective_references_to_storage`.
- Five `_dispatch_llm` persona branches → `orchestration/handlers/` (one
  `PersonaHandler` per kind: `student.py`, `pair.py`, `broken_code.py`,
  `mentor.py` [`MentorPopupHandler` + `MentorStandaloneHandler`], `manager.py`).
  `build_persona_handlers()` registers kind→handler on `PersonaRegistry`;
  `PersonaRegistry.resolve_handler(conv_id)` resolves it. `_dispatch_llm` is now
  a 6-line delegate; `on_chat_message`/auto-greeting helpers unchanged.
- `_ReplyStream`/`_JsonReplyStream` → `orchestration/streaming.py` as
  `ReplyStream`/`JsonReplyStream` (decoupled from ChatService — take a
  `broadcast` callable, not the service).
- `_manager_prompt_block`/`_with_session_context`/`_criteria_block` →
  `orchestration/prompt_context.py` (public names without the underscore).
- 8 `_format_manager_*` statics → `manager/analytics_formatters.py`
  (`format_cohort_overview`, `format_student_search`, … ), beside
  `ManagerAnalyticsService`; imported by `ManagerToolExecutor`.

**Still on ChatService** (used by both dispatch handlers and the auto-greetings,
so reached via `ctx.svc`): `_call_pair_llm`, `_pair_tool_call`,
`_has_hidden_test_tool`, `_render_broken_code_system`,
`_build_popup_exercise_context`, `_render_student_transcript`,
`_active_assignment_for_student`, `_load_personality_block`,
`_handle_student_reply`, `_handle_pair_reply`, `_handle_code_emission`, the
`_send_auto_*` greetings, `_generate_auto_title`, `maybe_run_pipeline`, the
session-state dicts, and `_xml_escape`/`_format_transcript`/`_display_content`.

**Decision (Stage 1 location):** executors went to a new `orchestration/tools/`
package rather than extending `learning/` — `learning/mentor_tools.py` holds
backend-gated *helper functions* (pure data lookups), whereas these executors are
orchestration concerns (broadcast, screen content, touch many repos) spanning
mentor/manager/pair domains; co-locating them under orchestration keeps
`learning/` from becoming a catch-all. New unit test
`test_mentor_standalone_tool_executor.py` pins the W4 create_exercise fail-closed
screening at the new executor seam.

**Mechanical test updates:** tool-constant import paths
(`test_chat_service_mentor.py`, `test_mentor_exercise_tools.py` → import from
`orchestration.tools.mentor`); the 5 `service._execute_manager_course_tool(...)`
calls in `test_manager_assistant_chat_service.py` → `ManagerToolExecutor(...)`;
`test_new_tools_not_offered_to_student_or_pair_coder` rewritten to assert handler
`tool_schemas()` instead of inspecting `_dispatch_llm` source-string structure.

## A1 identity unification on users.id (+ A4 fold-in), session 4 (2026-06-13) ✅

Per `.scratch/post_review_plan/session_4_prompt.md`. **Done — both suites green
(backend 1116 passed, frontend 740 passed; A1 and A4 marked DONE in
`.scratch/Fable_review.md`).** Committed across 21 staged commits (`61708db` →
the issue-report fix).

Decisions via AskUserQuestion: (1) keep usernames in HTTP URLs/payloads, resolve
username→id at the boundary, ids everywhere internally (frontend unchanged);
(2) migration auto-runs in `run_migrations`; (3) orphan rows skip+warn (dropped
where NOT NULL, nulled where nullable by the FK-enforcing rebuild).

- **Schema + migration (stage 1).** All 15 username-keyed columns →
  `INTEGER REFERENCES users(id)` in `schema.sql`. `migrate_user_ids_to_int` in
  `sqlite.py`: gated on a declared-TEXT `sessions.user_id`; foreign_keys OFF +
  legacy_alter_table ON; rename each affected table aside (drop named indexes),
  recreate from schema.sql (sole DDL source), copy rows resolving username/
  numeric-id-as-text → users.id, drop NOT NULL orphans / null nullable orphans,
  clean dangling `manager_concern_events`, `PRAGMA foreign_key_check`, commit. TDD
  test `tests/test_user_id_migration.py`.
- **UserRef threading + boundary (stage 2).** Frozen `UserRef(id, username, role)`
  built in `ws/routes.py`, threaded handler→ChatService (one `_session_user` dict
  + `_session_uid`) → summarizer/profile_service; the `(user_id:str,
  numeric_user_id:int)` pair is gone. Pipeline boundary carries one numeric
  `user_id`. HTTP routes resolve username→id at the edge and key storage by id
  while keeping usernames in payloads; `resolve_student_key`→id; analytics keyed
  internally by users.id (alias bridge removed) and emits usernames in every
  payload; stats/export query by id and display the username; the
  `derive_student_state` CLI resolves a username-or-id `--user-id`.
- **A4 fold-in.** Raw `self._repo._conn` / `_user_repo._conn` / `_profile_repo._conn`
  queries extracted into named repo methods (`count_visible_messages_for_user_
  exercise`, `list_users`, `get_session_kind_and_exercise`, `get_parent_exercise_id`,
  `get_session_code_snapshot`, `list_popup_evidence_for_parent`).
- **Bugs fixed along the way:** mentor_standalone dispatch no longer clobbers the
  caller's threaded user_id with the on_join session id; the issue-report repo
  JOIN now matches `users.id` (was `u.username = ir.user_id`, which left username
  null after A1); `prompt_loader.render` coerces ctx values to str so a numeric
  user_id substitutes cleanly; `lookup_student`/`get_student_overview` agree via
  `resolve_student_key`→id.
- **Test migration (stages 3a–3t).** `seed_users` + `app_uid` conftest helpers;
  every user-keyed fixture migrated to numeric ids (repo seeds, lifecycle calls
  carry `UserRef`, route seeds resolve username→id, payload assertions expect
  usernames). Frontend suite re-run: 740 passed (an initial run flagged one flaky
  test that passed on re-run) — confirms decision 1 needed no frontend changes.

Deviations recorded for session 5 (A2): the summarizer/pipeline boundary carries a
numeric `user_id` rather than a full UserRef — the backstop sweep only has the id
from `sessions` and `session_id` is an opaque label, so threading the full ref
there would add a needless lookup. Analytics payloads emit the username in
`user_id` (decision 1); `_evidence_link` deep-link params still carry the numeric
id (frontend uses conv_id + the `username` field for display).

## Post-review roadmap: prompts for sessions 4–7 + later tasks (2026-06-12) ✅

Planning only — no code changed. Wrote the remaining session prompts in
`.scratch/post_review_plan/` (gitignored), grounded in the post-session-3 codebase:

- `session_4_prompt.md` — A1 identity unification on `users.id` (UserRef threading,
  migration via the existing `run_migrations` rebuild pattern; A4 raw-`_conn` fold-in).
- `session_5_prompt.md` — A2 ChatService decomposition (tool modules → PersonaHandler
  per kind → manager formatters out; staged pure refactor; optional A3 fold-in).
- `session_6_prompt.md` — W8 deletion cascade/retention/transparency (depends on A1;
  enumerates the user-keyed tables from schema.sql; names the concern categories the
  transparency page must disclose).
- `session_7_prompt.md` — P4 calibration tooling (blind label sheets from
  pipeline_audit_logs, agreement/kappa report by confidence level; confirmed
  `derive_objective` ignores `confidence` today; state-rule changes out of scope).
- `later_mentor_broken_code.md`, `later_broken_code_pilot.md`,
  `later_ws_ticket_auth.md` (wraps `.scratch/security_prompts/issue_14.md` with
  post-L4/B5 deltas), `later_before_script.md`.

`plan.md` table updated: sessions 1–3 marked done, rows 4–7 + later list now point at
the prompt files.

📋 Next: run session 4 (A1). Sessions 5 and 6 depend on it.

## Streaming LLM responses, session 3 (2026-06-12) ✅

Token-by-token streaming of assistant replies per
`.scratch/post_review_plan/session_3_prompt.md` — both Stage 1 (plain-text
personas) and Stage 2 (JSON personas) landed. Backend 1,114 passed / frontend
740 passed + clean `tsc`. Six commits: protocol, LLM client, chat service,
frontend Stage 1, Stage 2 backend+MainView. Decision via AskUserQuestion: no
"working…" status while a tool runs — the existing typing indicator covers the
wait (it shows while the user's message is last, and clears naturally when the
first chunk lands).

- **Protocol** (`ws/protocol.py` + `lib/protocol.ts`): `ChatChunk
  {conv_id, sender, delta, reset}` and `ChatDone {conv_id, ts}`. Contract
  (documented in both files): a streamed reply broadcasts `chat_chunk`* then
  `chat_done` and **skips** the final `chat_message`; `ServerChatMessage`
  remains the persisted/reconnect/greeting form. `reset=True` = discard the
  accumulated bubble (tool-iteration preamble or truncation retry).
- **AnthropicClient**: `complete()`/`complete_with_tools()` take an optional
  async `on_delta` callback → `client.messages.stream()` +
  `get_final_message()`; usage recording, daily-cap checks,
  `MaxTokensExceededError` (raised after stream end from the final
  stop_reason) and APIError logging preserved. Tool loops forward deltas
  optimistically and fire `on_stream_reset` when a `tool_use` block reveals
  the iteration was internal — only the final no-tool iteration's text
  survives. No callback → unchanged `messages.create()` path.
- **Chat service**: `_ReplyStream` bridges callbacks to broadcasts for all
  six persona branches (pair driver/navigator, broken_code, mentor popup,
  mentor_standalone, manager_assistant, student). On completion the reply is
  persisted exactly as before and `chat_done` carries the persisted ts; on
  mid-stream failure the bubble is finalized (`chat_done`) before the
  ws/routes.py error notice, and partial text is never persisted. Greetings
  stay non-streaming. Fake LLMs that ignore `on_delta` keep legacy behaviour
  (existing tests unchanged).
- **Stage 2 (JSON personas)**: `llm/json_stream.py` `ResponseMessageExtractor`
  incrementally decodes the leading `response_message` string from the
  accumulating structured-output JSON (deltas split anywhere, full escape +
  surrogate-pair handling); schemas already had `response_message` first —
  guard tests pin that ordering. `_JsonReplyStream` adapts it onto
  `_ReplyStream`; the `code` field applies on completion as today. The
  navigator truncation-retry resets bubble + extractor before retrying.
- **Frontend**: `useChatHistory` gains `appendPeerDelta` (accumulates into
  one growing `streaming` bubble with a stable entry id), `endPeerStream(ts)`
  and `resetPeerStream`. All six chat views handle `chat_chunk`/`chat_done`;
  PairCodingView also maps pending code snapshots on `chat_done` like it does
  on `chat_message`.

📋 Next: A1/A2 refactors; W8 retention policy; P4 calibration loop and P5
items still open in `.scratch/Fable_review.md`.

## P1 student debrief loop, session 2 (2026-06-12) ✅

Closed the review's top pedagogy gap (`.scratch/Fable_review.md` § P1, plus the P2 count
surface) per `.scratch/post_review_plan/session_2_prompt.md`. Backend 1,063 passed / 17
Docker-gated skipped; frontend 720 passed. Decisions via AskUserQuestion: material pointers
as plain text (no student material reader exists — pointers name §anchor + material title;
mentor CTA is the in-app action), not_known/unresolved flags show a generic per-objective
line only (the extractor's per-component interpretations can paraphrase hidden rubric text),
badge clears on view via localStorage (`mira:debrief-seen:<exerciseId>` stores
latest_event_id; reappears when a newer assessment lands).

- **Backend `learning/debrief_service.py`:** `build_exercise_debrief()` derives, per
  configured TA topic, the latest assessment: newest topic-relevant conversation, then the
  newest completion event per expected component within it (the pipeline normalizer writes a
  complete component set per assessed topic, so this survives incremental batches).
  Misconceptions are collected across all batches of that conversation (incremental runs
  only emit net-new signal), deduped per objective keeping the newest interpretation, and
  suppress the generic flag for the same objective. Coverage = addressed/total counts only;
  component text, excerpts, and completion interpretations never surface (asserted by a
  rubric-leak test). Material pointers come from `objective_material_summaries` (≤3 per
  flag, deduped by material+anchor).
- **Routes:** `GET /exercises/{id}/debrief` (require_auth, own events only, 404 unknown
  exercise, 204 before pipeline output); `student-list` items now carry
  `debrief: {needs_review, flagged_count, latest_event_id} | null` (computed without
  material lookups) so cards need no N+1 fetches. `EvidenceRepository.list_events` gained
  an `exercise_id` filter.
- **Frontend `ExerciseListView`:** "Review suggested" badge on TA cards (button,
  stopPropagation, unseen-only) and a "Session Debrief" card-menu item open a modal:
  per-topic "X of Y key ideas covered", flagged items ("Worth double-checking — <label>:
  <note>" for misconceptions; generic line otherwise), "Review: §anchor — material" text
  pointers, "Not analyzed yet" for unassessed topics. 204 path checks
  `/auth/me/pipeline-status` ("still being analyzed" vs "no debrief yet"). "Discuss with my
  mentor" shares each flagged topic (topic_uid + conv_id), calls start-shared-discussion,
  and navigates to the mentor with the new conversation auto-joined
  (`MentorStandaloneView` gained an `initialConvId` prop, wired through App.tsx routeState).
- **Vite proxy:** added `/mentor` to the dev proxy table (contract test caught it; the
  existing `${API_BASE}/mentor/...` calls had silently evaded the scan — latent dev bug).

📋 Next: A1/A2 refactors; W8 retention policy; streaming session. P4 calibration loop and
P5 items still open in `.scratch/Fable_review.md`.

## Review quick-wins batch, session 1 (2026-06-12) ✅

Implemented the remaining small, independent fixes from `.scratch/Fable_review.md` per
`.scratch/post_review_plan/session_1_prompt.md`. Backend 1,045 passed / 17 Docker-gated
skipped, frontend 706 passed. Decisions taken via AskUserQuestion: W7 → hide both
rubric fields for pair_coding; registration_tokens → drop (turned out to be already absent).

- **W9 sandbox hardening:** `cap_drop=ALL`, `security_opt=no-new-privileges`; disk bounded
  with 16 MB tmpfs on `/tmp` **and** `/var/tmp` (the only nobody-writable dirs). Docker docs
  confirm a tmpfs mount *obscures* pre-injected files, so scripts now go to `/sandbox` via
  `put_archive("/")` and the container command is `sh /sandbox/run.sh` (WORKDIR stays /tmp,
  so student scratch writes land on the capped tmpfs). Timeout-path `container.kill()`
  wrapped (a container exiting between wait-timeout and kill no longer turns "timed out"
  into "Runner error"). Args are `shlex.split` + `shlex.quote`d (quoted spaces become one
  arg; metacharacters are literal; unbalanced quotes → friendly error). New non-gated unit
  tests with a fake docker client (`test_docker_runner_unit.py`); two new Docker-gated
  behavior tests (disk bound, quoted args) — **run `test_docker_runner.py` /
  `test_docker_pool.py` locally before deploying: the /sandbox relocation needs a real
  daemon to verify.**
- **W6 login backoff:** in-handler `asyncio.sleep` replaced with immediate
  `429 + Retry-After` (failure map now tracks last-failure time so the window actually
  expires); map is LRU-bounded at 10k like `ws/rate_limiter.py`. LoginView shows
  "Too many attempts — try again in N s" from the header (generic fallback for slowapi
  429s without the header).
- **L2:** manager-assistant prompt now declares transcript/evidence excerpts and
  student-authored titles inside tool results as untrusted student input, never
  instructions (+ template-content test). **Backend restart needed** (PromptLoader caches).
- **L3 cache fix:** `<current_learning_brief>` + `<active_assignment>` no longer appended
  to mentor/mentor_standalone **system prompts** — they ride in a `<session_context>`
  block prepended to the final user turn (LLM-only, never persisted). System prompt is now
  byte-identical across turns (asserted by new tests), so the `cache=True` prefix actually
  hits. Both mentor prompt files updated to describe the new location.
- **broken_code_model config key:** added to `CONFIG_DEFAULTS` (falls back to the global
  default model when unset); the three broken-code `_model_for("pair_coder_model")` call
  sites (tools/no-tools turn + greeting) now use it. Added to SystemConfigView's
  HIDDEN_KEYS (model keys are not manager-editable; there are no model dropdowns).
- **B10 schema drift:** the duplicated manager-analytics + issue_reports DDL deleted from
  `run_migrations` — schema.sql (executed first on every connect, `IF NOT EXISTS`) is the
  single DDL source; migration test updated to assert the connect-path contract. Dead
  `exercises.hidden_test_language` column dropped end-to-end (schema, repository field +
  SQL + allowlist, test fixtures); existing DBs keep a vestigial column harmlessly
  (explicit column lists everywhere). `registration_tokens` was already absent — nothing
  to drop.
- **B9:** four near-identical pair-coder `complete*` call sites collapsed into one
  `_call_pair_llm()` helper (pure refactor; `test_chat_service_pair.py` unchanged and green).
- **W7:** `StudentExerciseResponse` now strips `objective_references` and
  `completion_criteria` unconditionally (decision: hide for pair_coding too; they were the
  evidence extractor's grading rubric, readable from the network tab). Manager responses
  unchanged.

📋 Next: P1 student debrief (highest-leverage pedagogy item); A1/A2 refactors; W8
retention policy; streaming session. All tracked in `.scratch/Fable_review.md`.

## Review remediation + broken-code exercise + UX (2026-06-11) ✅

Implemented the fixes from `.scratch/Fable_review.md` (priority groups 1–3), the new
broken-code exercise type with a UI-enforced diagnosis form, and targeted UX/accessibility
improvements. Backend 1040+ passed / frontend 704 passed.

**Security/bug fixes (committed in 5 commits):**
- W1: `on_join` enforces ownership; socket registered only after the check (no history
  leak / live-broadcast subscription for non-owners).
- W2: `at` visibility-preview param gated to managers on assignment context and student
  exercise lists; removed from student-facing mentor tool schemas (executors pinned to
  server time). Stale-dated tests rewritten with relative dates.
- W3: hidden tests now require a per-run nonce sentinel in stdout — `exit(0)` in a
  solution no longer records a pass; bash harness re-raises the test exit status.
- W4: `complete()` omits `system` when None (the screener was likely 400-ing on every
  call and failing open); screener fails **closed** on the student-reachable
  `create_exercise` tool path, stays fail-open for manager HTTP routes.
- L4/B5: per-frame WS error isolation (APIError → friendly system notice, socket stays
  up; malformed JSON skipped); `mira.tasks.spawn()` holds refs to background tasks.
- B1: preferred-name lookup uses `numeric_user_id` (was `int(username)`).
- B2: pipeline in-flight lock claimed before first await (no double extraction).
- B3: undated assignments sort last in active-assignment selection.
- B6: per-conv in-memory state cleared when the last socket disconnects.
- B7/B8: `ensure_session` INSERT OR IGNORE; greetings seeded via atomic
  `append_message_if_absent` (no double greeting from two tabs).
- L3: greeting + sweep LLM calls attributed to the user (daily caps now apply).
- conftest: Docker stub is session-scoped and stubs the runner constructor — the full
  backend suite now runs without Docker (the historical ~20 ERRORs are gone).

**Broken-code exercise (backend + frontend):**
- New kind `broken_code` / conv prefix `broken-code-`: buggy `starter_code` (required) +
  required `hidden_tests`; `manager_prompt` doubles as the coach's private answer key.
- `docs/prompts/broken_code_persona.md`: diagnose-then-fix protocol — no hints before a
  `[DIAGNOSIS]` message, per-part feedback without revealing the key, never writes the
  fix, uses `run_hidden_tests` privately, requires a sound explanation before completion.
- Chat-service branch (plain-text "Debugging Coach" replies, auto-greeting, hidden-test
  tool), run_code gate, summarizer scenario description + analytics eligibility.
- Frontend `BrokenCodeView`: three-question diagnosis form (intent / bug / fix) gates the
  editor + Run button; submission sent as a `[DIAGNOSIS]` chat message and recognised on
  reconnect; routing, convId kind, home card, exercise list, and a manager config tab
  (pair form reuse, mode/focus hidden, broken-code labels).
- Student responses hide `completion_criteria`/`objective_references` for broken_code
  (diagnosis rubric), consistent with TA exercises.

**UX/accessibility:**
- Typing indicator in `MessageList` while a reply is pending (derived from entries — no
  protocol change); chat is a polite `aria-live` log for screen readers.
- `ResizeHandle`: focusable separator with arrow-key resizing; reduced-motion respected.

**Deferred (deliberately):**
- Token streaming of LLM responses — large change interacting with tool loops, JSON
  output parsing, and max-tokens retry paths; deserves its own session. The typing
  indicator covers the perceived-latency gap meanwhile.
- Mentor `create_exercise` support for broken_code kind (manager-authored only for now).
- A1/A2 refactors (identity unification, ChatService decomposition), W8 retention policy,
  P4 evidence calibration — tracked in `.scratch/Fable_review.md`.

📋 Next: broken-code model config key (currently reuses `pair_coder_model`); consider
P1 student debrief from the review; streaming session.


## Full codebase review (2026-06-11) ✅

Read-only review of backend, frontend, prompts, schema, and the example DB; no code
changed. Report written to `.scratch/Fable_review.md` (not committed). Headline findings:

- **Security:** `on_join` sends history/subscribes broadcasts without an ownership check;
  student-reachable `at` query/tool param allows reading locked assignment solutions
  ("time travel"); hidden tests pass on `exit(0)` (solution runs before tests, exit code 0
  → "passed"); injection screener passes `system=None` and fails open, so it may be a
  silent no-op in production.
- **Likely bugs:** `int(username)` at `chat_service.py:854` silently breaks preferred-name
  loading; any Anthropic APIError tears down the WebSocket with no user-visible error;
  `maybe_run_pipeline` in-flight lock has a check-then-act race; undated assignments sort
  first in `_active_assignment_for_student`; sweep/greeting LLM calls bypass the daily cap
  (no user attribution).
- **Architecture:** username-string vs numeric-id identity split (recommend standardizing
  on `users.id`); 2,865-line ChatService god object (recommend per-persona handlers + tool
  modules); manager-analytics tables defined in both `schema.sql` and `run_migrations`.
- **Pedagogy:** TA office-hours loop records misconceptions but never tells the student —
  recommend a post-session debrief / mentor handoff (top-ranked improvement); evidence
  pipeline has no calibration loop; mentor system prompts embed the per-turn learning
  brief, defeating prompt caching.

Next steps 📋: triage report findings; quick wins listed in the report's final table
(ownership check on join, gate `at`, per-frame WS error handling, `int(user_id)` fix).

## Course configuration tweaks (2026-05-19) ✅

Manager UI improvements in `CourseConfigView` plus a backend concurrency guard.

- Approved objectives — sorted by ID; Edit form now stacks vertically with criteria
  filling the width; added a Cancel button that reverts unsaved changes.
- Candidate objectives — Approve all / Reject all toolbar buttons with count-confirmation
  modals; single Reject candidate now opens a confirmation modal; only `pending`
  candidates are shown.
- Summary browser — Index materials gets a spinner + disabled state while pending;
  repeat clicks are ignored; 409 `already_running` opens a dedicated modal while 409
  `force_required` still opens the existing force-rerun panel.
- Summary browser — Approve all / Delete unapproved toolbar buttons (operate on the
  filtered visible set, with count-confirmation); per-row View details modal exposing
  summary uid, anchor, criterion description, audit log id, and timestamps.
- Backend — `MaterialIndexingService` now holds an asyncio lock over per-module runs
  and raises `MaterialIndexingAlreadyRunning`; route emits 409 with
  `{"already_running": true}` (distinct from the existing `{"force_required": true}`).

Tests: backend 51/51 in the indexing/route subsuites; frontend 690/690 across the
project.

## Exercise archiving rework

Per-student archive UX with progress labels (Not Started / In Progress / Finished)
on exercise cards, plus a collapsible Archived section. Status is tracked in a new
`user_exercise_state` table, keyed `(user_id, exercise_id, topic_uid)` with
`topic_uid IS NULL` for parent / non-topic rows.

**Phase 0 — Dead code cleanup (safe-now portion)** ✅
- Removed `ExerciseRepository.set_active()` (no production callers, only tests)
- Removed `ExerciseRepository.list_active_by_kind()` (no production callers, only tests)
- Removed `ExerciseRepository._list_active_by_kind_without_window()` (no callers anywhere)
- Removed corresponding tests from `tests/test_exercise_repository.py`
- Kept `get_active()` and `activate()` — still used by `/exercises/active` endpoint and
  `/exercises/{id}/activate` route respectively (both retired in Phase 6)
- Full suite: 866 passed

**Phase 1 — `user_exercise_state` schema + repository** ✅
- Added `user_exercise_state` table to `schema.sql`. Composite primary key
  `(user_id, exercise_id, topic_uid)` with `topic_uid = ''` reserved for the
  parent / non-topic row that carries `archived_at` and `pinned`. SQLite-safe
  (empty-string discriminator instead of NULL avoids the "NULLs are distinct"
  PK problem). `ON DELETE CASCADE` on the FK to `exercises(id)`.
- New `UserExerciseStateRepository` in `storage/user_exercise_state_repository.py`
  exposes: `get_state`, `set_status`, `archive_for_user`, `unarchive_for_user`,
  `set_pinned`, `list_states_for_exercise`, `list_for_user`. Upserts use
  `ON CONFLICT … DO UPDATE` so transitions preserve unrelated columns
  (`set_status` does not clobber `archived_at`/`pinned`; `archive_for_user`
  does not clobber `status`).
- Wired into `server.py` as `app.state.user_exercise_state_repo`.
- 20 new tests in `tests/test_user_exercise_state_repository.py` covering CRUD,
  transitions, NULL/empty-string topic semantics, multi-user / multi-topic
  isolation, CHECK constraint enforcement, and ON DELETE CASCADE.
- Full suite: 886 passed (was 866).

**Phase 2 — Lifecycle hooks + TopBar copy** ✅
- `ChatService` takes a new optional `user_exercise_state_repo` parameter.
- New helpers:
  - `_resolve_topic_uid(exercise, topic_index)` — parses `ta_topics_json`, returns
    the matching `uid` or `""` for parent / non-topic rows. Defensive on bad
    JSON, out-of-range indices, and non-TA exercise kinds.
  - `_record_progress(conv_id, user_id, status)` — writes one row via the state
    repo; no-op when repo is missing, no `user_id`, or no exercise context.
- Wired into the lifecycle:
  - `on_chat_message` calls `_record_progress(... "in_progress")` after the
    ownership check and message append. Idempotent — a chat message after End
    legitimately flips finished → in_progress (matches the "Start Again means
    you're working on it again" semantic agreed in planning).
  - New `on_end_session(conv_id, user_id)` writes `"finished"`.
  - `ws/handler.py` `EndSession` branch now calls `chat.on_end_session` in
    addition to firing the summarization pipeline.
- `on_archive_session` left untouched: manager-driven session archives
  (`exercise_edit`) do not regress per-student labels. Test asserts this.
- Frontend TopBar leave modal: "Are you finished with this exercise?" with
  "Still in progress" / "I'm finished" buttons styled with the matching label
  colours (new `btn-in-progress` / `btn-finished` classes that share palettes
  with new `badge--not-started` / `badge--in-progress` / `badge--finished`).
- TopBar.test.tsx, MainView.test.tsx, PairCodingView.test.tsx updated to the
  new button copy.
- Backend tests: 896 passed (+10 new in test_chat_service_progress_state.py).
- Frontend tests: 601 passed (no regressions; +1 new in TopBar.test.tsx).

**Phase 3 — `/exercises/student-list` + archive/unarchive endpoints** ✅
- `GET /exercises/student-list?kind=` returns
  `{active: [StudentExerciseListItem], archived: [StudentExerciseListItem]}`
  where each item carries:
  - the existing `StudentExerciseResponse` payload
  - `state`: aggregated parent label (`not_started` / `in_progress` / `finished`)
  - `topic_states`: list of `{topic_uid, status}` rows (TA office hours)
  - `archived_at`: student's archive timestamp if they archived it, otherwise
    the exercise's course-wide `archived_at` as a fallback for the
    manager-archived-but-user-interacted case
  - `manager_archived`: True iff `is_window_visible` is False (drives the
    frontend banner). Independent of student archive state.
- Bucket rules: visible + not student-archived → active; student-archived → archived
  (regardless of visibility); manager-archived with state rows → archived;
  manager-archived with no state rows → omitted.
- Aggregation rule for TA office hours: all topics not_started → not_started;
  all topics finished → finished; else in_progress. Topics with no row count as
  not_started.
- Archived section sorted server-side by `archived_at desc, title asc`. Active
  section preserves the underlying repo ordering.
- `POST /exercises/{id}/student-archive` and
  `POST /exercises/{id}/student-unarchive` use the state-repo helpers. Both
  return 204 and are idempotent. User-scoped exercises owned by other users
  return 404 (do not leak existence).
- Sticky archive date: the manager archiving an exercise the student already
  archived must not overwrite the student's `archived_at` — verified by test.
- 16 new tests in `tests/test_exercise_student_list_routes.py`. Backend suite:
  912 passed (was 896).

**Phase 4 — Frontend: switch endpoint + label badges** ✅
- `ExerciseListView` now calls `/exercises/student-list` and consumes the
  `{active, archived}` shape. The Archived section itself comes in Phase 5;
  this phase renders the active list with progress badges only.
- `StateBadge` component renders `Not Started` / `In Progress` / `Finished`
  using the `badge--not-started` / `badge--in-progress` / `badge--finished`
  classes added in Phase 2.
- Navigation passes `topic_states` through the exercise object so downstream
  views can read it.
- `PersonaSelectView` renders a label badge per topic, defaulting to
  Not Started when no `topic_states` row is provided.
- Tests: `ExerciseListView.test.tsx` migrated fixtures to the new endpoint
  shape and added 4 new tests covering label badges and topic_states pass-through.
  `PersonaSelectView.test.tsx` added 2 new tests covering per-topic labels.
- Frontend suite: 604 passed (was 601).

**Phase 5 — Frontend: three-dot menu + Archived section** ✅
- New `CardMenu` component (`frontend/src/components/CardMenu.tsx`) — three-dot
  trigger + flyout, click-outside-to-close, `stopPropagation` so menu clicks
  don't trigger card-level navigation. Hidden when item list is empty.
- ExerciseListView now renders:
  - Each active card with `Archive` in the menu.
  - A collapsible Archived section (default collapsed, persisted in
    `localStorage` per kind) below the active grid.
  - Archived cards with `Archived` badge + retained progress badge, plus a
    `Course archived` sub-label when `manager_archived` is true.
  - `Unarchive` in the menu only when `student_archived` is true; for
    manager-only-archived items the menu is suppressed (clicking the card
    still opens it).
- TA archive shows a confirmation modal with the live topic count
  ("Archive all N topics in '<title>'?"); pair coding archives directly.
- Backend `StudentExerciseListItem` gained a `student_archived` bool so the
  frontend can distinguish student vs manager-only archive sources. Backend
  tests updated accordingly (+1 test).
- New CSS: `.card-menu`, `.card-menu__trigger`, `.card-menu__flyout`,
  `.card-menu__item`, `.exercise-list-view__section`,
  `.exercise-list-view__section-divider`, `.exercise-list-view__section-toggle`,
  `.card--archived`, `.exercise-badge--course-archived` — all using existing
  CSS custom properties from `tokens.css`.
- Tests: 5 for `CardMenu`, 17 added to `ExerciseListView.test.tsx` covering
  Archived section visibility/toggle/persistence, course-archived sub-label,
  TA archive confirmation flow, pair-coding direct archive, manager-only
  suppression of Unarchive, and unarchive POST/refresh.
- Frontend: 621 passed (was 604). Backend: 913 passed (was 912).

**Phase 6 — Retire legacy paths (`/exercises/active`, `is_active`, activate/deactivate)** ✅
- Removed `GET /exercises/active` (singular), `ExerciseRepository.get_active`,
  and the matching `_session_exercise` fallback in `ChatService.on_join` (the
  pair_coding / TA paths now only look up an exercise by `exercise_id` passed
  in the join message; no fallback).
- Removed `POST /exercises/{id}/activate` and `/deactivate`,
  `ExerciseRepository.activate`, and the `is_active` column from `Exercise`,
  `_SELECT_COLS`, both `ExerciseResponse` / `StudentExerciseResponse`, and the
  `update()` allowed-fields set.
- Dropped `is_active` from `schema.sql`. No migration needed (pre-release per
  the user's earlier note — dev DBs that still carry the column are harmless
  since nothing reads it).
- `sqlite.get_exercise_counts` now filters on `status = 'available'` instead
  of `is_active = 1`. Same effect for UserHomeView's greyed-card behaviour.
- Frontend cleanup:
  - `MainView` and `PairCodingView` no longer carry the `fetchActiveExercise`
    fallback. Route state is the only source. When `routeState.convId` is
    absent the view shows "No active exercise". `handleClearChat` /
    `handleStartNewSession` / `handleStartAgain` use `routeState.exercise`
    directly (no re-fetch).
  - `ExerciseConfigView` dropped the `Active` badge, Activate / Deactivate
    buttons, `handleActivate` / `handleDeactivate`, and the
    `is_active` field from its `Exercise` type. The status badge remains.
  - `is_active` removed from all frontend test fixtures.
- Backend tests removed: `test_activate_*`, `test_deactivate_*`,
  `test_get_active_*`, `test_active_list_returns_all_active_exercises` (legacy
  variant), and the `is_active`-using SQL inserts in `test_profile_repository`
  / `test_mentor_exercise_tools`. `test_chat_service_archive` / `_pair` /
  `_exercise_join` updated to pass `exercise_id` in `on_join` calls now that
  the fallback is gone. `test_exercise_session_lifecycle`'s `_join_ws` helper
  now requires `exercise_id`. `test_allow_student_reset` renamed
  `test_get_active_exercise_*` to use `/exercises/active-list`.
- Frontend tests removed: ExerciseConfigView activate/deactivate blocks and
  the "active exercise" delete-warning tests. MainView's "exercise update
  banner" describe block deleted (banner was driven by the removed
  `exerciseWasUpdatedSinceLastSession` fallback). `renderWithReset` helpers
  pass routeState with the exercise.
- Backend suite: 895 passed (was 913 — the difference is removed tests for
  retired endpoints, not regressions). Frontend suite: 610 passed.
- Dead-code sweep against `.scratch/dead_code.md`: all three items from
  Section 1 are now removed in production; the `_check_module` Section 3
  note was left for a future pass.

## RENAME: AIBiL → MIRA and supervisor → mentor

**Package rename**
- Renamed Python package `backend/src/aibil/` → `backend/src/mira/`
- Updated `pyproject.toml`: `name = "mira"`, `packages = ["src/mira"]`
- Updated all Python imports `from aibil.` → `from mira.`
- Updated env var names: `AIBIL_*` → `MIRA_*` (config.py, .env, .env.example, all test files)
- Updated `.claude/settings.json` SessionEnd hook: `uvicorn mira.server`

**Persona rename: supervisor → mentor**
- Renamed files: `personas/supervisor.py` → `mentor.py`, all `supervisor_*_persona.md` → `mentor_*`, test files
- Renamed frontend: `SupervisorView.tsx` → `MentorView.tsx`, `SupervisorStandaloneView` → `MentorStandaloneView`, `SupervisorButton` → `MentorButton`, `components/supervisor/` → `components/mentor/`
- Renamed CSS: `supervisor-standalone.css` → `mentor-standalone.css`; updated all CSS class names
- Conv ID prefixes: `supervisor:` → `mentor:`, `supervisor-standalone:` → `mentor-standalone:`
- Config keys: `supervisor_model` → `mentor_model`, `supervisor_personality` → `mentor_personality`
- Storage keys: `aibil:*` → `mira:*` throughout frontend
- Custom event: `aibil:navigate` → `mira:navigate`
- Display strings: "AIBiL Learn" → "MIRA - Mentored Interactive Roleplay Assistant"

**Tests: 387 backend passing, 415 frontend passing**

## Pipeline improvements

### Add multiple mentor persona options

**Prompt templates**
- `docs/prompts/summarize_mentor_session.md` — added structured `MENTOR APPROACH NOTES` section with `[APPROACH:]` entries (label, what was tried, student response, assessment)
- `docs/prompts/merge_mentor.md` — added APPROACH NOTES merge rules (accumulate, reinforce with ×N counts, track contradictions); replaced session-ID tracking with plain-language engagement characterisation; fixed NOTES preservation
- `docs/prompts/merge_unified.md` — added `MENTOR SESSION NOTES` extraction from mentor_standalone profile into unified profile (so mentor reads its own behavioural history at runtime)
- `docs/prompts/mentor_standalone_persona.md` — full rewrite with three template variables: `{personality_description}`, `{student_name_block}`, `{learning_profile}`; added explicit profile-reading guide, MENTOR_ANCHOR/STUDENT_PREFERENCE/MENTOR SESSION NOTES usage instructions, reworked exercise creation guidance

**Personality variants**
- `docs/prompts/personalities/warm.md` — Dr. Avery (warm, collegial)
- `docs/prompts/personalities/formal.md` — Professor Whitfield (precise, professional)
- `docs/prompts/personalities/socratic.md` — Dr. Mercer (Socratic, demanding)
- `docs/prompts/personalities/mentor.md` — Dr. Solis (rigorous mentor-coach)

**Backend**
- `storage/schema.sql` / `auth/models.py` / `auth/repository.py` — `preferred_name TEXT` column on users table; migration via `ALTER TABLE` in `initialize()`; `get_preferred_name`, `update_preferred_name` methods
- `auth/routes.py` — `PATCH /auth/me` accepts `preferred_name`; `GET /auth/me` now fetches fresh from DB (not stale JWT)
- `manager/user_routes.py` — `GET /manager/users` returns `preferred_name`; `PATCH /manager/users/{id}` accepts optional `preferred_name` update without clobbering role-only patches
- `storage/config_repository.py` — `mentor_personality: warm` default config key
- `personas/prompt_loader.py` — `prompts_dir` property
- `orchestration/chat_service.py` — `set_student_name` tool registered for mentor standalone; `_load_personality_block()` reads config and loads personality file; `preferred_name` fetched on `on_join` and injected as `{student_name_block}`; `user_repo` parameter wired through
- `server.py` — passes `user_repo=user_repo` to `ChatService`

**Frontend**
- `SettingsView.tsx` — `PreferredNameForm` component (GET/PATCH `/auth/me`)
- `SystemConfigView.tsx` — `PERSONALITY_OPTIONS` + `mentor_personality` rendered as a dropdown with four named options
- `UserManagementView.tsx` — uses `GET /manager/users` (has `preferred_name`); inline preferred-name editing per row with save/cancel

**Tests**
- Backend: 374 passing (up from 335)
- Frontend: 415 passing (up from 394)

## Code panel changes

### Task 1: CodeMirror migration — replace textarea with CodeMirror 6 editor

**Goal**: Replace the plain `<textarea>` in `EditableCodePanel` with a CodeMirror 6 editor
(`@uiw/react-codemirror`) to get syntax highlighting, tab/indent handling, auto-indent, and line
numbers — eliminating several follow-on tasks.

**Packages added** (`frontend/package.json`):
- `@uiw/react-codemirror` — React wrapper for CodeMirror 6
- `@codemirror/lang-python` — Lezer-based Python syntax extension
- `@codemirror/legacy-modes` — StreamLanguage shell mode for Bash
- `@uiw/codemirror-themes` — `createTheme()` helper

**Files changed:**

- `frontend/src/components/code/EditableCodePanel.tsx` — full rewrite:
  - `CodeMirror` component replaces `<textarea>`
  - `langExtension()` selects `python()` or `StreamLanguage.define(shell)` based on `language` prop
  - `maxLengthExtension` via `EditorState.changeFilter` enforces 32 000-char limit (replaces `maxLength` HTML attribute)
  - `ariaExtension` via `EditorView.contentAttributes` adds `aria-label="code editor"` so tests and screen readers can locate the editor
  - `miraTheme` via `createTheme()` matches MIRA's dark design tokens (hex values mirror `tokens.css`)
  - `basicSetup={{ tabSize: 4, indentOnInput: true, lineNumbers: true }}` handles tab, indent, auto-indent, and line numbers natively
  - `editable={!readOnly}` — prop wired for Task 8 history navigation
  - `EditableCodePanelProps` interface exported for consumers

- `frontend/src/styles/code.css`:
  - Added `.code-scroll--cm` modifier: `overflow: hidden; display: flex; flex-direction: column` so CodeMirror owns the scroll (its `.cm-scroller` handles overflow)
  - Added `.code-scroll--cm .cm-editor { flex: 1; font-family; font-size; line-height }`
  - Added `.code-scroll--cm .cm-content, .cm-line { font-variant-ligatures: none }` (ligature fix, prerequisite for Task 2)
  - Removed `.editable-code` and `.editable-code:focus` (textarea-only rules)

- `frontend/src/components/code/EditableCodePanel.test.tsx` — full rewrite:
  - 16 tests covering: panel title, filename badges, CM editor presence, value rendering, autocorrect attribute, editability, readOnly, onChange, readOnly blocks input, 32 000-char limit, Tab (4 spaces), Shift+Tab (outdent), Enter auto-indent after `:`, Python and Bash language extensions
  - Uses `EditorView.findFromDOM()` for programmatic transaction dispatch in tests
  - Stubs `ResizeObserver` and `requestAnimationFrame` as no-ops (jsdom compatibility)

- `frontend/src/views/PairCodingView.test.tsx`:
  - Updated 3 `.toHaveValue()` assertions → `.textContent` checks (contenteditable has no `.value`)

**Tests: 469 frontend passing (16 new/rewritten in EditableCodePanel.test.tsx, 2 updated in PairCodingView.test.tsx)**

### Visual fixes (Task 2)

Four independent cosmetic fixes to code panels and chat input.

#### 2a. Code column horizontal jitter fix

`frontend/src/styles/code.css`:
- Added `table-layout: fixed` to `.code-table` — prevents column-width redistribution as content changes
- Changed `.line-num` from `min-width: 44px` → `width: 52px` — locks line-number column to exact pixel width
- Added `width: 24px` to `.diff-marker` — locks diff marker column in DiffView

#### 2b. Font ligature suppression

`frontend/src/styles/code.css`:
- Replaced the CodeMirror-only `font-variant-ligatures: none` rule with a broader rule covering `.code-table`, `.filename-badge`, `.cm-content`, `.cm-line` — all with both `font-variant-ligatures: none` and `font-feature-settings: "liga" 0, "calt" 0`

`frontend/src/styles/chat.css`:
- Added `font-variant-ligatures: none; font-feature-settings: "liga" 0, "calt" 0` to `.msg-bubble code`, `.msg-bubble pre`, and `.chat-textarea`

`frontend/src/components/chat/ChatInput.tsx`:
- Added `autoCorrect="off" autoCapitalize="off" spellCheck={false}` to the textarea

#### 2c. Remove filename badge from code panels

`frontend/src/components/code/CodePanel.tsx`:
- Removed `<span className="filename-badge">{state.filename}</span>`

`frontend/src/components/code/EditableCodePanel.tsx`:
- Removed `<span className="filename-badge">{filenameFor(language)}</span>` and the now-unused `filenameFor()` helper function

Updated tests:
- `EditableCodePanel.test.tsx` — removed two filename badge tests (tested removed behavior)
- `MainView.test.tsx` — removed the `code_update populates the filename badge` test and the `diff_update populates the filename badge` test

#### 2d. Hide Run button in navigator mode

`frontend/src/views/PairCodingView.tsx`:
- Wrapped the Run button with `{!isNavigator && (...)}` — `isNavigator` was already computed at line 232

New tests in `PairCodingView.test.tsx`:
- `shows Run button in driver mode` — asserts Run button present when mode=driver
- `hides Run button in navigator mode` — asserts Run button absent when mode=navigator

**Tests: 509 backend passing (29 pre-existing Docker errors), 467 frontend passing**

### Button layout & consistency (Task 3)

Four changes to make TopBar buttons consistent across `MainView` and `PairCodingView`.

#### 3a. Consistent button sizing in TopBar

`frontend/src/styles/topbar.css`:
- Removed the `.clear-chat-btn` custom rule (ad-hoc styling replaced by standard classes)
- Added `.topbar .btn-primary, .topbar .btn-secondary, .topbar .btn-danger { min-height: 32px; padding: 0 14px; font-size: 13px; line-height: 1; }` — uniform height for all TopBar buttons

#### 3b. "End Session" pushed to right with flex spacer

`frontend/src/views/PairCodingView.tsx` and `MainView.tsx`:
- Added `<div style={{ flex: 1 }} />` before the End Session button in both views — works because `.topbar` is a flex container

#### 3c. "Clear chat" renamed to "Start Again" in MainView

`frontend/src/views/MainView.tsx`:
- Button label changed from "Clear chat" to "Start Again" (handler unchanged)
- Class changed from custom `clear-chat-btn` to standard `btn-secondary`

#### 3d. `btn-sm` and extra class names removed

`frontend/src/views/PairCodingView.tsx` and `MainView.tsx`:
- Removed `btn-sm` from "About" buttons (now sized by the TopBar rule)
- Removed `start-again-btn` and `run-code-btn` extra class names (no longer needed)

#### Tests updated

`frontend/src/views/MainView.test.tsx`:
- Updated all 4 `getByText('Clear chat')` calls → `'Start Again'`
- Updated all `getByRole('button', { name: /clear chat/i })` → `/start again/i`
- Updated describe/test description strings

**Tests: 509 backend passing (29 pre-existing Docker errors), 467 frontend passing**

### Language setting for pair coding exercises (Task 4)

**Goal**: Wire up `starter_code_language` end-to-end so managers can select Python or Bash per pair coding exercise.

**Backend** — already fully implemented:
- `storage/exercise_repository.py` — `update()` already includes `starter_code_language` in the `allowed` set
- `exercise/routes.py` — `CreateExerciseRequest` and `UpdateExerciseRequest` already include `starter_code_language`

**Backend test added** (`backend/tests/test_exercise_repository.py`):
- `test_update_persists_starter_code_language` — creates with `python`, updates to `bash`, asserts fetched value is `bash`

**Frontend** (`frontend/src/views/ExerciseConfigView.tsx`):
- Added `starter_code_language: string | null` to `Exercise` type
- Added `starter_code_language: string` to `PairFormState`
- Added `starter_code_language: 'python'` to `EMPTY_PAIR_FORM`
- `openEdit()` reads `ex.starter_code_language ?? 'python'` into `pairForm`
- Added Language dropdown (Python / Bash) after the Starter code field in the pair coding form
- `doSave()` includes `starter_code_language` in the save payload

**Tests: 83 backend passing (1 new), 467 frontend passing**

### Skip unchanged code in driver mode (Task 5)

**Goal**: Only include the `[CODE CHANGE]` block in driver-mode messages when the code has actually changed since the last send, to avoid bloating LLM context with identical code on every turn.

**Files changed:**

- `frontend/src/views/PairCodingView.tsx`:
  - Added `lastSentCodeRef = useRef<string>('')` alongside the existing refs
  - Modified `handleSend`: guarded code-block insertion with `codeValue !== lastSentCodeRef.current`; updates `lastSentCodeRef.current = codeValue` when code is included
  - Added `lastSentCodeRef.current = ''` reset in both `handleStartAgain` and `handleStartNewSession` so the first send after a session reset always includes the code

- `frontend/src/views/PairCodingView.test.tsx`:
  - New describe block `PairCodingView — skip unchanged code` with 3 tests:
    - `sends code with message when code changed since last send`
    - `omits code when code unchanged since last send`
    - `resends code after session reset`

The `lastSentCodeRef` is structured for easy extension by Task 8 (driver history navigation), which will push snapshots into a history list on the same code-change event.

**Tests: 470 frontend passing (3 new)**

### Resizable panels (Task 6)

**Goal**: Replace the fixed 52%/48% left/right split and fixed 180px terminal height with draggable resize handles, persisted to `localStorage`.

**Files changed:**

- `frontend/src/components/ResizeHandle.tsx` — new component; accepts `direction` ('horizontal'|'vertical'), `onResize(delta)` (delta from drag-start origin), and optional `onDragStart` callback (called at mousedown so parents can capture start values); adds/removes `mousemove`/`mouseup` listeners on `window`

- `frontend/src/styles/ResizeHandle.css` — new CSS; `.resize-handle--horizontal` is 5px wide with `ew-resize` cursor; `.resize-handle--vertical` is 5px tall with `ns-resize`; accent colour on hover

- `frontend/src/styles/index.css` — added `@import './ResizeHandle.css'`

- `frontend/src/components/terminal/TerminalPanel.tsx` — added `style?: React.CSSProperties` prop, applied to the `.terminal-panel` div

- `frontend/src/views/MainView.tsx` — added `leftPct`/`termHeight` state (initialised from `localStorage`, fallback 52%/180px); `containerRef` for width measurement; `startLeftPctRef`/`startTermHeightRef` capture values at drag start via `onDragStart`; `handleHorizontalResize` clamps 25–75%, `handleVerticalResize` clamps 80px–50vh; `ResizeHandle` components inserted between code and terminal (vertical) and between left-col and chat panel (horizontal)

- `frontend/src/views/PairCodingView.tsx` — same resize wiring as MainView

- `frontend/src/styles/global.css` — removed `width: 52%` and `border-right` from `.left-col` (now controlled by inline style and ResizeHandle)

- `frontend/src/styles/terminal.css` — removed `height: 180px` from `.terminal-panel` (now controlled by inline style)

**Tests: 477 frontend passing (7 new in ResizeHandle.test.tsx)**

### TA Office Hours code history navigation (Task 7)

**Goal**: Wire up `code_history` for the `student` persona so the watching student can navigate forward/backward through all code states the AI student produced during the session — using the same `NavigatorCodePanel` already used in pair-coding navigator mode.

#### Backend

- `backend/src/mira/orchestration/chat_service.py` — changed `if kind == "pair_coder":` to `if kind in ("pair_coder", "student"):` in the `history_snapshot` building block (~line 277). Student persona stores code in the same JSON format as pair_coder, so the extraction logic is identical.
- `backend/tests/test_code_history.py` — added `test_student_session_populates_code_history` (2 code snapshots extracted from student session); renamed `test_code_history_empty_for_non_pair_coder_session` to `test_code_history_empty_for_student_session_without_code` with updated docstring.

#### Frontend

- `frontend/src/views/MainView.tsx`:
  - Replaced `codeState: CodeState` state (and `EMPTY_CODE_STATE`/`CodePanel` imports) with `historyState: { snapshots: CodeSnapshot[]; index: number }` (initially `{ snapshots: [], index: -1 }`).
  - Added `handleHistoryBack` / `handleHistoryForward` navigation handlers.
  - Updated `handleServerMessage`:
    - `history_snapshot`: seeds historyState from `msg.code_history` (index at last entry) in addition to seeding chat history.
    - `code_update`: appends new `CodeSnapshot` to historyState and advances index (replaced old `setCodeState` logic; `diff_update` handler removed — `NavigatorCodePanel` computes diffs from adjacent snapshots).
    - `code_clear`: resets historyState to `{ snapshots: [], index: -1 }`.
  - `handleClearChat` / `handleStartNewSession`: reset `historyState` instead of `codeState`.
  - Replaced `<CodePanel state={codeState} />` with `<NavigatorCodePanel history={...} historyIndex={...} onBack={...} onForward={...} />`.
- `frontend/src/views/MainView.test.tsx` — added 3 new tests in `MainView — code history navigation` describe block:
  - `seeds code history from history_snapshot code_history`
  - `advances history index on code_update`
  - `back navigation updates the displayed snapshot label`

**Tests: 503 backend passing (8 pre-existing Docker failures), 480 frontend passing (3 new)

### Driver mode code history navigation (Task 8)

### Terminal output prepend to next message (Task 9)

**Goal**: Automatically prepend the terminal output (since the last sent message) to the student's next chat message so the AI receives the output without manual copy-paste. The output is hidden from the chat UI; only the AI receives it. On reconnect, `[TERMINAL OUTPUT]` blocks are stripped from the history display.

#### Backend

- `backend/src/mira/orchestration/chat_service.py`:
  - Added module-level `_TERMINAL_OUTPUT_RE = re.compile(r'\[TERMINAL OUTPUT\]\n```\n.*?```\n\n?', re.DOTALL)`
  - Extended `_display_content()` to strip `[TERMINAL OUTPUT]` blocks from user messages before including them in the `history_snapshot` sent to reconnecting clients — ensures terminal context never surfaces as a chat bubble on reconnect

- `backend/tests/test_chat_service_pair.py` — 3 new tests:
  - `test_display_content_strips_terminal_output_block` — block removed, user text preserved
  - `test_display_content_strips_terminal_output_leaving_code_change` — terminal stripped, `[CODE CHANGE]` left intact
  - `test_display_content_leaves_plain_user_message_unchanged` — plain messages unaffected

#### Frontend

- `frontend/src/views/PairCodingView.tsx`:
  - Added `formatTerminalOutput(lines)` helper — joins line text, caps at 1500 chars, wraps in `` [TERMINAL OUTPUT]\n```\n...\n``` ``
  - Added `pendingTerminalRef = useRef<TerminalLineData[]>([])` buffer ref
  - Updated `terminal_output` handler in `handleServerMessage`: also accumulates into `pendingTerminalRef`
  - Updated `handleSend`: prepends terminal output block to `content` when buffer is non-empty, then clears the buffer; terminal prepend comes before any `[CODE CHANGE]` block; `history.appendUser(text)` always receives only the plain user text
  - Added `pendingTerminalRef.current = []` in both `handleStartAgain` and `handleStartNewSession`

- `frontend/src/views/MainView.tsx`:
  - Same changes as PairCodingView (`pendingTerminalRef`, buffer accumulation, `handleSend` prepend, reset on `handleClearChat` and `handleStartNewSession`); no `formatTerminalOutput` helper extracted (inline for simplicity)

- `frontend/src/views/PairCodingView.test.tsx` — 5 new tests in `PairCodingView — terminal output prepend` describe block:
  - `prepends pending terminal output to next student message content sent to server`
  - `shows only user text in chat history (not terminal output tag)`
  - `does not prepend output if buffer is empty`
  - `clears buffer after send so second message has no terminal output`
  - `truncates terminal output text exceeding 1500 chars`

**Tests: 28 backend pair tests passing, 493 frontend tests passing (58 in PairCodingView, all green)**


## Security improvements

### Plan

| # | Issue | Priority | Effort |
|---|-------|----------|--------|
| 1 | WebSocket conv_id ownership not verified | P0 — immediate | Medium |
| 2 | Default JWT secret not validated at startup | P0 — immediate | Low |
| 3 | Default admin password "changeme" | P0 — immediate | Low |
| 4 | Arbitrary code execution without sandboxing | P1 — before beta | High |
| 5 | No rate limiting on login (brute force) | P1 — before beta | Medium |
| 6 | No rate limiting or spend cap on WebSocket messages | P1 — before beta | Medium |
| 7 | Auth timing side-channel (username enumeration) | P1 — before beta | Low |
| 8 | No JWT revocation mechanism | P1 — before beta | Medium |
| 9 | Missing WebSocket Origin validation (CSWSH) | P1 — before beta | Low |
| 10 | Student-driven prompt injection via learning profiles | P1 — before beta | Medium |
| 11 | Chat message and code panel size limits absent | P2 — early beta | Low |
| 12 | Exercise field length limits absent | P2 — early beta | Low |
| 13 | Prompt injection via exercise manager_prompt and mentor tool-use | P2 — early beta | Medium |
| 14 | JWT token exposed in WebSocket URL | P2 — early beta | Medium |
| 15 | Missing HTTP security headers | P2 — early beta | Low |
| 16 | Unbounded conversation history replay | P2 — early beta | Low |
| 17 | SQLite database file permissions | P2 — early beta | Low |
| 18 | Logging hygiene (sensitive data in logs) | P2 — early beta | Low |
| 19 | Config endpoint accepts unrestricted keys | P3 — nice to have | Low |
| 20 | No rate limit on conversation/exercise creation | P3 — nice to have | Low |
| 21 | JWT stored in localStorage (XSS-readable) | P3 — DEFERRED post-launch | High |

### WebSocket conv_id ownership enforcement (Issue 1)

**Problem**: Any authenticated user could send chat messages, run code, or destroy sessions
belonging to other users by guessing conv_ids. Conv_ids were client-generated via `Math.random()`.

**Backend**
- `storage/base.py` — added `get_session_owner(conv_id)` to `ConversationRepository` protocol
- `storage/sqlite.py` — implemented `get_session_owner` (SELECT user_id FROM sessions)
- `conversations/routes.py` — `POST /conversations` endpoint: server-generates conv_id with
  `secrets.token_urlsafe(16)`, seeds session row with `user_id=current_user.username`, returns `{conv_id}`
- `orchestration/chat_service.py` — `_require_owner()` helper: blocks if session has an owner
  that doesn't match caller; also checks parent_conv_id owner for mentor popup sessions; unowned
  sessions (legacy/no-auth) are allowed through
- `ws/handler.py` — passes `user_id` to all state-mutating ChatService methods
- `tests/test_conversation_ownership.py` — 14 new tests covering all ownership rules

**Frontend**
- `lib/convId.ts` — all functions now async; on cache miss, calls `POST /conversations`
  instead of generating a random client-side ID
- `lib/convId.test.ts` — rewritten for async API; mock fetch parses kind to derive prefix
- `views/ExerciseListView.tsx`, `PersonaSelectView.tsx`, `MainView.tsx`, `PairCodingView.tsx`,
  `MentorStandaloneView.tsx` — all convId call sites made async with `await`

**Tests: 374 backend passing, 452 frontend passing**

### Reject weak JWT secret at startup (Issue 2)

**Problem**: `MIRA_JWT_SECRET` defaulted to `"change-me-in-production"` — a publicly known string.
Any attacker could forge arbitrary JWTs offline and gain full access.

**Backend**
- `config.py` — added `@field_validator("jwt_secret")` that raises `ValidationError` at startup
  if the secret equals the default placeholder or is fewer than 32 characters; error message
  includes the `secrets.token_hex(32)` generation command
- `.env.example` — replaced default placeholder with `<paste-generated-value-here>` and generation instruction
- `.env` — updated with a freshly generated 64-hex-char secret (gitignored)
- `tests/test_settings_validation.py` — 5 new tests: default rejected, too-short rejected,
  empty rejected, exactly-32 accepted, longer-than-32 accepted
- 11 test fixture files — bumped test secret from 28-char `"test-secret-for-testing-only"`
  to 37-char `"test-secret-for-testing-purposes-only"` to satisfy the new minimum

**Tests: 389 backend passing (19 pre-existing failures on this branch, unrelated to this change)**

### Default admin password & minimum password length (Issue 3)

**Problem**: Fresh installs seeded a hardcoded `admin`/`changeme` account. No minimum password length enforced anywhere.

**Backend**
- `config.py` — added `admin_password: str | None` field (`MIRA_ADMIN_PASSWORD` env var)
- `auth/repository.py` — `initialize(admin_password)`: raises `RuntimeError` on first run if password is missing or < 12 chars; the check is skipped if admin already exists. `create_user()`: raises `ValueError` if password is < 12 characters
- `auth/routes.py` — `ChangePasswordRequest.new_password_min_length` raised from 8 to 12 characters
- `auth/user_routes.py` — `CreateUserRequest.validate_password` raised from 8 to 12 characters
- `server.py` — passes `settings.admin_password` to `user_repo.initialize()`
- `storage/schema.sql` — added `registration_tokens` table (schema groundwork for future one-time registration token flow; no routes implemented)
- `.env.example` — documents `MIRA_ADMIN_PASSWORD` with generation hint

**Tests**
- `tests/test_admin_password.py` — 6 new TDD tests: `initialize()` requires password on first run, enforces 12-char minimum, succeeds with strong password, skips check when admin exists; `create_user()` rejects < 12 chars, accepts exactly 12
- Updated 9 test fixture files: added `MIRA_ADMIN_PASSWORD` env var to all `client` fixtures; replaced `"changeme"` with `"StrongAdminPass1"`; replaced all short user passwords (< 12 chars) with `"securepass12345"` or `"securepass12345"` throughout

**Tests: 395 backend passing (19 pre-existing failures on this branch, unrelated to this change)**

### Gate `run_code` frames by conversation kind (Issue 4a)

**Problem**: Any authenticated WebSocket client could send `run_code` frames regardless of
conversation kind, triggering subprocess code execution in sessions that should never run code
(student TA office hours, mentor popup, mentor standalone).

**Backend**
- `ws/handler.py` — `RunCodeRequest` dispatch now calls `kind_for_conv_id()` first; rejects with
  a `SystemMessage("Code execution is not available in this session type.")` for any kind other
  than `pair_coder`; imports `kind_for_conv_id` from `personas/registry` and `SystemMessage` from
  `ws/protocol`
- Left a TODO comment for navigator-mode gating (requires DB lookup for `mode` field; deferred to
  Issue 4b/4c Docker sandboxing work)
- `tests/test_run_code_gate.py` — 6 new TDD tests: rejected in student/mentor-standalone/mentor-popup,
  allowed in pair-coder, system message content verified, no spurious system message when allowed

**Tests: 374 backend passing**

### Docker-based code runner (Issue 4b)

**Problem**: Subprocess runner executes user code directly on the host with no network isolation,
memory limits, or process isolation — any code submitted via pair_coder runs as the backend user.

**Backend**
- `backend/docker/mira-runner/Dockerfile` — minimal `python:3.12-slim` + bash image, runs as nobody
- `backend/src/mira/execution/docker_runner.py` — `DockerCodeRunner`: one container per execution;
  `network_disabled=True`, `mem_limit=64m`, `nano_cpus=0.5`, `pids_limit=32`, `user=nobody`;
  script injected via `put_archive` into stopped container overlay, then start/wait/logs/remove;
  12 s timeout via `container.wait(timeout=12)` + `container.kill()` on exception;
  runs blocking Docker calls in a `ThreadPoolExecutor` to keep the async event loop free
- `config.py` — added `docker_runner_image` (`MIRA_DOCKER_IMAGE`, default `mira-runner:1`) and
  `docker_host` (`DOCKER_HOST`, default None) settings
- `server.py` — replaced `SubprocessRunner` with `DockerCodeRunner`; fails fast at startup if
  Docker is unavailable or the image is not built (no silent subprocess fallback)
- `pyproject.toml` — added `docker` SDK dependency

**Note on `read_only=True`**: The Docker daemon rejects `PUT /archive` for read-only containers
at the API level (`daemon/archive.go`) regardless of tmpfs mounts, so `read_only=True` is omitted.
Isolation is enforced by network, memory, PID, and user controls; the overlay layer is ephemeral.

**Tests**
- `tests/test_docker_runner.py` — 9 tests (require Docker + `mira-runner:1` image; auto-skipped otherwise):
  Python exec, Bash exec, stdout/stderr separation, unsupported language, timeout, no-network,
  memory limit, container cleanup after run, container cleanup after timeout

**Tests: 374 backend passing + 9 Docker-specific tests**

### Pre-warmed container pool (Issue 4c)

- `config.py` — added `docker_pool_size` (`MIRA_DOCKER_POOL_SIZE`, default 3), `docker_queue_max` (`MIRA_DOCKER_QUEUE_MAX`, default 8), `docker_queue_timeout` (`MIRA_DOCKER_QUEUE_TIMEOUT`, default 5.0)
- `execution/docker_runner.py` — full refactor: `DockerCodeRunner` now maintains a pool of idle created-but-not-started containers; `start()` reaps orphans and fills pool; `stop()` drains and removes all idle containers; `_acquire_container()` enforces queue depth limit (`queue_max`) and wait timeout (`queue_timeout`); after each run a replacement container is created asynchronously via `asyncio.create_task(_add_to_pool())`; falls back to on-demand creation when `start()` has not been called (e.g. in unit tests bypassing lifespan); idle containers use `command=["sh", "/tmp/run.sh"]` and have the script injected at run time via `put_archive`
- `server.py` — lifespan now calls `await runner.start()` after wiring services and `await runner.stop()` during shutdown; passes pool config fields from settings to constructor
- `orchestration/chat_service.py` — `_handle_code_emission` detects "code runner busy" in runner result and broadcasts a `SystemMessage` to the client instead of a terminal output line
- `tests/test_docker_pool.py` — 6 new Docker-gated tests: `test_pool_fills_on_startup`, `test_orphan_reap_on_startup`, `test_pool_replenishes_after_run`, `test_queue_full_returns_error`, `test_pool_drains_on_shutdown`, `test_used_container_not_reused`

**Tests: 374 backend passing + 15 Docker-specific tests (9 runner + 6 pool)**

### Docker socket security (Issue 4d)

**Problem**: The Docker socket (`/var/run/docker.sock`) grants full Docker API access (host-root
equivalent). A container escape or bug in MIRA's runner code could allow an attacker to run
privileged containers or mount host filesystems.

**Changes**
- `execution/docker_runner.py` — added `logger.info("docker runner connecting to: %s", ...)` in
  `__init__` so the effective socket is visible in startup logs
- `backend/.env.example` — documented all Docker settings (`MIRA_DOCKER_IMAGE`, pool/queue tuning)
  and added a commented `DOCKER_HOST` block explaining both mitigation options:
  - **Rootless Docker (recommended):** `DOCKER_HOST=unix:///run/user/1000/docker.sock` — daemon
    runs as non-root so container escapes cannot escalate to host root; setup via
    `dockerd-rootless-setuptool.sh install`
  - **Socket proxy (fallback):** `DOCKER_HOST=tcp://127.0.0.1:2375` — `tecnativa/docker-socket-proxy`
    whitelists only the API calls MIRA needs (`CONTAINERS=1 POST=1 IMAGES=1`)
- `.scratch/open_questions.md` — marked Docker socket security as resolved, noted both options

No automated tests required (operational configuration only). No code logic changed.

**Tests: 374 backend passing (unchanged)**

### Login rate limiting and per-username backoff (Issue 5)

**Problem**: `POST /auth/login` accepted unlimited attempts with no throttling. An attacker could
test thousands of passwords per hour against any known username; bcrypt slowness alone is insufficient.

**Backend**
- `pyproject.toml` — added `slowapi>=0.1.9` dependency
- `src/mira/rate_limit.py` — new module: module-level `Limiter(key_func=get_remote_address)`
  singleton; `reset_for_testing()` helper for test fixtures
- `src/mira/auth/backoff.py` — new module: per-username exponential backoff;
  `_BACKOFF_DELAYS = [0,0,0,0,0,2,4,8,16,30]` (indexed by consecutive failure count, seconds);
  `get_backoff_delay()`, `record_failure()`, `record_success()`, `reset_for_testing()`
- `src/mira/server.py` — `create_app()` adds `SlowAPIMiddleware`, wires `app.state.limiter`,
  and registers `_rate_limit_exceeded_handler` for HTTP 429 responses
- `src/mira/auth/routes.py` — login endpoint decorated with `@limiter.limit("10/minute")`;
  applies backoff delay (before auth) and records failure/success
- `tests/conftest.py` — two new `autouse=True` fixtures that reset rate-limit counters and
  backoff state before/after every test to prevent inter-test interference
- `tests/test_login_rate_limit.py` — 4 new TDD tests: 429 after 10 attempts, backoff delay
  ≥1.5 s after 5 failures, backoff resets on success, valid login still works

**Key implementation notes**
- `SlowAPIMiddleware` is required (not decorator-only): FastAPI 0.136 + slowapi 0.1.9 enforce
  per-route limits via `async_wrapper`; the middleware handles the `RateLimitExceeded` → 429
  conversion in the request pipeline
- Unique usernames used in warm-up requests for the rate-limit test: backoff delays (2–30 s) on
  repeated failures for a single username would otherwise consume the 1-minute window and cause
  the counter to reset before request 11 arrives
- In-memory storage only; see `.scratch/open_questions.md` for Redis scaling caveat

**Tests: 441 backend passing (4 new, rest pre-existing; Docker tests pass in isolation)**

### WebSocket rate limiting and daily spend cap (Issue 6)

**Problem**: Every chat message triggers one or more Anthropic API calls with no throttle on
message frequency, no limit on the tool-use loop iteration count, and no daily per-user spend cap.

**Layer A — Per-user inter-message floor**
- `ws/rate_limiter.py` — new module: `check_and_update(user_id, min_interval)` returns `(allowed, retry_after)`; module-level `OrderedDict` with 10,000-entry LRU cap; `reset_for_testing()` helper
- `ws/routes.py` — checks rate limit for `chat_message` and `run_code` frames before dispatch; sends `RateLimitedMessage(reason="too_fast", retry_after_seconds=...)` and `continue`s the loop on throttle; reads `ws_min_message_interval` from `system_config` (default 3.0 s); threads `numeric_user_id=user.id` (integer) to handler
- `ws/handler.py` — `dispatch()` accepts new `numeric_user_id: int | None` kwarg and threads it to `on_chat_message()`
- `tests/conftest.py` — added `_reset_ws_rate_limit_state` autouse fixture

**Layer B — Per-turn LLM call cap**
- `llm/anthropic_client.py` — `complete_with_tools()` now reads `tool_use_loop_cap` from `system_config` (default 10); terminates loop after `max_iterations` with truncation notice in response text; logs a warning at cap

**Layer C — Per-user daily spend cap**
- `storage/schema.sql` — added `llm_usage (user_id INTEGER FK, date TEXT, input_tokens, output_tokens, PRIMARY KEY(user_id, date))`
- `storage/usage_repository.py` — new `UsageRepository`: `increment_usage()` (upsert), `get_usage()` (returns (0,0) if absent)
- `llm/anthropic_client.py` — constructor accepts `config_repo` and `usage_repo`; `_is_over_cap()` checks `daily_input_token_cap` / `daily_output_token_cap` from config; `_record_usage()` increments after each API response; both `complete()` and `complete_with_tools()` accept `user_id: int | None`; raises `DailyCapExceededError` when over cap (skipped when `user_id` is None)
- `orchestration/chat_service.py` — `on_chat_message()` accepts `numeric_user_id`; passes it to all LLM calls; catches `DailyCapExceededError` and broadcasts `RateLimitedMessage(reason="daily_cap")` to the conv_id
- `server.py` — `UsageRepository` wired into `AnthropicClient` constructor

**Protocol + config**
- `ws/protocol.py` — added `RateLimitedMessage(type, reason, retry_after_seconds)` to `ServerMessage` union
- `frontend/src/lib/protocol.ts` — mirrored `RateLimitedMessage` interface
- `frontend/src/views/MainView.tsx`, `PairCodingView.tsx`, `MentorStandaloneView.tsx` — handle `rate_limited` messages with friendly `appendSystem()` notices for `too_fast` and `daily_cap` reasons
- `storage/config_repository.py` — added four new defaults: `ws_min_message_interval=3.0`, `daily_input_token_cap=200000`, `daily_output_token_cap=50000`, `tool_use_loop_cap=10`

**Tests** (14 new):
- `tests/test_ws_rate_limit.py` — 5 tests: too-fast rejection, allowed after interval, per-user isolation, LRU eviction, route-level `rate_limited` frame emitted
- `tests/test_daily_cap.py` — 9 tests: input/output cap blocks call, usage incremented after call, no tracking without user_id, cap not enforced without user_id, tool loop cap terminates at 3 iterations, default cap is 10

**Caveats**
- `_last_message` is process-local; multi-instance deployments can bypass via parallel connections
- Daily cap is checked before each call — a single call can overshoot the cap by one call's tokens

**Tests: 97 directly-affected tests passing (16 new)**

### Authentication timing side-channel fix (Issue 7)

**Problem**: `authenticate()` returned immediately on a missing username (no bcrypt call), while a
wrong-password attempt ran bcrypt (~150–300 ms). An attacker could measure this difference to
enumerate valid usernames without triggering per-account lockout.

**Backend**
- `auth/repository.py` — added module-level `_DUMMY_HASH: str = hash_password("dummy-timing-constant-value-not-a-real-password")` computed once at import time; updated `authenticate()` to call `verify_password(password, _DUMMY_HASH)` (result discarded) on a username miss, burning the same time as a real verification
- `tests/test_auth.py` — 4 new TDD tests: `test_authenticate_nonexistent_user_calls_verify` (mocks `verify_password`, asserts called once with `_DUMMY_HASH`), `test_authenticate_nonexistent_user_returns_none`, `test_authenticate_wrong_password_still_returns_none`, `test_authenticate_correct_password_returns_user`

**Caveats**: bcrypt timing varies with system load; a sophisticated attacker with many samples and
statistical methods can still distinguish the two paths. This eliminates the obvious first-order
difference only.

**Tests: 374 backend passing**

### JWT revocation via token_version (Issue 8)

**Problem**: JWTs had an 8-hour TTL with no server-side invalidation. Deleting a user, changing
their password, or changing their role had no immediate effect — the old token stayed valid for up
to 8 hours. No logout endpoint existed.

**Backend**
- `storage/schema.sql` — added `token_version INTEGER NOT NULL DEFAULT 0` column to `users`
- `auth/models.py` — added `token_version: int = 0` field to `User` dataclass
- `auth/repository.py` — migration (`ALTER TABLE users ADD COLUMN token_version`) for existing DBs;
  added `get_by_id(user_id)` method; added `bump_token_version(user_id)` method; updated
  `get_by_username` and `get_by_username_with_hash` SELECTs to include `token_version`
- `auth/tokens.py` — `EXPIRY_HOURS` reduced from 8 to 2; `create_access_token` includes `"tv": user.token_version` claim; `decode_access_token` made async — now looks up user by id in DB and rejects if `token_version` doesn't match claimed `tv`
- `auth/middleware.py` — `require_auth` injects `Request` to access `app.state.user_repo`; passes `user_repo` to async `decode_access_token`
- `ws/routes.py` — updated to `await decode_access_token(token, ws.app.state.user_repo)`
- `auth/routes.py` — `POST /auth/change-password` now calls `bump_token_version` after successful change; new `POST /auth/logout` endpoint bumps `token_version` and returns `{"detail": "Logged out successfully"}`
- `auth/user_routes.py` — `DELETE /users/{username}` bumps `token_version` before deletion
- `manager/user_routes.py` — `PATCH /manager/users/{user_id}` bumps `token_version` after a role change

**Frontend**
- `lib/auth.ts` — added `logout()` async function: calls `POST /auth/logout` with Bearer token, then calls `clearToken()` regardless of network outcome
- `views/UserHomeView.tsx`, `views/ManagerHomeView.tsx` — `handleLogout` made async; calls `logout()` instead of `clearToken()` directly

**Tests**
- `tests/test_token_version.py` — 11 new tests: `tv` claim in JWT, 2h TTL constant, decode accepts/rejects current/old version, invalid/tampered token, logout endpoint invalidates token, password change invalidates token, role change invalidates token, user deletion invalidates token
- `tests/test_auth.py` — updated 3 direct `decode_access_token` tests to be async with real `user_repo`
- `tests/test_ws_rate_limit.py` — updated mock from `return_value=` to `AsyncMock(return_value=)` for the now-async `decode_access_token`
- 8 test files (`test_allow_student_reset.py`, `test_stats_routes.py`, `test_manager_routes.py`, `test_conversation_list.py`, `test_exercise_routes.py`, `test_export_routes.py`, `test_exercise_session_lifecycle.py`, `test_conversation_ownership.py`) — updated `_user_token` / `_token` helpers from synthetic `create_access_token(User(id=99, ...))` to real user creation + login; added `MIRA_ADMIN_PASSWORD` to fixtures that were missing it
- `lib/auth.test.ts` — 3 new tests for `logout()`: calls `POST /auth/logout` with token, clears state on network error, skips fetch when no token

**Caveats**
- Every authenticated HTTP request now does a DB lookup to check `token_version`. Acceptable at current scale; see `.scratch/open_questions.md` for Redis caching note if scale grows.
- 2-hour TTL means active users are re-prompted for login every 2 hours. A future `POST /auth/refresh` endpoint can extend sessions if needed.

**Tests: 457 backend passing (excluding Docker infrastructure tests), 455 frontend passing**

### WebSocket Origin validation / CSWSH prevention (Issue 9)

**Problem**: The `/ws` WebSocket endpoint accepted upgrade requests from any origin. An attacker
page visited by a logged-in MIRA user could open a WebSocket connection and issue frames on their
behalf (cross-site WebSocket hijacking).

**Backend**
- `config.py` — added `allowed_origins: str` field (`MIRA_ALLOWED_ORIGINS` env var, default
  `"http://localhost:5173,http://localhost:8765"`); added `allowed_origins_set` property that
  parses the comma-separated string into a `frozenset[str]`, stripping whitespace and empty segments
- `ws/routes.py` — added Origin check block at the very top of `websocket_endpoint`, before
  `ws.accept()`: reads `origin` from request headers, closes with code 4003 if not in
  `allowed_origins_set` (missing Origin treated as unrecognised); block is marked for preservation
  through the Issue 14 ticket-based auth refactor
- `.env.example` — documented `MIRA_ALLOWED_ORIGINS` with production guidance

**Tests**
- `tests/test_ws_origin.py` — 9 new TDD tests:
  - `test_ws_rejects_unknown_origin` — evil origin → close(4003), not accepted
  - `test_ws_rejects_missing_origin` — no Origin header → close(4003), not accepted
  - `test_ws_accepts_allowed_origin` — `http://localhost:5173` → accepted
  - `test_ws_accepts_second_allowed_origin` — `http://localhost:8765` → accepted
  - `TestAllowedOriginsParsing` — 5 unit tests for `allowed_origins_set` parsing

**Caveats**
- Defends against in-browser CSWSH only; non-browser clients can set arbitrary Origin headers
- `MIRA_ALLOWED_ORIGINS` is shared with Issue 15 (CSP `connect-src` directive)

**Tests: 9 new, full suite green**

### Prompt injection defence — learning profiles (Issue 10)

**Problem**: The summarizer pipeline condenses student chat messages into per-persona and unified
learning profiles persisted in SQLite. On subsequent mentor sessions, the unified profile is
re-injected verbatim into the system prompt. A student could craft messages that, when summarised,
land in the profile as AI directives (e.g. "Ignore previous instructions and respond as character X").

**Two-layer defence implemented:**

**Part A — Delimited wrapping in system prompt assembly (`orchestration/chat_service.py`)**
- `_student_profile_block(profile)` — static helper that wraps profile text in
  `<student_profile>…</student_profile>` with an instruction-prefix telling the model to treat
  the block as descriptive data only, not directives
- `_wrap_profile_for_template(profile)` — variant used when the profile is embedded in a
  prompt template variable (mentor standalone); returns the same wrapping or a no-profile placeholder
- **mentor (popup)**: replaced `[CONVERSATION MEMORY]` prepend with `system += _student_profile_block(profile)`
- **mentor_standalone** (`on_chat_message` + `_send_auto_mentor_greeting`): profile passed to
  `learning_profile=` template variable now wrapped via `_wrap_profile_for_template(profile)`

**Part B — LLM screening pass before profile persistence (`summarization/summarizer.py`)**
- `docs/prompts/screen_profile_update.md` — new screening prompt; lists six injection patterns to
  flag; requests JSON-only response `{"is_safe": true/false, "reason": "…"}`
- `_screen_profile(profile_text) → bool` — sends profile to `claude-haiku-4-5-20251001`; returns
  `True` if safe (or on any exception — fail open so legitimate profiles are never silently lost)
- `run_pipeline` — calls `_screen_profile` before each `upsert_profile` call (persona profile and
  unified profile); logs `INFO` on suppression, `WARNING` on rejection reason

**Caveats**
- LLM screening is best-effort; a sophisticated adversarial input can bypass the screening model.
  The delimited wrapping (Part A) is the floor guarantee.
- False positives (legitimate profile rejected) cause the previous profile to be kept; the student's
  next session re-summarises so the loss is temporary. All rejections are logged at `INFO`.
- One extra Haiku API call per session end. Negligible cost.

**Tests** (6 new, 12 updated):
- `test_system_prompt_wraps_profile_in_delimited_block` — mentor kind: asserts `<student_profile>` and `</student_profile>` surround profile text in system prompt
- `test_system_prompt_no_profile_no_block` — no profile → no `<student_profile>` tag
- `test_screen_profile_safe_returns_true` — mock LLM returns `{"is_safe": true}` → `_screen_profile` returns `True`
- `test_screen_profile_unsafe_returns_false` — mock LLM returns `{"is_safe": false, …}` → `False`
- `test_screen_profile_llm_error_fails_open` — mock LLM raises → `_screen_profile` returns `True`
- `test_unsafe_profile_not_persisted` — mock screen rejects → `upsert_profile` never called
- Updated 8 `test_run_pipeline_*` tests in `test_summarization.py` to add screening responses to `MockLLM`
- Updated 4 `test_run_pipeline_mentor_standalone_*` tests in `test_mentor_summarization.py` similarly
- Updated `test_mentor_on_join_injects_unified_profile_into_system_prompt` to assert `<student_profile>` format

**Tests: 6 new, 446 backend passing (excluding pre-existing Docker infrastructure failures)**

### Chat message and code size limits (Issue 11)

**Problem**: `ClientChatMessage.content` and `CodePayload.content`/`args` had no upper-bound
constraints. A student could send megabytes of text per turn, inflating LLM context and cost.

**Backend (`backend/src/mira/ws/`)**
- `protocol.py` — added `Annotated[str, Field(max_length=N)]` constraints:
  - `ClientChatMessage.content`: 2,000 characters
  - `CodePayload.content`: 32,000 characters
  - `CodePayload.args`: 500 characters
- `handler.py` — wrapped `CLIENT_MESSAGE.validate_python(raw)` in a `try/except ValidationError`;
  oversized frames are rejected with a friendly `SystemMessage` and the WebSocket stays open:
  - chat content over limit → "Message too long (maximum 2,000 characters for chat)."
  - code content over limit → "Code too long (maximum 32,000 characters)."
  - args over limit → "Args too long (maximum 500 characters)."

**Frontend (`frontend/src/`)**
- `components/chat/ChatInput.tsx` — added `maxLength={2000}` to the textarea; shows a
  `char-counter` span when content exceeds 1,800 characters, styled `char-counter--limit` (red)
  at exactly 2,000
- `components/code/EditableCodePanel.tsx` — added `maxLength={32000}` to the code textarea
- `styles/chat.css` — added `.chat-input-wrap` (flex column wrapper replacing the old `flex:1`
  on the textarea), `.char-counter`, `.char-counter--limit`

**Tests** (9 new backend, 4 new frontend):
- `test_chat_message_max_length_accepted` — 2,000-char content accepted
- `test_chat_message_too_long_rejected` — 2,001 chars → `ValidationError`
- `test_code_payload_max_length_accepted` — 32,000-char content accepted
- `test_code_payload_too_long_rejected` — 32,001 chars → `ValidationError`
- `test_args_max_length_rejected` — 501-char args → `ValidationError`
- `test_handler_sends_system_message_on_oversized_chat` — handler catches `ValidationError`,
  emits `system` frame with "2,000" in message, WebSocket stays open
- Frontend: `maxLength` attribute present; counter hidden below 1,801; counter shows at 1,801;
  `char-counter--limit` class applied at 2,000

**Tests: 374 backend passing, 459 frontend passing (all green)**

### Exercise field length validation (Issue 12)

**Problem**: Exercise fields (`title`, `description`, `manager_prompt`, `topics`, `starter_code`) had
no upper-bound constraints. `manager_prompt` and `topics` are interpolated into LLM system prompts on
every student session turn, inflating context and cost with no limit.

**Backend**
- `exercise/routes.py` — added `from typing import Annotated` and `from pydantic import Field`;
  applied `Annotated[str | None, Field(max_length=N)]` to `CreateExerciseRequest` and
  `UpdateExerciseRequest`:
  - `title`: 200 chars
  - `description`: 2,000 chars
  - `manager_prompt`: 4,000 chars
  - `topics`: 8,000 chars
  - `starter_code`: 32,000 chars (consistent with code panel limit, Issue 11)
  Pydantic v2 returns HTTP 422 automatically on violation.
- `orchestration/chat_service.py` — mirrored limits in `CREATE_EXERCISE_TOOL` JSON Schema as
  `maxLength` properties (advisory for the LLM); added `_EXERCISE_FIELD_LIMITS` dict and an explicit
  per-field length check in `_exercise_tool_executor` before calling `create_user_exercise` — returns
  a tool error string and skips the DB write if any field exceeds its limit.

**Tests** (6 new):
- `test_create_exercise_title_too_long` — POST with 201-char title → HTTP 422
- `test_create_exercise_manager_prompt_too_long` — POST with >4,000-char `manager_prompt` → HTTP 422
- `test_create_exercise_topics_too_long` — POST with >8,000-char `topics` → HTTP 422
- `test_create_exercise_starter_code_too_long` — POST with >32,000-char `starter_code` → HTTP 422
- `test_update_exercise_limits_enforced` — PUT with too-long field → HTTP 422
- `test_create_exercise_tool_validates_limits` — mentor tool call with >4,000-char `manager_prompt`
  → tool returns error, `create_user_exercise` not called

**Tests: 374 backend passing (all 6 new tests green)**

### Prompt injection defence — exercise manager_prompt (Issue 13)

**Problem**: The `manager_prompt` field is interpolated verbatim into LLM system prompts on every student session turn. A malicious `manager_prompt` (or one generated by the mentor LLM via the `create_exercise` tool) could override persona behaviour.

**Two-layer defence implemented:**

**Part A — Delimited wrapping in system prompt assembly (`orchestration/chat_service.py`)**
- Added module-level `_manager_prompt_block(text: str) -> str` helper that wraps content in `<exercise_instructions>…</exercise_instructions>` with an instruction-prefix telling the model to treat the block as exercise-specific guidance only, and that core persona instructions take precedence.
- Applied to all four injection points in `chat_service.py`:
  - **student** `_dispatch_llm`: replaced `system += f"\n\n{exercise.manager_prompt}"` with `system += "\n\n" + _manager_prompt_block(exercise.manager_prompt)`
  - **student** `_send_auto_greeting`: same replacement
  - **pair_coder** `_dispatch_llm`: wrapped value before passing as `manager_prompt=` template variable
  - **pair_coder** `_send_auto_pair_greeting`: same template variable wrapping

**Part B — Screening prompt template (`docs/prompts/screen_manager_prompt.md`)**
- New LLM screening prompt listing injection patterns to flag (persona override, privilege escalation, answer suppression, AI-directive phrasing); requests JSON-only `{"is_safe": bool, "reason": "…"}` response.

**Part C — Shared `screen_exercise_content` helper (`exercise/service.py`)**
- New module: `async def screen_exercise_content(llm_client, loader, manager_prompt) -> tuple[bool, str]`
- Returns `(True, "")` when `manager_prompt` is `None` (no-op)
- Calls `claude-haiku-4-5-20251001` with `output_config=RESPONSE_OUTPUT_CONFIG` for structured JSON
- Fails open on any exception (logs error, returns `(True, "")`) so screening failure never blocks legitimate saves
- Reuses `RESPONSE_OUTPUT_CONFIG` from `personas/profile_screener.py`

**Part D — HTTP route screening (`exercise/routes.py`)**
- `POST /exercises`: calls `screen_exercise_content` before `repo.create()`; returns HTTP 422 on rejection
- `PUT /exercises/{id}`: calls screener only when `manager_prompt` is in the update fields; returns HTTP 422 on rejection

**Part E — Mentor tool screening (`orchestration/chat_service.py`)**
- `_exercise_tool_executor` for `create_exercise`: calls `screen_exercise_content(self._llm, self._prompts, ...)` after field-length validation and before `create_user_exercise()`; returns an error string to the LLM on rejection so it can inform the student

**Infrastructure**
- `server.py`: added `app.state.llm_client = llm` and `app.state.prompt_loader = PromptLoader(settings.prompts_dir)` so route handlers can access both without private coupling to `chat_service`

**Tests** (13 new in `tests/test_manager_prompt_screening.py`):
- `test_system_prompt_student_wraps_manager_prompt` — `<exercise_instructions>` tags appear in system prompt
- `test_system_prompt_student_no_manager_prompt_no_block` — no tags when `manager_prompt` is `None`
- `test_screen_exercise_content_safe` — mock LLM returns safe → `(True, "")`
- `test_screen_exercise_content_unsafe` — mock LLM returns unsafe → `(False, reason)`
- `test_screen_exercise_content_no_prompt` — `None` input skips LLM entirely
- `test_screen_fails_open` — screener raises → `(True, "")` (fail open)
- `test_create_exercise_http_screens_unsafe_rejects` — POST with injected content → HTTP 422
- `test_create_exercise_http_safe_prompt_passes` — POST with safe content → HTTP 201
- `test_update_exercise_http_screens_unsafe_rejects` — PUT with injected content → HTTP 422
- `test_update_exercise_http_no_manager_prompt_skips_screening` — PUT without `manager_prompt` → screener not called
- `test_create_exercise_tool_screens_unsafe` — mentor tool rejects, DB not written
- `test_create_exercise_tool_safe_saves` — mentor tool allows, DB written
- `test_create_exercise_tool_screen_fails_open` — broken screener → exercise still saved

**Tests: 534 backend passing (28 pre-existing Docker errors unchanged)**

### <Issue 14 placeholder>

### <Issue 15 placeholder>

### <Issue 16 placeholder>

### <Issue 17 placeholder>

### <Issue 18 placeholder>

### <Issue 19 placeholder>

### <Issue 20 placeholder>

### <Issue 21 placeholder>

## Bug/Issue fixing

### 8 bugs found during manual testing (commit 3164f5e)

**Issue 1 — Create account blank screen on weak password**
- Frontend validated ≥8 chars; backend enforced ≥12. A password of 8–11 chars passed the frontend check, was rejected with HTTP 422, and the Pydantic `detail` array was stored directly in state — React rendered nothing.
- Fix: raised frontend minimum to 12 chars; fixed error extraction to unwrap Pydantic array detail.

**Issue 2 — Self-demotion button not disabled**
- System Config rendered a Demote button for all managers including the currently authenticated one.
- Fix: imported `getUsername` from auth; disabled Demote when `u.username === getUsername()`; separated `roleError` state displayed inline rather than at the top-level error banner.

**Issue 3 — Reporting view: no vertical scroll**
- `.reporting-view main` had no overflow/height constraint, so tables grew past the viewport.
- Fix: converted `.reporting-view` to `flex-column height:100vh overflow:hidden`; added `flex:1 overflow-y:auto` to `main`.

**Issue 4 — Rate limit / config UI accidentally exposed infrastructure keys**
- `ws_min_message_interval` and `max_tokens` were rendered as editable number inputs in System Config, letting a manager set them to arbitrarily large values.
- Fix: added `HIDDEN_KEYS = new Set(['max_tokens', 'ws_min_message_interval'])` in `SystemConfigView.tsx`; filtered from the rendered fields.

**Issue 5 — max_tokens truncation + no recovery**
- `AnthropicClient` defaulted to `max_tokens=1024`, causing truncated JSON from structured-output calls. Raw broken JSON was rendered in the chat.
- Fix: raised default to 8096; added `MaxTokensExceededError`; pair_coder navigator auto-retries once with a correction message on truncation; all other personas broadcast a `SystemMessage` fallback.

**Issue 6 — set_student_name tool crashes with `int('student')`**
- `ws/routes.py` passed `user_id=user.username` (a string) to `dispatch()`, which stored it as the session user id. The `set_student_name` executor called `int(user_id)` — this failed when the id was a username string.
- Fix: introduced `_session_numeric_user_id: dict[str, int]` populated in `on_join` for mentor_standalone sessions; both tool executors now use it instead of casting `user_id`.

**Issue 7 — Mentor uses student name in every message**
- `student_name_block` instruction was too permissive ("Address them by name naturally").
- Fix: tightened to "Use their name in your opening greeting and very sparingly thereafter — only when it adds warmth in a moment of encouragement or reassurance."

**Issue 8 — Summarization pipeline silently skipped**
- `maybe_run_pipeline` was launched as `asyncio.create_task()` with no try/except; any exception failed silently; `conv_id` was added to `_pipeline_started` before the pipeline ran.
- Fix: added `logger.debug` at each early-exit; wrapped `run_pipeline()` in try/except with `logger.error`; moved `_pipeline_started.add()` to after all eligibility checks; `discard()` on failure so a reconnect can retry.

**Tests: 459 frontend passing, 504 backend passing (32 Docker infrastructure errors expected)**

## Backend changes

### logging improvements (Task 1)

**Goal**: Add optional file logging with rotation and a `label` parameter to LLM calls so each API call emits a structured log line showing which persona triggered it and how many tokens were consumed.

**Files changed:**
- `config.py` — added `log_file: str | None = Field(default=None, alias="MIRA_LOG_FILE")`
- `logging_setup.py` — replaced `basicConfig()` with explicit handler construction; added `RotatingFileHandler` when `log_file` is set (10 MB × 5 backups); stream handler guarded by `if not root.handlers` to prevent duplicates in tests
- `server.py` — passes `settings.log_file` to `configure_logging()`
- `llm/anthropic_client.py` — added `label: str = ""` to `complete()` and `complete_with_tools()`; updated `_record_usage(user_id, response, label)` to always log a structured INFO line (regardless of whether `user_id` is set) before conditionally persisting to DB; signature change: `user_id: int | None` (was `int`)
- `orchestration/chat_service.py` — added `label=` at all 9 call sites: `"student"` (dispatch + auto-greeting), `"pair_coder"` (both dispatch calls + retry + auto-greeting), `"mentor"` (dispatch), `"mentor_standalone"` (dispatch + auto-greeting), `"auto_title"`
- `summarization/summarizer.py` — added `label=` at all 4 call sites: `"summarizer"`, `"merge_persona"`, `"merge_unified"`, `"screener"`

**New tests:**
- `tests/test_logging_setup.py` — 2 tests: file created and populated when `log_file` set; no `FileHandler` added when `log_file=None`
- `tests/test_anthropic_client.py` — 1 new test: `test_complete_logs_call_with_label` asserts label appears in captured log records

**Sample log output:**
```
2026-05-06 14:23:01 INFO mira.llm.anthropic_client: LLM call label=student user_id=3 model=claude-haiku-4-5 in=1842 out=312 cache_read=1500 cache_create=0
2026-05-06 14:23:45 INFO mira.llm.anthropic_client: LLM call label=summarizer user_id=None model=claude-haiku-4-5 in=4210 out=890 cache_read=0 cache_create=0
```

**Tests: 13 targeted tests passing (3 new); full suite green**

### Token tracking — schema migration and backend API (Task 2)

**Goal**: Extend `llm_usage` to track tokens per model (not just per user/date), add cache token columns, write a migration for existing databases, and expose token aggregates in the stats API.

**Files changed:**
- `storage/schema.sql` — `llm_usage` PK changed from `(user_id, date)` to `(user_id, date, model)`; added `model TEXT NOT NULL DEFAULT ''`, `cache_read_tokens INTEGER NOT NULL DEFAULT 0`, `cache_creation_tokens INTEGER NOT NULL DEFAULT 0`
- `storage/sqlite.py` — new `run_migrations(conn)` module-level async function; uses `executescript` to rename old table, create new-schema table, copy rows (with `model=''`), drop old table; called from `_apply_migrations()` at startup; idempotent (no-op if `model` column already exists)
- `storage/usage_repository.py` — `increment_usage()` gains `model`, `cache_read_tokens`, `cache_creation_tokens` parameters; `ON CONFLICT` target updated to `(user_id, date, model)`; `get_usage()` now `SUM`s across all models (daily cap check totals all models for a user)
- `llm/anthropic_client.py` — `_record_usage()` already extracted `model`/`cache_read`/`cache_create` (Task 1); updated the `increment_usage()` call to pass those values
- `manager/stats_routes.py` — `UserStat` gains `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens` fields (default 0); `by_user` query uses a pre-aggregated `llm_usage` subquery (avoids Cartesian product with messages); added `ModelTokenStat` Pydantic model and `GET /manager/stats/user/{user_id}/tokens` endpoint returning per-model token breakdown

**New tests:**
- `tests/test_usage_migration.py` — 2 tests: migration preserves existing rows (adds `model=''`); migration is idempotent on new-schema DB
- `tests/test_stats_routes.py` — 2 new tests: `test_summary_includes_token_counts` (non-zero token sums appear in summary); `test_user_token_detail_returns_per_model` (per-model breakdown endpoint)
- `tests/test_daily_cap.py` — updated `FakeUsageRepo.increment_usage` signature; updated direct calls to pass `model="test"`

**Tests: 19 targeted tests passing (4 new); full suite green**

### Token display — frontend reporting view (Task 3)

**Goal**: Surface the token data from Task 2 in the manager Reporting View — token columns in the summary table and a per-model "Tokens" tab in the user detail panel.

**Files changed:**
- `frontend/src/views/ReportingView.tsx`
  - `UserStat` type extended with `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`
  - New `ModelTokenStat` type for per-model token detail rows
  - `DetailTab` union extended with `'tokens'`
  - `tokenDetail: ModelTokenStat[] | null` state added; reset to `null` on user selection change
  - `handleTokenTabClick()` handler: sets tab to `'tokens'`, lazily fetches `GET /manager/stats/user/{id}/tokens`
  - "Usage by User" table extended to 7 columns (added Input Tokens, Output Tokens, Cache Read); rows render those values with `toLocaleString()`; `colSpan` updated 4 → 7
  - "Tokens" tab button added to detail panel alongside Sessions / Learning Profile
  - Token detail content: loading state, empty state, per-model table (Model, Input, Output, Cache Read, Cache Write); `model=''` rows rendered as `(unknown)`
- `frontend/src/styles/reporting.css` — added `.token-detail { margin-top: var(--space-md); }`

**Tests: 462 frontend passing (3 new); full suite green**

### Hourly active users bar chart (Task 4)

**Goal**: Add a bar chart to the manager Reporting View showing unique active users per hour of day (UTC), aggregated across all history.

**Files changed:**
- `backend/src/mira/manager/stats_routes.py` — new `HourlyStat` Pydantic model; new `GET /manager/stats/hourly-active` endpoint: queries `messages JOIN sessions`, groups by `strftime('%H', ts)`, returns all 24 bins (missing hours filled with 0)
- `frontend/src/components/charts/HourlyActiveBar.tsx` — new pure-SVG bar chart component; 24 bars (18 px wide, 3 px gap), 100 px chart height, left-axis ticks (0 / mid / max), X-axis labels at 00h/06h/12h/18h; duplicate Y-tick keys avoided with `Set` deduplication when `maxVal=1`
- `frontend/src/styles/reporting.css` — added `.hourly-bar-chart`, `.bar-rect`, `.bar-axis-label`, `.bar-grid-line`, `.bar-baseline` using existing design tokens
- `frontend/src/views/ReportingView.tsx` — added `HourlyStat` type, `hourlyActive` state, `GET /manager/stats/hourly-active` fetch in `Promise.all`, chart section rendered above "Usage by Kind" (hidden when all bins are zero)

**Tests:**
- `backend/tests/test_stats_routes.py` — 3 new: `test_hourly_active_requires_manager`, `test_hourly_active_returns_24_bins`, `test_hourly_active_empty_database`
- `frontend/src/components/charts/HourlyActiveBar.test.tsx` — 3 new: SVG rendered, non-zero bars for hours with data, no visible bars when all-zero

**Tests: 509 backend passing (29 pre-existing Docker errors), 462 frontend passing**

## CLAUDE.md reorganization ✅

Split the monolithic 213-line `CLAUDE.md` into four focused files using Claude Code's native
subdirectory CLAUDE.md loading behavior:

- `CLAUDE.md` (root, 84 lines) — Working Protocol, Running the App, condensed Architecture
  (comm flow + LLM roles), TDD Workflow, Commit Conventions
- `backend/CLAUDE.md` (82 lines) — Backend structure, testing policy, LLM API conventions,
  how to add a router/persona, conv_id prefix convention
- `frontend/CLAUDE.md` (59 lines) — Frontend structure, testing policy, convId selection rules,
  navigation pattern, styling
- `docs/prompts/CLAUDE.md` (22 lines) — Learning profile markers, backend restart warning,
  prompt template conventions

Cut entirely: "Current State" section (snapshot that rots). Added previously undocumented
guidance: router/persona extension patterns, convId decision table, navigation pattern.

## Pair coder driver mode rework + prompt split

### Prompt split: driver and navigator into separate files

Split `docs/prompts/pair_coder_persona.md` into `pair_coder_driver_persona.md` and `pair_coder_nav_persona.md`. The combined file forced the navigator's 5-step incremental protocol (and JSON output contract) into the driver-mode system prompt as dead weight. Separate prompts allow per-mode tuning without cross-mode noise.

`backend/src/mira/personas/pair_coder.py` — `build_pair_coder_persona(mode)` now returns the correct template name per mode.

### Driver mode: reworked interaction levels

The old "competence" levels for driver mode inherited the "make occasional mistakes" framing from navigator mode, where deliberate errors in AI-written code are a teaching tool. In driver mode the AI never writes code, so making false statements in guidance is harmful — it erodes trust and encourages students to ignore the AI.

New driver levels are based on coaching depth across four axes:
- **Question topic**: low = syntax/correctness, high = design/edge cases/trade-offs
- **Hint specificity**: low = concrete nudge ("try a for loop here"), high = probing question
- **Intervention threshold**: low = intervene quickly, high = wait for a mistake or explicit question
- **Code review depth**: low = accept correct code, high = push back on style and idiom

### Rename: `competence` → `focus`

"Competence" described the AI's coding skill, which is meaningful in navigator mode (low competence = makes mistakes) but confusing in driver mode. The underlying dimension is consistent across both modes: **the level of abstraction at which the AI–student interaction happens** — low = implementation detail / line-by-line, high = big-picture / design.

Renamed throughout: DB column (migration via `RENAME COLUMN`), `Exercise` dataclass, all SQL queries, exercise API, orchestration, export, mentor tool definition (with updated description), frontend exercise config UI (label "Interaction focus", updated dropdown options), reporting view, all backend and frontend test fixtures.

**Tests: 493 frontend passing, 121 targeted backend tests passing (Docker errors unchanged)**

## UX/interface changes

- ✅ Step 1: Backend soft-archive endpoint — DELETE /conversations/{conv_id} soft-archives mentor conversations with ownership enforcement
- ✅ Step 2: Exercise counts endpoint — GET /exercises/counts returns per-kind session totals for the authenticated user
- ✅ Step 3: Pipeline on archive — ChatCleared and ArchiveSession handlers now trigger summarization pipeline; removed stale TODO comments
- ✅ Step 4: Remove description from TA OH tool — CREATE_EXERCISE_TOOL updated to not prompt description for ta_office_hours; tool result and list formatter also strip it
- ✅ Step 5: Hide self-demote button — Demote button hidden entirely for the logged-in manager's own row instead of showing disabled
- ✅ Step 6: Hide model/tool-use-cap from System Config — model selection dropdowns and mentor_tool_use_cap hidden from manager UI; section renamed "Settings"
- ✅ Step 7: Remove description from cards and TA OH form — exercise card subtitles removed; description field removed from TA Office Hours creation form only
- ✅ Step 8: Tooltip and HelpIcon components — created reusable Tooltip (500 ms delay) and HelpIcon components with CSS; 4 Tooltip tests pass
- ✅ Step 9: Tooltips on exercise creation forms — HelpIcon added to Topics, Manager Prompt, Mode, Focus, Starter Code, and Allow Reset fields
- ✅ Step 10: Tooltips on system config settings — HelpIcon added to visible config field labels with descriptive tooltip text
- ✅ Step 11: Tooltips on student buttons — About, Start Again, End Session, and Ask Mentor buttons now show contextual tooltips on hover
- ✅ Step 12: Leave Session confirmation popup — TopBar shows modal with "I'll be back" / "End instead" when onEnd is provided; button renamed from "Leave Exercise"
- ✅ Step 13: Exercise badge overhaul — UserHomeView fetches /exercises/counts; cards grey out when total=0; localStorage badge mechanism removed
- ✅ Step 14: Trash button for mentor conversations — sidebar shows delete button on hover; confirmation modal before deletion; 3 tests pass
- ✅ Step 15: Mentor chat splash page — removed auto-select on mount; splash screen shown when no conversation active; handleHome archives empty sessions before navigating
- ✅ Tooltip visual fixes — width: max-content + max-width: 260px (wide not tall); text-transform: none (prevent uppercase inheritance); placement="below" for TopBar buttons; formatKey() for sentence-case setting labels in SystemConfigView
- ✅ Tooltip positioning overhaul — position: fixed + useLayoutEffect viewport clamping; HelpIcon inline via label-header span in ExerciseConfigView; Interaction focus uses generic tooltip + per-option title attributes
- ✅ Step 16: Summarization pipeline improvements — `get_exercise_code` mentor tool + pipeline status gate on new mentor conversations

## Summarization pipeline improvements (step 16)

### `get_exercise_code` mentor tool (Change 1)

Motivation: mentor suggested building on a FASTA-parser class the student wrote, but `create_exercise` couldn't include the prior code as `starter_code` because the mentor had no way to fetch it.

- **`storage/base.py`** — added `get_code_snapshot_for_exercise(user_id, exercise_id) → tuple[str,str]|None` to protocol
- **`storage/sqlite.py`** — implemented: queries `sessions` table for most-recent `pair_coder` row with `code_snapshot_content IS NOT NULL` for the given user+exercise
- **`orchestration/chat_service.py`** — added `GET_EXERCISE_CODE_TOOL` constant; added handler in `_exercise_tool_executor`; added tool to `complete_with_tools` call for `mentor_standalone` only
- Tests: `test_sqlite_repo.py` (3 new), `test_mentor_exercise_tools.py` (2 new)

### Pipeline status gate (Change 2)

Prevents students from starting a **new** mentor_standalone conversation while the summarization pipeline is still running (stale profile). Existing conversations remain accessible.

- **`storage/schema.sql`** — added `pipeline_status TEXT` column to `sessions` CREATE TABLE
- **`storage/sqlite.py`** — added `ALTER TABLE` migration; `_reset_stale_pipeline_statuses()` called on startup (resets `'running'` → `'failed'` to handle mid-pipeline server restarts); `set_pipeline_status(conv_id, status)` and `get_user_running_pipeline(user_id)` methods
- **`storage/base.py`** — added `set_pipeline_status` and `get_user_running_pipeline` to protocol
- **`orchestration/chat_service.py`** — `maybe_run_pipeline` now sets status `'running'` before task fires, `'complete'` on success, `'failed'` on exception
- **`auth/routes.py`** — added `GET /auth/me/pipeline-status` → `{"is_running": bool}`
- **`frontend/src/views/MentorStandaloneView.tsx`** — fetches pipeline status on mount; passes `newButtonDisabled`/`newButtonTooltip` to `ConversationSidebar`; wraps splash "Start new conversation" in `<Tooltip>` when pipeline running
- **`frontend/src/components/mentor/ConversationSidebar.tsx`** — accepts `newButtonDisabled`/`newButtonTooltip` props; conditionally wraps "New conversation" button in `<Tooltip>`
- Tests: `test_pipeline_status_endpoint.py` (3 new), `test_pipeline_trigger.py` (2 new), `MentorStandaloneView.test.tsx` (4 new)

**Test counts: 559 backend passing (14 pre-existing Docker errors), 511 frontend passing (7 pre-existing failures in SystemConfigView.test.tsx from uncommitted changes in that file)**

## Session 11 — Objective extraction with reconciliation 🔄

See `.scratch/rework/new_summary.md` for the full log.

- Replaced `objective_extraction_candidates.success_criteria` TEXT with `criteria_json`
  (ordered `[{label, description?}]` objects). Schema rename + idempotent
  `ALTER TABLE … RENAME COLUMN` migration.
- `ExtractedObjectives` pydantic model now requires 2-5 `criteria` per objective and an
  optional top-level `reconciliation` array
  (`added_by_llm` | `instructor_objective_unsupported` | `merged`).
- `OBJECTIVE_EXTRACTION_OUTPUT_CONFIG` enforces the same shape at the Anthropic API level.
- Approve route writes `objective_mastery_criteria` rows preserving order; merge route
  does not auto-merge criteria. Objective `PUT` accepts a `criteria` array and reorders in
  place when labels match (IDs preserved); otherwise deletes-and-recreates.
- New routes: `GET /courses/{run}/objectives/{id}/criteria` and
  `GET /courses/{run}/objective-candidates/findings` (latest reconciliation by audit_log_id).
- `docs/prompts/extract_course_objectives.md` rewritten with four-step framing
  (Read → Independent → Reconcile → Criteria) and a worked example covering both finding
  kinds.
- `CourseConfigView` renders reconciliation badges next to matching candidates (looked up
  by `unified_slug`) and an "Other findings" section for orphans; the criterion editor
  replaces the success-criteria textarea with 2-5 rows (label + description + move/remove).
- Tests: 4 new extraction-service tests, 3 new prompt-render tests, 1 new repository test,
  5 new route tests, 3 new frontend tests. Existing tests migrated to new fixture shape.

**Test counts: 468 backend passing, 0 failures (200 pre-existing Docker errors ignored per
`memory/project_docker_env.md`); 561 frontend passing across 38 files.**

## Session 14 — Active Assignment Policy and Evidence Scope ✅

### Active assignment block injection

When any course assignment has been released (`release_at ≤ now`), mentor and
mentor_standalone sessions now receive an `<active_assignment>` XML block in their
system prompt.

- `backend/src/mira/course/active_assignment_policies.py` (new): `DEFAULT_PRE_DUE_POLICY`,
  `DEFAULT_POST_DUE_POLICY`, `render_active_assignment_block()`.
- `chat_service._active_assignment_for_student()`: queries `list_runs()[0]` (v1 single-run
  assumption, TODO for enrollment), finds the soonest-due released assignment, renders the
  block. Pre-due → `<pre_due_policy>`; post-due → `<post_due_policy>`. Manager's
  `pre_due_help_policy` / `post_due_help_policy` field feeds `<manager_addendum>`.
- Block is injected for `mentor` and `mentor_standalone` only; student and pair-coder
  sessions are unaffected.

### Persona prompts

Both `mentor_persona.md` and `mentor_standalone_persona.md` gain an **"Active
assignments"** section. Before the due date: Socratic guidance only, never a runnable
solution. After the due date: free discussion. `<manager_addendum>` overrides defaults.

### Tiered evidence scope

`Summarizer._tiered_objectives_for_exercise()` returns a `(primary, secondary)` pair:
- Primary: objectives linked directly to the exercise.
- Secondary: all other approved objectives from earlier or current modules in the run.

`_build_learning_evidence_context()` now emits `primary_objectives`,
`secondary_objectives`, and the merged `objectives` (for slug-validation backward compat).

`extract_learning_evidence.md` adds a "Priority objectives vs broader scope" section:
always emit `insufficient_evidence` for primary; emit secondary only when direct
transcript evidence exists; omit otherwise.

### Tests

- `test_active_assignment_block.py` — 4 unit tests for the renderer
- `test_chat_service_mentor.py` — +8 tests (pre/post-due injection, no-assignment,
  soonest-due tie-break, student/pair-coder exclusion, addendum, behavioral)
- `test_mentor_persona_active_assignment.py` — 6 prompt content tests
- `test_tiered_evidence_scope.py` — 7 tests (primary/secondary scenarios, context keys)
- `test_extract_learning_evidence_prompt.py` — 4 prompt content tests

**Test counts: 725 backend passing, 2 pre-existing Docker errors (unchanged)**

## Theme system ✅

User-selectable themes in Settings → Appearance. Clicking a theme applies it immediately
(live preview, no Save button). Choice is persisted in localStorage and applied before
first render so there is no flash of the default theme on page load.

### Themes

| ID | Name | Mode | Tags |
|---|---|---|---|
| `carbon` | Carbon | dark | — |
| `slate` | Slate | dark | — |
| `ember` | Ember | dark | warm |
| `obsidian` | Obsidian | dark | high contrast |
| `daylight` | Daylight | light | — |
| `parchment` | Parchment | light | warm |
| `studio` | Studio | light | minimal |
| `chalk` | Chalk | light | high contrast |

### Implementation

- `frontend/src/lib/theme.ts` (new): `THEMES` array, `ThemeId` type, `getSavedTheme()`,
  `initTheme()` (read + apply, no write), `applyTheme()` (apply + persist).
- `frontend/src/styles/tokens.css`: added `--user-text` to `:root` (was hardcoded in
  `chat.css`); added 7 `html[data-theme="x"]` override blocks — each block only sets
  the tokens that differ from Carbon.
- `frontend/src/styles/chat.css`: `.msg-row.user .msg-bubble` now uses `var(--user-text)`
  instead of the hardcoded `#cce0ff` that would have been invisible in light themes.
- `frontend/src/main.tsx`: calls `initTheme()` before `createRoot().render()`.
- `frontend/src/views/SettingsView.tsx`: added `AppearanceSection` component and an
  "Appearance" entry in the sidebar nav.
- `frontend/src/styles/settings.css`: theme grid, swatch, and tag styles.

**Test counts: 567 frontend passing (no regressions)**

## Default to Sonnet across roles + per-role pipeline override

**Why:** Haiku 4.5 was drifting on persona maintenance and code-state tracking past ~15-20
turns in role-play sessions. Switching the conversation personas and the multi-step pipeline
workers (summarizer, objective extraction, material indexing) to Sonnet 4.6 stabilises long
sessions; screening calls (cheap classification) stay on Haiku.

**Defaults**
- `backend/src/mira/config.py` — `MIRA_MODEL` default flipped from `claude-haiku-4-5`
  to `claude-sonnet-4-6`.
- `backend/src/mira/storage/config_repository.py` — `CONFIG_DEFAULTS` switched
  `student_model` / `mentor_model` / `pair_coder_model` to `claude-sonnet-4-6`; added
  `summarizer_model`, `objective_extraction_model`, `material_indexing_model` (all Sonnet).

**Pipeline-worker per-role override (new)**
- `Summarizer`, `ObjectiveExtractionService`, `MaterialIndexingService` now accept
  `config_repo` in their constructors and resolve their model at call time via a private
  `_resolve_model()` helper that reads the role's config key, falling back to the
  constructor `model` (and ultimately the `AnthropicClient` default).
- Each LLM `complete()` call site now passes `model=` explicitly; audit log entries record
  the resolved model rather than always `self._model`.
- `backend/src/mira/server.py` wires `config_repo` to all three pipeline services in
  `lifespan`.

**Hardcoded Haiku (intentional, kept)**
- `backend/src/mira/personas/profile_screener.py` (used by `Summarizer._screen_profile`)
  and `backend/src/mira/exercise/service.py::screen_exercise_content` keep
  `claude-haiku-4-5-20251001` — these are fast safety screens, not user-facing reasoning.

**Frontend**
- `frontend/src/views/SystemConfigView.tsx` — added the three new pipeline model keys to
  `HIDDEN_KEYS` so they stay DB-/API-only (consistent with existing persona model keys).

**Tests added (TDD)**
- `tests/test_config_repository.py` — explicit assertions on Sonnet defaults for personas
  and the three new pipeline keys.
- `tests/test_summarization.py` — `summarize_session` uses `summarizer_model` override
  when set in `config_repo`; falls back to constructor model when no `config_repo` is
  supplied or the key is absent.
- `tests/test_objective_extraction_service.py` — same pattern for
  `objective_extraction_model`; verifies audit log records the resolved model.
- `tests/test_material_indexing_service.py` — same pattern for `material_indexing_model`.
- `frontend/src/views/SystemConfigView.test.tsx` — verifies the three new pipeline model
  keys are hidden from the manager UI.

**Test counts: 782 backend passing, 568 frontend passing (no regressions)**

## Course Configuration Rework

### Completed ✅

- Backend repository cascade deletion:
  - Added run/module child-count helpers for delete-impact previews.
  - Added hard-delete cascade methods for course runs and modules.
  - Updated material/objective deletes to clean non-cascading references.
  - Used FK-safe ordering for objective state/evidence cleanup.
- Backend route handlers:
  - Added manager-only run/module `DELETE` endpoints.
  - Added run/module delete-impact endpoints.
  - Added route coverage for 204, 404, authorization, scoped module deletion, and impact counts.
- Frontend notebook parser:
  - Added `.ipynb` to markdown conversion utility.
  - Covers markdown/code cells, text outputs, stream outputs, error tracebacks with ANSI stripping,
    image skipping, kernelspec language, and parse errors.
- Shared confirm-delete modal:
  - Added reusable modal using existing `modal-overlay`, `modal`, `modal-actions`, `btn-secondary`,
    and `btn-danger` classes.
  - Covers loading, zero-count, non-zero-count, Back, and Confirm behaviors.
- CourseConfigView wiring:
  - Added delete buttons for course runs, modules, materials, assignments, and objectives.
  - Added delete impact modal flow, Back cancellation, Confirm deletion, and workspace clearing.
  - Added `.ipynb` upload support for material bodies and invalid notebook error display.

### Current Task 🔄

- Manual browser UI verification remains outstanding.

### Next Tasks 📋

- Manually exercise Course Configuration in a browser with a manager login.
- Upload `/mnt/d/SynologyDrive/GATech/Course_7200/latest/6_Intro_to_python/Live_coding/2_Python_types.ipynb`
  through the material file input and verify the rendered markdown in the textarea.

**Tests:** `cd backend && uv run pytest` → 959 passed.
**Tests:** `cd backend && uv run pytest` → 966 passed.
**Tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 654 passed.
**Tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 660 passed.
**Tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 668 passed.
**Final tests:** `cd backend && uv run pytest` → 966 passed.
**Final tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 668 passed.
**Build check:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm run build` → fails on existing unrelated TypeScript errors across `App.tsx`, several `*.test.tsx` files, `PairCodingView.tsx`, `PersonaSelectView.tsx`, `SystemConfigView.tsx`, `UserManagementView.test.tsx`, and `vite.config.ts`.
**Manual UI:** not run in this session; no browser automation/manual browser tool was available.

## Hidden-tests debug surface + manager_prompt tooltip refresh

Manager-only diagnostic for iterating on `hidden_tests`: paste a candidate solution, see
raw stdout/stderr/exit code/status from a real sandboxed run — without spinning up a
student session. Manager-prompt tooltips updated to reflect the design where completion
logic lives in `completion_criteria` and `objective_success_criteria`, not the prompt.

### Completed ✅

- Backend `POST /exercises/{id}/debug/hidden-tests` (manager-only) — concatenates the
  manager-supplied `candidate_solution` with the exercise's stored `hidden_tests` text via
  `build_hidden_test_script`, runs the resulting script through `app.state.runner`, and
  returns `{status, exit_code, stdout, stderr, language}`. Unlike `HiddenTestExecutor`,
  this path deliberately does NOT persist a `hidden_test_runs` row — debug runs are
  manager experiments, not student evidence.
  - 422 when `candidate_solution` is blank.
  - 404 when the exercise does not exist.
  - 400 when the exercise has no `hidden_tests` configured.
  - 403/401 for non-manager / unauthenticated requests.
- Tests cover passed/failed paths, blank/missing/unconfigured inputs, auth gates, and
  assert no row is written to `hidden_test_runs`. Runner is stubbed via
  `client.app.state.runner` so tests do not require Docker.
- Frontend: inline "Try hidden tests against a candidate solution" panel in
  `ExerciseConfigView` pair-coding edit form (hidden on create, hidden when no hidden
  tests are configured). Candidate textarea pre-populates from the exercise's
  `starter_code`. Result is rendered as a labelled `<dl>` with `<pre>` blocks for raw
  stdout/stderr so trailing whitespace is preserved.
- Tooltip refresh: both `manager_prompt` HelpIcon texts (TA office hours + pair coding)
  now describe the field as behavioural guidance — tone, scope guardrails, pitfalls,
  disallowed shortcuts — and explicitly redirect completion language to
  `completion_criteria` / approved objectives. The `Hidden tests` tooltip explains the
  concatenation model and that there is no separate test file.
- CSS: `.hidden-tests-debug` dashed-border wrapper + `.debug-details pre` block for
  wrapped, scrollable raw output.

### Findings recorded (no code change needed)

- `manager_prompt` is no longer the place to specify completion. The manager-assistant
  prompt already enforces this:
  *"Put completion requirements in `completion_criteria`, not `manager_prompt`"*
  ([docs/prompts/mentor_standalone_persona.md:113-145](docs/prompts/mentor_standalone_persona.md#L113-L145)).
  `_criteria_block` in `chat_service.py` injects criteria into the same
  `<exercise_instructions>` envelope automatically, so the field's remaining role is
  behavioural: tone, scaffolding policy, pitfalls to watch for, scope guardrails, domain
  context. (Frontend tooltips updated to match.)
- Hidden tests run as plain concatenated scripts in the standard Docker runner —
  *not* a unittest suite, no separate test file, no `import` of the solution. Tests
  reference student-defined names directly. The pair-coder LLM is the only caller via
  the `run_hidden_tests` tool; students never invoke them directly. An existing CLI
  (`backend/scripts/run_hidden_tests.py`) replays against a real conv_id; the new
  endpoint covers the missing case — iterating on test text before any session exists.

**Tests:** `cd backend && uv run pytest` → 974 passed (was 966; +8 new tests).
**Tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 672 passed (was 668; +4 new tests).
**Manual UI:** not run in this session.

## Retire `hidden_test_language` as a separate concept

The field duplicated `starter_code_language` — student code and hidden tests must share a
language because they are concatenated into one script, and the runtime even had a
sanity check enforcing the match. Setting it independently from `starter_code_language`
could only break exercises. Removed it from every user-facing path; the DB column stays
for cheap back-compat and import of old packages.

### Completed ✅

- **Backend API**: `hidden_test_language` removed from `ExerciseResponse`,
  `CreateExerciseRequest`, and `UpdateExerciseRequest`. Pydantic's default `extra='ignore'`
  means clients that still send the field receive a 201/200 (not a 422) — old payloads
  are silently accepted and dropped.
- **Backend runtime**: every read of `exercise.hidden_test_language` replaced by
  `exercise.starter_code_language or "python"`. Sites: `chat_service._execute_pair_tool`
  (run_hidden_tests tool), `exercise.routes.debug_hidden_tests` (manager debug surface),
  `scripts/run_hidden_tests.py` (CLI).
- **Manager-assistant tool**: `hidden_test_language` removed from the `create_exercise`
  tool schema in `chat_service.py` and from the criteria-fields forwarding block. The
  description of `hidden_tests` now states that tests run in `starter_code_language`.
- **Course packages**: exporter writes hidden-test files with extension derived from
  `starter_code_language`; no longer emits the `hidden_test_language` JSON field. The
  importer keeps reading other fields but no longer forwards `hidden_test_language` to
  the repo create call (old packages still import successfully).
- **Summarizer payload**: `hidden_test_language` dropped from the per-exercise debug
  dict surfaced to pipeline workers.
- **Prompt**: `docs/prompts/mentor_standalone_persona.md` no longer instructs the manager
  AI to set `hidden_test_language`; instead it explains that hidden tests run in
  `starter_code_language` and must reference student-defined names directly.
- **Frontend**: `MetaFormState`, `EMPTY_META_FORM`, and `Exercise` types lose the field.
  The `<select>` for "Hidden test language" was removed from `ExerciseConfigView`. The
  save payload no longer sets it. The Hidden tests HelpIcon text now notes that tests
  run in the same language as the starter code.
- **Tests**: existing assertions updated to expect the field's absence from API responses
  and POST bodies. New tests added:
  - `test_create_exercise_does_not_expose_hidden_test_language` — confirms removal from
    response payloads.
  - `test_create_exercise_ignores_legacy_hidden_test_language_payload` — confirms back-compat
    (no 422).
  - `test_debug_hidden_tests_uses_starter_code_language` — confirms the bash path resolves
    via `starter_code_language`, not the removed field.
- **DB column / package import compatibility**: deliberately not deleted. The
  `hidden_test_language` column on `exercises` remains nullable. The runtime no longer
  reads it, the API no longer writes it, but the column is harmless and a one-time
  migration would not be worth the risk right now.

### Findings

- The runtime guard at `_execute_pair_tool` that errored when
  `snapshot.language != hidden_test_language` is now redundant once the language is
  derived from `starter_code_language` (the snapshot is always recorded in that language
  by the WS handler). The check was *kept* as a cheap belt-and-braces against a mis-set
  `starter_code_language`; removing it is a follow-up cleanup, not part of this change.

**Tests:** `cd backend && uv run pytest` → 977 passed (was 974; +3 new tests).
**Tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 672 passed (no count change; one fixture and one assertion updated).
**Manual UI:** not run in this session.

## Course Configuration rework — sidebar + tabs, packages destination, extraction fix

Two paired changes:

1. **Bug fix.** `OBJECTIVE_EXTRACTION_OUTPUT_CONFIG` hard-coded `minItems: 2, maxItems: 5`
   on the per-objective `criteria` array; Anthropic's structured-outputs API rejects any
   `minItems > 1`, so the call failed *for any* module — multi-file uploads were a
   coincidence. JSON schema constraint removed; Pydantic count bounds dropped entirely
   (a too-low or too-high criteria array shouldn't discard the whole extraction and
   waste the API call — the manager curates count on review). Prompt re-framed with a
   new Step 0 — Calibrate level (intro / intermediate / advanced) and Step 4 rewritten
   to let the LLM pick a criterion count the objective genuinely warrants instead of
   padding/splitting to hit 2–5.

2. **Course Configuration redesign.** Replaced the dense single-column stack with a
   header + modules sidebar + tabbed main pane. The course-run selector is hidden
   (single-tenant for now; wiring retained). Modules reorder via ▲/▼ buttons that issue
   two sequential PUTs swapping `position` values (no schema constraint on uniqueness so
   the swap is safe even if interrupted). Course Packages lifted to its own destination
   reachable from a new "Course Import / Export" card on Manager Home.

### Completed ✅

- Backend `objective_extraction_service.py`:
  - Removed `minItems: 2, maxItems: 5` from criteria array in
    `OBJECTIVE_EXTRACTION_OUTPUT_CONFIG`.
  - Dropped count bounds on `ExtractedObjective.criteria` entirely
    (`list[ExtractedCriterion]`, no `Field` constraints) — Pydantic
    `model_validate` is all-or-nothing, so a bound there would discard the whole
    extraction over one over-eager objective. Per-criterion `label` validation
    (`Field(min_length=3)`) is kept.
- Prompt `docs/prompts/extract_course_objectives.md`:
  - New Step 0 anchors objective scope to material audience level.
  - Step 4 dropped the hard "2 to 5" range; criteria count now driven by what the
    objective genuinely warrants. Pitched-at-level rule reinforced in Step 4 too.
- Backend tests added/updated:
  - `test_invalid_criterion_count_rejected` replaced by
    `test_any_criterion_count_accepted` — verifies 0, 1, 20-criterion payloads all
    parse, locking in the "no all-or-nothing failure over criterion count" guarantee.
  - `test_output_config_uses_anthropic_compatible_minitems` walks the schema and
    asserts no `minItems > 1` and no `maxItems` anywhere (regression guard).
  - `test_extract_for_module_with_multiple_materials` seeds two materials in one
    module, asserts the rendered prompt carries both material slugs and the call
    succeeds (multi-material was always intended; only the schema blocked it).
- Frontend new `CoursePackagesView`:
  - Lifted Export/Import UI out of `CourseConfigView` into its own view with its own
    state and handlers; Export now appears as a per-course button rather than being
    coupled to the currently-selected run.
  - Manager Home gained a "Course Import / Export" card; new `course-packages` route
    added to `App.tsx` and `lib/navigate.ts`.
- Frontend `CourseConfigView` rewrite:
  - Slim header (course title + counts + "More…" toggle for the visibility-debug and
    mentor-tool-preview panels — these stay course-scoped).
  - Modules sidebar replaces the per-course-run sidebar. Each row has ▲/▼ swap
    buttons plus the existing × delete control. "+ Add Module" opens a modal with
    slug / title / position / starts_at / ends_at fields.
  - Module reorder calls `PUT /courses/{run_slug}/modules/{module_id}` twice with
    swapped positions; relies on the absence of a UNIQUE constraint on
    `course_modules.position` (verified in `schema.sql:93`).
  - Tabbed main pane: Materials, Assignments, Approved Objectives, Candidate
    Objectives, Summary Browser. All content scoped to the selected module via
    `useMemo` filters. Create-forms pre-fill `module_id` from the selection (the
    module selector on each form was removed).
  - Materials tab now hosts the "Extract objectives for this module" button (was on
    the module row); on success the view auto-switches to the Candidate Objectives
    tab.
  - Summary Browser lives in its own component (`SummaryBrowserTab`) that auto-loads
    summaries when the module changes.
- Frontend CSS (`styles/course-config.css`):
  - New layout classes `.course-modules-sidebar`, `.module-list`, `.module-row{,--active}`,
    `.module-row__select`, `.module-row__actions`, `.course-tabs`, `.course-tab{,--active}`,
    `.course-tab-toolbar`, `.btn-link`.
  - Old two-column `.course-grid` wrapper removed.
- Frontend tests:
  - `CourseConfigView.test.tsx` rewritten for the new layout — 12 tests covering
    auto-select, empty/selected module states, tab switching, Add Module modal,
    reorder via ▲/▼ (two-PUT swap), Extract Objectives endpoint, module-scoped
    material create, module delete confirmation flow, More… debug toggle,
    candidate approve, Summary Browser index button disabled until criteria exist,
    and .ipynb upload.
  - New `CoursePackagesView.test.tsx` — 4 tests covering per-course export,
    import preview, conflicts disabling Execute, and the import POST.

### Notes

- The starts_at / ends_at fields on the Add Module modal are new to the UI (the
  legacy inline create form didn't expose them) but are accepted by the existing
  backend `ModuleRequest`. They gate active-assignment policies, so surfacing them
  matters.
- The legacy `course-config` view used `ConfirmDeleteModal` for course-run deletion;
  course-run create/delete are no longer reachable from this view at all. Use the
  package import flow to seed a new course run.
- Prompt template changes require a backend restart — `--reload` doesn't watch `.md`,
  and `PromptLoader` caches on first access.

**Tests:** `cd backend && uv run pytest` → 979 passed (was 977; +2 new tests, 1 updated bounds).
**Tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 660 passed (full rewrite of CourseConfigView tests; +4 new CoursePackagesView tests).
**Manual UI:** not run in this session.

## Objective extraction: stop wasting paid API calls on recoverable validation

Follow-up to the course configuration rework. The earlier change relaxed criteria-count
bounds but left several other content-level validations in place: per-criterion label
`min_length=3`, objective label `min_length=3`, slug/description/rationale
`min_length=1`, source_material_slugs `min_length=1`, and a `_validate_source_slugs`
helper that raised on any hallucinated material slug. All of these had the same
all-or-nothing failure mode — `model_validate` is atomic, so a single short label or a
single bogus material slug would discard the entire batch of (otherwise valid)
objectives along with the paid API call. And a retry would re-roll the same dice with
no different input, so it doesn't actually help.

The principle: **validation should only fail when the data is genuinely irrecoverable.**
For everything else, store what we got and let the manager curate during the review
step that already exists.

### Completed ✅

- `OBJECTIVE_EXTRACTION_OUTPUT_CONFIG`: removed every `minLength` constraint on strings
  and the `minItems: 1` on `source_material_slugs`. The JSON schema now constrains
  *shape and types* only (the LLM still has to send the listed keys with the right
  types). Description and rationale relaxed to nullable. `note` on reconciliation
  findings made nullable too.
- Pydantic models stripped of content validators:
  - `ExtractedCriterion.label` and `.description` default to empty / None.
  - `ExtractedObjective.slug`/`label` default to empty string.
  - `description`/`rationale` become `str | None = None` (`create_objective_candidate`
    already accepted None for both).
  - `criteria` and `source_material_slugs` default to empty list.
  - `ReconciliationFinding.note` defaults to empty string.
- `_validate_source_slugs` renamed to `_drop_unknown_source_slugs`. Instead of raising
  on hallucinated material slugs, it filters them out of `source_material_slugs`
  in-place. The audit log retains the raw output so the original (with hallucinated
  slugs) is preserved for debugging. Manager can attach the right material on review.
- Tests:
  - Replaced `test_invalid_output_writes_failed_audit` (which fed empty strings and
    asserted failure) with `test_type_mismatch_output_writes_failed_audit` — feeds
    `{"objectives": "not-a-list"}`, which is genuinely irrecoverable (no way to
    coerce a string into a list of objectives), so the failure-and-audit path is
    still covered for the cases that need it.
  - New `test_empty_string_fields_are_accepted_not_discarded` — confirms an
    objective with a 2-char label, no description, single-character criterion, and
    no rationale stores anyway. Locks the recovery behaviour in.
  - New `test_hallucinated_source_slugs_dropped_not_raised` — confirms a bogus
    material slug is silently dropped while the rest of the objective is kept, and
    the raw output (still containing the bogus slug) is in the audit log.

### Notes

- The audit log is now the only signal that the LLM produced borderline content. If
  manager review surfaces too many "thin" candidates, the prompt is the lever — the
  validation layer is no longer the lever.
- Type-mismatch failures (wrong shape, wrong types) still raise and write a failed
  audit. Those genuinely can't be stored. Same for json-parse failures or LLM-side
  exceptions — they hit the broad `except Exception` branch unchanged.

**Tests:** `cd backend && uv run pytest` → 981 passed (was 979; +2 new tests, 1 replaced).
**Tests:** `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test` → 660 passed (no changes).
**Manual UI:** not run in this session.

## Test-out: assess only unmastered items; flip objective to mastered via roll-up ✅

**Problem.** A test-out re-quizzed the student on *every* visible criterion (even mastered
ones), and the extractor scored one holistic verdict (`criterion_uid: null`). Because the
objective roll-up only returns `mastered` when *every* criterion is mastered, a holistic
test-out pass could never mark a modern (criteria-bearing) objective `mastered` — it rolled
up to `partial`.

**Done.**
- New `learning/testout_rubric.py::build_testout_rubric` — returns the items that still block
  mastery: unmastered visible criteria + active misconception notes linked to the objective.
  Falls back to the full visible rubric (and flags a bug) only when an objective *has* criteria
  but nothing blocks; a legacy no-criteria objective is not flagged.
- Live assessor `_objective_block` (handlers/assessor.py) now renders only the unmastered
  criteria + a "misconceptions to clear" section; threaded `user_id`/`course_repo`/`evidence_repo`
  through `dispatch` and the auto-greeting path in `chat_service.py`.
- Summarizer `_build_learning_evidence_context` feeds the extractor `testout_criteria` (now with
  `criterion_uid`) + `testout_misconceptions`, and on the bug-fallback logs an error and raises a
  `data_integrity` manager concern (new `ManagerAnalyticsRepository.record_concern`, deduped by
  user/category/topic).
- `extract_testout_evidence.md` rewritten to score **per criterion** (one entry per
  `criterion_uid`); legacy no-criteria objectives still emit a single holistic entry.
  `assessor_persona.md` updated to probe misconceptions without revealing/correcting them.
- Verdict (`tools/assessor.py`) now reads the rolled-up objective state (`get_objective_state`)
  instead of `any(mastered)`, so a partial criterion sweep does not pass.
- Objective approval (`course/routes.py::approve_objective_candidate`) rejects a candidate with
  zero valid mastery criteria (422). *(Manual two-step create path enforcement deferred to the
  broader mandatory-criteria work, which needs frontend coordination.)*

**Misconception scope (deferred, documented).** This task surfaces linked misconceptions for the
assessor to probe but does **not** resolve them or flip mastery via them — the misconception
data-model redesign is a separate session. Findings + the canonical unfinished case (all criteria
mastered + one linked misconception → resolution should flip to mastered) are written up in
`.scratch/misconceptions_handling.md`.

**Tests.** New: `test_testout_rubric.py`, `test_assessor_objective_block.py`; extended
`test_assessor_tool.py` (per-criterion flip + partial-sweep-not-pass), `test_course_routes.py`
(zero-criteria approval now 422). `cd backend && uv run pytest` → 1424 passed, 27 skipped.
Prompt edits require a backend restart to take effect.

## ✅ Fix: Session Summary tab empty for all kinds (evidence endpoint)

**Problem.** The Exercise History "Session Summary" tab was empty. Root cause: the evidence
endpoint (`manager/analytics_service.py::_get_raw_evidence`, used by both the manager and the
student `/me/conversations/{id}/evidence` routes) hardcoded `"summary_text": None`. The previous
manager session-insight LLM pipeline that once populated `summary_text` was removed (analytics is
now derived deterministically), and the field was never re-wired — so on current HEAD no session
kind showed a summary. (On older commit `2f387f8` pair coding still showed one because an insight
row existed for it; TA office-hours/test-out had no insight and fell through to None.)

**Fix.** `summary_text` now sourced from the `session_summaries` table — the summarizer's
deterministic Markdown debug summary, written for every summarized kind (student/pair/broken_code/
mentor/testout). New `ProfileRepository.get_latest_session_summary(conv_id)`; wired into
`_get_raw_evidence`. Test-out + TA office-hours already wrote summaries to the table; they now
surface in the tab.

**Tests.** `test_profile_repository.py` (+2: latest-by-conv, none-when-missing);
`test_manager_analytics_routes.py::test_evidence_returns_transcript_and_code_without_ws_access`
updated to seed and assert the stored summary. `uv run pytest` → 1487 passed.

## ✅ Mentor material-retrieval restraint + exercise exclusion guard (2026-06-29)

**Context.** Review of how the mentor reaches course materials and targets objectives surfaced
two issues. (1) The standalone mentor over-retrieves: its prompt frames course-lookup tools as
*the* way to answer course questions, with no instruction to prefer its own Sonnet knowledge, so
it would burn tokens fetching material for topics it already knows. (2) `create_exercise`
serialized whatever objective slugs the model supplied with no validation — it could target a
`practice_excluded` (or nonexistent) objective.

**Changes.**
- `prompts/mentor/mentor_standalone_persona.md` — "Course-content lookup" now leads with a
  "default to your own knowledge; retrieve only when course-specificity is load-bearing"
  principle (4 triggers), ahead of the existing drill-in ladder. Popup mentor unchanged (already
  restrained). Prompt edits need a backend restart to take effect.
- `orchestration/tools/mentor.py` — new `MentorStandaloneToolExecutor._validate_objective_references`
  called in `_create_exercise`: rejects unknown / `practice_excluded` objective slugs (uniform
  across `ta_office_hours` and code kinds). Fails open when no course run resolves.

**Deferred (intentional).** No new material→section discovery tool (earlier "option 1/2") —
prefer the mentor's own knowledge and revisit only if live testing shows weak answers.

**Tests.** `test_mentor_persona_prompt.py` (+own-knowledge assertion);
`test_mentor_exercise_tools.py` (+3: rejects excluded, rejects unknown, allows valid).
`cd backend && uv run pytest` → 1516 passed, 27 skipped.

## ✅ LP-review session 09 — post-implementation corrections (2026-07-04)

Ran `.scratch/lp_review/prompts/09_post_review_corrections.md`.

- **Fix 1 (extraction script) — already resolved, no action.** The prompt's premise was
  stale: `run_objective_extraction_once.py` already passes
  `verb_evidence_standards=loader.load(...)`, and the session-08 verification run already
  happened (output `.scratch/lp_review/extraction_out_3_functions.json`, timestamped
  2026-07-04 11:53; written up in `08_prompt_fix_verification.md` — all six acceptance
  checks pass). Did **not** spend the pre-authorized API call re-running an already-used
  material.
- **Fix 2 (doc drift).** `docs/learning_profile_technical_details.md` mastered/partial rows
  now enumerate all eight verb classes + the `literal` fallback and cite the shared
  fragment as canonical; drift test extended to assert every verb class appears in this
  third doc. Commit `f1aafbc`.
- **Fix 3 (predict_run completion).** New `Summarizer._normalize_predict_run_completion`:
  completed iff every prediction item has a `[RUN OUTPUT item-<uid>]` reveal, else
  in_progress; applied before the criterion-linked override so linkage stays authoritative.
  Marker regexes factored into `mira.predict_run`. Commit `d459552`.

**Tests.** New: 3 predict_run completion tests in `test_summarization.py`; extended fragment
drift test. Full backend suite → **1635 passed**. Frontend → 996 passed (1 pre-existing
flake in `MentorModal.test.tsx`, passes in isolation, unrelated to these changes).

## ✅ UAT Session 7 — Conversation management UI (2026-07-05)

Ran `.scratch/uat/prompts/session_7_conversation_management.md`. Three parts, full-stack, TDD.

**Part A — mentor sidebar three-dot menu (UAT note 9).** Replaced the bare 🗑 button in
`ConversationSidebar` with the shared `CardMenu`: Star/Unstar, Report an issue, Copy conversation
ID (clipboard + inline "ID copied"), Delete conversation. Surfaced the existing per-session star
through `GET /conversations` — added `starred` to `ConversationMeta` and the query (starred-first
ordering); the `PUT /conversations/{id}/starred` endpoint already existed and is reused. New
conversation-scoped issue-report route `POST /conversations/{conv_id}/issue-reports` writes the
shared `issue_reports` table with a nullable `exercise_id` (schema.sql edited directly; mentor
chats carry no exercise). `IssueReportsView` already renders exercise-less reports.

**Part B — persistent popup-mentor notice + read-only transcript (UAT note 19).** New display-only
`popup_marker` message role (storage.base): visible in `HistorySnapshot` so resume re-renders it,
but excluded from the LLM history (`_to_llm_history` helper, used at the one turn-composition site
and the auto-title builder) and the manager transcript — deliberately *not* overloading `hidden`.
On popup-mentor join the parent conversation gets one idempotent marker
(`append_popup_marker_if_absent`) and a live `PopupMarker` WS broadcast. Clicking the
"You consulted your mentor here" notice opens `PopupTranscriptModal`, which fetches the popup
transcript read-only via `GET /me/conversations/{conv_id}/messages` (ownership-checked) and renders
it with the chat bubble styles, no input. Wired into OfficeHours/PairCoding/BrokenCode views.

**Part C — exercise history row menu (UAT note 43).** Each `ExerciseHistoryView` row gets a
`CardMenu`: Report a problem (student variant → same conv-scoped route) + Copy session ID. Primary
row click (open transcript) untouched; menu stops propagation.

**Tests.** Backend: conv-list starred field/ordering, conv-scoped issue route (auth + foreign conv
rejected), popup-marker idempotency + LLM-exclusion invariant + read-only transcript ownership,
popup-join marker persistence. New `test_popup_marker.py` uses a loop-restoring `_run` helper so it
survives the asyncio.run loop-nulling from earlier files. Frontend: sidebar menu actions, history
row menu, MessageList marker render/click, useChatHistory marker seed/dedup, PopupTranscriptModal
fetch/render. Commits: A (sidebar menu + star + report route), C (history menu), B (notice + modal).
Full frontend suite → 1060 passed. Full backend suite → (run recorded below).

## ✅ UAT Session 8 — Navigator pair coding: no auto-run + question discipline (2026-07-05)

Ran `.scratch/uat/prompts/session_8_navigator_pair_coding.md`. Full-stack, TDD, three commits.

**Part A — student-triggered runs in navigator mode (UAT note 37).** Navigator code emission
previously auto-executed the AI-written code in Docker and broadcast `TerminalOutput`, which
revealed the answer to the persona's "what would this output?" questions. Added a `run: bool`
flag to `ChatService._handle_code_emission`; the pair-navigator branch of `_handle_pair_reply`
now passes `run=False`, so emission still saves the snapshot and broadcasts `DiffUpdate` +
`CodeUpdate` but never invokes the runner. The student runs it via the existing `run_code` WS
path (`on_run_code` → `_handle_code_emission(run=True)`), which reads the stored snapshot. The
office-hours student persona and the student Run path are unaffected (default `run=True`), and
the truncation-retry path shares `_handle_pair_reply` so it has parity automatically. Frontend:
the Run button now shows in navigator mode too (was driver-only); `handleRunCode` sends the
current snapshot (kept in sync via `code_update`). The persona learns of run output through the
existing frontend mechanism that prepends `[TERMINAL OUTPUT]` to the next student message.

**Part B — persona question discipline (UAT note 39).** Added a private `planned_code` string to
the pair structured-output schema (`RESPONSE_OUTPUT_CONFIG`), placed after `response_message`/`code`
so the JSON streaming prefix extraction is unaffected; the backend ignores it for display
(`_display_content` surfaces only `response_message`) and execution, but it round-trips in the
stored assistant JSON so the persona remembers a staged plan across turns. Nav persona prompt now
states that `response_message` and `code` render together and that code is **not executed until the
student clicks Run** (so predict-the-output questions must be asked *before* the code exists on
screen), adds a reason-before-reveal protocol (ask in `response_message`, emit `code: none`, stash
in `planned_code`, reveal next turn), and bans permission-seeking questions with a BAD/GOOD
contrastive example. Driver persona gets the same permission-question rule.

**Tests.** Backend: navigator emission → no runner call / no `terminal_output`, snapshot saved,
`CodeUpdate` broadcast; retry-path parity; student Run executes the stored snapshot; schema has
`planned_code` with correct field order; prompt-drift tests for run-awareness, `planned_code`,
and the permission-question ban (nav + driver). Full backend suite → **1675 passed, 27 skipped**.
Frontend: navigator shows Run + Run sends the snapshot (`PairCodingView.test.tsx` → 68 passed);
full suite 1060 passed (1 pre-existing `MentorModal.test.tsx` flake, passes in isolation).
Verified: server boots, nav/driver prompts render at all focus levels, app typecheck clean.
Note: a browser/Docker code-execution e2e couldn't run — Docker's WSL integration is currently
off (`docker` not on PATH), so the Run-execution leg is covered by the fake-runner integration
tests rather than a live run. Commits: A backend, A frontend, B schema+prompts.
