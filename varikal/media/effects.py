"""Audio treatment. Preview and export run through exactly the same chain.

Pitch and tempo need the whole recording, so they are rendered ahead of time
by ``stretch``. Everything else is a live chain whose knobs respond at once.
"""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pedalboard as pb
from pedalboard.io import StreamResampler

from ..core.model import AudioFx
from .audio import RATE

PRESETS: dict[str, dict] = {
    "Original": {},
    "Slowed and reverb": dict(tempo=0.85, pitch=-2.0, reverb=0.35, reverb_size=0.8, bass=2.0, treble=-1.5),
    "Nightcore": dict(tempo=1.2, pitch=3.0, treble=2.0),
    "Clear vocals": dict(highpass=90.0, presence=3.0, comp_on=True, comp_threshold=-20.0, comp_makeup=3.0),
    "Clean recording": dict(denoise=0.6, rumble=0.5, deess=0.4),
    "Studio voice": dict(denoise=0.5, rumble=0.5, deess=0.5, warmth=1.5, presence=2.5, air=2.0, comp_on=True,
                         comp_threshold=-22.0, comp_makeup=4.0, reverb=0.08, reverb_size=0.4),
    "Karaoke stage": dict(denoise=0.4, rumble=0.5, deess=0.4, presence=2.0, comp_on=True, comp_threshold=-24.0,
                          comp_ratio=4.0, comp_makeup=5.0, reverb=0.28, reverb_size=0.7, echo=0.14, echo_time=0.28, double=0.25),
    "Loud for phones": dict(highpass=60.0, comp_on=True, comp_threshold=-22.0, comp_ratio=4.0,
                            comp_makeup=6.0, presence=2.0),
    "Concert hall": dict(reverb=0.4, reverb_size=0.92, reverb_damping=0.35, echo=0.08, echo_time=0.22),
    "Lo-fi": dict(highpass=180.0, treble=-10.0, presence=-2.0, comp_on=True, comp_ratio=5.0,
                  pitch=-0.5, tempo=0.95),
}


def baked(fx: AudioFx) -> tuple:
    """The settings that need the whole recording. Everything else can change while it plays."""
    return (fx.tempo, fx.pitch, fx.character, fx.denoise, fx.deess) if fx.enabled else (1.0, 0.0, 0.0, 0.0, 0.0)


def stretch(audio: np.ndarray, fx: AudioFx, rate: int = RATE) -> np.ndarray:
    """Clean the sound, then apply tempo and pitch. Pitch does not change length; tempo does."""
    if not fx.enabled:
        return audio
    if fx.denoise or fx.deess:
        audio = clean(audio, fx.denoise, fx.deess, rate)
    if abs(fx.tempo - 1) < 1e-6 and not fx.pitch and not fx.character:
        return audio
    faster = 1.0
    if fx.character:
        # Played faster, everything moves up. Moving only the notes back leaves the body of the voice changed.
        faster = 2 ** (fx.character / 12)
        change = StreamResampler(rate, rate / faster, len(audio))
        audio = np.concatenate([change.process(audio), change.process(None)], axis=1)
    return pb.time_stretch(audio, rate, stretch_factor=fx.tempo / faster, pitch_shift_in_semitones=fx.pitch - fx.character)


# --- cleaning --------------------------------------------------------------
_N, _HOP = 2048, 512
_WINDOW = np.sqrt(np.hanning(_N + 1)[:-1]).astype(np.float32)


def _spectra(audio: np.ndarray, first: int, count: int) -> np.ndarray:
    """Spectra of ``count`` overlapping windows, starting with window number ``first``."""
    part = audio[:, first * _HOP:(first + count - 1) * _HOP + _N]
    return np.fft.rfft(np.lib.stride_tricks.sliding_window_view(part, _N, axis=1)[:, ::_HOP] * _WINDOW, axis=2).astype(np.complex64)


def _noise_floor(audio: np.ndarray, frames: int) -> np.ndarray:
    """How loud each frequency is in the quietest moments."""
    quiet = []
    for at in np.unique(np.linspace(0, max(0, frames - 8), 700).astype(int)):
        power = (np.abs(_spectra(audio, at, min(8, frames - at))) ** 2).mean(axis=(0, 1))
        if power.sum() > 1e-6:                  # digital silence says nothing about the noise
            quiet.append(power)
    if not quiet:
        return np.zeros(_N // 2 + 1, np.float32)
    return np.percentile(np.array(quiet), 10, axis=0).astype(np.float32) * 1.3


def _smooth(x: np.ndarray, n: int, axis: int) -> np.ndarray:
    """A running average over ``n`` neighbours."""
    pad = [(0, 0)] * x.ndim
    pad[axis] = (n // 2 + 1, n // 2)
    total = np.cumsum(np.pad(x, pad, mode="edge"), axis=axis, dtype=np.float64)
    hi, lo = [slice(None)] * x.ndim, [slice(None)] * x.ndim
    hi[axis], lo[axis] = slice(n, None), slice(None, -n)
    return ((total[tuple(hi)] - total[tuple(lo)]) / n).astype(np.float32)


def clean(audio: np.ndarray, denoise: float, deess: float, rate: int = RATE) -> np.ndarray:
    """Turn down steady noise, and sharp s sounds, in the moments and at the pitches where they are.

    Both channels get the same treatment, so the stereo picture does not wander.
    """
    n = audio.shape[1]
    padded = np.pad(audio, ((0, 0), (_N, 2 * _N)))
    frames = (padded.shape[1] - _N) // _HOP + 1
    out = np.zeros_like(padded)
    noise = _noise_floor(padded, frames) if denoise else None
    hz = np.fft.rfftfreq(_N, 1 / rate)
    sharp, body = (hz >= 5000) & (hz <= 11000), (hz >= 300) & (hz <= 4000)
    around, block = 6, 1200             # windows of context, so the blocks join without a seam
    for a in range(0, frames, block):
        b = min(frames, a + block)
        lo, hi = max(0, a - around), min(frames, b + around)
        spec = _spectra(padded, lo, hi - lo)
        power = (np.abs(spec) ** 2).mean(axis=0)
        gain = np.ones_like(power)
        if noise is not None:
            heard = _smooth(power, 5, 0)
            keep = np.sqrt(np.clip(1 - (1.2 + 3 * denoise) * noise / np.maximum(heard, 1e-12), 0, 1))
            gain = np.maximum(_smooth(_smooth(keep, 3, 0), 5, 1), 10 ** (-(6 + 24 * denoise) / 20))
        if deess:
            over = 10 * np.log10((power[:, sharp].sum(1) + 1e-9) / (power[:, body].sum(1) + 1e-9)) + 4
            down = _smooth(np.clip(over * 1.2, 0, 16) * deess, 3, 0)
            gain[:, sharp] *= (10 ** (-down / 20))[:, None]
        waves = np.fft.irfft(spec * gain, _N, axis=2).astype(np.float32)[:, a - lo:b - lo] * _WINDOW / 2
        for k in range(4):              # every fourth window lies end to end with the next
            row = waves[:, k::4]
            at = (a + k) * _HOP
            out[:, at:at + row.shape[1] * _N] += row.reshape(len(out), -1)
    return out[:, _N:_N + n]


def limiter(ceiling: float = -1.0) -> pb.Compressor:
    """Holds peaks down. Not ``pb.Limiter``, which also makes everything about 5 dB louder."""
    return pb.Compressor(ceiling, ratio=60, attack_ms=0.05, release_ms=100)


def build_chain(fx: AudioFx) -> pb.Pedalboard:
    plugins: list = []
    if not fx.enabled:
        return pb.Pedalboard(plugins)
    if fx.rumble:
        plugins += [pb.HighpassFilter(25 + 85 * fx.rumble) for _ in range(4)]
    if fx.hum:
        plugins += [pb.PeakFilter(fx.hum * k, -30 if k < 4 else -18, 14 * k ** 0.5) for k in range(1, 7)]
    if fx.gate:
        plugins.append(pb.NoiseGate(-70 + 45 * fx.gate, 6, 2, 180))
    if fx.highpass > 20:
        plugins.append(pb.HighpassFilter(fx.highpass))
    if fx.bass:
        plugins.append(pb.LowShelfFilter(120, fx.bass))
    if fx.warmth:
        plugins.append(pb.PeakFilter(250, fx.warmth, 0.8))
    if fx.presence:
        plugins.append(pb.PeakFilter(3000, fx.presence, 0.9))
    if fx.treble:
        plugins.append(pb.HighShelfFilter(8000, fx.treble))
    if fx.air:
        plugins.append(pb.HighShelfFilter(12000, fx.air))
    if fx.drive:
        plugins += [pb.Distortion(24 * fx.drive), pb.Gain(-13 * fx.drive)]
    if fx.comp_on:
        plugins.append(pb.Compressor(fx.comp_threshold, fx.comp_ratio, fx.comp_attack, fx.comp_release))
        if fx.comp_makeup:
            plugins.append(pb.Gain(fx.comp_makeup))
    if fx.double:
        plugins.append(pb.Chorus(rate_hz=0.7, depth=0.12, centre_delay_ms=17, feedback=0.0, mix=0.5 * fx.double))
    if fx.echo:
        plugins.append(pb.Delay(fx.echo_time, fx.echo_feedback, fx.echo))
    if fx.reverb:
        # Keep the voice present: the dry level falls more slowly than wet rises.
        plugins.append(pb.Reverb(room_size=fx.reverb_size, damping=fx.reverb_damping,
                                 wet_level=fx.reverb, dry_level=1 - fx.reverb * 0.5, width=1.0))
    if fx.gain:
        plugins.append(pb.Gain(fx.gain))
    if fx.limiter and plugins:
        plugins.append(limiter())
    return pb.Pedalboard(plugins)


def render(audio: np.ndarray, fx: AudioFx, rate: int = RATE) -> np.ndarray:
    """The finished soundtrack, as it will be exported."""
    if fx.is_neutral():
        return audio
    out = build_chain(fx)(stretch(audio, fx, rate), rate)
    return np.clip(out, -1.0, 1.0)


def treat(audio: np.ndarray, fx: AudioFx, rate: int = RATE) -> np.ndarray:
    """One sound with its own settings, before it is mixed with the others. Its length never changes."""
    fx = replace(fx, tempo=1.0)
    if fx.is_neutral():
        return audio
    out, n = build_chain(fx)(stretch(audio, fx, rate), rate), audio.shape[1]
    return np.pad(out, ((0, 0), (0, max(0, n - out.shape[1]))))[:, :n]
