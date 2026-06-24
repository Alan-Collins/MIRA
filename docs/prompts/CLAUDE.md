# Prompt Templates — Claude Code guidance

## Conventions

- AI persona configs live here as dedicated `.md` files — never inline persona instructions in Python code.
- `PromptLoader` caches each file at first access. **Prompt template changes require a backend restart** — `--reload` only watches `.py` files, so edits here are not picked up by a running server.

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

Conversation personas:
- `student_persona.md` — TA office-hours roleplay (AI plays the confused student).
- `pair_coder_driver_persona.md` / `pair_coder_nav_persona.md` — pair-programming personas.
- `mentor_persona.md` — in-session popup mentor.
- `mentor_standalone_persona.md` — dedicated mentor chat with tool access.
- `manager_assistant_persona.md` — manager-facing analytics + course-setup assistant.

Pipeline workers (structured output, no caching):
- `extract_learning_evidence.md` — turns a session transcript into per-objective evidence rows.
- `extract_manager_insights.md` — turns a session into manager-analytics fields.
- `merge_manager_student_profile.md` — rebuilds the per-student manager profile from accumulated insights.
- `extract_course_objectives.md` — proposes candidate course objectives from materials.
- `index_course_materials.md` — produces per-objective material summaries.
- `screen_manager_prompt.md` — pre-save safety screen for manager-authored exercise prompts.
