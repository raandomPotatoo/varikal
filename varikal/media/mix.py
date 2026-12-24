"""Puts the sound clips together, and works out how far apart two recordings are."""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path

import numpy as np
import soundfile as sf

from ..core.model import Project, Sound
from . import audio
from .audio import RATE
from .pieces import info_of


SOFTEN = 0.004       # seconds; a cut in the middle of a sound wave would click without it


def _whole(s: Sound, data: np.ndarray) -> bool:
    return s.begin < 1e-4 and s.end * RATE > data.shape[1] - 0.1 * RATE and not (s.fade_in or s.fade_out)


def mix(pieces: list[Sound], files: dict[str, np.ndarray], length: float, file_of) -> np.ndarray | None:
    """One stereo track from sound pieces. ``files`` holds the decoded sound of each path."""
    pieces = [s for s in pieces if file_of(s) in files]
    if not pieces:
        return None
    if len(pieces) == 1 and not pieces[0].offset and not pieces[0].gain and _whole(pieces[0], files[file_of(pieces[0])]):
        return files[file_of(pieces[0])]    # nothing to do, so avoid a copy of the whole song
    out = np.zeros((2, max(1, round(length * RATE))), np.float32)
    for s in pieces:
        data = files[file_of(s)]
        first, at = round(s.begin * RATE), round(s.offset * RATE)
        part = data[:, first:max(first, min(data.shape[1], round(s.end * RATE)))]
        n = part.shape[1]
        a, b = max(0, at), min(out.shape[1], at + n)
        if b <= a:
            continue
        # Where a cut piece carries on seamlessly from its neighbour, nothing may be softened.
        joins = lambda x, y: x.track == y.track and file_of(x) == file_of(y) and abs(x.stop - y.offset) < 1e-4 and abs(x.end - y.begin) < 1e-4
        rise = s.fade_in or (SOFTEN if s.begin > 1e-4 and not any(joins(o, s) for o in pieces) else 0)
        fall = s.fade_out or (SOFTEN if first + n < data.shape[1] - 0.1 * RATE and not any(joins(s, o) for o in pieces) else 0)
        level = np.float32(10 ** (s.gain / 20))
        if rise or fall:
            curve = np.full(n, level, np.float32)
            for k, side in ((min(n, round(rise * RATE)), slice(None)), (min(n, round(fall * RATE)), slice(None, None, -1))):
                if k:
                    curve[side][:k] *= np.linspace(0, 1, k, endpoint=False, dtype=np.float32)
            out[:, a:b] += part[:, a - at:b - at] * curve[a - at:b - at]
        else:
            out[:, a:b] += part[:, a - at:b - at] * level
    return out


def _load(p: Project, pieces: list[Sound]) -> dict[str, np.ndarray]:
    return {f: audio.load(f) for f in {p.file_of(s) for s in pieces if s.path or info_of(p.video).has_audio}}


def project_sound(p: Project, info) -> np.ndarray | None:
    """Everything that is not muted, on the project's clock, before effects."""
    return mix(p.heard(), _load(p, p.heard()), p.length(info), p.file_of)


def sung_file(p: Project) -> tuple[str, float]:
    """The file to listen to for lyrics, and what to add to its times to get the project's clock.

    An uncut sound is used as it is, so earlier work on it is reused. A cut one
    is first written out the way it plays now, next to the project, where
    ffmpeg can always read it.
    """
    s = p.sung()
    if s is None:
        return p.video, 0.0
    lane = p.tracks()[s.track]
    if len(lane) == 1:
        return p.file_of(s), s.offset - s.begin
    key = hashlib.sha1(repr([(p.file_of(x), round(x.offset, 4), round(x.begin, 4), round(x.end, 4)) for x in lane]).encode()).hexdigest()[:10]
    folder = Path(p.path or p.video).parent
    out = folder / f".edited sound {key}.wav"
    if not out.exists():
        for old in folder.glob(".edited sound *.wav"):
            old.unlink(missing_ok=True)
        plain = [replace(x, gain=0.0, fade_in=0.0, fade_out=0.0) for x in lane]
        sound = mix(plain, _load(p, plain), max(x.stop for x in lane), p.file_of)
        sf.write(out, sound.T, RATE, subtype="PCM_16")
    return str(out), 0.0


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
