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
