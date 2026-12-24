"""Clip speed and placement, sound cleaning, the phone preview and karaoke."""

import subprocess
import time

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtCore import QRectF
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest

from test_ui import fill, wait, window  # noqa: F401
from varikal.core import edit
from varikal.core.model import AudioFx, Cue, Project, Shot, Sound, Word
from varikal.media import audio, effects, export
from varikal.media.ffmpeg import ffmpeg_path
from varikal.media.pieces import info_of, settle

R = 48_000


def db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.square(x))) + 1e-9)


def frame_of(path, t, tmp_path):
    out = tmp_path / f"{time.time_ns()}.png"
    subprocess.run([ffmpeg_path(), "-y", "-loglevel", "error", "-ss", f"{t}", "-i", str(path), "-frames:v", "1", str(out)], check=True)
    return pixels(QImage(str(out)))


def pixels(img):
    img = img.convertToFormat(QImage.Format.Format_RGB888)
    return np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())[:, :img.width() * 3].astype(float)


def test_play_bar_stays_still_while_time_runs(window):
    w = window
    for width in (1440, 1100, 900):
        w.resize(width, 900)
        for speed in (1.0, 1.35):
            w.doc.set_fx({"tempo": speed})
            wait(lambda: w.player.ready)
            QTest.qWait(30)
            seen = set()
            for t in np.linspace(0, 5.99, 60):
                w.player.seek(float(t))
                QTest.qWait(1)
                seen.add((w.play_button.x(), w.time_label.width(), w.preview.width(), w.preview.height()))
            assert len(seen) == 1, (width, speed, seen)
            shown = sorted((b.geometry() for b in w.play_button.parentWidget().children() if b.isWidgetType() and b.isVisible()), key=lambda g: g.x())
            assert w.volume.isVisible() or width < 1440 or speed != 1
            assert all(a.right() < b.left() for a, b in zip(shown, shown[1:])), (width, speed, shown)


@pytest.mark.parametrize("place", [dict(turn=90), dict(turn=270, mirror=True), dict(mirror=True), dict(zoom=1.6, x=0.1, y=-0.2),
                                   dict(zoom=0.6, x=-0.1), dict(turn=180, zoom=1.2)])
@pytest.mark.parametrize("shape", ["original", "1:1"])
def test_placed_picture_is_saved_as_previewed(window, tmp_path, place, shape):
    w = window
    w.doc.style_target()
    w.doc.set_frame(shape=shape)
    w.doc.place_picture([s.id for s in w.doc.project.shots], **place)
    w.player.seek(1.0)
    out = tmp_path / "o.mp4"
    export.export(w.doc.project, export.ExportOptions(str(out), "reels"), lambda *a: None, lambda: False)
    from varikal.media.video import FrameReader, to_qimage
    info = info_of(w.doc.project.video)
    r = FrameReader(info, 1 << 16)
    # No captions in the project, so hide the sample line that the preview shows.
    w.preview.shown = lambda: []
    want = pixels(w.preview.finished(to_qimage(r.frame_at(1.0), info, 1 << 16), 1.0))
    r.close()
    got = frame_of(out, 1.0, tmp_path)
    assert got.shape == want.shape
    assert np.abs(got - want).mean() < 6


def test_speed_keeps_captions_with_the_sound(make_video, tmp_path):
    a = str(make_video("sp.mp4", secs=4))
    p = Project(video=a)
    settle(p)
    p.cues = [Cue.from_words([Word("one", 0.5, 1.0)]), Cue.from_words([Word("two", 3.0, 3.5)])]
    edit.cut(p, 2.0, "")
    first = p.shots[0].id
    edit.set_speed(p, first, 2.0)
    assert [round(s.long, 2) for s in p.shots] == [1.0, 2.0] and p.shots[1].offset == pytest.approx(1.0)
    assert p.cues[0].start == pytest.approx(0.25) and p.cues[1].start == pytest.approx(2.0)
    edit.set_speed(p, first, 1.0)
    assert p.cues[0].start == pytest.approx(0.5) and p.cues[1].start == pytest.approx(3.0) and p.shots[1].stop == pytest.approx(4)
    edit.set_speed(p, first, 0.5)
    out = tmp_path / "s.mp4"
    export.export(p, export.ExportOptions(str(out), "reels"), lambda *a: None, lambda: False)
    i = info_of(str(out))
    assert i.duration == pytest.approx(6.0, abs=0.08)
    sound = audio.load(str(out))
    for at in (1, 3, 5):        # the pitch stays
        part = sound[0, at * R:at * R + R]
        assert np.argmax(np.abs(np.fft.rfft(part))) == pytest.approx(440, abs=3)


def test_speed_survives_random_editing(make_video):
    a = str(make_video("rnd.mp4", secs=6))
    rng = np.random.default_rng(5)
    for _ in range(300):
        p = Project(video=a)
        settle(p)
        p.linked = True
        p.cues = [Cue.from_words([Word("x", t, t + 0.4)]) for t in (0.2, 1.5, 3.0, 5.0)]
        for _ in range(8):
            kind, t = rng.integers(5), float(rng.uniform(0, max(0.1, p.shots[-1].stop if p.shots else 1)))
            if not p.shots:
                break
            one = p.shots[rng.integers(len(p.shots))].id
            if kind == 0:
                edit.cut(p, t, "")
            elif kind in (1, 2):
                edit.set_speed(p, one, float(rng.choice([0.25, 0.5, 1, 1.5, 2, 4])))
            elif kind == 3:
                edit.trim_to(p, one, t, "start" if rng.integers(2) else "end")
            else:
                edit.delete(p, one, True)
            for lane in p.tracks().values():
                for x, y in zip(lane, lane[1:]):
                    assert x.stop <= y.offset + 2e-3
                for x in lane:
                    assert x.long > 0 and -1e-6 <= x.begin < x.end <= 6.1
            v, o = p.shots, [s for s in p.sounds if s.track == "original"]
            assert [round(x.offset, 2) for x in v] == [round(x.offset, 2) for x in o]


def test_photo_can_be_added(window, tmp_path):
    w = window
    img = QImage(400, 300, QImage.Format.Format_RGB32)
    img.fill(0xFF2060C0)
    img.save(str(tmp_path / "p.jpg"))
    before = w.doc.length
    w.doc.add_video(str(tmp_path / "p.jpg"))
    assert w.doc.length == pytest.approx(before + 4)
    w.player.seek(before + 2)
    wait(lambda: abs(w.preview.image.pixelColor(20, 20).blue() - 0xC0) < 8)
    out = tmp_path / "o.mp4"
    export.export(w.doc.project, export.ExportOptions(str(out), "reels"), lambda *a: None, lambda: False)
    assert info_of(str(out)).duration == pytest.approx(before + 4, abs=0.1)
    got = frame_of(out, before + 3.5, tmp_path)
    h, wd = got.shape
    assert np.abs(got[h // 2, wd // 2 - wd // 2 % 3:][:3] - [0x20, 0x60, 0xC0]).max() < 12


def test_cleaning_takes_noise_away_and_leaves_the_voice():
    t = np.arange(8 * R) / R
    on = (np.sin(2 * np.pi * 0.4 * t) > 0).astype("f4")
    voice = sum(np.sin(2 * np.pi * 180 * k * t + k) / k for k in range(1, 10)).astype("f4") * 0.15 * on
    noise = np.random.default_rng(0).normal(size=len(t)).astype("f4") * 0.02
    out = effects.clean(np.stack([voice + noise] * 2), 0.6, 0.0)
    assert out.shape == (2, len(t)) and np.isfinite(out).all()
    quiet, loud = np.convolve(on, np.ones(4800), "same") < 1, np.convolve(on, np.ones(4800), "same") > 4799
    assert db(out[0][quiet]) < db(noise[quiet]) - 14
    assert abs(db(out[0][loud]) - db(voice[loud])) < 1.2


@pytest.mark.parametrize("fx, gone, kept", [(dict(rumble=0.5), 30, 400), (dict(hum=50), 50, 440), (dict(hum=60), 120, 440)])
def test_rumble_and_hum(fx, gone, kept):
    t = np.arange(3 * R) / R
    level = lambda f: db(effects.treat(np.stack([np.sin(2 * np.pi * f * t).astype("f4") * 0.2] * 2), AudioFx(**fx))[0][R:]) - db(0.2 * np.sin(2 * np.pi * f * t))
    assert level(gone) < -18 and level(kept) > -1


def test_every_sound_setting_changes_the_sound():
    rng = np.random.default_rng(1)
    t = np.arange(2 * R) / R
    x = (0.3 * np.sin(2 * np.pi * 220 * t) * (np.sin(9 * t) > 0) + rng.normal(size=len(t)) * 0.02).astype("f4")
    x = np.stack([x, x])
    for key, v in dict(denoise=.5, pops=1.0, rumble=.8, hum=50, deess=1.0, gate=.8, character=2, warmth=6, air=6, drive=.5, double=.8).items():
        fx = AudioFx(**{key: v})
        assert not fx.is_neutral(), key
        assert np.abs(effects.treat(x, fx) - x).max() > 1e-3, key
        assert AudioFx.from_dict(fx.__dict__) == fx


def test_one_sound_can_have_its_own_effects(window, tmp_path):
    w = window
    sf.write(tmp_path / "v.wav", 0.2 * np.sin(2 * np.pi * 1000 * np.arange(6 * R) / R), R)
    w.doc.add_sound(str(tmp_path / "v.wav"), "Voice")
    track = w.doc.project.sounds[-1].track
    w.doc.aim_fx(track)
    w.doc.set_fx({"gain": -24.0, "limiter": False})
    assert w.doc.project.fx.is_neutral()
    wait(lambda: any(isinstance(k, tuple) for k in w._treated) and w.player.ready)
    heard = np.abs(np.fft.rfft(w.player._source[0, R:2 * R]))
    out = tmp_path / "o.mp4"
    export.export(w.doc.project, export.ExportOptions(str(out), "reels"), lambda *a: None, lambda: False)
    saved = np.abs(np.fft.rfft(audio.load(str(out))[0, R:2 * R]))
    for s in (heard, saved):
        assert 20 * np.log10(s[1000] / s[440]) < -15          # the voice went down, the video's 440 Hz did not
    w.doc.save()
    assert Project.load(w.doc.project.path).track_fx[track].gain == -24
    w.doc.undo()
    assert w.doc.project.track_fx.get(track, AudioFx()).is_neutral()


def test_phone_preview_shows_every_shape(window):
    w = window
    for kind in ("upright", "sideways"):
        w.set_phone(kind)
        for shape in ("original", "9:16", "4:5", "1:1", "16:9"):
            w.doc.set_frame(shape=shape)
            r, (cw, ch) = w.preview.frame_rect(), w.doc.canvas
            assert r.width() / r.height() == pytest.approx(cw / ch, rel=0.01)
            assert QRectF(w.preview.rect()).contains(r)
            w.preview.grab()
    assert w.phone_button.isChecked() and w.inspector.shape.phone.value() == "sideways"
    w._next_phone()
    assert not w.preview.phone and not w.phone_button.isChecked()


def test_youtube_window_shows_the_chosen_shape(window):
    from varikal.ui.youtube import YouTubeDialog
    d = YouTubeDialog(window.doc, window.player, window)
    d.show()
    looks = set()
    for shape in ("9:16", "1:1", "16:9"):
        d.shape.set(shape)
        d._check()
        looks.add(pixels(d.sketch.grab().toImage()).tobytes())
    d.close()
    assert len(looks) == 3


def test_typing_never_lands_in_another_caption(window):
    a, b = fill(window)
    window.lyrics.edit_cue(b.id)
    QTest.qWait(20)
    box = window.lyrics.list.findChild(__import__("PySide6.QtWidgets", fromlist=["x"]).QLineEdit)
    box.setText("wrong place")
    with window.doc.edit("Delete", "cues") as p:
        p.cues = [c for c in p.cues if c.id != b.id]
    window.timeline.view.setFocus()
    QTest.qWait(20)
    assert [c.text for c in window.doc.project.cues] == ["njan ninne"]


def test_karaoke_records_the_voice_in_step(window, tmp_path, monkeypatch):
    """The music alone goes to the chosen headphones, and what is sung lands where it was sung."""
    import sounddevice as sd
    from varikal.media import recorder
    w = window
    fill(w)
    beat = np.zeros(6 * R, "f4")
    beat[2 * R:2 * R + 480] = 0.8                       # one click, at two seconds
    sf.write(tmp_path / "music.wav", beat, R)
    monkeypatch.setattr(recorder, "microphones", lambda: [(0, "Test microphone")])
    monkeypatch.setattr(recorder, "headphones", lambda: [(4, "Speakers"), (7, "Test headphones")])
    monkeypatch.setattr(sd, "query_devices", lambda *a: {"default_samplerate": R, "max_input_channels": 1})
    room = {"mic": None, "out": None, "device": [], "heard": []}

    class Stream:
        samplerate, latency = R, 0.02

        def __init__(self, **k):
            self.back, self.on, self.k = k["callback"], False, k
            if k.get("channels") == 2 and "blocksize" in k and k.get("latency") == "high":
                room["out"] = self
                room["device"].append(k["device"])
            else:
                room["mic"] = self

        def start(self):
            self.on = True

        def stop(self):
            self.on = False

        abort = close = stop

    monkeypatch.setattr(sd, "InputStream", lambda **k: Stream(**k))
    monkeypatch.setattr(sd, "OutputStream", lambda **k: Stream(**k))
    w.player.seek(0)
    w.open_karaoke()
    d = w._recorder
    d.add_music(str(tmp_path / "music.wav"))
    d.out.setCurrentIndex(1)
    d._use_output(True)
    wait(lambda: w.player.ready and d.go.isEnabled())
    assert d.music.currentText() == "music" and w.doc.project.sounds[0].muted
    assert w.doc.project.sung_track() == "original"                    # captions still follow the singer
    d._toggle()
    began, sent = None, 0
    end = time.time() + 12
    flag = sd.CallbackFlags()
    clock = type("T", (), {"currentTime": 1.0, "inputBufferAdcTime": 1.0, "outputBufferDacTime": 1.0})
    last = np.zeros(0, "f4")
    while time.time() < end and d.state != "idle":
        out, mic = room["out"], room["mic"]
        if d.state == "on" and out and out.on:
            began = began or time.perf_counter()
            n = int((time.perf_counter() - began) * R) - sent
            if n > 0:
                block = np.zeros((n, 2), "f4")
                out.back(block, n, clock, flag)
                room["heard"].append(block[:, 0].copy())
                sent += n
                if mic and mic.on:                                      # the singer hits every click exactly
                    mic.back(block[:, :1].copy(), n, clock, flag)
            if sent > 3 * R:
                d._toggle()
        elif mic and mic.on:
            mic.back(np.zeros((480, 1), "f4"), 480, clock, flag)
        QTest.qWait(8)
    assert room["device"][-1] == 7
    heard = np.concatenate(room["heard"])
    assert np.abs(heard[int(0.5 * R):int(1.5 * R)]).max() < 1e-3        # the video's own tone is not there
    d.close()
    s = w.doc.project.sounds[-1]
    assert s.name == "Voice" and not s.backing
    take = audio.load(s.path)[0]
    at = np.argmax(np.abs(take)) / R + s.offset - s.begin
    assert at == pytest.approx(2.0, abs=0.05)
    assert w.player.device is None and w._only == ""
    assert not w.doc.project.track_fx[s.track].is_neutral()
    assert {x.name for x in w.doc.project.heard()} == {"music", "Voice"}


def test_karaoke_track_from_the_song_follows_its_cuts(make_video):
    p = Project(video=str(make_video("k.mp4", secs=4)))
    settle(p)
    edit.cut(p, 1.0, "")
    edit.set_speed(p, p.shots[0].id, 2.0)
    lane = edit.mirror_track(p, "original", "x.wav", "Karaoke track")
    a, b = p.tracks()["original"], p.tracks()[lane]
    assert [(x.offset, x.begin, x.end, x.speed) for x in a] == [(x.offset, x.begin, x.end, x.speed) for x in b]
    assert all(x.backing for x in b) and p.sung_track() == "original"


def test_scrolling_a_page_leaves_its_lists_alone(window):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication
    w = window
    w.inspector.show_page("Effects")
    page, box = w.inspector.stack.currentWidget().currentWidget(), w.inspector.fx_target
    QTest.qWait(30)
    at = QPointF(box.rect().center())
    for _ in range(3):
        QApplication.sendEvent(box, QWheelEvent(at, QPointF(box.mapToGlobal(at.toPoint())), QPoint(), QPoint(0, -120),
                                                Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False))
    assert box.currentIndex() == 0 and page.verticalScrollBar().value() > 0


def test_pops_and_clicks_are_repaired_and_a_clean_voice_is_not_touched():
    t, rng = np.arange(8 * R) / R, np.random.default_rng(3)
    turn = 2 * np.pi * np.cumsum(170 * (1 + 0.02 * np.sin(2 * np.pi * 5 * t))) / R
    voice = (sum(np.sin(k * turn + k) / k for k in range(1, 25)) * 0.12 * np.clip(np.sin(2 * np.pi * 0.4 * t) * 4, 0, 1)
             + rng.normal(size=len(t)) * 0.001).astype("f4")
    fx = AudioFx(pops=0.5)
    fixed = lambda x: effects.stretch(np.stack([x, x]), fx)[0]
    assert np.abs(fixed(voice) - voice).max() < 1e-4
    clicks, places = voice.copy(), range(R, 7 * R, 9011)
    for i in places:
        clicks[i:i + 25] += 0.35 * np.exp(-np.arange(25) / 8)
    left = np.array([np.abs((fixed(clicks) - voice)[i - 20:i + 80]).max() for i in places])
    assert (left < 0.1).mean() > 0.9 and np.median(left) < 0.03
    thump = np.zeros_like(voice)
    thump[3 * R:3 * R + 3800] = 0.5 * np.sin(2 * np.pi * 55 * np.arange(3800) / R) * np.hanning(3800)
    assert db((fixed(voice + thump) - voice)[3 * R:3 * R + 3800]) < db(thump[3 * R:3 * R + 3800]) - 5
    assert {effects.PRESETS[k].get("pops") for k in ("Clean recording", "Studio voice", "Karaoke stage")} == {0.5}
