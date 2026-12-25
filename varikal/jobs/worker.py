"""Runs one heavy job in its own process: python -m varikal.jobs.worker job.json

A separate process keeps the window responsive, frees all GPU memory when it
ends, and can be stopped at any time. Progress goes to stdout as JSON lines.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from dataclasses import asdict
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")   # torch and CTranslate2 each ship OpenMP

MARK = "@@varikal "


def say(**kw):
    print(MARK + json.dumps(kw), flush=True)


def stages(*weights: tuple[str, float]):
    """Combine several steps into one progress bar."""
    total, done, out = sum(w for _, w in weights), 0.0, {}
    for name, w in weights:
        out[name] = (lambda base, w: lambda f, m: say(progress=(base + w * f) / total, message=m))(done, w)
        done += w
    return out


def _learner():
    from ..core.paths import data_dir
    from ..text.learner import SpellingLearner
    return SpellingLearner(data_dir() / "spelling.json")


def _voice(job, progress, notes):
    from ..ml.separate import voice_track
    try:
        return voice_track(job["video"], job["separate"], job["gpu"], progress)
    except Exception as e:
        if not job["separate"]:
            raise
        traceback.print_exc()
        notes.append(f"The vocals could not be separated, so the full mix was used. ({_short(e)})")
        return voice_track(job["video"], False, job["gpu"], progress)


def _short(e: Exception) -> str:
    text = str(e).strip().splitlines()
    return (text[0] if text else type(e).__name__)[:160]


def transcribe(job: dict) -> dict:
    from ..core.segment import build_cues
    from ..ml import align
    from ..ml.device import release
    from ..ml.transcribe import drop_invented, recognise, refine

    step = stages(("voice", 3 if job["separate"] else 0.2), ("words", 5), ("times", 2))
    notes: list[str] = []
    voice, tag = _voice(job, step["voice"], notes)
    release()
    segments = recognise(voice, job["language"], job["model"], job["gpu"], _learner(), tag == "vocals", step["words"], notes)
    if segments:
        try:
            logp = align.cached_emissions(job["video"], voice, tag, job["gpu"], step["times"])
            drop_invented(segments, voice, logp)
            refine(segments, logp, voice, tag == "vocals")
        except Exception as e:
            drop_invented(segments, voice)
            traceback.print_exc()
            notes.append(f"Word times come from the recogniser only; the aligner was not available. ({_short(e)})")
    words, ends = [], set()
    for seg in segments:
        words += seg
        ends.add(len(words) - 1)
    cues = build_cues(words, job["max_words"], job["max_chars"], ends)
    return {"cues": [asdict(c) for c in cues], "notes": notes}


def align_lyrics(job: dict) -> dict:
    from ..core.segment import build_cues
    from ..ml import align
    from ..text.romanize import Romanizer, script_of

    step = stages(("voice", 3 if job["separate"] else 0.2), ("times", 4))
    notes: list[str] = []
    voice, tag = _voice(job, step["voice"], notes)
    roman = Romanizer(_learner())
    lines = [[(roman.word(w), w if script_of(w) else "") for w in ln.words]
             for ln in align.lyric_lines(job["lyrics"])]
    skipped = 0
    try:
        logp = align.cached_emissions(job["video"], voice, tag, job["gpu"], step["times"])
        words, ends, skipped = align.time_lines(logp, voice, lines, job["partial"], tag == "vocals")
    except Exception as e:
        traceback.print_exc()
        notes.append("The aligner was not available, so times are only a rough guess. "
                     f"Use Tap to sync to fix them. ({_short(e)})")
        words, ends = align.rough_times(voice, lines)
    if not words:
        raise RuntimeError("None of these lyrics could be matched to the singing. "
                           "Check that they belong to this song.")
    if skipped:
        notes.append(f"{skipped} of {len(lines)} lines were left out because they are not sung in this video.")
    cues = build_cues(words, job["max_words"], job["max_chars"], ends)
    return {"cues": [asdict(c) for c in cues], "notes": notes}


def train(job: dict) -> dict:
    from ..core.model import Project
    from ..ml import train as T
    from ..ml.device import release
    from ..ml.separate import voice_track
    from ..media.mix import sung_file
    from ..media.pieces import settle
    from ..text.romanize import Romanizer

    learner, lang, notes = _learner(), job["language"], []
    songs, projects = job.get("songs", []), job.get("projects", [])
    n = max(1, len(songs) + len(projects))
    step = stages(*[(f"s{i}", 3) for i in range(n)], ("train", 10 + 3 * n))
    i = 0
    for song in songs:
        text = Path(song["lyrics"]).read_text("utf-8", errors="replace")
        try:
            got = T.add_media(lang, song["media"], text, song["lyrics"], Romanizer(learner),
                              job["separate"], job["gpu"], step[f"s{i}"])
            notes.append(f"{Path(song['media']).name}: {got} clips")
        except Exception as e:
            traceback.print_exc()
            notes.append(f"{Path(song['media']).name} was skipped. ({_short(e)})")
        i += 1
    for path in projects:
        try:
            p = Project.load(path)
            cues = [c for c in p.cues if c.edited]
            if p.language == lang and cues:
                settle(p)
                p.video, offset = sung_file(p)      # captions follow the project's clock, files have their own
                for c in cues:
                    c.shift(-offset)
                voice, _ = voice_track(p.video, job["separate"], job["gpu"], step[f"s{i}"])
                notes.append(f"{Path(path).stem}: {T.add_clips(lang, p.video, voice, cues)} clips from corrections")
        except Exception as e:
            traceback.print_exc()
            notes.append(f"{Path(path).stem} was skipped. ({_short(e)})")
        i += 1
    release()
    entry = T.train(lang, job["base"], job["epochs"], job["gpu"], learner, step["train"])
    return {**entry, "notes": notes}


def karaoke(job: dict) -> dict:
    from ..ml.separate import backing
    step = stages(("voice", 1))
    return {"path": backing(job["video"], job["out"], job["gpu"], step["voice"], job.get("voice_out", "")),
            "voice": job.get("voice_out", "")}


def hardware(job: dict) -> dict:
    from ..ml.device import describe
    return describe()


JOBS = {"transcribe": transcribe, "align": align_lyrics, "train": train, "karaoke": karaoke, "hardware": hardware}


def main() -> int:
    job = json.loads(Path(sys.argv[1]).read_text("utf-8"))
    try:
        result = JOBS[job["kind"]](job)
    except ModuleNotFoundError as e:
        say(error=f"Part of the speech tools is missing ({e.name}). Choose Lyrics, Set up speech tools to get them again.")
        return 1
    except Exception as e:
        traceback.print_exc()
        text = str(e) or type(e).__name__
        if any(k in type(e).__name__ + text for k in ("LocalEntryNotFound", "ConnectError", "ConnectionError",
                                                      "URLError", "urlopen", "Name or service")):
            text = ("A model has to be downloaded once and the download failed. "
                    "Check the internet connection, then try again.\n" + _short(e))
        elif "out of memory" in text.lower():
            text = "The GPU ran out of memory. Choose a smaller model, or turn off the GPU in the options."
        say(error=text)
        return 1
    Path(job["result"]).write_text(json.dumps(result, ensure_ascii=False), "utf-8")
    say(done=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
