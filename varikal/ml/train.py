"""Teach a speech model your songs, on this computer.

Every clip you give it, plus every caption you correct, joins one growing
dataset. Training always starts from the original model and uses all of it, so
nothing learned earlier is forgotten. The model is taught to write English
letters directly, in your spelling, which means lyrics may be given in either
script. A new model is used only if it beats the old one on clips held back
from training.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import time
import traceback
from pathlib import Path

import numpy as np
import soundfile as sf

from ..core import lyricfile
from ..core.model import Cue
from ..core.paths import data_dir
from ..media import audio
from ..text.learner import SpellingLearner
from ..text.phonetic import cer
from ..text.romanize import Romanizer
from . import align, models
from .device import release, torch_device, training_plan
from .separate import voice_track

RATE = audio.SPEECH_RATE
CLIP_SECONDS = 14.0
MIN_CLIPS = 8


class TrainingError(RuntimeError):
    pass


# --- dataset --------------------------------------------------------------
def dataset_dir(language: str) -> Path:
    return data_dir("training", language)


def load_dataset(language: str) -> list[dict]:
    path = dataset_dir(language) / "clips.json"
    if not path.exists():
        return []
    return [c for c in json.loads(path.read_text("utf-8")) if (dataset_dir(language) / c["file"]).exists()]


def add_clips(language: str, source: str, voice: np.ndarray, cues: list[Cue]) -> int:
    """Store timed captions as short clips, replacing earlier ones from the same source."""
    folder = dataset_dir(language)
    tag = hashlib.sha1(str(Path(source).resolve()).encode()).hexdigest()[:10]
    kept = [c for c in load_dataset(language) if c["source"] != tag]
    fresh = []
    for n, group in enumerate(_groups(cues)):
        a, b = max(0.0, group[0].start - 0.15), group[-1].end + 0.15
        clip = voice[int(a * RATE):int(b * RATE)]
        if len(clip) < RATE * 0.5:
            continue
        name = f"{tag}_{n:04}.flac"
        sf.write(folder / name, np.clip(clip, -1, 1), RATE)
        text = " ".join(" ".join(c.text.split()) for c in group)
        fresh.append({"file": name, "source": tag, "text": text})
    (folder / "clips.json").write_text(json.dumps(kept + fresh, ensure_ascii=False, indent=1), "utf-8")
    return len(fresh)


def _groups(cues: list[Cue]) -> list[list[Cue]]:
    """Join neighbouring captions, so the model also learns longer phrases."""
    out: list[list[Cue]] = []
    for c in cues:
        if out and c.start - out[-1][-1].end < 1.0 and c.end - out[-1][0].start < CLIP_SECONDS:
            out[-1].append(c)
        elif c.end - c.start < 28:
            out.append([c])
    return out


def add_media(language: str, media: str, lyrics: str, lyrics_name: str, romanizer: Romanizer,
              separate: bool, use_gpu: bool, progress) -> int:
    """Prepare one song: time its lyrics if they are plain text, then store clips."""
    voice, tag = voice_track(media, separate, use_gpu, progress)
    if lyricfile.is_timed(lyrics_name, lyrics):
        cues = lyricfile.load_any(lyrics_name, lyrics)
        for c in cues:
            for w in c.words:
                w.text = romanizer.word(w.text)
    else:
        lines = [[(romanizer.word(w), w) for w in ln.words] for ln in align.lyric_lines(lyrics)]
        if not lines:
            raise TrainingError(f"The lyrics for {Path(media).name} are empty.")
        logp = align.cached_emissions(media, voice, tag, use_gpu, progress)
        words, ends, _ = align.time_lines(logp, voice, lines, partial=True, isolated=tag == "vocals")
        cues, start = [], 0
        for end in sorted(ends):
            line = words[start:end + 1]
            start = end + 1
            # A line the aligner could not really hear would teach the wrong thing.
            if np.mean([w.conf for w in line]) >= 0.2:
                cues.append(Cue.from_words(line))
    return add_clips(language, media, voice, cues)


def _heard_wrong(model: str, examples, language: str, use_gpu: bool, learner: SpellingLearner | None) -> float:
    """Share of letters wrong when a model is used the way the app uses it."""
    from .transcribe import listener

    hear, wrong, total = listener(model, language, use_gpu, learner or SpellingLearner()), 0.0, 0
    for voice, text in examples:
        wrong += min(1.0, cer(text, hear(voice))) * len(text)
        total += len(text)
    return wrong / max(1, total)


# --- training -------------------------------------------------------------
def train(language: str, base: str = "small", epochs: int = 6, use_gpu: bool = True,
          learner: SpellingLearner | None = None, progress=lambda f, m: None) -> dict:
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import WhisperForConditionalGeneration, WhisperProcessor

    romanizer = Romanizer(learner)
    clips = load_dataset(language)
    if len(clips) < MIN_CLIPS:
        raise TrainingError(f"There are only {len(clips)} usable clips. Add more songs with lyrics, "
                            f"or correct more captions; at least {MIN_CLIPS} are needed.")
    rng = random.Random(7)
    clips.sort(key=lambda c: hashlib.sha1(c["file"].encode()).hexdigest())   # a stable held-out set
    held = max(2, min(40, len(clips) // 6))
    exam, lessons = clips[:held], clips[held:]

    device = torch_device(use_gpu)
    source = models.TRAINABLE.get(base, base)
    progress(0.0, "Loading the model to train. The first time, this downloads it")
    processor = WhisperProcessor.from_pretrained(source)
    model = WhisperForConditionalGeneration.from_pretrained(source, dtype=torch.float32).to(device)
    model.config.use_cache = False
    tok, feats = processor.tokenizer, processor.feature_extractor
    tok.set_prefix_tokens(language=language, task="transcribe", predict_timestamps=False)
    stamp0 = tok.convert_tokens_to_ids("<|notimestamps|>") + 1
    folder = dataset_dir(language)

    def features(clip):
        wav, _ = sf.read(folder / clip["file"], dtype="float32")
        return feats(wav, sampling_rate=RATE, return_tensors="pt").input_features[0], len(wav) / RATE

    def labels(text: str, seconds: float, timed: bool) -> list[int]:
        ids = tok(text).input_ids          # <sot><lang><task><notimestamps> text <eot>
        if timed:                          # keep the model able to mark phrase times
            end = stamp0 + min(1500, round(seconds / 0.02))
            ids = ids[:3] + [stamp0] + ids[4:-1] + [end, ids[-1]]
        return ids[1:][:model.config.max_target_positions - 1]   # the model adds <sot> itself

    @torch.inference_mode()
    def examine(m) -> float:
        m.eval()
        wrong = total = 0.0
        for c in exam:
            x, _ = features(c)
            ids = m.generate(input_features=x[None].to(device), language=language, task="transcribe",
                             max_new_tokens=200, use_cache=True)
            said = romanizer.text(tok.decode(ids[0], skip_special_tokens=True))
            wrong += min(1.0, cer(c["text"], said)) * len(c["text"])
            total += len(c["text"])
        return wrong / max(1.0, total)

    progress(0.02, "Testing the model before training")
    before = examine(model)
    model = get_peft_model(model, LoraConfig(r=16, lora_alpha=32, lora_dropout=0.05,
                                             target_modules=["q_proj", "v_proj"]))
    params = [p for p in model.parameters() if p.requires_grad]
    batch, at_once, number = training_plan(device)
    steps = max(1, epochs * ((len(lessons) + batch - 1) // batch))
    opt = torch.optim.AdamW(params, lr=1e-3, weight_decay=0.01)
    warm = max(1, steps // 10)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / warm) * max(0.05, 1 - s / steps))
    amp, kind = number != "float32", getattr(torch, number)
    scaler = torch.amp.GradScaler("cuda", enabled=number == "float16")

    step = 0
    for epoch in range(epochs):
        model.train()
        rng.shuffle(lessons)
        for i in range(0, len(lessons), batch):
            group, error = lessons[i:i + batch], 0.0
            for j in range(0, len(group), at_once):       # small cards take the group in parts
                part, xs, ys = group[j:j + at_once], [], []
                for c in part:
                    x, secs = features(c)
                    xs.append(x)
                    ys.append(labels(c["text"], secs, rng.random() < 0.5))
                width = max(map(len, ys))
                y = torch.tensor([row + [-100] * (width - len(row)) for row in ys], device=device)
                with torch.autocast("cuda", dtype=kind if amp else torch.float16, enabled=amp):
                    loss = model(input_features=torch.stack(xs).to(device), labels=y).loss
                loss = loss * len(part) / len(group)
                error += loss.item()
                scaler.scale(loss).backward()
            if not np.isfinite(error):
                raise TrainingError("Training went wrong on this graphics card. Turn off the graphics card in the "
                                    "Lyrics tab options and try again.")
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            scaler.step(opt)
            scaler.update()
            opt.zero_grad(set_to_none=True)
            sched.step()
            step += 1
            progress(0.08 + 0.8 * step / steps, f"Round {epoch + 1} of {epochs}, error {error:.2f}")

    progress(0.9, "Testing the trained model")
    model = model.merge_and_unload()
    after = examine(model)

    progress(0.94, "Saving the trained model")
    name = f"{language}-{time.strftime('%Y%m%d-%H%M%S')}"
    root = data_dir("models", "trained")
    merged = root / f"{name}.merged"
    model.config.use_cache = True
    model.to(torch.float32).save_pretrained(merged)
    processor.save_pretrained(merged)
    try:
        path = models.convert(str(merged), root / name)
    finally:
        shutil.rmtree(merged, ignore_errors=True)
    # It must also beat whatever this language uses now, which may be a stronger model tuned by others.
    usual, usual_error, better = models.active_for(language) or models.TUNED[language][0], None, False
    if after < before - 1e-6:
        progress(0.96, "Comparing with the model you use now")
        del model, params, opt, sched
        release()
        examples = [(sf.read(folder / c["file"], dtype="float32")[0], c["text"]) for c in exam]
        try:
            usual_error = _heard_wrong(usual, examples, language, use_gpu, learner)
            better = _heard_wrong(str(path), examples, language, use_gpu, learner) < usual_error
        except Exception:       # typically no connection to fetch it: keep what is in use
            traceback.print_exc()
    entry = {"name": name, "language": language, "path": str(path), "base": base, "clips": len(clips),
             "cer_before": round(before, 4), "cer_after": round(after, 4), "active": better,
             "cer_usual": None if usual_error is None else round(usual_error, 4)}
    models.register(entry)
    progress(1.0, "Training finished")
    return entry
