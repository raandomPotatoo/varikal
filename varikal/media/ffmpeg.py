"""Find an ffmpeg to use: the system's, or the one pip installed with the app."""

from __future__ import annotations

import functools
import shutil
import subprocess
import sys


@functools.lru_cache(maxsize=1)
def ffmpeg_path() -> str:
    found = shutil.which("ffmpeg")
    if found:
        return found
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def popen_flags() -> dict:
    """Stop a console window flashing up on Windows."""
    return {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([ffmpeg_path(), "-hide_banner", "-nostdin", "-y", *args],
                          capture_output=True, text=True, errors="replace", **popen_flags())
