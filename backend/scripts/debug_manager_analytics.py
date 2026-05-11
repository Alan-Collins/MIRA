from __future__ import annotations

import argparse
import asyncio
import json

from mira.config import get_settings
from mira.manager.analytics_service import ManagerAnalyticsService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.manager_analytics_repository import ManagerAnalyticsRepository
from mira.storage.profile_repository import ProfileRepository
from mira.storage.sqlite import SqliteRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Dump structured manager analytics debug payloads for a course run."
    )
    parser.add_argument("--course-run", required=True, help="Course run slug")
    return parser


def _filter_objective_payload(payload: dict, course_run_id: int) -> dict:
    objectives = payload.get("objectives")
    if not isinstance(objectives, dict):
        return payload
    filtered = {}
    for key, value in objectives.items():
        if not isinstance(value, list):
            filtered[key] = value
            continue
        filtered[key] = [
            item
            for item in value
            if not isinstance(item, dict) or item.get("course_run_id") in {None, course_run_id}
        ]
    return {**payload, "objectives": filtered}


async def run(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    repo = SqliteRepository(settings.db_path)
    await repo.connect()
    try:
        course_repo = CourseRepository(repo._conn)
        course_run = await course_repo.get_run_by_slug(args.course_run)
        if course_run is None:
            print(f"course run not found: {args.course_run}")
            return 1
        service = ManagerAnalyticsService(
            repo=repo,
            manager_analytics_repo=ManagerAnalyticsRepository(repo._conn),
            profile_repo=ProfileRepository(repo._conn),
            evidence_repo=EvidenceRepository(repo._conn),
            exercise_repo=ExerciseRepository(repo._conn),
            course_repo=course_repo,
        )
        payload = await service.get_overview()
        print(json.dumps(_filter_objective_payload(payload, course_run.id), indent=2, sort_keys=True))
        return 0
    finally:
        await repo.close()


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
