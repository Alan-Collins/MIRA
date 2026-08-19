"""ConversationRepository protocol and shared dataclasses."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

# Message.role value for a display-only marker row (e.g. "you consulted your
# mentor here"). It is part of the UI's HistorySnapshot so a resumed session
# re-renders it, but is deliberately excluded from the LLM history and the
# manager transcript. Distinct from the ``hidden`` flag, which hides a row from
# both the UI and the LLM.
POPUP_MARKER_ROLE = "popup_marker"


@dataclass(frozen=True)
class Message:
    role: str
    content: str
    ts: str
    hidden: bool = False
    id: int = 0  # 0 == unsaved/synthetic; persisted rows carry the rowid.
    # JSON content-block list for structured tool turns; None for text turns.
    content_json: str | None = None


@dataclass(frozen=True)
class Session:
    conv_id: str
    kind: str
    parent_conv_id: str | None = None
    user_id: str | None = None
    created_at: str = ""
    exercise_id: int | None = None
    topic_uid: str | None = None
    archived: bool = False
    testout_objective_id: int | None = None
    is_test_run: bool = False
    test_seq: int | None = None
    learning_signal: bool = False
    learning_signal_objective_slugs: list[str] | None = None


@dataclass(frozen=True)
class PipelineFailure:
    """A session whose summarisation failed and is parked awaiting a decision."""

    conv_id: str
    attempts: int
    error: str


@dataclass(frozen=True)
class ParkedPipelineFailure(PipelineFailure):
    """A parked failure with the context a manager needs to judge it."""

    kind: str
    username: str | None = None
    exercise_title: str | None = None
    ended_at: str | None = None


@dataclass(frozen=True)
class ConversationMeta:
    conv_id: str
    title: str | None
    created_at: str
    last_message_at: str | None
    starred: bool = False


@dataclass(frozen=True)
class ExerciseHistoryEntry:
    """One completed (pipeline-processed) session in a student's history."""

    conv_id: str
    kind: str
    title: str | None  # display title: conversation_title or exercise_title
    exercise_id: int | None
    exercise_title: str | None
    created_at: str
    last_message_at: str | None
    starred: bool
    archived: bool


@dataclass(frozen=True)
class ExerciseHistoryMatch:
    """One session in a manager's cross-student history search.

    Carries the student and module identity ``ExerciseHistoryEntry`` can leave
    implicit: results span students, so a row must name its own owner, and the
    two state flags let a session found by id be labelled rather than hidden.
    """

    conv_id: str
    kind: str
    title: str | None  # display title: conversation_title or exercise_title
    exercise_id: int | None
    exercise_title: str | None
    module_id: int | None
    module_title: str | None
    user_id: int | None
    username: str | None
    preferred_name: str | None
    created_at: str
    last_message_at: str | None
    archived: bool
    processed: bool
    is_test_run: bool


@dataclass(frozen=True)
class ExerciseHistoryPage:
    """One page of search results plus the unpaged match count."""

    items: list[ExerciseHistoryMatch]
    total: int


class ConversationRepository(Protocol):
    async def ensure_session(
        self,
        conv_id: str,
        kind: str,
        parent_conv_id: str | None,
        user_id: str | None = None,
        topic_uid: str | None = None,
    ) -> Session: ...
    async def get_session(self, conv_id: str) -> Session | None: ...
    async def get_session_owner(self, conv_id: str) -> str | None: ...
    async def list_messages(self, conv_id: str) -> list[Message]: ...
    async def append_message(
        self,
        conv_id: str,
        role: str,
        content: str,
        hidden: bool = False,
        content_json: str | None = None,
    ) -> Message: ...
    async def clear_messages(self, conv_id: str) -> None: ...
    async def append_popup_marker_if_absent(
        self, parent_conv_id: str, popup_conv_id: str
    ) -> Message | None: ...
    async def delete_message(self, message_id: int) -> None: ...
    async def save_code_snapshot(self, conv_id: str, language: str, content: str) -> None: ...
    async def get_code_snapshot(self, conv_id: str) -> tuple[str, str] | None: ...
    async def set_session_exercise(self, conv_id: str, exercise_id: int) -> None: ...
    async def set_session_topic(self, conv_id: str, topic_uid: str | None) -> None: ...
    async def list_sessions_for_exercise_user(self, user_id: str, exercise_id: int) -> list[Session]: ...
    async def create_test_session(
        self,
        conv_id: str,
        *,
        kind: str,
        user_id: str | None,
        exercise_id: int,
        topic_uid: str | None = None,
    ) -> Session: ...
    async def list_test_sessions(self, exercise_ids: list[int]) -> list[Session]: ...
    async def delete_session_hard(self, conv_id: str) -> None: ...
    async def archive_session(self, conv_id: str) -> None: ...
    async def get_active_sessions_for_exercise(self, exercise_id: int) -> list[Session]: ...
    async def list_conversations(self, kind: str, user_id: str) -> list[ConversationMeta]: ...
    async def list_exercise_history(self, user_id: str) -> list[ExerciseHistoryEntry]: ...
    async def search_exercise_history(
        self,
        *,
        conv_id: str | None = None,
        user_id: int | None = None,
        kind: str | None = None,
        module_id: int | None = None,
        exercise_id: int | None = None,
        q: str | None = None,
        created_from: str | None = None,
        created_to: str | None = None,
        include_unprocessed: bool = False,
        limit: int = 100,
        offset: int = 0,
    ) -> ExerciseHistoryPage: ...
    async def set_session_starred(self, conv_id: str, user_id: str, starred: bool) -> bool: ...
    async def set_conversation_title(self, conv_id: str, title: str) -> None: ...
    async def update_conversation_title(self, conv_id: str, title: str, user_id: str) -> bool: ...
    async def get_code_snapshot_for_exercise(self, user_id: str, exercise_id: int) -> tuple[str, str] | None: ...
    async def set_learning_signal(
        self, conv_id: str, objective_slugs: list[str] | None = None
    ) -> None: ...
    async def get_pipeline_status(self, conv_id: str) -> str | None: ...

    async def set_pipeline_status(self, conv_id: str, status: str) -> None: ...
    async def get_user_running_pipeline(self, user_id: str) -> bool: ...

    async def count_sessions_by_kind_and_pipeline_status(
        self,
    ) -> list[tuple[str, str, int]]: ...

    async def list_user_sessions_awaiting_summary(self, user_id: str) -> list[tuple]: ...

    async def count_user_sessions_awaiting_summary(self, user_id: str) -> int: ...
    async def get_last_summarized_message_id(self, conv_id: str) -> int: ...
    async def set_last_summarized_message_id(self, conv_id: str, message_id: int) -> None: ...
    async def set_sweep_settled_message_id(self, conv_id: str, message_id: int) -> None: ...
    async def list_sessions_with_unsummarised_messages(
        self, limit: int = 50, *, exclude_conv_ids: Sequence[str] | None = None
    ) -> list[tuple[str, str | None]]: ...
