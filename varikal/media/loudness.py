"""How loud a track is to the ear, and bringing it to a target without clipping."""

from __future__ import annotations

import re
import subprocess

import numpy as np
import pedalboard as pb

from .audio import RATE
from .effects import limiter
from .ffmpeg import ffmpeg_path, popen_flags

YOUTUBE = -14.0      # LUFS; YouTube turns louder uploads down to about this


def measure(sound: np.ndarray, rate: int = RATE) -> float | None:
    """Integrated loudness in LUFS (EBU R128), or None for silence."""
    r = subprocess.run([ffmpeg_path(), "-hide_banner", "-nostats", "-f", "f32le", "-ar", str(rate), "-ac", "2",
                        "-i", "pipe:0", "-af", "ebur128", "-f", "null", "-"],
                       input=np.ascontiguousarray(sound.T, "<f4").tobytes(), capture_output=True, **popen_flags())
    found = re.findall(rb"I:\s+(-?[\d.]+) LUFS", r.stderr)
    level = float(found[-1]) if found else -70.0
    return level if level > -69 else None


def bring_to(sound: np.ndarray, target: float, rate: int = RATE) -> np.ndarray:
    now = measure(sound, rate)
    if now is None or abs(now - target) < 0.3:
        return sound
    # Lifting a quiet song by a lot would only lift its noise.
    gain = min(12.0, target - now)
    return np.clip(pb.Pedalboard([pb.Gain(gain), limiter(-1.5)])(sound, rate), -0.89, 0.89)
