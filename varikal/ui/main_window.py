"""The main window: ties the panels, player and background jobs together."""

from __future__ import annotations

from dataclasses import asdict, replace
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPoint, QSettings, QSize, Qt, QThread, QTimer, QUrl, Signal
from PySide6.QtGui import QAction, QActionGroup, QDesktopServices, QImage, QKeySequence
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QMainWindow,
                               QMenu, QSplitter, QToolButton, QVBoxLayout, QWidget)

from .. import APP_NAME, __version__
from ..core import lyricfile
from ..core.lyricfile import LyricFileError, clock
from ..core.model import SHAPES, Cue, Grade, Project
from ..core.paths import projects_dir
from ..core.segment import merge_cues, split_cue
from ..jobs.runner import Job
from ..media import audio, effects
from ..media.grade import PRESETS as LOOKS
from ..media.grade import Grader
from ..media.mix import is_ready, key_of, mix, sung_file
from ..media.pieces import info_of
from ..media.player import Player
from ..media.probe import AUDIO_TYPES, IMAGE_TYPES, VIDEO_TYPES, MediaError, MediaInfo, probe
from ..media.video import FrameReader, PreviewReader, ThumbnailMaker, to_qimage
from . import theme
from .chrome import FramelessMixin, SoftDialog, ask
from .dialogs import ExportDialog, TrainDialog
from .document import Document
from .guides import is_example, make_example
from .inspector import TIDY, Inspector
from .karaoke import KaraokeDialog
from .lyrics_panel import LyricsPanel
from .phone_link import PhoneDialog
from .preview import Preview
from .record_dialog import RecordDialog
from .setup_dialog import SetupDialog, speech_ready
from .tapsync import TapSync
from .timeline import Timeline
from .tour import HelpDialog, Tour
from .widgets import Card, RingButton, SoftProgress, SoftSlider, TimeLabel, ToolStrip, button, dress_mark, label, tool
from .youtube import YouTubeDialog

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


class _Mixer(QThread):
    """Mixes away from the window when a sound must first be cleaned, or a clip sped up."""

    done = Signal(object, object, object)

    def __init__(self, sign, pieces, tracks, treat, length, key, parent=None):
        super().__init__(parent)
        self.args = sign, pieces, tracks, treat, length, key

    def run(self):
        sign, pieces, tracks, treat, length, key = self.args
        made = {k: effects.treat(tracks[path], fx) for k, (path, fx) in treat.items()}
        self.done.emit(sign, made, mix(pieces, {**tracks, **made}, length, key))


class _Transport(QWidget):
    """The playback bar. It may be narrower than its controls, which are then hidden one by one."""

    def __init__(self, fit):
        super().__init__()
        self._fit = fit
        self.setMinimumWidth(370)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit(e.size().width())


class MainWindow(FramelessMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setup_frame()
        self.doc = Document(self)
        self.player = Player(self)
        self.reader: PreviewReader | None = None
        self.thumbs: dict[str, ThumbnailMaker] = {}      # one for each file, by path
        self.job: Job | None = None
        self._loaders: list[_AudioLoader] = []
        self._tracks: dict[str, np.ndarray] = {}        # decoded sound of every clip, by path
        self._treated: dict[tuple, np.ndarray] = {}     # the same with settings of its own
        self._mixer: _Mixer | None = None
        self._only = ""                                 # while singing karaoke, the one sound to play
        self._remix_soon = QTimer(self, singleShot=True, interval=250)
        self._remix_soon.timeout.connect(self._remix)
        self._recorder: RecordDialog | None = None
        self._tour: Tour | None = None
        self._short_time, self._shown_time = False, ""
        self._job_offset = 0.0
        self.actions_: dict[str, QAction] = {}
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)
        self.setAcceptDrops(True)

        self.preview = Preview(self.doc)
        self.lyrics = LyricsPanel(self.doc)
        self.inspector = Inspector(self.doc, self.player)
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
        self._check_hardware()

    def _check_hardware(self):
        self._hardware = Job("hardware", self)
        self._hardware.done.connect(self.lyrics.set_hardware)
        self._hardware.failed.connect(lambda _: self.lyrics.set_hardware({}))
        self._hardware.start()

    # --- building -----------------------------------------------------------
    def _action(self, key, text, icon, fn, keys=(), tip="", checkable=False) -> QAction:
        a = QAction(text, self)
        if icon:
            theme.dress(a, icon)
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
        A("cut", "Cut", "cut", self.cut, "C", "Cut the video and its sound at the playhead")
        A("trim_start", "Trim start to playhead", "trim_start", lambda: self._trim("start"), "Q", "Remove what comes before the playhead in this clip")
        A("trim_end", "Trim end to playhead", "trim_end", lambda: self._trim("end"), "W", "Remove what comes after the playhead in this clip")
        A("delete_gap", "Delete and leave a gap", "", lambda: self._delete_clip(False), "Shift+Delete", "Delete the chosen clip and leave its time empty")
        A("duplicate", "Duplicate", "", self._duplicate, "Ctrl+D", "Play the chosen clip twice, captions included")
        A("close_gaps", "Close all gaps", "", self.doc.close_gaps, "", "Remove the black stretches between clips")
        A("add_video", "Add another video or photo…", "film", self.add_video, "Ctrl+Shift+N", "Join another video or a photo on at the end")
        A("insert_video", "Insert a video at the playhead…", "", lambda: self.add_video(True), "", "Put another video in here. The rest moves later")
        A("mark_in", "Mark start", "mark_in", lambda: self._mark("start"), "I", "Mark where a part begins, to cut it out or keep only it")
        A("mark_out", "Mark end", "mark_out", lambda: self._mark("end"), "O", "Mark where the part ends")
        A("cut_out", "Cut out marked part", "cut_out", lambda: self._cut_marked(False), "X", "Remove the marked part and close the gap")
        A("keep_marked", "Keep only marked part", "", lambda: self._cut_marked(True), "Shift+X", "Remove everything outside the marks")
        A("clear_marks", "Clear marks", "", lambda: self.doc.mark(None, None), "Ctrl+Shift+X")
        A("ripple", "Move the rest along", "ripple", self._toggle_ripple, "N",
          "When you resize or move a caption, word or clip, everything after it moves too.\nHold Alt while dragging to switch this for one drag", checkable=True)
        A("link", "Link picture and sound", "link", lambda: self.doc.set_linked(self.actions_["link"].isChecked()), "L",
          "On: a clip and its sound are cut, moved and deleted together.\nOff: move each on its own", checkable=True)
        A("split", "Split", "split", self.split, "S", "Split the chosen caption or clip at the playhead")
        A("merge", "Join", "merge", self.merge, "M", "Join the selected captions")
        A("delete", "Delete", "trash", self.delete, [K.Delete, "Backspace"], "Delete the chosen captions or clip")
        A("text", "Text file", "text", self.open_text_file, "Ctrl+E", "Edit the timed lyrics in your text editor")
        A("setup", "Set up speech tools…", "", self.set_up_speech)
        A("learn", "Teach", "learn", self.open_training, "", "Train on your songs and review learned spellings")
        A("export", "Save video", "export", self.open_export, "Ctrl+R", "Burn the captions into the video")
        A("youtube", "Publish", "youtube", self.open_youtube, "Ctrl+U",
          "Make the right file for YouTube or Instagram, and send it to your phone")
        A("record", "Record", "mic", self.open_recorder, "R", "Record a microphone over the video")
        A("karaoke", "Karaoke", "stage", self.open_karaoke, "Ctrl+K", "Sing to the music in your headphones and record your voice, with your phone as the camera if you like")
        A("separate", "Separate singer and music", "", self.separate, "", "Make two tracks from the song, so you can silence the singer or the music")
        A("from_phone", "Get a video from your phone…", "mobile", self.open_from_phone, "", "Scan a code and send a video from the phone, over your Wi-Fi or a USB cable")
        A("clean", "Clean up the sound", "", self.clean_sound, "", "Less noise, pops, clicks and rumble, and softer s sounds")
        A("speed", "Clip speed and fades", "", lambda: self.inspector.show_page("Sync"), "", "Play the chosen clip slower or faster")
        A("turn", "Turn the picture right", "", lambda: self.inspector.shape._turn(90), "", "A quarter turn, for the chosen clip or all of them")
        A("mirror", "Mirror the picture", "", self.inspector.shape._mirror, "", "Swap left and right, as in a selfie")
        A("phone", "See it on a phone", "", self._next_phone, "Ctrl+P", "Show the video on a phone, upright, then sideways", checkable=True)
        A("add_sound", "Add sound", "music", self.inspector.clips.choose, "", "Add a studio version, music or a voice-over")
        A("sync", "Sync", "sync", lambda: self.inspector.show_page("Sync"), "", "Line up sound and picture by the second")
        A("colour", "Colour", "palette", lambda: self.inspector.show_page("Colour"), "", "Brightness, colour curves and vignette")
        A("effects", "Sound effects", "", lambda: self.inspector.show_page("Effects"))
        A("shape", "Video shape", "", lambda: self.inspector.show_page("Shape"))
        A("still", "Save this moment as a picture…", "camera", self.save_still)
        A("compare", "Show the original picture", "", self._compare, "", checkable=True)
        A("safe", "Shade what Instagram covers", "", lambda: self.safe_button.click(), checkable=True)
        A("tutorial", "Help and examples", "help", self.open_help, "F1", "Step-by-step guides, with an example for each")
        A("example", "Open the example song", "", self.open_example, "", "A short practice song with its lyrics already timed, to try things on")
        A("shortcuts", "Keyboard shortcuts", "", self.open_shortcuts)
        A("about", f"About {APP_NAME}", "", self.open_about)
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
            "File": ["new", "open", "from_phone", None, "save", "save_as", None, "import_lyrics", "export_srt", "export_lrc", "text", None,
                     "export", "youtube", None, "quit"],
            "Edit": ["undo", "redo", None, "select_all", "add", "split", "merge", "delete", None, "ripple"],
            "Clip": ["cut", "trim_start", "trim_end", None, "delete", "delete_gap", "duplicate", "close_gaps", "speed", None,
                     "mark_in", "mark_out", "cut_out", "keep_marked", "clear_marks", None, "add_video", "insert_video", None,
                     "link", "ripple"],
            "Lyrics": ["paste", "align", "transcribe", "tap", None, "learn", "setup"],
            "Sound": ["record", "karaoke", "add_sound", "separate", None, "sync", "effects", "clean"],
            "Picture": ["colour", "shape", "turn", "mirror", None, "phone", "compare", "safe", "still"],
            "Playback": ["play", "back", "forward", "back_s", "forward_s", "previous", "next", "start", "end"],
            "View": ["zoom_in", "zoom_out", "fit"],
            "Help": ["tutorial", "example", "shortcuts", None, "about"],
        }
        for name, keys in menus.items():
            menu = self._menu(self.title_bar.menus.addMenu(name))
            for k in keys:
                menu.addSeparator() if k is None else menu.addAction(self.actions_[k])

            if name == "View":
                menu.addSeparator()
                self._theme_menu(menu)

        bar = self.bar = ToolStrip("Tools")
        bar.setMovable(False)
        bar.setIconSize(QSize(20, 20))
        bar.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        bar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        for k in ["new", "open", "save", None, "undo", "redo", None, "paste", "align", "transcribe", "tap", None,
                  "cut", "add", "split", "merge", "delete", None, "record", "karaoke", "add_sound", "sync", "colour", None, "learn"]:
            if k is None:
                bar.addSeparator()
            else:
                bar.addAction(self.actions_[k])
        spacer = QWidget()
        spacer.setSizePolicy(spacer.sizePolicy().Policy.Expanding, spacer.sizePolicy().Policy.Preferred)
        spacer.setStyleSheet("background: transparent")
        bar.addWidget(spacer)
        self.export_button = button("Save video", self.open_export, primary=True, tip=self.actions_["export"].toolTip())
        self.youtube_button = button("Publish", self.open_youtube, tip=self.actions_["youtube"].toolTip())
        bar.addWidget(self.youtube_button)
        bar.addWidget(self.export_button)
        for b in bar.findChildren(QToolButton):
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.addToolBar(bar)
        self._full_bar = bar.sizeHint().width()

    @staticmethod
    def _menu(menu: QMenu) -> QMenu:
        """Round corners need a window without the system's own square shadow."""
        menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
        menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        menu.setToolTipsVisible(True)
        return menu

    def _theme_menu(self, menu: QMenu):
        group, now = QActionGroup(self), QSettings().value("theme", "light", str)
        self.theme_actions = {}
        for mode, text in (("light", "Light"), ("dark", "Dark"), ("system", "Same as this computer")):
            a = QAction(text, self, checkable=True)
            a.setChecked(mode == now)
            a.triggered.connect(lambda _=False, m=mode: self.set_theme(m))
            group.addAction(a)
            menu.addAction(a)
            self.theme_actions[mode] = a

    def tool_button(self, key: str) -> QWidget:
        return self.bar.widgetForAction(self.actions_[key])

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
        self.top.setSizes([345, 690, 400])
        self.top.setChildrenCollapsible(False)

        for k in ("cut", "trim_start", "trim_end", None, "mark_in", "mark_out", "cut_out", None, "ripple", "link"):
            if k is None:
                self.timeline.tools.addSpacing(8)
                continue
            b = tool(k, "", size=16)
            b.setDefaultAction(self.actions_[k])
            b.setAccessibleName(self.actions_[k].text())
            self.timeline.tools.addWidget(b)
            if k == "ripple":
                self.timeline.ripple_button = b
        self.actions_["ripple"].setChecked(QSettings().value("ripple", False, bool))
        self._toggle_ripple()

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
        shade = QGraphicsDropShadowEffect(self.toast, blurRadius=26, color=theme.alpha("#2B3A55", 110))
        shade.setOffset(3, 5)
        self.toast.setGraphicsEffect(shade)
        self.toast.hide()
        self._toast_timer = QTimer(self, singleShot=True)
        self._toast_timer.timeout.connect(self.toast.hide)

    def _transport(self) -> QWidget:
        w = _Transport(self._fit_transport)
        w.setObjectName("panel")
        row = QHBoxLayout(w)
        row.setContentsMargins(14, 0, 14, 0)
        row.setSpacing(4)
        self.time_label = TimeLabel()
        self.play_button = tool("play", "Play (Space)", self.player.toggle, kind=RingButton)
        self.loop_button = tool("loop", "Repeat the selected captions", self._set_loop, checkable=True, raised=True)
        self.safe_button = tool("phone", "Shade the parts Instagram covers with its own buttons",
                                self._toggle_safe, checkable=True, raised=True)
        self.phone_button = tool("mobile", "See the video on a phone. Press again to turn the phone, and once more to close it",
                                 self._next_phone, checkable=True, raised=True)
        self.snap_button = tool("magnet", "Snap while dragging in the timeline", self._toggle_snap, checkable=True, raised=True)
        self.snap_button.setChecked(True)
        self.volume = SoftSlider(hue="blue")
        self.volume.setRange(0, 100)
        self.volume.setValue(100)
        self.volume.setFixedWidth(96)
        self.volume.setToolTip("Listening volume. Does not change the saved video")
        self.volume.setAccessibleName("Listening volume")
        self.volume.valueChanged.connect(lambda v: setattr(self.player, "volume", v / 100))
        speaker = self.speaker = dress_mark("volume")
        row.addWidget(self.time_label)
        row.addStretch(1)
        row.addWidget(tool("prev", "Previous caption (Up)", lambda: self.jump(-1), raised=True))
        row.addWidget(self.play_button)
        row.addWidget(tool("next", "Next caption (Down)", lambda: self.jump(1), raised=True))
        row.addWidget(self.loop_button)
        row.addStretch(1)
        row.addWidget(self.snap_button)
        row.addWidget(self.phone_button)
        row.addWidget(self.safe_button)
        row.addWidget(speaker)
        row.addWidget(self.volume)
        return w

    def _fit_transport(self, width: int):
        """The least needed controls leave first when the window is narrow."""
        row = self.play_button.parentWidget().layout()
        buttons = [row.itemAt(i).widget() for i in range(row.count())]
        buttons = [b for b in buttons if isinstance(b, QToolButton) and b not in (self.phone_button, self.safe_button)]
        size = lambda *widgets: sum(w.sizeHint().width() + row.spacing() for w in widgets)
        times = [self.time_label.width_of(self._time_parts(0.0, short)) for short in (False, True)]
        room = width - 28 - 3 * row.spacing() - size(*buttons)
        self._short_time = room < times[0]
        room -= times[self._short_time]
        for part, wide in ((self.safe_button,), 0), ((self.phone_button,), 0), ((self.speaker, self.volume), 50):
            need = size(*part) if not wide else size(self.speaker) + wide + row.spacing()
            for w in part:
                w.setVisible(room >= need)
            if room >= need:
                room -= need
                if wide:
                    self.volume.setFixedWidth(min(96, wide + room))
        self._shown_time = ""
        self._show_time(self.player.position())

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
        row.addWidget(button("Stop", lambda: self.job and self.job.stop(), tip="Stop this work. Your captions stay as they are"))
        self.job_panel.hide()
        return self.job_panel

    def _connect(self):
        d, v = self.doc, self.timeline.view
        self.player.moved.connect(self._moved)
        self.player.playing_changed.connect(self._playing)
        self.player.processing.connect(self.inspector.set_processing)
        d.fx_changed.connect(lambda: self.player.set_fx(d.project.fx))
        d.track_fx_changed.connect(self._remix_soon.start)
        d.fx_changed.connect(lambda: self._show_time(self.player.position()))
        d.fx_changed.connect(self.inspector.scope_.sound_changed)
        d.grade_changed.connect(self._regrade)
        d.clips_changed.connect(self._clips_changed)
        d.video_changed.connect(self._video_changed)
        self.preview.menu_requested.connect(self._picture_menu)
        self.preview.pictured.connect(self.inspector.colour.picture)
        self.inspector.page_changed.connect(lambda _: self.inspector.colour.picture(self.preview.image))
        self.inspector.clips.record.connect(self.open_recorder)
        self.inspector.clips.karaoke.connect(self.open_karaoke)
        self.inspector.shape.phone_chosen.connect(self.set_phone)
        self.player.moved.connect(lambda _: self.inspector.scope_.tick())
        v.menu_requested.connect(self._timeline_menu)
        v.clip_opened.connect(lambda _: self.inspector.show_page("Sync"))
        d.history_changed.connect(self._update_actions)
        d.selection_changed.connect(self._update_actions)
        d.clip_selected.connect(self._update_actions)
        d.marks_changed.connect(self._update_actions)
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

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "bar"):        # names under the icons only while there is room for all of them
            style = Qt.ToolButtonStyle
            self.bar.setToolButtonStyle(style.ToolButtonTextUnderIcon if self.width() >= self._full_bar else style.ToolButtonIconOnly)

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
        self.title_bar.name.setText(name or APP_NAME)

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
        clip = d.project.piece(d.clip) is not None
        for k in ("cut", "trim_start", "trim_end", "mark_in", "mark_out", "ripple", "link"):
            a[k].setEnabled(media)
        for k in ("turn", "mirror", "phone"):
            a[k].setEnabled(media and d.media.has_video)
        a["clean"].setEnabled(d.has_sound)
        for k in ("delete_gap", "duplicate", "speed"):
            a[k].setEnabled(clip)
        for k in ("cut_out", "keep_marked"):
            a[k].setEnabled(d.marked is not None)
        a["clear_marks"].setEnabled(d.marks != (None, None))
        a["link"].setChecked(d.project.linked)
        for k in ("split", "delete"):
            a[k].setEnabled(clip or n > 0 or bool(d.project.cues_at(self.player.position())))
        a["merge"].setEnabled(n > 1)
        for k in ("export_srt", "export_lrc", "tap"):
            a[k].setEnabled(bool(d.project.cues) and not busy)
        a["import_lyrics"].setEnabled(media)
        a["transcribe"].setEnabled(d.has_sound and not busy)
        a["align"].setEnabled(d.has_sound and not busy and bool(d.project.lyrics.strip()))
        picture = media and d.media.has_video
        a["separate"].setEnabled(d.has_sound and not busy)
        for k in ("export", "youtube"):
            a[k].setEnabled(picture and not busy)
        for k in ("still", "compare", "safe", "add_video", "insert_video", "close_gaps"):
            a[k].setEnabled(picture)
        a["add_sound"].setEnabled(media)
        self.export_button.setEnabled(picture and not busy)
        self.youtube_button.setEnabled(picture and not busy)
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
        if not ask(self, "Work in progress", "The lyrics are still being worked on. Stop that?", "Stop it", "Keep going"):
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
        for r in (self.reader, *self.thumbs.values()):
            if r:
                r.blockSignals(True)
                r.stop()
        self.reader, self.thumbs = None, {}

    def _loaded_media(self, path: str):
        info, v = self.doc.media, self.timeline.view
        v.duration = self.doc.length
        v.thumbs, v.thumb_count, v.waves, self._tracks, self._treated = {}, {}, {}, {}, {}
        self.player.load(None, v.duration, self.doc.project.fx)
        if info and info.has_video:
            self._start_reader()
        self._load_sounds()
        v.fit()
        self._show_time(0.0)
        self._update_actions()

    def _start_reader(self):
        self.reader = PreviewReader(parent=self)
        self.reader.ready.connect(self.preview.set_image)
        self.reader.failed.connect(lambda why: self.notify(f"Part of the video could not be shown. {why}"))
        self.reader.start()
        self._regrade()
        self._load_thumbs()

    def _video_changed(self):
        """What a phone filmed became the project's own video, or that was undone."""
        self.preview.image = QImage()
        if self.doc.media and self.doc.media.has_video and self.reader is None:
            self._start_reader()
        self.timeline.view.duration = self.doc.length
        self.timeline.view.redraw()

    def _load_thumbs(self):
        """Small pictures for every video file in the timeline that has none yet."""
        p, v = self.doc.project, self.timeline.view
        for path in {p.file_of(s) for s in p.shots} - set(self.thumbs):
            try:
                info = info_of(path)
            except MediaError:
                continue
            v.thumb_count[path] = 1 if info.still else max(4, min(160, int(info.duration * 1.5)))
            maker = self.thumbs[path] = ThumbnailMaker(info, v.thumb_count[path], parent=self)
            maker.ready.connect(self._thumb)
            maker.start()

    def _thumb(self, path: str, i: int, img):
        self.timeline.view.thumbs.setdefault(path, {})[i] = img
        self.timeline.view.redraw()

    # --- sound clips --------------------------------------------------------
    def _load_sounds(self):
        """Decode any clip that is not in memory yet, each in the background."""
        p, info = self.doc.project, self.doc.media
        waiting = {loader.media for loader in self._loaders}
        for path in {p.file_of(s) for s in p.sounds if s.path or (info and info.has_audio)}:
            if path in self._tracks or path in waiting:
                continue
            loader = _AudioLoader(path, self)
            loader.done.connect(self._audio_ready)
            loader.failed.connect(self.notify)
            loader.finished.connect(lambda one=loader: self._loaded(one))
            self._loaders.append(loader)
            loader.start()
        self._show_waiting()

    def _loaded(self, loader):
        self._loaders.remove(loader)
        self._show_waiting()

    def _show_waiting(self):
        self.player.waiting = bool(self._loaders) or self._mixer is not None

    def _audio_ready(self, media: str, data, peaks):
        if media not in {self.doc.project.file_of(s) for s in self.doc.project.sounds}:
            return              # it belonged to a project that has been closed
        self._tracks[media] = data
        self.timeline.view.waves[media] = peaks
        self._remix()
        self.timeline.view.redraw()

    def _remix(self):
        """Put together what is heard. Quick work is done at once, slow work in the background."""
        self._remix_soon.stop()
        if self._mixer is not None:             # its end brings us back here
            return
        p, length = self.doc.project, self.doc.length
        pieces = [replace(s, muted=False) for s in p.sounds if s.track == self._only] if self._only else p.heard()
        pieces = [replace(s) for s in pieces if p.file_of(s) in self._tracks]
        names = {s.id: name for s, name in zip(pieces, map(key_of(p), pieces))}
        key = lambda s: names[s.id]
        self._treated = {k: v for k, v in self._treated.items() if k in names.values()}
        sounds = {**self._tracks, **self._treated}
        if all(key(s) in sounds and is_ready(s, key(s), sounds[key(s)]) for s in pieces):
            self._heard(mix(pieces, sounds, length, key), length)
            return
        treat = {key(s): (p.file_of(s), replace(p.track_fx[s.track])) for s in pieces if key(s) not in sounds}
        self._mixer = _Mixer((length, self._only, pieces, names), pieces, sounds, treat, length, key, self)
        self._mixer.done.connect(self._mixed)
        self._mixer.finished.connect(self._mixer_over)
        self._stale = False
        self._show_waiting()
        self.inspector.set_processing(True)
        self._mixer.start()

    def _heard(self, sound, length: float):
        self.player.swap_source(sound, length)
        self.inspector.scope_.sound_changed()

    def _mixed(self, sign, made: dict, sound):
        """Keep what was worked out, and play it unless something has changed meanwhile."""
        p = self.doc.project
        if all(path in self._tracks for path, *_ in made):
            self._treated.update(made)
        now = [replace(s, muted=False) for s in p.sounds if s.track == self._only] if self._only else p.heard()
        now = [replace(s) for s in now if p.file_of(s) in self._tracks]
        self._stale = sign != (self.doc.length, self._only, now, {s.id: key_of(p)(s) for s in now})
        if not self._stale:
            self._heard(sound, sign[0])

    def _mixer_over(self):
        mixer, self._mixer = self._mixer, None
        mixer.deleteLater()
        self._show_waiting()
        self.inspector.set_processing(False)
        if self._stale:
            self._remix()

    def _clips_changed(self):
        """A clip moved. While it is being dragged only the picture follows; the sound is mixed on release."""
        if not self.doc.dragging:
            self._load_sounds()
            self._load_thumbs()
            self._remix()
            self._update_actions()
            self.lyrics.set_busy(self.job is not None)
        self._moved(min(self.player.position(), self.doc.length))

    def open_recorder(self):
        if self._recorder is not None:
            self._recorder.raise_()
            return
        self.player.pause()
        self._recorder = RecordDialog(self.doc, self.player, self)
        self._recorder.taken.connect(self._recorded)
        self._recorder.finished.connect(self._recorder_closed)
        self._recorder.setModal(True)
        self._recorder.show()

    def open_karaoke(self):
        if self._recorder is not None:
            self._recorder.raise_()
            return
        self.player.pause()
        if self.doc.media is None:              # a song alone is enough to start with
            path, _ = QFileDialog.getOpenFileName(self, "Choose a song or video to sing to", self._last_folder(), MEDIA_FILTER)
            if path:
                self.new_project(path)
            if self.doc.media is None:
                return
        self._recorder = KaraokeDialog(self.doc, self.player, self._listen_to, self.set_up_speech, self)
        self._recorder.taken.connect(self._recorded)
        self._recorder.finished.connect(self._recorder_closed)
        self._recorder.setModal(True)
        self._recorder.show()

    def _listen_to(self, track: str):
        """Play one sound alone, or everything again when ``track`` is empty."""
        self._only = track
        self._remix()

    def clean_sound(self):
        self.inspector.show_page("Effects")
        self.doc.set_fx(TIDY, "Clean up sound")

    def separate(self):
        """Two tracks from the song: the music and the singer."""
        if self.job or not self.doc.has_sound or not speech_ready() and not self.set_up_speech():
            return
        p = self.doc.project
        one = p.sung()
        source = Path(p.file_of(one))
        folder = Path(p.path).parent if p.path else projects_dir()
        self._split_track = one.track
        self.job = Job("karaoke", self, video=str(source), out=str(folder / f"{source.stem} music.wav"),
                       voice_out=str(folder / f"{source.stem} singer.wav"), gpu=True)
        self.job.progress.connect(self._job_progress)
        self.job.done.connect(self._separated)
        self.job.failed.connect(self._job_failed)
        self._job_progress(0, "Separating singer and music")
        self.job_panel.show()
        self._update_actions()
        self.job.start()

    def _separated(self, result: dict):
        self._end_job()
        if self._split_track not in self.doc.project.tracks():
            self.notify("The sound was removed meanwhile, so the two tracks were not added.")
            return
        self.doc.add_split(self._split_track, result["path"], result["voice"])
        self.inspector.show_page("Sync")
        self.notify("The singer and the music are now separate sounds. Mute either one on the right.")

    def open_from_phone(self):
        self.player.pause()
        folder = str(Path(self.doc.project.path).parent) if self.doc.project.path else ""
        d = PhoneDialog(self, folder=folder)
        got = []
        d.arrived.connect(got.append)
        d.exec()
        if got:
            if self.doc.media and self.doc.media.has_video:
                self.doc.add_video(got[0])
                self.notify("The video from your phone was added at the end.")
            else:
                self.new_project(got[0])

    def _recorder_closed(self):
        self._recorder.deleteLater()
        self._recorder = None

    def _recorded(self, path: str, offset: float):
        if self.doc.media is None:
            self.new_project(path)
        else:
            n = sum(s.name.startswith("Voice") for s in self.doc.project.sounds) + 1
            self.doc.add_sound(path, f"Voice {n}" if n > 1 else "Voice", offset, "Record")
            self.inspector.show_page("Sync")

    # --- picture ------------------------------------------------------------
    def _regrade(self):
        if self.reader:
            grade = Grade() if self.preview.compare else self.doc.project.grade
            self.reader.set_grade(grade, *(self._source(self.player.position()) or ()))

    def _source(self, t: float) -> tuple[str, float] | None:
        """The file seen at ``t`` on the timeline, and how far into it."""
        shot = self.doc.shot_shown(t)
        if shot is None:
            return None
        path = self.doc.project.file_of(shot)
        return (path, max(0.0, shot.source(t))) if Path(path).exists() else None

    def _compare(self):
        self.preview.compare = self.actions_["compare"].isChecked()
        self._regrade()
        self.preview.update()

    def _picture_menu(self, at: QPoint):
        if not self.doc.media or not self.doc.media.has_video:
            return
        a, menu = self.actions_, self._menu(QMenu(self))
        menu.addAction(theme.icon("palette"), "Adjust colour, curves and vignette…", lambda: self.inspector.show_page("Colour"))
        looks = self._menu(menu.addMenu("Colour looks"))
        for name in LOOKS:
            looks.addAction(name, lambda n=name: self._use_look(n))
        shapes, now = self._menu(menu.addMenu("Video shape")), self.doc.project.frame.shape
        for key in SHAPES:
            one = shapes.addAction("Same as filmed" if key == "original" else key, lambda k=key: self.doc.set_frame(shape=k))
            one.setCheckable(True)
            one.setChecked(key == now)
        for k in ("turn", "mirror", "phone", "compare"):
            menu.addAction(a[k])
        if not self.doc.project.grade.is_neutral():
            menu.addAction("Back to the original picture", self.inspector.colour._reset)
        menu.addSeparator()
        menu.addAction(a["still"])
        menu.addAction(a["sync"])
        menu.addSeparator()
        for k in ("cut", "add_video", "insert_video", None, "add", "split", "delete"):
            if k is None:
                menu.addSeparator()
            elif a[k].isEnabled():
                menu.addAction(a[k])
        menu.popup(at)

    def _use_look(self, name: str):
        self.doc.set_grade(asdict(Grade.from_dict(LOOKS[name])), f"Apply {name}")
        self.inspector.show_page("Colour")

    def _timeline_menu(self, kind: str, item: str, at: QPoint):
        a, menu, doc = self.actions_, self._menu(QMenu(self)), self.doc
        if kind == "caption":
            menu.addAction("Correct the words", lambda: self.lyrics.edit_cue(item))
            menu.addAction("Exact times…", lambda: self.inspector.show_page("Timing"))
            for k in ("split", "merge", "delete"):
                menu.addAction(a[k])
            menu.addSeparator()
            menu.addAction(a["ripple"])
        elif kind == "gap":
            start, end = map(float, item.split())
            menu.addAction("Close this gap", lambda: doc.close_gap(start, end))
            menu.addAction(a["close_gaps"])
            menu.addAction(a["insert_video"])
        else:
            x = doc.project.piece(item)
            for k in ("cut", "trim_start", "trim_end", None, "delete", "delete_gap", "duplicate", None):
                menu.addSeparator() if k is None else menu.addAction(a[k])
            for key, text in (("fade_in", "Fade in"), ("fade_out", "Fade out")):
                one = menu.addAction(text, lambda k=key, t=text, on=not getattr(x, key): doc.set_piece(item, t, **{k: 1.0 if on else 0.0}))
                one.setCheckable(True)
                one.setChecked(bool(getattr(x, key)))
                one.setToolTip("One second. Set another length on the Sync page")
            speeds = self._menu(menu.addMenu("Speed"))
            for v in (0.5, 0.75, 1.0, 1.25, 1.5, 2.0):
                one = speeds.addAction("Normal" if v == 1 else f"{v:.0%}", lambda v=v: doc.set_speed(item, v))
                one.setCheckable(True)
                one.setChecked(abs(x.speed - v) < 1e-6)
            for k in ("link", "ripple", None):
                menu.addSeparator() if k is None else menu.addAction(a[k])
            menu.addAction("Exact start time…", lambda: self.inspector.show_page("Sync"))
            menu.addAction("Start at the playhead", lambda: doc.move_clip(item, self.player.position()))
            menu.addAction("Back to the beginning", lambda: doc.move_clip(item, 0.0))
            menu.addSeparator()
            if kind == "video":
                menu.addAction(a["colour"])
                menu.addAction(a["shape"])
            else:
                menu.addAction("Turn the sound on" if x.muted else "Silence this clip",
                               lambda: doc.set_piece(item, "Mute sound", muted=not x.muted))
                menu.addAction("Effects on this sound", lambda: (doc.aim_fx(x.track), self.inspector.show_page("Effects")))
                if x.extra:
                    menu.addAction("Remove this whole sound", lambda: doc.remove_sound(x.track))
        menu.popup(at)

    def save_still(self):
        """The finished picture at the playhead, full size, captions included. Handy as a thumbnail."""
        p, t = self.doc.project, self.player.position()
        self.player.pause()
        source = self._source(t)
        if source is None:
            self.notify("There is no picture at this moment.")
            return
        start = str(Path(p.path).parent / f"{Path(p.video).stem} {clock(t)[:-4].replace(':', '.')}.png")
        path, _ = QFileDialog.getSaveFileName(self, "Save picture", start, "Picture (*.png *.jpg)")
        if not path:
            return
        try:
            info = info_of(source[0])
            reader = FrameReader(info, 1 << 16)
            picture = to_qimage(reader.frame_at(source[1]), info, 1 << 16, Grader(), p.grade)
            reader.close()
        except Exception as e:
            self.notify(f"That moment could not be read. {e}")
            return
        saved = self.preview.finished(picture, t).save(path)
        self.notify(f"Saved {Path(path).name}" if saved else "The picture could not be saved there. Choose another folder.")

    # --- playback -----------------------------------------------------------
    def _moved(self, t: float):
        playing = self.player.playing
        if self.reader and (source := self._source(t)):
            self.reader.request(*source)
        self.preview.set_time(t)
        self.timeline.view.set_time(t, playing)
        self.lyrics.set_time(t, playing)
        self._show_time(t)

    def _time_parts(self, t: float, short: bool) -> tuple[str, str, str]:
        rate, long = self.doc.project.fx.rate, self.player.duration
        return (clock(t, hours=long >= 3600), "" if short else f"  of {clock(long)}",
                "" if short or abs(rate - 1) < 1e-6 else f"  {rate:.0%} speed")

    def _show_time(self, t: float):
        total = "".join(self._time_parts(0.0, False))
        if self._shown_time and total != self._shown_time:      # another length or speed: see what still fits
            self._shown_time = total
            self._fit_transport(self.play_button.parentWidget().width())
            return
        self._shown_time = total
        self.time_label.show_time(self._time_parts(t, self._short_time))
        self.play_button.set_share(t / self.player.duration if self.player.duration else 0)

    def _playing(self, on: bool):
        theme.dress(self.play_button, "pause" if on else "play")
        self.play_button.setToolTip("Pause (Space)" if on else "Play (Space)")
        self.preview.playing = on
        self.preview.update()
        if not on:
            self._update_actions()
            self.inspector.scope_.tick()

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
        self.actions_["safe"].setChecked(self.preview.show_safe)
        self.preview.update()

    def set_phone(self, kind: str):
        """Show the video on a phone: "", "upright" or "sideways"."""
        self.preview.set_phone(kind)
        self.phone_button.setChecked(bool(kind))
        self.actions_["phone"].setChecked(bool(kind))
        self.inspector.shape.phone.set(kind or "off")

    def _next_phone(self):
        self.set_phone({"": "upright", "upright": "sideways"}.get(self.preview.phone, ""))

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

    def cut(self):
        """Cut the video at the playhead, or only an extra sound when that is what is chosen."""
        one = self.doc.project.piece(self.doc.clip)
        self.doc.cut(self.player.position(), one.id if one and one.track not in ("video", "original") else "")

    def _here(self) -> str:
        """The chosen piece, or the picture under the playhead."""
        p, t = self.doc.project, self.player.position()
        one = p.piece(self.doc.clip)
        if one and one.offset <= t <= one.stop:
            return one.id
        under = p.shot_at(t) or next((s for s in p.sounds if s.offset <= t < s.stop), None)
        return under.id if under else ""

    def _trim(self, side: str):
        t = self.player.position()
        one = self.doc.project.piece(self._here())
        if one is None:
            self.notify("There is no clip here to trim.")
            return
        at = one.offset
        self.doc.trim_clip(one.id, t, side)
        if side == "start" and one.track == "video":
            self.player.seek(at)            # what was under the playhead has moved there

    def _delete_clip(self, close: bool = True):
        self.doc.delete_clip(self.doc.clip, close)

    def _duplicate(self):
        self.doc.duplicate_clip(self.doc.clip)

    def _mark(self, side: str):
        a, b = self.doc.marks
        t = self.player.position()
        self.doc.mark(t if side == "start" else a, t if side == "end" else b)

    def _cut_marked(self, keep: bool):
        if self.doc.marked:
            at = 0.0 if keep else self.doc.marked[0]
            self.doc.cut_marked(keep)
            self.player.seek(min(at, max(0.0, self.doc.length - 0.03)))

    def _toggle_ripple(self):
        self.doc.ripple = self.actions_["ripple"].isChecked()
        QSettings().setValue("ripple", self.doc.ripple)

    def add_video(self, here: bool = False):
        kinds = " ".join("*" + e for e in VIDEO_TYPES + IMAGE_TYPES)
        paths, _ = QFileDialog.getOpenFileNames(self, "Add a video or photo", self._last_folder(), f"Video or photo ({kinds})")
        for path in reversed(paths) if here else paths:
            self.doc.add_video(path, self.player.position() if here else None)

    def split(self):
        if self.doc.clip:
            self.cut()
            return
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
        if self.doc.clip:
            self._delete_clip()
            return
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
        if self.doc.project.cues and not ask(
                self, "Replace captions", "This replaces the captions you have now. You can undo it.", "Replace"):
            return
        if not speech_ready() and not self.set_up_speech():
            return
        options = self.lyrics.job_options()
        try:
            options["video"], self._job_offset = sung_file(self.doc.project)
        except (OSError, RuntimeError, MediaError) as e:
            self.notify(f"The sound could not be prepared. {e}")
            return
        self._job_sound = self.doc.project.sung().id
        self.doc.learner.save()
        self.job = Job(kind, self, **options)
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
        cues = self._on_timeline([Cue.from_dict(c) for c in result["cues"]])
        if not cues:
            self.notify("No singing was recognised. Try a larger model, or paste the lyrics instead.")
            return
        self._use_cues(cues, "Listen" if kind == "transcribe" else "Time lyrics", False)
        notes = result.get("notes", [])
        self.notify(" ".join([f"{len(cues)} captions added. Play it back and correct what is off.", *notes]))

    def _on_timeline(self, cues: list[Cue]) -> list[Cue]:
        """Times come back on the sound file's clock; move them to where that sound sits."""
        p = self.doc.project
        sound, by, first, last = p.sound(self._job_sound), self._job_offset, 0.0, self.doc.length
        if sound and len(p.tracks()[sound.track]) == 1:         # it may have been moved while the work went on
            by, last = by if sound.speed != 1 else sound.offset - sound.begin, min(last, sound.stop)
            first = max(first, sound.offset) if sound.begin else first
        out = []
        for c in cues:
            c.shift(by)
            if c.end > first + 0.2 and c.start < last:
                if c.start < first:
                    c.trim(start=first)
                out.append(c)
        return out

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

    def set_up_speech(self) -> bool:
        if speech_ready():
            self.notify("The speech tools are ready.")
            return True
        done = SetupDialog(self).exec() == SetupDialog.DialogCode.Accepted
        if done:
            self._check_hardware()
        return done

    def open_training(self):
        self.player.pause()
        if not speech_ready() and not self.set_up_speech():
            return
        TrainDialog(self.doc, self.lyrics.job_options(), self).exec()
        self.lyrics.fill_models()

    def open_export(self):
        if not self.actions_["export"].isEnabled():
            return
        self.player.pause()
        ExportDialog(self.doc, self).exec()

    def open_youtube(self):
        if not self.actions_["youtube"].isEnabled():
            return
        self.player.pause()
        YouTubeDialog(self.doc, self.player, self).exec()

    # --- look and help ------------------------------------------------------
    def set_theme(self, mode: str):
        QSettings().setValue("theme", mode)
        self.theme_actions[mode].setChecked(True)
        theme.apply(QApplication.instance())

    def toggle_dark(self):
        self.set_theme("light" if theme.dark else "dark")

    def rethemed(self):
        self._show_time(self.player.position())

    def open_help(self, first: bool = False):
        self.player.pause()
        if self._tour is not None:
            self._tour.stop()
        d = HelpDialog(self, first)
        d.exec()
        if d.steps:
            back = self.doc.project.path if not is_example(self.doc.project) else ""
            if d.example and not self.open_example(d.example, not d.guides[d.chosen].empty):
                return
            self._tour = Tour(self, d.steps, bool(d.example))
            self._tour.ended.connect(lambda: self._tour_over(back if d.example else ""))

    def _tour_over(self, back: str):
        self._tour = None
        if back and Path(back).exists() and is_example(self.doc.project):
            QTimer.singleShot(0, lambda: self._offer_back(back))

    def _offer_back(self, back: str):
        if ask(self, "End of the example", f"Go back to {Path(back).stem}, or keep trying things on the example?", "Go back", "Stay here"):
            self.open_project(back)

    def open_example(self, lang: str = "", captions: bool = True) -> bool:
        """The practice song, as new each time."""
        if not self._may_leave():
            return False
        self.doc.flush()
        try:
            p, info = make_example(lang or self.doc.project.language, captions)
        except (OSError, MediaError) as e:
            self.notify(f"The example could not be opened. {e}")
            return False
        self.set_phone("")
        self._show_project(p, info)
        self.doc.save()
        self.lyrics.setCurrentIndex(1 if captions else 0)
        return True

    def welcome(self):
        """Shown once, the first time the app is opened."""
        if not QSettings().value("welcomed", False, bool):
            QSettings().setValue("welcomed", True)
            self.open_help(True)

    def open_shortcuts(self):
        d = SoftDialog("Keyboard shortcuts", self)
        rows = [(a.toolTip().split(" (")[0], a.shortcut().toString(QKeySequence.SequenceFormat.NativeText))
                for a in self.actions_.values() if not a.shortcut().isEmpty()]
        grid = QHBoxLayout()
        half = (len(rows) + 1) // 2
        for part in (rows[:half], rows[half:]):
            t = "".join(f"<tr><td style='padding:3px 22px 3px 0'>{n}</td><td style='padding:3px 26px 3px 0; color:{theme.ACCENT}'>{k}</td></tr>"
                        for n, k in part)
            grid.addWidget(label(f"<table>{t}</table>"), 0, Qt.AlignmentFlag.AlignTop)
        d.body.addLayout(grid)
        d.exec()

    def open_about(self):
        d = SoftDialog(f"About {APP_NAME}", self)
        d.setFixedWidth(460)
        d.body.addWidget(label(f"Version {__version__}\n\nSung-lyric captions in English letters for Malayalam, Tamil and Hindi. "
                               "Your videos, recordings and lyrics never leave this computer.\n\n"
                               "Word timing uses a speech model that is licensed for non-commercial use only.", "", True))
        d.exec()

    # --- window -------------------------------------------------------------
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():
            e.acceptProposedAction()

    def dropEvent(self, e):
        path = e.mimeData().urls()[0].toLocalFile()
        onto = self.timeline.rect().contains(self.timeline.mapFrom(self, e.position().toPoint()))
        if onto and self.doc.media and path.lower().endswith(VIDEO_TYPES + IMAGE_TYPES) and self.doc.media.has_video:
            self.doc.add_video(path)            # dropped on the timeline: join it on
        elif onto and self.doc.media and path.lower().endswith(tuple(AUDIO_TYPES)):
            self.inspector.clips.add_file(path)
        else:
            self.open_any(path)

    def closeEvent(self, e):
        if not self._may_leave():
            e.ignore()
            return
        self.doc.flush()
        if self.doc.dirty and not ask(self, "Not saved", "The latest changes could not be saved. Close anyway?", "Close anyway"):
            e.ignore()
            return
        QSettings().setValue("window/geometry", self.saveGeometry())
        if self._recorder is not None:
            self._recorder.close()
        self._remix_soon.stop()
        if self._mixer is not None:
            self._mixer.blockSignals(True)
            self._mixer.wait()
        self.player.close()
        self.inspector.scope_.close_down()
        self.inspector.clips.close_down()
        self._stop_readers()
        self._hardware.stop()
        self._hardware.wait()
        for loader in list(self._loaders):
            loader.wait()
        QApplication.processEvents()
        e.accept()
