"""Validate real media streams and produce a local MP4 when necessary."""

import json
import math
from pathlib import Path
import subprocess


FORMATS = {".mp4": "mov", ".mov": "mov", ".avi": "avi", ".mkv": "matroska", ".webm": "matroska"}


def prepare_video(original: Path) -> tuple[Path, float]:
    """Restrict FFmpeg input to the expected local container and require audio."""
    options = ["-v", "error", "-protocol_whitelist", "file", "-f", FORMATS[original.suffix]]
    probe = subprocess.run(
        ["ffprobe", *options, "-show_entries", "stream=codec_type,codec_name,pix_fmt:format=duration",
         "-of", "json", str(original)], capture_output=True, timeout=60,
    )
    if probe.returncode:
        raise ValueError("Invalid video or file content does not match its extension")
    info = json.loads(probe.stdout)
    streams = info.get("streams", [])
    video = next((s for s in streams if s["codec_type"] == "video"), None)
    audio = next((s for s in streams if s["codec_type"] == "audio"), None)
    if not video or not audio:
        raise ValueError("Video must contain video and audio tracks")
    duration = float(info["format"].get("duration", 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Video duration is missing or invalid")
    if (original.suffix == ".mp4" and video.get("codec_name") == "h264"
            and video.get("pix_fmt") == "yuv420p" and audio.get("codec_name") == "aac"):
        return original, duration

    playable = original.with_name("playback.mp4")
    if not playable.exists():
        temp = original.with_name("playback.partial.mp4")
        try:
            subprocess.run(
                ["ffmpeg", "-nostdin", "-y", *options, "-i", str(original),
                 "-map", "0:v:0", "-map", "0:a:0", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                 "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-c:a", "aac", "-movflags", "+faststart",
                 str(temp)], check=True,
            )
            temp.replace(playable)
        finally:
            temp.unlink(missing_ok=True)
    return playable, duration
