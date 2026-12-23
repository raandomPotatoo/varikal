"""Speech models: built-in choices, community fine-tunes, and ones you trained."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from ..core.paths import data_dir

# name: (label, hint)
GENERAL = {
    "large-v3": ("Large", "Most accurate. Wants a GPU with 6 GB or more."),
    "large-v3-turbo": ("Large turbo", "Close to Large and several times faster."),
    "medium": ("Medium", "A fair balance without a strong GPU."),
    "small": ("Small", "Quick drafts. Usable for Hindi, very poor for Malayalam."),
    "tiny": ("Tiny", "Only for checking that everything works."),
}
# Whisper models other people tuned for one language, on Hugging Face.
TUNED = {
    "ml": ["thennal/whisper-medium-ml", "BuzzASR/malayalam", "smcproject/Malwhisper-v1-medium"],
    "ta": ["vasista22/whisper-tamil-medium"],
    "hi": ["vasista22/whisper-hindi-medium"],
}
# Trainable originals of the models above.
TRAINABLE = {
    "small": "openai/whisper-small",
    "medium": "openai/whisper-medium",
    "large-v3-turbo": "openai/whisper-large-v3-turbo",
    "tiny": "openai/whisper-tiny",
}


def _registry_path() -> Path:
    return data_dir("models") / "trained.json"


def trained() -> list[dict]:
    """Models trained here: [{name, language, path, cer_before, cer_after, clips, active}]"""
    try:
        items = json.loads(_registry_path().read_text("utf-8"))
    except (OSError, ValueError):
        return []
    return [m for m in items if Path(m["path"]).exists()]


def _save(items: list[dict]) -> None:
    _registry_path().write_text(json.dumps(items, indent=1), "utf-8")


def register(entry: dict) -> None:
    items = trained()
    if entry["active"]:
        for m in items:
            if m["language"] == entry["language"]:
                m["active"] = False
    _save(items + [entry])


def set_active(path: str, active: bool) -> None:
    items = trained()
    lang = next((m["language"] for m in items if m["path"] == path), None)
    for m in items:
        if m["language"] == lang:
            m["active"] = active and m["path"] == path
    _save(items)


def remove(path: str) -> None:
    root = data_dir("models", "trained").resolve()
    target = Path(path).resolve()
    if root in target.parents:       # only ever delete models this app made
        shutil.rmtree(target, ignore_errors=True)
    _save([m for m in trained() if m["path"] != path])


def active_for(language: str) -> str | None:
    return next((m["path"] for m in trained() if m["language"] == language and m["active"]), None)


def convert(source: str, target: Path) -> Path:
    """Turn a Transformers Whisper model into the faster CTranslate2 format."""
    import ctranslate2.converters
    from transformers import AutoFeatureExtractor, WhisperTokenizerFast

    tmp = target.with_name(target.name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    ctranslate2.converters.TransformersConverter(source).convert(str(tmp), quantization="float16", force=True)
    # Some published models lack these two files; faster-whisper needs both.
    WhisperTokenizerFast.from_pretrained(source).save_pretrained(tmp / "tok")
    shutil.copy(tmp / "tok" / "tokenizer.json", tmp / "tokenizer.json")
    shutil.rmtree(tmp / "tok")
    AutoFeatureExtractor.from_pretrained(source).save_pretrained(tmp)
    shutil.rmtree(target, ignore_errors=True)
    tmp.rename(target)
    return target


def resolve(name: str, progress=lambda f, m: None) -> str:
    """Something faster-whisper can load, downloading and converting if needed."""
    from faster_whisper.utils import available_models

    if name in available_models():
        return name
    local = Path(name)
    if local.is_dir() and (local / "model.bin").exists() and not (local / "pytorch_model.bin").exists():
        return str(local)
    ready = data_dir("models", "converted") / re.sub(r"[^\w.-]+", "_", name)
    if (ready / "model.bin").exists():
        return str(ready)
    if not local.is_dir():
        from huggingface_hub import list_repo_files, snapshot_download

        progress(0.0, f"Downloading {name}")
        files = list_repo_files(name)
        if "model.bin" in files:
            return snapshot_download(name)
        # Fetch one copy of the weights, and only until it is converted.
        extra = ["*.msgpack", "*.h5", "*.pt", "runs/*", "optimizer*", "checkpoint*", "*tfevents*", "training_args*"]
        if any(f.endswith(".safetensors") for f in files):
            extra.append("pytorch_model*")
        raw = ready.with_name(ready.name + ".download")
        snapshot_download(name, local_dir=raw, ignore_patterns=extra)       # resumes if interrupted
        progress(0.0, f"Preparing {name}. This happens once")
        convert(str(raw), ready)
        shutil.rmtree(raw, ignore_errors=True)
        return str(ready)
    progress(0.0, f"Preparing {name}. This happens once")
    return str(convert(name, ready))
