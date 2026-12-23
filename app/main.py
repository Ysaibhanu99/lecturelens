"""Local course management and import commands for development."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
from subprocess import SubprocessError

from core.db import repo
from core.settings import COURSES_DIR, DATABASE, MODELS_DIR, search_settings


def main() -> None:
    """Initialize storage or run one local course command."""
    parser = argparse.ArgumentParser(description="LectureLens offline course tools")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("create").add_argument("name")
    commands.add_parser("list")
    commands.add_parser("serve")
    commands.add_parser("setup")
    for command in ("rename", "delete", "import", "status", "index", "search"):
        sub = commands.add_parser(command)
        sub.add_argument("course_id", type=int)
        if command == "rename":
            sub.add_argument("name")
        elif command == "import":
            sub.add_argument("files", type=Path, nargs="+")
        elif command == "search":
            sub.add_argument("question")
            sub.add_argument("--mode", choices=("semantic", "keyword", "hybrid", "reranked"),
                             required=True)
    args = parser.parse_args()
    for folder in (COURSES_DIR, MODELS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    try:
        if args.command == "setup":
            from core.ingest.importer import prepare_models

            repo.connect(DATABASE).close()
            prepare_models(DATABASE, lambda event: print(event["message"], flush=True))
            print("Local models ready.")
            return
        if args.command == "serve":
            from app.api import create_app

            create_app(DATABASE).run(host="127.0.0.1", port=5000, debug=False, use_reloader=False)
            return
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
            elif args.command == "index":
                from core.search.pipeline import build_index

                count = build_index(db, args.course_id,
                                    lambda n, total: print(f"Embedded {n}/{total}", flush=True))
                print(f"Indexed {count} passages for semantic and keyword search.")
            elif args.command == "search":
                from core.search.pipeline import search

                candidates = search(db, args.course_id, args.question, args.mode)
                if args.mode == "hybrid":
                    candidates = candidates[:search_settings(db).top_k]
                if args.mode == "reranked":
                    from core.search.gate import NOT_FOUND

                    print("Found" if candidates else NOT_FOUND)
                else:
                    print(f"{args.mode} candidates only. Relevance has not been verified.")
                    if not candidates:
                        print("No matching terms in this course.")
                for rank, score, passage in candidates:
                    location = (f"page {passage.page_no}" if passage.page_no is not None else
                                f"{_time(passage.start_sec)} - {_time(passage.end_sec)}")
                    print(f"\n{rank}. [C{passage.chunk_id}] {passage.file_name} | {location} | {score:.4f}")
                    print(passage.text)
    except (OSError, ValueError, sqlite3.Error, ImportError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


def _time(seconds: float) -> str:
    hours, rest = divmod(int(seconds), 3600)
    minutes, seconds = divmod(rest, 60)
    return (f"{hours}:" if hours else "") + f"{minutes:02}:{seconds:02}"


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
