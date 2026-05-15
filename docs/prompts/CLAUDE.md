# Prompt Templates — Claude Code guidance

## Conventions

- AI persona configs live here as dedicated `.md` files — never inline persona instructions in Python code.
- `PromptLoader` caches each file at first access. **Prompt template changes require a backend restart** — `--reload` only watches `.py` files, so edits here are not picked up by a running server.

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
