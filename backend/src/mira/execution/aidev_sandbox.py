"""Sandbox composition for ``ai_assisted_dev`` runs.

The student's probe script and the persona's tool run in the same container, so
"the student cannot read the code" has to survive a filesystem they control. The
answer is to never put the source there: the setup script writes the ``.py``,
compiles it, and deletes it, leaving only bytecode.

That closes two leaks at once. ``cat``/``inspect.getsource`` yield bytes, and —
the one that would otherwise fire constantly — a traceback from inside the tool
prints its file and line number but *not* the offending source line, because
CPython needs the ``.py`` to render it. Tracebacks stay diagnostic without
leaking. Disassembling the bytecode remains possible; that is accepted residual
risk, on the same footing as the hidden-test sentinel nonce, since a student who
reaches for ``dis`` has done more work than the exercise asked of them.

Know the boundary precisely, because it is not "the code is hidden": a ``.pyc``
stores **string literals and identifier names verbatim**, so ``grep`` on the
bytecode still yields help text, error messages, and function names. What it does
not yield is control flow — and control flow is where an exercise's divergences
live ("what happens on a blank line"). Bytecode conceals logic, not vocabulary.
The authoring consequence is that a decision point must turn on *behaviour*, not
on which message the tool prints; a "which wording does it use" point is
greppable and should not be written.

Compilation happens inside the sandbox rather than on the host because a ``.pyc``
is locked to the CPython version that wrote it, and managers choose their own
runner images.

Everything is installed under ``/sandbox/bin``, which the runner creates
world-writable on every run, because it is the *only* path that satisfies all
three constraints at once: the container runs as ``nobody`` with no
capabilities, so every root-owned directory is read-only to it; the tmpfs mounts
it can write (``/tmp``, ``/var/tmp``) are mounted ``noexec``, so a shim there
cannot be invoked; and it must sit outside ``/sandbox/data``, or the tool would
appear in the student's own file listing.
"""

from __future__ import annotations

import re

from .types import SANDBOX_BIN_DIR

_HEREDOC = "MIRA_AIDEV_SOLUTION_EOF"
_LAUNCH_HEREDOC = "MIRA_AIDEV_LAUNCH_EOF"
SOLUTION_DIR = SANDBOX_BIN_DIR
SOLUTION_STEM = "solution"
LAUNCHER_STEM = "_mira_launch"

# A contract looks like ``seqstat <file> [--min-length N]``; the tool name is the
# leading token. Restricted to characters that are safe as both a filename and a
# shell word, so a malformed contract can't inject into the setup script.
_TOOL_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# Names the shim must never take. The shim is written into a directory that goes
# on the front of ``PATH`` and itself invokes an interpreter, so a contract
# written ``python3 seqstat.py <file>`` would install ``python3`` ahead of the
# real one — which the shim then re-resolves to itself, execing in a loop until
# the run times out. The shim resolves ``python3`` absolutely as well; this is
# the half that tells the *author* their contract is wrong, at save time, rather
# than leaving a wedged exercise to be discovered by a student.
_RESERVED_TOOL_NAMES = frozenset(
    {"python", "python2", "python3", "sh", "bash", "dash", "env", "exec"}
)


def tool_name_from_contract(contract: str | None) -> str | None:
    """The invoked command name from an invocation contract, or None.

    Returns None for an empty or unusable contract rather than guessing: without
    a name there is no shim to install, and the student's probe failing with
    "command not found" is a clearer signal than a tool installed under a name
    nobody expected.
    """
    first = (contract or "").strip().split()
    if not first:
        return None
    name = first[0]
    if name in _RESERVED_TOOL_NAMES:
        return None
    return name if _TOOL_NAME_RE.match(name) else None


def _launcher_source(tool_name: str) -> str:
    """The Python entry point the shim runs, in place of the bytecode itself.

    ``python3 solution.pyc`` leaves ``sys.argv[0]`` as the bytecode path, and
    ``argparse`` derives ``prog`` from it — so a persona that obeys the
    invocation contract to the letter still prints ``usage: solution.pyc``, a
    name the student cannot type. The tool's own name has to be set before its
    code runs, which means running it from inside Python rather than handing the
    file to the interpreter.

    ``run_module(..., alter_sys=False)`` is the only form that preserves it:
    ``run_path`` resets ``argv[0]`` to the path it was given, quietly undoing
    the whole thing, and ``alter_sys=True`` does the same from the module's
    ``__file__``.

    The traceback handling earns its place. Without it every uncaught exception
    in the tool prints this file's frame and two of ``runpy``'s above the one
    the student cares about — noise in the exact output an ``ai_assisted_dev``
    probe exists to read. Trimming them restores what running the bytecode
    directly used to print. ``SystemExit`` re-raises untouched so the tool's own
    exit code survives.
    """
    return f'''"""Run the tool under the name the student types, not the file it lives in."""
import runpy
import sys
import traceback

_TOOL = "{tool_name}"


def _is_plumbing(filename):
    # Matched by name rather than against `runpy.__file__`: a frozen stdlib
    # reports its frames as "<frozen runpy>" while `__file__` still points at
    # the source, so comparing the two silently trims nothing.
    return (
        filename == __file__
        or filename == "<frozen runpy>"
        or filename.endswith("runpy.py")
    )


sys.argv[0] = _TOOL
sys.path.insert(0, "{SOLUTION_DIR}")

try:
    runpy.run_module("{SOLUTION_STEM}", run_name="__main__", alter_sys=False)
except SystemExit:
    raise
except BaseException:
    exc_type, exc, tb = sys.exc_info()
    while tb is not None and _is_plumbing(tb.tb_frame.f_code.co_filename):
        tb = tb.tb_next
    traceback.print_exception(exc_type, exc, tb)
    sys.exit(1)
'''


def build_solution_install_script(solution: str, tool_name: str | None) -> str:
    """Setup-script lines that install the persona's tool as bytecode only.

    ``compileall -b`` writes ``solution.pyc`` beside the source rather than into
    ``__pycache__``. That legacy layout is what makes a sourceless ``import
    solution`` work, so library mode gets the same concealment for free —
    reached through the exported ``PYTHONPATH``, since the bytecode does not sit
    in the working directory.

    The shim goes on ``PATH`` by export rather than by being written into a
    system directory: the sandbox forbids writing to one, and the runner already
    re-imports the setup script's exported environment before running the
    student's script, so an exported ``PATH`` reaches the probe and the checks.

    It runs the tool through ``_launcher_source`` rather than handing the
    bytecode straight to the interpreter, so the tool answers to its contract
    name. The interpreter is resolved with ``command -v`` *before* the export,
    while ``PATH`` is still the image's own: a shim that reached ``python3``
    through ``PATH`` could find itself if one were ever installed under that
    name, and an exec loop is a much worse failure than a missing tool.
    """
    quoted = _HEREDOC
    lines = [
        f"mkdir -p {SOLUTION_DIR}",
        f"cat > {SOLUTION_DIR}/{SOLUTION_STEM}.py <<'{quoted}'",
        solution,
        quoted,
        # Compile, then remove the source. The `&&` matters: leaving a readable
        # .py behind because compilation failed would silently undo the whole
        # mechanism, so a failed compile must leave no tool at all.
        f"python3 -m compileall -b -q {SOLUTION_DIR}/{SOLUTION_STEM}.py"
        f" && rm -f {SOLUTION_DIR}/{SOLUTION_STEM}.py",
        f'export PYTHONPATH="{SOLUTION_DIR}:$PYTHONPATH"',
    ]
    if tool_name:
        shim = f"{SOLUTION_DIR}/{tool_name}"
        launcher = f"{SOLUTION_DIR}/{LAUNCHER_STEM}.py"
        lines += [
            f"cat > {launcher} <<'{_LAUNCH_HEREDOC}'",
            _launcher_source(tool_name),
            _LAUNCH_HEREDOC,
            'MIRA_PYTHON="$(command -v python3 || echo python3)"',
            f"printf '#!/bin/sh\\nexec %s {launcher} \"$@\"\\n' \"$MIRA_PYTHON\" > {shim}",
            f"chmod 0755 {shim}",
            f'export PATH="{SOLUTION_DIR}:$PATH"',
        ]
    return "\n".join(lines)


def compose_before_script(
    exercise_before_script: str | None,
    solution: str | None,
    contract: str | None,
) -> str | None:
    """The exercise's own setup followed by the tool install.

    Order matters: the exercise's script may create the data files the student
    probes with, and the tool install must not depend on them. Returns the
    exercise's script unchanged when the persona has not written any code yet, so
    a student can still build input files before the tool exists.
    """
    if not (solution or "").strip():
        return exercise_before_script
    install = build_solution_install_script(
        solution, tool_name_from_contract(contract)
    )
    if not (exercise_before_script or "").strip():
        return install
    return f"{exercise_before_script}\n{install}"
