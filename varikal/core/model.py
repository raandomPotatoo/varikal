"""The project data model: words, captions, look, audio treatment.

All times are seconds on the *original* video's clock. A tempo change never
rewrites them; it is applied once, when playing back or exporting.
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

LANGUAGES = {"ml": "Malayalam", "ta": "Tamil", "hi": "Hindi"}
MIN_WORD = 0.04  # seconds
PROJECT_SUFFIX = ".varikal"


def _known(cls, data: dict) -> dict:
    """Drop keys a newer or older version may have written."""
    names = {f.name for f in fields(cls)}
    return {k: v for k, v in data.items() if k in names}


@dataclass
class Word:
    text: str
    start: float
    end: float
    native: str = ""     # the word in its own script, when known
    conf: float = 1.0    # how sure the recogniser or aligner was, 0..1
    br: bool = False     # start a new line after this word


@dataclass
class Cue:
    """One caption on screen, holding the words sung while it shows."""

    words: list[Word]
    start: float
    end: float
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])
    style: dict = field(default_factory=dict)  # overrides of the project Style
    edited: bool = False  # the user has corrected the text; used for training

    @classmethod
    def from_words(cls, words: list[Word], **kw) -> "Cue":
        return cls(words=words, start=words[0].start, end=words[-1].end, **kw)

    @classmethod
    def from_dict(cls, d: dict) -> "Cue":
        d = _known(cls, d)
        d["words"] = [Word(**_known(Word, w)) for w in d["words"]]
        return cls(**d)

    @property
    def text(self) -> str:
        out = []
        for i, w in enumerate(self.words):
            out.append(w.text)
            if i < len(self.words) - 1:
                out.append("\n" if w.br else " ")
        return "".join(out)

    def shift(self, dt: float) -> None:
        self.start += dt
        self.end += dt
        for w in self.words:
            w.start += dt
            w.end += dt

    def trim(self, start: float | None = None, end: float | None = None) -> None:
        """Move an edge. Words that would fall outside are squeezed inside."""
        need = MIN_WORD * max(1, len(self.words))
        if start is not None:
            self.start = max(0.0, min(start, self.end - need))
        if end is not None:
            self.end = max(end, self.start + need)
        self.fit_words()

    def fit_words(self) -> None:
        """Keep words ordered, non-overlapping and inside the caption."""
        n = len(self.words)
        lo = self.start
        for i, w in enumerate(self.words):
            hi = self.end - MIN_WORD * (n - 1 - i)
            w.start = min(max(w.start, lo), hi - MIN_WORD)
            w.end = min(max(w.end, w.start + MIN_WORD), hi)
            lo = w.end

    def retime_evenly(self) -> None:
        """Spread the words over the caption, longer words taking longer."""
        weights = [max(1, len(w.text)) + 1 for w in self.words]
        total, t = sum(weights), self.start
        span = self.end - self.start
        for w, k in zip(self.words, weights):
            w.start = t
            t += span * k / total
            w.end = t

    def set_text(self, text: str) -> None:
        """Replace the text while keeping the timing of words that survive."""
        from difflib import SequenceMatcher

        new: list[tuple[str, bool]] = []
        for line in text.strip().splitlines():
            tokens = line.split()
            new += [(tok, i == len(tokens) - 1) for i, tok in enumerate(tokens)]
        if not new:
            return
        new[-1] = (new[-1][0], False)
        old = self.words
        out: list[Word] = []
        ops = SequenceMatcher(None, [w.text.lower() for w in old],
                              [t.lower() for t, _ in new], autojunk=False).get_opcodes()
        for op, i1, i2, j1, j2 in ops:
            if op == "delete":
                continue
            if op == "equal" or (op == "replace" and i2 - i1 == j2 - j1):
                for w, (tok, br) in zip(old[i1:i2], new[j1:j2]):
                    out.append(replace(w, text=tok, br=br, conf=1.0))
                continue
            # Different word counts: share the replaced span out by length.
            if op == "replace":
                t0, t1 = old[i1].start, old[i2 - 1].end
            else:
                t0 = old[i1 - 1].end if i1 else self.start
                t1 = old[i1].start if i1 < len(old) else self.end
            if t1 - t0 < MIN_WORD * (j2 - j1):
                # No room was left for inserted words: borrow the word before.
                if out:
                    t1 = max(t1, out[-1].end)
                    t0 = (out[-1].start + out[-1].end) / 2
                    out[-1].end = t0
                else:
                    t1 = t0 + MIN_WORD * (j2 - j1)
            part = Cue([Word(tok, 0, 0, br=br) for tok, br in new[j1:j2]], t0, t1)
            part.retime_evenly()
            out += part.words
        self.words = out
        self.fit_words()


@dataclass
class Style:
    # Type
    font: str = "Poppins"
    weight: int = 800
    italic: bool = False
    size: float = 7.0            # percent of the frame's shorter side
    case: str = "none"           # none | upper | lower | title
    letter_spacing: float = 0.0  # percent of the type size
    line_height: float = 1.15
    align: str = "center"        # left | center | right
    # Place: centre of the text block, as fractions of the frame
    x: float = 0.5
    y: float = 0.58          # clear of what Instagram draws over Reels
    width: float = 0.84
    # Colour, always #AARRGGBB or #RRGGBB
    color: str = "#FFFFFF"
    active_color: str = "#FFC83D"
    sung_color: str = "#FFC83D"
    outline: float = 5.0         # percent of the type size
    outline_color: str = "#E6101014"
    shadow: float = 6.0          # drop distance, percent of the type size
    shadow_blur: float = 12.0
    shadow_color: str = "#99000000"
    box: bool = False
    box_color: str = "#B3101014"
    box_pad: float = 35.0
    box_radius: float = 30.0
    # Movement
    karaoke: str = "fill"        # none | word | fill | box | pop | reveal
    word_box_color: str = "#FFE5484D"
    enter: str = "fade"          # none | fade | rise | pop
    leave: str = "fade"          # none | fade
    anim: float = 0.15           # seconds

    @classmethod
    def from_dict(cls, d: dict) -> "Style":
        return cls(**_known(cls, d))

    def merged(self, overrides: dict) -> "Style":
        return replace(self, **_known(Style, overrides)) if overrides else self


@dataclass
class AudioFx:
    enabled: bool = True
    pitch: float = 0.0        # semitones
    tempo: float = 1.0        # 1.25 plays 25% faster; the video follows
    gain: float = 0.0         # dB
    highpass: float = 20.0    # Hz; 20 is off
    bass: float = 0.0         # dB at 120 Hz
    presence: float = 0.0     # dB at 3 kHz
    treble: float = 0.0       # dB at 8 kHz
    comp_on: bool = False
    comp_threshold: float = -18.0
    comp_ratio: float = 3.0
    comp_attack: float = 8.0
    comp_release: float = 120.0
    comp_makeup: float = 0.0
    reverb: float = 0.0       # wet mix, 0..1
    reverb_size: float = 0.5
    reverb_damping: float = 0.5
    echo: float = 0.0         # wet mix, 0..1
    echo_time: float = 0.3
    echo_feedback: float = 0.3
    limiter: bool = True

    @classmethod
    def from_dict(cls, d: dict) -> "AudioFx":
        return cls(**_known(cls, d))

    @property
    def rate(self) -> float:
        return self.tempo if self.enabled else 1.0

    def is_neutral(self) -> bool:
        if not self.enabled:
            return True
        return not any([
            self.pitch, abs(self.tempo - 1) > 1e-6, self.gain, self.highpass > 20, self.bass,
            self.presence, self.treble, self.comp_on, self.reverb, self.echo,
        ])


@dataclass
class Sound:
    """One sound clip: the video's own, a recording, or a file that was added."""

    path: str = ""               # empty means the sound inside the project's video
    offset: float = 0.0          # where the clip begins on the project's clock
    gain: float = 0.0            # dB
    muted: bool = False
    name: str = "Original"
    id: str = field(default_factory=lambda: uuid.uuid4().hex[:8])

    @classmethod
    def from_dict(cls, d: dict) -> "Sound":
        return cls(**_known(cls, d))


def _straight() -> dict[str, list[list[float]]]:
    return {c: [[0.0, 0.0], [1.0, 1.0]] for c in ("rgb", "r", "g", "b")}


@dataclass
class Grade:
    """Picture adjustments. Everything runs from -100 to 100 with 0 as untouched."""

    enabled: bool = True
    brightness: float = 0.0
    contrast: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    saturation: float = 0.0
    warmth: float = 0.0
    tint: float = 0.0            # negative is greener, positive is pinker
    sharpness: float = 0.0       # 0..100
    vignette: float = 0.0        # negative lightens the edges
    vignette_size: float = 50.0  # 0..100, how much of the middle stays clear
    curves: dict = field(default_factory=_straight)

    @classmethod
    def from_dict(cls, d: dict) -> "Grade":
        return cls(**_known(cls, d))

    def __post_init__(self):
        self.curves = {**_straight(), **(self.curves or {})}

    def is_neutral(self) -> bool:
        return not self.enabled or (self.curves == _straight() and not any([
            self.brightness, self.contrast, self.highlights, self.shadows, self.saturation,
            self.warmth, self.tint, self.sharpness, self.vignette]))


SHAPES = {"original": 0.0, "9:16": 9 / 16, "4:5": 4 / 5, "1:1": 1.0, "16:9": 16 / 9}


@dataclass
class Frame:
    """The shape of the finished video and how the picture sits in it."""

    shape: str = "original"
    fill: str = "crop"           # crop | blur | black
    pan: float = 0.5             # which part a crop keeps: 0 is left or top, 1 is right or bottom

    @classmethod
    def from_dict(cls, d: dict) -> "Frame":
        return cls(**_known(cls, d))

    def size(self, w: int, h: int) -> tuple[int, int]:
        """The finished size for a ``w`` by ``h`` video. The shorter side is kept."""
        ratio = SHAPES.get(self.shape, 0.0)
        if not ratio or not w or not h or abs(w / h - ratio) < 0.004:
            return w, h
        short = min(w, h)
        a, b = (short, short / ratio) if ratio < 1 else (short * ratio, short)
        return round(a / 2) * 2, round(b / 2) * 2


@dataclass
class Project:
    video: str = ""
    language: str = "ml"
    lyrics: str = ""  # what the user pasted, untouched
    cues: list[Cue] = field(default_factory=list)
    style: Style = field(default_factory=Style)
    fx: AudioFx = field(default_factory=AudioFx)
    grade: Grade = field(default_factory=Grade)
    frame: Frame = field(default_factory=Frame)
    video_offset: float = 0.0    # where the picture begins on the project's clock
    sounds: list[Sound] = field(default_factory=lambda: [Sound(id="original")])
    path: str = ""    # where the project itself is saved; not stored inside it

    def sort(self) -> None:
        self.cues.sort(key=lambda c: (c.start, c.end))

    def cue(self, cue_id: str) -> Cue | None:
        return next((c for c in self.cues if c.id == cue_id), None)

    def cues_at(self, t: float) -> list[Cue]:
        return [c for c in self.cues if c.start <= t < c.end]

    # --- clips -----------------------------------------------------------
    def sound(self, sound_id: str) -> Sound | None:
        return next((s for s in self.sounds if s.id == sound_id), None)

    def file_of(self, s: Sound) -> str:
        return s.path or self.video

    def heard(self) -> list[Sound]:
        return [s for s in self.sounds if not s.muted]

    def sung(self) -> Sound | None:
        """The sound the lyrics belong to: the first one that can be heard."""
        return next(iter(self.heard()), None) or next(iter(self.sounds), None)

    def length(self, info) -> float:
        """How long the timeline is: to the end of the picture, or of the sound when there is none."""
        if info is None:
            return 0.0
        start = self.video_offset if info.has_video else next((s.offset for s in self.sounds if not s.path), 0.0)
        return max(0.0, start + info.duration)

    def saved_range(self, info) -> tuple[float, float]:
        """The part of the timeline that has a picture, which is what gets saved."""
        return max(0.0, self.video_offset), self.length(info)

    def sound_is_original(self) -> bool:
        """True when what is heard is exactly the video's own sound, still in step with it."""
        on = self.heard()
        return len(on) == 1 and not on[0].path and not on[0].gain and abs(on[0].offset - self.video_offset) < 5e-4

    # --- storage ---------------------------------------------------------
    @property
    def lyrics_path(self) -> Path | None:
        """The hand-editable timed lyrics that sit next to the project."""
        return Path(self.path).with_suffix(".lyrics.txt") if self.path else None

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("path")
        d["format"] = 2
        here = Path(self.path).parent if self.path else None
        for s in d["sounds"]:       # recordings live beside the project, so remember them by name
            if s["path"] and here and Path(s["path"]).parent == here:
                s["path"] = Path(s["path"]).name
        if self.path and self.video:
            try:
                d["video_relative"] = os.path.relpath(self.video, Path(self.path).parent)
            except ValueError:  # another drive on Windows
                pass
        return d

    def save(self, path: str | Path | None = None) -> Path:
        from .lyricfile import dump

        if path:
            self.path = str(path)
        target = Path(self.path)
        target.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(self.lyrics_path, dump(self.cues, LANGUAGES.get(self.language, "")))
        _atomic_write(target, json.dumps(self.to_dict(), ensure_ascii=False, indent=1))
        return target

    @classmethod
    def load(cls, path: str | Path) -> "Project":
        path = Path(path)
        d = json.loads(path.read_text("utf-8"))
        rel = d.get("video_relative")
        video = d.get("video", "")
        if video and not Path(video).exists() and rel:
            moved = (path.parent / rel).resolve()  # project folder was moved as a whole
            if moved.exists():
                video = str(moved)
        sounds = [Sound.from_dict(s) for s in d.get("sounds", [])] or [Sound(id="original")]
        for s in sounds:
            if s.path and not Path(s.path).is_absolute():
                s.path = str(path.parent / s.path)
        return cls(
            video=video,
            sounds=sounds,
            grade=Grade.from_dict(d.get("grade", {})),
            frame=Frame.from_dict(d.get("frame", {})),
            video_offset=float(d.get("video_offset", 0.0)),
            language=d.get("language", "ml"),
            lyrics=d.get("lyrics", ""),
            cues=[Cue.from_dict(c) for c in d.get("cues", [])],
            style=Style.from_dict(d.get("style", {})),
            fx=AudioFx.from_dict(d.get("fx", {})),
            path=str(path),
        )

    def lyrics_edited_outside(self) -> bool:
        """True when the text file was changed after the project was saved."""
        lp = self.lyrics_path
        if not lp or not lp.exists():
            return False
        return lp.stat().st_mtime > Path(self.path).stat().st_mtime + 1.0


def _atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, "utf-8")
    os.replace(tmp, path)
