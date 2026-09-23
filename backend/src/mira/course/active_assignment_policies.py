"""Assignment help policies: the defaults, and the <help_policy> element the mentor reads per turn.

The instructor's own policy text, when set, *is* the policy — it replaces the default
rather than amending it. There is deliberately no fixed rule above it: a mentor that
refuses assignment help sends the student to another AI for the answer, while one
that helps but makes the student lead keeps them learning. Where an instructor wants
restrictions, they write them.
"""

from __future__ import annotations

DEFAULT_PRE_DUE_POLICY = (
    "Help with anything the student asks about this assignment — concepts, their "
    "approach, reading errors, debugging, reviewing their code — but the student leads. "
    "Ask what they think before you tell them, build on their ideas rather than "
    "replacing them, and when they are stuck give the smallest step that gets them "
    "moving. Avoid handing over an answer unless it is clear they already understand "
    "it; when they ask for one outright, work through it with them instead, checking "
    "they understand each step and why."
)

DEFAULT_POST_DUE_POLICY = (
    "This assignment's due date has passed. You may discuss the "
    "solution fully, walk through implementations, and review the "
    "student's submitted work in detail."
)


def help_policy_text(assignment, *, is_pre_due: bool) -> str:
    """The policy in force for the assignment's phase: the instructor's, else the default."""
    own = (
        assignment.pre_due_help_policy if is_pre_due else assignment.post_due_help_policy
    ) or ""
    if own.strip():
        return own.strip()
    return DEFAULT_PRE_DUE_POLICY if is_pre_due else DEFAULT_POST_DUE_POLICY


def render_help_policy(assignment, *, is_pre_due: bool) -> str:
    """The <help_policy> element for one assignment in the phase it is in."""
    phase = "before_due" if is_pre_due else "after_due"
    body = help_policy_text(assignment, is_pre_due=is_pre_due)
    return f'<help_policy assignment="{assignment.slug}" phase="{phase}">\n{body}\n</help_policy>'
