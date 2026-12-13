from pathlib import Path

from contextlib import closing

import pytest

from core.db.repo import connect
from core.settings import COURSES_DIR, DATABASE, MODELS_DIR, import_settings


def test_development_storage_stays_in_data():
    data = Path(__file__).resolve().parents[1] / "data"
    assert DATABASE.parent == COURSES_DIR.parent == MODELS_DIR.parent == data


def test_import_settings_validate_overrides(tmp_path):
    with closing(connect(tmp_path / "test.db")) as db:
        assert import_settings(db).whisper_model == "base"
        db.execute("INSERT INTO settings VALUES ('max_chars', '800')")
        assert import_settings(db).max_chars == 800
        db.execute("INSERT INTO settings VALUES ('overlap_seconds', '30')")
        with pytest.raises(ValueError, match="overlap"):
            import_settings(db)
