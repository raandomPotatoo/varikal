"""Time known lyrics against the singing (CTC forced alignment).

Meta's MMS aligner reads romanised text for over a thousand languages, so
English-letter lyrics are exactly what it wants. The model gives a letter
probability for every 20 ms; ``viterbi`` finds the best path through the
lyrics. The search is written here, not taken from torchaudio, because songs
need two extras: free passages between lines (humming, ad-libs, interludes)
and lyrics longer than the clip (a reel that uses only one verse).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..core.model import MIN_WORD, Word
from ..core.paths import cache_dir_for
from ..media.audio import SPEECH_RATE
from ..text.phonetic import aligner_text
from .device import torch_device

FRAME = 0.02
MIX_HOLD = 0.3      # with music still in, loudness cannot tell when a note ends
BLANK, STAR = 0, -1
LETTERS = {c: i for i, c in enumerate("-aienoutsrmkldghybpwcvjzf'qx")}
# Price of treating a sung sound as "not in the lyrics". Measured on real Malayalam,
# Tamil and Hindi recordings: per sound, the right words cost 0.7 to 2.4 and wrong
# words 3 or more, so this sits just past the right ones.
STAR_COST = -2.9


# --- the acoustic model ---------------------------------------------------
@lru_cache(maxsize=1)
def _model(device: str):
    from torchaudio.pipelines import MMS_FA

    return MMS_FA.get_model(with_star=False).to(device).eval()


def emissions(voice: np.ndarray, use_gpu: bool = True, progress=lambda f, m: None) -> np.ndarray:
    """Log-probabilities, shape (frames, 28), one frame per 20 ms."""
    import torch

    progress(0.0, "Loading the lyric aligner. The first time, this downloads it")
    device = torch_device(use_gpu)
    model = _model(device)
    hop, chunk, margin = int(FRAME * SPEECH_RATE), 30 * SPEECH_RATE, 2 * SPEECH_RATE
    total = max(1, len(voice) // hop)
    out = np.full((total, len(LETTERS)), -12.0, np.float32)
    out[:, BLANK] = 0.0
    with torch.inference_mode():
        for a in range(0, len(voice), chunk):
            lo, hi = max(0, a - margin), min(len(voice), a + chunk + margin)
            part = voice[lo:hi]
            if len(part) < SPEECH_RATE // 2:
                part = np.pad(part, (0, SPEECH_RATE // 2 - len(part)))
            logp = model(torch.from_numpy(part.copy())[None].to(device))[0][0].float().cpu().numpy()
            first, last = a // hop, min(total, (a + chunk) // hop)
            src = first - lo // hop
            n = min(last - first, len(logp) - src)
            if n > 0:
                out[first:first + n] = logp[src:src + n]
            progress(min(1.0, hi / len(voice)), "Listening for the lyrics")
    return out


def cached_emissions(media: str, voice: np.ndarray, tag: str, use_gpu: bool, progress) -> np.ndarray:
    path = cache_dir_for(media) / f"letters_{tag}.npy"
    if path.exists():
        return np.load(path)
    em = emissions(voice, use_gpu, progress)
    np.save(path, em)
    return em


# --- the search -----------------------------------------------------------
def viterbi(logp: np.ndarray, lines: list[list[list[int]]], partial: bool = False,
            free: bool = True) -> list[list[tuple[int, int, float] | None]]:
    """Best frames for each word of each line.

    ``lines[line][word]`` is a list of letter indexes (or [STAR] for a word the
    aligner cannot spell). Returns (first frame, last frame, confidence) per
    word, or None for words in lines that were skipped (``partial`` only).
    """
    T = len(logp)
    tok: list[int] = []
    owner: list[tuple[int, int] | None] = []
    starts, ends = [], []      # states where a line may begin / have ended

    def add(t, who=None):
        tok.append(t)
        owner.append(who)
        return len(tok) - 1

    starts.append(add(BLANK))
    for li, line in enumerate(lines):
        if free:               # blank, optional passage, blank
            add(STAR)
            starts.append(add(BLANK))
        for wi, word in enumerate(line):
            for t in word:
                add(t, (li, wi))
                add(BLANK)
        ends.append(len(tok) - 1)
    if free:
        add(STAR)
        ends.append(add(BLANK))
    tok_a = np.array(tok)
    S = len(tok)
    if T == 0 or S < 2:
        return [[None] * len(line) for line in lines]

    star = np.maximum(logp[:, BLANK], logp[:, 1:].max(axis=1) + STAR_COST)
    skip = np.zeros(S, bool)    # may this state be entered from two back?
    for s in range(2, S):
        if tok[s] == BLANK:
            skip[s] = tok[s - 1] == STAR and owner[s - 1] is None
        else:
            skip[s] = tok[s - 1] == BLANK and tok[s] != tok[s - 2] and not (
                tok[s] == STAR and owner[s] is None)

    neg = -1e30
    score = np.full(S, neg)
    opening = starts if partial else starts[:2]
    for s in opening:
        score[s] = 0.0
        if s + 1 < S:
            score[s + 1] = 0.0
    index = np.where(tok_a == STAR, 0, tok_a)
    is_star = tok_a == STAR

    def emit(t):
        e = logp[t][index]
        e[is_star] = star[t]
        return e

    score = score + emit(0)
    back = np.zeros((T, S), np.uint8)
    one, two = np.full(S, neg), np.full(S, neg)
    for t in range(1, T):
        one[1:] = score[:-1]
        two[2:] = score[:-2]
        two[~skip] = neg
        best = score.copy()
        choice = back[t]
        better = one > best
        best[better] = one[better]
        choice[better] = 1
        better = two > best
        best[better] = two[better]
        choice[better] = 2
        score = best + emit(t)

    closing = set(ends if partial else ends[-2:] if free else ends[-1:])
    closing |= {s - 1 for s in closing}
    s = max(closing, key=lambda i: score[i])
    if score[s] <= neg / 2:
        return [[None] * len(line) for line in lines]    # more letters than frames
    spans: dict[tuple[int, int], list[float]] = {}
    for t in range(T - 1, -1, -1):
        who = owner[s]
        if who is not None:
            e = float(star[t] if tok[s] == STAR else logp[t, tok[s]])
            span = spans.setdefault(who, [t, t, 0.0, 0])
            span[0] = t
            span[2] += np.exp(e)
            span[3] += 1
        s -= int(back[t, s])
    return [[(int(sp[0]), int(sp[1]), sp[2] / sp[3]) if (sp := spans.get((li, wi))) else None
             for wi in range(len(line))] for li, line in enumerate(lines)]


# --- lyrics to words ------------------------------------------------------
_REPEAT = re.compile(r"\s*[(\[]?\s*(?:x\s*(\d)|(\d)\s*x|\((\d)\))\s*[)\]]?\s*$", re.I)


@dataclass
class LyricLine:
    words: list[str]


def lyric_lines(text: str) -> list[LyricLine]:
    """Clean pasted lyrics: drop [Chorus]-style headings, expand "(x2)"."""
    out: list[LyricLine] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or re.fullmatch(r"[\[{(].*[\]})]\s*:?", line) and not line.startswith("("):
            continue
        times = 1
        m = _REPEAT.search(line)
        if m:
            times = max(1, min(8, int(next(g for g in m.groups() if g))))
            line = line[:m.start()].strip()
            if not line:       # "(x2)" alone repeats the line above
                out += [LyricLine(list(out[-1].words)) for _ in range(times - 1)] if out else []
                continue
        words = [w for w in line.split() if re.search(r"\w", w)]
        if words:
            out += [LyricLine(list(words)) for _ in range(times)]
    return out


def tokens(roman: str) -> list[int]:
    return [LETTERS[c] for c in aligner_text(roman)] or [STAR]


def time_lines(logp: np.ndarray, voice: np.ndarray, lines: list[list[tuple[str, str]]],
               partial: bool = False, isolated: bool = True) -> tuple[list[Word], set[int], int]:
    """Time (roman, native) words. Returns words, line-end indexes, skipped lines."""
    spans = viterbi(logp, [[tokens(r) for r, _ in line] for line in lines], partial)
    words: list[Word] = []
    ends: set[int] = set()
    skipped = 0
    for line, found in zip(lines, spans):
        if any(f is None for f in found):
            skipped += 1
            continue
        for (roman, native), (a, b, conf) in zip(line, found):
            words.append(Word(roman, a * FRAME, (b + 1) * FRAME, native, round(conf, 3)))
        ends.add(len(words) - 1)
    hold_notes(words, voice, 4.0 if isolated else MIX_HOLD)
    return words, ends, skipped


def loudness(voice: np.ndarray) -> np.ndarray:
    hop = int(FRAME * SPEECH_RATE)
    n = len(voice) // hop
    return np.sqrt((voice[:n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-12)


def hold_notes(words: list[Word], voice: np.ndarray, longest: float = 4.0) -> None:
    """The aligner marks where letters are spoken, not how long they are held.
    Stretch each word while the voice keeps sounding, up to the next word."""
    level = loudness(voice)
    for i, w in enumerate(words):
        limit = words[i + 1].start if i + 1 < len(words) else len(level) * FRAME
        a, b = int(w.start / FRAME), int(w.end / FRAME)
        floor = 0.2 * float(level[a:b + 1].max(initial=0.0))
        stop = min(len(level), int(min(limit, w.end + longest) / FRAME))
        while b < stop and level[b] > floor:
            b += 1
        w.end = max(w.start + MIN_WORD, min(limit, max(w.end, b * FRAME)))
        if 0 < limit - w.end < 0.12:      # close tiny gaps; they only cause flicker
            w.end = limit


def rough_times(voice: np.ndarray, lines: list[list[tuple[str, str]]]) -> tuple[list[Word], set[int]]:
    """Without the aligner: spread the lyrics over the parts that have sound."""
    level = loudness(voice)
    active = level > max(1e-4, 0.25 * float(np.percentile(level, 95)))
    heard = np.cumsum(active) * FRAME
    if not len(heard) or heard[-1] <= 0:
        heard = np.arange(1, len(level) + 1) * FRAME
    weights = [[len(r) + 1 for r, _ in line] for line in lines]
    total = sum(map(sum, weights))
    words, ends, done = [], set(), 0

    def at(share, side):
        return float(np.searchsorted(heard, share / total * heard[-1], side)) * FRAME

    for line, ws in zip(lines, weights):
        for (roman, native), k in zip(line, ws):
            a, b = at(done, "right"), at(done + k, "left")
            words.append(Word(roman, a, max(a + MIN_WORD, b), native, 0.0))
            done += k
        ends.add(len(words) - 1)
    for a, b in zip(words, words[1:]):
        b.start = max(b.start, a.start + MIN_WORD)
        a.end = max(a.start + MIN_WORD, min(a.end, b.start))
        b.end = max(b.end, b.start + MIN_WORD)
    return words, ends
