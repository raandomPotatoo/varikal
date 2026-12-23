import numpy as np
import pytest

from varikal.core.model import Word
from varikal.core.segment import build_cues
from varikal.ml import align

RATE = align.SPEECH_RATE


def sing(script, total, noise=0.15, seed=0):
    """Fake letter probabilities: script is [(time, "word"), ...], letters 80 ms apart."""
    rng = np.random.default_rng(seed)
    n = int(total / align.FRAME)
    logits = rng.normal(0, 1, (n, 28)) * noise * 10
    logits[:, 0] += 8
    voice = np.zeros(int(total * RATE), np.float32)
    for t, word in script:
        for i, ch in enumerate(word):
            f = int(round((t + i * 0.08) / align.FRAME))
            logits[f, align.LETTERS[ch]] += 14
        a, b = int(t * RATE), int((t + len(word) * 0.08) * RATE)
        voice[a:b] = 0.3
    logp = logits - np.log(np.exp(logits).sum(1, keepdims=True))
    return logp.astype(np.float32), voice


def lines(*rows):
    return [[(w, "") for w in r.split()] for r in rows]


def test_words_land_where_they_are_sung():
    script = [(1.0, "njan"), (1.8, "ninne"), (2.6, "kandu"), (8.0, "mazha"), (8.7, "peythu")]
    logp, voice = sing(script, 12)
    words, ends, skipped = align.time_lines(logp, voice, lines("njan ninne kandu", "mazha peythu"))
    assert skipped == 0 and ends == {2, 4}
    for w, (t, text) in zip(words, script):
        assert w.text == text and w.start == pytest.approx(t, abs=0.021)
        assert w.end <= t + len(text) * 0.08 + 0.13
        assert w.conf > 0.5
    cues = build_cues(words, line_ends=ends)
    assert [c.text for c in cues] == ["njan ninne kandu", "mazha peythu"]


def test_ad_libs_between_lines_do_not_drag_words():
    script = [(1.0, "njan"), (1.8, "ninne"), (4.0, "lalala"), (5.0, "ohohoh"), (8.0, "mazha")]
    logp, voice = sing(script, 10)
    words, _, _ = align.time_lines(logp, voice, lines("njan ninne", "mazha"))
    assert [round(w.start, 1) for w in words] == [1.0, 1.8, 8.0]


def test_whole_song_pasted_for_a_short_clip():
    logp, voice = sing([(1.0, "ente"), (1.8, "hridayam"), (4.0, "ninakku"), (5.0, "maathram")], 7)
    rows = lines("puthiya oru lokam", "vaanam nokki ninnu", "ente hridayam", "ninakku maathram", "veendum varumo nee")
    words, _, skipped = align.time_lines(logp, voice, rows, partial=True)
    assert skipped == 3
    assert [w.text for w in words] == ["ente", "hridayam", "ninakku", "maathram"]
    assert words[0].start == pytest.approx(1.0, abs=0.03)


def test_numbers_and_double_letters():
    logp, voice = sing([(1.0, "amma"), (3.0, "paattu")], 5)
    words, _, _ = align.time_lines(logp, voice, lines("amma 143 paattu"))
    assert words[0].start == pytest.approx(1.0, abs=0.03) and words[2].start == pytest.approx(3.0, abs=0.03)
    assert words[0].end <= words[1].start <= words[2].start


def test_too_many_words_reports_failure_instead_of_nonsense():
    logp, voice = sing([], 0.3)
    words, _, skipped = align.time_lines(logp, voice, lines("this is far far too long to fit"))
    assert words == [] and skipped == 1


def test_held_note_is_stretched_to_the_next_word():
    logp, voice = sing([(1.0, "vaa"), (4.0, "nee")], 6)
    voice[int(1.0 * RATE):int(3.0 * RATE)] = 0.3
    words, _, _ = align.time_lines(logp, voice, lines("vaa nee"))
    assert words[0].end == pytest.approx(3.0, abs=0.05)


def test_long_song_is_fast():
    import time
    logp, voice = sing([(i * 2.0, "kaathirunnu") for i in range(150)], 305)
    t = time.time()
    words, _, _ = align.time_lines(logp, voice, lines(*["kaathirunnu"] * 150))
    assert time.time() - t < 15
    assert all(abs(w.start - i * 2) < 0.05 for i, w in enumerate(words))


def test_lyric_cleanup():
    got = [" ".join(l.words) for l in align.lyric_lines(
        "[Chorus]\nMalare ninne (x2)\n\nKaanathirunnal\n(x2)\n(oh oh) po - po\nchorus line 2x")]
    assert got == ["Malare ninne"] * 2 + ["Kaanathirunnal"] * 2 + ["(oh oh) po po"] + ["chorus line"] * 2


def test_rough_times_cover_only_sound():
    voice = np.zeros(10 * RATE, np.float32)
    voice[3 * RATE:7 * RATE] = 0.3
    words, _ = align.rough_times(voice, lines("a bb ccc", "dd e"))
    assert words[0].start >= 2.9 and words[-1].end <= 7.1
    assert all(a.end <= b.start + 1e-6 for a, b in zip(words, words[1:]))


def test_notes_are_not_stretched_through_background_music():
    logp, voice = sing([(1.0, "vaa"), (5.0, "nee")], 7)
    voice[:] = 0.3
    words, _, _ = align.time_lines(logp, voice, lines("vaa nee"), isolated=False)
    assert words[0].end < 1.7


def test_phrases_cut_in_the_gaps_and_cover_all_singing():
    from varikal.ml.transcribe import phrases
    voice = np.zeros(60 * RATE, np.float32)
    sung = [(3, 9), (10, 16), (16.8, 24), (40, 58)]
    for a, b in sung:
        voice[int(a * RATE):int(b * RATE)] = 0.2
    cuts = phrases(voice)
    assert all(b - a <= 14.5 for a, b in cuts)
    covered = np.zeros(6000, bool)
    for a, b in cuts:
        covered[int(a * 100):int(b * 100)] = True
    for a, b in sung:
        assert covered[a * 100 if isinstance(a, int) else int(a * 100):b * 100].all()
    assert not covered[2600:3900].any()
    assert phrases(np.zeros(RATE * 5, np.float32)) == [] and phrases(np.zeros(0, np.float32)) == []


# --- phrases a model makes up in the pauses ----------------------------------
def _sung(text, start, each):
    return [Word(w, start + i * each, start + (i + 1) * each) for i, w in enumerate(text.split())]


def _gap_filler():
    """Three sung words, then a news sign-off the model knows by heart."""
    real = _sung("tum hi ho", 0.2, 0.5)
    fake = [Word("praadeshik", 1.8, 3.6)] + [Word(w, 3.6, 3.64) for w in "samacharon ke is buletin".split()]
    voice = np.zeros(4 * 16000, np.float32)
    voice[3200:3200 + 24000] = 0.3 * np.sin(np.arange(24000) * 0.08)
    return real, fake, voice


def test_made_up_phrase_in_a_pause_is_dropped():
    from varikal.ml.transcribe import drop_invented

    real, fake, voice = _gap_filler()
    again = [Word(w.text, w.start + 4, w.start + 4.4) for w in fake]      # later, with believable timing
    segments = [real + fake, again]
    assert drop_invented(segments, np.concatenate([voice, np.zeros(4 * 16000, np.float32)])) == 10
    assert [[w.text for w in s] for s in segments] == [["tum", "hi", "ho"]]


def test_fast_words_the_aligner_hears_are_kept(monkeypatch):
    from varikal.ml import transcribe

    real, fake, voice = _gap_filler()
    logp = np.zeros((200, 29), np.float32)
    monkeypatch.setattr(transcribe.align, "viterbi", lambda part, lines, free: [[(0, 1, 0.9)] * len(lines[0])])
    segments = [real + fake]
    assert transcribe.drop_invented(segments, voice, logp) == 0 and len(segments[0]) == 8


def test_ordinary_singing_loses_nothing():
    from varikal.ml.transcribe import drop_invented

    segments = [_sung("lag ja gale ki phir ye haseen raat ho na ho", 0, 0.2)]
    assert drop_invented(segments, np.zeros(5 * 16000, np.float32)) == 0
