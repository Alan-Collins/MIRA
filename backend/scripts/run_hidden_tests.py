from __future__ import annotations

import argparse
import asyncio

from mira.config import get_settings
from mira.execution.docker_runner import DockerCodeRunner
from mira.execution.hidden_tests import (
    HiddenTestExecutor,
    HiddenTestRequest,
    format_hidden_test_result,
)
from mira.storage.evidence_repository import EvidenceRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run pair-coding hidden tests for a conversation."
    )
    parser.add_argument("--conv-id", required=True, help="Conversation ID")
    return parser


async def run(argv: list[str] | None = None, *, runner=None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    repo = SqliteRepository(settings.db_path)
    await repo.connect()
    owns_runner = runner is None
    code_runner = runner
    try:
        session = await repo.get_session(args.conv_id)
        if session is None:
            print(f"conversation not found: {args.conv_id}")
            return 1
        if session.kind != "pair_coder":
            print(f"conversation is not a pair-coder session: {session.kind}")
            return 1
        if session.exercise_id is None:
            print("conversation has no exercise")
            return 1

        exercise_repo = ExerciseRepository(repo._conn)
        exercise = await exercise_repo.get(session.exercise_id)
        if exercise is None:
            print(f"exercise not found: {session.exercise_id}")
            return 1
        if not exercise.hidden_tests:
            print("exercise has no hidden tests")
            return 1

        snapshot = await repo.get_code_snapshot(args.conv_id)
        code = snapshot[1] if snapshot is not None else (exercise.starter_code or "")
        language = exercise.hidden_test_language or exercise.starter_code_language or "python"
        if not code.strip():
            print("conversation has no code snapshot or starter code to test")
            return 1

        if code_runner is None:
            code_runner = DockerCodeRunner(
                image=settings.docker_runner_image,
                docker_host=settings.docker_host,
                pool_size=settings.docker_pool_size,
                queue_max=settings.docker_queue_max,
                queue_timeout=settings.docker_queue_timeout,
            )
            await code_runner.start()

        executor = HiddenTestExecutor(
            runner=code_runner,
            evidence_repo=EvidenceRepository(repo._conn),
        )
        run_record = await executor.run(
            HiddenTestRequest(
                conv_id=args.conv_id,
                exercise_id=exercise.id,
                user_id=session.user_id,
                code_snapshot=code,
                test_code=exercise.hidden_tests,
                language=language,
            )
        )
        print(format_hidden_test_result(run_record))
        print(f"\nPersisted hidden test run: {run_record.run_uid}")
        return 0 if run_record.status == "passed" else 2
    finally:
        if owns_runner and code_runner is not None:
            await code_runner.stop()
        await repo.close()


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
