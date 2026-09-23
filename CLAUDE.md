# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with this repository.
For subsystem-specific conventions, see `backend/CLAUDE.md`, `frontend/CLAUDE.md`,
`backend/prompts/CLAUDE.md`, and `backend/evals/CLAUDE.md`. When working across both sides of
the stack in a single task, read both relevant files before starting.

**`backend/evals/` holds the model assessments, and every command there that calls a model
spends money.** They are hand-invoked only: never start an eval run to check that something
works. Read `backend/evals/CLAUDE.md` before touching anything under that directory.

## Working Protocol

- Maintain a PROGRESS.md file tracking: completed tasks ✅, current task 🔄, next tasks 📋
- Update it before every stopping point
- Never consider a session complete without updating this file
- **PROGRESS.md is a large, append-only changelog, newest entry first.** To add an entry, `Read`
  **only the first ~40 lines** (`Read` with `limit: 40`) to see the current format and the
  `# Progress` header, then `Edit` to insert your new `## …` section immediately after that
  header. **Do not read the whole file** — you only need the head to append, and reading it all
  wastes tens of thousands of tokens. Older entries live in `PROGRESS_ARCHIVE.md`; leave it alone
  unless you specifically need history. When the live file grows past ~20 entries, move the oldest
  ones to the top of `PROGRESS_ARCHIVE.md` to keep PROGRESS.md small.
- When you need to ask the user a question or seek a decision, always use the AskUserQuestion
  tool. Never ask questions in plain text output — they are easy to overlook and create
  confusion when mixed with other content.

## Git Commit Rules

**Committing is mandatory, not optional, and does not require the user to ask.** After completing each logical unit of work (a passing test cycle, a feature, a bugfix), immediately commit it with `--author="Claude_Bot <claude_bot@anthropic.com>"` Do not wait for the user to request a commit. Do not end a turn with uncommitted changes you authored.
Write a concise subject line (≤72 chars) describing what changed and why. Add a body only when extra context is genuinely needed.

## Running the Application

```bash
# Backend
cd backend
cp .env.example .env          # set ANTHROPIC_API_KEY
uv sync
uv run uvicorn mira.server:app --host localhost --port 8765 --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev                   # Vite dev server on http://localhost:5173
```

Dependencies: `uv` for Python (`backend/`), `npm` for Node (`frontend/`). Tests: `cd backend && uv run pytest` / `cd frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`.

### Sandbox images

Exercises run student code in a Docker image. MIRA ships one (`mira-runner:1`,
built from `backend/docker/mira-runner/`), and managers can add their own under
**System → Runner Images**: paste or upload a Dockerfile, and MIRA builds it,
smoke-tests that it can run Python and Bash, and makes it selectable by sections,
modules, exercises and the code playground.

A build gets **no host directory** — MIRA composes the context tar itself, from
the Dockerfile plus whatever files the manager attached to that image (Build
context files on the image page). So `COPY setup.sh /` works once `setup.sh` is
attached, `COPY --from=<stage>` always works, and a `COPY` of anything else fails
at build with the missing name. Attachments belong to a *saved* image, which is
why the `COPY`/`ADD` check is deferred to build time: judging it at save would
deadlock the only workable order (no row to attach to until the COPY validates,
no valid COPY until the file is attached).

A Dockerfile build is root-level code execution on the host daemon, so it is
gated on `MIRA_ALLOW_IMAGE_BUILDS` (default on) as well as the manager role.
Isolation of *student* code is unaffected either way — the runner forces
`user=nobody`, `cap_drop=ALL`, `no-new-privileges`, `network_disabled` and
`entrypoint=[]` at container-create time regardless of what a Dockerfile says.

Scope is Python + Bash: an image can add packages and CLI tools, not new
languages (`Language` is `Literal["python","bash"]` end to end).

**Architecture and CLI tools.** An image can declare the architecture it must be
built for (`linux/amd64` on an arm host, say, for a toolchain published only for
x86_64). MIRA builds through the `docker` CLI so BuildKit honours it, then checks
the finished image really is that architecture — the classic API builder quietly
takes a locally cached base of the *host's* arch, yielding an image that builds,
passes every check, and dies on the first tool a student runs. For the same
reason an image can carry **tool checks**: whole commands (`blastn -version`)
that must exit 0 in the built image. The package list is Python-only and proved
by import, which cannot speak for a command-line tool.

**Knowing whether the limits fit.** A sandbox's memory cap and timeout are
invisible until they bite, and they bite in a student's session. Two
measurements answer that, because neither alone can: the **build** logs the
image's baseline (importing the declared packages, before any exercise code),
and the **exercise form's** test runs measure the real solution — a lazily
imported library or a data file loaded at runtime only shows up there. Both use
`CodeRunner.run(..., collect_metrics=True)`; anything past 90% of a limit
(`execution/resource_report.py`) is flagged with the setting to raise.

### Token pricing and student spend limits

Managers set the deployment's **rate card** and one **student spend limit** in System
Configuration → "Token Pricing & Spend Limit": eight USD-per-million-token figures (input, cache
write, cache read, output — standard and batch) and a dollar limit enforced per **day** or per
**week** (Monday 00:00). Those rates price every spend estimate and every limit, so a provider's
price change is a form edit rather than a deployment change.

This replaced a pair of daily token caps. Two token budgets can only ever be reached one at a
time — an output-heavy exercise (`ai_assisted_dev`, say) exhausts the output budget with the input
budget barely touched — so students were stopped well below the dollar figure the caps were
derived from, which was the only figure anyone cared about.

Students see where they stand on their home page: a "<Daily|Weekly> usage limit used" bar and
percentage, served by `GET /me/usage` from the same computation that refuses a turn.

Periods roll over at local midnight in the **usage timezone** (defaulting to the published course
run's own zone), which is why `llm_usage` rows are filed under a local, not UTC, date.

### Using a different LLM provider

MIRA ships with three built-in providers: **Anthropic** (default, `ANTHROPIC_API_KEY`), **OpenAI**
(Chat Completions, `OPENAI_API_KEY`; `OPENAI_BASE_URL` also points it at an OpenAI-compatible
in-house server), and **OpenAI (Responses)** (the `/v1/responses` API, same `OPENAI_API_KEY` — use
it against real OpenAI when you want function tools *and* reasoning together, which Chat Completions
can't do on the gpt-5.6 family). Set the key(s) in `.env`, then choose the active provider, quality
tier, and reasoning effort in-app under System Configuration → "LLM Provider & Model" (no restart).
Any other API is a drop-in Python plugin — see `backend/llm_providers/README.md` and the
`_example_provider.py` skeleton.

## Architecture

MIRA (Mentored Interactive Roleplay Assistant) is an educational web app where students practice CS concepts by interacting with AI personas in role-playing scenarios. A FastAPI/uvicorn backend mediates between the React frontend and the active LLM provider (Anthropic or OpenAI built in; others via drop-in plugin) over WebSocket.

### Communication Flow

```
Browser (React/Vite) <-> WebSocket (`/ws`)   <-> FastAPI backend <-> LLM provider layer (mira/llm: Anthropic/OpenAI/plugin)
                     <-> HTTP REST endpoints  <-> FastAPI backend <-> SQLite
```

WebSocket messages are JSON objects defined in `backend/src/mira/ws/protocol.py` (Pydantic) and mirrored in `frontend/src/lib/protocol.ts` (TypeScript discriminated unions). Session routing uses `conv_id`; mentor sessions carry a `parent_conv_id` FK.

Real-time chat and code execution use WebSocket; auth, exercise/user CRUD, stats, and export use HTTP REST. The token is passed in the `Authorization` header for HTTP and as a `?token=` query param for WebSocket.

### LLM Roles

Two categories of LLM calls exist in the backend:

- **Conversation personas** — `student`, `pair_coder`, `mentor`, `mentor_standalone`: interactive AI characters that drive live multi-turn sessions. Their message list grows with each turn. Must pass `cache=True`.
- **Pipeline workers** — `summarizer`, `profile_screener`: single-shot background LLM calls that process data between sessions. Must not use `cache=True`.

### AI-assisted development exercises

`ai_assisted_dev` inverts the usual asymmetry: the **student** holds the specification and the AI
persona never does. The student instructs it to build a command-line tool, then establishes whether
it works without ever seeing the source.

The persona's code is compiled to bytecode inside the sandbox and the `.py` deleted, so the tool is
invokable but not readable — and a traceback prints file and line with no source text. Know the
boundary: a `.pyc` keeps string literals and identifier names verbatim, so **bytecode conceals
logic, not vocabulary**. Decision points must therefore turn on behaviour, never on which message
the tool prints.

Two channels every other coding view uses are switched off here: the client's `[CODE CHANGE]`
rider (which would show the persona every edge case the student thought to test) and the
`[TERMINAL OUTPUT]` prefix. Both are also stripped server-side. Everything the persona learns, the
student typed on purpose.

Managers author three required pieces — the invocation contract, the decision points their brief
deliberately leaves open, and the completion checks. Submitting for checking is budgeted
(0 = unlimited); running your own probe script never is.

### Editing an exercise students are already using

Saving a live exercise **keeps** the sessions running in it. It used to archive every one, which
meant fixing a typo a student reported cost every student their conversation.

`exercise/edit_impact.py` classifies the pending save per `(kind, field)` — **silent**, **cosmetic**
(visible, transcript still coherent), **divergent** (works, but earlier turns or verdicts no longer
agree with the exercise) or **breaking** (the session is left unusable). It compares against the
stored row, so a field resubmitted unchanged is not an edit; a field nobody classified counts as
divergent, never silent. `POST /exercises/{id}/edit-impact` runs the *same* validation and
conversions the save does (`_prepare_update_fields`), so a preview cannot promise something the save
then does differently.

The manager decides whether to reset, and the default is to keep. A reset is scoped to the sessions
the edit actually reaches — for TA office hours that is one topic — and cannot be saved without a
note to students, who return to a blank conversation with only that note to read.

**`exercise_changelog` carries two notes.** The entry most worth writing is often about an answer
key ("a student's answer should have counted, so I broadened the rubric"), and one student-visible
field forces a choice between leaking it and saying nothing. `student_note` renders to students;
`internal_note` never leaves the manager UI. Entries are append-only and *redacted* rather than
edited — students were shown that note, and a log that can lose a row is not a record of what they
were told.

**Students see a changelog only for scopes they have worked in**, gated per TA topic: office hours
withholds each question until the student opens it, so an entry about an unstarted topic would
pre-empt the exercise. Read watermarks are therefore **per scope**
(`exercise-changelog:<id>[:<topic_uid>]` in `user_ui_state`): one save writes entries across several
topics at once, so a single watermark let reading a started topic silence an unstarted one whose id
happened to be lower.

Two WS frames, opposite outcomes: `exercise_updated` (kept — a dismissible notice offering a restart
it does not impose) and `exercise_reset` (ended — a modal framed as *replaced*, since the transcript
is still on screen and still in history). A join to an archived session sends `exercise_reset` too,
which is the common case: the edit lands while the student is away, and nothing consults `archived`
on join.

**TA topics resolve by uid everywhere** — prompt, progress row, stored conv_id. They always carried
one but were resolved by *position*, so reordering the list moved every live session onto a
different topic; the old forced reset was hiding it.

### Course assignments and the mentor

The standalone mentor learns about course assignments in two places, split by how often each
changes. The **catalogue** (`course/assignment_catalogue.py`) lists every *released*
assignment: slug, title, `aliases`, the manager's required `synopsis`, and absolute dates. It
lives in the system prompt, so it must never depend on the turn's time; a release or an edit
is the only thing that should change it. The **status** gives the current time, what is open,
and the help policy for each assignment's phase. It rides per turn in `<assignment_status>`.
The synopsis and aliases exist because students say "homework 3" or "Exercise 4". Given only
a slug, the mentor guessed `current` and `assignment-1` at the lookup tool.

**The instructor's help policy replaces the default. It is not an addendum.** No fixed
no-solution rule sits above it. A mentor that refuses sends students to another AI for the
answer; one that helps while making them lead the work keeps them learning. The default,
when the field is blank, is student-led. Before `solution_visible_from`, the mentor still
receives the model solution as `mentor_only_solution`, with a note never to show it. The
student-facing `/context` route withholds it as before.

Assignment dates are stored as offset-bearing ISO in the run's timezone, and anything else is
rejected with 422. Readers go through `course/visibility.py`'s tolerant parser: one
free-text date once crashed the mentor's course-context tool. A text edit after indexing
marks the digest stale (`source_hash`), and the form offers a re-index. The mentor keeps
serving the old digest until the manager re-indexes.

### Exercises that target no objective

Targeting an objective is a choice, not a requirement. It used to be enforced for anything students
could reach, and that did damage twice: an `ai_assisted_dev` exercise — assessed on whatever Bash the
student happens to write — had to name one arbitrary criterion, and the mentor refused any practice
request no objective matched, so its exercises only ever duplicated the course's own.

Two questions are now asked separately. **Targets** (`objective_ids_json`) are scored every
session, `not_observed` included. The **evidence scope** (`evidence_scope_json`, section/module
*slugs*) is scored only when a session shows it. The summarizer's secondary set is the targets'
sections plus the explicit scope; with no targets and no scope it falls back to the exercise's own
section, then to the whole active rubric (`Summarizer._tiered_objectives_for_exercise`). Before that
fallback, an untargeted exercise had an empty rubric and banked nothing.

Pieces that exist only because an exercise may target nothing:
- **Publishing asks, rather than refuses.** A save that newly makes an exercise reachable *and*
  untargeted answers 409 `untargeted_confirmation_required`, naming what it will be scored against;
  the form resends with `confirm_untargeted`. The course-run requirement is still a hard 422.
- **The completion card.** An objective-free `completion_signal` event carries the outcome for any
  kind with a deterministic completion definition, or an untargeted hidden-test exercise read "none".
- **The popup mentor** renders an `untargeted_exercise` help-policy section treating the task itself
  as Socratic-only; its policy table is otherwise scoped by targets.
- **The mentor** authors through two guide workflows (`get_exercise_authoring_guide(purpose=
  "gap"|"extension")`) and places an untargeted exercise with `create_exercise`'s `module_slug`.
- **Module review** reports each untargeted exercise at low severity, since every other check
  reasons from targets; the mentor-demand report lists untargeted mentor practice per module.

### Orienting students in an exercise

Every exercise kind has **two** help surfaces, and they are not the same document. In-session,
the `?` in the top bar opens a tabbed intro window (`KindIntroButton` → `KindIntroModal`) —
Intro / Why it helps / How to do well / Getting around — which also **auto-opens once**, on a
student's first ever session of that kind. The Help section keeps the long-form page, read
deliberately rather than mid-task.

They cannot drift at the top: each kind's help topic is composed in `help/registry.ts` from that
kind's **Intro tab file** (`help/content/kinds/<kind>/intro.md`) plus its long-form Markdown,
which starts at its first `##` section rather than restating the introduction.

"Getting around" (a map of the panels and controls) and the *what the AI will and won't do* half
of "How to do well" are the tabs that earn the window: they are what a student reopens
mid-session, and neither reads well as a page in another part of the app.

The exercise's own **About** window (the manager-authored description) is the third surface, and
it now opens itself too — once per *exercise*, on the student's first entry, flagged under
`exercise-about:<id>`. In most exercises the description is the brief, so waiting for the student
to find the button meant many started without it. It queues behind the kind intro and any entry
modal (`useExerciseAbout`'s `suppressed`, fed by `KindIntroButton`'s `onBusyChange`), so the two
windows never land at once; the About button reopens it. Unlike the kind intro it is *not* held
back during a manager's test-drive or impersonation — whoever opens the exercise gets the brief —
but an impersonated session files no flag, so the student still meets it themselves.

First-session state lives in `user_ui_state` under `kind-intro:<kind>`, not localStorage, and is
recorded when the window **opens** so a reload does not re-nag. The auto-show is held back for a
manager test-driving a draft (`isTest`), during impersonation (the flag would be written against
the impersonated student), during the tour, and while a view's own entry modal is up.

## TDD Workflow

When a code change is requested, follow this sequence:

1. **Write tests first.** Before touching implementation code, identify the behavior the change must produce and write one or more tests that assert it. Place tests according to the conventions in the subsystem's `CLAUDE.md`.

2. **Confirm tests fail (red).** Run only the new/affected tests and verify they fail with the current code. If a test passes before any implementation change, it is not testing the right thing — revise it.
   - Backend: `cd /home/alan/MIRA/backend && uv run pytest path/to/test_file.py::test_name`
   - Frontend: `cd /home/alan/MIRA/frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test -- path/to/file.test.ts`

3. **Implement the change (green).** Make the minimal code change needed to satisfy the tests.

4. **Confirm tests pass.** Re-run the same tests. If they pass, also run the full suite to check for regressions.
   - Backend: `cd /home/alan/MIRA/backend && uv run pytest`
   - Frontend: `cd /home/alan/MIRA/frontend && PATH="$HOME/.nvm/versions/node/v20.20.2/bin:$PATH" npm test`

5. **If tests still fail after implementation**, diagnose before continuing:
   - If the test assertion is wrong, fix the test and restart from step 2.
   - If the implementation is incomplete, fix it and re-run.
   - If the root cause is unclear after one round of debugging, stop and ask for guidance.

### Timing-dependent and async bugs

When the bug involves a race condition, effect re-firing, or timing-sensitive async behavior:

- **Control external state explicitly.** Mock `WebSocket.readyState`, fake timers (`vi.useFakeTimers()`), or stub async dependencies so the test does not depend on real I/O timing.
- **Assert intermediate behavior, not just final state.** Assert call counts or intermediate state transitions rather than only final rendered state.
- **If a test passes before any implementation change**, it is not isolating the race — add explicit synchronization (flush promises, advance timers) or tighten the assertion.

