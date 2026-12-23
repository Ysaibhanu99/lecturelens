"""English speech recognition with locally cached Whisper weights only."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from core.models import WHISPER_FILES, verified
from core.settings import ImportSettings, MODELS_DIR

if TYPE_CHECKING:
    from faster_whisper import WhisperModel


def load_model(name: str) -> "WhisperModel":
    """Check for the tokenizer too, since Whisper can otherwise fetch it separately."""
    from faster_whisper import WhisperModel
    from faster_whisper.utils import download_model

    folder = MODELS_DIR / "whisper-base"
    if name != "base" or not all(verified(folder / f, spec) for f, spec in WHISPER_FILES.items()):
        try:
            folder = Path(download_model(name, local_files_only=True))
        except OSError as exc:
            raise ValueError(f"Whisper {name} is missing. Retry setup or choose an installed model.") from exc
    if not all((folder / file).is_file() for file in ("tokenizer.json", "model.bin", "config.json")):
        raise ValueError(f"Whisper {name} cache is incomplete")
    return WhisperModel(str(folder), device="cpu", compute_type="int8", local_files_only=True)


def transcribe(video: Path, duration: float, settings: ImportSettings,
               progress: Callable[[float], None]) -> list[dict]:
    """Reuse a complete transcript for this immutable source and model."""
    target = video.with_name(f"transcript.{settings.whisper_model}.json")
    if target.exists():
        return json.loads(target.read_text(encoding="utf-8"))

    model = load_model(settings.whisper_model)
    segments, _ = model.transcribe(str(video), language="en", vad_filter=True)
    phrases = []
    for segment in segments:
        # Decoded audio padding can extend past the playable video.
        start = round(segment.start, 1)
        end = round(min(segment.end, duration), 1)
        text = segment.text.strip()
        if text:
            phrases.append({"start": start, "end": end, "text": text})
        progress(min(1.0, segment.end / duration))
    if not phrases:
        raise ValueError("No speech detected in video")
    temp = target.with_suffix(".tmp")
    temp.write_text(json.dumps(phrases, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(target)
    return phrases
