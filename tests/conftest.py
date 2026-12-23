import os
import subprocess

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from varikal.media.ffmpeg import ffmpeg_path


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    monkeypatch.setenv("VARIKAL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("VARIKAL_PROJECTS", str(tmp_path / "projects"))


@pytest.fixture(scope="session")
def app():
    from PySide6.QtWidgets import QApplication

    from varikal.render.fonts import load_fonts
    a = QApplication.instance() or QApplication([])
    load_fonts()
    return a


@pytest.fixture(scope="session")
def make_video(tmp_path_factory):
    def make(name="v.mp4", size="360x640", secs=3, extra=(), pix="yuv420p", codec=("libx264", "-crf", "16")):
        out = tmp_path_factory.mktemp("media") / name
        subprocess.run([ffmpeg_path(), "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", f"testsrc2=s={size}:r=30:d={secs}",
                        "-f", "lavfi", "-i", f"sine=440:d={secs}:r=48000", "-pix_fmt", pix,
                        "-c:v", *codec, "-c:a", "aac", "-shortest", *extra, str(out)], check=True)
        return out
    return make
