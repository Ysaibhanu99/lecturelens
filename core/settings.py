"""Development storage paths, independent of the shell's working directory."""

from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DATABASE = DATA_DIR / "lecturelens.db"
COURSES_DIR = DATA_DIR / "courses"
MODELS_DIR = DATA_DIR / "models"
