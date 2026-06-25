"""Read-only manager analytics aggregation service."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import re
from typing import Any

from fastapi import HTTPException

from .identity import resolve_student_key
from ..execution.base import CodeRunner
from ..storage.course_repository import CourseRepository
from ..storage.base import Message
from ..storage.evidence_repository import EvidenceRepository, LearningEvidenceEvent
from ..storage.exercise_repository import ExerciseRepository
from ..storage.manager_analytics_repository import (
    ManagerAnalyticsRepository,
    ManagerConcern,
    ManagerConcernFlag,
    ManagerSessionInsight,
)
from ..storage.profile_repository import ProfileRepository
from ..storage.sqlite import SqliteRepository


_HIGH_REPEAT_MENTOR_THRESHOLD = 2
MASTERY_STATUS_KEYS = (
    "mastered",
    "partial",
    "struggling",
    "misconception",
    "insufficient_evidence",
    "not_observed",
)
_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_DRIVER_CODE_RE = re.compile(r'```(\w+)\n(.*?)```', re.DOTALL)
_TERMINAL_OUTPUT_RE = re.compile(r'\[TERMINAL OUTPUT\]\n```\n.*?```\n\n?', re.DOTALL)


@dataclass(frozen=True)
class _UserSummary:
    user_id: int
    username: str
    preferred_name: str | None


@dataclass(frozen=True)
class _ExerciseSummary:
    exercise_id: int
    title: str
    slug: str | None = None
    course_run_id: int | None = None
    module_id: int | None = None
    objective_slugs: tuple[str, ...] = ()


@dataclass(frozen=True)
class _EvidenceCodeSnapshot:
    language: str
    content: str
    ts: str
    args: str = ""


def _empty_counts() -> dict[str, int]:
    return {key: 0 for key in MASTERY_STATUS_KEYS}


def _topic_name(topic_entry: Any) -> str | None:
    if isinstance(topic_entry, dict):
        raw = topic_entry.get("topic")
    else:
        raw = topic_entry
    if not isinstance(raw, str):
        return None
    topic = raw.strip()
    return topic or None


def _topic_excerpt(topic_entry: Any) -> str | None:
    if isinstance(topic_entry, dict):
        raw = topic_entry.get("evidence_excerpt")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    return None


def _normalize(text: str) -> str:
    return " ".join(text.lower().split())


def _evidence_link(conv_id: str, user_id: str, tab: str) -> str:
    return f"mira://evidence?conv_id={conv_id}&user_id={user_id}&tab={tab}"


def _assistance_context(event: LearningEvidenceEvent | None) -> str | None:
    if event is None or not isinstance(event.source_json, dict):
        return None
    value = event.source_json.get("assistance_context")
    return value if isinstance(value, str) else None


def _display_content(kind: str, msg: Message) -> str:
    if kind in ("student", "pair_coder") and msg.role == "assistant":
        try:
            data = json.loads(msg.content)
            if isinstance(data, dict):
                return str(data.get("response_message") or msg.content)
        except (json.JSONDecodeError, TypeError):
            return msg.content
    if msg.role == "user":
        return _TERMINAL_OUTPUT_RE.sub("", msg.content)
    return msg.content


def _code_history_from_messages(
    kind: str,
    messages: list[Message],
    *,
    starter_code: str | None = None,
    starter_language: str | None = None,
) -> list[_EvidenceCodeSnapshot]:
    if kind not in ("student", "pair_coder", "broken_code"):
        return []

    snapshots: list[_EvidenceCodeSnapshot] = []
    for message in messages:
        if message.role == "assistant":
            try:
                data = json.loads(message.content)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(data, dict):
                continue
            code = data.get("code")
            if not isinstance(code, dict):
                continue
            language = code.get("language")
            content = code.get("content")
            if language in ("python", "bash") and isinstance(content, str):
                args = code.get("args")
                snapshots.append(
                    _EvidenceCodeSnapshot(
                        language=language,
                        content=content,
                        ts=message.ts,
                        args=args if isinstance(args, str) else "",
                    )
                )
        elif message.role == "user" and kind in ("pair_coder", "broken_code"):
            match = _DRIVER_CODE_RE.search(message.content)
            if match and match.group(1) in ("python", "bash"):
                snapshots.append(
                    _EvidenceCodeSnapshot(
                        language=match.group(1),
                        content=match.group(2),
                        ts=message.ts,
                    )
                )

    if kind in ("pair_coder", "broken_code"):
        snapshots.sort(key=lambda item: item.ts)

    # On a broken-code session the buggy starter code is never a stored message,
    # so prepend it as the first snapshot (mirroring chat_service._on_join). Its
    # ts sits at the earliest message, so clicking any message before the first
    # code change rewinds the read-only view to the original buggy code.
    if kind == "broken_code" and starter_code is not None:
        earliest_ts = min((message.ts for message in messages), default="")
        snapshots.insert(
            0,
            _EvidenceCodeSnapshot(
                language=starter_language or "python",
                content=starter_code,
                ts=earliest_ts,
            ),
        )
    return snapshots


def _collect_highlight_candidates(insight: ManagerSessionInsight, flags: list[ManagerConcernFlag]) -> list[str]:
    candidates: list[str] = []

    def add(value: Any) -> None:
        if isinstance(value, str):
            stripped = value.strip()
            if stripped and stripped not in candidates:
                candidates.append(stripped)

    for collection in (insight.difficulty_topics, insight.concerns):
        if isinstance(collection, list):
            for item in collection:
                if isinstance(item, dict):
                    add(item.get("evidence_excerpt"))
    for flag in flags:
        add(flag.evidence_excerpt)
    return candidates


class ManagerAnalyticsService:
    def __init__(
        self,
        *,
        repo: SqliteRepository,
        manager_analytics_repo: ManagerAnalyticsRepository,
        profile_repo: ProfileRepository,
        runner: CodeRunner | None = None,
        evidence_repo: EvidenceRepository | None = None,
        exercise_repo: ExerciseRepository | None = None,
        course_repo: CourseRepository | None = None,
    ) -> None:
        self._repo = repo
        self._manager_analytics_repo = manager_analytics_repo
        self._profile_repo = profile_repo
        self._runner = runner
        self._evidence_repo = evidence_repo
        self._exercise_repo = exercise_repo
        self._course_repo = course_repo

    async def get_overview(
        self, *, at: datetime | None = None, module_id: int | None = None
    ) -> dict[str, Any]:
        insights = await self._manager_analytics_repo.list_session_insights()
        active_concerns = await self._manager_analytics_repo.list_concerns("active")
        all_concerns = await self._manager_analytics_repo.list_concerns("all")
        users = await self._load_users()
        exercises = await self._load_exercises()
        popup_usage = await self._popup_usage_by_exercise()

        # Module filter: keep only insights whose exercise belongs to the selected module.
        # Scopes both the analytics overview and exercise-effectiveness panes consistently.
        if module_id is not None:
            insights = [
                insight
                for insight in insights
                if insight.exercise_id is not None
                and insight.exercise_id in exercises
                and exercises[insight.exercise_id].module_id == module_id
            ]

        return {
            "totals": {
                "session_count": len(insights),
                "student_count": len({insight.user_id for insight in insights}),
                "exercise_count": len({insight.exercise_id for insight in insights if insight.exercise_id is not None}),
                "concern_count": len(active_concerns),
                "active_concern_count": len(active_concerns),
                "reduced_concern_count": len([item for item in all_concerns if item.status == "reduced"]),
            },
            "most_missed_topics": self._build_most_missed_topics(insights),
            "topic_progress": self._build_topic_progress(insights),
            "exercise_effectiveness": self._build_exercise_effectiveness(
                insights,
                exercises,
                popup_usage=popup_usage,
            ),
            "active_concerns_by_category": self._count_concerns_by(active_concerns, "category"),
            "active_concerns_by_severity": self._count_concerns_by(active_concerns, "severity"),
            "high_repeat_mentor_users": self._build_high_repeat_mentor_users(insights, users),
            "high_abandonment_exercises": self._build_high_abandonment_exercises(insights, exercises),
            "completed_followed_by_persistent_confusion": self._build_persistent_confusion_cases(
                insights=insights,
                users=users,
                exercises=exercises,
            ),
            "objectives": await self._build_objective_reports(
                insights=insights,
                exercises=exercises,
                users=users,
                at=at,
                popup_usage=popup_usage,
                module_id=module_id,
            ),
        }

    async def get_mastery_grid(self) -> dict[str, Any]:
        """Module -> objective -> criterion tree with per-status student counts.

        Counts tally only students who have a recorded state row for that
        objective/criterion (no enrolled-roster join), so they need not sum to
        the class size. Modules are pure collapsible parents and carry no counts."""
        objectives = await self._objectives_by_id()
        if not objectives:
            return {"modules": []}

        objective_counts: dict[int, dict[str, int]] = {
            oid: _empty_counts() for oid in objectives
        }
        objective_student_count: dict[int, int] = {oid: 0 for oid in objectives}
        for state in await self._all_objective_states():
            counts = objective_counts.get(state["objective_id"])
            if counts is None:
                continue
            objective_student_count[state["objective_id"]] += 1
            status = state["current_status"]
            if status in counts:
                counts[status] += 1

        criterion_counts: dict[int, dict[str, int]] = defaultdict(_empty_counts)
        if self._evidence_repo is not None:
            for state in await self._evidence_repo.list_all_criterion_states():
                counts = criterion_counts[state.criterion_id]
                if state.current_status in counts:
                    counts[state.current_status] += 1

        criteria_by_objective: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for crit in await self._all_criteria():
            criteria_by_objective[crit["objective_id"]].append(crit)

        modules = await self._load_modules()

        # Group approved objectives under their module (None -> synthetic bucket).
        objectives_by_module: dict[int | None, list[dict[str, Any]]] = defaultdict(list)
        for objective in objectives.values():
            objectives_by_module[objective["module_id"]].append(objective)

        module_rows: list[dict[str, Any]] = []
        for module_id, module_objectives in objectives_by_module.items():
            module = modules.get(module_id) if module_id is not None else None
            objective_rows = []
            for objective in sorted(module_objectives, key=lambda o: o["slug"]):
                criteria = [
                    {
                        "criterion_id": crit["id"],
                        "label": crit["label"],
                        "counts": dict(criterion_counts[crit["id"]]),
                    }
                    for crit in sorted(
                        criteria_by_objective[objective["id"]],
                        key=lambda c: (c["position"], c["id"]),
                    )
                ]
                objective_rows.append(
                    {
                        "objective_id": objective["id"],
                        "objective_slug": objective["slug"],
                        "objective_label": objective["label"],
                        "student_count": objective_student_count[objective["id"]],
                        "counts": objective_counts[objective["id"]],
                        "criteria": criteria,
                    }
                )
            module_rows.append(
                {
                    "module_id": module_id,
                    "module_title": module["title"] if module else "Ungrouped",
                    # Synthetic bucket sorts last; real modules by their position.
                    "position": module["position"] if module else float("inf"),
                    "objectives": objective_rows,
                }
            )

        module_rows.sort(key=lambda m: (m["position"], m["module_title"]))
        for module in module_rows:
            if module["position"] == float("inf"):
                module["position"] = -1
        return {"modules": module_rows}

    async def get_concerns(
        self, status: str = "active", *, include_reviewed: bool = False
    ) -> dict[str, Any]:
        if status not in {"active", "reduced", "all"}:
            raise HTTPException(status_code=422, detail="status must be active, reduced, or all")
        concerns = await self._manager_analytics_repo.list_concerns(
            status, include_reviewed=include_reviewed
        )
        return {"items": [await self._concern_payload(item) for item in concerns]}

    async def mark_concern_reviewed(self, concern_id: int) -> None:
        reviewed = await self._manager_analytics_repo.mark_concern_reviewed(concern_id)
        if not reviewed:
            raise HTTPException(status_code=404, detail="concern not found")

    async def _concern_payload(self, concern: ManagerConcern) -> dict[str, Any]:
        users = await self._load_users()
        user = users.get(concern.user_id)
        events = await self._manager_analytics_repo.list_concern_events(concern.id)
        latest_event = events[-1] if events else None
        return {
            "id": concern.id,
            "user_id": user.username if user else str(concern.user_id),
            "username": user.username if user else str(concern.user_id),
            "preferred_name": user.preferred_name if user else None,
            "conv_id": concern.latest_conv_id,
            "exercise_id": latest_event.exercise_id if latest_event else None,
            "exercise_title": None,
            "category": concern.category,
            "topic": concern.topic,
            "status": concern.status,
            "reviewed_at": concern.reviewed_at,
            "severity": concern.severity,
            "description": concern.description,
            "evidence_excerpt": latest_event.evidence_excerpt if latest_event else "",
            "summary_text": None,
            "evidence_link": _evidence_link(concern.latest_conv_id, concern.user_id, "transcript"),
            "events": [
                {
                    "id": event.id,
                    "event_type": event.event_type,
                    "severity": event.severity,
                    "description": event.description,
                    "evidence_excerpt": event.evidence_excerpt,
                    "conv_id": event.conv_id,
                    "exercise_id": event.exercise_id,
                    "created_at": event.created_at,
                    "evidence_link": _evidence_link(event.conv_id, concern.user_id, "transcript"),
                }
                for event in events
            ],
        }

    async def get_exercise_detail(self, exercise_id: int) -> dict[str, Any]:
        exercises = await self._load_exercises()
        exercise = exercises.get(exercise_id)
        if exercise is None:
            raise HTTPException(status_code=404, detail="Exercise not found")

        insights = [
            insight
            for insight in await self._manager_analytics_repo.list_session_insights()
            if insight.exercise_id == exercise_id
        ]
        users = await self._load_users()
        popup_usage = await self._popup_usage_by_exercise(exercise_id=exercise_id)
        usage = popup_usage.get(exercise_id, {"popup_session_count": 0, "popup_user_count": 0})

        outcome_counts = {
            "completed": 0,
            "abandoned": 0,
            "insufficient_evidence": 0,
            "in_progress": 0,
            "not_applicable": 0,
        }
        for insight in insights:
            status = self._status_of(insight)
            outcome_counts.setdefault(status, 0)
            outcome_counts[status] += 1

        latest_by_user = self._latest_by_user(insights)
        students = []
        for user_id, latest in sorted(latest_by_user.items(), key=lambda item: item[1].updated_at, reverse=True):
            user = users.get(user_id)
            students.append(
                {
                    "user_id": user.username if user else str(user_id),
                    "username": user.username if user else None,
                    "preferred_name": user.preferred_name if user else None,
                    "latest_status": self._status_of(latest),
                    "latest_effectiveness": self._effectiveness_rating_of(latest),
                    "difficulty_topics": self._topics_of(latest),
                    "persistent_confusion": self._insight_has_persistent_confusion(
                        latest,
                        all_insights=insights,
                    ),
                    "evidence_link": _evidence_link(latest.conv_id, latest.user_id, "summary"),
                }
            )

        return {
            "exercise_id": exercise_id,
            "title": exercise.title,
            "description": getattr(exercise, "description", None),
            "popup_session_count": usage["popup_session_count"],
            "popup_user_count": usage["popup_user_count"],
            "outcome_counts": outcome_counts,
            "most_missed_topics": self._build_most_missed_topics(insights),
            "topic_progress": self._build_topic_progress(insights),
            "effectiveness_summary": self._build_exercise_effectiveness(
                insights,
                exercises,
                popup_usage=popup_usage,
                limit=1,
            )[0]
            if insights
            else None,
            "students": students,
        }

    async def get_student_detail(self, user_id: str) -> dict[str, Any]:
        user_id = await resolve_student_key(self._repo._conn, user_id)
        aliases = await self._student_aliases(user_id)
        users = await self._load_users()
        user = users.get(user_id)
        if user is None:
            raise HTTPException(status_code=404, detail="User not found")

        insights = [
            insight
            for insight in await self._manager_analytics_repo.list_session_insights()
            if insight.user_id in aliases
        ]
        exercises = await self._load_exercises()
        manager_profile = await self._manager_analytics_repo.get_student_profile(user_id)
        concerns = []
        for alias in aliases:
            concerns.extend(await self._manager_analytics_repo.list_concerns_for_user(alias))

        mentor_insights = [insight for insight in insights if insight.session_kind == "mentor_standalone"]
        latest_by_exercise: dict[int, ManagerSessionInsight] = {}
        for insight in insights:
            if insight.exercise_id is None:
                continue
            current = latest_by_exercise.get(insight.exercise_id)
            if current is None or insight.updated_at > current.updated_at:
                latest_by_exercise[insight.exercise_id] = insight

        exercises_payload = []
        for exercise_id, latest in sorted(
            latest_by_exercise.items(), key=lambda item: item[1].updated_at, reverse=True
        ):
            exercise = exercises.get(exercise_id)
            exercises_payload.append(
                {
                    "exercise_id": exercise_id,
                    "title": exercise.title if exercise else None,
                    "latest_status": self._status_of(latest),
                    "latest_effectiveness": self._effectiveness_rating_of(latest),
                    "difficulty_topics": self._topics_of(latest),
                    "persistent_confusion": self._insight_has_persistent_confusion(
                        latest,
                        all_insights=insights,
                    ),
                    "evidence_link": _evidence_link(latest.conv_id, latest.user_id, "summary"),
                }
            )

        return {
            "user_id": user.username,
            "username": user.username,
            "preferred_name": user.preferred_name,
            "manager_profile": manager_profile.profile_json if manager_profile else None,
            "manager_profile_summary": manager_profile.narrative_summary if manager_profile else None,
            "active_concerns": [await self._concern_payload(item) for item in concerns if item.status == "active"],
            "reduced_concerns": [await self._concern_payload(item) for item in concerns if item.status == "reduced"],
            "recent_sessions": [
                {
                    "conv_id": insight.conv_id,
                    "session_kind": insight.session_kind,
                    "exercise_id": insight.exercise_id,
                    "status": self._status_of(insight),
                    "effectiveness": self._effectiveness_rating_of(insight),
                    "topics": self._topics_of(insight),
                    "evidence_link": _evidence_link(insight.conv_id, insight.user_id, "summary"),
                }
                for insight in sorted(insights, key=lambda item: item.updated_at, reverse=True)[:10]
            ],
            "mentor_session_count": len(mentor_insights),
            "high_repeat_mentor": len(mentor_insights) >= _HIGH_REPEAT_MENTOR_THRESHOLD,
            "most_missed_topics": self._build_most_missed_topics(insights),
            "exercises": exercises_payload,
            "completed_followed_by_persistent_confusion": self._build_persistent_confusion_cases(
                insights=insights,
                users=users,
                exercises=exercises,
            ),
            "objective_states": await self._student_objective_state_rows(aliases),
        }

    async def _broken_code_starter(
        self, session_kind: str, exercise_id: int | None
    ) -> tuple[str | None, str | None]:
        """Buggy starter code (content, language) for a broken-code session, used to
        seed the read-only code history. Returns (None, None) for other kinds or when
        the exercise/starter is unavailable."""
        if session_kind != "broken_code" or exercise_id is None or self._exercise_repo is None:
            return None, None
        exercise = await self._exercise_repo.get(exercise_id)
        if exercise is None or exercise.starter_code is None:
            return None, None
        return exercise.starter_code, exercise.starter_code_language

    async def get_evidence(self, conv_id: str) -> dict[str, Any]:
        insight = await self._manager_analytics_repo.get_session_insight(conv_id)
        if insight is None:
            return await self._get_raw_evidence(conv_id)

        transcript_messages = await self._repo.list_messages(conv_id)
        visible_messages = [
            msg for msg in transcript_messages if not msg.hidden and msg.role != "tool"
        ]
        starter_code, starter_language = await self._broken_code_starter(
            insight.session_kind, insight.exercise_id
        )
        code_history = _code_history_from_messages(
            insight.session_kind,
            visible_messages,
            starter_code=starter_code,
            starter_language=starter_language,
        )
        flags = await self._manager_analytics_repo.get_concern_flags(conv_id)
        exercises = await self._load_exercises()
        exercise = exercises.get(insight.exercise_id) if insight.exercise_id is not None else None
        evidence_events = await self._evidence_events(conv_id=conv_id)
        users = await self._load_users()
        user = users.get(insight.user_id)

        return {
            "conv_id": insight.conv_id,
            "user_id": user.username if user else str(insight.user_id),
            "exercise_id": insight.exercise_id,
            "exercise": (
                {"id": exercise.exercise_id, "title": exercise.title}
                if exercise is not None
                else None
            ),
            "session_kind": insight.session_kind,
            "transcript_messages": [
                {
                    "role": msg.role,
                    "content": _display_content(insight.session_kind, msg),
                    "ts": msg.ts,
                }
                for msg in visible_messages
            ],
            "code_history": [
                {
                    "language": snapshot.language,
                    "content": snapshot.content,
                    "ts": snapshot.ts,
                    "args": snapshot.args,
                }
                for snapshot in code_history
            ],
            "highlight_candidates": _collect_highlight_candidates(insight, flags),
            "evidence_events": [self._learning_event_payload(event) for event in evidence_events],
            "summary_text": insight.summary_text,
            "links": {
                "transcript": _evidence_link(insight.conv_id, insight.user_id, "transcript"),
                "summary": _evidence_link(insight.conv_id, insight.user_id, "summary"),
            },
        }

    async def _get_raw_evidence(self, conv_id: str) -> dict[str, Any]:
        session = await self._repo.get_session(conv_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Conversation evidence not found")
        transcript_messages = await self._repo.list_messages(conv_id)
        visible_messages = [
            msg for msg in transcript_messages if not msg.hidden and msg.role != "tool"
        ]
        exercise = (
            await self._exercise_repo.get(session.exercise_id)
            if self._exercise_repo is not None and session.exercise_id is not None
            else None
        )
        user_id = session.user_id
        users = await self._load_users()
        user = users.get(user_id) if user_id is not None else None
        return {
            "conv_id": session.conv_id,
            "user_id": user.username if user else (str(user_id) if user_id is not None else ""),
            "exercise_id": session.exercise_id,
            "exercise": (
                {"id": exercise.id, "title": exercise.title}
                if exercise is not None
                else None
            ),
            "session_kind": session.kind,
            "transcript_messages": [
                {
                    "role": msg.role,
                    "content": _display_content(session.kind, msg),
                    "ts": msg.ts,
                }
                for msg in visible_messages
            ],
            "code_history": [
                {
                    "language": snapshot.language,
                    "content": snapshot.content,
                    "ts": snapshot.ts,
                    "args": snapshot.args,
                }
                for snapshot in _code_history_from_messages(
                    session.kind,
                    visible_messages,
                    starter_code=(
                        exercise.starter_code if session.kind == "broken_code" and exercise else None
                    ),
                    starter_language=exercise.starter_code_language if exercise else None,
                )
            ],
            "highlight_candidates": [],
            "evidence_events": [],
            "summary_text": None,
            "links": {
                "transcript": _evidence_link(session.conv_id, user_id, "transcript"),
                "summary": _evidence_link(session.conv_id, user_id, "summary"),
            },
        }

    async def run_evidence_code(self, conv_id: str, snapshot_index: int) -> dict[str, Any]:
        if self._runner is None:
            raise HTTPException(status_code=503, detail="Code runner unavailable")

        insight = await self._manager_analytics_repo.get_session_insight(conv_id)
        if insight is None:
            raise HTTPException(status_code=404, detail="Conversation evidence not found")

        messages = [msg for msg in await self._repo.list_messages(conv_id) if not msg.hidden]
        starter_code, starter_language = await self._broken_code_starter(
            insight.session_kind, insight.exercise_id
        )
        code_history = _code_history_from_messages(
            insight.session_kind,
            messages,
            starter_code=starter_code,
            starter_language=starter_language,
        )
        if snapshot_index < 0 or snapshot_index >= len(code_history):
            raise HTTPException(status_code=400, detail="Invalid code snapshot index")

        snapshot = code_history[snapshot_index]
        result = await self._runner.run(snapshot.content, snapshot.language, snapshot.args)
        filename = "solution.py" if snapshot.language == "python" else "solution.sh"
        interpreter = "python3" if snapshot.language == "python" else "bash"
        stdin_line = f"{interpreter} {filename} {snapshot.args}".rstrip()
        lines = [{"stream": "stdin", "text": stdin_line}]
        if result.stdout:
            lines.append({"stream": "stdout", "text": result.stdout})
        if result.stderr:
            lines.append({"stream": "stderr", "text": result.stderr})
        return {"exit_code": result.exit_code, "lines": lines}

    async def get_hidden_test_runs(self, conv_id: str) -> dict[str, Any]:
        if self._evidence_repo is None:
            raise HTTPException(status_code=503, detail="Hidden test repository unavailable")

        runs = await self._evidence_repo.list_hidden_test_runs(conv_id=conv_id)
        exercises: dict[int, Any] = {}
        payload = []
        for run in runs:
            exercise = exercises.get(run.exercise_id)
            if exercise is None and self._exercise_repo is not None:
                exercise = await self._exercise_repo.get(run.exercise_id)
                exercises[run.exercise_id] = exercise
            payload.append(
                {
                    "id": run.id,
                    "run_uid": run.run_uid,
                    "conv_id": run.conv_id,
                    "exercise_id": run.exercise_id,
                    "exercise": (
                        {
                            "id": exercise.id,
                            "title": exercise.title,
                            "slug": exercise.slug,
                        }
                        if exercise is not None
                        else {"id": run.exercise_id, "title": None, "slug": None}
                    ),
                    "user_id": run.user_id,
                    "code_snapshot": run.code_snapshot,
                    "test_code": run.test_code,
                    "stdout": run.stdout,
                    "stderr": run.stderr,
                    "exit_code": run.exit_code,
                    "status": run.status,
                    "created_at": run.created_at,
                }
            )
        return {"conv_id": conv_id, "runs": payload}

    async def get_objective_debug(
        self,
        objective_id: int,
        *,
        user_id: str | None = None,
        exercise_id: int | None = None,
        at: datetime | None = None,
    ) -> dict[str, Any]:
        objective = await self._objective_by_id(objective_id)
        if objective is None:
            raise HTTPException(status_code=404, detail="Objective not found")
        resolved_user_id = (
            await resolve_student_key(self._repo._conn, user_id)
            if user_id is not None
            else None
        )
        user_id = resolved_user_id
        events = await self._evidence_events(
            objective_id=objective_id,
            user_id=user_id,
        )
        state = None
        if user_id is not None and self._evidence_repo is not None:
            state_obj = await self._evidence_repo.get_objective_state(
                user_id=user_id,
                course_run_id=objective["course_run_id"],
                objective_id=objective_id,
            )
            state = self._state_payload(state_obj) if state_obj is not None else None
        hidden_runs = []
        if self._evidence_repo is not None and exercise_id is not None:
            hidden_runs = [
                self._hidden_run_payload(run)
                for run in await self._evidence_repo.list_hidden_test_runs(exercise_id=exercise_id, user_id=user_id)
            ]
        return {
            "objective": objective,
            "state": state,
            "evidence_events": [self._learning_event_payload(event) for event in events],
            "hidden_test_runs": hidden_runs,
            "assignment_gate_explanations": await self._assignment_gate_explanations(
                objective=objective,
                user_id=user_id,
                at=at,
            ),
        }

    async def search_students(
        self,
        *,
        query: str | None = None,
        topic: str | None = None,
        topic_state: str | None = None,
        trend: str | None = None,
        concern_status: str | None = None,
        limit: int = 20,
    ) -> dict[str, Any]:
        users = await self._load_users()
        profiles = await self._manager_analytics_repo.list_student_profiles()
        profiles_by_user = {profile.user_id: profile for profile in profiles}
        concerns = await self._manager_analytics_repo.list_concerns(concern_status or "all")
        concern_user_ids = {item.user_id for item in concerns}
        needle = query.lower().strip() if query else None
        topic_needle = topic.lower().strip() if topic else None
        items = []
        for user_id, user in users.items():
            profile = profiles_by_user.get(user_id)
            if needle and needle not in user.username.lower() and not (
                user.preferred_name and needle in user.preferred_name.lower()
            ):
                continue
            data = profile.profile_json if profile and isinstance(profile.profile_json, dict) else {}
            topics = [item for item in data.get("topics", []) if isinstance(item, dict)]
            if topic_needle and not any(topic_needle in str(item.get("topic", "")).lower() for item in topics):
                continue
            if topic_state and not any(item.get("current_state") == topic_state for item in topics):
                continue
            if trend and not any(item.get("trend") == trend for item in topics):
                continue
            if concern_status and profile.user_id not in concern_user_ids:
                continue
            items.append(
                {
                    "user_id": user.username,
                    "username": user.username,
                    "preferred_name": user.preferred_name,
                    "manager_profile_summary": profile.narrative_summary if profile else None,
                    "topics": topics[:10],
                    "active_concern_count": data.get("active_concern_count", 0),
                    "reduced_concern_count": data.get("reduced_concern_count", 0),
                }
            )
        return {"items": items[: max(1, min(limit, 50))]}

    async def get_topic_detail(self, topic: str) -> dict[str, Any]:
        topic_key = _normalize(topic)
        insights = await self._manager_analytics_repo.list_session_insights()
        users = await self._load_users()
        matching = [
            insight for insight in insights
            if any(_normalize(name) == topic_key for name in self._topics_of(insight))
            or any(_normalize(str(item.get("topic"))) == topic_key for item in self._progress_of(insight))
        ]
        progress = self._build_topic_progress(matching)
        students = []
        for user_id, latest in self._latest_by_user(matching).items():
            user = users.get(user_id)
            students.append(
                {
                    "user_id": user.username if user else str(user_id),
                    "username": user.username if user else str(user_id),
                    "preferred_name": user.preferred_name if user else None,
                    "latest_status": self._status_of(latest),
                    "latest_effectiveness": self._effectiveness_rating_of(latest),
                    "evidence_link": _evidence_link(latest.conv_id, user_id, "summary"),
                }
            )
        return {
            "topic": topic,
            "session_count": len(matching),
            "student_count": len({item.user_id for item in matching}),
            "progress": progress,
            "students": students,
        }

    async def _load_users(self) -> dict[int, _UserSummary]:
        async with self._repo._conn.execute(
            "SELECT id, username, preferred_name FROM users ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        users: dict[int, _UserSummary] = {}
        for row in rows:
            users[row[0]] = _UserSummary(
                user_id=row[0], username=row[1], preferred_name=row[2]
            )
        return users

    async def _load_exercises(self) -> dict[int, _ExerciseSummary]:
        async with self._repo._conn.execute(
            "SELECT id, title, slug, course_run_id, module_id, objective_ids_json FROM exercises ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        exercises: dict[int, _ExerciseSummary] = {}
        for row in rows:
            try:
                slugs = json.loads(row[5] or "[]")
            except json.JSONDecodeError:
                slugs = []
            exercises[row[0]] = _ExerciseSummary(
                exercise_id=row[0],
                title=row[1],
                slug=row[2],
                course_run_id=row[3],
                module_id=row[4],
                objective_slugs=tuple(str(item) for item in slugs if str(item).strip()),
            )
        return exercises

    async def _popup_usage_by_exercise(
        self,
        *,
        exercise_id: int | None = None,
    ) -> dict[int, dict[str, int]]:
        clauses = ["s_parent.exercise_id IS NOT NULL"]
        params: list[Any] = []
        if exercise_id is not None:
            clauses.append("s_parent.exercise_id = ?")
            params.append(exercise_id)
        where = " AND ".join(clauses)
        async with self._repo._conn.execute(
            "SELECT s_parent.exercise_id,"
            " COUNT(DISTINCT s_popup.conv_id) AS popup_session_count,"
            " COUNT(DISTINCT s_parent.user_id) AS popup_user_count"
            " FROM sessions AS s_parent"
            " JOIN sessions AS s_popup"
            " ON s_popup.parent_conv_id = s_parent.conv_id"
            " AND s_popup.kind = 'mentor'"
            f" WHERE {where}"
            " GROUP BY s_parent.exercise_id",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return {
            row[0]: {
                "popup_session_count": row[1],
                "popup_user_count": row[2],
            }
            for row in rows
        }

    async def _student_aliases(self, user_id: int) -> set[int]:
        # A1 unified storage on users.id, so a student is keyed by exactly one
        # id; the alias set (which once bridged username vs numeric-id-as-text)
        # collapses to that single id.
        return {user_id}

    def _build_most_missed_topics(
        self, insights: list[ManagerSessionInsight], *, limit: int = 5
    ) -> list[dict[str, Any]]:
        counts: dict[str, dict[str, Any]] = {}
        for insight in insights:
            for topic_entry in insight.difficulty_topics if isinstance(insight.difficulty_topics, list) else []:
                topic = _topic_name(topic_entry)
                if topic is None:
                    continue
                bucket = counts.setdefault(
                    topic,
                    {
                        "topic": topic,
                        "session_count": 0,
                        "user_ids": set(),
                        "conv_id": insight.conv_id,
                        "user_id": insight.user_id,
                        "evidence_excerpt": _topic_excerpt(topic_entry),
                    },
                )
                bucket["session_count"] += 1
                bucket["user_ids"].add(insight.user_id)
        ranked = sorted(
            counts.values(),
            key=lambda item: (-item["session_count"], -len(item["user_ids"]), item["topic"]),
        )
        return [
            {
                "topic": item["topic"],
                "session_count": item["session_count"],
                "user_count": len(item["user_ids"]),
                "evidence_excerpt": item["evidence_excerpt"],
                "evidence_link": _evidence_link(item["conv_id"], item["user_id"], "summary"),
            }
            for item in ranked[:limit]
        ]

    def _build_topic_progress(self, insights: list[ManagerSessionInsight], *, limit: int = 10) -> list[dict[str, Any]]:
        buckets: dict[str, dict[str, Any]] = {}
        for insight in insights:
            for entry in self._progress_of(insight):
                topic = _topic_name(entry)
                if topic is None:
                    continue
                bucket = buckets.setdefault(
                    topic,
                    {
                        "topic": topic,
                        "session_count": 0,
                        "student_ids": set(),
                        "improved_count": 0,
                        "mastered_count": 0,
                        "worsened_count": 0,
                        "evidence_link": _evidence_link(insight.conv_id, insight.user_id, "summary"),
                    },
                )
                bucket["session_count"] += 1
                bucket["student_ids"].add(insight.user_id)
                improvement = entry.get("improvement")
                if improvement in {"some", "mastered"}:
                    bucket["improved_count"] += 1
                if improvement == "mastered" or entry.get("end_state") == "mastered":
                    bucket["mastered_count"] += 1
                if improvement == "worsened":
                    bucket["worsened_count"] += 1
        ranked = sorted(buckets.values(), key=lambda item: (-item["session_count"], item["topic"]))
        return [
            {
                "topic": item["topic"],
                "session_count": item["session_count"],
                "student_count": len(item["student_ids"]),
                "improved_count": item["improved_count"],
                "mastered_count": item["mastered_count"],
                "worsened_count": item["worsened_count"],
                "improved_proportion": item["improved_count"] / item["session_count"] if item["session_count"] else 0,
                "mastered_proportion": item["mastered_count"] / item["session_count"] if item["session_count"] else 0,
                "evidence_link": item["evidence_link"],
            }
            for item in ranked[:limit]
        ]

    def _build_exercise_effectiveness(
        self,
        insights: list[ManagerSessionInsight],
        exercises: dict[int, _ExerciseSummary],
        *,
        popup_usage: dict[int, dict[str, int]] | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        popup_usage = popup_usage or {}
        buckets: dict[int, dict[str, Any]] = {}
        for insight in insights:
            if insight.exercise_id is None:
                continue
            usage = popup_usage.get(insight.exercise_id, {})
            bucket = buckets.setdefault(
                insight.exercise_id,
                {
                    "exercise_id": insight.exercise_id,
                    "title": exercises.get(insight.exercise_id).title if insight.exercise_id in exercises else None,
                    "session_count": 0,
                    "completed_count": 0,
                    "abandoned_count": 0,
                    # Improvement is a "room-to-improve" rate: of topic-entries the student
                    # entered non-mastered with real evidence (struggling/partial), how many
                    # improved. Mastery is the share of evidence-backed entries ending mastered.
                    # Counting per topic-entry (not per session) keeps both bounded to <=100%.
                    "improvable_count": 0,
                    "improved_count": 0,
                    "evidenced_count": 0,
                    "mastered_count": 0,
                    "mixed_or_ineffective_count": 0,
                    "popup_session_count": usage.get("popup_session_count", 0),
                    "popup_user_count": usage.get("popup_user_count", 0),
                    "evidence_link": _evidence_link(insight.conv_id, insight.user_id, "summary"),
                },
            )
            bucket["session_count"] += 1
            status = self._status_of(insight)
            if status == "completed":
                bucket["completed_count"] += 1
            if status == "abandoned":
                bucket["abandoned_count"] += 1
            rating = self._effectiveness_rating_of(insight)
            if rating in {"mixed", "ineffective"}:
                bucket["mixed_or_ineffective_count"] += 1
            for entry in self._progress_of(insight):
                initial = entry.get("initial_state")
                if initial in {"struggling", "partial"}:
                    bucket["improvable_count"] += 1
                    if entry.get("improvement") in {"some", "mastered"}:
                        bucket["improved_count"] += 1
                # Mastery is measured over topics with concrete entry evidence.
                if initial not in {"not_observed", "insufficient_evidence", None}:
                    bucket["evidenced_count"] += 1
                    if entry.get("improvement") == "mastered" or entry.get("end_state") == "mastered":
                        bucket["mastered_count"] += 1
        values = []
        for item in buckets.values():
            session_count = item["session_count"]
            improvable = item["improvable_count"]
            evidenced = item["evidenced_count"]
            values.append(
                {
                    **item,
                    "completion_rate": item["completed_count"] / session_count if session_count else 0,
                    "improvement_rate": (item["improved_count"] / improvable) if improvable else None,
                    "mastery_rate": (item["mastered_count"] / evidenced) if evidenced else None,
                }
            )
        # None rates (no room to improve / no evidence) sort to the bottom.
        values.sort(
            key=lambda item: (
                -(item["improvement_rate"] if item["improvement_rate"] is not None else -1),
                -item["completion_rate"],
                item["exercise_id"],
            )
        )
        return values[:limit]

    async def _build_objective_reports(
        self,
        *,
        insights: list[ManagerSessionInsight],
        exercises: dict[int, _ExerciseSummary],
        users: dict[str, _UserSummary],
        at: datetime | None,
        popup_usage: dict[int, dict[str, int]],
        module_id: int | None = None,
    ) -> dict[str, Any]:
        if self._evidence_repo is None:
            return {
                "status_by_student": [],
                "mastery_distribution": [],
                "misconception_frequency": [],
                "regression_cases": [],
                "exercise_completion_vs_mastery": [],
                "hidden_test_results": [],
                "assignment_gaps": [],
                "students_needing_follow_up": [],
            }
        objectives = await self._objectives_by_id()

        # Module filter: scope objectives + exercises (and therefore hidden tests,
        # completion-vs-mastery, status, misconceptions, assignment gaps) to the module,
        # matching the rest of the overview.
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
            exercises = {
                eid: ex for eid, ex in exercises.items() if ex.module_id == module_id
            }
        states = await self._all_objective_states()
        events = await self._evidence_events()
        events_by_id = {event.id: event for event in events}
        events_by_objective: dict[int, list[LearningEvidenceEvent]] = defaultdict(list)
        events_by_objective_user: dict[tuple[int, str], list[LearningEvidenceEvent]] = defaultdict(list)
        for event in events:
            if event.objective_id is None:
                continue
            events_by_objective[event.objective_id].append(event)
            events_by_objective_user[(event.objective_id, event.user_id)].append(event)

        status_by_student = []
        distribution: dict[int, dict[str, Any]] = {}
        regression_cases = []
        follow_up = []
        for state in states:
            objective = objectives.get(state["objective_id"])
            if objective is None:
                continue
            latest = events_by_id.get(state["latest_evidence_event_id"])
            user = users.get(state["user_id"])
            row = {
                **self._objective_identity(objective),
                "user_id": user.username if user else str(state["user_id"]),
                "username": user.username if user else None,
                "preferred_name": user.preferred_name if user else None,
                "current_status": state["current_status"],
                "trend": state["trend"],
                "latest_evidence_event_id": state["latest_evidence_event_id"],
                "assistance_context": _assistance_context(latest),
                "mastered_at": state["mastered_at"],
                "regressed_at": state["regressed_at"],
                "evidence_events": [
                    self._learning_event_payload(event)
                    for event in reversed(events_by_objective_user[(state["objective_id"], state["user_id"])])
                ],
                "evidence_link": self._event_link(latest),
                "debug_link": f"/manager/analytics/debug/objectives/{state['objective_id']}?user_id={state['user_id']}",
            }
            status_by_student.append(row)
            bucket = distribution.setdefault(
                state["objective_id"],
                {
                    **self._objective_identity(objective),
                    "student_count": 0,
                    "mastered_count": 0,
                    "partial_count": 0,
                    "misconception_count": 0,
                    "struggling_count": 0,
                    "insufficient_evidence_count": 0,
                    "not_observed_count": 0,
                    "evidence_link": self._event_link(latest),
                },
            )
            bucket["student_count"] += 1
            count_key = f"{state['current_status']}_count"
            if count_key in bucket:
                bucket[count_key] += 1
            if state["trend"] == "regression":
                regression_cases.append(row)
            if state["current_status"] in {"misconception", "struggling", "partial"} or state["trend"] == "regression":
                follow_up.append(row)

        misconception_frequency = []
        for objective_id, objective_events in events_by_objective.items():
            objective = objectives.get(objective_id)
            if objective is None:
                continue
            matching = [event for event in objective_events if event.status == "misconception"]
            if not matching:
                continue
            users_with_events = {event.user_id for event in matching}
            sample = matching[-1]
            misconception_frequency.append(
                {
                    **self._objective_identity(objective),
                    "event_count": len(matching),
                    "student_count": len(users_with_events),
                    "evidence_events": [self._learning_event_payload(event) for event in matching],
                    "evidence_link": self._event_link(sample),
                }
            )

        exercise_completion = self._objective_exercise_completion_vs_mastery(
            insights=insights,
            exercises=exercises,
            objectives=objectives,
            states=states,
            popup_usage=popup_usage,
            users=users,
        )
        hidden_results = await self._objective_hidden_test_results(
            exercises=exercises,
            objectives=objectives,
            states=states,
        )
        assignment_gaps = await self._objective_assignment_gaps(
            objectives=objectives,
            states=states,
            users=users,
            at=at,
        )

        status_by_student.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        misconception_frequency.sort(key=lambda item: (-item["event_count"], item["objective_slug"]))
        regression_cases.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        follow_up.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        return {
            "status_by_student": status_by_student,
            "mastery_distribution": sorted(distribution.values(), key=lambda item: item["objective_slug"]),
            "misconception_frequency": misconception_frequency,
            "regression_cases": regression_cases,
            "exercise_completion_vs_mastery": exercise_completion,
            "hidden_test_results": hidden_results,
            "assignment_gaps": assignment_gaps,
            "students_needing_follow_up": follow_up,
        }

    def _objective_exercise_completion_vs_mastery(
        self,
        *,
        insights: list[ManagerSessionInsight],
        exercises: dict[int, _ExerciseSummary],
        objectives: dict[int, dict[str, Any]],
        states: list[dict[str, Any]],
        popup_usage: dict[int, dict[str, int]],
        users: dict[int, _UserSummary],
    ) -> list[dict[str, Any]]:
        state_by_user_objective = {
            (state["user_id"], state["objective_id"]): state
            for state in states
        }
        objective_by_run_slug = {
            (objective["course_run_id"], objective["slug"]): objective
            for objective in objectives.values()
        }
        completed_by_exercise: dict[int, set[str]] = defaultdict(set)
        sample_by_exercise: dict[int, ManagerSessionInsight] = {}
        for insight in insights:
            if insight.exercise_id is None or self._status_of(insight) != "completed":
                continue
            completed_by_exercise[insight.exercise_id].add(insight.user_id)
            sample_by_exercise.setdefault(insight.exercise_id, insight)

        rows = []
        for exercise_id, user_ids in completed_by_exercise.items():
            exercise = exercises.get(exercise_id)
            if exercise is None:
                continue
            objective_rows = [
                objective_by_run_slug[(exercise.course_run_id, slug)]
                for slug in exercise.objective_slugs
                if (exercise.course_run_id, slug) in objective_by_run_slug
            ]
            if not objective_rows:
                continue
            mastered_students = set()
            completed_without_mastery = []
            for user_id in sorted(user_ids):
                mastered_any = any(
                    state_by_user_objective.get((user_id, objective["id"]), {}).get("current_status") == "mastered"
                    for objective in objective_rows
                )
                if mastered_any:
                    mastered_students.add(user_id)
                else:
                    u = users.get(user_id)
                    completed_without_mastery.append(
                        {"user_id": u.username if u else str(user_id)}
                    )
            sample = sample_by_exercise[exercise_id]
            usage = popup_usage.get(exercise_id, {})
            rows.append(
                {
                    "exercise_id": exercise_id,
                    "exercise_slug": exercise.slug,
                    "exercise_title": exercise.title,
                    "objectives": [self._objective_identity(objective) for objective in objective_rows],
                    "completed_count": len(user_ids),
                    "mastered_student_count": len(mastered_students),
                    "completed_without_mastery_count": len(completed_without_mastery),
                    "popup_session_count": usage.get("popup_session_count", 0),
                    "popup_user_count": usage.get("popup_user_count", 0),
                    "students_completed_without_mastery": completed_without_mastery,
                    "evidence_link": _evidence_link(sample.conv_id, sample.user_id, "summary"),
                    "debug_link": f"/manager/analytics/debug/objectives/{objective_rows[0]['id']}?exercise_id={exercise_id}",
                }
            )
        rows.sort(key=lambda item: (-item["completed_without_mastery_count"], item["exercise_title"] or ""))
        return rows

    async def _objective_hidden_test_results(
        self,
        *,
        exercises: dict[int, _ExerciseSummary],
        objectives: dict[int, dict[str, Any]],
        states: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        if self._evidence_repo is None:
            return []
        state_by_user_objective = {
            (state["user_id"], state["objective_id"]): state
            for state in states
        }
        objective_by_run_slug = {
            (objective["course_run_id"], objective["slug"]): objective
            for objective in objectives.values()
        }
        buckets: dict[int, dict[str, Any]] = {}
        for run in await self._evidence_repo.list_hidden_test_runs():
            exercise = exercises.get(run.exercise_id)
            if exercise is None:
                continue
            objective_rows = [
                objective_by_run_slug[(exercise.course_run_id, slug)]
                for slug in exercise.objective_slugs
                if (exercise.course_run_id, slug) in objective_by_run_slug
            ]
            bucket = buckets.setdefault(
                run.exercise_id,
                {
                    "exercise_id": run.exercise_id,
                    "exercise_slug": exercise.slug,
                    "exercise_title": exercise.title,
                    "objectives": [self._objective_identity(objective) for objective in objective_rows],
                    "run_count": 0,
                    "passed_count": 0,
                    "failed_count": 0,
                    "passed_without_mastery_count": 0,
                    "runs": [],
                },
            )
            bucket["run_count"] += 1
            if run.status == "passed":
                bucket["passed_count"] += 1
                mastered = bool(run.user_id) and any(
                    state_by_user_objective.get((run.user_id, objective["id"]), {}).get("current_status") == "mastered"
                    for objective in objective_rows
                )
                if not mastered:
                    bucket["passed_without_mastery_count"] += 1
            elif run.status in {"failed", "timeout", "error", "runner_busy"}:
                bucket["failed_count"] += 1
            bucket["runs"].append(self._hidden_run_payload(run))
        rows = list(buckets.values())
        rows.sort(key=lambda item: (-item["passed_without_mastery_count"], item["exercise_title"] or ""))
        return rows

    async def _objective_assignment_gaps(
        self,
        *,
        objectives: dict[int, dict[str, Any]],
        states: list[dict[str, Any]],
        users: dict[str, _UserSummary],
        at: datetime | None,
    ) -> list[dict[str, Any]]:
        now = at or datetime.now(timezone.utc)
        state_by_objective: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for state in states:
            state_by_objective[state["objective_id"]].append(state)
        rows = []
        async with self._repo._conn.execute(
            "SELECT id, slug, title, course_run_id, module_id, due_at FROM course_assignments"
            " WHERE due_at IS NOT NULL ORDER BY due_at, slug"
        ) as cur:
            assignments = await cur.fetchall()
        for assignment_id, slug, title, course_run_id, module_id, due_at in assignments:
            due = self._parse_datetime(due_at)
            if due is None or now <= due:
                continue
            linked_objectives = [
                objective for objective in objectives.values()
                if objective["course_run_id"] == course_run_id and objective["module_id"] == module_id
            ]
            for objective in linked_objectives:
                gap_students = []
                for state in state_by_objective.get(objective["id"], []):
                    if state["current_status"] == "mastered":
                        continue
                    user = users.get(state["user_id"])
                    gap_students.append(
                        {
                            "user_id": user.username if user else str(state["user_id"]),
                            "username": user.username if user else None,
                            "preferred_name": user.preferred_name if user else None,
                            "current_status": state["current_status"],
                            "trend": state["trend"],
                        }
                    )
                if gap_students:
                    rows.append(
                        {
                            **self._objective_identity(objective),
                            "assignment_id": assignment_id,
                            "assignment_slug": slug,
                            "assignment_title": title,
                            "due_at": due_at,
                            "date_gate": "after_due",
                            "gap_student_count": len(gap_students),
                            "students": gap_students,
                        }
                    )
        return rows

    async def _objectives_by_id(self) -> dict[int, dict[str, Any]]:
        async with self._repo._conn.execute(
            "SELECT id, course_run_id, module_id, slug, label, description, success_criteria"
            " FROM course_objectives WHERE status = 'approved' ORDER BY slug"
        ) as cur:
            rows = await cur.fetchall()
        return {
            row[0]: {
                "id": row[0],
                "course_run_id": row[1],
                "module_id": row[2],
                "slug": row[3],
                "label": row[4],
                "description": row[5],
                "success_criteria": row[6],
            }
            for row in rows
        }

    async def _objective_by_id(self, objective_id: int) -> dict[str, Any] | None:
        return (await self._objectives_by_id()).get(objective_id)

    async def _load_modules(self) -> dict[int, dict[str, Any]]:
        async with self._repo._conn.execute(
            "SELECT id, title, position FROM course_modules ORDER BY position, title"
        ) as cur:
            rows = await cur.fetchall()
        return {row[0]: {"id": row[0], "title": row[1], "position": row[2]} for row in rows}

    async def _all_criteria(self) -> list[dict[str, Any]]:
        async with self._repo._conn.execute(
            "SELECT id, objective_id, position, label FROM objective_mastery_criteria"
            " ORDER BY objective_id, position, id"
        ) as cur:
            rows = await cur.fetchall()
        return [
            {"id": row[0], "objective_id": row[1], "position": row[2], "label": row[3]}
            for row in rows
        ]

    async def _all_objective_states(self) -> list[dict[str, Any]]:
        async with self._repo._conn.execute(
            "SELECT user_id, course_run_id, objective_id, current_status, trend,"
            " latest_evidence_event_id, mastered_at, regressed_at, updated_at"
            " FROM student_objective_states ORDER BY objective_id, user_id"
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "user_id": row[0],
                "course_run_id": row[1],
                "objective_id": row[2],
                "current_status": row[3],
                "trend": row[4],
                "latest_evidence_event_id": row[5],
                "mastered_at": row[6],
                "regressed_at": row[7],
                "updated_at": row[8],
            }
            for row in rows
        ]

    async def _evidence_events(
        self,
        *,
        objective_id: int | None = None,
        user_id: str | None = None,
        conv_id: str | None = None,
    ) -> list[LearningEvidenceEvent]:
        if self._evidence_repo is None:
            return []
        return await self._evidence_repo.list_events(objective_id=objective_id, user_id=user_id, conv_id=conv_id)

    async def _student_objective_state_rows(self, user_ids: set[str]) -> list[dict[str, Any]]:
        if self._evidence_repo is None:
            return []
        objectives = await self._objectives_by_id()
        states = await self._all_objective_states()
        latest_ids = [state["latest_evidence_event_id"] for state in states if state["user_id"] in user_ids]
        events = {event.id: event for event in await self._evidence_events() if event.id in latest_ids}
        rows = []
        for state in states:
            if state["user_id"] not in user_ids:
                continue
            objective = objectives.get(state["objective_id"])
            if objective is None:
                continue
            latest = events.get(state["latest_evidence_event_id"])
            rows.append(
                {
                    **self._objective_identity(objective),
                    "current_status": state["current_status"],
                    "trend": state["trend"],
                    "latest_evidence_event_id": state["latest_evidence_event_id"],
                    "assistance_context": _assistance_context(latest),
                    "mastered_at": state["mastered_at"],
                    "regressed_at": state["regressed_at"],
                    "evidence_link": self._event_link(latest),
                }
            )
        rows.sort(key=lambda item: (item["objective_slug"], item["current_status"]))
        return rows

    def _objective_identity(self, objective: dict[str, Any]) -> dict[str, Any]:
        return {
            "objective_id": objective["id"],
            "objective_slug": objective["slug"],
            "objective_label": objective["label"],
            "course_run_id": objective["course_run_id"],
            "module_id": objective["module_id"],
        }

    def _learning_event_payload(self, event: LearningEvidenceEvent) -> dict[str, Any]:
        return {
            "id": event.id,
            "event_uid": event.event_uid,
            "user_id": event.user_id,
            "course_run_id": event.course_run_id,
            "objective_id": event.objective_id,
            "exercise_id": event.exercise_id,
            "conv_id": event.conv_id,
            "session_id": event.session_id,
            "status": event.status,
            "evidence_kind": event.evidence_kind,
            "evidence_excerpt": event.evidence_excerpt,
            "interpretation": event.interpretation,
            "confidence": event.confidence,
            "assistance_context": _assistance_context(event),
            "source_json": event.source_json,
            "created_at": event.created_at,
            "evidence_link": self._event_link(event),
        }

    def _hidden_run_payload(self, run: Any) -> dict[str, Any]:
        return {
            "id": run.id,
            "run_uid": run.run_uid,
            "conv_id": run.conv_id,
            "exercise_id": run.exercise_id,
            "user_id": run.user_id,
            "status": run.status,
            "exit_code": run.exit_code,
            "stdout": run.stdout,
            "stderr": run.stderr,
            "created_at": run.created_at,
            "evidence_link": _evidence_link(run.conv_id, run.user_id or "", "transcript") if run.user_id else None,
        }

    def _state_payload(self, state: Any) -> dict[str, Any]:
        return {
            "user_id": state.user_id,
            "course_run_id": state.course_run_id,
            "objective_id": state.objective_id,
            "current_status": state.current_status,
            "trend": state.trend,
            "latest_evidence_event_id": state.latest_evidence_event_id,
            "mastered_at": state.mastered_at,
            "regressed_at": state.regressed_at,
            "updated_at": state.updated_at,
        }

    async def _assignment_gate_explanations(
        self,
        *,
        objective: dict[str, Any],
        user_id: str | None,
        at: datetime | None,
    ) -> list[dict[str, Any]]:
        now = at or datetime.now(timezone.utc)
        async with self._repo._conn.execute(
            "SELECT slug, title, due_at FROM course_assignments"
            " WHERE course_run_id = ? AND module_id IS ? ORDER BY slug",
            (objective["course_run_id"], objective["module_id"]),
        ) as cur:
            rows = await cur.fetchall()
        explanations = []
        for slug, title, due_at in rows:
            due = self._parse_datetime(due_at)
            if due is None:
                status = "no_due_date"
            elif now > due:
                status = "after_due"
            else:
                status = "before_due"
            explanations.append(
                {
                    "assignment_slug": slug,
                    "assignment_title": title,
                    "objective_slug": objective["slug"],
                    "user_id": user_id,
                    "due_at": due_at,
                    "date_gate": status,
                }
            )
        return explanations

    def _event_link(self, event: LearningEvidenceEvent | None) -> str | None:
        if event is None or event.conv_id is None:
            return None
        return _evidence_link(event.conv_id, event.user_id, "transcript")

    @staticmethod
    def _parse_datetime(value: str | None) -> datetime | None:
        if not value:
            return None
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed

    @staticmethod
    def _count_concerns_by(concerns: list[ManagerConcern], attr: str) -> dict[str, int]:
        counts: Counter[str] = Counter(getattr(item, attr) for item in concerns)
        return dict(sorted(counts.items()))

    def _build_high_repeat_mentor_users(
        self,
        insights: list[ManagerSessionInsight],
        users: dict[str, _UserSummary],
        *,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        mentor_insights = [insight for insight in insights if insight.session_kind == "mentor_standalone"]
        by_user: dict[str, list[ManagerSessionInsight]] = defaultdict(list)
        for insight in mentor_insights:
            by_user[insight.user_id].append(insight)

        items = []
        for user_id, entries in by_user.items():
            if len(entries) < _HIGH_REPEAT_MENTOR_THRESHOLD:
                continue
            latest = max(entries, key=lambda item: item.updated_at)
            user = users.get(user_id)
            items.append(
                {
                    "user_id": user.username if user else str(user_id),
                    "username": user.username if user else None,
                    "preferred_name": user.preferred_name if user else None,
                    "mentor_session_count": len(entries),
                    "evidence_link": _evidence_link(latest.conv_id, latest.user_id, "summary"),
                }
            )
        items.sort(key=lambda item: (-item["mentor_session_count"], item["user_id"]))
        return items[:limit]

    def _build_high_abandonment_exercises(
        self,
        insights: list[ManagerSessionInsight],
        exercises: dict[int, _ExerciseSummary],
        *,
        limit: int = 5,
    ) -> list[dict[str, Any]]:
        by_exercise: dict[int, Counter[str]] = defaultdict(Counter)
        sample_conv_by_exercise: dict[int, tuple[str, str]] = {}
        for insight in insights:
            if insight.exercise_id is None:
                continue
            status = self._status_of(insight)
            by_exercise[insight.exercise_id][status] += 1
            if status == "abandoned" and insight.exercise_id not in sample_conv_by_exercise:
                sample_conv_by_exercise[insight.exercise_id] = (insight.conv_id, insight.user_id)

        items = []
        for exercise_id, counts in by_exercise.items():
            abandoned_count = counts.get("abandoned", 0)
            if abandoned_count == 0:
                continue
            exercise = exercises.get(exercise_id)
            items.append(
                {
                    "exercise_id": exercise_id,
                    "title": exercise.title if exercise else None,
                    "abandoned_count": abandoned_count,
                    "completed_count": counts.get("completed", 0),
                    "insufficient_evidence_count": counts.get("insufficient_evidence", 0),
                    "evidence_link": _evidence_link(
                        sample_conv_by_exercise[exercise_id][0],
                        sample_conv_by_exercise[exercise_id][1],
                        "summary",
                    ),
                }
            )
        items.sort(
            key=lambda item: (
                -item["abandoned_count"],
                -item["insufficient_evidence_count"],
                item["exercise_id"],
            )
        )
        return items[:limit]

    def _build_persistent_confusion_cases(
        self,
        *,
        insights: list[ManagerSessionInsight],
        users: dict[str, _UserSummary],
        exercises: dict[int, _ExerciseSummary],
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        by_user: dict[str, list[ManagerSessionInsight]] = defaultdict(list)
        for insight in insights:
            by_user[insight.user_id].append(insight)

        items = []
        for user_id, user_insights in by_user.items():
            ordered = sorted(user_insights, key=lambda item: (item.updated_at, item.conv_id))
            for idx, insight in enumerate(ordered):
                if self._status_of(insight) != "completed" or insight.exercise_id is None:
                    continue
                topics = self._topics_of(insight)
                if not topics:
                    continue
                persistent_topics = self._persistent_topics(
                    topics=topics,
                    later_insights=ordered[idx + 1 :],
                )
                if not persistent_topics:
                    continue
                user = users.get(user_id)
                exercise = exercises.get(insight.exercise_id)
                items.append(
                    {
                        "user_id": user.username if user else str(user_id),
                        "username": user.username if user else None,
                        "preferred_name": user.preferred_name if user else None,
                        "exercise_id": insight.exercise_id,
                        "exercise_title": exercise.title if exercise else None,
                        "topics": persistent_topics,
                        "summary_link": _evidence_link(insight.conv_id, user_id, "summary"),
                    }
                )
        items.sort(key=lambda item: (item["user_id"], item["exercise_id"]))
        return items[:limit]

    def _persistent_topics(
        self,
        *,
        topics: list[str],
        later_insights: list[ManagerSessionInsight],
    ) -> list[str]:
        later_topic_names = {
            topic
            for insight in later_insights
            for topic in self._topics_of(insight)
        }
        persistent = []
        for topic in topics:
            in_later_analytics = topic in later_topic_names
            if in_later_analytics:
                persistent.append(topic)
        return persistent

    def _insight_has_persistent_confusion(
        self,
        insight: ManagerSessionInsight,
        *,
        all_insights: list[ManagerSessionInsight],
    ) -> bool:
        if self._status_of(insight) != "completed":
            return False
        later_insights = [
            candidate
            for candidate in all_insights
            if candidate.user_id == insight.user_id and candidate.updated_at > insight.updated_at
        ]
        return bool(
            self._persistent_topics(
                topics=self._topics_of(insight),
                later_insights=later_insights,
            )
        )

    @staticmethod
    def _status_of(insight: ManagerSessionInsight) -> str:
        if isinstance(insight.exercise_outcome, dict):
            status = insight.exercise_outcome.get("status")
            if isinstance(status, str) and status:
                return status
        return "insufficient_evidence"

    @staticmethod
    def _effectiveness_rating_of(insight: ManagerSessionInsight) -> str | None:
        if isinstance(insight.effectiveness, dict):
            rating = insight.effectiveness.get("rating")
            if isinstance(rating, str):
                return rating
        return None

    @staticmethod
    def _topics_of(insight: ManagerSessionInsight) -> list[str]:
        if not isinstance(insight.difficulty_topics, list):
            return []
        topics = []
        for topic_entry in insight.difficulty_topics:
            topic = _topic_name(topic_entry)
            if topic is not None:
                topics.append(topic)
        return topics

    @staticmethod
    def _progress_of(insight: ManagerSessionInsight) -> list[dict[str, Any]]:
        if not isinstance(insight.topic_progress, list):
            return []
        return [item for item in insight.topic_progress if isinstance(item, dict)]

    @staticmethod
    def _latest_by_user(insights: list[ManagerSessionInsight]) -> dict[str, ManagerSessionInsight]:
        latest: dict[str, ManagerSessionInsight] = {}
        for insight in insights:
            current = latest.get(insight.user_id)
            if current is None or insight.updated_at > current.updated_at:
                latest[insight.user_id] = insight
        return latest
