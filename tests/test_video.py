import shutil
import subprocess

import pytest

from core.ingest.video import prepare_video

pytestmark = pytest.mark.skipif(not (shutil.which("ffmpeg") and shutil.which("ffprobe")),
                                reason="FFmpeg tools required for media integration")


def test_avi_conversion_and_mp4_passthrough(tmp_path):
    path = tmp_path / "my video.avi"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=64x64",
                    "-f", "lavfi", "-i", "sine", "-t", "1", "-c:v", "mpeg4",
                    "-c:a", "pcm_s16le", str(path)], check=True)
    original = path.read_bytes()
    playable, duration = prepare_video(path)
    assert playable == tmp_path / "playback.mp4"
    assert path.read_bytes() == original
    assert duration == pytest.approx(1, abs=0.1)
    assert prepare_video(playable)[0] == playable
    fake = tmp_path / "wrong.mp4"
    fake.write_bytes(original)
    with pytest.raises(ValueError):
        prepare_video(fake)
