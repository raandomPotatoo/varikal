import json
import os

import pytest

from varikal.core import lyricfile as lf
from varikal.core.model import AudioFx, Cue, Project, Style, Word
from varikal.core.segment import build_cues, merge_cues, split_cue


def cue(text="njan ninne kandu", start=1.0, end=4.0):
    c = Cue([Word(t, 0, 0) for t in text.split()], start, end)
    c.retime_evenly()
    return c


def ok(c):
    lo = c.start
    for w in c.words:
        assert lo - 1e-6 <= w.start < w.end <= c.end + 1e-6
        lo = w.end


def test_round_trip_keeps_words_times_breaks_and_script():
    c = cue()
    c.words[0].end -= 0.2
    c.words[0].br = True
    c.words[1].native = "നിന്നെ"
    back = lf.parse(lf.dump([c], "Malayalam"))[0]
    assert back.text == "njan\nninne kandu"
    assert [w.native for w in back.words] == ["", "നിന്നെ", ""]
    for a, b in zip(c.words, back.words):
        assert abs(a.start - b.start) < 0.002 and abs(a.end - b.end) < 0.002


def test_hand_written_words_without_stamps():
    c = lf.parse("[00:01.000 --> 00:03.000]\none two <00:02.500>three")[0]
    assert [w.text for w in c.words] == ["one", "two", "three"]
    assert c.words[1].end == pytest.approx(2.5)
    ok(c)


def test_bad_line_names_its_number():
    with pytest.raises(lf.LyricFileError, match="Line 2"):
        lf.parse("# hi\nnonsense here")


def test_srt_and_lrc():
    cues = [cue(), cue("vaa vaa", 5, 6)]
    srt = lf.parse_srt(lf.dump_srt(cues))
    assert [c.text for c in srt] == [c.text for c in cues]
    lrc = lf.parse_lrc(lf.dump_lrc(cues))
    assert lrc[0].words[1].start == pytest.approx(cues[0].words[1].start, abs=0.011)
    assert lf.parse_lrc("[ar:Someone]\n[00:10.00]dil se\n[00:12.00]")[0].end == 12


@pytest.mark.parametrize("new", [
    "njaan ninne kandu", "njan kandu", "njan ninne innale kandu", "a b c d e f g", "one",
    "njan ninne kandu pinne", "ente njan ninne kandu"])
def test_set_text_always_leaves_valid_timing(new):
    c = cue()
    before = {w.text: w.start for w in c.words}
    c.set_text(new)
    assert c.text == new
    ok(c)
    if new == "njaan ninne kandu":
        assert c.words[2].start == before["kandu"]


def test_trim_squeezes_words():
    c = cue()
    c.trim(start=3.5)
    ok(c)
    c.trim(end=0)
    ok(c)


def test_build_cues_splits_on_pause_and_length():
    words = [Word(f"word{i}", i * 0.4, i * 0.4 + 0.35) for i in range(10)]
    words += [Word("late", 10, 10.4)]
    cues = build_cues(words)
    assert sum(len(c.words) for c in cues) == 11
    assert all(len(c.words) <= 6 for c in cues)
    assert cues[-1].text == "late"
    for a, b in zip(cues, cues[1:]):
        assert a.end <= b.start + 1e-6


def test_split_and_merge():
    a, b = split_cue(cue(), 2.0)
    assert (a.text, b.text) == ("njan", "ninne kandu")
    assert merge_cues([b, a]).text == "njan ninne kandu"
    assert split_cue(cue("one"), 2) is None


def test_project_round_trip_and_outside_edits(tmp_path):
    p = Project(video=str(tmp_path / "v.mp4"), language="ta", cues=[cue()],
                style=Style(font="Anton", y=0.3), fx=AudioFx(reverb=0.4))
    p.save(tmp_path / "a" / "song.varikal")
    q = Project.load(p.path)
    assert q == p
    assert not q.lyrics_edited_outside()
    st = os.stat(p.path)
    os.utime(p.lyrics_path, (st.st_atime + 10, st.st_mtime + 10))
    assert q.lyrics_edited_outside()


def test_project_finds_a_moved_video_and_ignores_unknown_keys(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    (old / "v.mp4").write_bytes(b"x")
    p = Project(video=str(old / "v.mp4"))
    p.save(old / "p.varikal")
    old.rename(new)
    d = json.loads((new / "p.varikal").read_text())
    d["style"]["from_the_future"] = 1
    (new / "p.varikal").write_text(json.dumps(d))
    assert Project.load(new / "p.varikal").video == str((new / "v.mp4").resolve())
