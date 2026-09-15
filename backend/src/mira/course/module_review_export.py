"""Server-rendered markdown export for a module review (design §11).

``render_review_markdown`` is pure and deterministic: findings are grouped by severity
(high → medium → low) and ordered within a group by ``created_at`` then ``id``. The
document is a static snapshot, so entity labels are rendered from the finding's own
``entity_refs`` uid+label snapshots (no live-existence lookup). Suppressed findings are
excluded from the severity sections; the trailing "Suppressed" section lists the module's
standing accepted/won't-fix suppressions (titles only)."""

from __future__ import annotations

from typing import Any

# Canonical pipeline order (design §2) so the check-summary table reads in the order the
# checks actually run; any unrecognised code is appended alphabetically for determinism.
_CHECK_ORDER = (
    "criterion_lint",
    "orphan_criterion",
    "dangling_reference",
    "untargeted_exercise",
    "sandbox_setup",
    "verb_kind_fit",
    "date_window",
    "material_support",
    "pipeline_freshness",
    "exercise_evidence",
)

_SEVERITY_ORDER = ("high", "medium", "low")
_SEVERITY_TITLE = {
    "high": "High severity",
    "medium": "Medium severity",
    "low": "Low severity",
}


def _inline(text: Any) -> str:
    """Collapse a value to a single line so it is safe inside a heading or table cell."""
    return " ".join(str(text).split())


def _cell(text: Any) -> str:
    """Escape a value for a markdown table cell (pipes would add spurious columns)."""
    return _inline(text).replace("|", r"\|")


def _entity_label(ref: dict) -> str:
    kind = ref.get("type", "entity")
    label = ref.get("label") or ref.get("uid") or ""
    return f"{kind}: {_inline(label)}"


def _finding_block(finding: Any) -> list[str]:
    lines: list[str] = []
    lines.append(
        f"### {_inline(finding.title)} — `{finding.check_code}` · {finding.state}"
    )
    lines.append("")
    lines.append(f"- **Source:** {finding.source}")
    if finding.entity_refs:
        entities = "; ".join(_entity_label(ref) for ref in finding.entity_refs)
        lines.append(f"- **Affected:** {entities}")
    lines.append(f"- **Why it matters:** {_inline(finding.explanation)}")
    if finding.proposed_resolution:
        lines.append(f"- **Proposed resolution:** {_inline(finding.proposed_resolution)}")
    if finding.applied_result:
        lines.append(f"- **Applied result:** {_inline(finding.applied_result)}")
    lines.append("")
    return lines


def _check_summary(check_status: dict) -> list[str]:
    lines = ["## Check summary", ""]
    if not check_status:
        lines.append("_No checks recorded._")
        lines.append("")
        return lines
    ordered = [code for code in _CHECK_ORDER if code in check_status]
    ordered += sorted(code for code in check_status if code not in _CHECK_ORDER)
    lines.append("| Check | Status | Error |")
    lines.append("|---|---|---|")
    for code in ordered:
        entry = check_status[code] or {}
        status = entry.get("status", "")
        error = entry.get("error", "")
        lines.append(f"| {_cell(code)} | {_cell(status)} | {_cell(error)} |")
    lines.append("")
    return lines


def render_review_markdown(
    review: Any,
    findings: list,
    module: Any,
    run: Any,
    suppressions: list,
) -> str:
    lines: list[str] = []
    lines.append(f"# Module review — {_inline(module.title)} ({_inline(run.title)})")
    lines.append("")
    lines.append(f"- **Module:** {_inline(module.title)} (`{module.slug}`)")
    lines.append(f"- **Run:** {_inline(run.title)} (`{run.slug}`)")
    lines.append(f"- **Started:** {review.started_at}")
    lines.append(f"- **Finished:** {review.finished_at or '—'}")
    lines.append(f"- **Status:** {review.status}")
    lines.append(f"- **Model:** {review.model or '—'}")
    if review.error:
        lines.append(f"- **Error:** {_inline(review.error)}")
    lines.append("")

    lines.extend(_check_summary(review.check_status))

    active = [f for f in findings if f.state != "suppressed"]
    by_severity: dict[str, list] = {sev: [] for sev in _SEVERITY_ORDER}
    for finding in active:
        by_severity.setdefault(finding.severity, []).append(finding)

    for severity in _SEVERITY_ORDER:
        group = sorted(by_severity[severity], key=lambda f: (f.created_at, f.id))
        lines.append(f"## {_SEVERITY_TITLE[severity]} ({len(group)})")
        lines.append("")
        if not group:
            lines.append("_None._")
            lines.append("")
            continue
        for finding in group:
            lines.extend(_finding_block(finding))

    lines.append(f"## Suppressed ({len(suppressions)})")
    lines.append("")
    if not suppressions:
        lines.append("_None._")
        lines.append("")
    else:
        for suppression in suppressions:
            lines.append(f"- {_inline(suppression.title)}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
