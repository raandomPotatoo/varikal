"""Press everything that can be pressed, and check that something happens."""

import sys
from copy import deepcopy

import pytest
from PySide6.QtCore import QEvent, QObject
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QAbstractSpinBox, QApplication, QComboBox, QDialog, QFileDialog, QLabel, QMenu, QTabWidget

from test_ui import fill, window  # noqa: F401
from varikal.ui import theme


class Watch(QObject):
    """Everything a press can change, in one comparable value."""

    def __init__(self, w, monkeypatch):
        super().__init__()
        self.w, self.count, self.errors = w, 0, []
        from varikal.ui import dialogs, main_window, setup_dialog, youtube

        def saw(*_, **__):
            self.count += 1

        monkeypatch.setattr(QDialog, "exec", lambda d: (saw(), d.deleteLater(), 0)[-1])
        for name in ("getOpenFileName", "getSaveFileName"):
            monkeypatch.setattr(QFileDialog, name, lambda *a, **k: (saw(), ("", ""))[-1])
        monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *a, **k: (saw(), ([], ""))[-1])
        monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *a, **k: (saw(), "")[-1])
        monkeypatch.setattr(QMenu, "popup", saw)
        monkeypatch.setattr(QMenu, "exec", saw)
        monkeypatch.setattr(main_window, "speech_ready", lambda: True)
        monkeypatch.setattr(main_window.MainWindow, "_start_job", saw)
        monkeypatch.setattr(main_window.QDesktopServices, "openUrl", saw)
        for m in (dialogs, youtube):
            monkeypatch.setattr(m, "reveal", saw)
        monkeypatch.setattr(sys, "excepthook", lambda t, e, tb: self.errors.append(repr(e)))
        w.doc.notice.connect(saw)

    def state(self, *more):
        w, d = self.w, self.w.doc
        tabs = [t.currentIndex() for t in w.findChildren(QTabWidget)]
        texts = [x.text() for m in more for x in m.findChildren(QAbstractButton)]
        checks = [x.isChecked() for m in (w, *more) for x in m.findChildren(QAbstractButton)]
        spins = [x.value() for m in more for x in m.findChildren(QAbstractSpinBox) if hasattr(x, "value")]
        boxes = [x.currentIndex() for m in (w, *more) for x in m.findChildren(QComboBox)]
        return repr((self.count, theme.dark, d.project.to_dict() if hasattr(d.project, "to_dict") else d.project, d.selection, d.clip, d.marks,
                     d.fx_target, d.undo_label, d.redo_label, round(w.player.position(), 3), w.player.playing, w.player.loop, w.timeline.view.pps,
                     w.timeline.view.snap, w.preview.phone, w.preview.show_safe, w.preview.compare, w.inspector.page(),
                     w._recorder is not None, w._tour is not None, w.toast.text() if w.toast.isVisible() else "", tabs, checks, boxes,
                     texts, spins, [m.isVisible() for m in more], [x.text() for m in more for x in m.findChildren(QLabel)], w.isMaximized(), w.isMinimized(), w.isVisible(), w.focusWidget() is not None and w.focusWidget().accessibleName(),
                     QApplication.clipboard().text(), w.tapsync.active, w.lyrics.text.toPlainText()))


def fresh(w):
    """The same starting point for each press: two clips, captions, one chosen, some undo and redo."""
    w.player.pause()
    w.doc.select_clip("")
    if w.tapsync.active:
        w.tapsync.stop()
    if w._recorder:
        w._recorder.reject()
    w.toast.hide()
    QApplication.clipboard().clear()
    w.showNormal()


def test_every_menu_entry_does_something(window, monkeypatch):
    w = window
    fill(w)
    start = deepcopy(w.doc.project)
    see = Watch(w, monkeypatch)
    skip = {"quit"}
    dead = []
    for key, a in w.actions_.items():
        if key in skip:
            continue
        fresh(w)
        w.doc.replace(deepcopy(start), w.doc.media)
        w.doc.cut(3.0, "")
        w.doc.mark(1.0, 2.0)
        w.player.seek(2.3)
        if key == "merge":
            w.doc.select([c.id for c in w.doc.project.cues])
        elif key in ("delete_gap", "duplicate", "speed", "trim_start", "trim_end"):
            w.doc.select_clip(w.doc.project.shot_at(2.3).id)
        if key == "close_gaps":
            w.doc.delete_clip(w.doc.project.shots[0].id, False)
        if key == "redo":
            w.doc.undo()
        w.inspector.show_page("Motion")
        w.lyrics.setCurrentIndex(1)
        w.timeline.view.setFocus()
        w.timeline.view.set_scale(150)
        w._update_actions()
        if key in ("align",):
            w.lyrics.text.setPlainText("njan ninne")
        assert a.isEnabled(), key
        before = see.state()
        a.trigger()
        QTest.qWait(15)
        if see.state() == before:
            dead.append(key)
    assert not see.errors, see.errors
    assert not dead, dead


def press_all(root, see, skip=()):
    """Press each button in ``root``, on every tab. Returns the ones after which nothing had changed."""
    dead, seen = [], set()
    tabs = root.findChildren(QTabWidget)
    pages = [(t, i) for t in tabs for i in range(t.count())] or [(None, 0)]
    for t, i in pages:
        if t is not None:
            t.setCurrentIndex(i)
            QTest.qWait(5)
        for b in root.findChildren(QAbstractButton):
            name = b.accessibleName() or b.text() or b.toolTip()
            if id(b) in seen or not b.isEnabled() or not name or name in skip:
                continue
            seen.add(id(b))
            before = see.state(root)
            was = b.isChecked()
            b.click()
            QTest.qWait(10)
            if see.state(root) == before and not (b.isCheckable() and was and b.isChecked()):   # already chosen
                dead.append(name)
            if see.w._recorder:
                see.w._recorder.reject()
            if not root.isVisible():        # it closes its window, as it should
                root.show()
    return dead


def test_every_button_in_the_side_panel_does_something(window, monkeypatch):
    w = window
    fill(w)
    w.doc.cut(3.0, "")
    w.doc.select_clip(w.doc.project.shots[0].id)
    w.doc.select([w.doc.project.cues[0].id])
    w.doc.set_grade({"curves": {**w.doc.project.grade.curves, **{c: [[0.0, 0.0], [0.5, 0.7], [1.0, 1.0]] for c in "rgb"}}})
    w.doc.set_style({"size": w.doc.project.style.size * 1.3})       # so that every look is a change
    see = Watch(w, monkeypatch)
    dead = []
    for group in ("Captions", "Picture", "Sound"):
        w.inspector.group.set(group)
        w.inspector._group(group)
        w.doc.select_clip(w.doc.project.shots[0].id if group != "Captions" else "")
        if group == "Captions":
            w.doc.select([w.doc.project.cues[0].id])
        dead += press_all(w.inspector.stack.currentWidget(), see)
        if w._recorder:
            w._recorder.reject()
    assert not see.errors, see.errors
    assert not dead, dead


def test_every_button_on_the_play_bar_does_something(window, monkeypatch):
    w = window
    fill(w)
    see = Watch(w, monkeypatch)
    w.player.seek(1.6)
    dead = press_all(w.play_button.parentWidget(), see)
    assert not see.errors, see.errors
    assert not dead, dead


def test_every_button_in_the_dialogs_does_something(window, monkeypatch):
    from varikal.media import recorder
    from varikal.ui import dialogs, karaoke, phone_link, youtube
    from varikal.ui.record_dialog import RecordDialog
    from varikal.ui.setup_dialog import SetupDialog
    from varikal.ui.tour import HelpDialog
    w = window
    fill(w)
    see = Watch(w, monkeypatch)
    w.doc.learner.words["njan"] = "nyan"
    monkeypatch.setattr(recorder, "microphones", lambda: [])
    monkeypatch.setattr(recorder, "refresh", lambda: w.doc.notice.emit("looked"))
    monkeypatch.setattr(recorder, "headphones", lambda: [(3, "Test headphones")])
    made = {
        "export": lambda: dialogs.ExportDialog(w.doc, w), "youtube": lambda: youtube.YouTubeDialog(w.doc, w.player, w),
        "record": lambda: RecordDialog(w.doc, w.player, w), "help": lambda: HelpDialog(w), "setup": lambda: SetupDialog(w),
        "train": lambda: dialogs.TrainDialog(w.doc, w.lyrics.job_options(), w),
        "karaoke": lambda: karaoke.KaraokeDialog(w.doc, w.player, w._listen_to, lambda: see.w.doc.notice.emit("set up"), w)}
    made["phone"] = lambda: phone_link.PhoneDialog(w)
    slow = {"Make the video", "Save video", "Save", "Train", "Start training", "Download", "Set up", "Install"}
    dead = {}
    for name, make in made.items():
        d = make()
        d.show()
        QTest.qWait(20)
        gone = press_all(d, see, slow | {"Close", "Cancel", "Not now", "Skip"})
        d.close()
        if gone:
            dead[name] = gone
    assert not see.errors, see.errors
    assert not dead, dead


def test_every_other_button_in_the_window_does_something(window, monkeypatch):
    w = window
    fill(w)
    w.lyrics.text.setPlainText("njan ninne")
    w.player.seek(2.3)
    w.doc.mark(1.0, 2.0)
    see = Watch(w, monkeypatch)
    dead = {}
    for name, part in {"lyrics": w.lyrics, "timeline": w.timeline, "title": w.title_bar}.items():
        w.timeline.view.set_scale(150)
        if gone := press_all(part, see, {"Close", "Minimise", "Minimize"}):
            dead[name] = gone
    w.set_theme("light")
    if w.isMaximized():
        w.showNormal()
    assert not see.errors, see.errors
    assert not dead, dead
