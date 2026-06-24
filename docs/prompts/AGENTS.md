# Prompt Templates AGENTS

This directory holds prompt templates used by backend personas and pipeline workers. Keep prompt
instructions here rather than embedding them inline in Python code.

## Important Notes

- Prompt template changes require a backend restart to take effect. The backend reload setup does
  not automatically pick up `.md` changes in this directory.
- Task-specific guidance can be wrapped in `<!--section:KEY-->…<!--/section:KEY-->` blocks that the
  loader keeps only when the call site selects `KEY`. See the "Conditional content" section of
  `CLAUDE.md` in this directory.

See `CLAUDE.md` in this directory for the list of live templates and what each one drives.
