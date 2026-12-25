"""Writes what the PC program answers to many questions, so the Kotlin copy can be held against it.

Run from the repository's main folder:  python android/tools/golden.py
"""
import json
import random
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import numpy as np

from varikal.core import edit, lyricfile, segment
from varikal.core.model import Cue, Frame, Grade, Project, Shot, Sound, Style, Word
from varikal.media import grade
from varikal.ml import align
from varikal.text import phonetic
from varikal.text.romanize import Romanizer

OUT = Path("android/app/src/test/resources/golden")
OUT.mkdir(parents=True, exist_ok=True)
R = random.Random(7)


def shape(p):
    """Everything but the ids, which are random; links become the number of the first piece they appear on."""
    links = {}
    rows = [[x.track == "video", x.path, round(x.offset, 5), round(x.begin, 5), round(x.end, 5), round(x.fade_in, 5), round(x.fade_out, 5),
             round(x.speed, 5), links.setdefault(x.link, len(links)) if x.link else -1] for x in p.pieces()]
    cues = [[round(c.start, 5), round(c.end, 5), [[w.text, round(w.start, 5), round(w.end, 5), w.br] for w in c.words]] for c in p.cues]
    return {"pieces": rows, "cues": cues, "linked": p.linked}


def start(extra):
    p = Project(video="v.mp4")
    p.shots[0].end = p.sounds[0].end = 20.0
    if extra:
        p.sounds.append(Sound(path="song.wav", end=30.0, id="song", name="Song"))
    p.cues = [Cue([Word(f"a{i}", i * 2 + .2, i * 2 + .9), Word(f"b{i}", i * 2 + 1., i * 2 + 1.7)], i * 2 + .2, i * 2 + 1.7, id=f"c{i}") for i in range(10)]
    return p


def edits():
    out = []
    for n in range(160):
        p = start(n % 2)
        steps = []
        first = json.loads(json.dumps(asdict(p), default=str))
        for _ in range(8):
            all_ = p.pieces()
            if not all_:
                break
            i = R.randrange(len(all_))
            one = all_[i]
            t = round(R.uniform(0, 22), 2)
            kind = R.choice(["cut", "cut", "cutone", "delete", "gapdelete", "trim", "stretch", "reorder", "speed", "duplicate", "insert",
                             "gaps", "remove", "keep", "link", "pushend", "pushmove", "pushword", "over"])
            side = R.choice(["start", "end"])
            step = dict(kind=kind, i=i, t=t, side=side, x=0.0)
            long_of = lambda s: 30.0 if s.path == "song.wav" else 20.0
            c = R.randrange(len(p.cues)) if p.cues else -1
            step["c"] = c
            if kind == "cut": edit.cut(p, t)
            elif kind == "cutone": edit.cut(p, t, one.id)
            elif kind == "delete": edit.delete(p, one.id)
            elif kind == "gapdelete": edit.delete(p, one.id, False)
            elif kind == "trim": edit.trim_to(p, one.id, t, side)
            elif kind == "stretch": edit.stretch(p, one.id, side, t, long_of)
            elif kind == "reorder":
                s = edit.seams(p, one.id)
                step["x"] = R.randrange(len(s)) if s else -1
                if s: edit.reorder(p, one.id, s[step["x"]])
            elif kind == "speed":
                step["x"] = R.choice([.5, .75, 1.5, 2.])
                edit.set_speed(p, one.id, step["x"])
            elif kind == "duplicate": edit.duplicate(p, one.id)
            elif kind == "insert": edit.insert(p, [Shot(path="n.mp4", end=3.0), Sound(path="n.mp4", end=3.0, lane="original")], t)
            elif kind == "over" and p.shots: edit.lay_over(p, Shot(path="o.mp4", offset=t, end=4.0))
            elif kind == "gaps": edit.close_gaps(p)
            elif kind == "remove":
                step["x"] = round(t + R.uniform(.2, 3), 2)
                edit.remove(p, t, step["x"])
            elif kind == "keep":
                step["x"] = round(t + R.uniform(5, 12), 2)
                edit.keep_only(p, t, step["x"])
            elif kind == "link": p.linked = not p.linked
            elif kind == "pushend" and c >= 0: edit.push_end(p, p.cues[c].id, side, t, 40.0)
            elif kind == "pushmove" and c >= 0: edit.push_move(p, {p.cues[c].id}, t - 11, 40.0)
            elif kind == "pushword" and c >= 0: edit.push_word(p, p.cues[c].id, len(p.cues[c].words) - 1, side, t, 40.0)
            step["after"] = shape(p)
            steps.append(step)
        out.append({"start": first, "steps": steps})
    return out


WORDS = Path("tests/test_text.py").read_text("utf-8")
import re
native = sorted(set(re.findall(r"[\u0900-\u097F\u0B80-\u0BFF\u0D00-\u0D7F\u200c\u200d]+", WORDS + Path("varikal/text/romanize.py").read_text("utf-8"))))
native += [w + "।" for w in native[:5]] + ["“" + w + "”," for w in native[5:12]]
rz = Romanizer()
text = {"roman": {w: rz.word(w) for w in native},
        "skeleton": {w: phonetic.skeleton(w) for w in [rz.word(w) for w in native] + ["Njaan", "zhagham", "phoolon", "xyz", "queen's"]},
        "cer": [[a, b, phonetic.cer(a, b)] for a, b in (("njan ninne", "njaan ninne"), ("", "a"), ("Hello, world", "hello world"))],
        "lines": [[s, [l.words for l in align.lyric_lines(s)]] for s in ("[Chorus]\nla la (x2)\n\n(x3)\n(oh yes)\n- -\nend 2x", "a b\n{Verse}:\nc (2)")]}

cues = [Cue([Word("Malare", .5, 1.2, "മലരേ"), Word("ninne", 1.25, 2.0, "", br=True), Word("kaanaathirunnaal", 2.4, 3.6, "കാണാതിരുന്നാൽ")], .5, 3.9),
        Cue([Word("a<b", 65.0, 65.5), Word("c", 65.5, 66)], 65, 66)]
own = lyricfile.dump(cues, "Malayalam")
messy = "[00:01 --> 00:05]\nhello there <00:03.5>my friend <00:04.2>\n\n[0:1:02.5 --> 0:1:09]\nfirst line\nsecond line\n= _ x y z\n"
srt = lyricfile.dump_srt(cues); lrc = lyricfile.dump_lrc(cues)
plain = "[ar:x]\n[00:01.00]la la la\n[00:04.00][00:09.00]again and again\n[00:12.00]\n"
flat = lambda cs: [[c.start, c.end, [[w.text, w.start, w.end, w.br, w.native] for w in c.words]] for c in cs]
files = {"dump": own, "srt": srt, "lrc": lrc, "cues": [asdict(c) for c in cues], "own": flat(lyricfile.parse(own)), "messy": messy,
         "messy_is": flat(lyricfile.parse(messy)), "srt_is": flat(lyricfile.parse_srt(srt)), "lrc_is": flat(lyricfile.parse_lrc(lrc)), "plain": plain,
         "plain_is": flat(lyricfile.parse_lrc(plain))}

texts = []
for _ in range(80):
    base = [R.choice("la mi re ninne malare po va".split()) for _ in range(R.randrange(1, 7))]
    c = Cue([Word(w, i * .5, i * .5 + .4) for i, w in enumerate(base)], 0, len(base) * .5)
    new = list(base)
    for _ in range(R.randrange(1, 4)):
        k = R.randrange(len(new) + 1)
        op = R.choice("ids")
        if op == "i" or not new: new.insert(k, R.choice("oh ah malare ente".split()))
        elif op == "d" and len(new) > 1: new.pop(k % len(new))
        else: new[k % len(new)] = R.choice("poove kannil re".split())
    line = "".join(w + R.choice([" ", " ", "\n"]) for w in new)
    d = deepcopy(c); d.set_text(line)
    texts.append([asdict(c), line, flat([d])])
segs = []
for _ in range(40):
    t, ws = 0.0, []
    for _ in range(R.randrange(1, 40)):
        t += R.choice([0, .05, .1, .3, .9]); e = t + R.uniform(.1, .7)
        ws.append(Word("x" * R.randrange(1, 11), round(t, 3), round(e, 3))); t = e
    ends = sorted(R.sample(range(len(ws)), min(len(ws), 3)))
    segs.append([[asdict(w) for w in ws], ends, flat(segment.build_cues(deepcopy(ws), 6, 30, set(ends)))])

curves = []
for name, over in {**grade.PRESETS, "a": dict(brightness=60, warmth=-40, tint=30, shadows=-50, highlights=70), "b": dict(contrast=-80, curves={**Grade().curves, "r": [[0, .2], [.3, .1], [.7, .9], [1, 1]]})}.items():
    over = dict(over)
    if "curves" in over: over["curves"] = {**Grade().curves, **over["curves"]}
    g = Grade(**over)
    curves.append([asdict(g), grade.channel_curves(g, 33).tolist()])
frames = [[s, w, h, list(Frame(shape=s).size(w, h))] for s in ("original", "9:16", "4:5", "1:1", "16:9") for w, h in ((1920, 1080), (1080, 1920), (718, 1280), (640, 480))]

np.random.seed(3)
vit = []
for k in range(12):
    lines = [[[int(x) for x in np.random.randint(1, 6, np.random.randint(1, 5))] for _ in range(np.random.randint(1, 4))] for _ in range(np.random.randint(1, 4))]
    if k % 4 == 3: lines[0][0] = [align.STAR]
    logp = np.random.normal(0, 1.5, (60, 7)); logp[:, 0] += 1; logp -= np.log(np.exp(logp).sum(1, keepdims=True))
    logp = logp.round(4)
    for partial, free in ((False, False), (False, True), (True, True)):
        vit.append(dict(logp=logp.tolist(), lines=lines, partial=partial, free=free, out=[[list(x) if x else None for x in l] for l in align.viterbi(logp, lines, partial, free)]))

voice = np.concatenate([np.random.normal(0, a, 16000).astype(np.float32) for a in (.3, .02, .2, .25, .001)])
held = [Word("a", .1, .4), Word("b", 2.1, 2.3), Word("c", 3.9, 4.0)]
align.hold_notes(held, voice)
rough = align.rough_times(voice, [[("aa", ""), ("bbb", "")], [("c", "")]])
hold = dict(voice=[round(float(x), 5) for x in voice[::1]], out=[[w.start, w.end] for w in held], rough=[[w.start, w.end] for w in rough[0]])

for name, what in dict(edits=edits(), text=text, files=files, texts=texts, segments=segs, curves=curves, frames=frames, viterbi=vit, hold=hold).items():
    (OUT / f"{name}.json").write_text(json.dumps(what, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(name, (OUT / f"{name}.json").stat().st_size)
