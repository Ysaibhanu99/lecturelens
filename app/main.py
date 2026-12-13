"""Local course management and import commands for development."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from subprocess import SubprocessError

from core.db import repo
from core.settings import COURSES_DIR, DATABASE, MODELS_DIR


def main() -> None:
    """Initialize storage or run one local course command."""
    parser = argparse.ArgumentParser(description="LectureLens offline course tools")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("create").add_argument("name")
    commands.add_parser("list")
    for command in ("rename", "delete", "import", "status"):
        sub = commands.add_parser(command)
        sub.add_argument("course_id", type=int)
        if command == "rename":
            sub.add_argument("name")
        elif command == "import":
            sub.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    for folder in (COURSES_DIR, MODELS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    try:
        with closing(repo.connect(DATABASE)) as db:
            if args.command is None:
                print(f"LectureLens storage ready at {DATABASE}")
            elif args.command == "create":
                print("Created course", repo.create_course(db, args.name))
            elif args.command == "list":
                for row in db.execute("SELECT course_id, name FROM courses ORDER BY course_id"):
                    print(*row)
            elif args.command == "rename":
                repo.rename_course(db, args.course_id, args.name)
            elif args.command == "delete":
                repo.course_folder(db, args.course_id)
                reply = input(f"Delete course {args.course_id} and all its managed files? [y/N] ")
                if reply.strip().lower() == "y":
                    repo.delete_course(db, args.course_id, confirmed=True)
            elif args.command == "status":
                repo.course_folder(db, args.course_id)
                for source, name, state, progress, count, error in db.execute(
                    """SELECT s.source_id, s.file_name, s.status, s.progress, count(c.chunk_id),
                              s.error_message FROM sources s LEFT JOIN chunks c USING(source_id)
                       WHERE s.course_id=? GROUP BY s.source_id ORDER BY s.source_id""",
                    (args.course_id,),
                ):
                    print(source, name, state, f"{progress:.0%}", count, "chunks", error or "")
            elif args.command == "import":
                repo.course_folder(db, args.course_id)
                _import_files(args.course_id, args.files)
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"{error}\n")


def _import_files(course_id: int, files: list[Path]) -> None:
    from core.ingest.importer import submit_import

    failed = False
    for path in files:
        print(f"Importing {path.name}", flush=True)
        try:
            source_id, duplicate = submit_import(DATABASE, course_id, path).result()
            print("Skipped duplicate" if duplicate else "Ready", source_id)
        except (OSError, ValueError, RuntimeError, sqlite3.Error, SubprocessError) as error:
            print(f"Failed {path.name} - {error}")
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
