"""Cutting and rearranging, checked on the numbers alone."""

import json
import random

import pytest

from varikal.core import edit
from varikal.core.model import Cue, Project, Shot, Sound, Word


def make(extra=False) -> Project:
    p = Project(video="v.mp4")
    p.shots[0].end = p.sounds[0].end = 20.0
    if extra:
        p.sounds.append(Sound(path="song.wav", end=30.0, id="song", name="Song"))
    p.cues = [Cue.from_words([Word(f"a{i}", i * 2 + 0.2, i * 2 + 0.9), Word(f"b{i}", i * 2 + 1.0, i * 2 + 1.7)]) for i in range(10)]
    return p


def play(p: Project, t: float):
    """What is on at ``t``: seconds into the picture's file, into the sound's file, and the word."""
    hit = lambda lane: next((round(x.begin + t - x.offset, 3) for x in lane if x.offset <= t < x.stop), None)
    word = next((w.text for c in p.cues for w in c.words if w.start <= t < w.end), None)
    return hit(p.shots), hit([s for s in p.sounds if not s.extra]), word


def sane(p: Project):
    for lane in p.tracks().values():
        for a, b in zip(lane, lane[1:]):
            assert a.stop <= b.offset + 2e-3
        assert all(x.long > 0 and x.begin >= -1e-6 for x in lane)
    ids = [x.id for x in p.pieces()]
    assert len(set(ids)) == len(ids)
    for c in p.cues:
        assert c.words and c.start <= c.words[0].start + 1e-6 and c.words[-1].end <= c.end + 1e-6


def test_cut_changes_nothing_you_can_see():
    p = make()
    before = [play(p, t / 10 + 0.05) for t in range(200)]
    right = edit.cut(p, 7.0)
    assert [x.track for x in right] == ["video", "original"] and len(p.shots) == len(p.sounds) == 2
    assert [play(p, t / 10 + 0.05) for t in range(200)] == before and p.linked
    assert edit.cut(p, 7.04) == [], "no slivers"
    sane(p)


def test_delete_closes_up_and_takes_its_captions():
    p = make()
    edit.cut(p, 4.0)
    edit.cut(p, 8.0)
    edit.delete(p, p.shots[1].id)
    assert p.length(type("I", (), {"has_video": True})) == pytest.approx(16.0)
    assert [c.words[0].text for c in p.cues] == ["a0", "a1", "a4", "a5", "a6", "a7", "a8", "a9"]
    assert play(p, 4.5) == (8.5, 8.5, "a4")
    sane(p)


def test_delete_can_leave_a_gap():
    p = make()
    edit.cut(p, 4.0)
    edit.cut(p, 8.0)
    edit.delete(p, p.shots[1].id, close=False)
    assert play(p, 5.0) == (None, None, None) and play(p, 8.5) == (8.5, 8.5, "a4")
    assert edit.close_gaps(p) == 1 and play(p, 4.5) == (8.5, 8.5, "a4")
    sane(p)


def test_music_plays_on_under_a_cut_picture():
    p = make(extra=True)
    edit.cut(p, 4.0, "video")
    edit.cut(p, 8.0, p.shots[1].id)
    edit.delete(p, p.shots[1].id)
    song = p.sound("song")
    assert (song.offset, song.begin, song.end) == (0.0, 0.0, 30.0)
    assert play(p, 4.5) == (8.5, 8.5, "a4")
    # If the lyrics belong to the music, they stay on it.
    p = make(extra=True)
    p.sounds[0].muted = True
    words = [w.start for c in p.cues for w in c.words]
    edit.cut(p, 4.0, "video")
    edit.delete(p, "video")
    assert [w.start for c in p.cues for w in c.words] == words


def test_removing_a_stretch_splits_a_caption_by_its_words():
    p = make()
    edit.remove(p, 2.95, 5.0)       # b1 and a2 are inside; b2 starts right there
    c = p.cues[1]
    assert [w.text for w in c.words] == ["a1"] and c.end <= 2.96
    assert [w.text for w in p.cues[2].words] == ["b2"] and p.cues[2].start == pytest.approx(2.95)
    sane(p)


def test_keep_only():
    p = make(extra=True)
    edit.keep_only(p, 6.0, 10.0)
    assert play(p, 0.5) == (6.5, 6.5, "a3") and len(p.cues) == 2
    assert p.sound("song").begin == pytest.approx(6.0) and p.sound("song").long == pytest.approx(4.0)
    sane(p)


def test_trim_to_playhead_and_edges():
    p = make()
    assert edit.trim_to(p, "video", 3.0, "start") and play(p, 0.1)[:2] == (3.1, 3.1)
    p.linked = True
    ids, lo, hi = edit.edge_limits(p, p.shots[0].id, "end", lambda x: 20.0)
    assert len(ids) == 2 and hi == pytest.approx(17.0)      # no further than the file goes
    edit.move_edge(p, ids, "end", 10.0)
    assert p.shots[0].end == pytest.approx(13.0) == p.sounds[0].end
    ids, lo, hi = edit.edge_limits(p, p.shots[0].id, "end", lambda x: 20.0)
    edit.move_edge(p, ids, "end", hi)
    assert p.shots[0].end == pytest.approx(20.0), "trimmed parts come back"
    sane(p)


def test_reorder_and_duplicate():
    p = make()
    edit.cut(p, 4.0)
    edit.cut(p, 8.0)
    a, b, c = (x.id for x in p.shots)
    edit.reorder(p, a, 8.0)
    assert [x.id for x in p.shots] == [b, a, c]
    assert play(p, 0.5) == (4.5, 4.5, "a2") and play(p, 4.5) == (0.5, 0.5, "a0") and play(p, 8.5) == (8.5, 8.5, "a4")
    edit.reorder(p, a, 0.0)
    assert play(p, 0.5) == (0.5, 0.5, "a0") and play(p, 4.5) == (4.5, 4.5, "a2")
    new = edit.duplicate(p, b)
    assert p.piece(new).offset == pytest.approx(8.0)
    assert play(p, 8.5) == (4.5, 4.5, "a2") and play(p, 12.5) == (8.5, 8.5, "a4")
    sane(p)


def test_insert_another_video_in_the_middle():
    p = make()
    edit.insert(p, [Shot(path="w.mp4", end=3.0), Sound(path="w.mp4", end=3.0, lane="original")], 6.0)
    assert play(p, 5.9)[0] == 5.9 and play(p, 6.5)[:2] == (0.5, 0.5) and play(p, 9.5) == (6.5, 6.5, "a3")
    edit.insert(p, [Shot(path="w.mp4", end=2.0)])
    assert p.shots[-1].offset == pytest.approx(23.0)
    sane(p)


def test_many_random_edits_keep_picture_sound_and_words_together():
    """While linked, whatever is done, the same moment of the file is seen, heard and read."""
    for seed in range(150):
        r, p = random.Random(seed), make()
        for _ in range(12):
            long = max((s.stop for s in p.shots), default=0)
            if long < 1:
                break
            t, one = r.uniform(0, long), r.choice(p.shots).id
            what = r.choice(["cut", "cut", "delete", "gap", "range", "trim", "order", "copy", "close"])
            if what == "cut":
                edit.cut(p, t, one if r.random() < 0.3 else "")
            elif what in ("delete", "gap") and len(p.shots) > 1:
                edit.delete(p, one, what == "delete")
            elif what == "range":
                edit.remove(p, t, t + r.uniform(0.2, 2))
            elif what == "trim" and p.linked:
                edit.trim_to(p, one, t, r.choice(["start", "end"]))
            elif what == "order" and edit.seams(p, one):
                edit.reorder(p, one, r.choice(edit.seams(p, one)))
            elif what == "copy" and p.linked:
                edit.duplicate(p, one)
            elif what == "close":
                edit.close_gaps(p)
            sane(p)
            for c in p.cues:
                for w in c.words:
                    t = (w.start + w.end) / 2
                    seen, heard, _ = play(p, t)
                    assert seen == heard, (seed, what)
                    if heard is not None and w.end - w.start > 0.5:
                        i = int(w.text[1:])
                        assert i * 2 - 0.15 < heard < i * 2 + 2.1, (seed, what, w.text, heard)


def test_old_projects_open(tmp_path):
    f = tmp_path / "x.varikal"
    f.write_text(json.dumps({"format": 2, "video": "v.mp4", "video_offset": 0.5,
                             "sounds": [{"id": "original", "offset": 0.0}, {"id": "s", "path": "a.wav", "offset": 1.5}]}), "utf-8")
    p = Project.load(f)
    assert p.shots[0].offset == 0.5 and p.shots[0].link == p.sounds[0].link == "first"
    assert p.sounds[1].extra and p.sounds[1].path == str(tmp_path / "a.wav")
    edit_me = p.shots[0]
    edit_me.end = p.sounds[0].end = 10.0
    edit.cut(p, 5.0)
    p.save()
    q = Project.load(f)
    assert q.shots == p.shots and q.sounds == p.sounds and q.linked


def test_dragging_an_end_pushes_what_follows_and_brings_back_what_was_trimmed():
    p = make(extra=True)
    edit.cut(p, 4.0, "video")
    edit.cut(p, 8.0, p.shots[1].id)
    mid, long_of = p.shots[1].id, lambda x: 20.0
    edit.stretch(p, mid, "end", 6.0, long_of)
    assert play(p, 6.5) == (8.5, 8.5, "a4") and [round(x.offset, 3) for x in p.shots] == [0, 4, 6]
    edit.stretch(p, mid, "end", 8.0, long_of)
    assert play(p, 8.5)[:2] == (8.5, 8.5) and play(p, 6.5)[:2] == (6.5, 6.5)
    edit.stretch(p, mid, "start", 5.0, long_of)
    assert play(p, 4.5)[:2] == (5.5, 5.5) and play(p, 7.5) == (8.5, 8.5, "a4")
    edit.stretch(p, mid, "start", -99.0, long_of)           # as far back as the file goes
    assert play(p, 4.5)[:2] == (0.5, 0.5) and play(p, 12.5) == (8.5, 8.5, "a4")
    assert p.sound("song").long == 30.0 and p.sound("song").offset == 0.0
    sane(p)


def test_an_extra_sound_never_moves_the_video():
    p = make(extra=True)
    shots, cues = [(s.offset, s.end) for s in p.shots], [c.start for c in p.cues]
    edit.stretch(p, "song", "end", 10.0, lambda x: 30.0)
    edit.trim_to(p, "song", 2.0, "start")
    assert (p.sound("song").offset, p.sound("song").stop) == (2.0, 10.0)
    edit.cut(p, 5.0, "song")
    edit.delete(p, "song")
    edit.delete(p, "original")                              # captions outlive the sound they came from
    assert [(s.offset, s.end) for s in p.shots] == shots and [c.start for c in p.cues] == cues
    assert [(s.offset, s.lane) for s in p.sounds] == [(5.0, "song")]


def test_unlinked_random_edits_never_overlap():
    """Whatever is moved apart or deleted on its own, no two pieces of a track end up on top of each other."""
    long_of = lambda x: 30.0 if x.path else 20.0
    for seed in range(300):
        r, p = random.Random(seed), make(extra=True)
        for _ in range(14):
            p.linked = r.random() < 0.5
            one, t = r.choice(p.pieces()).id, r.uniform(0, 20)
            what = r.choice(["cut", "cut", "delete", "range", "trim", "stretch", "order", "copy", "close"])
            if what == "cut":
                edit.cut(p, t, one if r.random() < 0.6 else "")
            elif what == "delete" and len(p.shots) > 1:
                edit.delete(p, one, r.random() < 0.7)
            elif what == "range":
                edit.remove(p, t, t + r.uniform(0.2, 2))
            elif what == "trim":
                edit.trim_to(p, one, t, r.choice(["start", "end"]))
            elif what == "stretch":
                edit.stretch(p, one, r.choice(["start", "end"]), t, long_of)
            elif what == "order" and edit.seams(p, one):
                edit.reorder(p, one, r.choice(edit.seams(p, one)))
            elif what == "copy":
                edit.duplicate(p, one)
            elif what == "close":
                edit.close_gaps(p)
            try:
                sane(p)
                assert all(x.end <= long_of(x) + 1e-6 for x in p.pieces())
            except AssertionError as e:
                raise AssertionError((seed, what, p.linked, [(x.track, x.offset, x.begin, x.end) for x in p.pieces()]))
            if not p.shots or not p.sounds:
                break


def test_music_is_only_cut_when_it_carries_the_lyrics():
    p = make(extra=True)
    edit.cut(p, 4.0)
    assert len([s for s in p.sounds if s.extra]) == 1
    p = make(extra=True)
    p.sounds[0].muted = True
    edit.cut(p, 4.0)
    edit.cut(p, 8.0)
    edit.delete(p, p.shots[1].id)
    song = [s for s in p.sounds if s.extra]
    assert [(s.offset, s.begin) for s in song] == [(0, 0), (4, 8)] and play(p, 4.5) == (8.5, 8.5, "a4")


def test_a_sound_whose_file_is_missing_survives_editing():
    p = make()
    p.sounds.append(Sound(path="gone.wav", offset=1.0, id="gone"))      # its length was never known
    edit.cut(p, 5.0)
    edit.delete(p, p.shots[1].id)
    assert p.sound("gone") is not None
