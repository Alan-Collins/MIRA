"""Repositories for immutable evidence events, derived states, and hidden test runs."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
import json
from typing import Any
from uuid import uuid4

import aiosqlite


JsonValue = dict[str, Any] | list[Any] | str | int | float | bool | None


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _encode(value: JsonValue | None) -> str:
    return json.dumps(value if value is not None else {}, separators=(",", ":"), sort_keys=True)


def _decode(value: str) -> JsonValue:
    return json.loads(value)


@dataclass(frozen=True)
class LearningEvidenceEvent:
    id: int
    event_uid: str
    user_id: str
    course_run_id: int | None
    objective_id: int | None
    criterion_id: int | None
    exercise_id: int | None
    conv_id: str | None
    session_id: str | None
    status: str
    evidence_kind: str
    evidence_excerpt: str
    interpretation: str
    confidence: str
    source_json: JsonValue
    created_at: str
    resolves_event_uid: str | None = None


@dataclass(frozen=True)
class StudentObjectiveState:
    user_id: str
    course_run_id: int
    objective_id: int
    current_status: str
    trend: str
    latest_evidence_event_id: int | None
    mastered_at: str | None
    regressed_at: str | None
    updated_at: str
    pending_unassisted: bool = False


@dataclass(frozen=True)
class StudentCriterionState:
    user_id: str
    course_run_id: int
    objective_id: int
    criterion_id: int
    current_status: str
    trend: str
    latest_evidence_event_id: int | None
    mastered_at: str | None
    regressed_at: str | None
    updated_at: str
    pending_unassisted: bool = False


@dataclass(frozen=True)
class StudentLearningNote:
    id: int
    note_uid: str
    user_id: str
    course_run_id: int | None
    module_id: int | None
    objective_id: int | None
    criterion_id: int | None
    kind: str
    body: str
    evidence_excerpt: str | None
    status: str
    conv_id: str | None
    session_id: str | None
    source_json: JsonValue
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class HiddenTestRun:
    id: int
    run_uid: str
    conv_id: str
    exercise_id: int
    user_id: str | None
    code_snapshot: str
    test_code: str
    stdout: str
    stderr: str
    exit_code: int
    status: str
    created_at: str


@dataclass(frozen=True)
class ProbeRun:
    """One Run in an ``ai_assisted_dev`` session: an experiment and its result.

    ``script``, ``stdout`` and ``stderr`` are ``None`` when byte-identical to the
    previous run's — never when empty, which is stored as ``''``. Use
    :func:`resolve_probe_runs` to fill the chain forward for a reader that wants
    plain rows; the extractor keeps them raw so a repeat reads *as* a repeat.
    """

    id: int
    run_uid: str
    conv_id: str
    exercise_id: int
    user_id: str | None
    seq: int
    script: str | None
    args: str
    exit_code: int
    stdout: str | None
    stderr: str | None
    created_at: str


# Per-field storage cap for a probe's script and output. One `find /` can
# outweigh a whole session, and unlike a hidden-test run these accumulate at one
# row per Run. Generous enough to stay useful to a manager reading a debrief;
# the extraction prompt truncates again, much harder.
_PROBE_FIELD_CHAR_CAP = 8000


def _cap(text: str | None, cap: int = _PROBE_FIELD_CHAR_CAP) -> str | None:
    """Trim a probe field to ``cap`` chars, keeping the head and the tail.

    Both ends matter: a script's opening lines say what it sets up and its last
    say what it asserts, and an error almost always lands at the end of output.
    """
    if text is None or len(text) <= cap:
        return text
    half = cap // 2
    elided = len(text) - (half * 2)
    return f"{text[:half]}\n… [{elided} chars elided] …\n{text[-half:]}"


def resolve_probe_runs(runs: list[ProbeRun]) -> list[ProbeRun]:
    """Fill each run's NULL fields forward from the preceding run."""
    resolved: list[ProbeRun] = []
    script, stdout, stderr = "", "", ""
    for run in runs:
        script = run.script if run.script is not None else script
        stdout = run.stdout if run.stdout is not None else stdout
        stderr = run.stderr if run.stderr is not None else stderr
        resolved.append(
            replace(run, script=script, stdout=stdout, stderr=stderr)
        )
    return resolved


_EVENT_COLS = (
    "id, event_uid, user_id, course_run_id, objective_id, criterion_id, exercise_id,"
    " conv_id, session_id, status, evidence_kind, evidence_excerpt, interpretation,"
    " confidence, source_json, created_at, resolves_event_uid"
)
_STATE_COLS = (
    "user_id, course_run_id, objective_id, current_status, trend,"
    " latest_evidence_event_id, mastered_at, regressed_at, updated_at,"
    " pending_unassisted"
)
_CRITERION_STATE_COLS = (
    "user_id, course_run_id, objective_id, criterion_id, current_status, trend,"
    " latest_evidence_event_id, mastered_at, regressed_at, updated_at,"
    " pending_unassisted"
)
_NOTE_COLS = (
    "id, note_uid, user_id, course_run_id, module_id, objective_id, criterion_id,"
    " kind, body, evidence_excerpt, status, conv_id, session_id, source_json,"
    " created_at, updated_at"
)
_HIDDEN_TEST_COLS = (
    "id, run_uid, conv_id, exercise_id, user_id, code_snapshot, test_code,"
    " stdout, stderr, exit_code, status, created_at"
)
_PROBE_RUN_COLS = (
    "id, run_uid, conv_id, exercise_id, user_id, seq, script, args,"
    " exit_code, stdout, stderr, created_at"
)


def _row_to_probe_run(row: tuple) -> ProbeRun:
    return ProbeRun(
        id=row[0],
        run_uid=row[1],
        conv_id=row[2],
        exercise_id=row[3],
        user_id=str(row[4]) if row[4] is not None else None,
        seq=row[5],
        script=row[6],
        args=row[7],
        exit_code=row[8],
        stdout=row[9],
        stderr=row[10],
        created_at=row[11],
    )


def _row_to_event(row: tuple) -> LearningEvidenceEvent:
    return LearningEvidenceEvent(
        id=row[0],
        event_uid=row[1],
        user_id=row[2],
        course_run_id=row[3],
        objective_id=row[4],
        criterion_id=row[5],
        exercise_id=row[6],
        conv_id=row[7],
        session_id=row[8],
        status=row[9],
        evidence_kind=row[10],
        evidence_excerpt=row[11],
        interpretation=row[12],
        confidence=row[13],
        source_json=_decode(row[14]),
        created_at=row[15],
        resolves_event_uid=row[16],
    )


def _row_to_state(row: tuple) -> StudentObjectiveState:
    values = list(row)
    values[-1] = bool(values[-1])  # pending_unassisted: SQLite 0/1 -> bool
    return StudentObjectiveState(*values)


def _row_to_criterion_state(row: tuple) -> StudentCriterionState:
    values = list(row)
    values[-1] = bool(values[-1])  # pending_unassisted: SQLite 0/1 -> bool
    return StudentCriterionState(*values)


def _row_to_note(row: tuple) -> StudentLearningNote:
    values = list(row)
    values[13] = _decode(values[13])
    return StudentLearningNote(*values)


def _row_to_hidden_test_run(row: tuple) -> HiddenTestRun:
    return HiddenTestRun(*row)


class EvidenceRepository:
    def __init__(self, conn: aiosqlite.Connection) -> None:
        self._conn = conn

    async def append_event(
        self,
        *,
        event_uid: str,
        user_id: str,
        course_run_id: int | None,
        objective_id: int | None,
        exercise_id: int | None,
        conv_id: str | None,
        session_id: str | None,
        status: str,
        evidence_kind: str,
        evidence_excerpt: str,
        interpretation: str,
        confidence: str,
        criterion_id: int | None = None,
        source_json: JsonValue | None = None,
        resolves_event_uid: str | None = None,
    ) -> LearningEvidenceEvent:
        async with self._conn.execute(
            "INSERT INTO learning_evidence_events"
            " (event_uid, user_id, course_run_id, objective_id, criterion_id, exercise_id,"
            " conv_id, session_id, status, evidence_kind, evidence_excerpt, interpretation,"
            " confidence, source_json, resolves_event_uid, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                event_uid,
                user_id,
                course_run_id,
                objective_id,
                criterion_id,
                exercise_id,
                conv_id,
                session_id,
                status,
                evidence_kind,
                evidence_excerpt,
                interpretation,
                confidence,
                _encode(source_json),
                resolves_event_uid,
                _now_iso(),
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_event(row_id)
        assert result is not None
        return result

    async def update_event_status(self, event_id: int, status: str) -> None:
        raise ValueError("learning evidence events are immutable")

    async def get_event(self, event_id: int) -> LearningEvidenceEvent | None:
        async with self._conn.execute(
            f"SELECT {_EVENT_COLS} FROM learning_evidence_events WHERE id = ?",
            (event_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_event(row) if row is not None else None

    async def list_events(
        self,
        *,
        user_id: str | None = None,
        course_run_id: int | None = None,
        objective_id: int | None = None,
        exercise_id: int | None = None,
        conv_id: str | None = None,
        limit: int | None = None,
    ) -> list[LearningEvidenceEvent]:
        clauses = []
        params: list[Any] = []
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        if course_run_id is not None:
            clauses.append("course_run_id = ?")
            params.append(course_run_id)
        if objective_id is not None:
            clauses.append("objective_id = ?")
            params.append(objective_id)
        if exercise_id is not None:
            clauses.append("exercise_id = ?")
            params.append(exercise_id)
        if conv_id is not None:
            clauses.append("conv_id = ?")
            params.append(conv_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        limit_clause = ""
        if limit is not None:
            limit_clause = " LIMIT ?"
            params.append(limit)
        async with self._conn.execute(
            f"SELECT {_EVENT_COLS} FROM learning_evidence_events{where} ORDER BY id{limit_clause}",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_event(row) for row in rows]

    async def max_event_id(
        self, *, user_id: str, exercise_id: int
    ) -> int | None:
        """Highest evidence event id recorded for this user × exercise, or None.

        Used to snapshot the current review watermark when the student clears the
        "Review suggested" flag.
        """
        async with self._conn.execute(
            "SELECT MAX(id) FROM learning_evidence_events"
            " WHERE user_id = ? AND exercise_id = ?",
            (user_id, exercise_id),
        ) as cur:
            row = await cur.fetchone()
        return row[0] if row is not None else None

    async def list_popup_assisted_parent_conv_ids(
        self, *, user_id: str, exercise_id: int
    ) -> set[str]:
        """Conversation ids (topic sessions) carrying popup-assisted evidence for
        this user × exercise.

        A popup's turns are spliced into its parent exercise session's extraction,
        so the evidence lives on the *parent* conversation and is tagged per item
        with ``assistance_context = 'mentor_popup'`` when the extractor judged the
        demonstration to have leaned on the help. It no longer needs a join
        through ``sessions.parent_conv_id``, and it is now a statement about the
        items the help actually touched rather than about the whole session.
        One batched query for the whole exercise (debrief hot path).
        """
        async with self._conn.execute(
            "SELECT DISTINCT e.conv_id"
            " FROM learning_evidence_events e"
            " WHERE e.user_id = ?"
            "   AND e.exercise_id = ?"
            "   AND json_extract(e.source_json, '$.assistance_context') = 'mentor_popup'",
            (user_id, exercise_id),
        ) as cur:
            rows = await cur.fetchall()
        return {row[0] for row in rows if row[0] is not None}

    async def list_recent_events(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
        limit: int = 10,
    ) -> list[LearningEvidenceEvent]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if course_run_id is not None:
            clauses.append("course_run_id = ?")
            params.append(course_run_id)
        async with self._conn.execute(
            f"SELECT {_EVENT_COLS} FROM learning_evidence_events"
            f" WHERE {' AND '.join(clauses)} ORDER BY id DESC LIMIT ?",
            (*params, limit),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_event(row) for row in rows]

    async def list_open_misconceptions(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
        objective_id: int | None = None,
    ) -> list[LearningEvidenceEvent]:
        """Misconception events with no resolving event referencing them.

        A misconception is the immutable source of truth for a student belief gap;
        it is *open* until a later ``misconception_resolved`` event carries its
        ``event_uid`` in ``resolves_event_uid``. Free-floating misconceptions
        (``objective_id IS NULL``) are returned too — they surface to the mentor
        but block no objective's mastery. Pass ``objective_id`` to scope to one LO.
        """
        clauses = ["status = 'misconception'", "user_id = ?"]
        params: list[Any] = [user_id]
        if course_run_id is not None:
            clauses.append("course_run_id = ?")
            params.append(course_run_id)
        if objective_id is not None:
            clauses.append("objective_id = ?")
            params.append(objective_id)
        clauses.append(
            "event_uid NOT IN ("
            "SELECT resolves_event_uid FROM learning_evidence_events"
            " WHERE resolves_event_uid IS NOT NULL AND user_id = ?)"
        )
        params.append(user_id)
        async with self._conn.execute(
            f"SELECT {_EVENT_COLS} FROM learning_evidence_events"
            f" WHERE {' AND '.join(clauses)} ORDER BY id",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_event(row) for row in rows]

    async def upsert_objective_state(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
        current_status: str,
        trend: str,
        latest_evidence_event_id: int | None,
        mastered_at: str | None = None,
        regressed_at: str | None = None,
        pending_unassisted: bool = False,
    ) -> StudentObjectiveState:
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO student_objective_states"
            " (user_id, course_run_id, objective_id, current_status, trend,"
            " latest_evidence_event_id, mastered_at, regressed_at,"
            " pending_unassisted, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(user_id, course_run_id, objective_id) DO UPDATE SET"
            " current_status = excluded.current_status,"
            " trend = excluded.trend,"
            " latest_evidence_event_id = excluded.latest_evidence_event_id,"
            " mastered_at = excluded.mastered_at,"
            " regressed_at = excluded.regressed_at,"
            " pending_unassisted = excluded.pending_unassisted,"
            " updated_at = excluded.updated_at",
            (
                user_id,
                course_run_id,
                objective_id,
                current_status,
                trend,
                latest_evidence_event_id,
                mastered_at,
                regressed_at,
                1 if pending_unassisted else 0,
                now,
            ),
        )
        await self._conn.commit()
        result = await self.get_objective_state(
            user_id=user_id,
            course_run_id=course_run_id,
            objective_id=objective_id,
        )
        assert result is not None
        return result

    async def get_objective_state(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
    ) -> StudentObjectiveState | None:
        async with self._conn.execute(
            f"SELECT {_STATE_COLS} FROM student_objective_states"
            " WHERE user_id = ? AND course_run_id = ? AND objective_id = ?",
            (user_id, course_run_id, objective_id),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_state(row) if row is not None else None

    async def delete_objective_state(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
    ) -> None:
        """Drop a cached roll-up that no longer has any evidence behind it.

        The normal path only ever upserts, because evidence only accumulates. Deleting
        criteria is the one operation that can take an objective's last scoring signal
        away, and a row left behind then reports a status nothing will ever recompute.
        """
        await self._conn.execute(
            "DELETE FROM student_objective_states"
            " WHERE user_id = ? AND course_run_id = ? AND objective_id = ?",
            (user_id, course_run_id, objective_id),
        )
        await self._conn.commit()

    async def list_objective_states(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
    ) -> list[StudentObjectiveState]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if course_run_id is not None:
            clauses.append("course_run_id = ?")
            params.append(course_run_id)
        async with self._conn.execute(
            f"SELECT {_STATE_COLS} FROM student_objective_states"
            f" WHERE {' AND '.join(clauses)} ORDER BY course_run_id, objective_id",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_state(row) for row in rows]

    async def upsert_criterion_state(
        self,
        *,
        user_id: str,
        course_run_id: int,
        objective_id: int,
        criterion_id: int,
        current_status: str,
        trend: str,
        latest_evidence_event_id: int | None,
        mastered_at: str | None = None,
        regressed_at: str | None = None,
        pending_unassisted: bool = False,
    ) -> StudentCriterionState:
        now = _now_iso()
        await self._conn.execute(
            "INSERT INTO student_criterion_states"
            " (user_id, course_run_id, objective_id, criterion_id, current_status, trend,"
            " latest_evidence_event_id, mastered_at, regressed_at,"
            " pending_unassisted, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            " ON CONFLICT(user_id, course_run_id, criterion_id) DO UPDATE SET"
            " objective_id = excluded.objective_id,"
            " current_status = excluded.current_status,"
            " trend = excluded.trend,"
            " latest_evidence_event_id = excluded.latest_evidence_event_id,"
            " mastered_at = excluded.mastered_at,"
            " regressed_at = excluded.regressed_at,"
            " pending_unassisted = excluded.pending_unassisted,"
            " updated_at = excluded.updated_at",
            (
                user_id,
                course_run_id,
                objective_id,
                criterion_id,
                current_status,
                trend,
                latest_evidence_event_id,
                mastered_at,
                regressed_at,
                1 if pending_unassisted else 0,
                now,
            ),
        )
        await self._conn.commit()
        result = await self.get_criterion_state(
            user_id=user_id,
            course_run_id=course_run_id,
            criterion_id=criterion_id,
        )
        assert result is not None
        return result

    async def get_criterion_state(
        self,
        *,
        user_id: str,
        course_run_id: int,
        criterion_id: int,
    ) -> StudentCriterionState | None:
        async with self._conn.execute(
            f"SELECT {_CRITERION_STATE_COLS} FROM student_criterion_states"
            " WHERE user_id = ? AND course_run_id = ? AND criterion_id = ?",
            (user_id, course_run_id, criterion_id),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_criterion_state(row) if row is not None else None

    async def list_criterion_states(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
        objective_id: int | None = None,
    ) -> list[StudentCriterionState]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if course_run_id is not None:
            clauses.append("course_run_id = ?")
            params.append(course_run_id)
        if objective_id is not None:
            clauses.append("objective_id = ?")
            params.append(objective_id)
        async with self._conn.execute(
            f"SELECT {_CRITERION_STATE_COLS} FROM student_criterion_states"
            f" WHERE {' AND '.join(clauses)} ORDER BY course_run_id, objective_id, criterion_id",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_criterion_state(row) for row in rows]

    async def list_all_criterion_states(self) -> list[StudentCriterionState]:
        """All criterion states across every student (manager-facing aggregation)."""
        async with self._conn.execute(
            f"SELECT {_CRITERION_STATE_COLS} FROM student_criterion_states"
            " ORDER BY course_run_id, objective_id, criterion_id, user_id"
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_criterion_state(row) for row in rows]

    async def create_learning_note(
        self,
        *,
        note_uid: str,
        user_id: str,
        kind: str,
        body: str,
        course_run_id: int | None = None,
        module_id: int | None = None,
        objective_id: int | None = None,
        criterion_id: int | None = None,
        evidence_excerpt: str | None = None,
        status: str = "active",
        conv_id: str | None = None,
        session_id: str | None = None,
        source_json: JsonValue | None = None,
    ) -> StudentLearningNote:
        now = _now_iso()
        async with self._conn.execute(
            "INSERT INTO student_learning_notes"
            " (note_uid, user_id, course_run_id, module_id, objective_id, criterion_id,"
            " kind, body, evidence_excerpt, status, conv_id, session_id, source_json,"
            " created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                note_uid,
                user_id,
                course_run_id,
                module_id,
                objective_id,
                criterion_id,
                kind,
                body,
                evidence_excerpt,
                status,
                conv_id,
                session_id,
                _encode(source_json),
                now,
                now,
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_learning_note(row_id)
        assert result is not None
        return result

    async def get_learning_note(self, note_id: int) -> StudentLearningNote | None:
        async with self._conn.execute(
            f"SELECT {_NOTE_COLS} FROM student_learning_notes WHERE id = ?",
            (note_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_note(row) if row is not None else None

    async def list_learning_notes(
        self,
        *,
        user_id: str,
        course_run_id: int | None = None,
        kind: str | None = None,
        status: str | None = None,
        objective_id: int | None = None,
    ) -> list[StudentLearningNote]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if course_run_id is not None:
            clauses.append("course_run_id = ?")
            params.append(course_run_id)
        if kind is not None:
            clauses.append("kind = ?")
            params.append(kind)
        if status is not None:
            clauses.append("status = ?")
            params.append(status)
        if objective_id is not None:
            clauses.append("objective_id = ?")
            params.append(objective_id)
        async with self._conn.execute(
            f"SELECT {_NOTE_COLS} FROM student_learning_notes"
            f" WHERE {' AND '.join(clauses)} ORDER BY id",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_note(row) for row in rows]

    async def update_learning_note_status(self, note_uid: str, *, status: str) -> None:
        await self._conn.execute(
            "UPDATE student_learning_notes SET status = ?, updated_at = ? WHERE note_uid = ?",
            (status, _now_iso(), note_uid),
        )
        await self._conn.commit()

    async def create_probe_run(
        self,
        *,
        conv_id: str,
        exercise_id: int,
        user_id: str | None,
        script: str,
        args: str = "",
        exit_code: int,
        stdout: str = "",
        stderr: str = "",
    ) -> ProbeRun:
        """Append one experiment to the session's probe record.

        Assigns ``seq`` and applies the adjacent-repeat rule here rather than at
        the call site, so no caller can write a chain whose NULLs do not resolve.

        A run is a throwaway container seeded from the same manager-authored
        files every time, so a byte-identical consecutive script is genuinely the
        same experiment and stores a pointer. Its *output* is only pointed at
        when that also matches: a re-run that printed something different is the
        one trace a student's nondeterminism finding would ever leave.
        """
        previous = await self._last_probe_run(conv_id)
        script_c, stdout_c, stderr_c = _cap(script), _cap(stdout), _cap(stderr)
        seq = 1
        if previous is not None:
            seq = previous.seq + 1
            if previous.script == script_c:
                script_c = None
                if (
                    previous.stdout == stdout_c
                    and previous.stderr == stderr_c
                    and previous.exit_code == exit_code
                ):
                    stdout_c, stderr_c = None, None
        run_uid = f"pr_{uuid4().hex}"
        async with self._conn.execute(
            "INSERT INTO probe_runs"
            " (run_uid, conv_id, exercise_id, user_id, seq, script, args,"
            " exit_code, stdout, stderr, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_uid, conv_id, exercise_id, user_id, seq, script_c, args,
                exit_code, stdout_c, stderr_c, _now_iso(),
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        async with self._conn.execute(
            f"SELECT {_PROBE_RUN_COLS} FROM probe_runs WHERE id = ?", (row_id,)
        ) as cur:
            row = await cur.fetchone()
        assert row is not None
        return _row_to_probe_run(row)

    async def _last_probe_run(self, conv_id: str) -> ProbeRun | None:
        """The most recent run for this conversation, with its chain resolved.

        Resolved, because the immediately preceding row may itself be a pointer:
        three identical runs in a row must compare against the text, not against
        the NULL the second one stored.
        """
        runs = await self.list_probe_runs(conv_id=conv_id)
        return resolve_probe_runs(runs)[-1] if runs else None

    async def list_probe_runs(
        self,
        *,
        conv_id: str | None = None,
        exercise_id: int | None = None,
        user_id: str | None = None,
    ) -> list[ProbeRun]:
        clauses: list[str] = []
        params: list[Any] = []
        if conv_id is not None:
            clauses.append("conv_id = ?")
            params.append(conv_id)
        if exercise_id is not None:
            clauses.append("exercise_id = ?")
            params.append(exercise_id)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        async with self._conn.execute(
            f"SELECT {_PROBE_RUN_COLS} FROM probe_runs{where} ORDER BY conv_id, seq",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_probe_run(row) for row in rows]

    async def create_hidden_test_run(
        self,
        *,
        run_uid: str,
        conv_id: str,
        exercise_id: int,
        user_id: str | None,
        code_snapshot: str,
        test_code: str,
        stdout: str = "",
        stderr: str = "",
        exit_code: int,
        status: str,
    ) -> HiddenTestRun:
        async with self._conn.execute(
            "INSERT INTO hidden_test_runs"
            " (run_uid, conv_id, exercise_id, user_id, code_snapshot, test_code,"
            " stdout, stderr, exit_code, status, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_uid,
                conv_id,
                exercise_id,
                user_id,
                code_snapshot,
                test_code,
                stdout,
                stderr,
                exit_code,
                status,
                _now_iso(),
            ),
        ) as cur:
            row_id = cur.lastrowid
        await self._conn.commit()
        result = await self.get_hidden_test_run(row_id)
        assert result is not None
        return result

    async def get_hidden_test_run(self, run_id: int) -> HiddenTestRun | None:
        async with self._conn.execute(
            f"SELECT {_HIDDEN_TEST_COLS} FROM hidden_test_runs WHERE id = ?",
            (run_id,),
        ) as cur:
            row = await cur.fetchone()
        return _row_to_hidden_test_run(row) if row is not None else None

    async def list_hidden_test_runs(
        self,
        *,
        conv_id: str | None = None,
        exercise_id: int | None = None,
        user_id: str | None = None,
    ) -> list[HiddenTestRun]:
        clauses: list[str] = []
        params: list[Any] = []
        if conv_id is not None:
            clauses.append("conv_id = ?")
            params.append(conv_id)
        if exercise_id is not None:
            clauses.append("exercise_id = ?")
            params.append(exercise_id)
        if user_id is not None:
            clauses.append("user_id = ?")
            params.append(user_id)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        async with self._conn.execute(
            f"SELECT {_HIDDEN_TEST_COLS} FROM hidden_test_runs{where} ORDER BY id",
            tuple(params),
        ) as cur:
            rows = await cur.fetchall()
        return [_row_to_hidden_test_run(row) for row in rows]
