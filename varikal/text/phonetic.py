"""Compare romanised words by sound, so "njaan" and "njan" count as the same."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

_FOLDS = [
    (r"[^a-z]", ""), (r"zh", "l"), (r"(?<=[kgcjtdpbs])h", ""), (r"ph|f", "p"), (r"w", "v"),
    (r"aa+", "a"), (r"ee+|ii+|ea", "i"), (r"oo+|uu+", "u"), (r"ae|ay|ai|ei|ey", "e"), (r"q", "k"),
    (r"z", "j"), (r"x", "ks"), (r"n(?=[gj])", ""), (r"(.)\1+", r"\1"),
    (r"[gk]", "k"), (r"[td]", "t"), (r"[pb]", "p"), (r"[cj]", "c"),
]
_FOLDS = [(re.compile(p), r) for p, r in _FOLDS]


def skeleton(word: str) -> str:
    s = word.lower()
    for pattern, repl in _FOLDS:
        s = pattern.sub(repl, s)
    return s


def similarity(a: str, b: str) -> float:
    """1.0 for the same sounds, 0.0 for nothing in common."""
    sa, sb = skeleton(a), skeleton(b)
    if not sa or not sb:
        return float(a.lower() == b.lower())
    return SequenceMatcher(None, sa, sb, autojunk=False).ratio()


def aligner_text(word: str) -> str:
    """Only the letters the forced aligner knows."""
    return re.sub(r"[^a-z']", "", word.lower().replace("’", "'"))


def cer(reference: str, hypothesis: str) -> float:
    """Character error rate, ignoring case, spacing runs and punctuation."""
    def clean(s):
        return " ".join(re.sub(r"[^\w\s']", " ", s.lower()).split())

    r, h = clean(reference), clean(hypothesis)
    row = list(range(len(h) + 1))
    for i, cr in enumerate(r, 1):
        prev, row[0] = row[0], i
        for j, ch in enumerate(h, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (cr != ch))
    return row[-1] / max(1, len(r))
