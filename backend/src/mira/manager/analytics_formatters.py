"""Render ManagerAnalyticsService payloads into the text the manager-assistant
LLM reads. Kept next to the service that produces these payloads."""

from __future__ import annotations

from typing import Any


def format_cohort_overview(payload: dict[str, Any]) -> str:
    totals = payload.get("totals", {})
    lines = [
        "Cohort overview",
        f"- sessions: {totals.get('session_count', 0)}",
        f"- students: {totals.get('student_count', 0)}",
        f"- exercises: {totals.get('exercise_count', 0)}",
        f"- flagged concerns: {totals.get('concern_count', 0)}",
    ]
    missed = payload.get("most_missed_topics", [])
    if missed:
        lines.append("Most missed topics:")
        for item in missed[:5]:
            link = item.get("evidence_link")
            link_text = f" Evidence: [Session summary]({link})" if link else ""
            lines.append(
                f"- {item.get('topic')}: {item.get('session_count', 0)} sessions, {item.get('user_count', 0)} students.{link_text}"
            )
    progress = payload.get("topic_progress", [])
    if progress:
        lines.append("Topic progress:")
        for item in progress[:5]:
            lines.append(
                f"- {item.get('topic')}: improved={item.get('improved_count', 0)}, "
                f"mastered={item.get('mastered_count', 0)}, students={item.get('student_count', 0)}. "
                f"Cite: [Session summary]({item.get('evidence_link')})"
            )
    objectives = payload.get("objectives", {})
    if isinstance(objectives, dict):
        distribution = objectives.get("mastery_distribution", [])
        if distribution:
            lines.append("Objective mastery distribution:")
            for item in distribution[:8]:
                lines.append(
                    f"- {item.get('objective_slug')}: mastered={item.get('mastered_count', 0)}, "
                    f"misconception={item.get('misconception_count', 0)}, "
                    f"students={item.get('student_count', 0)}. "
                    f"Cite: [Evidence]({item.get('evidence_link')})"
                )
        completion = objectives.get("exercise_completion_vs_mastery", [])
        if completion:
            lines.append("Completion versus mastery:")
            for item in completion[:5]:
                lines.append(
                    f"- {item.get('exercise_title') or item.get('exercise_id')}: "
                    f"completed={item.get('completed_count', 0)}, "
                    f"mastered_students={item.get('mastered_student_count', 0)}, "
                    f"completed_without_mastery={item.get('completed_without_mastery_count', 0)}. "
                    f"Cite: [Evidence]({item.get('evidence_link')})"
                )
    return "\n".join(lines)


def format_student_search(payload: dict[str, Any]) -> str:
    items = payload.get("items", [])
    if not items:
        return "No students matched the requested filters."
    lines = ["Student search results:"]
    for item in items[:20]:
        topics = item.get("topics", [])
        topic_text = ", ".join(
            f"{topic.get('topic')}={topic.get('current_state')} ({topic.get('trend')})"
            for topic in topics[:5]
            if isinstance(topic, dict)
        ) or "no tracked topics"
        lines.append(
            f"- user_id: {item.get('user_id')}; username: {item.get('username')}; "
            f"preferred_name: {item.get('preferred_name') or 'None'}; "
            f"active_concerns={item.get('active_concern_count', 0)}; topics: {topic_text}. "
            f"Summary: {item.get('manager_profile_summary') or 'No manager profile summary yet.'}"
        )
    return "\n".join(lines)


def format_student_overview(payload: dict[str, Any]) -> str:
    lines = [
        f"Student overview for user_id {payload.get('user_id')}",
        f"- username: {payload.get('username')}",
        f"- preferred name: {payload.get('preferred_name') or 'None'}",
        f"- manager profile summary: {payload.get('manager_profile_summary') or 'None'}",
        f"- mentor sessions: {payload.get('mentor_session_count', 0)}",
        f"- high repeat mentor: {payload.get('high_repeat_mentor')}",
    ]
    manager_profile = payload.get("manager_profile")
    objective_states = payload.get("objective_states", [])
    if objective_states:
        lines.append("Objective states:")
        for item in objective_states[:10]:
            assistance = item.get("assistance_context")
            assistance_text = f", assistance_context={assistance}" if assistance else ""
            lines.append(
                f"- {item.get('objective_slug')}: state={item.get('current_status')}, "
                f"trend={item.get('trend')}{assistance_text}. Cite: [Evidence]({item.get('evidence_link')})"
            )
    if isinstance(manager_profile, dict):
        topics = manager_profile.get("topics", [])
        if topics:
            lines.append("Current topic states:")
            for item in topics[:10]:
                if isinstance(item, dict):
                    lines.append(
                        f"- {item.get('topic')}: state={item.get('current_state')}, trend={item.get('trend')}, "
                        f"latest_conv_id={item.get('latest_conv_id')}"
                    )
        recommendations = manager_profile.get("support_recommendations", [])
        if recommendations:
            lines.append("Support recommendations:")
            for item in recommendations[:5]:
                if isinstance(item, dict):
                    lines.append(f"- {item.get('topic') or 'general'}: {item.get('recommendation')}")
    active = payload.get("active_concerns", [])
    reduced = payload.get("reduced_concerns", [])
    if active:
        lines.append("Active concerns:")
        for item in active[:10]:
            lines.append(
                f"- category={item.get('category')}, topic={item.get('topic') or 'None'}, "
                f"severity={item.get('severity')}. Cite: [Transcript]({item.get('evidence_link')})"
            )
    if reduced:
        lines.append("Reduced concerns:")
        for item in reduced[:10]:
            lines.append(
                f"- category={item.get('category')}, topic={item.get('topic') or 'None'}, "
                f"severity={item.get('severity')}. Cite: [Transcript]({item.get('evidence_link')})"
            )
    exercises = payload.get("exercises", [])
    if exercises:
        lines.append("Exercises:")
        for item in exercises[:10]:
            lines.append(
                f"- {item.get('title')} (exercise_id {item.get('exercise_id')}): "
                f"status={item.get('latest_status')}, effectiveness={item.get('latest_effectiveness')}, "
                f"topics={', '.join(item.get('difficulty_topics', [])) or 'none'}. "
                f"Cite: [{item.get('title')} evidence]({item.get('evidence_link')})"
            )
    confusion = payload.get("completed_followed_by_persistent_confusion", [])
    if confusion:
        lines.append("Completed followed by persistent confusion:")
        for item in confusion[:10]:
            lines.append(
                f"- exercise_id {item.get('exercise_id')}; topics={', '.join(item.get('topics', [])) or 'none'}; "
                f"summary: [Session summary]({item.get('summary_link')})"
            )
    return "\n".join(lines)


def format_exercise_overview(payload: dict[str, Any]) -> str:
    lines = [
        f"Exercise overview for exercise_id {payload.get('exercise_id')}",
        f"- title: {payload.get('title')}",
        f"- description: {payload.get('description') or 'None'}",
        f"- outcome counts: {payload.get('outcome_counts')}",
        f"- popup usage: sessions={payload.get('popup_session_count', 0)}, "
        f"students={payload.get('popup_user_count', 0)}",
    ]
    students = payload.get("students", [])
    if students:
        lines.append("Students:")
        for item in students[:10]:
            lines.append(
                f"- user_id {item.get('user_id')} ({item.get('username') or 'unknown'}): "
                f"status={item.get('latest_status')}, effectiveness={item.get('latest_effectiveness')}, "
                f"persistent_confusion={item.get('persistent_confusion')}. "
                f"Cite: [Session summary]({item.get('evidence_link')})"
            )
    return "\n".join(lines)


def format_concerns(payload: dict[str, Any]) -> str:
    items = payload.get("items", [])
    if not items:
        return "No evidence-backed concern flags were found."
    lines = ["Flagged concerns:"]
    for item in items[:20]:
        reviewed = item.get("reviewed_at")
        reviewed_note = f" reviewed (cleared by manager on {reviewed})." if reviewed else ""
        lines.append(
            f"- user_id {item.get('user_id')} ({item.get('username') or 'unknown'}), "
            f"status={item.get('status', 'active')}, category={item.get('category')}, "
            f"topic={item.get('topic') or 'None'}, severity={item.get('severity')}.{reviewed_note} "
            f"Evidence excerpt: {item.get('evidence_excerpt')}. "
            f"Cite: [Transcript]({item.get('evidence_link')})"
        )
    return "\n".join(lines)


def format_topic_overview(payload: dict[str, Any]) -> str:
    lines = [
        f"Topic overview: {payload.get('topic')}",
        f"- sessions: {payload.get('session_count', 0)}",
        f"- students: {payload.get('student_count', 0)}",
    ]
    progress = payload.get("progress", [])
    if progress:
        for item in progress[:5]:
            lines.append(
                f"- {item.get('topic')}: improved={item.get('improved_count', 0)}, "
                f"mastered={item.get('mastered_count', 0)}, worsened={item.get('worsened_count', 0)}. "
                f"Cite: [Session summary]({item.get('evidence_link')})"
            )
    students = payload.get("students", [])
    if students:
        lines.append("Students:")
        for item in students[:20]:
            lines.append(
                f"- {item.get('user_id')} ({item.get('username') or 'unknown'}): "
                f"status={item.get('latest_status')}, effectiveness={item.get('latest_effectiveness')}. "
                f"Cite: [Session summary]({item.get('evidence_link')})"
            )
    return "\n".join(lines)


def format_exercise_effectiveness(payload: dict[str, Any]) -> str:
    objective_reports = payload.get("objectives", {})
    structured = (
        objective_reports.get("exercise_completion_vs_mastery", [])
        if isinstance(objective_reports, dict)
        else []
    )
    if structured:
        lines = ["Exercise completion versus objective mastery:"]
        for item in structured[:10]:
            title = item.get("exercise_title") or f"exercise {item.get('exercise_id')}"
            lines.append(
                f"- {title} (exercise_id {item.get('exercise_id')}): "
                f"completed={item.get('completed_count', 0)}, "
                f"mastered_students={item.get('mastered_student_count', 0)}, "
                f"completed_without_mastery={item.get('completed_without_mastery_count', 0)}, "
                f"popup_sessions={item.get('popup_session_count', 0)}, "
                f"popup_students={item.get('popup_user_count', 0)}. "
                f"Cite: [Evidence]({item.get('evidence_link')})"
            )
        return "\n".join(lines)
    items = payload.get("exercise_effectiveness", [])
    if not items:
        return "No exercise effectiveness analytics are available yet."
    lines = ["Exercise effectiveness rankings:"]
    for item in items[:10]:
        title = item.get("title") or f"exercise {item.get('exercise_id')}"
        lines.append(
            f"- {title} "
            f"(exercise_id {item.get('exercise_id')}): sessions={item.get('session_count', 0)}, "
            f"popup_sessions={item.get('popup_session_count', 0)}, "
            f"popup_students={item.get('popup_user_count', 0)}, "
            f"completion_rate={item.get('completion_rate', 0):.2f}, "
            f"improvement_rate={item.get('improvement_rate', 0):.2f}, "
            f"mastery_rate={item.get('mastery_rate', 0):.2f}. "
            f"Cite: [Session summary]({item.get('evidence_link')})"
        )
    return "\n".join(lines)


def format_conversation_evidence(payload: dict[str, Any]) -> str:
    links = payload.get("links", {})
    transcript_messages = payload.get("transcript_messages", [])
    evidence_events = payload.get("evidence_events", [])
    excerpt = transcript_messages[0]["content"] if transcript_messages else "No visible transcript messages."
    lines = [
        f"Conversation evidence for {payload.get('conv_id')}",
        f"- user_id: {payload.get('user_id')}",
        f"- session kind: {payload.get('session_kind')}",
        f"- transcript excerpt: {excerpt}",
    ]
    if evidence_events:
        lines.append("Learning evidence events:")
        for event in evidence_events[:8]:
            lines.append(
                f"- objective_id={event.get('objective_id')}, status={event.get('status')}, "
                f"confidence={event.get('confidence')}, "
                f"assistance_context={event.get('assistance_context') or 'None'}. "
                f"Evidence excerpt: {event.get('evidence_excerpt')}"
            )
    lines.append(
        f"- Links: [Transcript]({links.get('transcript')}) | "
        f"[Session summary]({links.get('summary')})"
    )
    return "\n".join(lines)
