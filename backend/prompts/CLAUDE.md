# Prompt Templates — Claude Code guidance

## Conventions

- AI persona configs live here as dedicated `.md` files — never inline persona instructions in Python code.
- `PromptLoader` caches each file at first access. **Prompt template changes require a backend restart** — `--reload` only watches `.py` files, so edits here are not picked up by a running server.

### Directory layout

Templates are grouped into subdirectories by role:

- `exercise_personas/` — interactive personas a student talks to in a session
  (`student`, `pair_coder` driver/nav, `broken_code`, `assessor`).
- `mentor/` — the mentor personas and authoring guide, plus `mentor/personalities/` (the
  selectable mentor voices: `warm`, `formal`, `socratic`, `mentor`) and
  `mentor/debrief_briefs/` (`debrief_brief_<kind>.md`: the "how this exercise works" briefing
  prefixed to a `get_exercise_session_detail` payload — loaded by the tool, not by a render
  site, because a mentor conversation can debrief exercises of several kinds in turn).
- `pipeline_workers/` — single-shot background LLM calls (evidence/objective extraction, material
  indexing, exercise drafting).
- `shared/` — consumer-neutral fragments injected into several prompts via a `{name}` placeholder
  so a shared standard has one source of truth (e.g. `verb_evidence_standards.md`, the verb →
  evidence-floor table injected into both `extract_learning_evidence.md` and `draft_exercise.md`).
  Each call site loads the fragment (`loader.load("verb_evidence_standards")`) and passes it as a
  render variable.

  **Two fragments are supplied by the loader instead** (`_AUTO_FRAGMENTS` in `prompt_loader.py`,
  currently just `message_formatting`): a template that declares `{message_formatting}` gets it
  with no kwarg at any call site. Passing a fragment by hand is right when using it is a *choice* —
  only some prompts grade against the verb floors. This one is not a choice: it says MIRA renders
  replies as Markdown and has no math renderer, which is true of every conversation and is not
  something the code assembling a persona's content knows about. Injected by hand it would be one
  forgotten kwarg away from a `KeyError` mid-turn, in front of a student. It is also why the rule
  is a fragment rather than a paragraph pasted into each persona: `\text{left}` contains what the
  loader reads as a `{left}` placeholder, harmless as a substituted *value* but fatal inside a
  template. Declare it in every persona a human talks to; never in a pipeline worker, whose output
  is parsed rather than rendered (`tests/test_message_formatting_fragment.py` holds both halves).

`PromptLoader.load(name)` takes the **flat stem** (e.g. `student_persona`) and resolves it to its
file by searching the tree recursively, so call sites never spell out the subdirectory. Stems must
therefore be unique across the whole directory. The `mentor/personalities/<key>.md` files are read
directly by path (`chat_service.py`), not via the loader.

### Conditional content

The app already knows which task it is about to run before it loads a prompt, so task-specific
guidance should be loaded only when relevant rather than shipped in every call. Two render-time
filters support this (both in `prompt_loader.py`):

- `<!--focus:LEVEL-->…<!--/focus:LEVEL-->` — keeps only the block matching the `focus=` value
  (used by the pair-coder personas).
- `<!--section:KEY-->…<!--/section:KEY-->` — keeps a block only when `KEY` is in the `sections=`
  set the call site passes; all other section blocks are dropped (markers always vanish).

**The call site owns flag derivation.** The function that renders must already hold everything
needed to compute the section set, so a prompt is never rendered missing a section it needs. Keep
the set of keys a call site can emit in a named constant and assert it `== loader.declared_sections(name)`
in a test (see `EVIDENCE_SECTION_KEYS` in `summarization/summarizer.py`) — this catches an orphaned
block (declared but never selected) and a stale flag (selected but absent). Gate a section on a
signal that is **stable for the session** (session kind, whether the exercise has hidden tests);
do not gate the cached system prefix on per-turn-volatile signals (e.g. active-assignment presence),
which would defeat conversation-persona caching.

## Live templates

Conversation personas (`exercise_personas/`, plus `mentor/`):
- `student_persona.md` — TA office-hours roleplay (AI plays the confused student).
- `pair_coder_driver_persona.md` / `pair_coder_nav_persona.md` — pair-programming personas.
- `ai_assisted_dev_persona.md` — AI-assisted development: the persona builds a CLI tool it was
  never given a specification for. It receives **only** the invocation contract, the open decision
  points, and the manager's behavioural instructions — deliberately no `{exercise_description}`,
  no hidden checks and no `{focus}`, and the template carries no placeholder for them, so a
  careless render kwarg cannot reintroduce the spec. Single behaviour, no focus blocks.
- `broken_code_persona.md` — buggy-starter-code coach (diagnose before fixing).
  The pair and broken-code templates take a `{sandbox_files}` block (the exercise's derived
  sandbox working directory; see `orchestration/prompt_context.py`). Unlike `{hidden_tests}`
  it is not privileged — the student sees the same list in their Files panel.
- `assessor_persona.md` — test-out assessor persona.
- `mentor/mentor_persona.md` — in-session popup mentor. Its `untargeted_exercise` section (selected
  when the exercise targets no objective) makes the task itself Socratic-only.
- `mentor/mentor_standalone_persona.md` — dedicated mentor chat with tool access.
- `mentor/mentor_standalone_opening.md` / `mentor/mentor_popup_opening.md` — how each mentor
  opens a conversation it starts itself. Rendered into the **greeting turn's**
  `<session_context>` as `<opening_guidance>`, not the system prompt: when they were persona
  sections present only on the greeting, the instructions changed on turn 1 and every
  conversation re-wrote its whole cached prefix there. The standalone file's sections
  (`first_meeting` / `returning` / `shared_exercises`) are `MENTOR_STANDALONE_OPENING_KEYS`.
- `mentor/mentor_exercise_authoring_guide.md` — guidance injected when the mentor drafts exercises.
  Two workflow sections, `purpose_gap` (targets an objective) and `purpose_extension` (practice no
  objective describes; targets nothing, names a `module_slug`), selected by the tool's `purpose`
  argument; both when it is omitted. Keys live in `AUTHORING_GUIDE_SECTION_KEYS`.
  Rendered (not merely loaded) so it can carry `{exercise_kind_evidence}`: the mentor picks a kind
  against the same verb×kind map the module review later judges the exercise by.

Pipeline workers (`pipeline_workers/`; structured output, no caching):
- `extract_learning_evidence.md` — turns a session transcript into per-objective evidence rows.
- `extract_testout_evidence.md` — evidence extraction for test-out sessions.
- `extract_course_objectives.md` — proposes candidate course objectives from materials.
- `index_course_materials.md` — produces per-objective material summaries (plus boundary-quote
  spans the backend resolves to exact material slices).
- `index_assignment.md` — the assignment section router: per section, keep the instructor's
  wording verbatim or compress background to a topic summary, and link assessed objectives.
- `draft_exercise.md` — drafts a new exercise from a manager brief. Its `untargeted` section is added
  when the manager drafts from a subject with no objectives.
- `review_exercise_evidence.md` — module-review AI check: judges, per targeted criterion,
  whether an exercise's actual content can elicit clear mastery evidence.

Shared fragments (`shared/`; injected via a `{name}` placeholder, one source of truth):
- `verb_evidence_standards.md` — verb → evidence-floor table (injected into
  `extract_learning_evidence.md`, `draft_exercise.md`, `review_exercise_evidence.md`).
- `exercise_kind_evidence.md` — verb×exercise-kind fit table + per-kind evidence
  strengths/pitfalls (injected into `review_exercise_evidence.md` and
  `mentor_exercise_authoring_guide.md`, so the map an exercise is authored against is the one it
  is later reviewed against). It covers `ai_assisted_dev`, which the mentor cannot create — the
  guide flags that column as informational rather than filtering the table.
