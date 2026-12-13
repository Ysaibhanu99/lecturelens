"""Prepare local storage before the first course import."""

from core.db.repo import connect
from core.settings import COURSES_DIR, DATABASE, MODELS_DIR


def main() -> None:
    """Create the development folders and initialize an empty database."""
    for folder in (COURSES_DIR, MODELS_DIR):
        folder.mkdir(parents=True, exist_ok=True)
    connect(DATABASE).close()
    print(f"LectureLens storage ready at {DATABASE}")


if __name__ == "__main__":
    main()
