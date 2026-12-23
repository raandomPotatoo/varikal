"""Group timed words into captions that suit a phone screen."""

from __future__ import annotations

from .model import Cue, Word

GAP = 0.65       # a pause this long starts a new caption
LINGER = 0.25    # hold a caption briefly after its last word


def build_cues(words: list[Word], max_words: int = 6, max_chars: int = 30,
               line_ends: set[int] | None = None) -> list[Cue]:
    """Split words into captions.

    ``line_ends`` holds indexes of words that end a lyric line; those always
    end a caption. Long runs are halved rather than leaving a lone last word.
    """
    line_ends = line_ends or set()
    groups: list[list[Word]] = []
    current: list[Word] = []
    for i, w in enumerate(words):
        if current and w.start - current[-1].end > GAP:
            groups.append(current)
            current = []
        current.append(w)
        if i in line_ends:
            groups.append(current)
            current = []
    if current:
        groups.append(current)

    cues = [Cue.from_words(part) for g in groups for part in _halve(g, max_words, max_chars)]
    add_linger(cues)
    return cues


def _halve(words: list[Word], max_words: int, max_chars: int) -> list[list[Word]]:
    chars = sum(len(w.text) + 1 for w in words) - 1
    if len(words) < 2 or (len(words) <= max_words and chars <= max_chars):
        return [words]
    # Prefer the split nearest the middle, favouring natural pauses.
    mid = chars / 2
    best, cut, seen = None, 1, 0
    for i in range(1, len(words)):
        seen += len(words[i - 1].text) + 1
        cost = abs(seen - mid) - 25 * min(0.4, max(0.0, words[i].start - words[i - 1].end))
        if best is None or cost < best:
            best, cut = cost, i
    return _halve(words[:cut], max_words, max_chars) + _halve(words[cut:], max_words, max_chars)


def add_linger(cues: list[Cue]) -> None:
    for i, c in enumerate(cues):
        limit = cues[i + 1].start if i + 1 < len(cues) else c.end + LINGER
        c.end = max(c.end, min(c.end + LINGER, limit))


def split_cue(cue: Cue, t: float) -> tuple[Cue, Cue] | None:
    """Cut a caption in two at the word boundary nearest to ``t``."""
    if len(cue.words) < 2:
        return None
    k = min(range(1, len(cue.words)), key=lambda i: abs(cue.words[i].start - t))
    left, right = cue.words[:k], cue.words[k:]
    left[-1].br = False
    a = Cue(left, cue.start, right[0].start, style=dict(cue.style), edited=cue.edited)
    b = Cue(right, right[0].start, cue.end, style=dict(cue.style), edited=cue.edited)
    return a, b


def merge_cues(cues: list[Cue]) -> Cue:
    cues = sorted(cues, key=lambda c: c.start)
    merged = Cue([w for c in cues for w in c.words], cues[0].start, max(c.end for c in cues),
                 style=dict(cues[0].style), edited=any(c.edited for c in cues))
    merged.fit_words()
    return merged
