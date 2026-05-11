from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from mira.config import get_settings
from mira.course.package_export import CoursePackageExporter
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Export a course run as a reusable ZIP package.")
    parser.add_argument("--course-run", required=True, help="Course run slug")
    parser.add_argument("--out", required=True, help="Output .zip path")
    return parser


async def run(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    repo = SqliteRepository(settings.db_path)
    await repo.connect()
    try:
        exporter = CoursePackageExporter(
            course_repo=CourseRepository(repo._conn),
            exercise_repo=ExerciseRepository(repo._conn),
        )
        package = await exporter.build_package(args.course_run)
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(package)
        print(f"wrote {out} ({len(package)} bytes)")
        return 0
    except ValueError as exc:
        print(str(exc))
        return 1
    finally:
        await repo.close()


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
