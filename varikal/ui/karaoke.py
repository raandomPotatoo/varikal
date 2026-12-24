"""Sing to a backing track: music in the headphones, voice from the microphone."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QRectF, QSettings, Qt
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QWidget

from ..core.model import AudioFx
from ..core.paths import projects_dir
from ..jobs.runner import Job
from ..media import effects, recorder
from ..media.probe import AUDIO_TYPES, VIDEO_TYPES, MediaError, probe
from . import soft, theme
from .record_dialog import RecordDialog
from .setup_dialog import speech_ready
from .widgets import SliderRow, button, label, labelled

VOICE = "Karaoke stage"         # the preset a take gets
LIFT = "Remove singer"


class LyricsView(QWidget):
    """The line being sung, filling with colour word by word, and the one after it."""

    def __init__(self, doc):
        super().__init__()
        self.doc, self.t = doc, 0.0
        self.setFixedHeight(98)
        self.setToolTip("Sing the large line. It fills with colour as the words come.")
        self.setAccessibleName("Lyrics to sing")

    def set_time(self, t: float):
        self.t = t
        self.update()

    def _fitted(self, text: str, size: int, room: float) -> QFont:
        f = QFont(theme.UI_FONT)
        f.setWeight(QFont.Weight.Bold)
        f.setPixelSize(size)
        while size > 11 and QFontMetricsF(f).horizontalAdvance(text) > room:
            size -= 1
            f.setPixelSize(size)
        return f

    def paintEvent(self, _):
        p, r = QPainter(self), QRectF(self.rect()).adjusted(1, 1, -1, -1)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        soft.inset(p, r, 14, 4)
        r = r.adjusted(18, 10, -18, -10)
        cues = self.doc.project.cues
        i = next((k for k, c in enumerate(cues) if c.end > self.t), None)
        if i is None:
            p.setPen(QColor(theme.MUTED))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       "No more lyrics." if cues else "Time the lyrics first and they appear here while you sing.")
            return
        now, after = cues[i], cues[i + 1] if i + 1 < len(cues) else None
        text = " ".join(w.text for w in now.words)
        f = self._fitted(text, 28, r.width())
        m, top = QFontMetricsF(f), QRectF(r.left(), r.top(), r.width(), 48)
        x = r.center().x() - m.horizontalAdvance(text) / 2
        p.setFont(f)
        for w in now.words:
            box = QRectF(x, top.top(), m.horizontalAdvance(w.text) + 2, top.height())
            done = min(1.0, max(0.0, (self.t - w.start) / max(0.05, w.end - w.start)))
            for colour, part in ((theme.TEXT, box), (theme.ACCENT, QRectF(box.left(), box.top(), box.width() * done, box.height()))):
                p.save()
                p.setClipRect(part)
                p.setPen(QColor(colour))
                p.drawText(box, Qt.AlignmentFlag.AlignVCenter, w.text)
                p.restore()
            x += m.horizontalAdvance(w.text + " ")
        wait = now.start - self.t
        below = f"Starts in {wait:.0f} s" if wait > 3 else " ".join(w.text for w in after.words) if after else ""
        p.setFont(self._fitted(below, 16, r.width()))
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(r.left(), r.bottom() - 30, r.width(), 28), Qt.AlignmentFlag.AlignCenter, below)


class KaraokeDialog(RecordDialog):
    """Records like ``RecordDialog``, but only the chosen music is played, on the chosen headphones.

    ``listen(track)`` makes the player play one sound alone; an empty track brings everything back.
    """

    def __init__(self, doc, player, listen, set_up, parent=None):
        self.listen, self.set_up, self.job, self._before = listen, set_up, None, player.volume
        super().__init__(doc, player, parent, "Sing karaoke")
        self.setMinimumWidth(620)
        self.intro.setText("The music plays in your headphones while your voice is recorded. Only your voice reaches the "
                           "recording, so the music must not come out of the speakers.")
        self.play_along.setChecked(True)
        self.play_along.hide()
        self.mute_old.setText("Silence the original singer")
        self.mute_old.setChecked(True)
        self.polish = QCheckBox("Polish my voice")
        self.polish.setChecked(True)
        self.polish.setToolTip("Less noise, an even level and some room, on your voice only.\nChange or remove it under Sound, Effects.")
        at = self.body.indexOf(self.mute_old)
        self.body.removeWidget(self.mute_old)
        row = QHBoxLayout()
        row.addWidget(self.mute_old)
        row.addWidget(self.polish)
        self.body.insertLayout(at, row)
        self.meter.setFixedHeight(64)
        self.status.setMinimumHeight(2 * self.status.fontMetrics().lineSpacing() + 4)
        player.moved.connect(self.words.set_time)
        self.words.set_time(player.position())
        self._fill_music()

    # --- choices ------------------------------------------------------------
    def _more(self, col):
        store = QSettings()
        self.out = QComboBox()
        self.out.setAccessibleName("Headphones")
        self.out.setToolTip("Where the music plays while you sing")
        self.out.activated.connect(lambda _: self._use_output(True))
        self.beep = button("Test", self._test, tip="Play a short sound there, to check that you hear it")
        row = QHBoxLayout()
        row.addWidget(labelled("Headphones", self.out), 1)
        row.addWidget(self.beep)
        col.addLayout(row)
        self.music = QComboBox()
        self.music.setAccessibleName("Music")
        self.music.setToolTip("The sound to sing to")
        self.music.activated.connect(lambda _: self._use_music())
        self.pick = button("Add a track…", self._choose, tip="A karaoke or instrumental version of the song, from a file")
        row = QHBoxLayout()
        row.addWidget(labelled("Music", self.music), 1)
        self.lift = button(LIFT, self._remove_singer,
                           tip="Make a karaoke track from this song by taking the voice out, on this computer.\n"
                               "It needs the speech tools and takes a while. A faint trace of the singer can remain.")
        row.addWidget(self.pick)
        row.addWidget(self.lift)
        col.addLayout(row)
        self.loud = SliderRow("Music volume", 0, 100, 1, " %", 1.0, 100, "How loud the music is in your headphones. Does not change the video")
        self.loud.set(store.value("karaoke/volume", 0.8, float))
        self.loud.changed.connect(self._volume)
        col.addWidget(self.loud)
        self.late = SliderRow("Voice timing", -500, 500, 5, " ms", 0.0, 1, "If takes sound late, move this to the right. Wireless headphones often need 150 to 300.")
        self.late.set(store.value("karaoke/late", 0.0, float))
        self.late.changed.connect(lambda v: QSettings().setValue("karaoke/late", v))
        col.addWidget(self.late)
        self.words = LyricsView(self.doc)
        col.addWidget(self.words)
        self._volume(self.loud.slider.value() / 100)

    def _volume(self, v: float):
        self.player.volume = v
        QSettings().setValue("karaoke/volume", v)

    def _find(self, fresh: bool = True):
        super()._find(fresh)
        self.out.clear()
        for number, name in recorder.headphones():
            self.out.addItem(name, number)
        for box, key in ((self.out, "karaoke/headphones"), (self.device, "karaoke/microphone")):
            old = box.findText(QSettings().value(key, "", str))
            if old > 0:
                box.setCurrentIndex(old)
                if box is self.device:
                    self._listen()
        self.beep.setEnabled(self.out.count() > 0)
        self.out.setEnabled(self.out.count() > 0)
        self._use_output(False)

    def _use_output(self, chosen: bool):
        self.player.device = self.out.currentData()
        if chosen:
            QSettings().setValue("karaoke/headphones", self.out.currentText())

    def _test(self):
        import sounddevice as sd
        t = np.arange(int(48_000 * 0.6)) / 48_000
        tone = 0.2 * np.sin(2 * np.pi * 440 * t) * np.minimum(1, np.minimum(t, 0.6 - t) * 20)
        try:
            sd.play(np.repeat(tone[:, None], 2, 1).astype(np.float32) * self.player.volume, 48_000, device=self.out.currentData())
            self.status.setText("Did you hear it? If not, choose another device or turn it up.")
        except Exception as e:
            self.status.setText(f"That device could not play. {e}")

    # --- music --------------------------------------------------------------
    def _fill_music(self, choose: str = ""):
        lanes = [(k, v[0]) for k, v in self.doc.project.tracks().items() if k != "video"]
        info = self.doc.media
        self.music.clear()
        for k, s in lanes:
            if s.path or info.has_audio:
                self.music.addItem(s.name if s.extra else "Original sound", k)
        best = choose or next((k for k, s in reversed(lanes) if s.backing), "")
        self.music.setCurrentIndex(max(0, self.music.findData(best)))
        self.lift.setEnabled(self.job is None and any(not s.backing for _, s in lanes) and self.music.count() > 0)
        self._use_music()

    def _use_music(self):
        track = self.music.currentData() or ""
        one = self.doc.project.tracks().get(track, [None])[0]
        self.mute_old.setEnabled(track != "original")       # it is the music itself
        self.listen(track)
        self.go.setEnabled(self.device.count() > 0 and one is not None and self.job is None)
        if one is None:
            self.status.setText("Add a track to sing to.")

    def _choose(self):
        kinds = " ".join("*" + e for e in AUDIO_TYPES + VIDEO_TYPES)
        path, _ = QFileDialog.getOpenFileName(self, "Add a track to sing to", QSettings().value("folder", "", str), f"Music ({kinds})")
        if path:
            self.add_music(path)

    def add_music(self, path: str):
        try:
            if not probe(path).has_audio:
                raise MediaError(f"{Path(path).name} has no sound in it.")
        except MediaError as e:
            self.status.setText(str(e))
            return
        self._added(self.doc.add_backing(path, Path(path).stem),
                    "Added. If it does not start with the video, close this and press Match to the original sound on the Sync page.")

    def _added(self, track: str, text: str):
        for k, lane in self.doc.project.tracks().items():       # two versions of a song at once would echo
            if k == "original" and not all(s.muted for s in lane):
                self.doc.set_sound(k, "Mute sound", muted=True)
        self._fill_music(track)
        self.status.setText(text)

    def _remove_singer(self):
        if self.job is not None:
            self.job.stop()
            return
        if not speech_ready() and not self.set_up():
            return
        p = self.doc.project
        one = p.sung()
        source = p.file_of(one)
        folder = Path(p.path).parent if p.path else projects_dir()
        out = folder / f"{Path(source).stem} karaoke.wav"
        if out.exists() and out.stat().st_mtime > Path(source).stat().st_mtime:
            self._lifted(one.track, str(out))
            return
        self.job = Job("karaoke", self, video=source, out=str(out), gpu=True)
        self.job.progress.connect(lambda f, m: self.status.setText(f"Removing the singer, {f:.0%}"))
        self.job.done.connect(lambda r, t=one.track: (self._job_over(), self._lifted(t, r["path"])))
        self.job.failed.connect(lambda why: (self._job_over(), self.status.setText(why or "Stopped.")))
        self.lift.setText("Stop")
        self.go.setEnabled(False)
        self.status.setText("Removing the singer…")
        self.job.start()

    def _job_over(self):
        job, self.job = self.job, None
        job.deleteLater()
        self.lift.setText(LIFT)
        self._fill_music()

    def _lifted(self, track: str, path: str):
        self._added(self.doc.add_backing(path, "Karaoke track", track), "The karaoke track is ready. Press Record and sing.")

    # --- recording ----------------------------------------------------------
    def _begin(self):
        QSettings().setValue("karaoke/microphone", self.device.currentText())
        super()._begin()

    def _busy(self, on: bool):
        super()._busy(on)
        for w in (self.out, self.beep, self.music, self.pick, self.lift, self.polish, self.late):
            w.setEnabled(not on)
        if not on:
            self.mute_old.setEnabled(self.music.currentData() != "original")

    def _position_of_first_sample(self) -> float:
        return super()._position_of_first_sample() - self.late.slider.value() * 5 / 1000

    def _finish(self):
        before = set(self.doc.project.tracks())
        wanted = self.mute_old.isChecked()
        if self.music.currentData() == "original":
            self.mute_old.setChecked(False)
        super()._finish()
        self.mute_old.setChecked(wanted)
        new = [k for k in self.doc.project.tracks() if k not in before]
        if new and self.polish.isChecked():
            self.doc.aim_fx(new[-1])
            self.doc.set_fx(asdict(AudioFx(**effects.PRESETS[VOICE])), "Polish voice")

    def showEvent(self, e):
        super().showEvent(e)
        self.setMinimumHeight(self.layout().totalHeightForWidth(self.width()))      # wrapped text counts too

    def done(self, result: int):
        """However the window closes, the player goes back to playing everything on the usual device."""
        if self.job is not None:
            self.job.stop()
        self.player.moved.disconnect(self.words.set_time)
        self.player.device, self.player.volume = None, self._before
        self.listen("")
        super().done(result)
