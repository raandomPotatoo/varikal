"""Audio treatment. Preview and export run through exactly the same chain.

Pitch and tempo need the whole recording, so they are rendered ahead of time
by ``stretch``. Everything else is a live chain whose knobs respond at once.
"""

from __future__ import annotations

import numpy as np
import pedalboard as pb

from ..core.model import AudioFx
from .audio import RATE

PRESETS: dict[str, dict] = {
    "Original": {},
    "Slowed and reverb": dict(tempo=0.85, pitch=-2.0, reverb=0.35, reverb_size=0.8, bass=2.0, treble=-1.5),
    "Nightcore": dict(tempo=1.2, pitch=3.0, treble=2.0),
    "Clear vocals": dict(highpass=90.0, presence=3.0, comp_on=True, comp_threshold=-20.0, comp_makeup=3.0),
    "Loud for phones": dict(highpass=60.0, comp_on=True, comp_threshold=-22.0, comp_ratio=4.0,
                            comp_makeup=6.0, presence=2.0),
    "Concert hall": dict(reverb=0.4, reverb_size=0.92, reverb_damping=0.35, echo=0.08, echo_time=0.22),
    "Lo-fi": dict(highpass=180.0, treble=-10.0, presence=-2.0, comp_on=True, comp_ratio=5.0,
                  pitch=-0.5, tempo=0.95),
}


def stretch(audio: np.ndarray, fx: AudioFx, rate: int = RATE) -> np.ndarray:
    """Apply tempo and pitch. Pitch does not change length; tempo does."""
    if not fx.enabled or (abs(fx.tempo - 1) < 1e-6 and not fx.pitch):
        return audio
    return pb.time_stretch(audio, rate, stretch_factor=fx.tempo, pitch_shift_in_semitones=fx.pitch)


def limiter(ceiling: float = -1.0) -> pb.Compressor:
    """Holds peaks down. Not ``pb.Limiter``, which also makes everything about 5 dB louder."""
    return pb.Compressor(ceiling, ratio=60, attack_ms=0.05, release_ms=100)


def build_chain(fx: AudioFx) -> pb.Pedalboard:
    plugins: list = []
    if not fx.enabled:
        return pb.Pedalboard(plugins)
    if fx.highpass > 20:
        plugins.append(pb.HighpassFilter(fx.highpass))
    if fx.bass:
        plugins.append(pb.LowShelfFilter(120, fx.bass))
    if fx.presence:
        plugins.append(pb.PeakFilter(3000, fx.presence, 0.9))
    if fx.treble:
        plugins.append(pb.HighShelfFilter(8000, fx.treble))
    if fx.comp_on:
        plugins.append(pb.Compressor(fx.comp_threshold, fx.comp_ratio, fx.comp_attack, fx.comp_release))
        if fx.comp_makeup:
            plugins.append(pb.Gain(fx.comp_makeup))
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
