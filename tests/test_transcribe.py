import json
from types import SimpleNamespace

import pytest

from core.ingest.transcribe import load_model, transcribe
from core.settings import ImportSettings


def test_local_transcript_is_reusable(monkeypatch, tmp_path):
    calls = []
    progress = []
    video = tmp_path / "demo.mp4"

    def recognize(path, language, vad_filter):
        calls.append((path, language, vad_filter))
        return [SimpleNamespace(start=1.11, end=2.29, text="  Hello! ")], SimpleNamespace(duration=4)

    monkeypatch.setattr("core.ingest.transcribe.load_model",
                        lambda name: SimpleNamespace(transcribe=recognize))
    for _ in range(2):
        rows = transcribe(video, 4, ImportSettings(), progress.append)
        assert rows == [{"start": 1.1, "end": 2.3, "text": "Hello!"}]
    assert json.loads((tmp_path / "transcript.base.json").read_text(encoding="utf-8")) == rows
    assert calls == [(str(video), "en", True)]
    assert progress == [2.29 / 4]


def test_silent_video_has_no_cache(monkeypatch, tmp_path):
    model = SimpleNamespace(transcribe=lambda *a, **kw: ([], None))
    monkeypatch.setattr("core.ingest.transcribe.load_model", lambda name: model)
    with pytest.raises(ValueError, match="No speech"):
        transcribe(tmp_path / "silent.mp4", 5, ImportSettings(), print)
    assert not list(tmp_path.iterdir())


def test_missing_whisper_model_explains_setup(monkeypatch, tmp_path):
    monkeypatch.setattr("core.ingest.transcribe.MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr("faster_whisper.utils.download_model",
                        lambda *a, **kw: (_ for _ in ()).throw(OSError("offline")))
    with pytest.raises(ValueError, match="Retry setup"):
        load_model("base")


def test_audio_padding_cannot_extend_a_citation(monkeypatch, tmp_path):
    segment = SimpleNamespace(start=10.2, end=14.2, text="Final words.")
    model = SimpleNamespace(transcribe=lambda *a, **kw: ([segment], None))
    monkeypatch.setattr("core.ingest.transcribe.load_model", lambda name: model)
    rows = transcribe(tmp_path / "clip.mp4", 14.041, ImportSettings(), print)
    assert rows[0]["end"] == 14.0
