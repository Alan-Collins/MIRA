"""Reading — and withdrawing — an exercise's changelog.

Two audiences with different rights to the same rows:

- the manager sees every entry, both notes, including redacted ones;
- the student sees only entries with a student note, only for scopes they have
  actually worked in, and never the internal note.

That second filter is not tidiness. TA office hours withholds each topic's
question until the student opens it, and its expected answers permanently, so an
entry about a topic they have not started would both mislead them and pre-empt
the exercise. Gating on what the student has already seen is what makes a
per-topic changelog safe to show at all.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..auth.middleware import require_auth, require_role
from ..auth.models import User
from ..storage.exercise_changelog_repository import ChangelogEntry
from ..storage.exercise_repository import Exercise

router = APIRouter(prefix="/exercises")

# `user_ui_state` key holding the id of the newest changelog entry this student
# has read for an exercise. Generic key/value by design — see `ui_state/`.
SEEN_KEY_PREFIX = "exercise-changelog"


def seen_key(exercise_id: int) -> str:
    return f"{SEEN_KEY_PREFIX}:{exercise_id}"


def _changelog_repo(request: Request):
    return request.app.state.exercise_changelog_repo


def _exercise_repo(request: Request):
    return request.app.state.exercise_repo


def _user_state_repo(request: Request):
    return request.app.state.user_exercise_state_repo


def _ui_state_repo(request: Request):
    return request.app.state.ui_state_repo


class ChangelogEntryResponse(BaseModel):
    id: int
    created_at: str
    severity: str
    sessions_reset: bool
    topic_uid: str
    student_note: str
    redacted: bool


class ManagerChangelogEntryResponse(ChangelogEntryResponse):
    internal_note: str
    author_user_id: int | None = None


class StudentChangelogResponse(BaseModel):
    entries: list[ChangelogEntryResponse]
    # The newest entry id the student has read. The client marks the whole list
    # read when it opens, so the badge clears without a second round trip.
    last_seen_id: int
    unread_count: int


def _manager_entry(e: ChangelogEntry) -> ManagerChangelogEntryResponse:
    return ManagerChangelogEntryResponse(
        id=e.id,
        created_at=e.created_at,
        severity=e.severity,
        sessions_reset=e.sessions_reset,
        topic_uid=e.topic_uid,
        student_note=e.student_note,
        redacted=e.redacted_at is not None,
        internal_note=e.internal_note,
        author_user_id=e.author_user_id,
    )


def _student_entry(e: ChangelogEntry) -> ChangelogEntryResponse:
    return ChangelogEntryResponse(
        id=e.id,
        created_at=e.created_at,
        severity=e.severity,
        sessions_reset=e.sessions_reset,
        topic_uid=e.topic_uid,
        student_note=e.student_note,
        redacted=False,
    )


async def started_scopes(request: Request, user_id: str, exercise: Exercise) -> set[str]:
    """The scopes this student may read a changelog for.

    ``''`` (the whole exercise) once they have started the exercise at all, plus
    each TA topic they have actually opened. A student who has never touched the
    exercise gets nothing — a changelog they have no context for is noise at
    best, and for TA office hours it gives away the question.
    """
    rows = await _user_state_repo(request).list_states_for_exercise(user_id, exercise.id)
    started = {r.topic_uid for r in rows if r.status != "not_started"}
    if not started:
        return set()
    # Any topic started implies the exercise itself was.
    return started | {""}


def visible_entries(
    entries: list[ChangelogEntry], scopes: set[str]
) -> list[ChangelogEntry]:
    return [e for e in entries if e.student_visible and e.topic_uid in scopes]


async def last_seen_id(request: Request, user_id: int, exercise_id: int) -> int:
    raw = (await _ui_state_repo(request).get_all(user_id)).get(seen_key(exercise_id))
    try:
        return int(raw) if raw else 0
    except ValueError:
        return 0


@router.get("/{exercise_id}/changelog", response_model=list[ManagerChangelogEntryResponse])
async def list_changelog(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> list[ManagerChangelogEntryResponse]:
    if await _exercise_repo(request).get(exercise_id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    entries = await _changelog_repo(request).list_for_exercise(exercise_id)
    return [_manager_entry(e) for e in entries]


@router.post(
    "/{exercise_id}/changelog/{entry_id}/redact",
    response_model=ManagerChangelogEntryResponse,
)
async def redact_changelog_entry(
    exercise_id: int,
    entry_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ManagerChangelogEntryResponse:
    """Withdraw an entry's student note.

    The entry survives, blanked: students were shown that note, and a changelog
    that can lose a row stops being a record of what they were told. The escape
    hatch exists because the note most worth writing is often about an answer
    key, and one that quotes it cannot be fixed by writing another entry.
    """
    repo = _changelog_repo(request)
    entry = await repo.get(entry_id)
    if entry is None or entry.exercise_id != exercise_id:
        raise HTTPException(status_code=404, detail="Changelog entry not found")
    redacted = await repo.redact(entry_id)
    assert redacted is not None  # just looked it up
    return _manager_entry(redacted)


@router.get("/{exercise_id}/changelog/student", response_model=StudentChangelogResponse)
async def get_student_changelog(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> StudentChangelogResponse:
    exercise = await _exercise_repo(request).get(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    if exercise.target_user_id is not None and exercise.target_user_id != user.id:
        raise HTTPException(status_code=404, detail="Exercise not found")

    scopes = await started_scopes(request, user.id, exercise)
    entries = visible_entries(
        await _changelog_repo(request).list_for_exercise(exercise_id), scopes
    )
    seen = await last_seen_id(request, user.id, exercise_id)
    return StudentChangelogResponse(
        entries=[_student_entry(e) for e in entries],
        last_seen_id=seen,
        unread_count=sum(1 for e in entries if e.id > seen),
    )


@router.post("/{exercise_id}/changelog/mark-read", status_code=204)
async def mark_changelog_read(
    exercise_id: int,
    request: Request,
    user: User = Depends(require_auth),
) -> None:
    """Clear the badge, up to the newest entry this student can actually see.

    Deliberately not "the newest entry": marking read past an entry scoped to a
    topic they have not started would silence a badge they were never shown.
    """
    exercise = await _exercise_repo(request).get(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    scopes = await started_scopes(request, user.id, exercise)
    entries = visible_entries(
        await _changelog_repo(request).list_for_exercise(exercise_id), scopes
    )
    newest = max((e.id for e in entries), default=0)
    current = await last_seen_id(request, user.id, exercise_id)
    if newest > current:
        await _ui_state_repo(request).set(user.id, seen_key(exercise_id), str(newest))
