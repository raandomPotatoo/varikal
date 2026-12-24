"""Record a microphone in step with the video that is playing."""

from __future__ import annotations

import queue
import sys
import threading
import time
from pathlib import Path

import numpy as np
import soundfile as sf

try:
    import sounddevice as sd
except (ImportError, OSError):      # PortAudio missing
    sd = None


class RecordError(RuntimeError):
    pass


def microphones() -> list[tuple[int, str]]:
    """(device number, name) of each input, the system's default first."""
    return _devices("input")


def headphones() -> list[tuple[int, str]]:
    """(device number, name) of everything that can play sound, the system's default first."""
    return _devices("output")


def _devices(way: str) -> list[tuple[int, str]]:
    if sd is None:
        return []
    try:
        # Opening the list again is what makes a microphone plugged in later show up.
        devices, apis = sd.query_devices(), sd.query_hostapis()
    except Exception:
        return []
    if not apis:
        return []
    api = sd.default.hostapi if 0 <= sd.default.hostapi < len(apis) else 0
    first = apis[api][f"default_{way}_device"]
    full = [d["name"] for d in devices if d[f"max_{way}_channels"] > 0]
    out = []
    for i in apis[api]["devices"]:
        d = devices[i]
        if d[f"max_{way}_channels"] > 0:
            # Windows cuts names to 31 letters in one list but not in the others.
            name = max((n for n in full if n.startswith(d["name"])), key=len, default=d["name"])
            out.append((i, name.replace("\n", " ").replace("\r", "")))
    return sorted(out, key=lambda m: m[0] != first)


def refresh():
    """Look for microphones that were plugged in since the app started. Not while sound is playing."""
    if sd is not None:
        try:
            sd._terminate()
            sd._initialize()
        except Exception:
            pass


class Recorder:
    """Writes to disk while recording, so a long take needs no memory and survives a crash."""

    def __init__(self, path: str | Path, device: int | None = None, waiting: bool = False):
        if sd is None:
            raise RecordError("Sound recording is not available on this computer.")
        self.path = Path(path)
        self.waiting = waiting       # only show the level until ``release``
        self.level = 0.0             # loudest sample lately, 0..1
        self.clipped = False
        self.began: float | None = None      # time.perf_counter() at the first sample
        self.samples = 0
        self.error = ""
        self._queue: queue.Queue = queue.Queue()
        try:
            info = sd.query_devices(device, "input")
            self.rate = int(info["default_samplerate"] or 48000)
            self.channels = min(2, int(info["max_input_channels"]))
            self._stream = sd.InputStream(device=device, samplerate=self.rate, channels=self.channels,
                                          dtype="float32", callback=self._take)
        except Exception as e:
            hint = (" Check that Windows lets desktop apps use the microphone: Settings, Privacy & security, Microphone."
                    if sys.platform == "win32" else "")
            raise RecordError(f"The microphone could not be opened. ({str(e).splitlines()[0]}){hint}") from e
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = sf.SoundFile(self.path, "w", self.rate, self.channels, subtype="PCM_24")
        self._writer = threading.Thread(target=self._write, daemon=True)

    def start(self):
        self._writer.start()
        try:
            self._stream.start()
        except Exception as e:
            self._queue.put(None)
            self._writer.join()
            self._file.close()
            self.path.unlink(missing_ok=True)
            raise RecordError(f"The microphone could not be started. ({str(e).splitlines()[0]})") from e

    def _take(self, data, frames, info, status):
        """Runs on the sound card's thread, so it only copies."""
        peak = float(np.abs(data).max()) if len(data) else 0.0
        self.level = max(peak, self.level * 0.8)
        if self.waiting:
            return
        if self.began is None:
            # The first sample was picked up a little before this call.
            late = info.currentTime - info.inputBufferAdcTime
            self.began = time.perf_counter() - (late if 0 < late < 1 else frames / self.rate)
        self.clipped = self.clipped or peak >= 0.999
        self._queue.put(data.copy())

    def _write(self):
        while (block := self._queue.get()) is not None:
            if not self.error:
                try:
                    self._file.write(block)
                    self.samples += len(block)
                except Exception as e:          # most likely a full disk
                    self.error = str(e)

    def release(self):
        """Start keeping what is heard."""
        self.waiting = False

    @property
    def seconds(self) -> float:
        return self.samples / self.rate

    def stop(self) -> float:
        """Finish the file and return its length in seconds."""
        self._stream.stop()
        self._stream.close()
        self._queue.put(None)
        self._writer.join()
        self._file.close()
        return self.seconds
