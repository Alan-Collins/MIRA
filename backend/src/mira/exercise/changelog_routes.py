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


def seen_key(exercise_id: int, topic_uid: str = "") -> str:
    """The read watermark for one *scope*, not one exercise.

    A single per-exercise watermark cannot work: entries are written in one
    batch across several TA topics, so a student who reads the topic they have
    started would silence an entry for a topic they have not — the unseen
    entry's id can perfectly well be lower than the seen one's. Per-scope keys
    also give the behaviour you would want anyway: reading one topic's
    changelog leaves the other topics' badges alone.
    """
    return (
        f"{SEEN_KEY_PREFIX}:{exercise_id}:{topic_uid}"
        if topic_uid
        else f"{SEEN_KEY_PREFIX}:{exercise_id}"
    )


def _seen_id(ui_state: dict[str, str], exercise_id: int, topic_uid: str) -> int:
    raw = ui_state.get(seen_key(exercise_id, topic_uid))
    try:
        return int(raw) if raw else 0
    except ValueError:
        return 0


def unread_entries(
    entries: list[ChangelogEntry], ui_state: dict[str, str], exercise_id: int
) -> list[ChangelogEntry]:
    """The entries this student has not read, each judged against its own scope."""
    return [
        e for e in entries if e.id > _seen_id(ui_state, exercise_id, e.topic_uid)
    ]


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


class ChangelogListResponse(BaseModel):
    # The course run's timezone, so both sides date an entry the same way. The
    # whole point of the dated headings is answering "did this change since I
    # last worked on it?", which a viewer-local rendering would get wrong for
    # anyone outside the course's own zone.
    timezone: str
    entries: list[ManagerChangelogEntryResponse]


class StudentChangelogResponse(BaseModel):
    timezone: str
    entries: list[ChangelogEntryResponse]
    # Ids of the entries this student has not read yet, so the modal can mark
    # them out from the ones they have already seen.
    unread_ids: list[int]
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


def started_scopes_from_rows(rows: list) -> set[str]:
    """The scopes this student may read a changelog for.

    ``''`` (the whole exercise) once they have started the exercise at all, plus
    each TA topic they have actually opened. A student who has never touched the
    exercise gets nothing — a changelog they have no context for is noise at
    best, and for TA office hours it gives away the question.
    """
    started = {r.topic_uid for r in rows if r.status != "not_started"}
    if not started:
        return set()
    # Any topic started implies the exercise itself was.
    return started | {""}


async def started_scopes(request: Request, user_id: str, exercise: Exercise) -> set[str]:
    rows = await _user_state_repo(request).list_states_for_exercise(user_id, exercise.id)
    return started_scopes_from_rows(rows)


def visible_entries(
    entries: list[ChangelogEntry], scopes: set[str]
) -> list[ChangelogEntry]:
    return [e for e in entries if e.student_visible and e.topic_uid in scopes]




async def _course_timezone(request: Request) -> str:
    from ..usage.periods import resolve_usage_timezone_name

    return await resolve_usage_timezone_name(
        request.app.state.config_repo, request.app.state.course_repo
    )


@router.get("/{exercise_id}/changelog", response_model=ChangelogListResponse)
async def list_changelog(
    exercise_id: int,
    request: Request,
    _user: User = Depends(require_role("manager")),
) -> ChangelogListResponse:
    if await _exercise_repo(request).get(exercise_id) is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    entries = await _changelog_repo(request).list_for_exercise(exercise_id)
    return ChangelogListResponse(
        timezone=await _course_timezone(request),
        entries=[_manager_entry(e) for e in entries],
    )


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
    ui_state = await _ui_state_repo(request).get_all(user.id)
    unread = unread_entries(entries, ui_state, exercise_id)
    return StudentChangelogResponse(
        timezone=await _course_timezone(request),
        entries=[_student_entry(e) for e in entries],
        unread_ids=[e.id for e in unread],
        unread_count=len(unread),
    )


class MarkChangelogReadRequest(BaseModel):
    # Clear one TA topic's badge only. Omitted from the exercise card, whose
    # modal shows every scope the student can read and so clears all of them.
    topic_uid: str | None = None


@router.post("/{exercise_id}/changelog/mark-read", status_code=204)
async def mark_changelog_read(
    exercise_id: int,
    request: Request,
    body: MarkChangelogReadRequest | None = None,
    user: User = Depends(require_auth),
) -> None:
    """Clear the badge for the scopes this student can actually see.

    Each scope advances to its own newest visible entry. Marking read past an
    entry scoped to a topic they have not started would silence a badge they
    were never shown — and since the entries for one save are written across
    several topics at once, the unseen one's id is often the lower of the two.
    """
    exercise = await _exercise_repo(request).get(exercise_id)
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    scopes = await started_scopes(request, user.id, exercise)
    if body is not None and body.topic_uid is not None:
        scopes = scopes & {body.topic_uid}
    entries = visible_entries(
        await _changelog_repo(request).list_for_exercise(exercise_id), scopes
    )
    ui_state_repo = _ui_state_repo(request)
    ui_state = await ui_state_repo.get_all(user.id)
    newest_by_scope: dict[str, int] = {}
    for entry in entries:
        newest_by_scope[entry.topic_uid] = max(
            newest_by_scope.get(entry.topic_uid, 0), entry.id
        )
    for topic_uid, newest in newest_by_scope.items():
        if newest > _seen_id(ui_state, exercise_id, topic_uid):
            await ui_state_repo.set(
                user.id, seen_key(exercise_id, topic_uid), str(newest)
            )
