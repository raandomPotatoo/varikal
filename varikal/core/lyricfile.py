"""Timed lyrics as plain text, plus SRT and LRC.

Varikal's own format is meant to be edited by hand:

    [00:12.340 --> 00:15.900]
    <00:12.340>Njan <00:12.900>ninne <00:13.500>kandu
    = ഞാൻ നിന്നെ കണ്ടു

The ``=`` line (original script) is optional. A stamp with nothing after it
ends the word before it early. Write `` / `` for a line break. If you type
words without stamps they are spread evenly over the caption.
"""

from __future__ import annotations

import re

from .model import MIN_WORD, Cue, Word

HEADER = """\
# Varikal timed lyrics{lang}
# Edit freely and save; Varikal reloads this file when it changes.
#
# [caption start --> caption end]
# <word start>word <word start>word      a stamp on its own ends the word before it
# = the same words in their own script   (optional)
# " / " starts a new line on screen
"""

_TIME = r"(?:(\d+):)?(\d{1,3}):(\d{1,2}(?:[.,]\d{1,3})?)"
_CUE = re.compile(rf"^\[\s*{_TIME}\s*-+>\s*{_TIME}\s*\]$")
_STAMP = re.compile(rf"<\s*{_TIME}\s*>")


class LyricFileError(ValueError):
    pass


def _secs(h, m, s) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + float(s.replace(",", "."))


def clock(t: float, sep: str = ".", hours: bool = False) -> str:
    ms = max(0, round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    if hours or h:
        return f"{h:02}:{m:02}:{s:02}{sep}{ms:03}"
    return f"{m:02}:{s:02}{sep}{ms:03}"


# --- Varikal format -------------------------------------------------------
def dump(cues: list[Cue], language: str = "") -> str:
    out = [HEADER.format(lang=f" ({language})" if language else "")]
    for cue in cues:
        out.append(f"[{clock(cue.start)} --> {clock(cue.end)}]")
        parts = []
        for i, w in enumerate(cue.words):
            parts.append(f"<{clock(w.start)}>{w.text.replace('<', '‹').replace('>', '›')}")
            following = cue.words[i + 1].start if i + 1 < len(cue.words) else cue.end
            if following - w.end > 0.01:
                parts.append(f"<{clock(w.end)}>")
            if w.br and i + 1 < len(cue.words):
                parts.append("/")
        out.append(" ".join(parts))
        if any(w.native for w in cue.words):
            out.append("= " + " ".join(w.native or "_" for w in cue.words))
        out.append("")
    return "\n".join(out)


def parse(text: str) -> list[Cue]:
    cues: list[Cue] = []
    lines = text.lstrip("\ufeff").splitlines()
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line or line.startswith("#"):
            continue
        m = _CUE.match(line)
        if not m:
            raise LyricFileError(
                f"Line {i}: expected a caption time like [00:12.340 --> 00:15.900], found “{line[:40]}”")
        g = m.groups()
        start, end = _secs(*g[:3]), _secs(*g[3:])
        if end <= start:
            raise LyricFileError(f"Line {i}: the caption ends before it starts")
        body, native = [], ""
        while i < len(lines):
            line = lines[i].strip()
            if not line or line.startswith("["):
                break
            i += 1
            if line.startswith("="):
                native = line[1:].strip()
            elif not line.startswith("#"):
                body.append(line)
        words = _parse_words(" / ".join(body), start, end)
        if not words:
            continue
        natives = native.split()
        if len(natives) == len(words):
            for w, n in zip(words, natives):
                w.native = "" if n == "_" else n
        cue = Cue(words=words, start=start, end=end)
        cue.fit_words()
        cues.append(cue)
    cues.sort(key=lambda c: c.start)
    return cues


def _parse_words(body: str, start: float, end: float) -> list[Word]:
    pieces, pos, stamp = [], 0, None
    for m in _STAMP.finditer(body):
        pieces.append((stamp, body[pos:m.start()]))
        stamp, pos = _secs(*m.groups()), m.end()
    pieces.append((stamp, body[pos:]))

    words: list[Word] = []
    fixed: list[tuple[bool, bool]] = []  # was (start, end) written in the file?
    for stamp, chunk in pieces:
        tokens = chunk.split()
        real = [t for t in tokens if t != "/"]
        if stamp is not None and not real and words:
            words[-1].end = stamp
            fixed[-1] = (fixed[-1][0], True)
        first = True
        for tok in tokens:
            if tok == "/":
                if words:
                    words[-1].br = True
                continue
            known = first and stamp is not None
            words.append(Word(tok, stamp if known else 0.0, 0.0))
            fixed.append((known, False))
            first = False
    if not words:
        return []
    words[-1].br = False

    # Fill in the times that were not written, run by run.
    i = 0
    while i < len(words):
        j = i + 1
        while j < len(words) and not fixed[j][0] and not fixed[j - 1][1]:
            j += 1
        t0 = words[i].start if fixed[i][0] else (words[i - 1].end if i else start)
        if fixed[j - 1][1]:
            t1 = words[j - 1].end
        elif j < len(words) and fixed[j][0]:
            t1 = words[j].start
        else:
            t1 = end
        run = Cue(words[i:j], t0, max(t1, t0 + MIN_WORD * (j - i)))
        run.retime_evenly()
        i = j
    return words


# --- SRT ------------------------------------------------------------------
def dump_srt(cues: list[Cue]) -> str:
    return "\n".join(
        f"{n}\n{clock(c.start, ',', True)} --> {clock(c.end, ',', True)}\n{c.text}\n"
        for n, c in enumerate(cues, 1))


def parse_srt(text: str) -> list[Cue]:
    cues = []
    stamp = re.compile(rf"{_TIME}\s*-->\s*{_TIME}")
    for block in re.split(r"\n\s*\n", text.lstrip("\ufeff").replace("\r\n", "\n")):
        m = stamp.search(block)
        if not m:
            continue
        g = m.groups()
        body = re.sub(r"<[^>]+>|\{[^}]+\}", "", block[m.end():])
        body = body.split("\n", 1)[1] if "\n" in body else ""
        cue = _even_cue(body, _secs(*g[:3]), _secs(*g[3:]))
        if cue:
            cues.append(cue)
    return cues


def _even_cue(body: str, start: float, end: float) -> Cue | None:
    words = []
    for line in body.strip().splitlines():
        words += [Word(t, 0, 0) for t in line.split()]
        if words:
            words[-1].br = True
    if not words or end <= start:
        return None
    words[-1].br = False
    cue = Cue(words, start, end)
    cue.retime_evenly()
    return cue


# --- LRC ------------------------------------------------------------------
def dump_lrc(cues: list[Cue]) -> str:
    def lrc(t):
        cs = round(t * 100)
        return f"{cs // 6000:02}:{cs // 100 % 60:02}.{cs % 100:02}"

    return "\n".join(
        f"[{lrc(c.start)}]" + " ".join(f"<{lrc(w.start)}>{w.text}" for w in c.words) for c in cues) + "\n"


def parse_lrc(text: str) -> list[Cue]:
    rows = []
    for line in text.lstrip("\ufeff").splitlines():
        tags = re.findall(rf"\[{_TIME}\]", line)
        body = re.sub(r"\[[^\]]*\]", "", line).strip()
        rows += [(_secs(*t), body) for t in tags]
    rows.sort()
    cues = []
    for i, (t, body) in enumerate(rows):
        if not body:
            continue
        plain = _STAMP.sub(" ", body).split()
        limit = t + 1.0 + 0.5 * len(plain)
        end = min(limit, rows[i + 1][0]) if i + 1 < len(rows) else limit
        if end <= t:
            continue
        words = _parse_words(body, t, end)
        if words:
            cue = Cue(words, t, end)
            cue.fit_words()
            cues.append(cue)
    return cues


def load_any(name: str, text: str) -> list[Cue]:
    """Read timed lyrics from a .srt, .lrc or Varikal text file."""
    lower = name.lower()
    if lower.endswith(".srt"):
        return parse_srt(text)
    if lower.endswith(".lrc"):
        return parse_lrc(text)
    return parse(text)


def is_timed(name: str, text: str) -> bool:
    return (name.lower().endswith((".srt", ".lrc"))
            or any(_CUE.match(line.strip()) for line in text.splitlines()))
