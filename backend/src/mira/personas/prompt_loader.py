"""Loads and caches ``backend/prompts/**/*.md`` templates with named placeholders.

Templates use ``{name}`` placeholders. Only identifiers matching the regex
``[A-Za-z_][A-Za-z0-9_]*`` are substituted; any other brace usage is left
untouched, so prompt bodies can safely contain code-like snippets without
needing to double up braces.

Prompts are organised into subdirectories (``exercise_personas/``, ``mentor/``,
``pipeline_workers/``), but call sites still reference a template by its flat
stem (e.g. ``student_persona``); :meth:`PromptLoader.load` resolves the stem to
its file by searching the tree recursively. Stems are therefore required to be
unique across the whole prompts directory.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from pathlib import Path

_PLACEHOLDER_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")

# Focus-conditional blocks: ``<!--focus:LEVEL-->…<!--/focus:LEVEL-->``. When a
# ``focus`` value is supplied to ``render``, only the block matching that level
# is kept (unwrapped); the others are dropped. This lets a template carry all
# interaction-focus variants side by side while the model only ever sees the
# one configured for the exercise.
_FOCUS_BLOCK_RE = re.compile(
    r"[ \t]*<!--focus:(\w+)-->\n?(.*?)\n?[ \t]*<!--/focus:\1-->[ \t]*\n?",
    re.DOTALL,
)


def _filter_focus_blocks(template: str, focus: str) -> str:
    def _sub(m: re.Match[str]) -> str:
        return m.group(2) if m.group(1) == focus else ""

    return _FOCUS_BLOCK_RE.sub(_sub, template)


# Named conditional sections: ``<!--section:KEY-->…<!--/section:KEY-->``. The
# call site already knows which task it is about to run, so it passes the set of
# section KEYs that apply; a block survives (unwrapped) iff its KEY is selected,
# every other section block is dropped. This lets a template carry task-specific
# guidance side by side while the model only ever sees the relevant slices.
_SECTION_BLOCK_RE = re.compile(
    r"[ \t]*<!--section:(\w+)-->\n?(.*?)\n?[ \t]*<!--/section:\1-->[ \t]*\n?",
    re.DOTALL,
)
# Matches just the opening marker, for introspection.
_SECTION_OPEN_RE = re.compile(r"<!--section:(\w+)-->")


def _filter_section_blocks(template: str, active: set[str]) -> str:
    def _sub(m: re.Match[str]) -> str:
        return m.group(2) if m.group(1) in active else ""

    return _SECTION_BLOCK_RE.sub(_sub, template)


# Shared fragments the loader supplies itself when a template declares them, so
# a call site that forgets one cannot exist. Most fragments are the call site's
# choice — only some prompts grade against the verb floors, so those pass
# ``verb_evidence_standards`` by hand. These are not a choice: they describe how
# MIRA renders what the model writes, which is the same in every conversation
# and unknown to whoever is assembling a persona's content. A forgotten kwarg
# would raise KeyError mid-turn, in front of a student, for a rule no call site
# had an opinion about.
_AUTO_FRAGMENTS: frozenset[str] = frozenset({"message_formatting"})


class PromptLoader:
    def __init__(self, prompts_dir: str | Path) -> None:
        self._dir = Path(prompts_dir)
        self._cache: dict[str, str] = {}
        self._paths: dict[str, Path] = {}

    @property
    def prompts_dir(self) -> Path:
        return self._dir

    def _resolve(self, name: str) -> Path:
        """Find ``{name}.md`` anywhere under the prompts directory.

        Templates live in grouped subdirectories but are referenced by their
        flat stem, so resolve by recursive search. Stems must be unique across
        the tree; an ambiguous or missing stem is a configuration error.
        """
        if name not in self._paths:
            matches = sorted(self._dir.glob(f"**/{name}.md"))
            if not matches:
                raise FileNotFoundError(
                    f"prompt template {name!r} not found under {self._dir}"
                )
            if len(matches) > 1:
                joined = ", ".join(str(p) for p in matches)
                raise ValueError(
                    f"ambiguous prompt template {name!r}; matches: {joined}"
                )
            self._paths[name] = matches[0]
        return self._paths[name]

    def load(self, name: str) -> str:
        if name not in self._cache:
            self._cache[name] = self._resolve(name).read_text(encoding="utf-8")
        return self._cache[name]

    def declared_sections(self, name: str) -> set[str]:
        """Section KEYs annotated in the template via ``<!--section:KEY-->``.

        Lets a call site assert its set of derivable section flags matches what
        the file actually declares, so an orphaned block (declared but never
        selected) or a stale flag (selected but absent) is caught by a test."""
        return set(_SECTION_OPEN_RE.findall(self.load(name)))

    def render(
        self, name: str, /, *, sections: Iterable[str] | None = None, **ctx: str
    ) -> str:
        template = self.load(name)
        if "focus" in ctx:
            template = _filter_focus_blocks(template, str(ctx["focus"]))
        if sections is not None:
            template = _filter_section_blocks(template, set(sections))

        def _sub(m: re.Match[str]) -> str:
            key = m.group(1)
            if key not in ctx:
                if key in _AUTO_FRAGMENTS:
                    # Substituted as a value, so its own braces (`\text{left}`)
                    # are never rescanned as placeholders — which is why the rule
                    # is a fragment rather than a paragraph copied into nine
                    # templates, where it would raise KeyError on every turn.
                    return self.load(key)
                raise KeyError(f"missing placeholder {key!r} in prompt {name!r}")
            # Callers may pass non-str context (e.g. a numeric user_id); the
            # substituted value must be a string for re.sub.
            return str(ctx[key])

        return _PLACEHOLDER_RE.sub(_sub, template)
