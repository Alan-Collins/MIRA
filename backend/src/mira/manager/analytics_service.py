"""Read-only manager analytics aggregation service."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import re
from typing import Any

from fastapi import HTTPException

from .identity import resolve_student_key
from ..execution.base import CodeRunner
from ..storage.course_repository import CourseRepository
from ..storage.base import POPUP_MARKER_ROLE, Message
from ..exercise.file_service import build_run_kwargs
from ..ai_assisted_dev import decision_timeline, tool_versions
from ..llm.json_stream import visible_reply_text
from ..predict_run import prediction_item_uid, run_output_item_uid, advance_item_uid
from ..transcript_view import student_visible_text
from ..storage.evidence_repository import (
    EvidenceRepository,
    LearningEvidenceEvent,
    resolve_probe_runs,
)
from ..course.visibility import is_window_visible
from ..learning.state_service import ASSISTED_CONTEXTS as _ASSISTED_CONTEXTS
from ..storage.exercise_repository import ExerciseRepository
from ..storage.profile_repository import ProfileRepository
from ..storage.sqlite import SqliteRepository


MASTERY_STATUS_KEYS = (
    "mastered",
    "partial",
    "struggling",
    "misconception",
    "insufficient_evidence",
    "not_observed",
)
_DRIVER_CODE_RE = re.compile(r'```(\w+)\n(.*?)```', re.DOTALL)


@dataclass(frozen=True)
class _UserSummary:
    user_id: int
    username: str
    preferred_name: str | None
    role: str = "user"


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


def _evidence_link(conv_id: str, user_id: str, tab: str) -> str:
    return f"mira://evidence?conv_id={conv_id}&user_id={user_id}&tab={tab}"


def _roster_entry(
    user: "_UserSummary | None",
    *,
    user_id: Any,
    detail: str | None = None,
    evidence_link: str | None = None,
) -> dict[str, Any]:
    """One student behind one count.

    A count on an aggregate row is a claim about a named set — "7 mastered" is
    seven people — so the set travels with the number and the UI hangs the
    drill-down off the cell. The row-level ``evidence_link`` these replace could
    only ever be one arbitrary member of the set standing for all of it.

    ``detail`` is the secondary string the roster reads by: a status for a state
    roster, the interpretation for a misconception. ``user_id`` carries the
    username, matching every other reporting row.
    """
    return {
        "user_id": user.username if user else str(user_id),
        "username": user.username if user else None,
        "preferred_name": user.preferred_name if user else None,
        "detail": detail,
        "evidence_link": evidence_link,
    }


def _as_user_key(user_id: Any) -> Any:
    """`_load_users` is keyed by the integer id; evidence events carry it as text."""
    try:
        return int(user_id)
    except (TypeError, ValueError):
        return user_id


def _completion_columns(row: dict[str, Any] | None) -> dict[str, Any]:
    """The completion/mastery half of a per-exercise row.

    An exercise nobody has completed still gets a row — the funnel is the list
    of exercises, and completion only ever added columns to it — so absence has
    to render as zeroes rather than as missing keys.
    """
    if row is None:
        return {
            "objectives": [],
            "completed_count": 0,
            "mastered_student_count": 0,
            "completed_without_mastery_count": 0,
            "popup_session_count": 0,
            "popup_user_count": 0,
            "rosters": {"completed": [], "mastered": [], "without_mastery": []},
        }
    return {
        key: row[key]
        for key in (
            "objectives",
            "completed_count",
            "mastered_student_count",
            "completed_without_mastery_count",
            "popup_session_count",
            "popup_user_count",
            "rosters",
        )
    }


def _date_range(start: str, end: str) -> list[str]:
    """Every ISO date from start to end inclusive.

    Gap-free is what makes the line honest: a day with no evidence is a flat
    stretch, not a missing sample the chart would interpolate over.
    """
    first = date.fromisoformat(start)
    last = date.fromisoformat(end)
    if last < first:
        return [start]
    return [(first + timedelta(days=offset)).isoformat() for offset in range((last - first).days + 1)]


def _belief_key(text: str) -> str:
    """Group key for two students holding the same wrong belief.

    Case, spacing and trailing punctuation differ between extractions of the
    same sentence; anything past that is a genuinely different wording, and
    merging on meaning would need a model. Two phrasings of one belief therefore
    show as two rows — honest, and the objective they hang under keeps them
    adjacent.
    """
    return " ".join(re.sub(r"[^a-z0-9 ]+", "", text.lower()).split())


def _regression_span(state: dict[str, Any]) -> str:
    """When the objective was held and when it came apart.

    The pair of dates is what separates a real regression from the extractor
    disagreeing with itself a day apart.
    """
    held = (state.get("mastered_at") or "")[:10]
    lost = (state.get("regressed_at") or "")[:10]
    if held and lost:
        return f"mastered {held} → regressed {lost}"
    return f"regressed {lost}" if lost else state["current_status"]


def _empty_status_rosters() -> dict[str, list[dict[str, Any]]]:
    return {"students": [], **{key: [] for key in MASTERY_STATUS_KEYS}}


# The prompt cache's ephemeral TTL. A reply landing after this pays full price
# for the whole prefix, which is the single thing this histogram is read for.
CACHE_WINDOW_SECONDS = 300

# Finest at the fast end, following TURNAROUND_BINS' reasoning: most replies are
# quick, and one "<1m" bucket would swallow the sample and say nothing.
REPLY_DELAY_BINS: tuple[tuple[str, int | None], ...] = (
    ("<10s", 10),
    ("10-30s", 30),
    ("30-60s", 60),
    ("1-2m", 120),
    ("2-5m", 300),
    ("5-15m", 900),
    ("15-60m", 3600),
    ("1h+", None),
)


def _reply_bin_index(seconds: float) -> int:
    for index, (_, upper) in enumerate(REPLY_DELAY_BINS):
        if upper is None or seconds < upper:
            return index
    return len(REPLY_DELAY_BINS) - 1


def _parse_ts(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except (TypeError, ValueError):
        return None


def _median(values: list[float | int | None]) -> float | None:
    """Median of the values that exist, or None when none do.

    Medians rather than means throughout the engagement report: one student who
    left a tab open overnight would otherwise set the "typical" time on task.
    """
    present = sorted(v for v in values if v is not None)
    if not present:
        return None
    middle = len(present) // 2
    if len(present) % 2:
        return round(float(present[middle]), 1)
    return round((present[middle - 1] + present[middle]) / 2, 1)


def _minutes_between(first_ts: str | None, last_ts: str | None) -> float | None:
    if not first_ts or not last_ts:
        return None
    try:
        delta = datetime.fromisoformat(last_ts) - datetime.fromisoformat(first_ts)
    except (TypeError, ValueError):
        return None
    return max(0.0, delta.total_seconds() / 60)


def _assistance_context(event: LearningEvidenceEvent | None) -> str | None:
    if event is None or not isinstance(event.source_json, dict):
        return None
    value = event.source_json.get("assistance_context")
    return value if isinstance(value, str) else None


def _display_content(kind: str, msg: Message) -> str:
    """As ``chat_service._display_content``: a JSON persona turn shows only its
    ``response_message``, whatever session kind produced it.

    A student turn is reduced to what the student actually saw of it — see
    ``transcript_view.student_visible_text``. It returns ``""`` for a turn that
    was wiring end to end, and the caller drops those.
    """
    if msg.role == "assistant":
        return visible_reply_text(msg.content)
    if msg.role == "user":
        return student_visible_text(msg.content)
    return msg.content


def _predict_run_items(
    kind: str, messages: list[Message], prediction_items_json: str | None
) -> list[dict[str, Any]]:
    """The snippets a predict-run student actually opened, with what they printed.

    A predict-run review has no code snapshots to replay — the code is the
    exercise's, not the student's — so the pane is driven from the authored
    snippets instead, narrowed to the ones the transcript shows the student
    reaching and paired with the reveal that was recorded for each.

    The output is replayed rather than re-run: it is what the student saw, and a
    snippet whose whole point is a traceback would otherwise print something
    else here. A snippet reached but never run carries ``output=None``.
    """
    if kind != "predict_run":
        return []
    try:
        items = json.loads(prediction_items_json or "[]")
    except (json.JSONDecodeError, TypeError):
        return []
    if not isinstance(items, list):
        return []

    # First mention wins for the ts: the turn that opened the snippet is what a
    # click in the transcript should rewind to.
    opened_at: dict[str, str] = {}
    outputs: dict[str, str] = {}
    for message in messages:
        uid = (
            prediction_item_uid(message.content)
            or run_output_item_uid(message.content)
            or advance_item_uid(message.content)
        )
        if uid is None:
            continue
        opened_at.setdefault(uid, message.ts)
        run_uid = run_output_item_uid(message.content)
        if run_uid is not None and run_uid not in outputs:
            _, _, body = message.content.partition("\n")
            outputs[run_uid] = body

    out: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        uid = str(item.get("item_uid") or "")
        if uid not in opened_at:
            continue
        out.append({
            "item_uid": uid,
            "language": item.get("language") or "python",
            "code": str(item.get("code") or ""),
            "question": str(item.get("question") or ""),
            "ts": opened_at[uid],
            "output": outputs.get(uid),
        })
    return out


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


class ManagerAnalyticsService:
    def __init__(
        self,
        *,
        repo: SqliteRepository,
        profile_repo: ProfileRepository,
        runner: CodeRunner | None = None,
        evidence_repo: EvidenceRepository | None = None,
        exercise_repo: ExerciseRepository | None = None,
        course_repo: CourseRepository | None = None,
        image_repo=None,
    ) -> None:
        self._repo = repo
        self._profile_repo = profile_repo
        self._runner = runner
        self._evidence_repo = evidence_repo
        self._exercise_repo = exercise_repo
        self._course_repo = course_repo
        self._image_repo = image_repo

    async def get_overview(
        self, *, at: datetime | None = None, module_id: int | None = None
    ) -> dict[str, Any]:
        users = await self._load_users()
        exercises = await self._load_exercises()
        popup_usage = await self._popup_usage_by_exercise()
        events = await self._evidence_events()

        # Module filter: scope evidence to events whose exercise belongs to the
        # selected module. Test-out events (no exercise) are dropped when a module
        # is selected, matching the objectives sub-report's exercise scoping.
        if module_id is not None:
            in_module = {
                eid for eid, ex in exercises.items() if ex.module_id == module_id
            }
            scoped_events = [e for e in events if e.exercise_id in in_module]
        else:
            scoped_events = events

        objectives = await self._build_objective_reports(
            exercises=exercises,
            users=users,
            at=at,
            popup_usage=popup_usage,
            module_id=module_id,
            events=events,
        )
        return {
            "totals": {
                "session_count": len({e.conv_id for e in scoped_events if e.conv_id}),
                "student_count": len({e.user_id for e in scoped_events}),
                "exercise_count": len(
                    {e.exercise_id for e in scoped_events if e.exercise_id is not None}
                ),
            },
            "headline": self._headline(objectives, users=users),
            "objectives": objectives,
        }

    def _headline(
        self, objectives: dict[str, Any], *, users: dict[int, _UserSummary]
    ) -> dict[str, int]:
        """The figures Overview leads with — what is wrong right now.

        Overview used to be the mastery distribution rendered a second time.
        These are instead the handful of numbers that send a manager somewhere:
        each one is a count the section below it explains, and every one of them
        is derived from what that section already computed, so the page cannot
        disagree with itself.
        """
        follow_up = objectives["students_needing_follow_up"]
        assessed = {row["user_id"] for row in objectives["status_by_student"]}
        students = [user for user in users.values() if user.role != "manager"]
        misconceptions = sum(row["open_count"] for row in objectives["misconception_frequency"])
        unparented = objectives.get("unparented_misconceptions")
        return {
            "students_needing_attention": len({row["user_id"] for row in follow_up}),
            "never_assessed_students": len(
                [user for user in students if user.username not in assessed]
            ),
            "open_misconceptions": misconceptions + (unparented["open_count"] if unparented else 0),
            "objectives_with_regressions": len(objectives["regressions"]),
            "exercises_completed_without_mastery": objectives[
                "_exercises_completed_without_mastery"
            ],
            "hidden_tests_passed_without_mastery": sum(
                row["passed_without_mastery_count"] for row in objectives["hidden_test_results"]
            ),
        }

    async def get_assisted_mastery(self, *, module_id: int | None = None) -> dict[str, Any]:
        """Mastery a student only reached with a mentor's help.

        The signal is per evidence *item*, not per conversation: the extractor
        sets `guided`, the summarizer turns that into `assistance_context`
        (`mentor_popup` where the session's transcript carried spliced popup
        segments, `mentor_standalone` in those chats), and `LearningStateService`
        caps such a `mastered` item at `partial` with `pending_unassisted` set.

        Both halves are reported because neither answers on its own. The **state**
        flag says who is waiting on a solo re-demonstration right now — the
        actionable list. The **events** say how often mastery on an objective
        needed scaffolding at all, which is a statement about the material and
        survives the student later proving it unassisted (which clears the flag
        but not the history).
        """
        users = await self._load_users()
        objectives = await self._objectives_by_id()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
        events = await self._evidence_events()
        states = await self._all_objective_states()

        def _named(user) -> dict[str, Any]:
            return {
                "user_id": user.username if user else "",
                "username": user.username if user else None,
                "preferred_name": user.preferred_name if user else None,
            }

        events_by_id = {event.id: event for event in events}

        # Per student, so a totals row can never disagree with the rows above it.
        per_student: dict[int, dict[str, Any]] = {}

        def _student_bucket(user_id: int) -> dict[str, Any]:
            bucket = per_student.get(user_id)
            if bucket is None:
                bucket = {
                    **_named(users.get(user_id)),
                    "assisted_event_count": 0,
                    "popup_count": 0,
                    "standalone_count": 0,
                    "capped_objective_count": 0,
                    "mastered_objective_count": 0,
                }
                per_student[user_id] = bucket
            return bucket

        capped: list[dict[str, Any]] = []
        capped_students_by_objective: dict[int, set[int]] = defaultdict(set)
        capped_rosters_by_objective: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for state in states:
            objective = objectives.get(state["objective_id"])
            if objective is None:
                continue
            bucket = _student_bucket(state["user_id"])
            if state["current_status"] == "mastered":
                bucket["mastered_objective_count"] += 1
            if not state["pending_unassisted"]:
                continue
            latest = events_by_id.get(state["latest_evidence_event_id"])
            bucket["capped_objective_count"] += 1
            capped_students_by_objective[state["objective_id"]].add(state["user_id"])
            capped_rosters_by_objective[state["objective_id"]].append(
                _roster_entry(
                    users.get(state["user_id"]),
                    user_id=state["user_id"],
                    detail=_assistance_context(latest) or state["current_status"],
                    evidence_link=self._event_link(latest),
                )
            )
            capped.append(
                {
                    **self._objective_identity(objective),
                    **_named(users.get(state["user_id"])),
                    "current_status": state["current_status"],
                    "trend": state["trend"],
                    # Which kind of help, because a popup mid-exercise and a
                    # separate mentor chat are different pedagogical events that
                    # the cap itself treats identically.
                    "assistance_context": _assistance_context(latest),
                    "updated_at": state["updated_at"],
                    "evidence_link": self._event_link(latest),
                }
            )

        # Mastery-bearing evidence per objective, and how much of it was scaffolded.
        by_objective: dict[int, dict[str, Any]] = {}
        for event in events:
            if event.objective_id is None or event.status != "mastered":
                continue
            objective = objectives.get(event.objective_id)
            if objective is None:
                continue
            row = by_objective.setdefault(
                event.objective_id,
                {
                    **self._objective_identity(objective),
                    "mastery_event_count": 0,
                    "assisted_event_count": 0,
                    "popup_count": 0,
                    "standalone_count": 0,
                    "assisted_share": 0.0,
                    "capped_student_count": 0,
                    "rosters": {
                        "mastery_events": [],
                        "assisted_events": [],
                        "capped_students": [],
                    },
                },
            )
            row["mastery_event_count"] += 1
            row["rosters"]["mastery_events"].append(
                _roster_entry(
                    users.get(_as_user_key(event.user_id)),
                    user_id=event.user_id,
                    detail=_assistance_context(event) or "unassisted",
                    evidence_link=self._event_link(event),
                )
            )
            context = _assistance_context(event)
            if context in _ASSISTED_CONTEXTS:
                row["assisted_event_count"] += 1
                row["rosters"]["assisted_events"].append(row["rosters"]["mastery_events"][-1])
                bucket = _student_bucket(event.user_id)
                bucket["assisted_event_count"] += 1
                if context == "mentor_popup":
                    row["popup_count"] += 1
                    bucket["popup_count"] += 1
                else:
                    row["standalone_count"] += 1
                    bucket["standalone_count"] += 1

        for objective_id, row in by_objective.items():
            total = row["mastery_event_count"]
            row["assisted_share"] = row["assisted_event_count"] / total if total else 0.0
            row["capped_student_count"] = len(capped_students_by_objective.get(objective_id, ()))
            row["rosters"]["capped_students"] = capped_rosters_by_objective.get(objective_id, [])

        capped.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        by_objective_rows = sorted(
            by_objective.values(),
            key=lambda item: (-item["assisted_event_count"], item["objective_slug"]),
        )
        by_student_rows = sorted(per_student.values(), key=lambda item: item["user_id"])
        return {
            "capped": capped,
            "by_objective": by_objective_rows,
            "by_student": by_student_rows,
        }

    # Statuses that put an objective on a student's at-risk list: anything short
    # of mastery that the extractor has actually seen. `not_observed` and
    # `insufficient_evidence` are absences, not problems.
    _AT_RISK_STATUSES = frozenset({"misconception", "struggling", "partial"})

    async def get_needs_attention(
        self, *, module_id: int | None = None, at: datetime | None = None
    ) -> dict[str, Any]:
        """One row per student, ranked by how much is going wrong for them.

        A manager does not act on a single at-risk objective — steering one
        student toward one exercise is the mentor persona's job, not a report's.
        What no other table could show is the student who is struggling
        *broadly*, because that fact was spread across objective statuses,
        misconceptions, the assistance cap and abandoned sessions, in four
        different sections.

        A student with no evidence at all is included deliberately. Every other
        table drops them for want of a row to render, which makes "never
        engaged" the one failure mode reporting cannot see.
        """
        users = await self._load_users()
        students = {uid: user for uid, user in users.items() if user.role != "manager"}
        objectives = await self._objectives_by_id()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
        states = await self._all_objective_states()
        events = await self._evidence_events()
        events_by_id = {event.id: event for event in events}
        resolved_uids = {
            event.resolves_event_uid for event in events if event.resolves_event_uid
        }

        rows: dict[int, dict[str, Any]] = {
            uid: {
                "user_id": user.username,
                "username": user.username,
                "preferred_name": user.preferred_name,
                "at_risk_count": 0,
                "open_misconception_count": 0,
                "regression_count": 0,
                "capped_count": 0,
                "mastered_count": 0,
                "popup_count": 0,
                "standalone_count": 0,
                "abandoned_count": 0,
                "assessed_objective_count": 0,
                "never_assessed": True,
                "objectives": [],
            }
            for uid, user in students.items()
        }

        for state in states:
            objective = objectives.get(state["objective_id"])
            row = rows.get(_as_user_key(state["user_id"]))
            if objective is None or row is None:
                continue
            row["assessed_objective_count"] += 1
            row["never_assessed"] = False
            if state["current_status"] == "mastered":
                row["mastered_count"] += 1
            if state["pending_unassisted"]:
                row["capped_count"] += 1
            regressed = state["trend"] == "regression"
            if regressed:
                row["regression_count"] += 1
            if state["current_status"] in self._AT_RISK_STATUSES or regressed:
                row["at_risk_count"] += 1
                latest = events_by_id.get(state["latest_evidence_event_id"])
                row["objectives"].append(
                    {
                        **self._objective_identity(objective),
                        "current_status": state["current_status"],
                        "trend": state["trend"],
                        "pending_unassisted": state["pending_unassisted"],
                        "evidence_link": self._event_link(latest),
                    }
                )

        in_scope_objectives = set(objectives)
        for event in events:
            row = rows.get(_as_user_key(event.user_id))
            if row is None:
                continue
            # An unattached misconception has no objective to scope by, so it
            # counts only when the whole course is in view.
            in_scope = (
                event.objective_id in in_scope_objectives
                if event.objective_id is not None
                else module_id is None
            )
            if (
                in_scope
                and event.status == "misconception"
                and event.event_uid not in resolved_uids
            ):
                row["open_misconception_count"] += 1
            context = _assistance_context(event)
            if context == "mentor_popup":
                row["popup_count"] += 1
            elif context == "mentor_standalone":
                row["standalone_count"] += 1

        # Unfinished sessions roll up to the exercise now, so the count comes
        # out of those rosters. They name a student by username, which is what
        # every reporting row carries, so the index is by name.
        by_username = {row["username"]: row for row in rows.values() if row["username"]}
        engagement = await self.get_engagement(module_id=module_id, at=at)
        for exercise in engagement["funnel"]:
            for entry in exercise["rosters"]["unfinished"]:
                row = by_username.get(entry["username"])
                if row is not None:
                    row["abandoned_count"] += 1

        for row in rows.values():
            row["objectives"].sort(key=lambda item: item["objective_slug"])

        ordered = sorted(
            rows.values(),
            key=lambda row: (
                -row["at_risk_count"],
                -row["open_misconception_count"],
                -row["abandoned_count"],
                row["username"] or "",
            ),
        )
        return {"students": ordered}

    async def get_engagement(
        self, *, module_id: int | None = None, at: datetime | None = None
    ) -> dict[str, Any]:
        """Who started an exercise, who finished it, and who came back.

        The funnel's denominator is **visibility-aware**: eligible counts the
        students who can see the exercise at ``at``, resolved through the same
        ``is_window_visible`` gate the student routes use. The alternative —
        everyone enrolled — is stable but counts students against work they
        cannot reach, which reads as a cohort-wide gap that does not exist. The
        cost is that the figure moves as windows open and close, so the payload
        stamps the moment it was judged at.
        """
        now = at or datetime.now(timezone.utc)
        users = await self._load_users()
        students = {uid: u for uid, u in users.items() if u.role != "manager"}
        # Completion and mastery used to be a separate table in another section,
        # keyed by the same exercise. Reading either alone answered half of "how
        # is this exercise going", so they are columns on this row now.
        completion_by_exercise = {
            row["exercise_id"]: row
            for row in await self._exercise_completion_vs_mastery(module_id=module_id)
        }

        async with self._repo._conn.execute(
            "SELECT id, title, slug, kind, module_id, status, available_from,"
            " available_until, archived_at, target_user_id"
            " FROM exercises"
            " WHERE COALESCE(is_test_draft, 0) = 0"
            " ORDER BY module_id, id"
        ) as cur:
            exercise_rows = await cur.fetchall()
        if module_id is not None:
            exercise_rows = [row for row in exercise_rows if row[4] == module_id]

        # Sessions per exercise × student, and whether each one ever executed
        # anything. A run leaves a `[TERMINAL OUTPUT]` turn in the transcript
        # everywhere except ai_assisted_dev, where that rider is stripped by
        # design and `probe_runs` is the record instead.
        async with self._repo._conn.execute(
            "SELECT s.conv_id, s.exercise_id, s.user_id, s.kind, s.created_at,"
            "  (SELECT COUNT(*) FROM messages m"
            "     WHERE m.conv_id = s.conv_id AND m.hidden = 0) AS turns,"
            "  (SELECT MAX(m.ts) FROM messages m WHERE m.conv_id = s.conv_id) AS last_ts,"
            "  (SELECT MIN(m.ts) FROM messages m WHERE m.conv_id = s.conv_id) AS first_ts,"
            "  ((SELECT COUNT(*) FROM messages m"
            "      WHERE m.conv_id = s.conv_id AND m.content LIKE '%[TERMINAL OUTPUT]%')"
            "   + (SELECT COUNT(*) FROM probe_runs p WHERE p.conv_id = s.conv_id)"
            "   + (SELECT COUNT(*) FROM hidden_test_runs h WHERE h.conv_id = s.conv_id))"
            "   AS run_signals"
            " FROM sessions s"
            " WHERE s.exercise_id IS NOT NULL AND s.user_id IS NOT NULL"
            "   AND COALESCE(s.is_test_run, 0) = 0"
            " ORDER BY s.exercise_id, s.user_id, s.created_at"
        ) as cur:
            session_rows = await cur.fetchall()

        # Parent rows only: TA office hours also writes a row per topic, and
        # counting those would report one student as several.
        async with self._repo._conn.execute(
            "SELECT user_id, exercise_id, COALESCE(manual_status, status)"
            " FROM user_exercise_state WHERE topic_uid = ''"
        ) as cur:
            state_rows = await cur.fetchall()

        status_by_pair: dict[tuple[int, int], str] = {
            (int(row[0]), int(row[1])): row[2] for row in state_rows
        }
        sessions_by_exercise: dict[int, list[Any]] = defaultdict(list)
        for row in session_rows:
            sessions_by_exercise[row[1]].append(row)

        funnel = []
        for (
            exercise_id,
            title,
            slug,
            kind,
            ex_module_id,
            status,
            available_from,
            available_until,
            archived_at,
            target_user_id,
        ) in exercise_rows:
            visible, reason = is_window_visible(
                status=status or "available",
                available_from=available_from,
                available_until=available_until,
                archived_at=archived_at,
                now=now,
            )
            if target_user_id is not None:
                # A user-scoped custom exercise is only ever "available" to one
                # student, so the cohort is not its denominator.
                eligible = {int(target_user_id)} & set(students)
                visible, reason = True, "user_scoped"
            else:
                eligible = set(students) if visible else set()

            rows = sessions_by_exercise.get(exercise_id, [])
            attempts_by_user: dict[int, list[Any]] = defaultdict(list)
            for row in rows:
                try:
                    attempts_by_user[int(row[2])].append(row)
                except (TypeError, ValueError):
                    continue

            started = set(attempts_by_user)
            finished = {
                uid for uid in eligible | started
                if status_by_pair.get((uid, exercise_id)) == "finished"
            }
            in_progress = {
                uid for uid in eligible | started
                if status_by_pair.get((uid, exercise_id)) == "in_progress"
            }
            never_ran = {
                uid for uid, attempts in attempts_by_user.items()
                if not any((row[8] or 0) > 0 for row in attempts)
            }
            durations = [
                _minutes_between(row[7], row[6])
                for attempts in attempts_by_user.values()
                for row in attempts
            ]
            turn_counts = [
                row[5] for attempts in attempts_by_user.values() for row in attempts
            ]

            # Retries and unfinished sessions are per-exercise facts with
            # per-student evidence, so they are columns on this row with the
            # sessions behind them as rosters — not two more exercise-keyed
            # tables asking a manager to chase individuals.
            retried: list[dict[str, Any]] = []
            unfinished: list[tuple[int, dict[str, Any]]] = []
            for user_id, attempts in sorted(attempts_by_user.items()):
                user = students.get(user_id) or users.get(user_id)
                if len(attempts) > 1:
                    retried.append(
                        _roster_entry(
                            user,
                            user_id=user_id,
                            detail=f"{len(attempts)} attempts",
                            evidence_link=_evidence_link(
                                attempts[-1][0], str(user_id), "transcript"
                            ),
                        )
                    )
                if status_by_pair.get((user_id, exercise_id)) == "finished":
                    continue
                for row in attempts:
                    turns = row[5] or 0
                    ran = (row[8] or 0) > 0
                    unfinished.append(
                        (
                            turns,
                            _roster_entry(
                                user,
                                user_id=user_id,
                                detail=(
                                    f"{turns} turn{'' if turns == 1 else 's'}"
                                    f"{', ran code' if ran else ', never ran code'}"
                                ),
                                evidence_link=_evidence_link(row[0], str(user_id), "transcript"),
                            ),
                        )
                    )
            # Fewest turns first: a session abandoned on turn two is a different
            # problem from one abandoned near the end, and the shallow ones are
            # the ones a manager can still do something about.
            unfinished.sort(key=lambda pair: pair[0])
            unfinished_entries = [entry for _, entry in unfinished]

            funnel.append(
                {
                    "exercise_id": exercise_id,
                    "exercise_title": title,
                    "exercise_slug": slug,
                    "kind": kind,
                    "module_id": ex_module_id,
                    "visible": visible,
                    "visibility_reason": reason,
                    "eligible_count": len(eligible),
                    "started_count": len(started),
                    "in_progress_count": len(in_progress),
                    # The student's own flag, from `user_exercise_state`. Named
                    # apart from `completed_count` — the extractor's verdict on
                    # the transcript — because a gap between the two is a real
                    # thing to notice, and "finished"/"completed" hid it.
                    "marked_done_count": len(finished),
                    "never_started_count": len(eligible - started),
                    "never_ran_count": len(never_ran),
                    "session_count": len(rows),
                    "median_minutes": _median(durations),
                    "median_turns": _median(turn_counts),
                    "retried_count": len(retried),
                    "unfinished_count": len(unfinished_entries),
                    **_completion_columns(completion_by_exercise.get(exercise_id)),
                }
            )
            funnel[-1]["rosters"] = {
                **funnel[-1]["rosters"],
                "retried": retried,
                "unfinished": unfinished_entries,
            }

        return {"at": now.isoformat(), "funnel": funnel}

    async def get_mastery_trend(
        self,
        *,
        since: str | None = None,
        until: str | None = None,
        module_id: int | None = None,
    ) -> dict[str, Any]:
        """Whether the class is moving, day by day.

        Every other learning report is a snapshot of now: a manager mid-semester
        could see the shape of the cohort but not whether it was changing. The
        evidence ledger stamps every event, so the series was always derivable —
        nothing here is new data, only the axis nobody had drawn.

        ``mastered_total`` counts distinct (student, objective) pairs that have
        reached mastery by that date, so a student re-demonstrating an objective
        does not inflate the line. It is cumulative and therefore monotonic: a
        later regression is a fact about the *state*, and flattening it into this
        curve would make "how much has been learned" and "how much is currently
        held" the same number, which they are not.
        """
        objectives = await self._objectives_by_id()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
        users = await self._load_users()
        students = [user for user in users.values() if user.role != "manager"]
        events = [
            event
            for event in await self._evidence_events()
            if event.objective_id in objectives
        ]

        dates = [event.created_at[:10] for event in events if event.created_at]
        start = since or (min(dates) if dates else None)
        end = until or (max(dates) if dates else None)
        if start is None or end is None:
            today = datetime.now(timezone.utc).date().isoformat()
            start = end = today

        first_mastery: dict[tuple[str, int], str] = {}
        raised_by_day: dict[str, int] = defaultdict(int)
        for event in events:
            day = (event.created_at or "")[:10]
            if not day:
                continue
            if event.status == "mastered":
                key = (event.user_id, event.objective_id)
                if key not in first_mastery or day < first_mastery[key]:
                    first_mastery[key] = day
            elif event.status == "misconception":
                raised_by_day[day] += 1

        newly_by_day: dict[str, int] = defaultdict(int)
        for day in first_mastery.values():
            newly_by_day[day] += 1

        # Mastery earned before the window still counts toward the running
        # total, or the line would start at zero on a course already underway.
        running = sum(1 for day in first_mastery.values() if day < start)
        points = []
        for day in _date_range(start, end):
            running += newly_by_day.get(day, 0)
            points.append(
                {
                    "date": day,
                    "mastered_total": running,
                    "newly_mastered": newly_by_day.get(day, 0),
                    "misconceptions_raised": raised_by_day.get(day, 0),
                }
            )
        return {
            "points": points,
            # A rising line says nothing without the total it climbs toward.
            "possible_pairs": len(students) * len(objectives),
        }

    async def get_system_health(self) -> dict[str, Any]:
        """Pipeline failures, retry burden, and what duration data is worth showing.

        Duration is reported over **timed rows only**. `duration_ms` is stamped
        around the call the summarizer makes, and on the batch path that call is
        a *submission* — the work happens in another process hours later — so
        those rows record 0. Averaging them in reports a median of about a second
        for work that takes several. The batch turnaround histogram is the honest
        answer for the deferred path; this is the live one.
        """
        async with self._repo._conn.execute(
            "SELECT pipeline_name, status, duration_ms, validation_error"
            " FROM pipeline_audit_logs"
        ) as cur:
            rows = await cur.fetchall()

        by_pipeline: dict[str, dict[str, Any]] = {}
        failure_counts: dict[str, int] = defaultdict(int)
        for pipeline_name, status, duration_ms, validation_error in rows:
            bucket = by_pipeline.setdefault(
                pipeline_name,
                {
                    "pipeline_name": pipeline_name,
                    "total": 0,
                    "failed": 0,
                    "failure_rate": 0.0,
                    "timed_count": 0,
                    "median_ms": None,
                    "max_ms": None,
                    "_durations": [],
                },
            )
            bucket["total"] += 1
            if status == "failed":
                bucket["failed"] += 1
                failure_counts[(validation_error or "unknown error").strip()] += 1
            if duration_ms:  # 0 and NULL both mean "not measured here"
                bucket["_durations"].append(duration_ms)

        pipelines = []
        for bucket in by_pipeline.values():
            durations = sorted(bucket.pop("_durations"))
            bucket["timed_count"] = len(durations)
            bucket["failure_rate"] = (
                round(bucket["failed"] / bucket["total"], 4) if bucket["total"] else 0.0
            )
            if durations:
                bucket["median_ms"] = int(_median(durations) or 0)
                bucket["max_ms"] = durations[-1]
            pipelines.append(bucket)
        pipelines.sort(key=lambda item: (-item["failed"], item["pipeline_name"]))

        failures = [
            {"error": error, "count": count}
            for error, count in sorted(
                failure_counts.items(), key=lambda kv: (-kv[1], kv[0])
            )
        ]

        # Retry burden: how many attempts sessions have cost, and whether any of
        # them ever worked. Summarisation Failures lists the parked sessions; it
        # cannot say whether retrying is worth the manager's click.
        async with self._repo._conn.execute(
            "SELECT pipeline_attempts, pipeline_status, COUNT(*)"
            " FROM sessions WHERE COALESCE(pipeline_attempts, 0) > 0"
            " GROUP BY pipeline_attempts, pipeline_status"
            " ORDER BY pipeline_attempts"
        ) as cur:
            retry_rows = await cur.fetchall()
        retry_burden = [
            {
                "attempts": row[0],
                "pipeline_status": row[1],
                "session_count": row[2],
            }
            for row in retry_rows
        ]

        return {
            "pipelines": pipelines,
            "failures": failures,
            "retry_burden": retry_burden,
        }

    async def get_reply_delays(self) -> dict[str, Any]:
        """How long students take to answer, against the prompt-cache window.

        The same computation the response-delays CSV has always done, binned
        server-side and totalled. The percentage inside the window is the number
        the measurement exists to produce — whether caching is earning its keep —
        so it is computed here rather than left to be read off the bars.
        """
        async with self._repo._conn.execute(
            "SELECT m.conv_id, s.kind, m.role, m.ts, m.content_json"
            " FROM messages m JOIN sessions s ON s.conv_id = m.conv_id"
            " WHERE s.user_id IS NOT NULL AND m.hidden = 0"
            " ORDER BY m.conv_id, m.id"
        ) as cur:
            rows = await cur.fetchall()

        gaps: list[tuple[str, float]] = []
        last_assistant: dict[str, datetime | None] = {}
        for conv_id, kind, role, ts, content_json in rows:
            parsed = _parse_ts(ts)
            if role == "assistant":
                last_assistant[conv_id] = parsed
            elif role == "user" and content_json is None:
                # A visible human turn; tool-result plumbing carries content_json.
                previous = last_assistant.get(conv_id)
                if previous is not None and parsed is not None:
                    seconds = (parsed - previous).total_seconds()
                    if seconds >= 0:
                        gaps.append((kind, seconds))

        counts = [0] * len(REPLY_DELAY_BINS)
        per_kind: dict[str, list[int]] = {}
        for kind, seconds in gaps:
            index = _reply_bin_index(seconds)
            counts[index] += 1
            per_kind.setdefault(kind, [0] * len(REPLY_DELAY_BINS))[index] += 1

        total = len(gaps)
        within = sum(1 for _, seconds in gaps if seconds < CACHE_WINDOW_SECONDS)
        return {
            "total": total,
            "within_cache_window": within,
            "within_cache_window_pct": round(100 * within / total, 1) if total else None,
            "cache_window_seconds": CACHE_WINDOW_SECONDS,
            "bins": [
                {"label": label, "upper_seconds": upper, "count": count}
                for (label, upper), count in zip(REPLY_DELAY_BINS, counts)
            ],
            "by_kind": [
                {
                    "kind": kind,
                    "total": sum(kind_counts),
                    "within_cache_window": sum(
                        count
                        for (_, upper), count in zip(REPLY_DELAY_BINS, kind_counts)
                        if upper is not None and upper <= CACHE_WINDOW_SECONDS
                    ),
                    "bins": [
                        {"label": label, "count": count}
                        for (label, _), count in zip(REPLY_DELAY_BINS, kind_counts)
                    ],
                }
                for kind, kind_counts in sorted(per_kind.items())
            ],
        }

    async def get_mastery_grid(self) -> dict[str, Any]:
        """Module -> objective -> criterion tree with per-status student counts.

        Counts tally only students who have a recorded state row for that
        objective/criterion (no enrolled-roster join), so they need not sum to
        the class size. Modules are pure collapsible parents and carry no counts."""
        objectives = await self._objectives_by_id()
        if not objectives:
            return {"modules": []}

        # Every cell in this grid is a student count, and until now none of them
        # could be opened. The roster travels with the count so the number is the
        # drill-down, at both levels of the tree.
        users = await self._load_users()
        events_by_id = await self._event_index()

        objective_counts: dict[int, dict[str, int]] = {
            oid: _empty_counts() for oid in objectives
        }
        objective_student_count: dict[int, int] = {oid: 0 for oid in objectives}
        objective_rosters: dict[int, dict[str, list[dict[str, Any]]]] = {
            oid: _empty_status_rosters() for oid in objectives
        }
        for state in await self._all_objective_states():
            counts = objective_counts.get(state["objective_id"])
            if counts is None:
                continue
            objective_student_count[state["objective_id"]] += 1
            status = state["current_status"]
            if status in counts:
                counts[status] += 1
            rosters = objective_rosters[state["objective_id"]]
            entry = _roster_entry(
                users.get(_as_user_key(state["user_id"])),
                user_id=state["user_id"],
                detail=status,
                evidence_link=self._event_link(
                    events_by_id.get(state["latest_evidence_event_id"])
                ),
            )
            rosters["students"].append(entry)
            if status in rosters:
                rosters[status].append(entry)

        criterion_counts: dict[int, dict[str, int]] = defaultdict(_empty_counts)
        criterion_rosters: dict[int, dict[str, list[dict[str, Any]]]] = defaultdict(
            _empty_status_rosters
        )
        if self._evidence_repo is not None:
            for state in await self._evidence_repo.list_all_criterion_states():
                counts = criterion_counts[state.criterion_id]
                if state.current_status in counts:
                    counts[state.current_status] += 1
                rosters = criterion_rosters[state.criterion_id]
                entry = _roster_entry(
                    users.get(_as_user_key(state.user_id)),
                    user_id=state.user_id,
                    detail=state.current_status,
                    evidence_link=self._event_link(
                        events_by_id.get(state.latest_evidence_event_id)
                    ),
                )
                rosters["students"].append(entry)
                if state.current_status in rosters:
                    rosters[state.current_status].append(entry)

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
                        "rosters": criterion_rosters[crit["id"]],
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
                        "rosters": objective_rosters[objective["id"]],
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

    async def get_authoring_insights(
        self, *, module_id: int | None = None
    ) -> dict[str, Any]:
        """Deterministic, evidence-derived authoring/coaching insights (no LLM):

        - ``per_exercise_criteria`` (A1): for each exercise, for each *targeted*
          mastery criterion, the per-status student counts (plus ``not_observed``)
          attributable to that exercise — built from evidence events tagged to the
          exercise, denominated by the students who attempted it.
        - ``criterion_bottlenecks`` (A2): criteria ranked by cohort stall rate
          (share of students with a state stuck at partial/struggling/misconception).
        - ``coverage_gaps`` (A3): approved criteria targeted by no exercise, or
          targeted but never observed for anyone — permanent mastery blockers.
        """
        objectives = await self._objectives_by_id()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
        objective_by_run_slug = {
            (obj["course_run_id"], obj["slug"]): obj for obj in objectives.values()
        }

        criteria = await self._all_criteria_full()
        criteria_by_id = {c["id"]: c for c in criteria}
        criteria_by_objective: dict[int, list[dict[str, Any]]] = defaultdict(list)
        uid_to_crit_by_objective: dict[int, dict[str, dict[str, Any]]] = defaultdict(dict)
        for crit in criteria:
            if crit["objective_id"] not in objectives:
                continue
            criteria_by_objective[crit["objective_id"]].append(crit)
            uid_to_crit_by_objective[crit["objective_id"]][crit["criterion_uid"]] = crit

        targeting = await self._load_exercise_targeting()
        exercise_targets: dict[int, dict[str, Any]] = {}
        targeted_criterion_ids: set[int] = set()
        for ex_id, ex in targeting.items():
            if module_id is not None and ex["module_id"] != module_id:
                continue
            crit_ids: list[int] = []
            for slug in ex["objective_slugs"]:
                objective = objective_by_run_slug.get((ex["course_run_id"], slug))
                if objective is None:
                    continue
                selected_uids = ex["criteria_uids_by_slug"].get(slug) or []
                if selected_uids:
                    chosen = [
                        uid_to_crit_by_objective[objective["id"]][uid]
                        for uid in selected_uids
                        if uid in uid_to_crit_by_objective[objective["id"]]
                    ]
                else:
                    chosen = sorted(
                        criteria_by_objective.get(objective["id"], []),
                        key=lambda c: (c["position"], c["id"]),
                    )
                crit_ids.extend(c["id"] for c in chosen)
            if crit_ids:
                exercise_targets[ex_id] = {**ex, "criterion_ids": crit_ids}
                targeted_criterion_ids.update(crit_ids)

        events = await self._evidence_events()
        attempters: dict[int, set[str]] = defaultdict(set)
        async with self._repo._conn.execute(
            "SELECT exercise_id, user_id FROM sessions"
            " WHERE exercise_id IS NOT NULL AND user_id IS NOT NULL"
        ) as cur:
            for ex_id, uid in await cur.fetchall():
                attempters[ex_id].add(str(uid))
        observed_criterion_ids: set[int] = set()
        # Latest event per (exercise, criterion, user) → its status verdict.
        latest_verdict: dict[tuple[int, int, str], tuple[str, str]] = {}
        for event in events:
            if event.criterion_id is not None:
                observed_criterion_ids.add(event.criterion_id)
            if event.exercise_id is not None:
                attempters[event.exercise_id].add(str(event.user_id))
            if event.exercise_id is None or event.criterion_id is None:
                continue
            key = (event.exercise_id, event.criterion_id, str(event.user_id))
            prev = latest_verdict.get(key)
            if prev is None or event.created_at > prev[0]:
                latest_verdict[key] = (event.created_at, event.status)

        # `insufficient_evidence` is retired from the extractor's vocabulary but is
        # still the catch-all bucket key below, and still appears on legacy rows.
        scored_keys = ("mastered", "partial", "struggling", "misconception", "insufficient_evidence")
        per_exercise_criteria = []
        for ex_id, ex in exercise_targets.items():
            attempter_set = attempters.get(ex_id, set())
            criterion_rows = []
            for cid in ex["criterion_ids"]:
                crit = criteria_by_id.get(cid)
                if crit is None:
                    continue
                counts = {key: 0 for key in scored_keys}
                observed_users = 0
                for uid in attempter_set:
                    verdict = latest_verdict.get((ex_id, cid, uid))
                    if verdict is None:
                        continue
                    observed_users += 1
                    status = verdict[1]
                    counts[status if status in counts else "insufficient_evidence"] += 1
                counts["not_observed"] = max(0, len(attempter_set) - observed_users)
                objective = objectives.get(crit["objective_id"])
                criterion_rows.append(
                    {
                        "criterion_id": cid,
                        "criterion_label": crit["label"],
                        "objective_slug": objective["slug"] if objective else None,
                        "counts": counts,
                    }
                )
            per_exercise_criteria.append(
                {
                    "exercise_id": ex_id,
                    "exercise_title": ex["title"],
                    "exercise_slug": ex["slug"],
                    "attempted_count": len(attempter_set),
                    "criteria": criterion_rows,
                }
            )
        per_exercise_criteria.sort(key=lambda row: (row["exercise_title"] or "", row["exercise_id"]))

        # A2: cohort criterion bottlenecks, from rolled-up criterion states.
        state_tally: dict[int, dict[str, int]] = defaultdict(
            lambda: {"total": 0, "stalled": 0, "mastered": 0}
        )
        # Rewriting a criterion means reading how students failed it, so the
        # stall count carries the students it counted.
        bottleneck_users = await self._load_users()
        bottleneck_events = await self._event_index()
        bottleneck_rosters: dict[int, dict[str, list[dict[str, Any]]]] = defaultdict(
            lambda: {"students": [], "stalled": [], "mastered": []}
        )
        if self._evidence_repo is not None:
            for state in await self._evidence_repo.list_all_criterion_states():
                crit = criteria_by_id.get(state.criterion_id)
                if crit is None or crit["objective_id"] not in objectives:
                    continue
                bucket = state_tally[state.criterion_id]
                bucket["total"] += 1
                entry = _roster_entry(
                    bottleneck_users.get(_as_user_key(state.user_id)),
                    user_id=state.user_id,
                    detail=state.current_status,
                    evidence_link=self._event_link(
                        bottleneck_events.get(state.latest_evidence_event_id)
                    ),
                )
                rosters = bottleneck_rosters[state.criterion_id]
                rosters["students"].append(entry)
                if state.current_status == "mastered":
                    bucket["mastered"] += 1
                    rosters["mastered"].append(entry)
                elif state.current_status in {"partial", "struggling", "misconception"}:
                    bucket["stalled"] += 1
                    rosters["stalled"].append(entry)
        criterion_bottlenecks = []
        for cid, bucket in state_tally.items():
            if bucket["total"] == 0:
                continue
            crit = criteria_by_id[cid]
            objective = objectives.get(crit["objective_id"])
            criterion_bottlenecks.append(
                {
                    "criterion_id": cid,
                    "criterion_label": crit["label"],
                    "objective_slug": objective["slug"] if objective else None,
                    "objective_label": objective["label"] if objective else None,
                    "student_count": bucket["total"],
                    "stalled_count": bucket["stalled"],
                    "mastered_count": bucket["mastered"],
                    "stall_rate": bucket["stalled"] / bucket["total"],
                    "rosters": bottleneck_rosters[cid],
                }
            )
        criterion_bottlenecks.sort(
            key=lambda r: (-r["stall_rate"], -r["stalled_count"], r["criterion_label"])
        )

        # A3: coverage gaps — criteria targeted by no exercise, or never observed.
        coverage_gaps = []
        for crit in criteria:
            if crit["objective_id"] not in objectives:
                continue
            targeted = crit["id"] in targeted_criterion_ids
            observed = crit["id"] in observed_criterion_ids
            if targeted and observed:
                continue
            objective = objectives.get(crit["objective_id"])
            coverage_gaps.append(
                {
                    "criterion_id": crit["id"],
                    "criterion_label": crit["label"],
                    "objective_slug": objective["slug"] if objective else None,
                    "objective_label": objective["label"] if objective else None,
                    "reason": "untargeted" if not targeted else "never_observed",
                }
            )
        coverage_gaps.sort(
            key=lambda r: (r["reason"], r["objective_slug"] or "", r["criterion_label"])
        )

        return {
            "per_exercise_criteria": per_exercise_criteria,
            "criterion_bottlenecks": criterion_bottlenecks,
            "coverage_gaps": coverage_gaps,
        }

    async def _all_criteria_full(self) -> list[dict[str, Any]]:
        async with self._repo._conn.execute(
            "SELECT id, criterion_uid, objective_id, position, label"
            " FROM objective_mastery_criteria ORDER BY objective_id, position, id"
        ) as cur:
            rows = await cur.fetchall()
        return [
            {
                "id": row[0],
                "criterion_uid": row[1],
                "objective_id": row[2],
                "position": row[3],
                "label": row[4],
            }
            for row in rows
        ]

    async def _load_exercise_targeting(self) -> dict[int, dict[str, Any]]:
        async with self._repo._conn.execute(
            "SELECT id, title, slug, course_run_id, module_id, objective_ids_json,"
            " objective_criteria_uids_json FROM exercises ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        result: dict[int, dict[str, Any]] = {}
        for row in rows:
            try:
                slugs = json.loads(row[5] or "[]")
            except json.JSONDecodeError:
                slugs = []
            try:
                uids = json.loads(row[6] or "{}")
            except json.JSONDecodeError:
                uids = {}
            result[row[0]] = {
                "title": row[1],
                "slug": row[2],
                "course_run_id": row[3],
                "module_id": row[4],
                "objective_slugs": [str(s) for s in slugs if str(s).strip()],
                "criteria_uids_by_slug": uids if isinstance(uids, dict) else {},
            }
        return result

    async def _targeted_criterion_ids_for_exercise(self, exercise_id: int) -> list[int]:
        """Mastery-criterion ids an exercise targets (A1/A8 resolution).

        Uses ``objective_ids_json`` (targeted objective slugs) +
        ``objective_criteria_uids_json`` (per-slug criterion-uid selection; an
        empty/absent selection means the whole objective's rubric)."""
        targeting = await self._load_exercise_targeting()
        ex = targeting.get(exercise_id)
        if ex is None:
            return []
        objectives = await self._objectives_by_id()
        objective_by_run_slug = {
            (obj["course_run_id"], obj["slug"]): obj for obj in objectives.values()
        }
        criteria = await self._all_criteria_full()
        criteria_by_objective: dict[int, list[dict[str, Any]]] = defaultdict(list)
        uid_to_crit_by_objective: dict[int, dict[str, dict[str, Any]]] = defaultdict(dict)
        for crit in criteria:
            criteria_by_objective[crit["objective_id"]].append(crit)
            uid_to_crit_by_objective[crit["objective_id"]][crit["criterion_uid"]] = crit
        crit_ids: list[int] = []
        for slug in ex["objective_slugs"]:
            objective = objective_by_run_slug.get((ex["course_run_id"], slug))
            if objective is None:
                continue
            selected_uids = ex["criteria_uids_by_slug"].get(slug) or []
            if selected_uids:
                chosen = [
                    uid_to_crit_by_objective[objective["id"]][uid]
                    for uid in selected_uids
                    if uid in uid_to_crit_by_objective[objective["id"]]
                ]
            else:
                chosen = sorted(
                    criteria_by_objective.get(objective["id"], []),
                    key=lambda c: (c["position"], c["id"]),
                )
            crit_ids.extend(c["id"] for c in chosen)
        return crit_ids

    async def get_exercise_history(self, exercise_id: int) -> dict[str, Any]:
        """All processed sessions for one exercise across students, each tagged
        with an at-a-glance mastery label over the exercise's targeted criteria.

        Symmetric to the by-student exercise history; the manager uses it to
        review every transcript for an exercise, flagged by how the targeted
        criteria scored (redesign A8). No LLM."""
        exercises = await self._load_exercises()
        exercise = exercises.get(exercise_id)
        if exercise is None:
            raise HTTPException(status_code=404, detail="Exercise not found")
        targeted_ids = set(await self._targeted_criterion_ids_for_exercise(exercise_id))
        targeted_count = len(targeted_ids)
        users = await self._load_users()

        # Latest verdict per (conv_id, targeted criterion) for this exercise.
        by_conv: dict[str, dict[int, tuple[str, str]]] = defaultdict(dict)
        if self._evidence_repo is not None and targeted_ids:
            for event in await self._evidence_repo.list_events(exercise_id=exercise_id):
                if event.criterion_id is None or event.criterion_id not in targeted_ids:
                    continue
                bucket = by_conv[event.conv_id]
                prev = bucket.get(event.criterion_id)
                if prev is None or event.created_at > prev[0]:
                    bucket[event.criterion_id] = (event.created_at, event.status)

        # `insufficient_evidence` is retired from the extractor's vocabulary but is
        # still the catch-all bucket key below, and still appears on legacy rows.
        scored_keys = ("mastered", "partial", "struggling", "misconception", "insufficient_evidence")
        async with self._repo._conn.execute(
            """
            SELECT s.conv_id, s.kind, s.conversation_title, s.user_id,
                   s.created_at, MAX(m.ts) AS last_message_at, s.archived
            FROM sessions s
            LEFT JOIN messages m ON m.conv_id = s.conv_id
            WHERE s.exercise_id = ?
              AND (s.is_test_run = 0 OR s.is_test_run IS NULL)
              AND s.last_summarized_message_id > 0
              AND s.kind != 'mentor'
            GROUP BY s.conv_id
            ORDER BY s.created_at DESC
            """,
            (exercise_id,),
        ) as cur:
            rows = await cur.fetchall()

        items = []
        for conv_id, kind, title, user_id, created_at, last_message_at, archived in rows:
            counts = {key: 0 for key in scored_keys}
            verdicts = by_conv.get(conv_id, {})
            for _, status in verdicts.values():
                counts[status if status in counts else "insufficient_evidence"] += 1
            counts["not_observed"] = max(0, targeted_count - len(verdicts))
            if targeted_count == 0:
                rollup = "no_criteria"
            elif not verdicts:
                rollup = "not_observed"
            elif counts["mastered"] == targeted_count:
                rollup = "all_mastered"
            else:
                rollup = "partial"
            user = users.get(user_id)
            items.append(
                {
                    "conv_id": conv_id,
                    "kind": kind,
                    "title": title or exercise.title,
                    "user_id": user.username if user else str(user_id),
                    "username": user.username if user else None,
                    "preferred_name": user.preferred_name if user else None,
                    "exercise_id": exercise_id,
                    "exercise_title": exercise.title,
                    "created_at": created_at,
                    "last_message_at": last_message_at,
                    "archived": bool(archived),
                    "targeted_criteria_count": targeted_count,
                    "mastery_counts": counts,
                    "mastery_rollup": rollup,
                }
            )
        return {
            "exercise_id": exercise_id,
            "exercise_title": exercise.title,
            "targeted_criteria_count": targeted_count,
            "items": items,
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

    async def _probe_runs_payload(self, kind: str, conv_id: str) -> list[dict[str, Any]]:
        """The student's experiments, for a session review.

        Only ``ai_assisted_dev`` records these, and for that kind they are most
        of the session: the student characterises a tool they cannot read by
        running it, so a review with the transcript alone shows almost none of
        the work. Resolved forward, because a repeated run stores NULL rather
        than a copy of the previous script — an unresolved chain would render
        the second probe as an empty script.
        """
        if kind != "ai_assisted_dev" or self._evidence_repo is None:
            return []
        runs = await self._evidence_repo.list_probe_runs(conv_id=conv_id)
        return [
            {
                "seq": run.seq,
                "script": run.script,
                "args": run.args,
                "exit_code": run.exit_code,
                "stdout": run.stdout,
                "stderr": run.stderr,
                "created_at": run.created_at,
            }
            for run in resolve_probe_runs(runs)
        ]

    async def get_evidence(
        self, conv_id: str, *, privileged: bool = False
    ) -> dict[str, Any]:
        """One session's evidence payload.

        ``privileged`` is set by the manager route only. It adds the two things
        an ``ai_assisted_dev`` audit needs and a student must never receive: the
        tool source, and when each decision point stopped being open. Defaulting
        it to False means a new caller leaks nothing by forgetting it.
        """
        return await self._get_raw_evidence(conv_id, privileged=privileged)

    async def _get_raw_evidence(
        self, conv_id: str, *, privileged: bool = False
    ) -> dict[str, Any]:
        session = await self._repo.get_session(conv_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Conversation evidence not found")
        transcript_messages = await self._repo.list_messages(conv_id)
        visible_messages = [
            msg
            for msg in transcript_messages
            if not msg.hidden and msg.role not in ("tool", POPUP_MARKER_ROLE)
        ]
        exercise = (
            await self._exercise_repo.get(session.exercise_id)
            if self._exercise_repo is not None and session.exercise_id is not None
            else None
        )
        user_id = session.user_id
        users = await self._load_users()
        user = users.get(user_id) if user_id is not None else None
        evidence_events = await self._evidence_events(conv_id=conv_id)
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
            # A turn the student never saw any of — a reveal, a Next breadcrumb —
            # reduces to nothing and is dropped rather than sent as a blank row.
            "transcript_messages": [
                message
                for message in (
                    {
                        "role": msg.role,
                        "content": _display_content(session.kind, msg),
                        "ts": msg.ts,
                    }
                    for msg in visible_messages
                )
                if message["content"].strip()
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
            "probe_runs": await self._probe_runs_payload(session.kind, conv_id),
            "predict_run_items": _predict_run_items(
                session.kind,
                visible_messages,
                exercise.prediction_items_json if exercise is not None else None,
            ),
            # Manager-only, and empty for every other kind and every student
            # caller. See get_evidence.
            "tool_versions": (
                tool_versions(visible_messages)
                if privileged and session.kind == "ai_assisted_dev" else []
            ),
            "decision_timeline": (
                decision_timeline(visible_messages)
                if privileged and session.kind == "ai_assisted_dev" else []
            ),
            "highlight_candidates": [],
            "evidence_events": [self._learning_event_payload(event) for event in evidence_events],
            "summary_text": await self._profile_repo.get_full_session_summary(conv_id),
            "links": {
                "transcript": _evidence_link(session.conv_id, user_id, "transcript"),
                "summary": _evidence_link(session.conv_id, user_id, "summary"),
            },
        }

    async def run_evidence_code(self, conv_id: str, snapshot_index: int) -> dict[str, Any]:
        if self._runner is None:
            raise HTTPException(status_code=503, detail="Code runner unavailable")

        session = await self._repo.get_session(conv_id)
        if session is None:
            raise HTTPException(status_code=404, detail="Conversation evidence not found")

        messages = [msg for msg in await self._repo.list_messages(conv_id) if not msg.hidden]
        starter_code, starter_language = await self._broken_code_starter(
            session.kind, session.exercise_id
        )
        code_history = _code_history_from_messages(
            session.kind,
            messages,
            starter_code=starter_code,
            starter_language=starter_language,
        )
        if snapshot_index < 0 or snapshot_index >= len(code_history):
            raise HTTPException(status_code=400, detail="Invalid code snapshot index")

        snapshot = code_history[snapshot_index]
        # Replay in the exercise's own sandbox, or a snapshot that depends on an
        # image's packages fails here for a reason that has nothing to do with
        # the student's code.
        exercise = (
            await self._exercise_repo.get(session.exercise_id)
            if session.exercise_id is not None and self._exercise_repo is not None
            else None
        )
        run_kwargs = await build_run_kwargs(exercise, None, self._image_repo)
        result = await self._runner.run(
            snapshot.content, snapshot.language, snapshot.args, **run_kwargs
        )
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

    async def _load_users(self) -> dict[int, _UserSummary]:
        async with self._repo._conn.execute(
            "SELECT id, username, preferred_name, role FROM users ORDER BY id"
        ) as cur:
            rows = await cur.fetchall()
        users: dict[int, _UserSummary] = {}
        for row in rows:
            users[row[0]] = _UserSummary(
                user_id=row[0], username=row[1], preferred_name=row[2], role=row[3]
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

    async def _build_objective_reports(
        self,
        *,
        exercises: dict[int, _ExerciseSummary],
        users: dict[str, _UserSummary],
        at: datetime | None,
        popup_usage: dict[int, dict[str, int]],
        events: list[LearningEvidenceEvent],
        module_id: int | None = None,
    ) -> dict[str, Any]:
        if self._evidence_repo is None:
            return {
                "status_by_student": [],
                "mastery_distribution": [],
                "misconception_frequency": [],
                "unparented_misconceptions": None,
                "misconception_statements": [],
                "regressions": [],
                "hidden_test_results": [],
                "assignment_gaps": [],
                "students_needing_follow_up": [],
                "_exercises_completed_without_mastery": 0,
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
        # Ranked by objective, not listed per student: one person losing a
        # concept is between them and the mentor, while a cluster on one
        # objective says the exercise teaches something that does not stick —
        # or that the extractor is contradicting itself between session kinds.
        regressions: dict[int, dict[str, Any]] = {}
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
                    "rosters": _empty_status_rosters(),
                },
            )
            bucket["student_count"] += 1
            count_key = f"{state['current_status']}_count"
            if count_key in bucket:
                bucket[count_key] += 1
            roster_entry = _roster_entry(
                user,
                user_id=state["user_id"],
                detail=state["current_status"],
                evidence_link=self._event_link(latest),
            )
            bucket["rosters"]["students"].append(roster_entry)
            if state["current_status"] in bucket["rosters"]:
                bucket["rosters"][state["current_status"]].append(roster_entry)
            if state["trend"] == "regression":
                bucket = regressions.setdefault(
                    state["objective_id"],
                    {
                        **self._objective_identity(objective),
                        "regressed_count": 0,
                        "rosters": {"sessions": []},
                    },
                )
                bucket["regressed_count"] += 1
                # The pair, in order, so the evidence pager steps from the
                # session that earned the objective straight to the one that
                # lost it. Reading either alone cannot tell a real regression
                # from the extractor contradicting itself a day apart.
                earned = self._earning_event(
                    events_by_objective_user[(state["objective_id"], state["user_id"])],
                    lost=latest,
                )
                if earned is not None:
                    bucket["rosters"]["sessions"].append(
                        _roster_entry(
                            user,
                            user_id=state["user_id"],
                            detail=f"Earned it — {(earned.created_at or '')[:10]}",
                            evidence_link=self._event_link(earned),
                        )
                    )
                bucket["rosters"]["sessions"].append(
                    _roster_entry(
                        user,
                        user_id=state["user_id"],
                        detail=f"Lost it — {_regression_span(state)}",
                        evidence_link=self._event_link(latest),
                    )
                )
            if state["current_status"] in {"misconception", "struggling", "partial"} or state["trend"] == "regression":
                follow_up.append(row)

        # A misconception is open until some later event carries its event_uid in
        # resolves_event_uid (the same definition list_open_misconceptions uses);
        # built once over all loaded events so the per-objective tally is a lookup.
        resolved_uids = {
            event.resolves_event_uid for event in events if event.resolves_event_uid
        }
        misconception_frequency = []
        for objective_id, objective_events in events_by_objective.items():
            objective = objectives.get(objective_id)
            if objective is None:
                continue
            matching = [event for event in objective_events if event.status == "misconception"]
            if not matching:
                continue
            users_with_events = {event.user_id for event in matching}
            open_count = sum(1 for event in matching if event.event_uid not in resolved_uids)
            misconception_frequency.append(
                {
                    **self._objective_identity(objective),
                    "event_count": len(matching),
                    "open_count": open_count,
                    "resolved_count": len(matching) - open_count,
                    "student_count": len(users_with_events),
                    "evidence_events": [self._learning_event_payload(event) for event in matching],
                    "rosters": self._misconception_rosters(matching, resolved_uids, users),
                }
            )

        # Misconceptions the extractor could attach to no in-scope objective are
        # stored with a NULL `objective_id` (`_persist_misconceptions`), so the
        # per-objective walk above cannot see them at all. They are still real
        # belief gaps, and were being reported nowhere; rolled up into one
        # unattributed bucket rather than invented onto an objective. Under a
        # module filter they are scoped by their exercise, the only module they
        # can be traced to.
        unparented_events = [
            event
            for event in events
            if event.objective_id is None
            and event.status == "misconception"
            and (
                module_id is None
                or (event.exercise_id is not None and event.exercise_id in exercises)
            )
        ]
        unparented_misconceptions = None
        if unparented_events:
            open_count = sum(
                1 for event in unparented_events if event.event_uid not in resolved_uids
            )
            unparented_misconceptions = {
                "event_count": len(unparented_events),
                "open_count": open_count,
                "resolved_count": len(unparented_events) - open_count,
                "student_count": len({event.user_id for event in unparented_events}),
                "evidence_events": [
                    self._learning_event_payload(event) for event in unparented_events
                ],
                "rosters": self._misconception_rosters(
                    unparented_events, resolved_uids, users
                ),
            }

        misconception_statements = self._misconception_statements(
            events=events,
            objectives=objectives,
            exercises=exercises,
            users=users,
            resolved_uids=resolved_uids,
            module_id=module_id,
        )
        completion_rows = self._objective_exercise_completion_vs_mastery(
            events=events,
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
            users=users,
        )
        assignment_gaps = await self._objective_assignment_gaps(
            objectives=objectives,
            states=states,
            users=users,
            at=at,
        )

        status_by_student.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        misconception_frequency.sort(key=lambda item: (-item["event_count"], item["objective_slug"]))
        follow_up.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        return {
            "status_by_student": status_by_student,
            "mastery_distribution": sorted(distribution.values(), key=lambda item: item["objective_slug"]),
            "misconception_frequency": misconception_frequency,
            "unparented_misconceptions": unparented_misconceptions,
            "misconception_statements": misconception_statements,
            "regressions": sorted(
                regressions.values(),
                key=lambda item: (-item["regressed_count"], item["objective_slug"]),
            ),
            "hidden_test_results": hidden_results,
            "assignment_gaps": assignment_gaps,
            "students_needing_follow_up": follow_up,
            # Counted here because the inputs are already loaded; the rows
            # themselves live on the engagement funnel. Private to `_headline`.
            "_exercises_completed_without_mastery": len(
                [row for row in completion_rows if row["completed_without_mastery_count"]]
            ),
        }

    async def _exercise_completion_vs_mastery(
        self, *, module_id: int | None = None
    ) -> list[dict[str, Any]]:
        """Completion and mastery per exercise, loading what it needs itself.

        It used to be built inside the objective report, which already had every
        input to hand. Its one consumer is now the engagement funnel, in another
        endpoint, so it fetches its own.
        """
        objectives = await self._objectives_by_id()
        exercises = await self._load_exercises()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
            exercises = {
                eid: ex for eid, ex in exercises.items() if ex.module_id == module_id
            }
        return self._objective_exercise_completion_vs_mastery(
            events=await self._evidence_events(),
            exercises=exercises,
            objectives=objectives,
            states=await self._all_objective_states(),
            popup_usage=await self._popup_usage_by_exercise(),
            users=await self._load_users(),
        )

    def _objective_exercise_completion_vs_mastery(
        self,
        *,
        events: list[LearningEvidenceEvent],
        exercises: dict[int, _ExerciseSummary],
        objectives: dict[int, dict[str, Any]],
        states: list[dict[str, Any]],
        popup_usage: dict[int, dict[str, int]],
        users: dict[int, _UserSummary],
    ) -> list[dict[str, Any]]:
        state_by_user_objective = {
            (_as_user_key(state["user_id"]), state["objective_id"]): state
            for state in states
        }
        objective_by_run_slug = {
            (objective["course_run_id"], objective["slug"]): objective
            for objective in objectives.values()
        }
        # Completion is derived from the student pipeline's own verdict: the
        # latest `exercise_outcome` recorded on an evidence event per
        # (user, exercise). status == "completed" counts the student as having
        # completed that exercise. Keeping the latest event also gives us a
        # conv_id to anchor the evidence link.
        latest_outcome: dict[tuple[str, int], tuple[str, str, LearningEvidenceEvent]] = {}
        for event in events:
            if event.exercise_id is None:
                continue
            source = event.source_json if isinstance(event.source_json, dict) else {}
            outcome = source.get("exercise_outcome")
            status = outcome.get("status") if isinstance(outcome, dict) else None
            if not isinstance(status, str) or not status:
                continue
            key = (event.user_id, event.exercise_id)
            prev = latest_outcome.get(key)
            if prev is None or event.created_at > prev[0]:
                latest_outcome[key] = (event.created_at, status, event)

        completed_by_exercise: dict[int, set[str]] = defaultdict(set)
        for (user_id, exercise_id), (_, status, _event) in latest_outcome.items():
            if status != "completed":
                continue
            completed_by_exercise[exercise_id].add(user_id)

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
            rosters: dict[str, list[dict[str, Any]]] = {
                "completed": [],
                "mastered": [],
                "without_mastery": [],
            }
            for user_id in sorted(user_ids):
                mastered_any = any(
                    state_by_user_objective.get(
                        (_as_user_key(user_id), objective["id"]), {}
                    ).get("current_status") == "mastered"
                    for objective in objective_rows
                )
                u = users.get(_as_user_key(user_id))
                entry = _roster_entry(
                    u,
                    user_id=user_id,
                    detail="mastered" if mastered_any else "completed without mastery",
                    evidence_link=self._event_link(latest_outcome[(user_id, exercise_id)][2]),
                )
                rosters["completed"].append(entry)
                if mastered_any:
                    mastered_students.add(user_id)
                    rosters["mastered"].append(entry)
                else:
                    rosters["without_mastery"].append(entry)
            usage = popup_usage.get(exercise_id, {})
            rows.append(
                {
                    "exercise_id": exercise_id,
                    "exercise_slug": exercise.slug,
                    "exercise_title": exercise.title,
                    "objectives": [self._objective_identity(objective) for objective in objective_rows],
                    "completed_count": len(user_ids),
                    "mastered_student_count": len(mastered_students),
                    "completed_without_mastery_count": len(rosters["without_mastery"]),
                    "popup_session_count": usage.get("popup_session_count", 0),
                    "popup_user_count": usage.get("popup_user_count", 0),
                    "rosters": rosters,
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
        users: dict[int, _UserSummary],
    ) -> list[dict[str, Any]]:
        if self._evidence_repo is None:
            return []
        state_by_user_objective = {
            (_as_user_key(state["user_id"]), state["objective_id"]): state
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
                    "rosters": {"runs": [], "passed": [], "passed_without_mastery": []},
                },
            )
            bucket["run_count"] += 1
            entry = _roster_entry(
                users.get(_as_user_key(run.user_id)) if run.user_id else None,
                user_id=run.user_id or "",
                detail=run.status,
                evidence_link=(
                    _evidence_link(run.conv_id, run.user_id, "transcript") if run.user_id else None
                ),
            )
            bucket["rosters"]["runs"].append(entry)
            if run.status == "passed":
                bucket["passed_count"] += 1
                bucket["rosters"]["passed"].append(entry)
                mastered = bool(run.user_id) and any(
                    state_by_user_objective.get(
                        (_as_user_key(run.user_id), objective["id"]), {}
                    ).get("current_status") == "mastered"
                    for objective in objective_rows
                )
                if not mastered:
                    bucket["passed_without_mastery_count"] += 1
                    bucket["rosters"]["passed_without_mastery"].append(entry)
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

    async def get_mentor_authoring_insights(self) -> dict[str, Any]:
        """Which objectives the mentor keeps building practice for, per objective.

        Deliberately a separate computation from ``objective_coverage`` rather
        than a widening of it. That function answers "what does the *course*
        offer?", counts only manager exercises by design, and is read by the
        mentor's own student-facing tools (`learning/mentor_tools`) — changing
        its meaning would change what students are told.

        What it cannot answer is the inverse: which objectives students keep
        asking the mentor for extra practice on. Read beside the course's own
        count for the same objective, that is the actionable pair — high mentor
        demand against low course coverage is a gap the cohort is routing around
        one student at a time, and no existing view shows it.

        ``student_count`` is not redundant with ``mentor_exercise_count``: two
        exercises for one student is one person's difficulty, two exercises for
        two students is a cohort signal.

        A mentor exercise with no ``course_run_id`` is skipped. Its slugs resolve
        to no objective and it scores nothing whatever the student does, so
        counting it would inflate demand with practice that taught nobody.
        """
        objectives = await self._objectives_by_id()

        async with self._repo._conn.execute(
            "SELECT course_run_id, kind, target_user_id, objective_ids_json"
            " FROM exercises"
            " WHERE COALESCE(is_test_draft, 0) = 0"
            "   AND status != 'archived' AND archived_at IS NULL"
            "   AND course_run_id IS NOT NULL"
        ) as cur:
            rows = await cur.fetchall()

        mentor_counts: dict[tuple[int, str], int] = defaultdict(int)
        course_counts: dict[tuple[int, str], int] = defaultdict(int)
        students: dict[tuple[int, str], set[int]] = defaultdict(set)
        kinds: dict[tuple[int, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
        for course_run_id, kind, target_user_id, objective_ids_json in rows:
            try:
                slugs = json.loads(objective_ids_json or "[]")
            except json.JSONDecodeError:
                continue
            for slug in {str(s).strip() for s in slugs if str(s).strip()}:
                key = (course_run_id, slug)
                if target_user_id is None:
                    course_counts[key] += 1
                    continue
                mentor_counts[key] += 1
                students[key].add(int(target_user_id))
                kinds[key][kind] += 1

        result = []
        for objective in objectives.values():
            key = (objective["course_run_id"], objective["slug"])
            result.append(
                {
                    "objective_id": objective["id"],
                    "objective_slug": objective["slug"],
                    "objective_label": objective["label"],
                    "course_run_id": objective["course_run_id"],
                    "module_id": objective["module_id"],
                    "mentor_exercise_count": mentor_counts.get(key, 0),
                    "course_exercise_count": course_counts.get(key, 0),
                    "student_count": len(students.get(key, ())),
                    "by_kind": dict(kinds.get(key, {})),
                }
            )
        # Heaviest mentor demand first: that is what the manager is here to find.
        result.sort(
            key=lambda row: (
                -row["mentor_exercise_count"],
                -row["student_count"],
                row["objective_slug"],
            )
        )
        return {"objectives": result}

    async def _objectives_by_id(self) -> dict[int, dict[str, Any]]:
        async with self._repo._conn.execute(
            "SELECT id, course_run_id, module_id, slug, label, description"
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
            " latest_evidence_event_id, mastered_at, regressed_at, updated_at,"
            " pending_unassisted"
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
                "pending_unassisted": bool(row[9]),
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

    async def _event_index(self) -> dict[int, LearningEvidenceEvent]:
        """`latest_evidence_event_id` -> the event, for building roster links."""
        return {event.id: event for event in await self._evidence_events()}

    @staticmethod
    def _earning_event(
        history: list[LearningEvidenceEvent], *, lost: LearningEvidenceEvent | None
    ) -> LearningEvidenceEvent | None:
        """The last session in which this student had the objective.

        Its own conversation, not the losing one: a regression whose "before"
        and "after" are the same transcript is the extractor changing its mind
        inside one session, which is worth seeing but is not the pair.
        """
        cutoff = lost.created_at if lost else None
        candidates = [
            event
            for event in history
            if event.status == "mastered"
            and event.conv_id
            and (cutoff is None or (event.created_at or "") <= cutoff)
            and (lost is None or event.id != lost.id)
        ]
        return max(candidates, key=lambda event: event.created_at or "", default=None)

    def _misconception_statements(
        self,
        *,
        events: list[LearningEvidenceEvent],
        objectives: dict[int, dict[str, Any]],
        exercises: dict[int, _ExerciseSummary],
        users: dict[int, _UserSummary],
        resolved_uids: set[str],
        module_id: int | None,
    ) -> list[dict[str, Any]]:
        """What students actually believe, one row per belief.

        Everything else about misconceptions on this page is a tally, and a
        tally of nine cannot change a lecture. The extractor writes a sentence
        for each one; this is where those sentences are, grouped so that the
        same belief held by four students reads as one row with four students
        rather than four rows.

        A belief the cohort got wrong and then fixed stays, with `open_count` at
        zero: "what they used to think" is a different fact from "what they
        still think", and both are worth a look before next year's lecture.
        """
        grouped: dict[tuple[int | None, str], dict[str, Any]] = {}
        for event in events:
            if event.status != "misconception" or not (event.interpretation or "").strip():
                continue
            if event.objective_id is not None:
                objective = objectives.get(event.objective_id)
                if objective is None:
                    continue
                identity = self._objective_identity(objective)
            else:
                # Unattached misconceptions are scoped by their exercise, the
                # only module they can be traced to.
                if module_id is not None and (
                    event.exercise_id is None or event.exercise_id not in exercises
                ):
                    continue
                identity = {
                    "objective_id": None,
                    "objective_slug": None,
                    "objective_label": None,
                    "module_id": None,
                }
            key = (event.objective_id, _belief_key(event.interpretation))
            row = grouped.setdefault(
                key,
                {
                    **identity,
                    # The first phrasing seen stands for the group; later ones
                    # differ only in case, spacing or a full stop.
                    "interpretation": event.interpretation.strip(),
                    "occurrence_count": 0,
                    "open_count": 0,
                    "student_count": 0,
                    "first_seen": event.created_at,
                    "last_seen": event.created_at,
                    "rosters": {"students": []},
                    "_seen_users": set(),
                },
            )
            row["occurrence_count"] += 1
            if event.event_uid not in resolved_uids:
                row["open_count"] += 1
            row["first_seen"] = min(row["first_seen"], event.created_at)
            row["last_seen"] = max(row["last_seen"], event.created_at)
            if event.user_id not in row["_seen_users"]:
                row["_seen_users"].add(event.user_id)
                row["student_count"] += 1
                row["rosters"]["students"].append(
                    _roster_entry(
                        users.get(_as_user_key(event.user_id)),
                        user_id=event.user_id,
                        detail=event.evidence_excerpt or event.interpretation,
                        evidence_link=self._event_link(event),
                    )
                )
        rows = []
        for row in grouped.values():
            row.pop("_seen_users")
            rows.append(row)
        # Most widely held first: one student is a slip, four is the lecture.
        rows.sort(key=lambda item: (-item["student_count"], -item["open_count"], item["interpretation"]))
        return rows

    def _misconception_rosters(
        self,
        events: list[LearningEvidenceEvent],
        resolved_uids: set[str],
        users: dict[int, _UserSummary],
    ) -> dict[str, list[dict[str, Any]]]:
        """The students behind a misconception row's four counts.

        ``events`` is one entry per event, so a student who holds the same wrong
        belief twice appears twice — that is what the Events column counts.
        ``students`` is one entry per person, from their most recent event, which
        is what the Students column counts. Reading the interpretation as the
        detail line is the closest the reporting surface currently comes to
        showing what a student actually believes.
        """
        rosters: dict[str, list[dict[str, Any]]] = {
            "events": [],
            "open": [],
            "resolved": [],
            "students": [],
        }
        latest_by_user: dict[str, dict[str, Any]] = {}
        for event in events:
            user = users.get(_as_user_key(event.user_id))
            entry = _roster_entry(
                user,
                user_id=event.user_id,
                detail=event.interpretation or event.evidence_excerpt,
                evidence_link=self._event_link(event),
            )
            rosters["events"].append(entry)
            key = "open" if event.event_uid not in resolved_uids else "resolved"
            rosters[key].append(entry)
            latest_by_user[event.user_id] = entry
        rosters["students"] = list(latest_by_user.values())
        return rosters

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
