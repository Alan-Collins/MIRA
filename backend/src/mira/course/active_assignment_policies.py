"""Default policy texts and renderer for the <active_assignment> mentor system-prompt block."""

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


def render_active_assignment_block(
    *,
    assignment_slug: str,
    due_at: str,
    is_pre_due: bool,
    manager_addendum: str | None,
) -> str:
    """Render an <active_assignment> XML block for the mentor system prompt."""
    policy_text = DEFAULT_PRE_DUE_POLICY if is_pre_due else DEFAULT_POST_DUE_POLICY
    policy_tag = "pre_due_policy" if is_pre_due else "post_due_policy"
    addendum_inner = manager_addendum.strip() if manager_addendum else ""
    return (
        f'<active_assignment slug="{assignment_slug}" due_at="{due_at}">\n'
        f"  <{policy_tag}>\n"
        f"    {policy_text}\n"
        f"  </{policy_tag}>\n"
        f"  <manager_addendum>{addendum_inner}</manager_addendum>\n"
        f"</active_assignment>"
    )
