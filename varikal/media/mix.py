"""Puts the sound clips together, and works out how far apart two recordings are."""

from __future__ import annotations

import numpy as np

from ..core.model import Project
from . import audio
from .audio import RATE


def mix(clips: list[tuple[np.ndarray, float, float]], length: float) -> np.ndarray | None:
    """One stereo track from ``(samples, offset in seconds, gain in dB)`` clips."""
    if not clips:
        return None
    if len(clips) == 1 and not clips[0][1] and not clips[0][2]:
        return clips[0][0]                  # nothing to do, so avoid a copy of the whole song
    out = np.zeros((2, max(1, round(length * RATE))), np.float32)
    for data, offset, gain in clips:
        at = round(offset * RATE)
        a, b = max(0, at), min(out.shape[1], at + data.shape[1])
        if b > a:
            out[:, a:b] += data[:, a - at:b - at] * np.float32(10 ** (gain / 20))
    return out


def project_sound(p: Project, info) -> np.ndarray | None:
    """Everything that is not muted, on the project's clock, before effects."""
    return mix([(audio.load(p.file_of(s)), s.offset, s.gain) for s in p.heard()
                if s.path or info.has_audio], p.length(info))


def _strikes(mono: np.ndarray, step: int) -> np.ndarray:
    """How sharply the loudness rises, 100 times a second. Survives different microphones."""
    n = len(mono) // step
    if n < 2:
        return np.zeros(2, np.float32)
    level = np.log1p(200 * np.sqrt((mono[:n * step].reshape(n, step) ** 2).mean(axis=1)))
    rise = np.maximum(0, np.diff(level, prepend=level[:1]))
    return rise - rise.mean()


def find_offset(reference: np.ndarray, other: np.ndarray, rate: int = audio.SPEECH_RATE) -> tuple[float, float]:
    """Seconds to add to ``other`` so it lines up with ``reference``, and how sure that is (0..1).

    Coarse first on loudness, which any two recordings of one performance
    share, then to the sample on the sound itself around that spot.
    """
    step = rate // 100
    a, b = _strikes(reference, step), _strikes(other, step)
    n = 1 << (len(a) + len(b)).bit_length()
    corr = np.fft.irfft(np.fft.rfft(a, n) * np.conj(np.fft.rfft(b, n)), n)
    lags = np.concatenate([np.arange(0, len(a)), np.arange(-len(b) + 1, 0)])
    score = corr[lags]
    best = int(np.argmax(score))
    lag = int(lags[best])
    sure = float(score[best] / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-9))

    # A ten-second stretch from the shared part is enough for the fine step.
    lo, hi = max(0, lag * step), min(len(reference), lag * step + len(other))
    mid, half = (lo + hi) // 2, min((hi - lo) // 2, 5 * rate)
    x = reference[max(0, mid - half):mid + half]
    y = other[max(0, mid - half - lag * step):mid + half - lag * step]
    m = min(len(x), len(y))
    if m > rate:
        x, y = x[:m] - x[:m].mean(), y[:m] - y[:m].mean()
        n = 1 << (2 * m).bit_length()
        fine = np.fft.irfft(np.fft.rfft(x, n) * np.conj(np.fft.rfft(y, n)), n)
        reach = 2 * step
        near = np.concatenate([fine[-reach:], fine[:reach + 1]])
        k = int(np.argmax(near))
        if near[k] / (np.linalg.norm(x) * np.linalg.norm(y) + 1e-9) > 0.2:
            return (lag * step + k - reach) / rate, max(sure, 0.9)
    return lag * step / rate, sure
