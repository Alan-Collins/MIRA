from __future__ import annotations

import argparse
import asyncio

from mira.config import get_settings
from mira.learning.state_service import LearningStateService
from mira.storage.course_repository import CourseRepository
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.sqlite import SqliteRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Derive current objective state for one student from learning evidence."
    )
    parser.add_argument("--user-id", required=True, help="Student user ID")
    parser.add_argument("--course-run", help="Optional course run slug")
    return parser


async def run(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    repo = SqliteRepository(settings.db_path)
    await repo.connect()
    try:
        # A1: storage keys on users.id; accept a username or a numeric id here.
        if str(args.user_id).isdigit():
            user_id: int | None = int(args.user_id)
        else:
            async with repo._conn.execute(
                "SELECT id FROM users WHERE username = ?", (args.user_id,)
            ) as cur:
                row = await cur.fetchone()
            user_id = row[0] if row else None
        if user_id is None:
            print(f"user not found: {args.user_id}")
            return 1
        course_repo = CourseRepository(repo._conn)
        course_run_id = None
        if args.course_run:
            course_run = await course_repo.get_run_by_slug(args.course_run)
            if course_run is None:
                print(f"course run not found: {args.course_run}")
                return 1
            course_run_id = course_run.id
        service = LearningStateService(
            evidence_repo=EvidenceRepository(repo._conn),
            course_repo=course_repo,
        )
        states = await service.derive_for_student(
            user_id=user_id,
            course_run_id=course_run_id,
        )
        print(f"derived {len(states)} objective state(s) for {args.user_id}")
        for state in states:
            objective = await course_repo.get_objective(state.objective_id)
            label = objective.slug if objective else str(state.objective_id)
            print(
                f"- {label}: {state.current_status} ({state.trend}), "
                f"latest evidence {state.latest_evidence_event_id}"
            )
        return 0
    finally:
        await repo.close()


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
