from pathlib import Path

from core.settings import COURSES_DIR, DATABASE, MODELS_DIR


def test_development_storage_stays_in_data():
    data = Path(__file__).resolve().parents[1] / "data"
    assert DATABASE.parent == COURSES_DIR.parent == MODELS_DIR.parent == data
