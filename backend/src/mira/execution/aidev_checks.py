"""Per-check execution for ``ai_assisted_dev`` submissions.

``hidden_tests.py`` runs one script and reports one verdict, which is all pair
coding needs. This kind reports "3 of 7 failed" and reveals one check's message
at a time, and neither is derivable from a single exit code — so checks are
authored as a list and run inside one container with a per-check result marker.

One container, not one per check: a submission is a student-facing action and N
sequential container starts would make it feel broken. The markers carry the
granularity instead.

Nothing here is ever shown to the student directly. The parsed output is the
server's, and only a check the student spends a reveal on surfaces its message.
"""

from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass


@dataclass(frozen=True)
class CheckOutcome:
    check_uid: str
    label: str
    passed: bool
    message: str


def generate_marker() -> str:
    """A per-run marker so authored check output cannot forge a verdict.

    A check that printed the marker text itself would otherwise be able to
    report a pass it did not earn — the same threat the hidden-test sentinel
    nonce answers.
    """
    return f"__MIRA_AIDEV_{secrets.token_hex(12)}"


def build_check_script(checks: list[dict], marker: str) -> str:
    """A bash script running every check, each fenced by result markers.

    Each check runs in a subshell so a check that exits, sets ``-e``, or changes
    directory cannot take the rest of the run down with it. stdout and stderr are
    merged because an assertion's message may arrive on either.
    """
    parts: list[str] = []
    for check in checks:
        uid = str(check.get("check_uid", ""))
        code = str(check.get("code", ""))
        parts.append(
            f"__mira_out=$( {{ \n{code}\n }} 2>&1 ); __mira_rc=$?\n"
            f'if [ "$__mira_rc" -eq 0 ]; then __mira_status=PASS; else __mira_status=FAIL; fi\n'
            f'echo "{marker} BEGIN {uid} $__mira_status"\n'
            f'printf "%s\\n" "$__mira_out"\n'
            f'echo "{marker} END {uid}"\n'
        )
    # Always exit 0: the script's own status says nothing useful once each check
    # reports its own, and a non-zero exit would read as a runner failure.
    parts.append("exit 0\n")
    return "\n".join(parts)


def parse_check_output(
    stdout: str, checks: list[dict], marker: str
) -> list[CheckOutcome]:
    """Pair each check with its verdict and captured output.

    A check whose markers are missing (the run died partway, or the container was
    killed) counts as failed with an explanatory message rather than being
    dropped: silently shrinking the denominator would tell a student they had
    passed everything that ran.
    """
    begin_re = re.compile(
        rf"^{re.escape(marker)} BEGIN (\S+) (PASS|FAIL)$", re.MULTILINE
    )
    outcomes: dict[str, tuple[bool, str]] = {}
    for match in begin_re.finditer(stdout):
        uid, status = match.group(1), match.group(2)
        end = stdout.find(f"{marker} END {uid}", match.end())
        body = stdout[match.end():end] if end != -1 else stdout[match.end():]
        outcomes[uid] = (status == "PASS", body.strip())

    results: list[CheckOutcome] = []
    for check in checks:
        uid = str(check.get("check_uid", ""))
        label = str(check.get("label", "")) or uid
        passed, message = outcomes.get(
            uid, (False, "This check did not run to completion.")
        )
        results.append(
            CheckOutcome(check_uid=uid, label=label, passed=passed, message=message)
        )
    return results


def strip_check_markers(stdout: str, marker: str) -> str:
    """The run's output with the per-check result markers taken out.

    For showing a manager the raw stdout of a check run: the markers are MIRA's
    own bookkeeping, and a screenful of ``__MIRA_AIDEV_<hex> BEGIN`` lines buries
    the output they were added to delimit.
    """
    return "".join(
        line for line in stdout.splitlines(keepends=True) if marker not in line
    )


def decode_checks(raw: str | None) -> list[dict]:
    """The exercise's authored checks, or an empty list when unusable."""
    try:
        value = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    if not isinstance(value, list):
        return []
    return [
        item for item in value
        if isinstance(item, dict) and str(item.get("code", "")).strip()
    ]
