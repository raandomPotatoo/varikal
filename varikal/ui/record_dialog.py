"""Record a microphone while the video plays."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QWidget

from ..core.model import AudioFx
from ..core.paths import projects_dir
from ..media import recorder
from . import soft, theme
from .chrome import SoftDialog, ask
from .widgets import button, label, labelled

COUNT_IN = 3


class LevelMeter(QWidget):
    """The last few seconds of level, so it is easy to see whether the microphone hears you."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(92)
        self.setToolTip("Sing at your loudest and aim for the marked zone. Pink means it is too loud.")
        self.setAccessibleName("Microphone level")
        self.past = [0.0] * 120
        self.text = ""

    def push(self, level: float):
        self.past = self.past[1:] + [level]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        soft.inset(p, r, 14, 4)
        b, mid = r.adjusted(12, 8, -12, -8), r.center().y()
        good = b.height() / 2 * 0.7
        p.setPen(QPen(QColor(theme.FAINT), 1, Qt.PenStyle.DashLine))
        for y in (mid - good, mid + good):
            p.drawLine(QPointF(b.left(), y), QPointF(b.right(), y))
        step = b.width() / (len(self.past) - 1)
        for i, v in enumerate(self.past):
            h = max(1.0, min(1.0, v) ** 0.6 * b.height() / 2)
            p.setPen(QPen(QColor(theme.HUES["pink" if v >= 0.99 else "violet"][0]), max(1.5, step * 0.6),
                          Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(b.left() + i * step, mid - h), QPointF(b.left() + i * step, mid + h))
        if self.text:
            f = QFont(theme.UI_FONT)
            f.setPixelSize(44)
            f.setWeight(QFont.Weight.Bold)
            p.setFont(f)
            p.setPen(QColor(theme.TEXT))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.text)


class RecordDialog(SoftDialog):
    """Stays open beside the editor. ``taken`` carries the file and where it belongs on the timeline."""

    taken = Signal(str, float)

    def __init__(self, doc, player, parent=None, title: str = "Record a microphone"):
        super().__init__(title, parent)
        self.doc, self.player, self.rec = doc, player, None
        self.setMinimumWidth(500)
        col = self._column()
        self.has_video = doc.media is not None
        self.intro = label("Your singing is recorded from the playhead and added as its own sound. Wear headphones, "
                            "or the microphone will also pick up the speakers." if self.has_video else
                            "Record a song here and it opens as a new project. Add a video to it later.", "muted", True)
        col.addWidget(self.intro)
        self.device = QComboBox()
        self.device.setAccessibleName("Microphone")
        self.device.setToolTip("The microphone to record. If yours is missing, plug it in and press Look again.")
        self.device.activated.connect(lambda _: self._listen())
        row = QHBoxLayout()
        row.addWidget(labelled("Microphone", self.device), 1)
        self.again = button("Look again", self._find, tip="Look for a microphone you have just plugged in")
        row.addWidget(self.again)
        col.addLayout(row)
        self._more(col)
        self.meter = LevelMeter()
        col.addWidget(self.meter)
        self.status = label("", "muted", True)
        col.addWidget(self.status)
        self.play_along = QCheckBox("Play the video while recording")
        self.play_along.setChecked(self.has_video)
        self.play_along.setToolTip("Sing along with the picture and the sound")
        self.mute_old = QCheckBox("Silence the original sound afterwards")
        self.mute_old.setToolTip("Use your recording instead of the video's own sound. You can turn it back on under Sound, Sync.")
        for w in (self.play_along, self.mute_old):
            w.setVisible(self.has_video)
            col.addWidget(w)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_button = button("Close", self.reject)
        self.go = button("Record", self._toggle, primary=True, tip=f"Starts after a count of {COUNT_IN}. Press again to stop")
        row.addWidget(self.close_button)
        row.addWidget(self.go)
        self.body.addLayout(row)
        self.state = "idle"         # idle | count | on
        self._tick = QTimer(self, interval=40)
        self._tick.timeout.connect(self._show)
        self._spare = projects_dir() / ".level check.wav"
        player.playing_changed.connect(self._player_stopped)
        self._find(False)

    def _column(self):
        """Where the controls go."""
        return self.body

    def _more(self, col):
        """Room for further controls, under the microphone."""

    # --- microphone ---------------------------------------------------------
    def _find(self, fresh: bool = True):
        self._drop()
        if fresh and not self.player.playing:
            recorder.refresh()
        self.device.clear()
        for number, name in recorder.microphones():
            self.device.addItem(name, number)
        found = self.device.count() > 0
        self.go.setEnabled(found)
        self.device.setEnabled(found)
        self.status.setText("Sing a little to check the level." if found else
                            "No microphone was found. Plug one in and press Look again.")
        if found:
            self._listen()

    def _open(self, path: Path) -> bool:
        try:
            self.rec = recorder.Recorder(path, self.device.currentData(), waiting=True)
            self.rec.start()
        except (recorder.RecordError, OSError) as e:
            self.rec = None
            self.status.setText(str(e))
            return False
        self._tick.start()
        return True

    def _listen(self):
        """Open the microphone just for the level display."""
        self._drop()
        self._open(self._spare)

    def _drop(self):
        self._tick.stop()
        if self.rec is not None:
            rec, self.rec = self.rec, None
            rec.stop()
            if rec.path == self._spare:
                rec.path.unlink(missing_ok=True)

    # --- recording ----------------------------------------------------------
    def _toggle(self):
        if self.state == "idle":
            self._begin()
        elif self.state == "count":
            self._cancel()
        else:
            self._finish()

    def _begin(self):
        self._drop()
        folder = Path(self.doc.project.path).parent if self.doc.project.path else projects_dir()
        stamp = datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        self.file = folder / f"Recording {stamp}.wav"
        if not self._open(self.file):
            return
        self.state, self.left_at = "count", time.perf_counter() + COUNT_IN
        self.start_at = self.player.position()
        self.player.pause()
        if self.play_along.isChecked():
            # Speed and pitch changes are left out, so the take fits the original clock.
            self.player.set_fx(AudioFx())
        self._busy(True)
        self.status.setText("Get ready…")

    def _roll(self):
        self.state = "on"
        if self.play_along.isChecked():
            self.loop, self.player.loop = self.player.loop, None
            self.player.seek(self.start_at)
            self.player.play()
        self.rec.release()
        self.clock = (time.perf_counter(), self.start_at)
        self.status.setText("Recording. Press Stop when you are done.")

    def _position_of_first_sample(self) -> float:
        if self.play_along.isChecked() and self.player.playing:
            now, pos = time.perf_counter(), self.player.position()      # includes the sound card's delay
        else:
            now, pos = self.clock
        return pos - (now - (self.rec.began if self.rec.began is not None else now))

    def _finish(self):
        offset = self._position_of_first_sample()
        rec, self.rec, self.state = self.rec, None, "idle"
        self._tick.stop()
        length = rec.stop()
        self.player.pause()
        if self.play_along.isChecked():
            self.player.loop = self.loop
        self.player.set_fx(self.doc.project.fx)
        self._busy(False)
        if rec.error or length < 0.2:
            rec.path.unlink(missing_ok=True)
            self.status.setText(f"Nothing was recorded. {rec.error}")
            self._listen()
            return
        self.player.seek(self.start_at)
        if self.has_video:
            self.taken.emit(str(rec.path), offset)
            if self.mute_old.isChecked():
                for s in list(self.doc.project.sounds):
                    if (not s.extra or s.name == "Singer") and not s.backing and not s.muted:
                        self.doc.set_sound(s.track, "Mute sound", muted=True)
            loud = " It was too loud in places; turn the microphone down for the next one." if rec.clipped else ""
            self.status.setText(f"Added a recording of {length:.0f} seconds.{loud} "
                                "Record again for another, or close this window.")
            self._listen()
        else:
            self.taken.emit(str(rec.path), 0.0)
            self.accept()

    def _cancel(self):
        rec, self.rec, self.state = self.rec, None, "idle"
        self._tick.stop()
        if rec:
            rec.stop()
            rec.path.unlink(missing_ok=True)
        self.player.set_fx(self.doc.project.fx)
        self.meter.text = ""
        self._busy(False)
        self.status.setText("Stopped before it began.")
        self._listen()

    def _player_stopped(self, playing: bool):
        """The video ran out: that ends the take too."""
        if not playing and self.state == "on" and self.play_along.isChecked():
            QTimer.singleShot(0, lambda: self.state == "on" and self._finish())

    def _busy(self, on: bool):
        for w in (self.device, self.again, self.play_along, self.mute_old, self.close_button):
            w.setEnabled(not on)
        self.go.setText("Stop" if on else "Record")

    def _show(self):
        if self.rec is None:
            return
        self.meter.push(self.rec.level)
        self.meter.text = ""
        if self.state == "count":
            left = self.left_at - time.perf_counter()
            self.meter.text = str(max(1, int(left) + 1))
            if left <= 0 and (not self.play_along.isChecked() or self.player.ready):
                self.meter.text = ""
                self._roll()
        elif self.state == "on":
            if self.rec.error:
                self._finish()
                return
            self.status.setText(f"Recording, {time.perf_counter() - self.clock[0]:.0f} s. Press Stop when you are done."
                                + (" Too loud! Turn the microphone down." if self.rec.clipped else ""))

    def reject(self):
        if self.state == "on" and not ask(self, "Recording", "Stop and throw this recording away?", "Throw away", "Keep recording"):
            return
        if self.state != "idle":
            self._cancel()
        self._drop()
        super().reject()

    def accept(self):
        self._drop()
        super().accept()
