"""Lift the singing out of the music, so recognition is not fooled by drums."""

from __future__ import annotations

import os
from functools import lru_cache

import numpy as np
import soundfile as sf

from ..core.paths import cache_dir_for
from ..media import audio
from .device import torch_device


@lru_cache(maxsize=1)
def _model():
    from demucs.pretrained import get_model

    return get_model("htdemucs").eval()


def _lift(media: str, use_gpu: bool, progress):
    """The singing and the whole song, both as (channels, samples) tensors, and their sample rate."""
    import torch
    from demucs.apply import apply_model

    progress(0.0, "Loading the vocal separator. The first time, this downloads it")
    model = _model()
    mix = torch.from_numpy(audio.load(media, model.samplerate, 2))
    ref = mix.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    segment = float(max(m.segment for m in model.models) if hasattr(model, "models") else model.segment)
    total = max(1, int(np.ceil(mix.shape[1] / model.samplerate / (segment * 0.75))))
    seen = 0

    def step(info):
        nonlocal seen
        if info.get("state") == "end":
            seen += 1
            progress(min(0.99, seen / total), "Separating the vocals")

    with torch.inference_mode():
        stems = apply_model(model, ((mix - mean) / std)[None], device=torch_device(use_gpu),
                            shifts=1, split=True, overlap=0.25, callback=step)[0]
    return (stems[model.sources.index("vocals")] * std + mean).cpu(), mix, model.samplerate


def backing(media: str, out: str, use_gpu: bool = True, progress=lambda f, m: None, voice_out: str = "") -> str:
    """Write the song without its singer, for karaoke, and the singer alone if ``voice_out`` names a file."""
    voice, mix, rate = _lift(media, use_gpu, progress)
    for path, sound in ((out, mix - voice), (voice_out, voice)):
        if path:
            tmp = f"{path}.part.wav"
            sf.write(tmp, sound.numpy().T, rate, subtype="PCM_24")
            os.replace(tmp, path)
    return out


def vocals(media: str, use_gpu: bool = True, progress=lambda f, m: None) -> np.ndarray:
    """16 kHz mono vocals, cached next to the other files for this video."""
    out = cache_dir_for(media) / "vocals_16000.wav"
    if out.exists():
        return sf.read(out, dtype="float32")[0]
    import torchaudio.functional as AF

    voice, _, rate = _lift(media, use_gpu, progress)
    mono = AF.resample(voice.mean(0), rate, audio.SPEECH_RATE).numpy().astype(np.float32)
    tmp = out.with_suffix(".part.wav")
    sf.write(tmp, mono, audio.SPEECH_RATE, subtype="FLOAT")
    os.replace(tmp, out)
    return mono


def voice_track(media: str, separate: bool, use_gpu: bool, progress=lambda f, m: None) -> tuple[np.ndarray, str]:
    """Audio for recognition, plus a tag naming which version it is."""
    if separate:
        return vocals(media, use_gpu, progress), "vocals"
    return audio.load(media, audio.SPEECH_RATE, 1), "mix"
