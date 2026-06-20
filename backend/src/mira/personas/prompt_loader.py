"""Loads and caches ``docs/prompts/*.md`` templates with named placeholders.

Templates use ``{name}`` placeholders. Only identifiers matching the regex
``[A-Za-z_][A-Za-z0-9_]*`` are substituted; any other brace usage is left
untouched, so prompt bodies can safely contain code-like snippets without
needing to double up braces.
"""

from __future__ import annotations

import re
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


class PromptLoader:
    def __init__(self, prompts_dir: str | Path) -> None:
        self._dir = Path(prompts_dir)
        self._cache: dict[str, str] = {}

    @property
    def prompts_dir(self) -> Path:
        return self._dir

    def load(self, name: str) -> str:
        if name not in self._cache:
            self._cache[name] = (self._dir / f"{name}.md").read_text(encoding="utf-8")
        return self._cache[name]

    def render(self, name: str, /, **ctx: str) -> str:
        template = self.load(name)
        if "focus" in ctx:
            template = _filter_focus_blocks(template, str(ctx["focus"]))

        def _sub(m: re.Match[str]) -> str:
            key = m.group(1)
            if key not in ctx:
                raise KeyError(f"missing placeholder {key!r} in prompt {name!r}")
            # Callers may pass non-str context (e.g. a numeric user_id); the
            # substituted value must be a string for re.sub.
            return str(ctx[key])

        return _PLACEHOLDER_RE.sub(_sub, template)
