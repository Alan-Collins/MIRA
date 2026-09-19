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
from ..transcript_view import human_turn_sql, student_visible_text
from ..storage.evidence_repository import (
    EvidenceRepository,
    LearningEvidenceEvent,
    resolve_probe_runs,
)
from ..course.visibility import is_window_visible
from ..learning.state_service import ASSISTED_CONTEXTS as _ASSISTED_CONTEXTS
from ..storage.exercise_repository import ExerciseRepository
from ..storage.user_exercise_state_repository import UserExerciseStateRepository
from ..exercise.completion_service import (
    ExerciseCompletionResolver,
    completion_uids_from_exercise,
)
from ..exercise.state_aggregation import aggregate_state, completion_summary
from . import report_rules
from ..storage.profile_repository import ProfileRepository
from ..storage.sqlite import SqliteRepository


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

        funnel = (await self.get_engagement(module_id=module_id, at=at))["funnel"]
        objectives = await self._build_objective_reports(
            exercises=exercises,
            users=users,
            at=at,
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
            "headline": self._headline(
                objectives,
                funnel=funnel,
                attention=(
                    await self.get_needs_attention(module_id=module_id, at=at, funnel=funnel)
                )["students"],
            ),
            "objectives": objectives,
        }

    # An exercise is flagged as not drawing out its criteria only once enough
    # students have been assessed that one of them cannot decide it.
    _NONE_DEMONSTRATED_MIN_ASSESSED = 3

    def _headline(
        self,
        objectives: dict[str, Any],
        *,
        funnel: list[dict[str, Any]],
        attention: list[dict[str, Any]],
    ) -> dict[str, int]:
        """The figures Overview leads with — what is wrong right now.

        Overview used to be the mastery distribution rendered a second time.
        These are instead the handful of numbers that send a manager somewhere:
        each one is a count the section below it explains, and every one of them
        is derived from what that section already computed, so the page cannot
        disagree with itself.
        """
        students = [row for row in attention if row["flagged"]]
        misconceptions = sum(row["open_count"] for row in objectives["misconception_frequency"])
        unparented = objectives.get("unparented_misconceptions")
        return {
            "students_needing_attention": len(students),
            # Opened sessions, yet nothing assessed: disengagement or a pipeline
            # failure. Students who never used MIRA are not counted.
            "never_assessed_students": sum(1 for row in attention if row["never_assessed"]),
            "open_misconceptions": misconceptions + (unparented["open_count"] if unparented else 0),
            "objectives_with_regressions": len(objectives["regressions"]),
            # Most assessed students showed none of the criteria it targets:
            # the exercise itself is not drawing them out.
            "exercises_mostly_none_demonstrated": sum(
                1
                for row in funnel
                if row["demonstration_applicable"]
                and row["assessed_count"] >= self._NONE_DEMONSTRATED_MIN_ASSESSED
                and row["demonstrated_none_count"] * 2 > row["assessed_count"]
            ),
            "hidden_tests_passed_without_demonstration": sum(
                row["passed_without_demonstration_count"] for row in funnel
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

        # Per objective, per student: did they ever show mastery, and was every
        # showing of it scaffolded? Counted in students, not events — the
        # extractor writes more items for some sessions than others, and an
        # event share moved with that rather than with the material.
        shown: dict[int, dict[Any, dict[str, Any]]] = defaultdict(dict)
        for event in events:
            if event.objective_id is None or event.status != "mastered":
                continue
            if event.objective_id not in objectives:
                continue
            context = _assistance_context(event)
            if context in _ASSISTED_CONTEXTS:
                bucket = _student_bucket(event.user_id)
                bucket["assisted_event_count"] += 1
                if context == "mentor_popup":
                    bucket["popup_count"] += 1
                else:
                    bucket["standalone_count"] += 1
            user_key = _as_user_key(event.user_id)
            record = shown[event.objective_id].setdefault(
                user_key, {"unassisted": False, "contexts": set(), "latest": event}
            )
            if context in _ASSISTED_CONTEXTS:
                record["contexts"].add(context)
            else:
                record["unassisted"] = True
            if (event.created_at or "", event.id) > (record["latest"].created_at or "", record["latest"].id):
                record["latest"] = event

        by_objective: dict[int, dict[str, Any]] = {}
        for objective_id, students_shown in shown.items():
            rosters: dict[str, list[dict[str, Any]]] = {
                "mastery_students": [], "assisted_students": [], "capped_students": [],
            }
            popup = standalone = 0
            for user_key, record in sorted(students_shown.items(), key=lambda item: str(item[0])):
                assisted_only = not record["unassisted"]
                entry = _roster_entry(
                    users.get(user_key),
                    user_id=user_key,
                    detail=", ".join(sorted(record["contexts"])) if assisted_only else "unassisted",
                    evidence_link=self._event_link(record["latest"]),
                )
                rosters["mastery_students"].append(entry)
                if assisted_only:
                    rosters["assisted_students"].append(entry)
                    popup += "mentor_popup" in record["contexts"]
                    standalone += "mentor_standalone" in record["contexts"]
            total = len(rosters["mastery_students"])
            rosters["capped_students"] = capped_rosters_by_objective.get(objective_id, [])
            by_objective[objective_id] = {
                **self._objective_identity(objectives[objective_id]),
                "mastery_student_count": total,
                "assisted_student_count": len(rosters["assisted_students"]),
                "popup_count": popup,
                "standalone_count": standalone,
                "assisted_share": len(rosters["assisted_students"]) / total if total else 0.0,
                "capped_student_count": len(capped_students_by_objective.get(objective_id, ())),
                "rosters": rosters,
            }

        capped.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        by_objective_rows = sorted(
            by_objective.values(),
            key=lambda item: (-item["assisted_share"], item["objective_slug"]),
        )
        by_student_rows = sorted(per_student.values(), key=lambda item: item["user_id"])
        return {
            "capped": capped,
            "by_objective": by_objective_rows,
            "by_student": by_student_rows,
        }

    # Silence after starting that flags a student for a check-in.
    INACTIVE_AFTER = timedelta(days=7)

    async def get_needs_attention(
        self,
        *,
        module_id: int | None = None,
        at: datetime | None = None,
        funnel: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """One row per student who uses MIRA, in a fixed priority order.

        A student is **flagged** for a struggling objective (criterion progress
        rolled up to `struggling`), an open misconception, a regression
        (``report_rules.find_regressions``), or for going quiet for
        ``INACTIVE_AFTER`` after starting. Partial progress alone never flags
        anyone: mid-course that is nearly everyone, and it buried the students
        actually in trouble.

        Students with no session anywhere are left out — not every student in a
        class uses MIRA, so their empty rows describe the class rather than a
        problem. A student who opened sessions but has no evidence is kept and
        marked ``never_assessed``: that is disengagement, or a pipeline failure.
        """
        now = at or datetime.now(timezone.utc)
        users = await self._load_users()
        mira_users = await self._mira_user_keys()
        students = {
            uid: user for uid, user in users.items()
            if user.role != "manager" and uid in mira_users
        }
        objectives = await self._objectives_by_id()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
        states = await self._all_objective_states()
        events = await self._evidence_events()
        events_by_id = {event.id: event for event in events}
        progress_index = await self._progress_index(objectives, states)
        criteria_in_scope = [
            crit for crit in await self._all_criteria_full() if crit["objective_id"] in objectives
        ]
        in_scope_events = [event for event in events if event.objective_id in objectives]
        resolved = report_rules.resolved_uids(events)
        regressions = report_rules.find_regressions(in_scope_events)
        regressed_pairs = {(_as_user_key(uid), oid) for uid, oid in regressions}

        async with self._repo._conn.execute(
            "SELECT s.user_id, MAX(COALESCE(m.ts, s.created_at))"
            " FROM sessions s LEFT JOIN messages m ON m.conv_id = s.conv_id"
            " WHERE s.user_id IS NOT NULL AND COALESCE(s.is_test_run, 0) = 0"
            " GROUP BY s.user_id"
        ) as cur:
            last_active = {_as_user_key(row[0]): row[1] for row in await cur.fetchall()}

        rows: dict[int, dict[str, Any]] = {
            uid: {
                "user_id": user.username,
                "username": user.username,
                "preferred_name": user.preferred_name,
                "struggling_count": 0,
                "open_misconception_count": 0,
                "regression_count": 0,
                "capped_count": 0,
                "not_finished_count": 0,
                "popup_count": 0,
                "standalone_count": 0,
                "last_active": last_active.get(uid),
                "inactive": False,
                "progress": {"mastered": 0, "total": len(criteria_in_scope)},
                "never_assessed": True,
                "flagged": False,
                "objectives": [],
                "_seen_beliefs": set(),
            }
            for uid, user in students.items()
        }

        crit_ids_in_scope = {crit["id"] for crit in criteria_in_scope}
        if self._evidence_repo is not None:
            for crit_state in await self._evidence_repo.list_all_criterion_states():
                row = rows.get(_as_user_key(crit_state.user_id))
                if (
                    row is not None
                    and crit_state.criterion_id in crit_ids_in_scope
                    and crit_state.current_status == "mastered"
                ):
                    row["progress"]["mastered"] += 1

        open_by_pair: dict[tuple[Any, int], int] = defaultdict(int)
        for event in events:
            key = _as_user_key(event.user_id)
            row = rows.get(key)
            if row is None:
                continue
            row["never_assessed"] = False
            # An unattached misconception has no objective to scope by, so it
            # counts only when the whole course is in view.
            in_scope = (
                event.objective_id in objectives
                if event.objective_id is not None
                else module_id is None
            )
            if in_scope and event.status == "misconception" and event.event_uid not in resolved:
                # Distinct beliefs: an extractor re-wording one belief across
                # passes is not a second problem.
                belief = (event.objective_id, _belief_key(event.interpretation or ""))
                if belief not in row["_seen_beliefs"]:
                    row["_seen_beliefs"].add(belief)
                    row["open_misconception_count"] += 1
                if event.objective_id is not None:
                    open_by_pair[(key, event.objective_id)] += 1
            context = _assistance_context(event)
            if context == "mentor_popup":
                row["popup_count"] += 1
            elif context == "mentor_standalone":
                row["standalone_count"] += 1

        for state in states:
            objective = objectives.get(state["objective_id"])
            key = _as_user_key(state["user_id"])
            row = rows.get(key)
            if objective is None or row is None:
                continue
            pair = (key, state["objective_id"])
            progress = progress_index.get(pair) or report_rules.criterion_progress([], {})
            regressed = pair in regressed_pairs
            if state["pending_unassisted"]:
                row["capped_count"] += 1
            if regressed:
                row["regression_count"] += 1
            if progress["status"] == "struggling":
                row["struggling_count"] += 1
            if progress["status"] == "struggling" or open_by_pair.get(pair) or regressed:
                latest = events_by_id.get(state["latest_evidence_event_id"])
                row["objectives"].append(
                    {
                        **self._objective_identity(objective),
                        "progress": progress,
                        "open_misconception_count": open_by_pair.get(pair, 0),
                        "trend": report_rules.display_trend(
                            state["trend"], regressed=regressed, progress_status=progress["status"]
                        ),
                        "pending_unassisted": state["pending_unassisted"],
                        "evidence_link": self._event_link(latest),
                    }
                )

        if funnel is None:
            funnel = (await self.get_engagement(module_id=module_id, at=now))["funnel"]
        by_username = {row["username"]: row for row in rows.values() if row["username"]}
        for exercise in funnel:
            for entry in exercise["rosters"]["not_finished"]:
                row = by_username.get(entry["username"])
                if row is not None:
                    row["not_finished_count"] += 1

        for row in rows.values():
            row.pop("_seen_beliefs")
            row["objectives"].sort(key=lambda item: item["objective_slug"])
            seen = _parse_ts(row["last_active"])
            if seen is not None and seen.tzinfo is None:
                seen = seen.replace(tzinfo=timezone.utc)
            row["inactive"] = seen is not None and now - seen > self.INACTIVE_AFTER
            row["flagged"] = bool(
                row["struggling_count"]
                or row["open_misconception_count"]
                or row["regression_count"]
                or row["inactive"]
            )

        # The agreed priority: struggling → open misconceptions → regressed →
        # inactive → not finished.
        ordered = sorted(
            rows.values(),
            key=lambda row: (
                -row["struggling_count"],
                -row["open_misconception_count"],
                -row["regression_count"],
                not row["inactive"],
                -row["not_finished_count"],
                row["username"] or "",
            ),
        )
        return {"students": ordered}

    async def get_engagement(
        self, *, module_id: int | None = None, at: datetime | None = None
    ) -> dict[str, Any]:
        """One exercise, end to end: reach, progress, and what it drew out.

        The funnel's denominator is **visibility-aware**: eligible counts the
        students who can see the exercise at ``at``, resolved through the same
        ``is_window_visible`` gate the student routes use. The payload stamps the
        moment it was judged at, because the figure moves as windows open.

        The learning columns read **this exercise's own evidence** over the
        criteria it targets (``report_rules``). They used to read the student's
        course-wide objective status, which an open misconception anywhere
        overrides and which needs every criterion of an objective — so a student
        who demonstrated the idea and surfaced a misconception in one session was
        reported as having shown nothing.

        The two "done" columns come from the functions the student's own exercise
        card uses (``aggregate_state`` / ``completion_summary``), so the manager
        and the student cannot be told different things about the same attempt.
        """
        now = at or datetime.now(timezone.utc)
        users = await self._load_users()
        students = {uid: u for uid, u in users.items() if u.role != "manager"}
        exercise_repo = self._exercise_repo or ExerciseRepository(self._repo._conn)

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

        # Turns are the student's own messages: counting the persona's replies
        # roughly doubled the figure. The rule is shared with the manager stats
        # page rather than restated — this query used to exclude anything
        # starting `[TERMINAL OUTPUT]`, which is the rider `compose_chat_content`
        # puts in *front* of the student's typed text, so every question asked
        # with run output attached counted as no turn at all.
        async with self._repo._conn.execute(
            "SELECT s.conv_id, s.exercise_id, s.user_id, s.topic_uid,"
            "  s.last_summarized_message_id,"
            "  (SELECT COUNT(*) FROM messages m"
            f"     WHERE m.conv_id = s.conv_id AND {human_turn_sql('m')}) AS turns,"
            "  (SELECT MIN(m.ts) FROM messages m WHERE m.conv_id = s.conv_id) AS first_ts,"
            "  (SELECT MAX(m.ts) FROM messages m WHERE m.conv_id = s.conv_id) AS last_ts"
            " FROM sessions s"
            " WHERE s.exercise_id IS NOT NULL AND s.user_id IS NOT NULL"
            "   AND COALESCE(s.is_test_run, 0) = 0"
            " ORDER BY s.exercise_id, s.user_id, s.created_at"
        ) as cur:
            session_rows = await cur.fetchall()

        # "Students who use MIRA": anyone with a session of any kind. The whole
        # class is not a useful denominator where not every student uses MIRA.
        mira_users = (await self._mira_user_keys()) & set(students)

        async with self._repo._conn.execute(
            "SELECT DISTINCT s_parent.exercise_id, s_parent.user_id"
            " FROM sessions AS s_parent"
            " JOIN sessions AS s_popup"
            "   ON s_popup.parent_conv_id = s_parent.conv_id AND s_popup.kind = 'mentor'"
            " WHERE s_parent.exercise_id IS NOT NULL AND s_parent.user_id IS NOT NULL"
        ) as cur:
            popup_users: dict[int, set[int]] = defaultdict(set)
            for exercise_id, user_id in await cur.fetchall():
                popup_users[exercise_id].add(_as_user_key(user_id))
        popup_usage = await self._popup_usage_by_exercise()

        sessions_by_exercise: dict[int, dict[int, list[Any]]] = defaultdict(lambda: defaultdict(list))
        for row in session_rows:
            key = _as_user_key(row[2])
            if key in students:
                sessions_by_exercise[row[1]][key].append(row)

        state_repo = UserExerciseStateRepository(self._repo._conn)
        events = await self._evidence_events()
        resolved = report_rules.resolved_uids(events)
        events_by_exercise: dict[int, dict[int, list[LearningEvidenceEvent]]] = defaultdict(
            lambda: defaultdict(list)
        )
        for event in events:
            key = _as_user_key(event.user_id)
            if event.exercise_id is not None and key in students:
                events_by_exercise[event.exercise_id][key].append(event)

        passed_by_exercise: dict[int, set[int]] = defaultdict(set)
        if self._evidence_repo is not None:
            for run in await self._evidence_repo.list_hidden_test_runs():
                key = _as_user_key(run.user_id)
                if run.status == "passed" and key in students:
                    passed_by_exercise[run.exercise_id].add(key)

        criteria_by_id = {crit["id"]: crit for crit in await self._all_criteria_full()}
        resolver = (
            ExerciseCompletionResolver(course_repo=self._course_repo, events_by_exercise={})
            if self._course_repo is not None
            else None
        )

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

            exercise = await exercise_repo.get(exercise_id)
            attempts_by_user = sessions_by_exercise.get(exercise_id, {})
            evidence_by_user = events_by_exercise.get(exercise_id, {})
            started = set(attempts_by_user)

            if resolver is not None and exercise is not None:
                selected_ids = await resolver.ids_for_uids(completion_uids_from_exercise(exercise))
                targeted = await resolver.targeted_ids(exercise)
            else:
                selected_ids, targeted = set(), set()
            targeted_order = sorted(
                (cid for cid in targeted if cid in criteria_by_id),
                key=lambda cid: (criteria_by_id[cid]["position"], cid),
            )
            completion_applicable = exercise is not None and completion_summary(
                exercise, [], selected_criterion_ids=selected_ids, targeted_criterion_ids=targeted
            ).state != "not_applicable"

            state_rows: dict[int, list[Any]] = defaultdict(list)
            for state in await state_repo.list_states_for_exercise_all_users(exercise_id):
                state_rows[_as_user_key(state.user_id)].append(state)

            def _latest_link(user_id: int) -> str | None:
                attempts = attempts_by_user.get(user_id)
                if attempts:
                    return _evidence_link(attempts[-1][0], str(user_id), "transcript")
                held = evidence_by_user.get(user_id)
                if held:
                    return self._event_link(max(held, key=lambda event: (event.created_at or "", event.id)))
                return None

            def _entry(user_id: int, detail: str | None, link: str | None = None) -> dict[str, Any]:
                return _roster_entry(
                    users.get(user_id),
                    user_id=user_id,
                    detail=detail,
                    evidence_link=link if link is not None else _latest_link(user_id),
                )

            rosters: dict[str, list[dict[str, Any]]] = {
                key: []
                for key in (
                    "not_started", "completed", "marked_done", "restarted", "not_finished",
                    "demonstrated_all", "demonstrated_some", "demonstrated_none",
                    "misconception", "mentor_help", "passed_without_demonstration",
                )
            }
            in_progress_count = 0
            completed: set[int] = set()
            marked_done: set[int] = set()
            for user_id in sorted(eligible | started | set(state_rows) | set(evidence_by_user)):
                if exercise is None:
                    break
                aggregate = aggregate_state(exercise, state_rows.get(user_id, []))
                if aggregate == "finished":
                    marked_done.add(user_id)
                    rosters["marked_done"].append(_entry(user_id, "marked done"))
                elif aggregate == "in_progress":
                    in_progress_count += 1
                if completion_applicable and completion_summary(
                    exercise,
                    evidence_by_user.get(user_id, []),
                    selected_criterion_ids=selected_ids,
                    targeted_criterion_ids=targeted,
                ).state == "met":
                    completed.add(user_id)
                    rosters["completed"].append(_entry(user_id, "assessed complete"))

            for user_id in sorted((eligible & mira_users) - started):
                rosters["not_started"].append(_entry(user_id, None))

            for user_id, attempts in sorted(attempts_by_user.items()):
                # Office hours opens one session per topic, so only a repeat
                # within the same topic is a restart.
                per_topic: dict[str, int] = defaultdict(int)
                for row in attempts:
                    per_topic[row[3] or ""] += 1
                most = max(per_topic.values())
                if most > 1:
                    rosters["restarted"].append(_entry(user_id, f"{most} attempts"))
                if user_id not in marked_done and user_id not in completed:
                    turns = sum(row[5] or 0 for row in attempts)
                    last = max((row[7] or "" for row in attempts), default="")[:10]
                    rosters["not_finished"].append(
                        _entry(
                            user_id,
                            f"{turns} turn{'' if turns == 1 else 's'}"
                            + (f", last active {last}" if last else ""),
                        )
                    )

            # Summarised, or carrying evidence on this exercise: either means the
            # pipeline has had its say, so "nothing demonstrated" is a finding
            # rather than a summary still to come.
            assessed = set(evidence_by_user) | {
                user_id
                for user_id, attempts in attempts_by_user.items()
                if any((row[4] or 0) > 0 for row in attempts)
            }
            demonstration_applicable = bool(targeted_order)
            demonstrated: dict[int, str] = {}
            best_by_user: dict[int, dict[int, str]] = {}
            for user_id in sorted(assessed):
                best = report_rules.best_criterion_statuses(evidence_by_user.get(user_id, []), targeted)
                best_by_user[user_id] = best
                verdict = report_rules.demonstration(best, targeted)
                if verdict is None:
                    continue
                demonstrated[user_id] = verdict
                mastered = sum(1 for cid in targeted if best.get(cid) == "mastered")
                rosters[f"demonstrated_{verdict}"].append(
                    _entry(user_id, f"{mastered} of {len(targeted)} criteria mastered")
                )

            misconception_events: dict[int, list[LearningEvidenceEvent]] = defaultdict(list)
            for user_id in sorted(evidence_by_user):
                for event in evidence_by_user[user_id]:
                    if event.status == "misconception":
                        misconception_events[user_id].append(event)
            for user_id, held in sorted(misconception_events.items()):
                latest = max(held, key=lambda event: (event.created_at or "", event.id))
                state = "still open" if latest.event_uid not in resolved else "since resolved"
                rosters["misconception"].append(
                    _entry(user_id, f"{latest.interpretation} ({state})", self._event_link(latest))
                )

            for user_id in sorted(popup_users.get(exercise_id, set()) & set(students)):
                rosters["mentor_help"].append(_entry(user_id, "opened the mentor mid-exercise"))

            passed = passed_by_exercise.get(exercise_id, set())
            for user_id in sorted(passed):
                if demonstrated.get(user_id) == "none":
                    rosters["passed_without_demonstration"].append(
                        _entry(user_id, "hidden tests passed, no targeted criterion shown")
                    )

            criteria = []
            for cid in targeted_order:
                crit_rosters: dict[str, list[dict[str, Any]]] = {
                    key: [] for key in ("mastered", "partial", "struggling", "not_observed", "misconception")
                }
                for user_id in sorted(assessed):
                    best_status = best_by_user.get(user_id, {}).get(cid, "not_observed")
                    crit_rosters[best_status].append(_entry(user_id, best_status))
                for user_id, held in sorted(misconception_events.items()):
                    for event in held:
                        if event.criterion_id == cid:
                            crit_rosters["misconception"].append(
                                _entry(user_id, event.interpretation, self._event_link(event))
                            )
                            break
                criteria.append(
                    {
                        "criterion_id": cid,
                        "criterion_label": criteria_by_id[cid]["label"],
                        "counts": {key: len(value) for key, value in crit_rosters.items()},
                        "rosters": crit_rosters,
                    }
                )

            all_attempts = [row for attempts in attempts_by_user.values() for row in attempts]
            usage = popup_usage.get(exercise_id, {})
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
                    "not_started_count": len(rosters["not_started"]),
                    "in_progress_count": in_progress_count,
                    # The student's own flag. Named apart from `completed_count`
                    # — the assessed verdict — because a gap between the two is a
                    # real thing to notice.
                    "marked_done_count": len(marked_done),
                    "completion_applicable": completion_applicable,
                    "completed_count": len(completed),
                    "restarted_count": len(rosters["restarted"]),
                    "not_finished_count": len(rosters["not_finished"]),
                    "assessed_count": len(assessed),
                    "demonstration_applicable": demonstration_applicable,
                    "demonstrated_all_count": len(rosters["demonstrated_all"]),
                    "demonstrated_some_count": len(rosters["demonstrated_some"]),
                    "demonstrated_none_count": len(rosters["demonstrated_none"]),
                    "misconception_count": len(rosters["misconception"]),
                    "mentor_help_count": len(rosters["mentor_help"]),
                    "tests_passed_count": len(passed),
                    "passed_without_demonstration_count": len(rosters["passed_without_demonstration"]),
                    "session_count": len(all_attempts),
                    "median_minutes": _median([_minutes_between(row[6], row[7]) for row in all_attempts]),
                    "median_turns": _median([row[5] for row in all_attempts]),
                    "popup_session_count": usage.get("popup_session_count", 0),
                    "popup_user_count": usage.get("popup_user_count", 0),
                    "criteria": criteria,
                    "rosters": rosters,
                }
            )

        return {"at": now.isoformat(), "funnel": funnel}

    async def get_mastery_trend(
        self,
        *,
        since: str | None = None,
        until: str | None = None,
        module_id: int | None = None,
    ) -> dict[str, Any]:
        """Whether the class is moving, day by day.

        ``mastered_total`` counts distinct (student, **criterion**) pairs first
        mastered *unassisted* by that date. It used to count (student, objective)
        pairs off any mastered event — one criterion of five, or mastery shown
        with a mentor's help, counted the whole objective — so the line ran ahead
        of every table beside it. Cumulative and therefore monotonic: a later
        regression is a fact about the current state, not about what has been
        learned.

        ``possible_pairs`` is students who use MIRA × criteria in scope.
        """
        objectives = await self._objectives_by_id()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
        criteria = [c for c in await self._all_criteria_full() if c["objective_id"] in objectives]
        criterion_ids = {c["id"] for c in criteria}
        users = await self._load_users()
        students = {uid for uid, user in users.items() if user.role != "manager"}
        mira_users = (await self._mira_user_keys()) & students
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
            if (
                event.status == "mastered"
                and event.criterion_id in criterion_ids
                and not report_rules.is_assisted(event)
            ):
                key = (str(event.user_id), event.criterion_id)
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
            "possible_pairs": len(mira_users) * len(criterion_ids),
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

        Status columns are criterion progress (mastered / partial / struggling /
        not observed), which sum to ``student_count`` — the students with
        evidence on that row, shown as the row's denominator rather than the
        class size, since not every student uses MIRA. An open misconception is
        its own overlapping column at both levels: the stored objective status
        let it replace the progress, and criterion rows could never show one."""
        objectives = await self._objectives_by_id()
        if not objectives:
            return {"modules": []}

        users = await self._load_users()
        events = await self._evidence_events()
        events_by_id = {event.id: event for event in events}
        states = await self._all_objective_states()
        progress_index = await self._progress_index(objectives, states)
        latest_event_by_pair = {
            (_as_user_key(state["user_id"]), state["objective_id"]): state["latest_evidence_event_id"]
            for state in states
        }
        progress_keys = ("mastered", "partial", "struggling", "not_observed")

        def _empty() -> dict[str, Any]:
            return {
                "student_count": 0,
                "counts": {key: 0 for key in (*progress_keys, "misconception")},
                "rosters": {key: [] for key in ("students", *progress_keys, "misconception")},
            }

        def _add(cell: dict[str, Any], user_key: Any, status: str, detail: str, link: str | None) -> None:
            entry = _roster_entry(users.get(user_key), user_id=user_key, detail=detail, evidence_link=link)
            cell["student_count"] += 1
            cell["counts"][status] += 1
            cell["rosters"]["students"].append(entry)
            cell["rosters"][status].append(entry)

        objective_cells = {oid: _empty() for oid in objectives}
        for (user_key, objective_id), progress in sorted(
            progress_index.items(), key=lambda item: (item[0][1], str(item[0][0]))
        ):
            link = self._event_link(events_by_id.get(latest_event_by_pair.get((user_key, objective_id))))
            _add(
                objective_cells[objective_id], user_key, progress["status"],
                f"{progress['mastered']} of {progress['total']} criteria mastered", link,
            )

        criterion_cells: dict[int, dict[str, Any]] = defaultdict(_empty)
        if self._evidence_repo is not None:
            for state in await self._evidence_repo.list_all_criterion_states():
                if state.objective_id not in objectives:
                    continue
                status = report_rules.criterion_progress(
                    [state.criterion_id], {state.criterion_id: state.current_status}
                )["status"]
                _add(
                    criterion_cells[state.criterion_id], _as_user_key(state.user_id), status, status,
                    self._event_link(events_by_id.get(state.latest_evidence_event_id)),
                )

        resolved = report_rules.resolved_uids(events)
        seen_objective: set[tuple[Any, int]] = set()
        seen_criterion: set[tuple[Any, int]] = set()
        for event in report_rules.open_misconceptions(events, resolved):
            if event.objective_id not in objectives:
                continue
            user_key = _as_user_key(event.user_id)
            entry = _roster_entry(
                users.get(user_key), user_id=user_key, detail=event.interpretation,
                evidence_link=self._event_link(event),
            )
            if (user_key, event.objective_id) not in seen_objective:
                seen_objective.add((user_key, event.objective_id))
                objective_cells[event.objective_id]["counts"]["misconception"] += 1
                objective_cells[event.objective_id]["rosters"]["misconception"].append(entry)
            if event.criterion_id is not None and (user_key, event.criterion_id) not in seen_criterion:
                seen_criterion.add((user_key, event.criterion_id))
                criterion_cells[event.criterion_id]["counts"]["misconception"] += 1
                criterion_cells[event.criterion_id]["rosters"]["misconception"].append(entry)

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
                criteria = []
                for crit in sorted(
                    criteria_by_objective[objective["id"]],
                    key=lambda c: (c["position"], c["id"]),
                ):
                    cell = criterion_cells[crit["id"]]
                    criteria.append(
                        {
                            "criterion_id": crit["id"],
                            "label": crit["label"],
                            "student_count": cell["student_count"],
                            "counts": cell["counts"],
                            "rosters": cell["rosters"],
                        }
                    )
                cell = objective_cells[objective["id"]]
                objective_rows.append(
                    {
                        "objective_id": objective["id"],
                        "objective_slug": objective["slug"],
                        "objective_label": objective["label"],
                        "student_count": cell["student_count"],
                        "counts": cell["counts"],
                        "rosters": cell["rosters"],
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
        """Deterministic, evidence-derived authoring insights (no LLM):

        - ``criterion_bottlenecks``: the per-exercise outcome keyed by criterion.
          Across the exercises that target a criterion, each assessed student's
          best status on it (``report_rules.best_criterion_statuses``) — mastered,
          partial, or none — plus who surfaced a misconception on it. Ranked by
          the share with none: the criterion the exercises fail to draw out. It is
          built from the per-exercise rows' own criterion breakdown, so the two
          cannot disagree.
        - ``coverage_gaps``: approved criteria targeted by no exercise, or
          targeted but never actually observed for anyone.
        """
        objectives = await self._objectives_by_id()
        if module_id is not None:
            objectives = {
                oid: obj for oid, obj in objectives.items() if obj["module_id"] == module_id
            }
        criteria = [c for c in await self._all_criteria_full() if c["objective_id"] in objectives]
        criteria_by_id = {c["id"]: c for c in criteria}
        funnel = (await self.get_engagement(module_id=module_id))["funnel"]

        rank = {"not_observed": 0, "struggling": 1, "partial": 2, "mastered": 3}
        aggregated: dict[int, dict[str, Any]] = {}
        for exercise in funnel:
            for crit_row in exercise["criteria"]:
                cid = crit_row["criterion_id"]
                if cid not in criteria_by_id:
                    continue
                bucket = aggregated.setdefault(
                    cid, {"exercises": set(), "best": {}, "misconception": {}}
                )
                bucket["exercises"].add(exercise["exercise_id"])
                for status, entries in crit_row["rosters"].items():
                    for entry in entries:
                        name = entry["user_id"]
                        if status == "misconception":
                            bucket["misconception"].setdefault(name, entry)
                            continue
                        current = bucket["best"].get(name)
                        if current is None or rank[status] > rank[current[0]]:
                            bucket["best"][name] = (status, entry)

        criterion_bottlenecks = []
        for cid, bucket in aggregated.items():
            crit = criteria_by_id[cid]
            objective = objectives.get(crit["objective_id"])
            rosters: dict[str, list[dict[str, Any]]] = {
                "students": [], "mastered": [], "partial": [], "none": [], "misconception": [],
            }
            for name, (status, entry) in sorted(bucket["best"].items()):
                rosters["students"].append(entry)
                rosters[status if status in ("mastered", "partial") else "none"].append(entry)
            rosters["misconception"] = [entry for _, entry in sorted(bucket["misconception"].items())]
            students = len(rosters["students"])
            if students == 0:
                continue
            criterion_bottlenecks.append(
                {
                    "criterion_id": cid,
                    "criterion_label": crit["label"],
                    "objective_slug": objective["slug"] if objective else None,
                    "objective_label": objective["label"] if objective else None,
                    "exercise_count": len(bucket["exercises"]),
                    "student_count": students,
                    "mastered_count": len(rosters["mastered"]),
                    "partial_count": len(rosters["partial"]),
                    "none_count": len(rosters["none"]),
                    "misconception_count": len(rosters["misconception"]),
                    "none_rate": len(rosters["none"]) / students,
                    "rosters": rosters,
                }
            )
        criterion_bottlenecks.sort(
            key=lambda r: (-r["none_rate"], -r["none_count"], r["criterion_label"])
        )

        targeted_criterion_ids: set[int] = set()
        objective_by_run_slug = {
            (obj["course_run_id"], obj["slug"]): obj for obj in objectives.values()
        }
        uid_to_crit_by_objective: dict[int, dict[str, int]] = defaultdict(dict)
        criteria_ids_by_objective: dict[int, list[int]] = defaultdict(list)
        for crit in criteria:
            uid_to_crit_by_objective[crit["objective_id"]][crit["criterion_uid"]] = crit["id"]
            criteria_ids_by_objective[crit["objective_id"]].append(crit["id"])
        for ex in (await self._load_exercise_targeting()).values():
            if module_id is not None and ex["module_id"] != module_id:
                continue
            for slug in ex["objective_slugs"]:
                objective = objective_by_run_slug.get((ex["course_run_id"], slug))
                if objective is None:
                    continue
                selected = ex["criteria_uids_by_slug"].get(slug) or []
                if selected:
                    targeted_criterion_ids.update(
                        uid_to_crit_by_objective[objective["id"]][uid]
                        for uid in selected
                        if uid in uid_to_crit_by_objective[objective["id"]]
                    )
                else:
                    targeted_criterion_ids.update(criteria_ids_by_objective[objective["id"]])

        # Observed means the extractor said something about the student on it.
        # A `not_observed` event is the extractor saying the session never got
        # there, which is the gap itself rather than evidence against it.
        observed_criterion_ids = {
            event.criterion_id
            for event in await self._evidence_events()
            if event.criterion_id is not None
            and event.status in ("mastered", "partial", "struggling", "misconception")
        }
        coverage_gaps = []
        for crit in criteria:
            targeted = crit["id"] in targeted_criterion_ids
            if targeted and crit["id"] in observed_criterion_ids:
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

        # Every event per conversation: the rollup is the best status reached on
        # each targeted criterion, with misconceptions counted beside it. The
        # latest event used to win, so a misconception written just after a
        # partial demonstration replaced it.
        events_by_conv: dict[str, list[LearningEvidenceEvent]] = defaultdict(list)
        if self._evidence_repo is not None:
            for event in await self._evidence_repo.list_events(exercise_id=exercise_id):
                if event.conv_id:
                    events_by_conv[event.conv_id].append(event)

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
            conv_events = events_by_conv.get(conv_id, [])
            best = report_rules.best_criterion_statuses(conv_events, targeted_ids)
            counts = {
                status: sum(1 for cid in targeted_ids if best.get(cid, "not_observed") == status)
                for status in ("mastered", "partial", "struggling", "not_observed")
            }
            rollup = report_rules.demonstration(best, targeted_ids) or "no_criteria"
            misconception_count = sum(1 for event in conv_events if event.status == "misconception")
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
                    "misconception_count": misconception_count,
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
                "assignment_gaps": [],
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

        progress_index = await self._progress_index(objectives, states)
        resolved_for_open = report_rules.resolved_uids(events)
        open_by_pair: dict[tuple[Any, int], int] = defaultdict(int)
        for event in report_rules.open_misconceptions(
            [event for event in events if event.objective_id in objectives], resolved_for_open
        ):
            open_by_pair[(_as_user_key(event.user_id), event.objective_id)] += 1
        found_regressions = report_rules.find_regressions(
            [event for event in events if event.objective_id in objectives]
        )
        regressed_pairs = {
            (_as_user_key(user_id), objective_id) for user_id, objective_id in found_regressions
        }

        status_by_student = []
        distribution: dict[int, dict[str, Any]] = {}
        for state in states:
            objective = objectives.get(state["objective_id"])
            if objective is None:
                continue
            latest = events_by_id.get(state["latest_evidence_event_id"])
            user_key = _as_user_key(state["user_id"])
            user = users.get(user_key)
            pair = (user_key, state["objective_id"])
            progress = progress_index.get(pair) or report_rules.criterion_progress([], {})
            open_count = open_by_pair.get(pair, 0)
            regressed = pair in regressed_pairs
            row = {
                **self._objective_identity(objective),
                "user_id": user.username if user else str(state["user_id"]),
                "username": user.username if user else None,
                "preferred_name": user.preferred_name if user else None,
                # The stored status is kept for the debug view; the table reads
                # progress and the misconception count, which it folds together.
                "current_status": state["current_status"],
                "progress": progress,
                "open_misconception_count": open_count,
                # What the page-level status filter matches on: progress, plus
                # misconception when one is open — never one replacing the other.
                "statuses": [progress["status"], *(["misconception"] if open_count else [])],
                "regressed": regressed,
                "trend": report_rules.display_trend(
                    state["trend"], regressed=regressed, progress_status=progress["status"]
                ),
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
                    "struggling_count": 0,
                    "not_observed_count": 0,
                    # Overlaps the four above, which sum to student_count.
                    "misconception_count": 0,
                    "rosters": {
                        key: []
                        for key in (
                            "students", "mastered", "partial", "struggling",
                            "not_observed", "misconception",
                        )
                    },
                },
            )
            bucket["student_count"] += 1
            bucket[f"{progress['status']}_count"] += 1
            roster_entry = _roster_entry(
                user,
                user_id=state["user_id"],
                detail=f"{progress['mastered']} of {progress['total']} criteria mastered",
                evidence_link=self._event_link(latest),
            )
            bucket["rosters"]["students"].append(roster_entry)
            bucket["rosters"][progress["status"]].append(roster_entry)
            if open_count:
                bucket["misconception_count"] += 1
                bucket["rosters"]["misconception"].append(
                    {**roster_entry, "detail": f"{open_count} open misconception{'' if open_count == 1 else 's'}"}
                )

        # Ranked by objective, not listed per student: one person losing a
        # concept is between them and the mentor, while a cluster on one
        # objective says the exercise teaches something that does not stick.
        # The roster pairs each student's sessions, earned then lost, so the
        # evidence pager runs the comparison.
        regressions: dict[int, dict[str, Any]] = {}
        for (user_id, objective_id), (earned, lost) in sorted(
            found_regressions.items(),
            key=lambda item: (
                getattr(users.get(_as_user_key(item[0][0])), "username", "") or "",
                item[0][1],
            ),
        ):
            objective = objectives[objective_id]
            user = users.get(_as_user_key(user_id))
            bucket = regressions.setdefault(
                objective_id,
                {**self._objective_identity(objective), "regressed_count": 0, "rosters": {"sessions": []}},
            )
            bucket["regressed_count"] += 1
            bucket["rosters"]["sessions"].append(
                _roster_entry(
                    user, user_id=user_id,
                    detail=f"Earned it — {(earned.created_at or '')[:10]}",
                    evidence_link=self._event_link(earned),
                )
            )
            bucket["rosters"]["sessions"].append(
                _roster_entry(
                    user, user_id=user_id,
                    detail=f"Lost it — {(lost.created_at or '')[:10]} ({lost.status})",
                    evidence_link=self._event_link(lost),
                )
            )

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
        assignment_gaps = await self._objective_assignment_gaps(
            objectives=objectives,
            states=states,
            users=users,
            at=at,
        )

        status_by_student.sort(key=lambda item: (item["objective_slug"], item["user_id"]))
        misconception_frequency.sort(key=lambda item: (-item["event_count"], item["objective_slug"]))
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
            "assignment_gaps": assignment_gaps,
        }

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
            "SELECT course_run_id, kind, target_user_id, objective_ids_json,"
            " module_id, title"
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
        # Mentor practice that targets no objective, bucketed by module: what
        # students asked for that the course has no objective for.
        untargeted: dict[tuple[int, int | None], dict[str, Any]] = {}
        for course_run_id, kind, target_user_id, objective_ids_json, module_id, title in rows:
            try:
                slugs = json.loads(objective_ids_json or "[]")
            except json.JSONDecodeError:
                continue
            targeted = {str(s).strip() for s in slugs if str(s).strip()}
            if not targeted and target_user_id is not None:
                bucket = untargeted.setdefault(
                    (course_run_id, module_id),
                    {"count": 0, "students": set(), "kinds": defaultdict(int), "titles": []},
                )
                bucket["count"] += 1
                bucket["students"].add(int(target_user_id))
                bucket["kinds"][kind] += 1
                bucket["titles"].append(title)
            for slug in targeted:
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
        module_titles: dict[int, str] = {}
        if untargeted:
            async with self._repo._conn.execute("SELECT id, title FROM course_modules") as cur:
                module_titles = {row[0]: row[1] for row in await cur.fetchall()}
        untargeted_rows = [
            {
                "course_run_id": course_run_id,
                "module_id": module_id,
                "module_title": module_titles.get(module_id) if module_id is not None else None,
                "mentor_exercise_count": bucket["count"],
                "student_count": len(bucket["students"]),
                "by_kind": dict(bucket["kinds"]),
                "titles": sorted(bucket["titles"]),
            }
            for (course_run_id, module_id), bucket in untargeted.items()
        ]
        untargeted_rows.sort(
            key=lambda row: (
                -row["mentor_exercise_count"],
                -row["student_count"],
                row["module_title"] or "",
            )
        )
        return {"objectives": result, "untargeted": untargeted_rows}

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

    async def _progress_index(
        self,
        objectives: dict[int, dict[str, Any]],
        states: list[dict[str, Any]],
    ) -> dict[tuple[Any, int], dict[str, Any]]:
        """(student, objective) → criterion progress, with no misconception override.

        Read from the criterion states, which the state service derives without
        the misconception ledger, over the objective's whole rubric. An objective
        with no criteria (legacy rows only — authoring now requires one) falls back
        to its stored status, minus the override it cannot be separated from.
        """
        criteria_by_objective: dict[int, list[int]] = defaultdict(list)
        for crit in await self._all_criteria_full():
            if crit["objective_id"] in objectives:
                criteria_by_objective[crit["objective_id"]].append(crit["id"])
        crit_status: dict[tuple[Any, int], dict[int, str]] = defaultdict(dict)
        if self._evidence_repo is not None:
            for state in await self._evidence_repo.list_all_criterion_states():
                if state.objective_id in objectives:
                    crit_status[(_as_user_key(state.user_id), state.objective_id)][
                        state.criterion_id
                    ] = state.current_status
        pairs = set(crit_status) | {
            (_as_user_key(state["user_id"]), state["objective_id"])
            for state in states
            if state["objective_id"] in objectives
        }
        stored = {
            (_as_user_key(state["user_id"]), state["objective_id"]): state["current_status"]
            for state in states
        }
        index: dict[tuple[Any, int], dict[str, Any]] = {}
        for pair in pairs:
            criterion_ids = criteria_by_objective.get(pair[1], [])
            if criterion_ids:
                index[pair] = report_rules.criterion_progress(criterion_ids, crit_status.get(pair, {}))
            else:
                status = stored.get(pair, "not_observed")
                index[pair] = {
                    "status": status if status in report_rules.DEMONSTRATION_STATUSES else "not_observed",
                    "mastered": 0,
                    "total": 0,
                }
        return index

    async def _mira_user_keys(self) -> set[Any]:
        """Students with a session of any kind — the people a report can expect
        anything from, where not every student in the class uses MIRA."""
        async with self._repo._conn.execute(
            "SELECT DISTINCT user_id FROM sessions"
            " WHERE user_id IS NOT NULL AND COALESCE(is_test_run, 0) = 0"
        ) as cur:
            return {_as_user_key(row[0]) for row in await cur.fetchall()}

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
