# Prompt Templates AGENTS

This directory holds prompt templates used by backend personas and pipeline workers. Keep prompt
instructions here rather than embedding them inline in Python code.

## Important Notes

- Prompt template changes require a backend restart to take effect. The backend reload setup does
  not automatically pick up `.md` changes in this directory.
- If you change prompt content that depends on shared marker conventions, update every affected
  template together.

## Learning Profile Marker Warning

The templates `summarize_session.md`, `merge_persona.md`, and `merge_unified.md` share a common
marker vocabulary. Do not change marker names or marker formatting in only one file.
