from pathlib import Path

from contextlib import closing

import pytest

from core.db.repo import connect
from core.settings import COURSES_DIR, DATABASE, MODELS_DIR, import_settings, search_settings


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


def test_unprovisioned_whisper_setting_falls_back_without_changing_data(tmp_path):
    with closing(connect(tmp_path / "test.db")) as db:
        db.execute("INSERT INTO settings VALUES ('whisper_model', 'small')")
        assert import_settings(db).whisper_model == "base"
        assert db.execute("SELECT value FROM settings WHERE key='whisper_model'").fetchone() == ("small",)


def test_retrieval_settings(tmp_path):
    with closing(connect(tmp_path / "settings.db")) as db:
        settings = search_settings(db)
        assert settings.retrieval_depth == 20
        assert (settings.rrf_k, settings.rerank_depth, settings.top_k) == (60, 20, 5)
        db.execute("INSERT INTO settings VALUES ('embedding_model', 'qllama/bge-m3:latest')")
        assert search_settings(db).embedding_model == "Xenova/bge-m3-int8"
        db.execute("INSERT INTO settings VALUES ('retrieval_depth', '3')")
        assert search_settings(db).retrieval_depth == 3
        db.execute("INSERT INTO settings VALUES ('batch_size', '0')")
        with pytest.raises(ValueError, match="positive"):
            search_settings(db)


def test_invalid_fusion_settings(tmp_path):
    with closing(connect(tmp_path / "settings.db")) as db:
        db.execute("INSERT INTO settings VALUES ('rrf_k', '0')")
        with pytest.raises(ValueError, match="positive"):
            search_settings(db)
        db.execute("UPDATE settings SET key='top_k', value='21' WHERE key='rrf_k'")
        with pytest.raises(ValueError, match="top_k"):
            search_settings(db)
