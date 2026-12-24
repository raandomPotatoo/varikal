"""Playback. The audio clock leads and video follows, so captions stay in sync."""

from __future__ import annotations

import threading
import time
from dataclasses import replace

import numpy as np
from PySide6.QtCore import QObject, QThread, QTimer, Signal

from ..core.model import AudioFx
from . import effects
from .audio import RATE

try:
    import sounddevice as sd
except (ImportError, OSError):  # PortAudio missing: play silently
    sd = None


class _Stretcher(QThread):
    done = Signal(object, object)

    def __init__(self, audio, fx, parent=None):
        super().__init__(parent)
        self.audio, self.fx = audio, fx

    def run(self):
        self.done.emit(effects.stretch(self.audio, self.fx), self.fx)


class Player(QObject):
    moved = Signal(float)          # position in seconds on the original clock
    playing_changed = Signal(bool)
    processing = Signal(bool)      # pitch or tempo is being rendered
    level = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.duration = 0.0
        self.playing = False
        self.loop: tuple[float, float] | None = None
        self.volume = 1.0
        self.waiting = False             # more sound is still being prepared
        self.device: int | None = None   # where sound goes; None is what the system uses
        self._source: np.ndarray | None = None
        self._buffer: np.ndarray | None = None
        self._rate = 1.0                 # tempo of what is in _buffer
        self._stretch_key = effects.baked(AudioFx())
        self._fx = AudioFx()
        self._chain = effects.build_chain(self._fx)
        self._lock = threading.Lock()
        self._pos = 0.0                  # position when paused
        self._sample = 0                 # next sample the sound card will ask for
        self._anchor = (0.0, 0.0)        # (clock time, position) while playing
        self._stream = None
        self._peak = 0.0
        self.recent = np.zeros(4096, np.float32)      # what was just played, for the meters
        self._worker: _Stretcher | None = None
        self._debounce = QTimer(self, singleShot=True, interval=250)
        self._debounce.timeout.connect(self._restretch)
        self._tick = QTimer(self, interval=15)
        self._tick.timeout.connect(self._on_tick)

    # --- loading ----------------------------------------------------------
    def load(self, audio: np.ndarray | None, duration: float, fx: AudioFx):
        self.pause()
        self._source = audio
        self.duration = duration
        with self._lock:
            self._buffer, self._rate = audio, 1.0
            self._stretch_key = effects.baked(AudioFx())
        self._pos = 0.0
        self.set_fx(fx)
        self.moved.emit(0.0)

    def set_fx(self, fx: AudioFx):
        self._fx = replace(fx)
        chain = effects.build_chain(self._fx)
        with self._lock:
            self._chain = chain
        if self._wanted_key() != self._stretch_key:
            self._debounce.start()

    def _wanted_key(self):
        return effects.baked(self._fx)

    def _restretch(self):
        if self._worker is not None:      # its result will trigger another look
            return
        if self._source is None:
            self._swap(None, self._fx)
            return
        self.processing.emit(True)
        self._worker = _Stretcher(self._source, replace(self._fx), self)
        self._worker.done.connect(self._stretched)
        self._worker.start()

    def _stretched(self, buffer, fx):
        worker, self._worker = self._worker, None
        worker.wait()
        worker.deleteLater()
        if worker.audio is self._source:
            self._swap(buffer, fx)
        self.processing.emit(False)
        if self._wanted_key() != self._stretch_key:
            self._restretch()

    def _swap(self, buffer, fx):
        t = self.position()
        with self._lock:
            self._buffer = buffer
            self._rate = fx.rate
            self._stretch_key = effects.baked(fx)
            self._sample = int(t / self._rate * RATE)
            self._anchor = (time.perf_counter(), t)
        self._pos = t

    def swap_source(self, audio: np.ndarray | None, duration: float):
        """New sound for the same project, for example after a clip moved. Playback carries on."""
        self._source, self.duration = audio, duration
        if self._wanted_key() == effects.baked(AudioFx()):
            self._swap(audio, self._fx)
        else:
            self._restretch()

    @property
    def ready(self) -> bool:
        """True when pitch and tempo changes have reached what will be played."""
        return not self.waiting and self._worker is None and self._wanted_key() == self._stretch_key

    def around(self, t: float, n: int = 4096) -> np.ndarray:
        """Mono sound just after ``t`` with the effects on, for drawing while paused."""
        with self._lock:
            buf, rate = self._buffer, self._rate
        if buf is None:
            return np.zeros(n, np.float32)
        i = int(t / rate * RATE)
        warm = max(0, i - 4096)
        part = np.ascontiguousarray(buf[:, warm:i + n])
        if part.shape[1] and len(chain := effects.build_chain(self._fx)):
            part = chain(part, RATE)
        out = part.mean(axis=0)[i - warm:]
        return np.pad(out, (0, n - len(out)))

    def finished_sound(self) -> tuple[np.ndarray | None, AudioFx]:
        """The whole track before the live effects, and the effects to put on it."""
        return self._buffer, replace(self._fx)

    # --- transport --------------------------------------------------------
    def position(self) -> float:
        if not self.playing:
            return self._pos
        with self._lock:
            clock, pos = self._anchor
            rate = self._rate
        return min(self.duration, max(0.0, pos + (time.perf_counter() - clock) * rate))

    def seek(self, t: float):
        t = min(max(0.0, t), self.duration)
        with self._lock:
            self._pos = t
            self._sample = int(t / self._rate * RATE)
            self._anchor = (time.perf_counter(), t)
            self._chain.reset()
        self.moved.emit(t)

    def toggle(self):
        self.pause() if self.playing else self.play()

    def play(self):
        if self.playing or not self.duration:
            return
        if self._pos >= self.duration - 0.02:
            self._pos = 0.0
        self.seek(self._pos)
        self.playing = True
        if sd is not None and self._buffer is not None:
            for device in dict.fromkeys((self.device, None)):       # headphones may have been unplugged
                try:
                    self._stream = sd.OutputStream(samplerate=RATE, channels=2, dtype="float32", device=device,
                                                   blocksize=1024, latency="high", callback=self._fill)
                    self._stream.start()
                    break
                except Exception:   # no sound card: keep going on the wall clock
                    self._stream = None
        self._tick.start()
        self.playing_changed.emit(True)

    def pause(self):
        if not self.playing:
            return
        self._pos = self.position()
        self.playing = False
        self._tick.stop()
        if self._stream is not None:
            self._stream.abort()
            self._stream.close()
            self._stream = None
        self.playing_changed.emit(False)
        self.moved.emit(self._pos)

    def close(self):
        self.pause()
        self._debounce.stop()
        self._source = None
        if self._worker is not None:
            self._worker.wait()

    def _fill(self, out, frames, info, status):
        """Runs on the sound card's thread."""
        with self._lock:
            buf, i, chain = self._buffer, self._sample, self._chain
            self._sample += frames
            block = np.zeros((2, frames), np.float32)
            if buf is not None and i < buf.shape[1]:
                part = buf[:, i:i + frames]
                block[:, :part.shape[1]] = part
            if len(chain):
                block = chain(block, RATE, reset=False)
                if block.shape[1] < frames:   # some plugins warm up with a short block
                    block = np.pad(block, ((0, 0), (frames - block.shape[1], 0)))
            delay = max(0.0, info.outputBufferDacTime - info.currentTime)
            self._anchor = (time.perf_counter() + delay, i / RATE * self._rate)
        block = np.clip(block * self.volume, -1, 1)
        self._peak = float(np.abs(block).max())
        mono = block.mean(axis=0)
        self.recent = np.concatenate([self.recent[len(mono):], mono])[-4096:]
        out[:] = block.T

    def _on_tick(self):
        t = self.position()
        if self.loop and t >= self.loop[1]:
            self.seek(self.loop[0])
            return
        if t >= self.duration:
            self.pause()
            return
        self.level.emit(self._peak)
        self.moved.emit(t)
