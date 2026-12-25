import json
import time

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QApplication, QComboBox, QLabel,
                               QScrollArea, QScrollBar, QTableWidget, QTabWidget, QWidget)

from varikal.core.model import AudioFx, Cue, Project, Word
from varikal.media.audio import RATE


@pytest.fixture
def window(app, make_video, tmp_path, monkeypatch):
    QSettings.setPath(QSettings.Format.NativeFormat, QSettings.Scope.UserScope, str(tmp_path / "cfg"))
    from varikal.app import create_app
    create_app([])
    from varikal.ui.main_window import MainWindow
    from varikal.ui import main_window
    monkeypatch.setattr(main_window, "ask", lambda *a, **k: True)
    w = MainWindow()
    w.resize(1400, 900)
    w.show()
    w.new_project(str(make_video("song.mp4", secs=6)))
    wait(lambda: len(w.timeline.view.peaks) > 1 and not w.preview.image.isNull())
    yield w
    w.close()


def wait(ok, secs=15):
    end = time.time() + secs
    while not ok():
        assert time.time() < end, "timed out"
        QTest.qWait(10)


def fill(w):
    rows = [("njan", "ഞാൻ", 0.5, 0.9), ("ninne", "നിന്നെ", 0.9, 1.5)], [("kandu", "കണ്ടു", 2.0, 2.6), ("mazha", "മഴ", 2.6, 3.2)]
    w._use_cues([Cue.from_words([Word(t, a, b, n) for t, n, a, b in r]) for r in rows], "Listen", False)
    return w.doc.project.cues


def drag(view, start: QPointF, dx: float):
    a, b = start.toPoint(), (start + QPointF(dx, 0)).toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=a)
    for k in (0.3, 0.7, 1.0):
        QTest.mouseMove(view, QPoint(round(a.x() + (b.x() - a.x()) * k), a.y()))
        QTest.qWait(5)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=b)


def at(view, t, track):
    return QPointF(view.x(t), view.tracks()[track].center().y())


def test_drag_trim_snap_and_undo(window):
    a, b = fill(window)
    v = window.timeline.view
    v.snap = False
    drag(v, at(v, 2.3, "Captions"), 0.5 * v.pps)
    assert b.start == pytest.approx(2.5, abs=0.02) and b.words[1].start == pytest.approx(3.1, abs=0.02)
    drag(v, at(v, b.start + 0.3, "Captions"), -5 * v.pps)             # cannot pass its neighbour
    assert b.start == pytest.approx(a.end, abs=0.001)
    window.doc.undo()
    window.doc.undo()
    a, b = window.doc.project.cues
    assert b.start == 2.0
    drag(v, at(v, a.words[0].end, "Words"), 0.2 * v.pps)               # shared word edge moves both
    assert a.words[0].end == a.words[1].start == pytest.approx(1.1, abs=0.02)
    window.doc.redo()                                                  # a new edit clears redo
    assert a.words[0].end == pytest.approx(1.1, abs=0.02)
    v.snap = True
    window.player.seek(1.8)
    edge = QPointF(v.x(b.start) + 1, v.tracks()["Captions"].center().y())
    drag(v, edge, -0.2 * v.pps + 3)
    assert b.start == pytest.approx(1.8, abs=0.001)


def test_zoom_keeps_the_moment_under_the_cursor(window):
    v = window.timeline.view
    before = v.time(700)
    v.set_scale(v.pps * 3, 700)
    assert v.time(700) == pytest.approx(before, abs=0.01)
    window.timeline.bar.setValue(1000)
    assert v.left == pytest.approx(1.0, abs=0.01)


def test_correcting_words_teaches_spelling_and_undo_restores(window):
    a, _ = fill(window)
    window.doc.set_text(a.id, "njaan ninne")
    assert a.edited and a.words[0].start == 0.5
    assert json.loads(window.doc.learner.path.read_text("utf-8"))["words"] == {"ഞാൻ": "njaan"}
    window.doc.undo()
    assert window.doc.project.cues[0].text == "njan ninne"


def test_inline_edit_with_line_break(window):
    a, _ = fill(window)
    window.lyrics.model_view.setData(window.lyrics.model_view.index(0), "njan / ninne")
    assert a.text == "njan\nninne"


def test_text_editor_changes_come_back(window):
    a, _ = fill(window)
    window.doc.select([a.id])
    window.doc.style_scope = "selected"
    window.doc.set_style({"font": "Anton"})
    window.doc.save()
    path = window.doc.project.lyrics_path
    path.write_text(path.read_text("utf-8").replace("ninne", "ninneyum"), "utf-8")
    wait(lambda: "ninneyum" in window.doc.project.cues[0].text)
    assert window.doc.project.cues[0].style == {"font": "Anton"} and window.doc.project.cues[0].edited
    good = window.doc.project.cues[0].text
    window.doc.save()
    path.write_text("[broken", "utf-8")
    wait(lambda: "Line 1" in window.toast.text())
    assert window.doc.project.cues[0].text == good


def test_project_reopens_as_it_was(window):
    fill(window)
    window.doc.set_fx({"reverb": 0.3})
    window.doc.set_style({"y": 0.3})
    path = window.doc.project.path
    window.doc.save()
    was = window.doc.project
    window.open_project(path)
    assert window.doc.project == was and window.doc.project is not was


def test_split_join_delete_add(window):
    a, b = fill(window)
    window.player.seek(0.95)
    window.split()
    assert [c.text for c in window.doc.project.cues] == ["njan", "ninne", "kandu mazha"]
    window.doc.select([c.id for c in window.doc.project.cues[:2]])
    window.merge()
    assert [c.text for c in window.doc.project.cues] == ["njan ninne", "kandu mazha"]
    window.delete()
    assert len(window.doc.project.cues) == 1
    window.player.seek(4)
    window.doc.add_cue(4, 6)
    assert window.doc.project.cues[-1].start == 4
    assert window.doc.add_cue(4.5, 6) == "" or window.doc.project.cues[-1].start >= 5.9


def test_dragging_the_caption_moves_it_as_one_undo_step(window):
    a, _ = fill(window)
    window.player.seek(0.7)
    pv = window.preview
    start = pv._block(a).center()
    n = len(window.doc._undo)
    QTest.mousePress(pv, Qt.MouseButton.LeftButton, pos=start.toPoint())
    for dy in (-40, -80, -120):
        QTest.mouseMove(pv, (start + QPointF(0, dy)).toPoint())
        QTest.qWait(400)
    QTest.mouseRelease(pv, Qt.MouseButton.LeftButton)
    assert window.doc.project.style.y == pytest.approx(0.58 - 120 / pv.frame_rect().height(), abs=0.02)
    assert len(window.doc._undo) == n + 1
    window.doc.undo()
    assert window.doc.project.style.y == 0.58


def test_browsing_fonts_previews_and_escape_restores(window):
    box = window.inspector.font_box
    n = len(window.doc._undo)
    box.showPopup()
    box.highlighted.emit(box.findText("Anton"))
    assert window.doc.project.style.font == "Anton"
    box.hidePopup()
    QTest.qWait(30)
    assert window.doc.project.style.font == "Poppins" and len(window.doc._undo) <= n + 1


def test_every_control_updates_the_style(window):
    ins = window.inspector
    ins._style["size"].slider.setValue(120)
    ins._style["karaoke"]._buttons["box"].click()
    ins._style["x"].spin.setValue(25)
    s = window.doc.project.style
    assert (s.size, s.karaoke, s.x) == (12, "box", 0.25)
    from varikal.ui.presets import PRESETS
    for name in PRESETS:
        ins._apply_preset(name)
        window.grab()
    assert window.doc.project.style.x == 0.25       # looks do not move captions


def test_tap_sync(window):
    a, b = fill(window)
    window.tapsync.start()
    clock = {"t": 1.0}
    window.player.position = lambda: clock["t"]
    for t in (1.08, 1.58, 3.08, 3.58):
        clock["t"] = t
        QTest.keyClick(window, Qt.Key.Key_Space)
    del window.player.position
    assert not window.tapsync.active
    assert [round(w.start, 2) for c in window.doc.project.cues for w in c.words] == [1.0, 1.5, 3.0, 3.5]
    for c in window.doc.project.cues:
        assert c.start <= c.words[0].start and c.words[-1].end <= c.end + 1e-6
    window.doc.undo()
    assert window.doc.project.cues[0].start == 0.5


def test_offline_alignment_job_still_gives_usable_captions(window, monkeypatch, tmp_path):
    """No models and no network: the real worker falls back and says so."""
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.setenv(k, "http://127.0.0.1:9")
    for k in ("TORCH_HOME", "HF_HOME"):
        monkeypatch.setenv(k, str(tmp_path / k))
    window.lyrics.text.setPlainText("ഞാൻ നിന്നെ കണ്ടു\nmazha peythu")
    window.align()
    assert window.job_panel.isVisible() and not window.actions_["export"].isEnabled()
    wait(lambda: window.job is None, 90)
    assert [c.text for c in window.doc.project.cues] == ["njan ninne kandu", "mazha peythu"]
    assert window.doc.project.cues[0].words[0].native == "ഞാൻ"
    assert "rough guess" in window.toast.text()


def test_stopping_a_job(window):
    window.lyrics.text.setPlainText("one two")
    window.align()
    window.job.stop()
    wait(lambda: window.job is None)
    assert window.toast.text() == "Stopped." and window.doc.project.cues == []


def test_video_follows_seeking(window):
    before = window.preview.image.copy()
    window.player.seek(4.0)
    wait(lambda: window.preview.image != before)


class _Clock:
    currentTime, outputBufferDacTime = 0.0, 0.0


def test_player_streams_the_edited_sound_without_gaps(app):
    from varikal.media import effects
    from varikal.media.player import Player
    tone = np.sin(np.arange(RATE * 3) * 2 * np.pi * 330 / RATE).astype(np.float32) * 0.3
    tone = np.stack([tone, tone])
    fx = AudioFx(reverb=0.3, bass=3, comp_on=True)
    p = Player()
    p.load(tone, 3.0, fx)
    out = []
    for _ in range(100):
        block = np.zeros((1024, 2), np.float32)
        p._fill(block, 1024, _Clock, None)
        out.append(block)
    heard, want = np.concatenate(out).T, effects.render(tone, fx)
    n = heard.shape[1]
    assert np.isfinite(heard).all() and np.abs(heard).max() > 0.1
    best = min(np.abs(heard[:, 9600 + d:n] - want[:, 9600:n - d]).mean() for d in range(0, 600, 1))
    assert best < 0.01                     # what you hear is what is exported, bar a few ms of delay
    p.close()


def test_player_tempo_keeps_the_original_clock(app):
    from varikal.media.player import Player
    p = Player()
    p.load(np.zeros((2, RATE * 4), np.float32), 4.0, AudioFx(tempo=2.0))
    wait(lambda: p._rate == 2.0)
    p.seek(1.0)
    p.play()
    t0, a = time.perf_counter(), p.position()
    QTest.qWait(500)
    b, dt = p.position(), time.perf_counter() - t0
    assert b - a == pytest.approx(2 * dt, abs=0.15)
    p.seek(3.9)
    wait(lambda: not p.playing)            # stops at the end
    p.close()


def test_export_dialog_saves(window):
    from varikal.ui.dialogs import ExportDialog
    fill(window)
    d = ExportDialog(window.doc, window)
    d.choices["master"].setChecked(True)
    assert d.path.text().endswith("song captioned.mp4")
    d._start()
    wait(lambda: d.saved_to, 60)
    assert "Saved" in d.status.text()
    d._start()                             # a second save asks before replacing
    assert d.go.text() == "Replace file"
    d.close()


def test_audio_only_project(window, tmp_path):
    import soundfile as sf
    path = tmp_path / "song.wav"
    sf.write(path, np.zeros((RATE * 2, 2)), RATE)
    window.new_project(str(path))
    fill(window)
    window.grab()
    assert not window.actions_["export"].isEnabled() and window.actions_["align"] is not None
    assert Project.load(window.doc.project.path).video == str(path)


PAGES = ("Look", "Motion", "Timing", "Colour", "Shape", "Effects", "Sync")


def every_page(w):
    """Show each page of the window in turn, with a second sound so all controls exist."""
    fill(w)
    w.doc.add_sound(w.doc.project.video, "Voice", 0.5)
    w.doc.select([w.doc.project.cues[0].id])
    for name in PAGES:
        w.lyrics.setCurrentIndex(PAGES.index(name) % 2)
        w.inspector.show_page(name)
        QTest.qWait(15)
        yield name


def dialogs(w):
    from varikal.ui.dialogs import ExportDialog, TrainDialog
    from varikal.ui.karaoke import KaraokeDialog
    from varikal.ui.phone_link import PhoneDialog
    from varikal.ui.record_dialog import RecordDialog
    from varikal.ui.setup_dialog import SetupDialog
    from varikal.ui.tour import HelpDialog
    from varikal.ui.youtube import YouTubeDialog
    return [ExportDialog(w.doc, w), TrainDialog(w.doc, w.lyrics.job_options(), w), YouTubeDialog(w.doc, w.player, w),
            RecordDialog(w.doc, w.player, w), HelpDialog(w), SetupDialog(w), PhoneDialog(w),
            KaraokeDialog(w.doc, w.player, w._listen_to, lambda: None, w)]


def test_side_panels_are_never_cut_off(window):
    window.top.setSizes([1, 5000, 1])       # as narrow as they go
    for name in every_page(window):
        for area in window.findChildren(QScrollArea):
            if area.isVisible() and area.widget():
                assert area.widget().minimumSizeHint().width() <= area.viewport().width(), (name, area)


def test_fits_a_small_laptop_screen(window):
    window.resize(1180, 640)                # 1920 x 1080 at 150 %, less the taskbar
    QTest.qWait(30)
    assert window.width() == 1180 and window.height() == 640
    for key in ("new", "record", "colour", "learn"):
        assert window.tool_button(key).isVisible(), key
    assert window.export_button.isVisible() and window.preview.height() > 100


def test_everything_explains_itself_on_hover(window):
    def silent(root):
        kinds = (QAbstractButton, QAbstractSlider, QAbstractSpinBox, QComboBox)
        out = []
        for one in root.findChildren(QWidget):
            if not isinstance(one, kinds) or not one.isVisible() or isinstance(one, QScrollBar):
                continue
            if isinstance(one.parent(), (QTableWidget, QScrollBar)) or one.objectName() == "qt_toolbar_ext_button":
                continue
            up = one
            while up is not None and up is not root and not up.toolTip():
                up = up.parentWidget()
            if (up is None or up is root) and getattr(one, "text", lambda: "")() not in ("Close", "Back", "Next", "Download", "Not now"):
                out.append((type(one).__name__, one.accessibleName() or getattr(one, "text", lambda: "")()))
        return out
    missing = set()
    for _ in every_page(window):
        missing.update(silent(window))
    for d in dialogs(window):
        d.show()
        tabs = d.findChild(QTabWidget)
        for i in range(tabs.count() if tabs else 1):
            if tabs:
                tabs.setCurrentIndex(i)
            QTest.qWait(10)
            missing.update((type(d).__name__, *m) for m in silent(d))
        d.close()
    assert not missing


@pytest.mark.parametrize("dark", [False, True])
def test_all_text_is_readable_in_both_modes(window, dark):
    """Measures the drawn text of every label against the pixels around it."""
    from varikal.ui import theme
    theme.apply(QApplication.instance(), dark)
    faint = set()

    def look(root, where):
        picture = root.grab().toImage().convertToFormat(QImage.Format.Format_RGB888)
        px = np.frombuffer(picture.constBits(), np.uint8).reshape(picture.height(), picture.bytesPerLine())
        px = px[:, :picture.width() * 3].reshape(picture.height(), -1, 3) / 255
        lum = np.where(px <= 0.04045, px / 12.92, ((px + 0.055) / 1.055) ** 2.4) @ [0.2126, 0.7152, 0.0722]
        for one in root.findChildren(QLabel) + root.findChildren(QAbstractButton):
            text = one.text()
            if not one.isVisible() or not one.isEnabled() or not text or one.visibleRegion().boundingRect().height() < one.height():
                continue
            r = QRect(one.mapTo(root, QPoint(0, 0)), one.size()).intersected(picture.rect())
            seen = lum[r.top():r.bottom() + 1, r.left():r.right() + 1].ravel()
            if len(seen) < 60:
                continue
            ground = np.median(seen)
            best = max((ground + 0.05) / (seen.min() + 0.05), (seen.max() + 0.05) / (ground + 0.05))
            if best < 4.5:
                faint.add((where, text[:30], round(best, 1)))

    try:
        for name in every_page(window):
            look(window, name)
        for d in dialogs(window):
            d.show()
            QTest.qWait(10)
            look(d, type(d).__name__)
            d.close()
    finally:
        theme.apply(QApplication.instance(), False)
    assert not faint


def test_dragging_a_sound_clip_moves_it(window):
    v, doc = window.timeline.view, window.doc
    v.snap = False
    doc.add_sound(doc.project.video, "Voice", 0.0)
    s = doc.project.sounds[-1]
    wait(lambda: v.clips())
    QTest.qWait(30)
    before = window.player._source.copy()
    lane, *_ = v.clips()[s.id]
    drag(v, QPointF(v.x(2.0), lane.center().y()), v.x(3.0) - v.x(2.0))
    assert doc.project.sound(s.id).offset == pytest.approx(1.0, abs=0.05)
    assert not np.array_equal(window.player._source[:RATE * 3], before[:RATE * 3])       # heard at once
    doc.undo()
    assert doc.project.sound(s.id).offset == 0.0


def test_dragging_the_picture_keeps_captions_with_the_sound(window):
    v, doc = window.timeline.view, window.doc
    fill(window)
    v.snap = False
    doc.follow_sound = False
    lane, *_ = v.clips()["video"]
    times = [c.start for c in doc.project.cues]
    drag(v, QPointF(v.x(2.0), lane.center().y()), v.x(2.5) - v.x(2.0))
    assert doc.project.shots[0].offset == pytest.approx(0.5, abs=0.05)
    assert [c.start for c in doc.project.cues] == times


def test_typing_seconds_moves_a_clip(window):
    window.inspector.show_page("Sync")
    window.doc.add_sound(window.doc.project.video, "Voice", 0.0)
    QTest.qWait(30)
    spin = [s for s in window.inspector.clips.findChildren(QAbstractSpinBox) if s.isVisible() and s.suffix().strip() == "s"][-1]
    spin.setValue(0.75)
    spin.editingFinished.emit()
    assert window.doc.project.sounds[-1].offset == pytest.approx(0.75)


def test_lyrics_heard_on_a_moved_sound_land_in_the_right_place(window):
    doc = window.doc
    sound = doc.project.sung()
    doc.set_sound(sound.id, "Move", offset=1.5)
    window._job_sound = sound.id
    (cue,) = window._on_timeline([Cue.from_words([Word("njan", 0.5, 0.9)])])
    assert cue.start == pytest.approx(2.0) and cue.words[0].end == pytest.approx(2.4)


def test_colour_changes_reach_the_preview(window):
    before = window.preview.image.pixelColor(20, 20)
    window.doc.set_grade(dict(brightness=60))
    wait(lambda: window.preview.image.pixelColor(20, 20) != before)
    window.actions_["compare"].trigger()
    wait(lambda: window.preview.image.pixelColor(20, 20) == before)


def test_right_click_menus(window):
    fill(window)
    seen = []
    keep = window._menu

    def spy(menu):
        seen.append(menu)
        return keep(menu)
    window._menu = spy
    window._picture_menu(QPoint(10, 10))
    assert "Adjust colour, curves and vignette…" in [a.text() for a in seen[0].actions()]
    seen[0].close()
    for kind, item in (("caption", window.doc.project.cues[0].id), ("video", "video"), ("sound", window.doc.project.sounds[0].id)):
        n = len(seen)
        window._timeline_menu(kind, item, QPoint(10, 10))
        assert seen[n].actions()
        seen[n].close()


def test_a_recording_becomes_a_clip(window, monkeypatch, tmp_path):
    """Stands in for the sound card; everything after it is the real thing."""
    import sounddevice as sd
    from varikal.media import recorder
    monkeypatch.setattr(recorder, "microphones", lambda: [(0, "Test microphone")])

    class FakeInput:
        samplerate, latency = 48000, 0.01

        def __init__(self, **k):
            self.back, self.on = k["callback"], False

        def start(self):
            self.on = True

        def feed(self, n):
            tone = np.full((n, 1), 0.3, np.float32)
            self.back(tone, n, type("T", (), {"currentTime": 1.0, "inputBufferAdcTime": 0.99})(), sd.CallbackFlags())

        def stop(self):
            self.on = False

        abort = stop

        def close(self):
            pass

    made = []
    monkeypatch.setattr(sd, "query_devices", lambda *a: {"default_samplerate": 48000, "max_input_channels": 1})
    monkeypatch.setattr(sd, "InputStream", lambda **k: made.append(FakeInput(**k)) or made[-1])
    window.open_recorder()
    d = window._recorder
    d.play_along.setChecked(False)
    d._toggle()
    end = time.time() + 6
    while time.time() < end and d.rec is not None:
        if made:
            made[-1].feed(4800)
        QTest.qWait(100)
    d._toggle()
    d.close()
    s = window.doc.project.sounds[-1]
    assert s.path and s.name == "Voice"
    from varikal.media import probe
    assert probe.probe(s.path).duration > 1


def test_tour_walks_and_skips(window):
    from varikal.ui.guides import guides
    from varikal.ui.tour import Tour
    for name, g in guides(window).items():
        steps = g.steps
        tour = Tour(window, steps)
        for i in range(len(steps)):
            assert tour.i == i and tour.rect().contains(tour.card.geometry()), (name, i)
            assert not tour.hole.isNull(), f"{name}: step {i + 1} points at nothing"
            tour.go(1)
    left = []
    tour = Tour(window, guides(window)["Colour and shape"].steps)
    tour.ended.connect(lambda: left.append(True))
    tour.skip.click()
    assert left


def test_title_bar_buttons(window):
    from varikal.ui import theme
    window.toggle_dark()
    assert theme.dark
    window.toggle_dark()
    assert not theme.dark
    window.toggle_maximised()
    assert window.isMaximized()
    window.toggle_maximised()
    assert not window.isMaximized()
    assert "Varikal" in window.windowTitle() and window.title_bar.name.text() != ""


def test_youtube_rules():
    from varikal.ui.youtube import checks, draft
    fine = lambda *a: all(ok for ok, _ in checks(*a))
    assert fine("short", (1080, 1920), 45) and fine("long", (1920, 1080), 45) and fine("long", (1080, 1920), 400)
    assert not fine("short", (1080, 1920), 90)          # copyright claims over a minute
    assert not fine("short", (1080, 1920), 181) and not fine("short", (1920, 1080), 30)
    assert not fine("long", (1080, 1920), 60)           # would become a Short
    title, text, tags = draft("short", "x" * 200, "ta", [Cue.from_words([Word("kaadhal", 0, 1)])])
    assert len(title) == 100 and "#shorts" in text and "tanglish" in tags


def test_youtube_dialog_saves_a_short(window):
    from varikal.media.probe import probe
    from varikal.ui.youtube import YouTubeDialog
    fill(window)
    d = YouTubeDialog(window.doc, window.player, window)
    d.show()
    d.kind.set("short")
    d.kind.changed.emit("short")
    d.shape.set("1:1")
    d.sharp.setChecked(False)
    d.srt.setChecked(True)
    d.start.setValue(1.0)
    d.end.setValue(4.0)
    d._start()
    wait(lambda: d.thread_ is None, 60)
    info = probe(d.saved_to)
    assert (info.width, info.height) == (1080, 1080) and info.duration == pytest.approx(3.0, abs=0.1)
    srt = open(d.saved_to[:-4] + ".srt", encoding="utf-8").read()
    assert "00:00:01,000 --> 00:00:02,200" in srt       # the caption at 2.0 s, one second earlier
    d.close()


def test_save_a_still(window, monkeypatch, tmp_path):
    from PySide6.QtWidgets import QFileDialog
    out = tmp_path / "still.png"
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *a, **k: (str(out), ""))
    window.save_still()
    m = window.doc.media
    assert QImage(str(out)).size().toTuple() == (m.width, m.height)


def grab(view, t, clip, dx, inside=2, modifier=Qt.KeyboardModifier.NoModifier):
    """Press at ``t`` in a clip's lane, ``inside`` pixels further, and drag sideways."""
    lane = view.clips()[clip][0]
    a = QPointF(view.x(t) + inside, lane.center().y()).toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, modifier, a)
    for k in (0.3, 0.7, 1.0):
        QTest.mouseMove(view, QPoint(round(a.x() + dx * k), a.y()))
        QTest.qWait(5)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, modifier, QPoint(round(a.x() + dx), a.y()))


def ready(w):
    fill(w)
    v = w.timeline.view
    v.snap = False
    return w.doc, v, w.actions_


def test_cut_delete_and_undo_by_keyboard(window):
    doc, v, a = ready(window)
    v.setFocus()
    window.player.seek(1.8)
    QTest.keyClick(v, Qt.Key.Key_C)
    assert len(doc.project.shots) == len(doc.project.sounds) == 2 and doc.project.linked and a["link"].isChecked()
    window.player.seek(3.4)
    QTest.keyClick(v, Qt.Key.Key_S)                         # with a clip chosen, S cuts it too
    assert [round(s.offset, 2) for s in doc.project.shots] == [0, 1.8, 3.4]
    doc.select_clip(doc.project.shots[1].id)
    QTest.keyClick(v, Qt.Key.Key_Delete)
    assert doc.length == pytest.approx(6 - 1.6, abs=0.05) and [c.text for c in doc.project.cues] == ["njan ninne"]
    assert window.player.duration == pytest.approx(doc.length, abs=0.01)
    for _ in range(3):
        doc.undo()
    assert len(doc.project.shots) == 1 and len(doc.project.cues) == 2 and not doc.project.linked
    doc.select_clip("video")
    QTest.keyClick(v, Qt.Key.Key_Delete)                    # the last piece stays
    assert len(doc.project.shots) == 1 and "all that is left" in window.toast.text()


def test_the_picture_follows_the_cut(window):
    doc, v, a = ready(window)
    asked = []
    window.reader.request = lambda path, t: asked.append(round(t, 2))
    doc.cut(2.0)
    doc.cut(4.0)
    doc.delete_clip(doc.project.shots[1].id, close=False)
    window.player.seek(1.0)
    assert asked[-1] == 1.0
    n = len(asked)
    window.player.seek(3.0)
    assert len(asked) == n and doc.shot_shown(3.0) is None  # black
    doc.close_gaps()
    window.player.seek(3.0)
    assert asked[-1] == 5.0
    window.player.seek(doc.length)
    assert doc.shot_shown(doc.length) is not None, "the last picture stays at the very end"


def test_trimming_a_clip_with_and_without_the_rest(window):
    doc, v, a = ready(window)
    doc.cut(3.0)
    first, second = (s.id for s in doc.project.shots)
    grab(v, 3.0, first, -1.0 * v.pps, inside=-3)
    assert doc.project.piece(first).stop == pytest.approx(2.0, abs=0.05)
    assert doc.project.sounds[0].stop == pytest.approx(2.0, abs=0.05), "its sound is trimmed too"
    assert doc.project.piece(second).offset == 3.0 and "black gap" in window.toast.text()
    doc.undo()
    a["ripple"].trigger()
    grab(v, 3.0, first, -1.0 * v.pps, inside=-3)
    assert doc.project.piece(second).offset == pytest.approx(2.0, abs=0.05) == doc.project.shots[0].stop
    grab(v, doc.project.shots[0].stop, first, 0.5 * v.pps, inside=-3)      # bring some back
    assert doc.project.piece(second).offset == pytest.approx(2.5, abs=0.1)
    grab(v, 0.0, first, 0.5 * v.pps)                                        # and trim the beginning
    x = doc.project.piece(first)
    assert x.offset == 0 and x.begin == pytest.approx(0.5, abs=0.05)


def test_dragging_a_clip_past_its_neighbour_swaps_them(window):
    doc, v, a = ready(window)
    doc.cut(1.8)
    first, second = (s.id for s in doc.project.shots)
    grab(v, 1.0, first, 3.5 * v.pps)
    assert [s.id for s in doc.project.shots] == [second, first]
    assert [s.offset for s in doc.project.shots] == pytest.approx([0, 4.2], abs=0.05)
    assert [c.text for c in doc.project.cues] == ["kandu mazha", "njan ninne"]
    assert doc.project.cues[1].start == pytest.approx(4.7, abs=0.05)
    doc.undo()
    grab(v, 1.0, first, 0.3 * v.pps)                        # no room to slide
    assert doc.project.piece(first).offset == 0 and "in the way" in window.toast.text()


def test_resizing_a_caption_can_move_the_rest(window):
    doc, v, a = ready(window)
    one, two = (c.id for c in doc.project.cues)
    get = lambda i: doc.project.cue(i)
    edge = lambda t, dx, mod=Qt.KeyboardModifier.NoModifier, track="Captions": _pull(v, at(v, t, track), dx, mod)
    end = lambda: get(one).end - 2 / v.pps
    edge(end(), 0.4 * v.pps)                                # off: only this one
    assert get(one).end == pytest.approx(1.9, abs=0.03) and get(two).start == 2.0
    doc.undo()
    a["ripple"].trigger()
    edge(end(), 1.0 * v.pps)                                # on: it can grow past where the next one was
    assert get(one).end == pytest.approx(2.5, abs=0.03)
    assert get(two).start == pytest.approx(3.0, abs=0.03) and get(two).words[1].start == pytest.approx(3.6, abs=0.03)
    doc.undo()
    assert get(two).start == 2.0
    edge(get(one).words[0].end, 0.3 * v.pps, track="Words")  # words push words and captions
    assert get(one).words[1].start == pytest.approx(1.2, abs=0.03) and get(one).words[1].end == pytest.approx(1.8, abs=0.03)
    assert get(two).start == pytest.approx(2.3, abs=0.03)
    doc.undo()
    edge(1.0, 0.5 * v.pps)                                  # moving one takes those after it
    assert get(one).start == pytest.approx(1.0, abs=0.03) and get(two).start == pytest.approx(2.5, abs=0.03)
    doc.undo()
    edge(get(two).start + 2 / v.pps, 0.3 * v.pps)           # the left edge pulls the earlier ones
    assert get(two).start == pytest.approx(2.3, abs=0.03) and get(one).start == pytest.approx(0.8, abs=0.03)
    doc.undo()
    edge(end(), 99 * v.pps)                                 # nothing leaves the video
    assert get(two).end == pytest.approx(doc.length, abs=0.01) and "reached the end" in window.toast.text()
    doc.undo()
    edge(end(), 0.4 * v.pps, Qt.KeyboardModifier.AltModifier)       # Alt turns it round once
    assert get(two).start == 2.0
    window.inspector.show_page("Timing")
    doc.undo()
    doc.select([one])
    window.inspector.table.item(0, 2).setText("1.2")        # typed times follow the switch too
    assert get(two).start == pytest.approx(2.3, abs=0.01)


def _pull(view, start, dx, mod):
    a = start.toPoint()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, mod, a)
    for k in (0.3, 0.7, 1.0):
        QTest.mouseMove(view, QPoint(round(a.x() + dx * k), a.y()))
        QTest.qWait(5)
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, mod, QPoint(round(a.x() + dx), a.y()))


def test_marked_part_is_cut_out_or_kept(window):
    doc, v, a = ready(window)
    window.player.seek(1.7)
    a["mark_in"].trigger()
    window.player.seek(3.5)
    a["mark_out"].trigger()
    a["cut_out"].trigger()
    assert doc.length == pytest.approx(4.2, abs=0.05) and len(doc.project.cues) == 1 and doc.marks == (None, None)
    doc.undo()
    doc.mark(1.7, 3.5)
    a["keep_marked"].trigger()
    assert doc.length == pytest.approx(1.8, abs=0.05) and doc.project.cues[0].start == pytest.approx(0.3, abs=0.02)


def test_adding_a_video_of_another_shape(window, make_video):
    doc, v, a = ready(window)
    other = str(make_video("tall.mp4", secs=3))
    doc.add_video(other, 3.0)
    assert [round(s.offset, 1) for s in doc.project.shots] == [0, 3, 6] and doc.length == pytest.approx(9, abs=0.1)
    wait(lambda: v.thumbs.get(other) and other in window._tracks)
    window.player.seek(4.0)
    assert window._source(4.0) == (other, pytest.approx(1.0))
    doc.save()
    window.open_project(doc.project.path)
    assert len(window.doc.project.shots) == 3


def test_clip_menus_fades_and_silence(window):
    from PySide6.QtWidgets import QMenu
    doc, v, a = ready(window)
    doc.cut(3.0)
    clip = doc.project.sounds[1].id
    for kind, item in (("sound", clip), ("video", doc.project.shots[0].id)):
        window._timeline_menu(kind, item, QPoint(10, 10))
        texts = [x.text() for x in QApplication.activePopupWidget().actions()]
        assert {"Cut", "Delete", "Duplicate", "Fade in", "Move the rest along"} <= set(texts)
        QApplication.activePopupWidget().close()
    doc.select_clip(clip)
    window.inspector.show_page("Sync")
    window.inspector.clips.fades["fade_out"].changed.emit(1.5)
    assert doc.project.sounds[1].fade_out == doc.project.shots[1].fade_out == 1.5
    doc.set_piece(clip, "Mute sound", muted=True)
    assert [s.muted for s in doc.project.sounds] == [False, True]
    doc.duplicate_clip(clip)
    assert len(doc.project.shots) == 3 and doc.length == pytest.approx(9, abs=0.1)


def test_dragging_stays_quick_with_a_long_song(window):
    doc, v, a = ready(window)
    window._use_cues([Cue.from_words([Word(f"w{k}", i * 0.02 + k * 0.003, i * 0.02 + k * 0.003 + 0.003) for k in range(6)])
                      for i in range(290)], "Listen", False)
    a["ripple"].trigger()
    doc.begin("Trim caption", "cues")
    t = time.perf_counter()
    for k in range(10):
        from varikal.core import edit
        doc.retry(lambda p: edit.push_end(p, p.cues[5].id, "end", 0.14 + k * 0.001, 6.0))
    assert (time.perf_counter() - t) / 10 < 0.12
    doc.commit()
