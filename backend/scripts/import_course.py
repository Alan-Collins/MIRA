from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from mira.config import get_settings
from mira.course.package_import import CoursePackageImporter, ImportOptions
from mira.storage.course_repository import CourseRepository
from mira.storage.exercise_repository import ExerciseRepository
from mira.storage.sqlite import SqliteRepository


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Preview or import a course ZIP package.")
    parser.add_argument("--package", required=True, help="Package .zip path")
    parser.add_argument("--preview", action="store_true", help="Preview without writing records")
    parser.add_argument("--target-slug", help="New course run/template slug")
    parser.add_argument("--target-title", help="New course run/template title")
    parser.add_argument("--mode", default="fresh_run", choices=["fresh_run", "fresh_template"])
    parser.add_argument("--module", action="append", dest="modules", help="Module slug to import; repeatable")
    parser.add_argument("--date-shift-days", type=int, default=0)
    return parser


async def run(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    settings = get_settings()
    repo = SqliteRepository(settings.db_path)
    await repo.connect()
    try:
        importer = CoursePackageImporter(
            course_repo=CourseRepository(repo._conn),
            exercise_repo=ExerciseRepository(repo._conn),
        )
        options = ImportOptions(
            mode=args.mode,
            target_slug=args.target_slug,
            target_title=args.target_title,
            selected_modules=args.modules,
            date_shift_days=args.date_shift_days,
        )
        package = Path(args.package).read_bytes()
        result = await (
            importer.preview(package, options) if args.preview else importer.execute(package, options)
        )
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result.get("valid") and not result.get("conflicts") else 1
    finally:
        await repo.close()


def main() -> None:
    raise SystemExit(asyncio.run(run()))


if __name__ == "__main__":
    main()
