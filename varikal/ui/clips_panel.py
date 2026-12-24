"""Line up sound and picture by the second, and manage extra sounds."""

from __future__ import annotations

from html import escape
from pathlib import Path

from PySide6.QtCore import QRectF, QSignalBlocker, Qt, QThread, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QVBoxLayout, QWidget

from ..core import edit
from ..core.model import Sound
from ..media.probe import IMAGE_TYPES
from . import soft
from .document import CLIPS, Document
from .widgets import Form, NoScrollSpin, SliderRow, button, dress_mark, label, tool


class Matcher(QThread):
    """Finds where an added sound fits against the video's own sound."""

    done = Signal(str, float, float)
    failed = Signal(str)

    def __init__(self, video: str, sound: Sound, base: float, parent=None):
        super().__init__(parent)
        self.video, self.sound, self.base = video, sound, base

    def run(self):
        from ..media import audio
        from ..media.mix import find_offset
        try:
            by, sure = find_offset(*(audio.load(f, audio.SPEECH_RATE, 1) for f in (self.video, self.sound.path)))
            self.done.emit(self.sound.track, self.base + by + self.sound.begin, sure)
        except Exception as e:
            self.failed.emit(str(e))


class ClipCard(QWidget):
    """The picture or one sound, with all its pieces: name, start time and, for sounds, volume and mute."""

    match = Signal(str)

    def __init__(self, doc: Document, clip: str, sound: Sound | None):
        super().__init__()
        self.doc, self.clip, self.sound = doc, clip, sound
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 12, 14)
        col.setSpacing(7)
        top = QHBoxLayout()
        extra = sound is not None and sound.extra
        top.addWidget(dress_mark("film" if sound is None else "music" if extra else "volume"))
        self.name = label("Picture" if sound is None else sound.name if extra else "Original sound")
        self.name.setToolTip(sound.path if extra else "From the video you opened")
        top.addWidget(self.name, 1)
        if sound is not None:
            self.mute = tool("mute", "Silence this sound, here and in the saved video",
                             lambda: doc.set_sound(clip, "Mute sound", muted=self.mute.isChecked()), checkable=True, size=16)
            top.addWidget(self.mute)
            if extra:
                top.addWidget(tool("trash", "Remove this sound from the project. The file is kept",
                                   lambda: doc.remove_sound(clip), size=16))
        col.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(4)
        at = label("Starts at", "muted")
        self.at = NoScrollSpin()
        self.at.setRange(-36000, 36000)
        self.at.setDecimals(3)
        self.at.setSingleStep(0.01)
        self.at.setSuffix(" s")
        self.at.setKeyboardTracking(False)
        self.at.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.at.setAccessibleName(f"{self.name.text()} starts at")
        self.at.setToolTip("Seconds from the start of the timeline. Type a time, or use the arrow keys for 0.01 s steps.\n"
                           "Below zero leaves out the beginning. You can also drag the clip in the timeline.")
        self.at.valueChanged.connect(lambda v: doc.move_track(clip, v))
        row.addWidget(at)
        row.addWidget(self.at, 1)
        col.addLayout(row)
        row = QHBoxLayout()
        row.setSpacing(2)
        for by, text in ((-0.1, "−0.1"), (-0.01, "−0.01"), (0.01, "+0.01"), (0.1, "+0.1")):
            b = button(text, lambda by=by: doc.move_track(clip, doc.project.zero(clip) + by),
                       tip=f"Move {abs(by)} s {'earlier' if by < 0 else 'later'}")
            b.setProperty("soft", "segment")
            b.kind = "choice"
            row.addWidget(b, 1)
        col.addLayout(row)
        if sound is not None:
            self.gain = SliderRow("Volume", -30, 12, 0.5, " dB", 0.0, tip="Loudness of this sound in the mix")
            self.gain.changed.connect(lambda v: doc.set_sound(clip, "Change volume", gain=v))
            col.addWidget(self.gain)
            if extra and doc.media and doc.media.has_audio:
                self.fit = button("Match to the original sound", lambda: self.match.emit(clip),
                                  tip="Listens for the same song in both and lines them up.\n"
                                      "Use it for a studio track or a second microphone of the same performance.")
                col.addWidget(self.fit)
        self.show_values()

    def show_values(self):
        lane = self.doc.project.tracks().get(self.clip, [])
        s = lane[0] if lane and self.sound is not None else None
        with QSignalBlocker(self.at):
            self.at.setValue(self.doc.project.zero(self.clip))
        if s:
            with QSignalBlocker(self.mute):
                self.mute.setChecked(all(x.muted for x in lane))
            self.gain.set(s.gain)
        self.update()

    def _chosen(self) -> bool:
        x = self.doc.project.piece(self.doc.clip)
        return x is not None and x.track == self.clip

    def mousePressEvent(self, _):
        if not self._chosen():
            self.doc.select_clip(next((x.id for x in self.doc.project.tracks().get(self.clip, [])), ""))

    def paintEvent(self, _):
        p, r = QPainter(self), QRectF(self.rect()).adjusted(3, 3, -3, -5)
        soft.raised(p, r, 14, 3)
        if self._chosen():
            soft.focus(p, r, 14)


class ClipsPage(Form):
    record = Signal()
    karaoke = Signal()

    def __init__(self, doc: Document):
        super().__init__()
        self.doc, self.cards, self._matcher = doc, {}, None
        self.add(label("Drag the picture or a sound in the timeline to line them up, or set exact times here.", "muted", True))
        self.piece = QWidget()
        col = QVBoxLayout(self.piece)
        col.setContentsMargins(0, 0, 0, 6)
        self.piece_name = label("", "", True)
        col.addWidget(self.piece_name)
        self.speed = SliderRow("Speed", 25, 400, 5, " %", 1.0, 100, "Slower or faster, with the same pitch. Captions keep up and the rest makes room.")
        self.speed.changed.connect(lambda v: doc.set_speed(doc.clip, v))
        col.addWidget(self.speed)
        self.fades = {}
        for key, text, tip in (("fade_in", "Fade in", "Seconds for the clip to come up from black and silence"),
                               ("fade_out", "Fade out", "Seconds for the clip to go down to black and silence")):
            row = self.fades[key] = SliderRow(text, 0, 5, 0.1, " s", 0.0, tip=tip)
            row.changed.connect(lambda v, k=key, t=text: doc.set_piece(doc.clip, t, **{k: v}))
            col.addWidget(row)
        self.add(self.piece)
        self.holder = QWidget()
        self.list = QVBoxLayout(self.holder)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setSpacing(2)
        self.add(self.holder)
        self.follow = QCheckBox("Captions move with their sound")
        self.follow.setChecked(True)
        self.follow.setToolTip("On: moving the sung track carries its captions along, so they stay on the words.\n"
                               "Off: captions stay where they are.")
        self.follow.toggled.connect(lambda v: setattr(doc, "follow_sound", v))
        self.add(self.follow)
        self.reset = button("Put everything back in step", self._reset, tip="Picture and original sound start together at zero again")
        self.add(self.reset)
        self.heading("Add a sound")
        self.mic = button("Record a microphone…", self.record.emit, tip="Sing or speak over the video and record it")
        self.file = button("Add a sound file…", self.choose, tip="A studio version, music or a voice-over from a file")
        self.stage = button("Sing karaoke…", self.karaoke.emit, tip="Hear the music in your headphones and record your voice")
        self.add(self.mic)
        self.add(self.stage)
        self.add(self.file)
        self.finish()
        doc.clips_changed.connect(self._refresh)
        doc.project_changed.connect(self._rebuild)
        doc.clip_selected.connect(self._refresh)
        self._rebuild()

    def _wanted(self) -> list[tuple[str, Sound | None]]:
        m = self.doc.media
        if not m:
            return []
        return [(k, None if k == "video" else lane[0]) for k, lane in self.doc.project.tracks().items()
                if (m.has_video if k == "video" else m.has_audio or any(s.path for s in lane))]

    def _rebuild(self):
        for c in self.cards.values():
            c.hide()
            c.deleteLater()
        self.cards = {}
        for key, sound in self._wanted():
            card = ClipCard(self.doc, key, sound)
            card.match.connect(self._match)
            self.cards[key] = card
            self.list.addWidget(card)
        for w in (self.mic, self.stage, self.file):
            w.setEnabled(self.doc.media is not None)
        self._refresh()

    def _refresh(self):
        self._show_piece()
        if [k for k, _ in self._wanted()] != list(self.cards):
            self._rebuild()
            return
        for c in self.cards.values():
            c.show_values()
        self.reset.setEnabled(any(self.doc.project.zero(k) for k in self.cards))

    def _show_piece(self):
        """Details of the piece chosen in the timeline."""
        x = self.doc.project.piece(self.doc.clip)
        self.piece.setVisible(x is not None)
        if x is None:
            return
        name = Path(self.doc.project.file_of(x)).name
        still = Path(name).suffix.lower() in IMAGE_TYPES
        part = f"{x.long:.2f} s of" if still else f"{x.long:.2f} s, from {x.begin:.2f} to {x.end:.2f} s of"
        self.piece_name.setText(f"<b>Chosen clip</b><br>{part} {escape(name)}")
        self.speed.setVisible(not still)
        self.speed.set(x.speed)
        for key, row in self.fades.items():
            row.set(getattr(x, key))

    def _reset(self):
        with self.doc.edit("Back in step", *CLIPS) as p:
            for key, s in self._wanted():
                if s is None or not s.extra:
                    ids = {x.id for x in p.tracks()[key]}
                    edit.shift(p, ids, edit.carried(p, ids, self.doc.follow_sound), -p.zero(key))

    def choose(self):
        from PySide6.QtWidgets import QFileDialog

        from ..media.probe import AUDIO_TYPES, VIDEO_TYPES
        kinds = " ".join("*" + e for e in AUDIO_TYPES + VIDEO_TYPES)
        path, _ = QFileDialog.getOpenFileName(self, "Add a sound", str(Path(self.doc.project.video).parent), f"Sound or video ({kinds})")
        if path:
            self.add_file(path)

    def add_file(self, path: str):
        from ..media.probe import MediaError, probe
        try:
            if not probe(path).has_audio:
                raise MediaError(f"{Path(path).name} has no sound in it.")
        except MediaError as e:
            self.doc.notice.emit(str(e))
            return
        self.doc.add_sound(path, Path(path).stem)

    def _match(self, clip: str):
        s = next(iter(self.doc.project.tracks().get(clip, [])), None)
        if self._matcher is not None or s is None:
            return
        first = next((x for x in self.doc.project.sounds if not x.path), None)
        self.cards[clip].fit.setText("Listening…")
        self.cards[clip].fit.setEnabled(False)
        self._matcher = Matcher(self.doc.project.video, s, first.offset - first.begin if first else 0.0, self)
        self._matcher.done.connect(self._matched)
        self._matcher.failed.connect(self.doc.notice.emit)
        self._matcher.finished.connect(self._over)
        self._matcher.start()

    def _matched(self, clip: str, at: float, sure: float):
        if clip not in self.doc.project.tracks():
            return
        if sure < 0.6:
            self.doc.notice.emit("These two do not sound like the same performance, so nothing was moved. "
                                 "Drag the clip in the timeline instead.")
            return
        self.doc.move_track(clip, at)
        self.doc.notice.emit(f"Lined up at {at:.2f} s. If you hear an echo, mute one of the two sounds.")

    def _over(self):
        self._matcher = None
        for c in self.cards.values():
            if hasattr(c, "fit"):
                c.fit.setText("Match to the original sound")
                c.fit.setEnabled(True)

    def close_down(self):
        if self._matcher is not None:
            self._matcher.wait()
