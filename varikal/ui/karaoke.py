"""Sing to a backing track: music in the headphones, voice from the microphone."""

from __future__ import annotations

import copy
import secrets
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np
from PySide6.QtCore import QRectF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QVBoxLayout, QWidget

from ..core.model import AudioFx
from ..core.paths import projects_dir
from ..jobs.runner import Job
from ..media import effects, recorder
from ..media.probe import AUDIO_TYPES, VIDEO_TYPES, MediaError, probe
from ..render.captions import scroll_at
from . import soft, theme
from .chrome import ask
from .phone_link import Fitter, PhonePanel, grey_of
from .record_dialog import RecordDialog
from .setup_dialog import speech_ready
from .widgets import Segmented, SliderRow, button, label, labelled

VOICE = "Karaoke stage"         # the preset a take gets
LIFT = "Remove singer"


class LyricsView(QWidget):
    """All the lyrics, scrolling up with the song. The line to sing is in the middle and fills with colour word by word."""

    def __init__(self, doc):
        super().__init__()
        self.doc, self.t = doc, 0.0
        self.setMinimumHeight(190)
        self.setToolTip("Sing the line in the middle. It fills with colour as the words come.")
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
        r = r.adjusted(18, 8, -18, -8)
        cues = self.doc.project.cues
        if not cues:
            p.setPen(QColor(theme.MUTED))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
                       "No lyrics yet. Close this, paste them on the left and press Time these lyrics. "
                       "They scroll here, in time with the song, while you sing.")
            return
        p.setClipRect(r)
        at, _ = scroll_at(cues, self.t)
        step, middle = 46.0, r.center().y()
        reach = int(r.height() / 2 / step) + 1
        for k in range(max(0, int(at) - reach), min(len(cues), int(at) + reach + 2)):
            far = abs(k - at)
            y = middle + (k - at) * step
            edge = min(1.0, max(0.0, (r.height() / 2 - abs(y - middle)) / step))     # lines fade at the top and bottom
            p.setOpacity(max(0.0, (1 - 0.5 * min(1.0, far)) * edge))
            self._line(p, cues[k], QRectF(r.left(), y - step / 2, r.width(), step), round(27 - 7 * min(1.0, far)))
        p.setOpacity(1)
        wait = next((c.start for c in cues if c.start > self.t), self.t) - self.t
        if wait > 3 and not any(c.start <= self.t < c.end for c in cues):
            p.setFont(self._fitted("0", 14, 99))
            p.setPen(QColor(theme.ACCENT))
            p.drawText(QRectF(r.left(), r.top(), r.width(), 20), Qt.AlignmentFlag.AlignCenter, f"Sing in {wait:.0f} s")

    def _line(self, p: QPainter, cue, r: QRectF, size: int):
        text = " ".join(w.text for w in cue.words)
        f = self._fitted(text, size, r.width())
        m = QFontMetricsF(f)
        x = r.center().x() - m.horizontalAdvance(text) / 2
        p.setFont(f)
        for w in cue.words:
            box = QRectF(x, r.top(), m.horizontalAdvance(w.text) + 2, r.height())
            done = min(1.0, max(0.0, (self.t - w.start) / max(0.05, w.end - w.start)))
            for colour, part in ((theme.TEXT, QRectF(box.left() + box.width() * done, box.top(), box.width() * (1 - done), box.height())),
                                 (theme.ACCENT, QRectF(box.left(), box.top(), box.width() * done, box.height()))):
                if part.width() > 0:
                    p.save()
                    p.setClipRect(part, Qt.ClipOperation.IntersectClip)
                    p.setPen(QColor(colour))
                    p.drawText(box, Qt.AlignmentFlag.AlignVCenter, w.text)
                    p.restore()
            x += m.horizontalAdvance(w.text + " ")


class KaraokeDialog(RecordDialog):
    """Records like ``RecordDialog``, but only the chosen music is played, on the chosen headphones.

    ``listen(track)`` makes the player play one sound alone; an empty track brings everything back.
    """

    def __init__(self, doc, player, listen, set_up, parent=None):
        self.listen, self.set_up, self.job, self._before = listen, set_up, None, player.volume
        self._clock: tuple | None = None
        self._stopped_at = 0.0
        self.take = ""              # the phone's name for what it is filming now
        self.waiting = False        # the phone has a video that is still on its way
        self.last: dict | None = None       # the latest recording: its file, and where it sits
        self._look, self._fitters = None, []
        super().__init__(doc, player, parent, "Sing karaoke")
        self.setMinimumWidth(1080)
        self.add_help("Sing karaoke")
        self.intro.setText("The music plays in your headphones while your voice is recorded. Only your voice reaches the "
                           "recording, so the music must not come out of the speakers.")
        self.play_along.setChecked(True)
        self.play_along.hide()
        self.mute_old.setText("Silence the original singer")
        self.mute_old.setChecked(True)
        self.polish = QCheckBox("Polish my voice")
        self.polish.setChecked(True)
        self.polish.setToolTip("Less noise, an even level and some room, on your voice only.\nChange or remove it under Sound, Effects.")
        self.replace_take = QCheckBox("Silence my earlier takes")
        self.replace_take.setChecked(True)
        self.replace_take.setToolTip("Hear only the newest one. Turn this off to sing a second voice over the first.\n"
                                     "Earlier takes stay in the timeline and can be turned on again.")
        self.left.removeWidget(self.mute_old)
        row = QHBoxLayout()
        row.addWidget(self.mute_old)
        row.addWidget(self.polish)
        self.left.addLayout(row)
        self.left.addWidget(self.replace_take)
        self.left.addStretch(1)
        self.taken.connect(self._note_take)
        self.meter.setFixedHeight(64)
        self.status.setMinimumHeight(2 * self.status.fontMetrics().lineSpacing() + 4)
        player.moved.connect(self.words.set_time)
        self.words.set_time(player.position())
        self._fill_music()

    def _column(self):
        """Choices on the left; the words and the camera on the right."""
        both = QHBoxLayout()
        both.setSpacing(22)
        self.left, right = QVBoxLayout(), QVBoxLayout()
        self.left.setSpacing(10)
        right.setSpacing(10)
        self.words = LyricsView(self.doc)
        right.addWidget(self.words, 1)
        self.camera = Segmented({"none": "No camera", "camera": "Phone camera", "clip": "Phone's own app"}, {
            "none": "Record only your voice",
            "camera": "The phone films while you sing. It starts and stops together with the recording.",
            "clip": "Film with the phone's camera app and send the video here afterwards. No warning to accept, and the best picture."})
        self.camera.setMinimumWidth(470)
        self.camera.set("none")
        self.camera.changed.connect(self._use_camera)
        right.addWidget(self.camera)
        self.phone = PhonePanel()
        self.phone.setFixedHeight(214)
        self.phone.said.connect(self._from_phone)
        self.phone.hide()
        right.addWidget(self.phone)
        both.addLayout(self.left, 1)
        both.addLayout(right, 1)
        self.body.addLayout(both, 1)
        return self.left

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
        self.pick = button("Add…", self._choose, tip="A karaoke or instrumental version of the song, from a file")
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
        filmed = {s.path for s in self.doc.project.shots} | {self.doc.project.video}
        lanes = [(k, v[0]) for k, v in self.doc.project.tracks().items() if k != "video" and not (v[0].muted and v[0].path in filmed)]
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
        self.mute_old.setEnabled(track != "original")       # that one is the music itself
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
            if (k == "original" or k != "video" and lane[0].name == "Singer") and not all(s.muted for s in lane):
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
        if self.state == "count" and self._filming_ready():
            self.take = secrets.token_hex(4)
            self._look = grey_of(self.phone.tile.picture)
            self.phone.phone.link.order("film", take=self.take, at=self.left_at)       # during the count, so nothing is missed

    def _filming_ready(self) -> bool:
        return self.camera.value() == "camera" and self.phone.phone is not None and self.phone.phone.ready

    def _roll(self):
        super()._roll()
        self._tell_song()
        QTimer.singleShot(600, self._tell_song)         # again, once the sound card is up to speed

    def _tell_song(self):
        if self.state == "on" and self.take and self.phone.phone:
            self.phone.phone.link.order("roll", pos=self.player.position(), at=time.perf_counter())

    def _note_take(self, path: str, offset: float):
        self.last = {"path": path, "at": offset, "start": self.start_at, "stop": self._stopped_at}

    def _stop_filming(self, keep: bool):
        if not self.take:
            return
        self.take = ""
        if self.phone.phone is None or not self.phone.phone.here:
            self.status.setText("The phone lost its connection, so only your voice was kept.")
            return
        self.waiting = keep
        self.phone.phone.link.order("stop", keep=keep)
        if keep:
            self.go.setEnabled(False)
            self.status.setText("Your voice is in the timeline. The phone is sending its video…")

    def _cancel(self):
        super()._cancel()
        self._stop_filming(False)

    # --- the phone ------------------------------------------------------------
    def _use_camera(self, kind: str):
        self.waiting = False
        self.phone.shut()
        self.phone.setVisible(kind != "none")
        if kind != "none":
            folder = Path(self.doc.project.path).parent if self.doc.project.path else projects_dir()
            problem = self.phone.open(kind, folder=folder)
            if problem:
                self.status.setText(problem)
            elif kind == "camera":
                self.phone.phone.link.lyrics = [
                    {"end": c.end, "words": [[w.text, round(w.start, 3), round(w.end, 3)] for w in c.words]} for c in self.doc.project.cues]
        QTimer.singleShot(0, self._refit)

    def _refit(self):
        self.setMinimumHeight(0)
        self.setMinimumHeight(max(self.layout().totalHeightForWidth(self.width()), self.layout().minimumSize().height()))
        self.resize(self.width(), self.minimumHeight())

    def _from_phone(self, kind: str, value):
        if kind == "here" and not value and self.waiting:
            self.status.setText("The phone lost its connection. Keep its page open; it goes on sending when it is back.")
        elif kind == "here" and value and self.state == "idle" and not self.waiting:
            self.status.setText("The phone is connected. " + ("Press the button on it to turn on the camera."
                                if self.camera.value() == "camera" else "Start filming on it, then press Record and sing."))
        elif kind == "ready":
            self.status.setText("The phone's camera is on. Press Record and sing.")
        elif kind == "problem":
            if self.waiting:
                self._phone_over()
            self.status.setText(value)
        elif kind == "take":
            self._fit(value["path"], value["began"], True)
        elif kind == "clip":
            self._fit(value, None, False)

    def _fit(self, path: str, began: float | None, rewrap: bool):
        """Find where the phone's video belongs, away from the window."""
        one = self.last
        if began is not None and (one is None or self._clock is None):
            Path(path).unlink(missing_ok=True)
            self._phone_over()
            return
        guess = None if began is None else self._clock[1] - (self._clock[0] - began)
        whole = (copy.deepcopy(self.doc.project), self.doc.media)
        fitter = Fitter(path, one["path"] if one else whole, one["at"] if one else 0.0, guess, self._look if rewrap else None, rewrap, self)
        fitter.done.connect(lambda r, one=one: self._fitted_in(r, one))
        fitter.failed.connect(lambda why: (self._phone_over(), self.status.setText(why)))
        fitter.finished.connect(lambda: self._fitters.remove(fitter))
        self._fitters.append(fitter)
        self.waiting = True
        self.go.setEnabled(False)
        self.status.setText("The phone's video is here. Lining it up with your voice…")
        fitter.start()

    def _fitted_in(self, r: dict, one: dict | None):
        self._phone_over()
        from ..media.pieces import info_of
        start, stop = (one["start"], one["stop"]) if one else (0.0, max(self.doc.length, 1.0))
        if r["offset"] + info_of(r["path"]).duration < start + 0.3 or r["offset"] > stop - 0.3:
            r = {**r, "offset": start, "sure": False}
        self.doc.add_camera(r["path"], r["offset"], start, stop, r["turn"])
        self.listen(self.music.currentData() or "")
        self.status.setText("The phone's video is in the timeline, in time with your voice. Sing again, or close this window." if r["sure"] or not one else
                            "The phone's video is in the timeline, but its sound was too quiet to line it up exactly. "
                            "If the lips are off, move the picture under Sound, Sync.")

    def _phone_over(self):
        self.waiting = False
        if self.phone.phone and self.phone.phone.ready:
            self.phone.tile.say("Camera ready")
        self._use_music_ready()

    def _use_music_ready(self):
        self.go.setEnabled(self.device.count() > 0 and self.music.count() > 0 and self.job is None)

    def _busy(self, on: bool):
        super()._busy(on)
        for w in (self.out, self.beep, self.music, self.pick, self.lift, self.polish, self.late, self.replace_take, self.camera):
            w.setEnabled(not on)
        if not on:
            self.mute_old.setEnabled(self.music.currentData() != "original")

    def _position_of_first_sample(self) -> float:
        return super()._position_of_first_sample() - self.late.slider.value() * 5 / 1000

    def _finish(self):
        before = set(self.doc.project.tracks())
        now, self._stopped_at = time.perf_counter(), self.player.position()
        if not self.player.playing:                             # the song ran out and the playhead stands at its end
            now, self._stopped_at = self.clock[0] + self._stopped_at - self.clock[1], self._stopped_at
        self._clock = now, self._stopped_at                     # the song's time by this computer's clock
        self.last = None
        wanted = self.mute_old.isChecked()
        if self.music.currentData() == "original":
            self.mute_old.setChecked(False)
        super()._finish()
        self.mute_old.setChecked(wanted)
        new = [k for k in self.doc.project.tracks() if k not in before]
        if new and self.polish.isChecked():
            self.doc.aim_fx(new[-1])
            self.doc.set_fx(asdict(AudioFx(**effects.PRESETS[VOICE])), "Polish voice")
        if new and self.replace_take.isChecked():
            for k, lane in self.doc.project.tracks().items():
                if k in before and k != "video" and lane[0].name.startswith("Voice") and not all(s.muted for s in lane):
                    self.doc.set_sound(k, "Mute earlier take", muted=True)
        if self.take:
            self.waiting = bool(new)        # closing the window now would lose the phone's video
            QTimer.singleShot(400, lambda keep=bool(new): self._stop_filming(keep))

    def showEvent(self, e):
        super().showEvent(e)
        self._refit()               # wrapped text counts too

    def reject(self):
        if self.waiting and not ask(self, "The phone is still sending", "Its video has not arrived yet. Close anyway and lose the video?",
                                    "Close anyway", "Wait for it"):
            return
        super().reject()

    def done(self, result: int):
        """However the window closes, the player goes back to playing everything on the usual device."""
        if self.job is not None:
            self.job.stop()
        self.phone.shut()
        self.take = ""
        for f in list(self._fitters):
            f.blockSignals(True)
            f.wait()
        self.player.moved.disconnect(self.words.set_time)
        self.player.device, self.player.volume = None, self._before
        self.listen("")
        super().done(result)
