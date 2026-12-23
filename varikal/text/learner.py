"""Learns how you spell, from every correction you make.

Two kinds of memory, both stored in one readable JSON file on this computer:

* words   - this native word is spelled exactly like this
* units   - this sound, in this position, is usually spelled like this. Counts
            from your edits compete with the built-in default, so a habit
            generalises to new words after a few consistent examples.
* mishears - the recogniser wrote X and you replaced it with a different word
            Y. After the same fix happens twice it is applied automatically.
"""

from __future__ import annotations

import json
import os
from difflib import SequenceMatcher
from pathlib import Path

from .phonetic import similarity
from .romanize import Romanizer, Unit, normalize, script_of, split_punct, to_units

PRIOR = 2.0            # how many corrections the built-in spelling is worth
MAX_PIECE = 4          # longest spelling of one unit
SAME_WORD = 0.6        # similarity above which an edit is a spelling preference
MISHEAR_REPEATS = 2


class SpellingLearner:
    def __init__(self, path: str | Path | None = None):
        self.path = Path(path) if path else None
        self.words: dict[str, str] = {}
        self.units: dict[str, dict[str, float]] = {}
        self.mishears: dict[str, dict[str, int]] = {}
        if self.path and self.path.exists():
            try:
                d = json.loads(self.path.read_text("utf-8"))
                self.words = d.get("words", {})
                self.units = d.get("units", {})
                self.mishears = d.get("mishears", {})
            except (ValueError, OSError):
                # Never lose what was learned: keep the unreadable file aside.
                os.replace(self.path, self.path.with_suffix(".damaged.json"))

    def save(self) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(
            {"words": self.words, "units": self.units, "mishears": self.mishears},
            ensure_ascii=False, indent=1), "utf-8")
        os.replace(tmp, self.path)

    # --- use --------------------------------------------------------------
    def known_word(self, native: str) -> str | None:
        return self.words.get(normalize(native))

    def spell(self, unit: Unit) -> str:
        seen = self.units.get(unit.key)
        if not seen:
            return unit.roman
        scores = dict(seen)
        scores[unit.roman] = scores.get(unit.roman, 0) + PRIOR
        return max(scores, key=scores.get)

    def fix_mishear(self, heard: str) -> str:
        """Replace a word the recogniser keeps getting wrong."""
        head, core, tail = split_punct(heard)
        options = self.mishears.get(core.lower())
        if options:
            best = max(options, key=options.get)
            if options[best] >= MISHEAR_REPEATS and options[best] > sum(options.values()) / 2:
                return head + best + tail
        return heard

    def vocabulary(self, limit: int = 60) -> list[str]:
        """Words worth hinting to the recogniser, most recent first."""
        out: list[str] = []
        fixes = [max(o, key=o.get) for o in self.mishears.values() if o]
        for w in [*reversed(fixes), *reversed(self.words.values())]:
            if w not in out:
                out.append(w)
        return out[:limit]

    # --- learn ------------------------------------------------------------
    def learn(self, native: str, before: str, after: str) -> str | None:
        """Take in one edited word. Returns what was learned, for display."""
        _, native, _ = split_punct(normalize(native))
        _, before, _ = split_punct(before)
        _, after, _ = split_punct(after)
        if not after or after.lower() == before.lower() or script_of(after):
            return None
        lang = script_of(native)
        if lang and similarity(Romanizer().word(native), after) >= SAME_WORD:
            spelled = after if after[:1].islower() else after.lower()
            self.words.pop(native, None)
            self.words[native] = spelled
            for unit, piece in align_units(to_units(native, lang), spelled):
                counts = self.units.setdefault(unit.key, {})
                counts[piece] = counts.get(piece, 0) + 1
            return f"{native} is spelled {spelled}"
        if before:
            counts = self.mishears.setdefault(before.lower(), {})
            counts[after] = counts.get(after, 0) + 1
            return f"“{before}” was really “{after}”"
        return None

    def forget_word(self, native: str) -> None:
        self.words.pop(native, None)

    def forget_mishear(self, heard: str) -> None:
        self.mishears.pop(heard, None)

    def reset(self) -> None:
        self.words, self.units, self.mishears = {}, {}, {}


def align_units(units: list[Unit], spelled: str) -> list[tuple[Unit, str]]:
    """Work out which letters of ``spelled`` belong to which unit.

    Dynamic programme over (unit, letters used); each unit may take 0-4 letters
    at a cost equal to how far they are from its default spelling.
    """
    n, m = len(units), len(spelled)
    inf = float("inf")
    cost = [[inf] * (m + 1) for _ in range(n + 1)]
    back = [[0] * (m + 1) for _ in range(n + 1)]
    cost[0][0] = 0.0
    for i, u in enumerate(units, 1):
        for j in range(m + 1):
            for k in range(min(MAX_PIECE, j) + 1):
                before = cost[i - 1][j - k]
                if before == inf:
                    continue
                c = before + _piece_cost(u.roman, spelled[j - k:j])
                if c < cost[i][j]:
                    cost[i][j], back[i][j] = c, k
    if cost[n][m] == inf:
        return []
    out, j = [], m
    for i in range(n, 0, -1):
        k = back[i][j]
        out.append((units[i - 1], spelled[j - k:j]))
        j -= k
    return out[::-1]


_VOWELS = set("aeiou")


def _piece_cost(default: str, piece: str) -> float:
    if default == piece:
        return 0.0
    if not default or not piece:
        return 0.9 * max(len(default), len(piece))
    same = SequenceMatcher(None, default, piece, autojunk=False).ratio()
    crossed = (default[0] in _VOWELS) != (piece[0] in _VOWELS) or \
        any((c in _VOWELS) != (default[0] in _VOWELS) for c in piece)
    return (1 - same) * max(len(default), len(piece)) + (1.5 if crossed else 0.0)
