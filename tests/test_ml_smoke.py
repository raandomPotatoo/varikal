"""Runs the real training, conversion and recognition code on a tiny untrained model.

It proves the plumbing works, not that words come out right. It needs OpenAI's
tokenizer file:  VARIKAL_TIKTOKEN=/path/to/multilingual.tiktoken pytest tests/test_ml_smoke.py
"""

import os
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

TIKTOKEN = os.environ.get("VARIKAL_TIKTOKEN", "")
pytestmark = pytest.mark.skipif(not Path(TIKTOKEN).is_file(), reason="set VARIKAL_TIKTOKEN to run")

RATE = 16_000


@pytest.fixture(scope="module")
def tiny(tmp_path_factory):
    """An untrained Whisper with the real vocabulary, saved like a published model."""
    import torch
    from transformers import (GenerationConfig, WhisperConfig, WhisperFeatureExtractor,
                              WhisperForConditionalGeneration, WhisperProcessor, WhisperTokenizerFast)
    from transformers.models.whisper.tokenization_whisper import LANGUAGES

    out = tmp_path_factory.mktemp("tiny")
    langs = list(LANGUAGES)[:99]            # the first Whisper vocabulary had no Cantonese
    specials = ["<|endoftext|>", "<|startoftranscript|>", *[f"<|{k}|>" for k in langs], "<|translate|>",
                "<|transcribe|>", "<|startoflm|>", "<|startofprev|>", "<|nospeech|>", "<|notimestamps|>",
                *[f"<|{i * 0.02:.2f}|>" for i in range(1501)]]
    import base64
    ranks = {base64.b64decode(a): int(b) for a, b in
             (ln.split() for ln in Path(TIKTOKEN).read_text().splitlines() if ln)}
    vocab, merges = _bpe(ranks)
    from tokenizers import AddedToken, Tokenizer, decoders, models, pre_tokenizers
    t = Tokenizer(models.BPE(vocab=vocab, merges=merges))
    t.pre_tokenizer = pre_tokenizers.ByteLevel(add_prefix_space=False)
    t.decoder = decoders.ByteLevel()
    t.add_special_tokens([AddedToken(s, special=True, normalized=False) for s in specials])
    tok = WhisperTokenizerFast(tokenizer_object=t, bos_token="<|endoftext|>", eos_token="<|endoftext|>",
                               unk_token="<|endoftext|>", pad_token="<|endoftext|>")
    ident = tok.convert_tokens_to_ids
    eot, sot = ident("<|endoftext|>"), ident("<|startoftranscript|>")
    assert (eot, sot, ident("<|notimestamps|>")) == (50257, 50258, 50363)
    cfg = WhisperConfig(vocab_size=51865, d_model=64, encoder_layers=2, decoder_layers=2, encoder_attention_heads=2,
                        decoder_attention_heads=2, encoder_ffn_dim=128, decoder_ffn_dim=128,
                        decoder_start_token_id=sot, pad_token_id=eot, bos_token_id=eot, eos_token_id=eot)
    torch.manual_seed(0)
    m = WhisperForConditionalGeneration(cfg)
    m.generation_config = GenerationConfig(
        decoder_start_token_id=sot, pad_token_id=eot, eos_token_id=eot, bos_token_id=eot, is_multilingual=True,
        lang_to_id={f"<|{k}|>": ident(f"<|{k}|>") for k in langs},
        task_to_id={"transcribe": ident("<|transcribe|>"), "translate": ident("<|translate|>")},
        no_timestamps_token_id=50363, max_length=448, alignment_heads=[[1, 0], [1, 1]],
        suppress_tokens=[], begin_suppress_tokens=[220, eot])
    m.save_pretrained(out)
    WhisperProcessor(WhisperFeatureExtractor(), tok).save_pretrained(out)
    return out


def _bpe(ranks):
    from transformers.convert_slow_tokenizer import bytes_to_unicode
    enc = bytes_to_unicode()
    name = lambda b: "".join(enc[x] for x in b)
    merges = []
    for token, rank in ranks.items():
        if len(token) < 2:
            continue
        parts = [bytes([b]) for b in token]
        while len(parts) > 2:
            best = min(range(len(parts) - 1), key=lambda i: ranks.get(parts[i] + parts[i + 1], 1 << 30))
            if ranks.get(parts[best] + parts[best + 1], 1 << 30) >= rank:
                break
            parts[best:best + 2] = [parts[best] + parts[best + 1]]
        merges.append((name(parts[0]), name(parts[1])))
    return {name(k): v for k, v in ranks.items()}, merges


def tone(secs):
    t = np.arange(int(secs * RATE)) / RATE
    return (0.3 * np.sin(2 * np.pi * (200 + 80 * np.sin(5 * t)) * t)).astype(np.float32)


def test_train_convert_register_and_transcribe(tiny, monkeypatch):
    from varikal.core.model import Cue, Word
    from varikal.ml import models, train
    from varikal.ml.transcribe import recognise
    from varikal.text.learner import SpellingLearner

    with pytest.raises(train.TrainingError, match="only 0"):
        train.train("ml", base=str(tiny))
    voice = tone(80)
    cues = []
    for i in range(10):
        c = Cue([Word("njan", 0, 0), Word("ninne", 0, 0)], i * 8 + 0.5, i * 8 + 3)
        c.retime_evenly()
        cues.append(c)
    assert train.add_clips("ml", "song.mp4", voice, cues) == 10
    assert train.add_clips("ml", "song.mp4", voice, cues) == 10     # replaced, not doubled
    assert len(train.load_dataset("ml")) == 10

    monkeypatch.setitem(models.TUNED, "ml", [str(tiny)])
    seen = []
    entry = train.train("ml", base=str(tiny), epochs=3, use_gpu=False, progress=lambda f, m: seen.append((f, m)))
    losses = [float(m.rsplit(" ", 1)[1]) for _, m in seen if "error" in m]
    assert losses[-1] < losses[0]
    assert [f for f, _ in seen] == sorted(f for f, _ in seen)
    assert (Path(entry["path"]) / "model.bin").exists()
    assert models.trained()[0]["name"] == entry["name"]
    models.set_active(entry["path"], True)
    assert models.active_for("ml") == entry["path"] and models.active_for("ta") is None

    segments = recognise(tone(6), "ml", entry["path"], False, SpellingLearner(), False)
    for seg in segments:
        for w in seg:
            assert w.end > w.start and w.text
    models.remove(entry["path"])
    assert not Path(entry["path"]).exists() and models.trained() == []


def test_trained_model_must_beat_the_one_in_use(tiny, monkeypatch):
    from varikal.ml import models, train

    voice = tone(80)
    from varikal.core.model import Cue, Word
    cues = [Cue([Word("tum", 0, 0), Word("hi", 0, 0)], i * 8 + 0.5, i * 8 + 3) for i in range(10)]
    for c in cues:
        c.retime_evenly()
    train.add_clips("hi", "song.mp4", voice, cues)
    asked, usual = [], []                  # "asked" fills once training is over half way
    monkeypatch.setattr(train, "cer", lambda a, b: 0.2 if asked else 0.9)

    def heard(model, examples, *_):
        usual.append(model)
        return 0.05 if model == models.TUNED["hi"][0] else 0.3
    monkeypatch.setattr(train, "_heard_wrong", heard)
    say = lambda f, m: asked.append(1) if f > 0.5 else None
    entry = train.train("hi", base=str(tiny), epochs=1, use_gpu=False, progress=say)
    assert entry["cer_after"] < entry["cer_before"]
    assert usual[0] == models.TUNED["hi"][0]
    assert not entry["active"] and entry["cer_usual"] == 0.05

    def offline(*_):
        raise ConnectionError("no internet")
    asked.clear()
    monkeypatch.setattr(train, "_heard_wrong", offline)
    entry = train.train("hi", base=str(tiny), epochs=1, use_gpu=False, progress=say)
    assert not entry["active"] and entry["cer_usual"] is None

    asked.clear()
    monkeypatch.setattr(train, "_heard_wrong", lambda model, *_: 0.5 if model == models.TUNED["hi"][0] else 0.3)
    entry = train.train("hi", base=str(tiny), epochs=1, use_gpu=False, progress=say)
    assert entry["active"] and models.active_for("hi") == entry["path"]


def test_published_transformers_model_is_converted_once(tiny):
    from varikal.ml import models
    a = models.resolve(str(tiny))
    stamp = (Path(a) / "model.bin").stat().st_mtime_ns
    assert models.resolve(str(tiny)) == a and (Path(a) / "model.bin").stat().st_mtime_ns == stamp


def test_download_leaves_only_the_converted_model(tiny, monkeypatch):
    import shutil

    import huggingface_hub
    from varikal.ml import models

    def fetch(name, local_dir, ignore_patterns):
        shutil.copytree(tiny, local_dir)
    monkeypatch.setattr(huggingface_hub, "list_repo_files", lambda name: [p.name for p in Path(tiny).iterdir()])
    monkeypatch.setattr(huggingface_hub, "snapshot_download", fetch)
    ready = Path(models.resolve("someone/whisper-x"))
    assert (ready / "model.bin").exists() and (ready / "tokenizer.json").exists()
    assert [p.name for p in ready.parent.glob("someone*")] == [ready.name]


def test_aligner_and_separator_run(monkeypatch, make_video):
    import torch
    from demucs import pretrained
    from demucs.htdemucs import HTDemucs
    from torchaudio.pipelines import MMS_FA
    from torchaudio.pipelines._wav2vec2 import utils

    from varikal.media import audio
    from varikal.ml import align, separate

    def untrained(with_star=True, **_):
        net = utils._get_model(MMS_FA._model_type, {**MMS_FA._params, "encoder_num_layers": 1})
        return utils._extend_model(net, normalize_waveform=MMS_FA._normalize_waveform,
                                   apply_log_softmax=True, append_star=with_star)

    monkeypatch.setattr(type(MMS_FA), "get_model", lambda self, with_star=True, **k: untrained(with_star))
    voice = tone(65)
    em = align.emissions(voice, use_gpu=False)
    assert em.shape == (65 * 50, 28)
    assert np.allclose(np.exp(em[:3200]).sum(1), 1, atol=0.01)
    words, _, _ = align.time_lines(em, voice, [[("njan", ""), ("ninne", "")]])
    assert len(words) == 2

    net = HTDemucs(["drums", "bass", "other", "vocals"], channels=8, t_layers=1, samplerate=44100, segment=2)
    monkeypatch.setattr(pretrained, "get_model", lambda name: net)
    src = make_video(secs=4)
    seen = []
    v = separate.vocals(str(src), use_gpu=False, progress=lambda f, m: seen.append(f))
    assert len(v) == pytest.approx(4 * audio.SPEECH_RATE, rel=0.05) and v.dtype == np.float32
    assert max(seen) > 0.5 and torch.is_tensor(torch.zeros(1))
    assert separate.vocals(str(src)) is not None      # second call comes from the cache
    out = src.with_name("music.wav")
    separate.backing(str(src), str(out), use_gpu=False)
    music, rate = sf.read(out)
    assert music.shape[1] == 2 and len(music) / rate == pytest.approx(4, rel=0.05)


def test_broken_gpu_libraries_fall_back_to_the_processor(monkeypatch):
    from varikal.ml import transcribe
    monkeypatch.setattr(transcribe, "whisper_device", lambda gpu: ("cuda", "float16"))
    used, notes = [], []

    def run(device, *a):
        used.append(device)
        if device == "cuda":
            raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")
        return []

    monkeypatch.setattr(transcribe, "_run", run)
    assert transcribe.recognise(None, "ml", "tiny", True, None, False, notes=notes) == []
    assert used == ["cuda", "cpu"] and "processor" in notes[0]
