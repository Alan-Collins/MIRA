"""Rendering the sandbox environment for a persona's system prompt.

The mentor writes ``starter_code`` and ``before_script``, so it must know what
the sandbox provides — otherwise it hands a student ``import pandas`` for an
image without pandas.

What it is told is the **manager-authored description and package tags**, never
the Dockerfile. The Dockerfile is the wrong input three ways: it is noisy (apt
incantations, layer tricks, ``--no-install-recommends``), it would burn tokens
in every cached prompt prefix, and it pins exact versions the manager may not
have meant to advertise. One line of prose plus a package list is what a model
can actually act on.

The block is session-stable, so it sits in the cached prefix and costs nothing
per turn.
"""

from __future__ import annotations

from typing import Iterable


def render_sandbox_env_block(images: Iterable) -> str:
    """Describe the sandbox images in scope, for a system-prompt section.

    Returns an empty string when there is nothing to say, so the caller can omit
    the section entirely rather than render an empty heading.
    """
    images = [i for i in images if i is not None]
    if not images:
        return ""

    lines = [
        "Code you write runs in a sandboxed container with **no network access** "
        "and a short time limit. Only the packages listed below are available — "
        "never write code that installs, downloads, or fetches anything.",
        "",
    ]
    for image in images:
        header = f"- **{image.title}**"
        if getattr(image, "description", ""):
            header += f" — {image.description}"
        lines.append(header)
        packages = list(getattr(image, "packages", []) or [])
        if packages:
            lines.append(f"  Available packages: {', '.join(packages)}.")
        else:
            lines.append("  Python standard library only — no third-party packages.")
    return "\n".join(lines)
