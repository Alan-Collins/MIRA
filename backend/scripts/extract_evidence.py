from __future__ import annotations

import argparse
import asyncio

from mira.config import get_settings
from mira.learning.state_service import LearningStateService
from mira.llm.registry import get_default_registry
from mira.llm.service import LLMService
from mira.storage.config_repository import ConfigRepository
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository
from mira.storage.usage_repository import UsageRepository
from mira.summarization.summarizer import Summarizer


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Extract structured learning evidence for a conversation."
    )
    parser.add_argument("--conv-id", required=True, help="Conversation ID")
    return parser


async def run(argv: list[str] | None = None, *, llm=None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    repo = SqliteRepository(settings.db_path)
    await repo.connect()
    try:
        session = await repo.get_session(args.conv_id)
        if session is None:
            print(f"conversation not found: {args.conv_id}")
            return 1
        if not session.user_id:
            print(f"conversation has no user_id: {args.conv_id}")
            return 1

        llm_client = llm or LLMService(
            registry=get_default_registry(),
            env_provider=settings.llm_provider,
            config_repo=ConfigRepository(repo._conn),
            usage_repo=UsageRepository(repo._conn),
        )
        summarizer = Summarizer(
            llm=llm_client,
            profile_repo=ProfileRepository(repo._conn),
            prompts_dir=settings.prompts_dir,
            evidence_repo=EvidenceRepository(repo._conn),
            exercise_repo=ExerciseRepository(repo._conn),
            course_repo=CourseRepository(repo._conn),
            audit_repo=PipelineAuditRepository(repo._conn),
            state_service=LearningStateService(
                evidence_repo=EvidenceRepository(repo._conn),
                course_repo=CourseRepository(repo._conn),
            ),
        )
        messages = await repo.list_messages(args.conv_id)
        await summarizer.run_pipeline(args.conv_id, session.user_id, session.kind, messages)
        print(f"extracted learning evidence for {args.conv_id}")
        return 0
    finally:
        await repo.close()


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
