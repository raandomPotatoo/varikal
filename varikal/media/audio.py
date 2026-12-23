"""Decode, cache and summarise audio."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import soundfile as sf

from ..core.paths import cache_dir_for
from .ffmpeg import pipe
from .probe import MediaError

RATE = 48_000
SPEECH_RATE = 16_000
PEAKS_PER_SECOND = 200


def extract(media: str | Path, rate: int = RATE, channels: int = 2) -> Path:
    """Decode a file's sound to a cached WAV that starts at the video's zero."""
    out = cache_dir_for(media) / f"audio_{rate}_{channels}.wav"
    if out.exists():
        return out
    tmp = out.with_name(f"{out.stem}.{os.getpid()}.part.wav")
    code, data, why = pipe(["-i", str(media), "-vn", "-map", "0:a:0", "-af", "aresample=async=1:first_pts=0",
                            "-ac", str(channels), "-ar", str(rate), "-c:a", "pcm_f32le", "-f", "f32le"])
    if code or not data:
        raise MediaError(f"Could not read the audio in {Path(media).name}.\n{why[-400:]}")
    sf.write(tmp, np.frombuffer(data, "<f4").reshape(-1, channels), rate, subtype="FLOAT")
    os.replace(tmp, out)
    return out


def load(media: str | Path, rate: int = RATE, channels: int = 2) -> np.ndarray:
    """float32 array of shape (channels, samples), or (samples,) for mono."""
    data, _ = sf.read(extract(media, rate, channels), dtype="float32", always_2d=True)
    return data[:, 0] if channels == 1 else np.ascontiguousarray(data.T)


def peaks(audio: np.ndarray, rate: int = RATE) -> np.ndarray:
    """Loudest absolute sample in each 1/200 s, scaled so the maximum is 1."""
    mono = np.abs(audio).max(axis=0) if audio.ndim == 2 else np.abs(audio)
    step = rate // PEAKS_PER_SECOND
    n = len(mono) // step
    if n == 0:
        return np.zeros(1, np.float32)
    p = mono[:n * step].reshape(n, step).max(axis=1)
    return p / max(1e-6, float(p.max()))
