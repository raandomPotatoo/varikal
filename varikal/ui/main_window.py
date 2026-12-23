"""The main window: ties the panels, player and background jobs together."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QMainWindow, QMessageBox,
                               QSplitter, QToolButton, QVBoxLayout, QWidget)

from .. import APP_NAME
from ..core import lyricfile
from ..core.lyricfile import LyricFileError, clock
from ..core.model import Cue, Project
from ..core.paths import projects_dir
from ..core.segment import merge_cues, split_cue
from ..jobs.runner import Job
from ..media import audio
from ..media.player import Player
from ..media.probe import AUDIO_TYPES, VIDEO_TYPES, MediaError, MediaInfo, probe
from ..media.video import PreviewReader, ThumbnailMaker
from . import theme
from .dialogs import ExportDialog, TrainDialog
from .document import Document
from .inspector import Inspector
from .lyrics_panel import LyricsPanel
from .preview import Preview
from .tapsync import TapSync
from .timeline import Timeline
from .widgets import Card, RingButton, SoftProgress, SoftSlider, ToolStrip, button, tool

MEDIA_FILTER = "Video or sound (" + " ".join("*" + e for e in VIDEO_TYPES + AUDIO_TYPES) + ")"


class _AudioLoader(QThread):
    done = Signal(str, object, object)
    failed = Signal(str)

    def __init__(self, media: str, parent=None):
        super().__init__(parent)
        self.media = media

    def run(self):
        try:
            data = audio.load(self.media)
            self.done.emit(self.media, data, audio.peaks(data))
        except Exception as e:
            self.failed.emit(str(e))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.doc = Document(self)
        self.player = Player(self)
        self.reader: PreviewReader | None = None
        self.thumbs: ThumbnailMaker | None = None
        self.job: Job | None = None
        self._loaders: list[_AudioLoader] = []
        self.actions_: dict[str, QAction] = {}
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)
        self.setAcceptDrops(True)

        self.preview = Preview(self.doc)
        self.lyrics = LyricsPanel(self.doc)
        self.inspector = Inspector(self.doc)
        self.timeline = Timeline(self.doc)
        self.tapsync = TapSync(self.doc, self.player)
        self._build_actions()
        self._build_layout()
        self._connect()
        self._loaded_media("")
        self._update_actions()
        self.timeline.view.setFocus()
        geometry = QSettings().value("window/geometry")
        if geometry:
            self.restoreGeometry(geometry)
        self._hardware = Job("hardware", self)
        self._hardware.done.connect(self.lyrics.set_hardware)
        self._hardware.failed.connect(lambda _: self.lyrics.set_hardware({}))
        self._hardware.start()

    # --- building -----------------------------------------------------------
    def _action(self, key, text, icon, fn, keys=(), tip="", checkable=False) -> QAction:
        a = QAction(text, self)
        if icon:
            a.setIcon(theme.icon(icon, theme.TEXT))
        keys = [keys] if isinstance(keys, (str, QKeySequence.StandardKey)) else list(keys)
        a.setShortcuts([QKeySequence(k) for k in keys])
        shown = f" ({a.shortcut().toString(QKeySequence.SequenceFormat.NativeText)})" if keys else ""
        a.setToolTip((tip or text.replace("…", "")) + shown)
        a.setCheckable(checkable)
        a.triggered.connect(lambda *_: fn())
        self.addAction(a)
        self.actions_[key] = a
        return a

    def _build_actions(self):
        K = QKeySequence.StandardKey
        A = self._action
        A("new", "New", "new", self.open_media_dialog, K.New, "Start from a video or song")
        A("open", "Open", "open", self.open_project_dialog, K.Open, "Open a saved project")
        A("save", "Save", "save", self.save, K.Save, "Save now. Changes are also saved as you work")
        A("save_as", "Save as…", "", self.save_as, K.SaveAs)
        A("paste", "Lyrics", "paste", lambda: (self.lyrics.setCurrentIndex(0), self.lyrics.text.setFocus()), "Ctrl+L",
          "Paste lyrics")
        A("transcribe", "Listen", "ear", self.transcribe, "Ctrl+T", "Write down the lyrics from the singing")
        A("align", "Time lyrics", "magnet", self.align, "Ctrl+Shift+T", "Time the pasted lyrics to the singing")
        A("tap", "Tap to sync", "tap", self.tapsync.start, "Ctrl+Shift+Space", "Time words by tapping along")
        A("undo", "Undo", "undo", self.doc.undo, K.Undo)
        A("redo", "Redo", "redo", self.doc.redo, [K.Redo, "Ctrl+Shift+Z"])
        A("add", "Add", "add", self.add_cue, "A", "Add a caption at the playhead")
        A("split", "Split", "split", self.split, "S", "Split the caption at the playhead")
        A("merge", "Join", "merge", self.merge, "M", "Join the selected captions")
        A("delete", "Delete", "trash", self.delete, [K.Delete, "Backspace"], "Delete the selected captions")
        A("text", "Text file", "text", self.open_text_file, "Ctrl+E", "Edit the timed lyrics in your text editor")
        A("learn", "Teach", "learn", self.open_training, "", "Train on your songs and review learned spellings")
        A("export", "Save video", "export", self.open_export, "Ctrl+R", "Burn the captions into the video")
        A("import_lyrics", "Import timed lyrics…", "", self.import_lyrics)
        A("export_srt", "SRT subtitles…", "", lambda: self.export_lyrics("srt"))
        A("export_lrc", "LRC lyrics…", "", lambda: self.export_lyrics("lrc"))
        A("play", "Play or pause", "", self.player.toggle, ["Space", "K"])
        A("back", "Back one frame", "", lambda: self.step(-1), "Left")
        A("forward", "Forward one frame", "", lambda: self.step(1), "Right")
        A("back_s", "Back one second", "", lambda: self.player.seek(self.player.position() - 1), "Shift+Left")
        A("forward_s", "Forward one second", "", lambda: self.player.seek(self.player.position() + 1), "Shift+Right")
        A("previous", "Previous caption", "", lambda: self.jump(-1), "Up")
        A("next", "Next caption", "", lambda: self.jump(1), "Down")
        A("start", "Go to start", "", lambda: self.player.seek(0), "Home")
        A("end", "Go to end", "", lambda: self.player.seek(self.player.duration), "End")
        A("zoom_in", "Zoom in", "", lambda: self.timeline.view.set_scale(self.timeline.view.pps * 1.4), ["Ctrl+=", "Ctrl++"])
        A("zoom_out", "Zoom out", "", lambda: self.timeline.view.set_scale(self.timeline.view.pps / 1.4), "Ctrl+-")
        A("fit", "Show the whole song", "", self.timeline.view.fit, "Shift+Z")
        A("select_all", "Select all captions", "", lambda: self.doc.select([c.id for c in self.doc.project.cues]), K.SelectAll)
        A("quit", "Quit", "", self.close, K.Quit)

        menus = {
            "File": ["new", "open", None, "save", "save_as", None, "import_lyrics", "export_srt", "export_lrc", "text", None,
                     "export", None, "quit"],
            "Edit": ["undo", "redo", None, "select_all", "add", "split", "merge", "delete"],
            "Lyrics": ["paste", "align", "transcribe", "tap", None, "learn"],
            "Playback": ["play", "back", "forward", "back_s", "forward_s", "previous", "next", "start", "end"],
            "View": ["zoom_in", "zoom_out", "fit"],
        }
        for name, keys in menus.items():
            menu = self.menuBar().addMenu(name)
            for k in keys:
                menu.addSeparator() if k is None else menu.addAction(self.actions_[k])

        bar = ToolStrip("Tools")
        bar.setMovable(False)
        bar.setIconSize(QSize(20, 20))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        for k in ["new", "open", "save", None, "undo", "redo", None, "paste", "align", "transcribe", "tap", None,
                  "add", "split", "merge", "delete", "text", None, "learn"]:
            if k is None:
                bar.addSeparator()
            else:
                bar.addAction(self.actions_[k])
        spacer = QWidget()
        spacer.setSizePolicy(spacer.sizePolicy().Policy.Expanding, spacer.sizePolicy().Policy.Preferred)
        spacer.setStyleSheet("background: transparent")
        bar.addWidget(spacer)
        self.export_button = button("Save video", self.open_export, primary=True, tip=self.actions_["export"].toolTip())
        bar.addWidget(self.export_button)
        for b in bar.findChildren(QToolButton):
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.addToolBar(bar)

    def _build_layout(self):
        centre = QWidget()
        col = QVBoxLayout(centre)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.preview, 1)
        col.addWidget(Card(self._transport(), (4, 0, 4, 0), 24))

        self.top = QSplitter(Qt.Orientation.Horizontal)
        for w in (Card(self.lyrics), centre, Card(self.inspector)):
            self.top.addWidget(w)
        self.top.setStretchFactor(1, 1)
        self.top.setSizes([350, 700, 390])
        self.top.setChildrenCollapsible(False)

        lower = QWidget()
        col = QVBoxLayout(lower)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self._job_bar())
        col.addWidget(self.tapsync)
        col.addWidget(self.timeline, 1)
        lower = Card(lower)

        whole = QSplitter(Qt.Orientation.Vertical)
        whole.addWidget(self.top)
        whole.addWidget(lower)
        whole.setStretchFactor(0, 1)
        whole.setSizes([606, 262])
        whole.setChildrenCollapsible(False)
        self.setCentralWidget(whole)

        self.toast = QLabel(self)
        self.toast.setWordWrap(True)
        self.toast.setObjectName("toast")
        shade = QGraphicsDropShadowEffect(self.toast, blurRadius=26, color=theme.alpha("#5F7FA6", 130))
        shade.setOffset(3, 5)
        self.toast.setGraphicsEffect(shade)
        self.toast.hide()
        self._toast_timer = QTimer(self, singleShot=True)
        self._toast_timer.timeout.connect(self.toast.hide)

    def _transport(self) -> QWidget:
        w = QWidget()
        w.setObjectName("panel")
        row = QHBoxLayout(w)
        row.setContentsMargins(14, 0, 14, 0)
        self.time_label = QLabel()
        self.time_label.setMinimumWidth(150)
        self.play_button = tool("play", "Play (Space)", self.player.toggle, kind=RingButton)
        self.loop_button = tool("loop", "Repeat the selected captions", self._set_loop, checkable=True, raised=True)
        self.safe_button = tool("phone", "Shade the parts Instagram covers with its own buttons",
                                self._toggle_safe, checkable=True, raised=True)
        self.snap_button = tool("magnet", "Snap while dragging in the timeline", self._toggle_snap, checkable=True, raised=True)
        self.snap_button.setChecked(True)
        self.volume = SoftSlider(hue="blue")
        self.volume.setRange(0, 100)
        self.volume.setValue(100)
        self.volume.setFixedWidth(96)
        self.volume.setToolTip("Listening volume. Does not change the saved video")
        self.volume.setAccessibleName("Listening volume")
        self.volume.valueChanged.connect(lambda v: setattr(self.player, "volume", v / 100))
        speaker = QLabel()
        speaker.setPixmap(theme.pixmap("volume", theme.MUTED, 18))
        row.addWidget(self.time_label)
        row.addStretch(1)
        row.addWidget(tool("prev", "Previous caption (Up)", lambda: self.jump(-1), raised=True))
        row.addWidget(self.play_button)
        row.addWidget(tool("next", "Next caption (Down)", lambda: self.jump(1), raised=True))
        row.addWidget(self.loop_button)
        row.addStretch(1)
        row.addWidget(self.snap_button)
        row.addWidget(self.safe_button)
        row.addWidget(speaker)
        row.addWidget(self.volume)
        return w

    def _job_bar(self) -> QWidget:
        self.job_panel = QFrame()
        self.job_panel.setObjectName("panel")
        row = QHBoxLayout(self.job_panel)
        row.setContentsMargins(14, 7, 10, 7)
        self.job_text = QLabel()
        self.job_bar = SoftProgress()
        self.job_bar.setRange(0, 1000)
        row.addWidget(self.job_text)
        row.addWidget(self.job_bar, 1)
        row.addWidget(button("Stop", lambda: self.job and self.job.stop()))
        self.job_panel.hide()
        return self.job_panel

    def _connect(self):
        d, v = self.doc, self.timeline.view
        self.player.moved.connect(self._moved)
        self.player.playing_changed.connect(self._playing)
        self.player.processing.connect(self.inspector.set_processing)
        d.fx_changed.connect(lambda: self.player.set_fx(d.project.fx))
        d.fx_changed.connect(lambda: self._show_time(self.player.position()))
        d.history_changed.connect(self._update_actions)
        d.selection_changed.connect(self._update_actions)
        d.selection_changed.connect(self._set_loop)
        d.cues_changed.connect(self._update_actions)
        d.cues_changed.connect(self._set_loop)
        d.notice.connect(self.notify)
        d.learned.connect(self.notify)
        d.saved.connect(self._title)
        d.project_changed.connect(self._title)
        v.seek.connect(self.player.seek)
        v.text_requested.connect(self.lyrics.edit_cue)
        self.lyrics.seek.connect(self.player.seek)
        self.lyrics.transcribe.connect(self.transcribe)
        self.lyrics.align.connect(self.align)
        self.lyrics.text.textChanged.connect(self._update_actions)
        self.preview.open_requested.connect(self.open_media_dialog)
        self.preview.file_dropped.connect(self.open_any)
        self.preview.text_requested.connect(self.lyrics.edit_cue)
        self.tapsync.finished.connect(self._update_actions)

    # --- feedback -----------------------------------------------------------
    def notify(self, text: str, seconds: float = 0):
        self.toast.setText(text)
        self.toast.setMaximumWidth(min(560, self.width() - 80))
        self.toast.adjustSize()
        at = self.preview.mapTo(self, self.preview.rect().center())
        self.toast.move(at.x() - self.toast.width() // 2, self.preview.mapTo(self, self.preview.rect().topLeft()).y() + 14)
        self.toast.show()
        self.toast.raise_()
        self._toast_timer.start(int(1000 * (seconds or min(12, 3 + len(text) / 18))))

    def _title(self):
        name = Path(self.doc.project.path).stem if self.doc.project.path else ""
        self.setWindowTitle(f"{name} – {APP_NAME}" if name else APP_NAME)

    def _update_actions(self):
        d, a = self.doc, self.actions_
        media, busy = d.media is not None, self.job is not None or self.tapsync.active
        n = len(d.selection)
        a["undo"].setEnabled(bool(d.undo_label))
        a["redo"].setEnabled(bool(d.redo_label))
        a["undo"].setText("Undo")
        a["undo"].setToolTip(f"Undo {d.undo_label.lower()} (Ctrl+Z)" if d.undo_label else "Undo (Ctrl+Z)")
        for k in ("save", "save_as", "add", "text", "play"):
            a[k].setEnabled(media)
        for k in ("split", "delete"):
            a[k].setEnabled(n > 0 or bool(d.project.cues_at(self.player.position())))
        a["merge"].setEnabled(n > 1)
        for k in ("export_srt", "export_lrc", "tap"):
            a[k].setEnabled(bool(d.project.cues) and not busy)
        a["import_lyrics"].setEnabled(media)
        a["transcribe"].setEnabled(media and d.media.has_audio and not busy)
        a["align"].setEnabled(media and d.media.has_audio and not busy and bool(d.project.lyrics.strip()))
        can = media and d.media.has_video and bool(d.project.cues) and not busy
        a["export"].setEnabled(can)
        self.export_button.setEnabled(can)
        self.lyrics.set_busy(busy)

    # --- opening ------------------------------------------------------------
    def open_media_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose a video or song", self._last_folder(), MEDIA_FILTER)
        if path:
            self.new_project(path)

    def open_project_dialog(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open a project", str(projects_dir()), "Varikal project (*.varikal)")
        if path:
            self.open_project(path)

    @staticmethod
    def _last_folder() -> str:
        return QSettings().value("folder", str(Path.home()), str)

    def open_any(self, path: str):
        if path.lower().endswith(".varikal"):
            self.open_project(path)
        elif path.lower().endswith((".srt", ".lrc", ".txt")):
            self.import_lyrics(path)
        else:
            self.new_project(path)

    def _may_leave(self) -> bool:
        """Finish or stop anything that belongs to the project now open."""
        if self.tapsync.active:
            self.tapsync.stop()
        if self.job is None:
            return True
        if QMessageBox.question(self, "Work in progress", "The lyrics are still being worked on. Stop that?") \
                != QMessageBox.StandardButton.Yes:
            return False
        if self.job:
            self.job.stop()
            self.job.wait()
        return True

    def new_project(self, media: str):
        if not self._may_leave():
            return
        try:
            info = probe(media)
        except MediaError as e:
            self.notify(str(e))
            return
        QSettings().setValue("folder", str(Path(media).parent))
        p = Project(video=media, language=self.doc.project.language)
        p.path = Document.new_path(media)
        self._show_project(p, info)
        self.doc.save()

    def open_project(self, path: str):
        if not self._may_leave():
            return
        self.doc.flush()
        try:
            p = Project.load(path)
        except (OSError, ValueError, KeyError, TypeError):
            self.notify(f"{Path(path).name} could not be read. It may be damaged or not a Varikal project.")
            return
        if not Path(p.video).exists():
            self.notify(f"{Path(p.video).name} has moved. Choose where it is now.")
            found, _ = QFileDialog.getOpenFileName(self, f"Find {Path(p.video).name}", self._last_folder(), MEDIA_FILTER)
            if not found:
                return
            p.video = found
        try:
            info = probe(p.video)
        except MediaError as e:
            self.notify(str(e))
            return
        text = None
        if p.lyrics_edited_outside():
            text = p.lyrics_path.read_text("utf-8", errors="replace")
        self._show_project(p, info)
        if text is not None:
            try:
                self.doc.adopt_cues(lyricfile.parse(text), "Edit in text editor")
                self.notify("Used the changes you made in the text file.")
            except LyricFileError as e:
                self.notify(f"The text file has a mistake, so the project's own copy is shown. {e}")

    def _show_project(self, p: Project, info: MediaInfo):
        self.player.pause()
        self._stop_readers()
        self.doc.replace(p, info)
        self._loaded_media(p.video)

    def _stop_readers(self):
        for r in (self.reader, self.thumbs):
            if r:
                r.blockSignals(True)
                r.stop()
        self.reader = self.thumbs = None

    def _loaded_media(self, path: str):
        info, v = self.doc.media, self.timeline.view
        v.duration = info.duration if info else 0.0
        v.thumbs, v.thumb_count, v.peaks = {}, 0, np.zeros(1, np.float32)
        self.player.load(None, v.duration, self.doc.project.fx)
        if info and info.has_video:
            self.reader = PreviewReader(info, parent=self)
            self.reader.ready.connect(self.preview.set_image)
            self.reader.failed.connect(lambda why: self.notify(f"Part of the video could not be shown. {why}"))
            self.reader.start()
            self.reader.request(0.0)
            v.thumb_count = max(4, min(160, int(info.duration * 1.5)))
            self.thumbs = ThumbnailMaker(info, v.thumb_count, parent=self)
            self.thumbs.ready.connect(self._thumb)
            self.thumbs.start()
        if info and info.has_audio:
            loader = _AudioLoader(path, self)
            loader.done.connect(self._audio_ready)
            loader.failed.connect(self.notify)
            loader.finished.connect(lambda: self._loaders.remove(loader))
            self._loaders.append(loader)
            loader.start()
        v.fit()
        self._show_time(0.0)
        self._update_actions()

    def _thumb(self, i: int, img):
        self.timeline.view.thumbs[i] = img
        self.timeline.view.redraw()

    def _audio_ready(self, media: str, data, peaks):
        if media != self.doc.project.video:
            return
        was, playing = self.player.position(), self.player.playing
        self.player.load(data, self.doc.media.duration, self.doc.project.fx)
        self.player.seek(was)
        if playing:
            self.player.play()
        self.timeline.view.peaks = peaks
        self.timeline.view.redraw()

    # --- playback -----------------------------------------------------------
    def _moved(self, t: float):
        playing = self.player.playing
        if self.reader:
            self.reader.request(t)
        self.preview.set_time(t)
        self.timeline.view.set_time(t, playing)
        self.lyrics.set_time(t, playing)
        self._show_time(t)

    def _show_time(self, t: float):
        rate = self.doc.project.fx.rate
        total = clock(self.player.duration)
        text = f"{clock(t)}  <span style='color:{theme.MUTED}'>of {total}</span>"
        if abs(rate - 1) > 1e-6:
            text += f"<span style='color:{theme.ACCENT}'>  {rate:.0%} speed</span>"
        self.time_label.setText(text)
        self.play_button.set_share(t / self.player.duration if self.player.duration else 0)

    def _playing(self, on: bool):
        self.play_button.setIcon(theme.icon("pause" if on else "play"))
        self.play_button.setToolTip("Pause (Space)" if on else "Play (Space)")
        self.preview.playing = on
        self.preview.update()
        if not on:
            self._update_actions()

    def step(self, n: int):
        self.player.pause()
        fps = self.doc.media.fps if self.doc.media and self.doc.media.has_video else 30
        self.player.seek((round(self.player.position() * fps) + n) / fps)

    def jump(self, way: int):
        cues, t = self.doc.project.cues, self.player.position()
        if way > 0:
            to = next((c for c in cues if c.start > t + 0.01), None)
        else:
            to = next((c for c in reversed(cues) if c.start < t - 0.3), None)
        if to:
            self.doc.select([to.id])
            self.player.seek(to.start + 0.001)

    def _set_loop(self):
        cues = self.doc.selected()
        self.player.loop = (min(c.start for c in cues), max(c.end for c in cues)) \
            if self.loop_button.isChecked() and cues else \
            (0.0, self.player.duration - 0.03) if self.loop_button.isChecked() else None

    def _toggle_safe(self):
        self.preview.show_safe = self.safe_button.isChecked()
        self.preview.update()

    def _toggle_snap(self):
        self.timeline.view.snap = self.snap_button.isChecked()

    # --- editing ------------------------------------------------------------
    def _targets(self) -> list[Cue]:
        return self.doc.selected() or self.doc.project.cues_at(self.player.position())

    def add_cue(self):
        new = self.doc.add_cue(self.player.position(), self.player.duration)
        if new:
            self.player.seek(self.doc.project.cue(new).start + 0.001)
            self.lyrics.edit_cue(new)

    def split(self):
        t = self.player.position()
        cue = next(iter(self.doc.project.cues_at(t)), None) or next(iter(self.doc.selected()), None)
        if cue is None:
            return
        if len(cue.words) < 2:
            self.notify("This caption has one word, so it cannot be split.")
            return
        with self.doc.edit("Split caption", "cues") as p:
            a, b = split_cue(cue, t)
            p.cues[p.cues.index(cue):p.cues.index(cue) + 1] = [a, b]
        self.doc.select([b.id])

    def merge(self):
        cues = self.doc.selected()
        if len(cues) < 2:
            return
        order = [self.doc.project.cues.index(c) for c in cues]
        if max(order) - min(order) != len(order) - 1:
            self.notify("Only captions next to each other can be joined.")
            return
        with self.doc.edit("Join captions", "cues") as p:
            one = merge_cues(cues)
            p.cues = [c for c in p.cues if c not in cues] + [one]
        self.doc.select([one.id])

    def delete(self):
        gone = {c.id for c in self._targets()}
        if gone:
            with self.doc.edit("Delete captions", "cues") as p:
                p.cues = [c for c in p.cues if c.id not in gone]

    # --- files --------------------------------------------------------------
    def save(self):
        self.doc.save()
        if not self.doc.dirty:
            self.notify(f"Saved in {Path(self.doc.project.path).parent}", 3)

    def save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project as", self.doc.project.path, "Varikal project (*.varikal)")
        if path:
            self.doc.save(path if path.endswith(".varikal") else path + ".varikal")

    def open_text_file(self):
        self.doc.save()
        lp = self.doc.project.lyrics_path
        if lp and lp.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(lp)))
            self.notify("Save the file in your editor and the captions update here.")

    def import_lyrics(self, path: str = ""):
        if not self.doc.media:
            self.notify("Open a video first, then add its lyrics.")
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import lyrics", self._last_folder(), "Lyrics (*.srt *.lrc *.txt)")
        if not path:
            return
        try:
            text = Path(path).read_text("utf-8-sig")
            if not lyricfile.is_timed(path, text):
                self.lyrics.text.setPlainText(text)
                self.lyrics.setCurrentIndex(0)
                self.notify("These lyrics have no times yet. Press Time these lyrics to match them to the singing.")
                return
            cues = lyricfile.load_any(path, text)
        except (OSError, UnicodeDecodeError, LyricFileError) as e:
            self.notify(f"{Path(path).name} could not be read. {e}")
            return
        self._use_cues(cues, "Import lyrics", True)

    def export_lyrics(self, kind: str):
        start = str(Path(self.doc.project.path).with_suffix("." + kind))
        path, _ = QFileDialog.getSaveFileName(self, "Save lyrics", start, f"{kind.upper()} (*.{kind})")
        if path:
            dump = lyricfile.dump_srt if kind == "srt" else lyricfile.dump_lrc
            Path(path).write_text(dump(self.doc.project.cues), "utf-8")
            self.notify(f"Saved {Path(path).name}")

    # --- jobs ---------------------------------------------------------------
    def transcribe(self):
        self._start_job("transcribe")

    def align(self):
        self._start_job("align")

    def _start_job(self, kind: str):
        if self.job or not self.doc.media:
            return
        if self.doc.project.cues and QMessageBox.question(
                self, "Replace captions", "This replaces the captions you have now. You can undo it. Continue?") \
                != QMessageBox.StandardButton.Yes:
            return
        self.doc.learner.save()
        self.job = Job(kind, self, **self.lyrics.job_options())
        self.job.progress.connect(self._job_progress)
        self.job.done.connect(self._job_done)
        self.job.failed.connect(self._job_failed)
        self._job_progress(0, "Starting")
        self.job_panel.show()
        self._update_actions()
        self.job.start()

    def _job_progress(self, f: float, text: str):
        self.job_bar.setValue(round(f * 1000))
        self.job_text.setText(text)

    def _end_job(self):
        self.job_panel.hide()
        if self.job:
            self.job.deleteLater()
        self.job = None
        self._update_actions()

    def _job_done(self, result: dict):
        kind = self.job.kind
        self._end_job()
        cues = [Cue.from_dict(c) for c in result["cues"]]
        if not cues:
            self.notify("No singing was recognised. Try a larger model, or paste the lyrics instead.")
            return
        self._use_cues(cues, "Listen" if kind == "transcribe" else "Time lyrics", False)
        notes = result.get("notes", [])
        self.notify(" ".join([f"{len(cues)} captions added. Play it back and correct what is off.", *notes]))

    def _job_failed(self, why: str):
        self._end_job()
        self.notify(why or "Stopped.")

    def _use_cues(self, cues: list[Cue], label: str, edited: bool):
        for c in cues:
            c.edited = edited
        with self.doc.edit(label, "cues") as p:
            p.cues = cues
        self.doc.save()
        self.lyrics.setCurrentIndex(1)
        self.player.seek(cues[0].start + 0.001 if cues else 0)

    def open_training(self):
        self.player.pause()
        TrainDialog(self.doc, self.lyrics.job_options(), self).exec()
        self.lyrics.fill_models()

    def open_export(self):
        if not self.actions_["export"].isEnabled():
            return
        self.player.pause()
        ExportDialog(self.doc, self).exec()

    # --- window -------------------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.open_any(e.mimeData().urls()[0].toLocalFile())

    def closeEvent(self, e):
        if not self._may_leave():
            e.ignore()
            return
        self.doc.flush()
        if self.doc.dirty and QMessageBox.question(
                self, "Not saved", "The latest changes could not be saved. Close anyway?") != QMessageBox.StandardButton.Yes:
            e.ignore()
            return
        QSettings().setValue("window/geometry", self.saveGeometry())
        self.player.close()
        self._stop_readers()
        self._hardware.stop()
        self._hardware.wait()
        for loader in list(self._loaders):
            loader.wait()
        QApplication.processEvents()
        e.accept()
