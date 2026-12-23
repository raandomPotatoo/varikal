"""Recognise sung words and write them in English letters."""

from __future__ import annotations

import numpy as np

from ..core.model import Word
from ..media.audio import SPEECH_RATE
from ..text.learner import SpellingLearner
from ..text.romanize import Romanizer, script_of
from . import align, models
from .device import whisper_device

# Text that compresses this well is a model stuck in a loop. The usual limit of 2.4 is meant for
# English; letters that take three bytes compress better, so it threw away half of all good Tamil
# and Malayalam, and most choruses, then tried again up to six times.
LOOPING = 5.0


def recognise(voice: np.ndarray, language: str, model: str, use_gpu: bool, learner: SpellingLearner,
              isolated: bool, progress=lambda f, m: None, notes: list[str] | None = None) -> list[list[Word]]:
    """Segments of words with native and romanised text."""
    device, number = whisper_device(use_gpu)      # must come before faster_whisper on Windows
    args = (voice, language, model, learner, isolated, progress)
    try:
        return _run(device, number, *args)
    except RuntimeError as e:
        if device == "cpu" or not any(k in str(e).lower() for k in ("cublas", "cudnn", "cuda driver", "libcu")):
            raise
        if notes is not None:
            notes.append(f"The graphics card could not be used, so the processor did the work. ({e})")
        return _run("cpu", "int8", *args)


def _load(device: str, number: str, model: str, progress=lambda f, m: None):
    from faster_whisper import WhisperModel

    path = models.resolve(model, progress)
    progress(0.0, "Loading the speech model. The first time, this downloads it")
    return WhisperModel(path, device=device, compute_type=number,
                        download_root=str(models.data_dir("models", "whisper")))


def listener(model: str, language: str, use_gpu: bool, learner: SpellingLearner):
    """A function from a short recording to its words, for scoring a model on many clips."""
    whisper = _load(*whisper_device(use_gpu), model)

    def hear(voice: np.ndarray) -> str:
        found = _listen(whisper, voice, language, model, learner, True, lambda f, m: None)
        drop_invented(found, voice)
        return " ".join(w.text for seg in found for w in seg)
    return hear


def _run(device: str, number: str, voice, language, model, learner, isolated, progress) -> list[list[Word]]:
    return _listen(_load(device, number, model, progress), voice, language, model, learner, isolated, progress)


def _listen(whisper, voice, language, model, learner, isolated, progress) -> list[list[Word]]:
    hints = learner.vocabulary()
    own = {m["path"] for m in models.trained()}      # these write English letters
    common = dict(language=language, task="transcribe", beam_size=5, word_timestamps=True,
                  condition_on_previous_text=False,      # stops one bad line repeating forever
                  compression_ratio_threshold=2.4 if model in own else LOOPING,
                  hotwords=" ".join(hints) or None)
    if model in models.GENERAL:
        segments, _ = whisper.transcribe(
            voice, vad_filter=isolated, vad_parameters={"min_silence_duration_ms": 700, "speech_pad_ms": 300},
            hallucination_silence_threshold=2.0, **common)
        found = ((0.0, s) for s in segments)
    else:
        # Fine-tuned models learned from single short phrases. Given a longer stretch they
        # write down the first phrase and drop the rest, so hand them one at a time.
        def one_at_a_time():
            # Malayalam takes the most tokens per second, and a dense 14 s overruns the model's limit.
            for a, b in phrases(voice, longest=10.0 if language == "ml" else 14.0):
                part = voice[int(a * SPEECH_RATE):int(b * SPEECH_RATE)]
                for s in whisper.transcribe(part, without_timestamps=True, **common)[0]:
                    yield a, s
                    if s.end > b - a - 1.0:
                        break       # the last breath is not worth a pass: it comes back as "umm"
        found = one_at_a_time()
    romanizer = Romanizer(learner)
    total = max(0.1, len(voice) / SPEECH_RATE)
    out: list[list[Word]] = []
    for offset, seg in found:
        words = []
        for w in seg.words or []:
            heard = w.word.strip()
            if not any(ch.isalnum() for ch in heard):
                continue
            roman = learner.fix_mishear(romanizer.word(heard))
            words.append(Word(roman, offset + float(w.start), offset + float(max(w.end, w.start + 0.04)),
                              heard if script_of(heard) else "", round(float(w.probability), 3)))
        if words:
            out.append(words)
        progress(min(1.0, (offset + seg.end) / total), "Writing down the lyrics")
    return out


def phrases(voice: np.ndarray, shortest: float = 4.0, longest: float = 14.0) -> list[tuple[float, float]]:
    """Cut a recording into sung stretches of up to 14 s, at its quietest moments."""
    level = align.loudness(voice)
    if not len(level):
        return []
    smooth = np.convolve(level, np.ones(15) / 15, "same")            # 0.3 s
    active = smooth > max(1e-4, 0.08 * np.percentile(smooth, 95))
    out, a, n = [], 0, len(level)
    lo, hi = int(shortest / align.FRAME), int(longest / align.FRAME)
    while a < n:
        if not active[a:].any():
            break
        a += int(np.argmax(active[a:]))                              # skip silence
        b = n if n - a <= hi else a + lo + int(np.argmin(smooth[a + lo:a + hi]))
        if active[a:b].sum() * align.FRAME > 0.3:
            out.append((max(0, a - 8) * align.FRAME, min(n, b + 10) * align.FRAME))
        a = b
    return out


INSTANT = 0.06       # seconds; nobody sings three words in a row this fast
UNHEARD = 0.25       # aligner confidence below which a word is not in the sound


def drop_invented(segments: list[list[Word]], voice: np.ndarray, logp: np.ndarray | None = None) -> int:
    """Remove phrases a model made up after the singing stopped. Returns how many words went.

    Models tuned on broadcasts like to fill a pause with a phrase they know by
    heart, such as a news sign-off. It gives itself away: the words are packed
    into no time at all, and the aligner, when there is one, cannot hear them.
    """
    level = align.loudness(voice)
    level = np.convolve(level, np.ones(5) / 5, "same") if len(level) > 5 else level
    quiet = 0.1 * float(np.percentile(level, 95)) if len(level) else 0.0
    known: set[tuple[str, ...]] = set()

    def heard(words: list[Word], lo: float, hi: float) -> list[float]:
        part = logp[int(lo / align.FRAME):int(hi / align.FRAME)]
        spans = align.viterbi(part, [[align.tokens(w.text) for w in words]], free=True)[0] if words else []
        return [s[2] if s else 0.0 for s in spans]

    def cut_at(seg: list[Word], first: int) -> int:
        """Where the made-up part begins, given a word that is surely in it."""
        if logp is None:
            while first and level[int(seg[first - 1].start / align.FRAME):
                                  int(seg[first - 1].end / align.FRAME) + 1].mean() < quiet:
                first -= 1
            return first
        lo, hi = max(0.0, seg[0].start - 0.3), seg[-1].end + 0.3
        cut = first
        while cut and heard(seg[:cut], lo, hi)[-1] < UNHEARD:
            cut -= 1
        after = seg[cut - 1].end if cut else lo
        return cut if np.mean(heard(seg[cut:], after, hi)) < UNHEARD else len(seg)

    def trigrams(words: list[Word]):
        texts = [w.text for w in words]
        return list(zip(texts, texts[1:], texts[2:]))

    before = sum(map(len, segments))
    for seg in segments:
        instant = [w.end - w.start <= INSTANT for w in seg]
        first = next((i for i in range(len(seg) - 2) if all(instant[i:i + 3])), None)
        if first is None and logp is not None and len(seg) > 1 and all(instant[-2:]):
            first = len(seg) - 2        # weaker sign, so only with the aligner to confirm it
        if first is None and logp is not None and len(seg) == 1 and level[
                int(seg[0].start / align.FRAME):int(seg[0].end / align.FRAME) + 1].mean() < quiet:
            first = 0                   # a stray word in a silence
        if first is not None:
            cut = cut_at(seg, first)
            known.update(trigrams(seg[cut:]))
            del seg[cut:]
    for seg in segments:            # the same phrase again, this time spread over a long gap
        first = next((i for i, t in enumerate(trigrams(seg)) if t in known), None)
        if first is not None:
            del seg[cut_at(seg, first):]
    segments[:] = [s for s in segments if s]
    return before - sum(map(len, segments))


def refine(segments: list[list[Word]], logp: np.ndarray, voice: np.ndarray, isolated: bool = True) -> None:
    """Sharpen word times with the aligner, segment by segment.

    Each segment is searched only near where the recogniser put it, and the new
    times are kept only when the aligner clearly hears the words there.
    """
    for i, seg in enumerate(segments):
        lo = max(0.0, seg[0].start - 0.6, segments[i - 1][-1].end if i else 0.0)
        hi = seg[-1].end + 0.6
        if i + 1 < len(segments):
            hi = min(hi, max(segments[i + 1][0].start, seg[-1].end))
        a, b = int(lo / align.FRAME), int(hi / align.FRAME)
        spans = align.viterbi(logp[a:b], [[align.tokens(w.text) for w in seg]], free=True)[0]
        if any(s is None for s in spans) or np.mean([s[2] for s in spans]) < 0.25:
            continue
        for w, (s, e, _) in zip(seg, spans):
            w.start, w.end = (a + s) * align.FRAME, (a + e + 1) * align.FRAME
    align.hold_notes([w for seg in segments for w in seg], voice, 4.0 if isolated else align.MIX_HOLD)
