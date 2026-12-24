import subprocess

import av
import numpy as np
import pytest

from varikal.core.model import AudioFx, Cue, Project, Style, Word
from varikal.media import audio, effects
from varikal.media.export import ExportError, ExportOptions, caption_area, export
from varikal.media.ffmpeg import ffmpeg_path
from varikal.media.probe import probe
from varikal.media.video import FrameReader
from varikal.render.captions import CaptionPainter, frame_state


def project(video, **style):
    c = Cue([Word("njan", 0.5, 1.0), Word("ninne", 1.0, 1.6), Word("kandu", 1.6, 2.2)], 0.5, 2.4)
    return Project(video=str(video), cues=[c], style=Style(**{"y": 0.5, **style}))


def frames(path):
    with av.open(str(path)) as c:
        return [(f.time, f.to_ndarray()) for f in c.decode(video=0)]


@pytest.mark.parametrize("pix,codec", [
    ("yuv420p", ("libx264", "-crf", "16")), ("yuvj420p", ("libx264", "-crf", "16")),
    ("yuv420p10le", ("libx265", "-crf", "16", "-x265-params", "log-level=error"))])
def test_lossless_leaves_every_other_pixel_untouched(app, make_video, tmp_path, pix, codec):
    src = make_video(pix=pix, codec=codec)
    p = project(src)
    out = export(p, ExportOptions(str(tmp_path / "o.mp4")))
    a, b = frames(src), frames(out)
    assert len(a) == len(b)
    x, y, w, h = caption_area(p, CaptionPainter(), 360, 640)
    changed = 0
    for (ta, fa), (tb, fb) in zip(a, b):
        assert ta == pytest.approx(tb, abs=0.001)
        ya, yb = fa[:640].astype(int), fb[:640].astype(int)
        diff = ya != yb
        changed += diff.any()
        diff[y:y + h, x:x + w] = False
        assert not diff.any()
        if not p.cues_at(ta + 0.001):
            assert np.array_equal(fa, fb)     # whole frame, colour included
    assert changed > 40
    assert probe(out).full_range == probe(src).full_range


def test_untouched_audio_is_copied(app, make_video, tmp_path):
    src = make_video()
    out = export(project(src), ExportOptions(str(tmp_path / "o.mp4"), "master"))
    def packets(p):
        with av.open(str(p)) as c:
            return [bytes(k) for k in c.demux(audio=0) if k.size]
    assert packets(src) == packets(out)


def test_captions_change_on_the_right_frame(app, make_video, tmp_path):
    src = make_video()
    p = project(src, enter="none", leave="none")
    a, b = frames(src), frames(export(p, ExportOptions(str(tmp_path / "o.mp4"))))
    shown = [t for (t, x), (_, y) in zip(a, b) if not np.array_equal(x, y)]
    assert shown[0] == pytest.approx(0.5, abs=0.002)
    assert shown[-1] == pytest.approx(2.4 - 1 / 30, abs=0.002)


def test_caption_colour_survives(app, tmp_path):
    src = tmp_path / "black.mp4"
    subprocess.run([ffmpeg_path(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", "color=black:s=720x1280:d=1:r=30",
                    "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
                    str(src)], check=True)
    c = Cue([Word("IIII", 0, 1)], 0, 1)
    p = Project(video=str(src), cues=[c], style=Style(
        font="Anton", size=40, color="#FF2040", karaoke="none", outline=0, enter="none", leave="none",
        shadow_color="#00000000", y=0.5))
    out = export(p, ExportOptions(str(tmp_path / "o.mp4")))
    info = probe(out)
    assert info.color_space == 1
    from varikal.media.video import FrameReader
    r = FrameReader(info, 1280)
    img = r.image_at(0.5)
    r.close()
    reds = [img.pixelColor(x, 640) for x in range(720)]
    best = max(reds, key=lambda q: q.red())
    assert abs(best.red() - 255) < 6 and abs(best.green() - 0x20) < 8 and abs(best.blue() - 0x40) < 8


def test_tempo_retimes_video_captions_and_sound(app, make_video, tmp_path):
    src = make_video()
    p = project(src, enter="none", leave="none")
    p.fx = AudioFx(tempo=1.5, reverb=0.2)
    out = export(p, ExportOptions(str(tmp_path / "o.mp4")))
    a, b = frames(src), frames(out)
    assert len(a) == len(b)
    assert b[-1][0] == pytest.approx(a[-1][0] / 1.5, abs=0.02)
    shown = [t for (_, x), (t, y) in zip(a, b) if not np.array_equal(x, y)]
    assert shown[0] == pytest.approx(0.5 / 1.5, abs=0.02)
    assert audio.load(out).shape[1] / audio.RATE == pytest.approx(2.0, abs=0.08)


def test_rotated_phone_video(app, make_video, tmp_path):
    flat = make_video(size="640x360", secs=1)
    src = flat.with_name("phone.mov")
    subprocess.run([ffmpeg_path(), "-y", "-loglevel", "error", "-display_rotation", "90", "-i", str(flat),
                    "-c", "copy", str(src)], check=True)
    info = probe(src)
    assert (info.width, info.height) == (360, 640)
    out = export(project(src), ExportOptions(str(tmp_path / "o.mp4")))
    done = probe(out)
    assert (done.width, done.height, done.rotation) == (360, 640, 0)
    pics = []
    for i in (info, done):       # preview and export must agree on which way is up
        r = FrameReader(i, 640)
        pics.append(r.image_at(0.2))
        r.close()
    assert pics[0].size() == pics[1].size()
    for pt in ((20, 20), (340, 20), (20, 620)):
        a, b = pics[0].pixelColor(*pt), pics[1].pixelColor(*pt)
        assert abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue()) < 60


def test_never_overwrites_the_original(app, make_video):
    src = make_video()
    with pytest.raises(ExportError, match="original"):
        export(project(src), ExportOptions(str(src)))


def test_cancel_leaves_nothing_behind(app, make_video, tmp_path):
    from varikal.media.export import Cancelled
    with pytest.raises(Cancelled):
        export(project(make_video()), ExportOptions(str(tmp_path / "x" / "o.mp4")), cancelled=lambda: True)
    assert not list((tmp_path / "x").iterdir())


def test_frame_reader_seeks_exactly(make_video):
    info = probe(make_video())
    r = FrameReader(info, 640)
    for t in (0, 2.0, 0.5, 0.5334, 2.9, 0.1):
        assert r.frame_at(t).time == pytest.approx(int(t * 30 + 0.25) / 30, abs=0.002)
    r.close()


def test_effect_presets():
    tone = np.sin(np.arange(audio.RATE * 2) * 2 * np.pi * 440 / audio.RATE).astype(np.float32) * 0.4
    tone = np.stack([tone, tone])
    for name, values in effects.PRESETS.items():
        fx = AudioFx(**values)
        out = effects.render(tone, fx)
        assert np.isfinite(out).all() and np.abs(out).max() <= 1.0, name
        assert out.shape[1] == pytest.approx(tone.shape[1] / fx.tempo, rel=0.02)
    assert effects.render(tone, AudioFx()) is tone
    up = effects.render(tone, AudioFx(pitch=12))[0]
    peak = np.abs(np.fft.rfft(up[20000:68000])).argmax() * audio.RATE / 48000
    assert peak == pytest.approx(880, abs=5)


def test_ink_stays_inside_the_exported_area(app):
    """If the strip were too small, captions would be cut off in the export."""
    from PySide6.QtGui import QImage, QPainter
    painter = CaptionPainter()
    for mode in ("none", "word", "fill", "box", "pop", "reveal"):
        for enter in ("rise", "pop"):
            p = project("", karaoke=mode, enter=enter, outline=12, box=mode == "fill", italic=True, shadow_blur=30)
            x, y, w, h = caption_area(p, painter, 360, 640)
            for t in np.arange(0.5, 2.4, 0.07):
                img = QImage(360, 640, QImage.Format.Format_RGBA8888)
                img.fill(0)
                q = QPainter(img)
                painter.paint(q, p.cues[0], p.style, t, 360, 640)
                q.end()
                a = np.frombuffer(img.constBits(), np.uint8).reshape(640, 360, 4)[..., 3].copy()
                a[y:y + h, x:x + w] = 0
                assert a.max() <= 2, (mode, enter)


def test_fill_follows_the_voice():
    c = project("").cues[0]
    s = frame_state(c, Style(), 1.3)
    assert [w.fill for w in s.words] == [1.0, 0.5, 0.0]


def test_ffmpeg_is_never_pointed_at_private_folders(app, make_video, tmp_path, monkeypatch):
    """Microsoft Store Python hides its AppData and temp files from other programs."""
    import tempfile

    src = make_video()
    hidden = tmp_path / "AppData"
    (hidden / "Temp").mkdir(parents=True)
    monkeypatch.setenv("VARIKAL_HOME", str(hidden / "Varikal"))
    monkeypatch.setattr(tempfile, "tempdir", str(hidden / "Temp"))
    asked, real = [], subprocess.Popen

    def watch(cmd, *a, **k):
        asked.append(cmd)
        return real(cmd, *a, **k)
    monkeypatch.setattr(subprocess, "Popen", watch)
    for rate, channels in ((16000, 1), (44100, 2), (48000, 2)):
        got = audio.load(src, rate, channels)
        assert got.shape[-1] == pytest.approx(3 * rate, rel=0.03) and np.abs(got).max() > 0.05
    p = project(src)
    p.fx = AudioFx(pitch=2)
    folder = tmp_path / "Saved Videos"
    export(p, ExportOptions(str(folder / "o.mp4"), "instagram"))
    assert len(asked) >= 4
    assert not [c for c in asked if any(str(hidden) in str(part) for part in c)]
    assert [f.name for f in folder.iterdir()] == ["o.mp4"]


# --- clips, picture and shape -----------------------------------------------
def tone_at(path, secs=(0.0, None)):
    a = audio.load(path)[0]
    return a[round(secs[0] * 48000):None if secs[1] is None else round(secs[1] * 48000)]


def test_mix_places_and_scales():
    from varikal.media.mix import mix
    from varikal.core.model import Sound
    one = np.ones((2, 48000), np.float32)
    snd = lambda at, gain, **k: Sound(path="a", offset=at, gain=gain, end=1.0, **k)
    go = lambda pieces, long: mix(pieces, {"a": one}, long, lambda s: s.path)
    out = go([snd(0.5, 0.0), snd(-0.25, -6.0206)], 2.0)
    assert out.shape == (2, 96000)
    assert out[0, [0, 30000, 40000, 71999, 72001]] == pytest.approx([0.5, 1.5, 1.0, 1.0, 0.0], abs=1e-3)
    assert go([snd(0.0, 0.0)], 1.0) is one
    out = go([snd(0.0, 0.0, fade_in=0.5)], 1.0)
    assert out[0, [0, 12000, 24000, 47999]] == pytest.approx([0, 0.5, 1, 1], abs=1e-3)


def test_matching_two_recordings():
    from varikal.media.mix import find_offset
    r = np.random.default_rng(1)
    loud = np.repeat(r.random(300) ** 3, 1600)
    x = (r.normal(size=loud.size) * loud * 0.2).astype(np.float32)
    late, sure = find_offset(x, np.concatenate([np.zeros(19744, np.float32), x * 0.4]) + r.normal(size=x.size + 19744).astype("f4") * 0.01)
    assert late == pytest.approx(-1.234, abs=0.001) and sure > 0.6
    _, sure = find_offset(x, (r.normal(size=loud.size) * np.repeat(r.random(300) ** 3, 1600)).astype(np.float32))
    assert sure < 0.6


def test_moved_sound_is_saved_where_it_was_put(app, make_video, tmp_path):
    """A click added at 0.5 s and moved to 1.5 s, over a muted original."""
    import soundfile as sf

    from varikal.core.model import Sound
    click = np.zeros((48000, 2), np.float32)
    click[24000:24200] = 0.8
    sf.write(tmp_path / "click.wav", click, 48000)
    p = project(make_video())
    p.sounds[0].muted = True
    p.sounds.append(Sound(path=str(tmp_path / "click.wav"), offset=1.0))
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), "instagram"))
    assert np.argmax(np.abs(tone_at(out)) > 0.2) / 48000 == pytest.approx(1.5, abs=0.003)
    # Sliding the picture a second later leaves out the part with no picture.
    p.shots[0].offset = 0.75
    out = export(p, ExportOptions(str(tmp_path / "o2.mp4"), "instagram"))
    assert np.argmax(np.abs(tone_at(out)) > 0.2) / 48000 == pytest.approx(0.75, abs=0.003)
    assert probe(out).duration == pytest.approx(3.0, abs=0.08)


def test_saving_a_part(app, make_video, tmp_path):
    src = make_video()
    out = export(project(src), ExportOptions(str(tmp_path / "o.mp4"), "lossless", start=1.0, end=2.0))
    assert probe(out).duration == pytest.approx(1.0, abs=0.07)
    a, b = frames(src), frames(out)
    first = min(a, key=lambda f: abs(f[0] - 1.0))
    assert np.array_equal(first[1][:200], b[0][1][:200])      # above the caption


@pytest.mark.parametrize("pix", ["yuv420p", "yuvj420p", "yuv420p10le"])
def test_preview_and_saved_colours_agree(app, make_video, tmp_path, pix):
    from varikal.core.model import Grade
    from varikal.media import grade
    codec = ("libx265", "-crf", "16", "-x265-params", "log-level=error") if "10" in pix else ("libx264", "-crf", "12")
    p = project(make_video(pix=pix, codec=codec, secs=1))
    p.cues = []
    p.grade = Grade(brightness=15, contrast=20, warmth=25, saturation=-30, shadows=20, vignette=60,
                    curves={"rgb": [[0, 0.05], [0.4, 0.5], [1, 1]], "r": [[0, 0], [1, 0.9]]})
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), "lossless"))

    def shot(path, g=None):
        from varikal.media.video import to_qimage
        info = probe(path)
        r = FrameReader(info, 640)
        img = to_qimage(r.frame_at(0.5), info, 640, grade.Grader(), g or Grade())
        r.close()
        return img

    from PySide6.QtGui import QImage, QPainter
    want = shot(p.video, p.grade)
    q = QPainter(want)
    q.drawImage(0, 0, grade.vignette(want.width(), want.height(), 60, 50))
    q.end()
    got = shot(out)
    pixels = lambda i: np.frombuffer(i.convertToFormat(QImage.Format.Format_RGB32).constBits(), "u1").reshape(-1, 4)[:, :3].astype(int)
    diff = np.abs(pixels(want) - pixels(got))
    assert np.median(diff) <= 2 and np.percentile(diff, 95) <= 10
    assert np.abs(pixels(got) - pixels(shot(p.video))).mean() > 12      # and it did something


@pytest.mark.parametrize("fill", ["crop", "blur", "black"])
def test_shapes(app, make_video, tmp_path, fill):
    from varikal.core.model import Frame
    p = project(make_video(size="640x360", secs=1))
    p.frame = Frame("9:16", fill)
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), "youtube", short_side=720, loudness=-14.0))
    info = probe(out)
    assert (info.width, info.height, info.pix_fmt) == (720, 1280, "yuv420p")
    top = frames(out)[5][1][:100, :720]
    assert (top.std() > 20) if fill == "crop" else (top.max() < 30) if fill == "black" else np.abs(np.diff(top.astype(int), axis=1)).max() < 12
    from varikal.media.loudness import measure
    assert measure(audio.load(out)) == pytest.approx(-14, abs=1.5)
    assert sorted(f.name for f in tmp_path.iterdir() if f.is_file()) == ["o.mp4"]


def test_curves_are_smooth_and_stay_put():
    from varikal.core.model import Grade
    from varikal.media.grade import channel_curves, filters, spline
    x = np.linspace(0, 1, 200)
    assert filters(Grade()) == [] and np.allclose(channel_curves(Grade()), np.linspace(0, 1, 65))
    y = spline([[0, 0], [0.3, 0.6], [0.35, 0.62], [1, 1]], x)
    assert (np.diff(y) >= -1e-9).all() and y.max() <= 1
    for key in ("brightness", "contrast", "shadows", "highlights", "warmth", "tint"):
        for v in (-100, 100):
            c = channel_curves(Grade(**{key: v}))
            assert c.min() >= 0 and c.max() <= 1 and (np.diff(c, axis=1) >= -1e-6).all(), key


class FakeMic:
    """Stands in for a sound card: hands over one second of a rising ramp."""

    default_name = "Studio microphone"

    def install(self, monkeypatch, fail=False):
        from types import SimpleNamespace as N

        from varikal.media import recorder

        class Stream:
            def __init__(s, device, samplerate, channels, dtype, callback):
                if fail:
                    raise RuntimeError("Device unavailable")
                s.callback, s.n = callback, samplerate // 10

            def start(s):
                for i in range(10):
                    s.callback(np.full((s.n, 1), i / 20, np.float32), s.n, N(currentTime=5.0, inputBufferAdcTime=4.9), None)
            stop = close = lambda s: None
        dev = {"name": self.default_name, "max_input_channels": 1, "default_samplerate": 44100.0}
        monkeypatch.setattr(recorder, "sd", N(
            InputStream=Stream, query_devices=lambda *a: dev if a else [dev], default=N(hostapi=0),
            query_hostapis=lambda: [{"default_input_device": 0, "devices": [0]}]))
        return recorder


def test_recording(tmp_path, monkeypatch):
    import time
    rec = FakeMic().install(monkeypatch)
    assert rec.microphones() == [(0, "Studio microphone")]
    r = rec.Recorder(tmp_path / "take.wav", 0)
    r.start()
    assert r.stop() == pytest.approx(1.0) and not r.clipped
    assert time.perf_counter() - r.began == pytest.approx(0.1, abs=0.08)
    assert audio.load(tmp_path / "take.wav").shape[1] == pytest.approx(48000, abs=50)
    rec = FakeMic().install(monkeypatch, fail=True)
    with pytest.raises(rec.RecordError, match="Device unavailable"):
        rec.Recorder(tmp_path / "b.wav", 0)
    assert not (tmp_path / "b.wav").exists()


def test_preventing_clipping_does_not_change_the_level():
    t = np.arange(48000) / 48000
    quiet = np.tile(0.1 * np.sin(2 * np.pi * 440 * t), (2, 1)).astype(np.float32)
    out = effects.render(quiet, AudioFx(bass=0.01))
    assert np.abs(out[:, 9600:]).max() == pytest.approx(0.1, rel=0.03)
    loud = effects.render(quiet * 8, AudioFx(gain=12))
    assert 0.8 < np.abs(loud[:, 9600:]).max() <= 0.95


def counter(make_video, tmp_path, name="count.mp4", size="320x180", secs=6, hz=200, extra=()):
    """A video whose brightness says which second it is, with a pitch that does the same."""
    import subprocess

    from varikal.media.ffmpeg import ffmpeg_path
    out = tmp_path / name
    subprocess.run([ffmpeg_path(), "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"color=c=black:s={size}:r=30:d={secs}",
                    "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*({hz}*t+{hz}*(floor(t)*(t-floor(t))+floor(t)*(floor(t)-1)/2)))':s=48000:d={secs}",
                    "-vf", "geq=lum='40+30*floor(T)':cb=128:cr=128", "-c:v", "libx264", "-crf", "10", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "256k",
                    "-shortest", *extra, str(out)], check=True)
    return out


def seen(path, t):
    from varikal.media.video import FrameReader
    info = probe(path)
    r = FrameReader(info, 640)
    y = r.frame_at(t).to_ndarray(format="gray")
    r.close()
    return float(np.median(y))


def pitch(path, t):
    x = tone_at(path)
    part = x[round((t - 0.1) * 48000):round((t + 0.1) * 48000)]
    return np.argmax(np.abs(np.fft.rfft(part * np.hanning(len(part)), 48000 * 2))) / 2


def second(path, t, hz=200):
    """Which second of the counter is seen and heard at ``t``."""
    lum = seen(path, t)
    return round((lum * 219 / 255 + 16 - 40) / 30) if lum > 20 else None, round(pitch(path, t) / hz) - 1


@pytest.mark.parametrize("quality", ["lossless", "instagram"])
def test_cut_video_is_saved_as_edited(app, make_video, tmp_path, quality):
    from varikal.core import edit
    from varikal.media.pieces import settle
    src = counter(make_video, tmp_path)
    p = Project(video=str(src))
    settle(p)
    assert second(src, 2.5) == (2, 2)
    edit.cut(p, 2.0)
    edit.cut(p, 4.0)
    edit.delete(p, p.shots[1].id)                       # 0 1 4 5
    edit.reorder(p, p.shots[1].id, 0.0)                 # 4 5 0 1
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), quality))
    assert [second(out, t + 0.5) for t in range(4)] == [(4, 4), (5, 5), (0, 0), (1, 1)]
    assert probe(out).duration == pytest.approx(4.0, abs=0.05)
    # Exactly at the seam: the last frame before it and the first after.
    assert round((seen(out, 1.98) * 219 / 255 - 24) / 30) == 5 and round((seen(out, 2.0) * 219 / 255 - 24) / 30) == 0


def test_joined_videos_of_another_shape_gap_and_fade(app, make_video, tmp_path):
    from varikal.core import edit
    from varikal.core.model import Shot, Sound
    from varikal.media.pieces import settle
    a = counter(make_video, tmp_path)
    b = counter(make_video, tmp_path, "tall.mp4", "180x320", 3, extra=("-r", "25"))
    p = Project(video=str(a))
    settle(p)
    edit.insert(p, [Shot(path=str(b)), Sound(path=str(b), lane="original")])
    settle(p)
    p.shots[1].offset += 1.0                            # one second of black at 6..7
    p.sounds[1].offset += 1.0
    p.shots[1].fade_out = p.sounds[1].fade_out = 1.0
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), "instagram"))
    info = probe(out)
    assert (info.width, info.height) == (320, 180) and info.duration == pytest.approx(10.0, abs=0.08)
    assert second(out, 5.5) == (5, 5) and second(out, 6.5)[0] is None and second(out, 7.5) == (0, 0) and second(out, 8.5) == (1, 1)
    assert seen(out, 9.95) < seen(out, 9.1) / 2
    x = tone_at(out)
    assert np.abs(x[round(6.2 * 48000):round(6.8 * 48000)]).max() < 0.01
    assert np.abs(x[round(9.9 * 48000):round(9.98 * 48000)]).max() < 0.15


def test_many_cuts_do_not_drift(app, make_video, tmp_path):
    """Thirty cuts at odd times, in a video with an awkward frame rate."""
    from varikal.core import edit
    from varikal.media.pieces import settle
    src = counter(make_video, tmp_path, extra=("-r", "30000/1001"))
    p = Project(video=str(src))
    settle(p)
    for k in range(30):
        edit.cut(p, 0.13 + k * 0.191)
    assert len(p.shots) == 31
    for x in [*p.shots[1::3]]:
        edit.delete(p, x.id)
    want = p.length(probe(src))
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), "instagram"))
    assert probe(out).duration == pytest.approx(want, abs=0.05)
    for t in np.linspace(0.3, want - 0.3, 14):
        shot = p.shot_at(t)
        at = shot.begin + t - shot.offset
        if min(at % 1, 1 - at % 1) > 0.05:
            assert round((seen(out, t) * 219 / 255 - 24) / 30) == int(at), t


def test_splitting_alone_leaves_the_sound_untouched(app, make_video):
    from varikal.core import edit
    from varikal.media.mix import project_sound
    from varikal.media.pieces import settle
    p = project(make_video())
    settle(p)
    before = project_sound(p, probe(p.video)).copy()
    edit.cut(p, 1.0)
    edit.cut(p, 2.0)
    after = project_sound(p, probe(p.video))
    n = min(before.shape[1], after.shape[1])
    assert np.abs(before[:, :n] - after[:, :n]).max() < 1e-6


def test_listening_to_a_cut_song_uses_what_is_left(app, make_video, tmp_path):
    from varikal.core import edit
    from varikal.media.mix import sung_file
    from varikal.media.pieces import settle
    p = project(make_video())
    p.path = str(tmp_path / "p.varikal")
    settle(p)
    assert sung_file(p) == (p.video, 0.0)
    edit.cut(p, 1.0)
    edit.cut(p, 2.0)
    edit.delete(p, p.shots[1].id)
    path, offset = sung_file(p)
    assert offset == 0.0 and probe(path).duration == pytest.approx(p.sounds[-1].stop, abs=0.01)
