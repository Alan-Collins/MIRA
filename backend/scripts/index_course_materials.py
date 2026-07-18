from __future__ import annotations

import argparse
import asyncio

from mira.config import get_settings
from mira.course.material_indexing_service import MaterialIndexingService
from mira.llm.providers import AnthropicProvider
from mira.llm.service import LLMService
from mira.personas.prompt_loader import PromptLoader
from mira.storage.config_repository import ConfigRepository
from mira.storage.course_repository import CourseRepository
from mira.storage.pipeline_audit_repository import PipelineAuditRepository
from mira.storage.sqlite import SqliteRepository
from mira.storage.usage_repository import UsageRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Index course materials for one module (one summary per criterion per objective)."
    )
    parser.add_argument("--course-run", required=True, help="Course run slug")
    parser.add_argument("--module", required=True, help="Module slug")
    return parser


async def run(argv: list[str] | None = None, *, llm=None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    repo = SqliteRepository(settings.db_path)
    await repo.connect()
    try:
        course_repo = CourseRepository(repo._conn)
        audit_repo = PipelineAuditRepository(repo._conn)
        llm_client = llm or LLMService(
            provider=AnthropicProvider(api_key=settings.anthropic_api_key),
            model=settings.model,
            config_repo=ConfigRepository(repo._conn),
            usage_repo=UsageRepository(repo._conn),
        )
        service = MaterialIndexingService(
            llm=llm_client,
            course_repo=course_repo,
            audit_repo=audit_repo,
            prompt_loader=PromptLoader(settings.prompts_dir),
            model=settings.model,
        )
        summaries = await service.index_module(
            course_run_slug=args.course_run,
            module_slug=args.module,
        )
        print(f"wrote {len(summaries)} summary row(s)")
        for summary in summaries:
            position = summary.criterion_id and f"crit#{summary.criterion_id}" or "overall"
            print(
                f"- objective_id={summary.objective_id} {position}"
                f" support={summary.support_status} status={summary.status}"
            )
        return 0
    finally:
        await repo.close()


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
