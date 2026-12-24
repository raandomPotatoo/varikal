"""Decode video frames for the preview and thumbnails for the timeline."""

from __future__ import annotations

import threading
from dataclasses import replace

import av
from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QImage, QTransform

from ..core.model import Grade
from .grade import Grader
from .pieces import info_of
from .probe import MediaInfo

_MATRIX = {"bt709": "ITU709", "bt601": "ITU601", "bt2020": "BT2020"}


def to_qimage(frame: av.VideoFrame, info: MediaInfo, long_side: int, grader: Grader | None = None,
              grade: Grade | None = None) -> QImage:
    scale = min(1.0, long_side / max(frame.width, frame.height))
    w, h = max(2, round(frame.width * scale)), max(2, round(frame.height * scale))
    # 32-bit rows need no padding, so the buffer maps straight onto a QImage.
    small = frame.reformat(width=w, height=h, format="bgra", src_colorspace=_MATRIX[info.matrix],
                           src_color_range="JPEG" if info.full_range else "MPEG",
                           dst_color_range="JPEG")
    if grader and grade:
        small = grader.apply(small, grade)
    arr = small.to_ndarray()
    img = QImage(arr.tobytes(), w, h, w * 4, QImage.Format.Format_RGB32).copy()
    if info.rotation:
        img = img.transformed(QTransform().rotate(-info.rotation))
    return img


class FrameReader:
    """Random and sequential access to frames by time."""

    def __init__(self, info: MediaInfo, long_side: int, threads: bool = True):
        self.info, self.long_side = info, long_side
        self._c = av.open(info.path)
        self._s = self._c.streams.video[0]
        if threads:
            self._s.codec_context.thread_type = "AUTO"
        self._zero = (self._c.start_time or 0) / av.time_base
        self._frames = None
        self._current: av.VideoFrame | None = None
        self._next: av.VideoFrame | None = None

    def close(self):
        self._frames = None
        self._c.close()

    def _time(self, f) -> float:
        return float(f.time or 0) - self._zero

    def _seek(self, t: float):
        ts = int(max(0.0, t + self._zero) / self._s.time_base)
        self._c.seek(ts, stream=self._s, backward=True)
        self._frames = self._c.decode(self._s)
        self._current, self._next = None, next(self._frames, None)

    def frame_at(self, t: float, abandon=lambda: False) -> av.VideoFrame | None:
        """The frame on screen at ``t``. Stops early once ``abandon()`` is true."""
        if self.info.still:
            if self._current is None:
                self._current = next(self._c.decode(self._s), None)
            return self._current
        half = 0.25 / max(1.0, self.info.fps)
        t += half
        behind = self._current is not None and t < self._time(self._current)
        ahead = self._current is not None and t > self._time(self._current) + 1.5
        if self._frames is None or self._current is None or behind or ahead:
            self._seek(t)
        while self._next is not None and (self._current is None or self._time(self._next) <= t):
            self._current, self._next = self._next, next(self._frames, None)
            if abandon():
                break
        return self._current

    def image_at(self, t: float, abandon=lambda: False) -> QImage | None:
        f = self.frame_at(t, abandon)
        return to_qimage(f, self.info, self.long_side) if f is not None else None


class PreviewReader(QThread):
    """Serves the newest requested frame, skipping requests it is too late for."""

    ready = Signal(QImage, float)
    failed = Signal(str)

    def __init__(self, long_side: int = 1280, parent=None):
        super().__init__(parent)
        self.long_side = long_side
        self._cond = threading.Condition()
        self._want: tuple[str, float] | None = None     # file, and seconds into it
        self._stop = False
        self._grade = Grade()
        self._again = False         # draw the same frame once more, with a new grade

    def set_grade(self, grade: Grade, path: str = "", t: float = 0.0):
        with self._cond:
            self._grade, self._again = replace(grade), True
            if path:
                self._want = path, t
            self._cond.notify()

    def request(self, path: str, t: float):
        with self._cond:
            self._want = path, t
            self._cond.notify()

    def stop(self):
        with self._cond:
            self._stop = True
            self._cond.notify()
        self.wait()

    def run(self):
        readers: dict[str, FrameReader] = {}        # the few files used last stay open
        last, grader = None, Grader()
        while True:
            with self._cond:
                while self._want is None and not self._stop:
                    self._cond.wait()
                if self._stop:
                    break
                (path, t), self._want = self._want, None
                grade, again, self._again = self._grade, self._again, False
            try:
                reader = readers.pop(path, None) or FrameReader(info_of(path), self.long_side)
                readers[path] = reader
                while len(readers) > 3:
                    readers.pop(next(iter(readers))).close()

                def newer() -> bool:
                    """While scrubbing, show something as soon as a newer jump arrives."""
                    want = self._want
                    return self._stop or (want is not None and (want[0] != path or abs(want[1] - t) > 0.25))   # noqa: B023

                frame = reader.frame_at(t, newer)
                if frame is not None and (again or (path, frame.pts) != last):
                    last = path, frame.pts
                    self.ready.emit(to_qimage(frame, reader.info, self.long_side, grader, grade), t)
            except Exception as e:  # a damaged frame should not end the preview
                last = None
                if path in readers:
                    readers.pop(path).close()
                self.failed.emit(str(e))
        for reader in readers.values():
            reader.close()


class ThumbnailMaker(QThread):
    """Fills in timeline thumbnails, coarse first so the strip appears quickly."""

    ready = Signal(str, int, QImage)       # file, number, picture

    def __init__(self, info: MediaInfo, count: int, height: int = 96, parent=None):
        super().__init__(parent)
        self.info, self.count, self.height = info, count, height
        self._stop = False

    def stop(self):
        self._stop = True
        self.wait()

    def run(self):
        aspect = max(self.info.width, self.info.height) / max(1, self.info.height)
        try:
            reader = FrameReader(self.info, round(self.height * aspect), threads=False)
        except Exception:
            return
        done = set()
        for step in (8, 4, 2, 1):
            for i in range(0, self.count, step):
                if self._stop:
                    reader.close()
                    return
                if i in done:
                    continue
                done.add(i)
                try:
                    img = reader.image_at((i + 0.5) * self.info.duration / self.count)
                except Exception:
                    continue
                if img is not None:
                    self.ready.emit(self.info.path, i, img)
        reader.close()
