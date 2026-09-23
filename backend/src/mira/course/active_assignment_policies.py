"""Default help-policy texts and the <help_policy> element the mentor reads per turn."""

from __future__ import annotations

DEFAULT_PRE_DUE_POLICY = (
    "This assignment is open. Discuss approaches, ask Socratic "
    "questions, and reference earlier course concepts freely. "
    "Do not write the solution. Do not produce the specific output "
    "the assignment asks for. If the student asks for the answer, "
    "explain that you will work through it with them after the due date."
)

DEFAULT_POST_DUE_POLICY = (
    "This assignment's due date has passed. You may discuss the "
    "solution fully, walk through implementations, and review the "
    "student's submitted work in detail."
)


def render_help_policy(assignment, *, is_pre_due: bool) -> str:
    """The <help_policy> element for one assignment in the phase it is in."""
    phase = "before_due" if is_pre_due else "after_due"
    default = DEFAULT_PRE_DUE_POLICY if is_pre_due else DEFAULT_POST_DUE_POLICY
    addendum = (
        assignment.pre_due_help_policy if is_pre_due else assignment.post_due_help_policy
    ) or ""
    body = default
    if addendum.strip():
        body += (
            "\nInstructor's addendum (authoritative where it conflicts with the above): "
            + addendum.strip()
        )
    return f'<help_policy assignment="{assignment.slug}" phase="{phase}">\n{body}\n</help_policy>'
