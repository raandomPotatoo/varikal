"""Drawn instruments: the colour curve with its histogram, and the sound scope."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QVBoxLayout, QWidget

from ..media import effects
from ..media.audio import RATE
from ..media.grade import spline
from . import soft, theme
from .widgets import Segmented

CHANNELS = {"rgb": "All", "r": "Red", "g": "Green", "b": "Blue"}
INK = {"rgb": ("#6A4FCB", "#B3A3FF"), "r": ("#D2374A", "#FF7D8A"), "g": ("#1F8A5B", "#5FD69D"), "b": ("#2F6FD0", "#7FB2FF")}


def ink(channel: str) -> str:
    return INK[channel][theme.dark]


def _small(p: QPainter):
    f = QFont(theme.UI_FONT)
    f.setPixelSize(10)
    p.setFont(f)
    p.setPen(QColor(theme.MUTED))


class CurveEditor(QWidget):
    """Click to add a point, drag to bend, double-click a point to remove it."""

    changed = Signal(dict, str)          # all curves, and an id shared by one drag
    GRAB = 11

    def __init__(self):
        super().__init__()
        self.curves = {c: [[0.0, 0.0], [1.0, 1.0]] for c in CHANNELS}
        self.channel = "rgb"
        self.histogram: np.ndarray | None = None        # 3 x 64, each row up to 1
        self._drag: int | None = None
        self._visit = ""
        self.setMinimumHeight(210)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Colour curve")
        self.setToolTip("Dark parts of the picture are on the left, bright parts on the right.\n"
                        "Click to add a point and drag it up to brighten or down to darken.\n"
                        "Double-click a point to remove it.")

    def _box(self) -> QRectF:
        return QRectF(self.rect()).adjusted(12, 12, -12, -12)

    def _at(self, pt) -> QPointF:
        b = self._box()
        return QPointF(b.left() + pt[0] * b.width(), b.bottom() - pt[1] * b.height())

    def set(self, curves: dict):
        self.curves = {k: [list(p) for p in v] for k, v in curves.items()}
        self.update()

    def set_channel(self, channel: str):
        self.channel = channel
        self.update()

    def set_picture(self, img: QImage):
        """Count how many pixels there are at each level."""
        if img.isNull():
            return
        s = img.scaled(160, 160, Qt.AspectRatioMode.KeepAspectRatio).convertToFormat(QImage.Format.Format_RGB32)
        a = np.frombuffer(s.constBits(), np.uint8).reshape(s.height(), s.bytesPerLine() // 4, 4)[:, :s.width()]
        h = np.array([np.bincount(a[..., c].ravel() >> 2, minlength=64) for c in (2, 1, 0)], float)
        # A square root and a high percentile keep one spike from flattening the rest.
        h = np.sqrt(h)
        self.histogram = np.clip(h / max(1.0, np.percentile(h, 98)), 0, 1)
        self.update()

    def paintEvent(self, _):
        p, b = QPainter(self), self._box()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        soft.inset(p, QRectF(self.rect()).adjusted(2, 2, -2, -2), 14, 4)
        p.setPen(QPen(QColor(theme.LINE), 1))
        for i in (1, 2, 3):
            p.drawLine(QPointF(b.left() + b.width() * i / 4, b.top()), QPointF(b.left() + b.width() * i / 4, b.bottom()))
            p.drawLine(QPointF(b.left(), b.top() + b.height() * i / 4), QPointF(b.right(), b.top() + b.height() * i / 4))
        if self.histogram is not None:
            for row, c in zip(self.histogram, "rgb"):
                if self.channel not in ("rgb", c):
                    continue
                path = QPainterPath(b.bottomLeft())
                for i, v in enumerate(row):
                    path.lineTo(b.left() + b.width() * i / 63, b.bottom() - v * b.height() * 0.8)
                path.lineTo(b.bottomRight())
                p.fillPath(path, theme.alpha(ink(c), 60))
        p.setPen(QPen(QColor(theme.FAINT), 1, Qt.PenStyle.DashLine))
        p.drawLine(b.bottomLeft(), b.topRight())
        xs = np.linspace(0, 1, 97)
        ys = np.clip(spline(self.curves[self.channel], xs), 0, 1)
        p.setPen(QPen(QColor(ink(self.channel)), 2.4))
        p.drawPolyline(QPolygonF([self._at(q) for q in zip(xs, ys)]))
        for i, pt in enumerate(self.curves[self.channel]):
            c = self._at(pt)
            soft.raised(p, QRectF(c.x() - 7, c.y() - 7, 14, 14), 7, 1.5, theme.KNOB, theme.KNOB_LOW)
            p.setBrush(QColor(ink(self.channel)))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(c, 4.5 if i == self._drag else 3, 4.5 if i == self._drag else 3)
        if self.hasFocus():
            soft.focus(p, QRectF(self.rect()).adjusted(2, 2, -2, -2), 14)

    def _near(self, pos: QPointF) -> int | None:
        d = [(abs(self._at(q).x() - pos.x()) + abs(self._at(q).y() - pos.y()), i) for i, q in enumerate(self.curves[self.channel])]
        best = min(d)
        return best[1] if best[0] < self.GRAB * 1.6 else None

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self._visit = str(e.timestamp())
        pts, b = self.curves[self.channel], self._box()
        i = self._near(e.position())
        if i is None and len(pts) < 12:
            x = min(0.99, max(0.01, (e.position().x() - b.left()) / b.width()))
            y = min(1.0, max(0.0, (b.bottom() - e.position().y()) / b.height()))
            pts.append([x, y])
            pts.sort()
            i = pts.index([x, y])
            self._send()
        self._drag = i
        self.update()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            self.setCursor(Qt.CursorShape.OpenHandCursor if self._near(e.position()) is not None else Qt.CursorShape.CrossCursor)
            return
        pts, b, i = self.curves[self.channel], self._box(), self._drag
        lo = pts[i - 1][0] + 0.02 if i else 0.0
        hi = pts[i + 1][0] - 0.02 if i < len(pts) - 1 else 1.0
        x = pts[i][0] if i in (0, len(pts) - 1) else (e.position().x() - b.left()) / b.width()
        pts[i] = [round(min(hi, max(lo, x)), 4), round(min(1.0, max(0.0, (b.bottom() - e.position().y()) / b.height())), 4)]
        self._send()

    def mouseReleaseEvent(self, _):
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, e):
        i, pts = self._near(e.position()), self.curves[self.channel]
        if i not in (None, 0, len(pts) - 1):
            del pts[i]
            self._drag = None
            self._send()

    def _send(self):
        self.update()
        self.changed.emit({k: [list(p) for p in v] for k, v in self.curves.items()}, self._visit)

    def sizeHint(self):
        return QSize(280, 210)


class _Counter(QThread):
    """Counts how much of the finished song sits at each level."""

    done = Signal(object, float)

    def __init__(self, sound, fx, parent=None):
        super().__init__(parent)
        self.sound, self.fx = sound, fx

    def run(self):
        chain = effects.build_chain(self.fx)
        out = chain(self.sound, RATE) if len(chain) else self.sound
        step = RATE // 50
        n = out.shape[1] // step
        if not n:
            return
        cut = np.abs(out[:, :n * step]).max(axis=0).reshape(n, step)
        db = 20 * np.log10(np.maximum(cut.max(axis=1), 1e-6))
        self.done.emit(np.histogram(np.clip(db, -59.9, -0.01), bins=30, range=(-60, 0))[0] / n, float(db.max()))


class SoundScope(QWidget):
    """Waveform, spectrum or level histogram of what is being heard, effects included."""

    BANDS = np.geomspace(50, 16000, 37)

    def __init__(self, player):
        super().__init__()
        self.player = player
        self.mode = Segmented({"wave": "Waveform", "spectrum": "Spectrum", "histogram": "Histogram"}, {
            "wave": "The shape of the sound at this moment.\nIf the tops look cut flat, it is too loud.",
            "spectrum": "How much low, middle and high sound there is right now.\nBass is on the left, hiss on the right.",
            "histogram": "How much of the whole song sits at each loudness.\nBunched to the right means loud and even; spread out means lively."})
        self.mode.set("wave")
        self.mode.changed.connect(self._changed)
        self.plot = _Plot(self)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        col.addWidget(self.mode)
        col.addWidget(self.plot)
        self.share: np.ndarray | None = None
        self.top = -60.0
        self._levels = np.zeros(len(self.BANDS) - 1)
        self._worker: _Counter | None = None
        self._stale = True
        self._wait = QTimer(self, singleShot=True, interval=350)
        self._wait.timeout.connect(self._count)
        self._last = 0.0

    def _changed(self, _):
        self.sound_changed()
        self.plot.update()

    def sound_changed(self):
        """The mix or an effect changed, so the histogram must be counted again."""
        self._stale = True
        if self.isVisible() and self.mode.value() == "histogram":
            self._wait.start()
        self.tick()

    def showEvent(self, e):
        super().showEvent(e)
        self.sound_changed()

    def tick(self):
        if self.isVisible():
            self.plot.update()

    def _count(self):
        if self._worker is not None:
            self._wait.start()
            return
        sound, fx = self.player.finished_sound()
        if sound is None or not self._stale:
            return
        self._stale = False
        self._worker = _Counter(sound, fx, self)
        self._worker.done.connect(self._counted)
        self._worker.finished.connect(self._over)
        self._worker.start()

    def _counted(self, share, top):
        self.share, self.top = share, top
        self.plot.update()

    def _over(self):
        self._worker = None

    def close_down(self):
        if self._worker is not None:
            self._worker.wait()

    def samples(self) -> np.ndarray:
        pl = self.player
        return pl.recent if pl.playing else pl.around(pl.position())

    def spectrum(self, x: np.ndarray) -> np.ndarray:
        power = np.abs(np.fft.rfft(x * np.hanning(len(x)))) / (len(x) / 4)
        at = np.clip((self.BANDS / (RATE / len(x))).astype(int), 1, len(power) - 1)
        top = np.array([power[a:max(a + 1, b)].max() for a, b in zip(at[:-1], at[1:])])
        now = np.clip((20 * np.log10(np.maximum(top, 1e-6)) + 72) / 72, 0, 1)
        # Bars rise at once and fall slowly, which is easier on the eye.
        self._levels = np.maximum(now, self._levels * 0.86) if self.player.playing else now
        return self._levels


class _Plot(QWidget):
    def __init__(self, scope: SoundScope):
        super().__init__()
        self.scope = scope
        self.setFixedHeight(118)
        self.setAccessibleName("Sound display")

    def paintEvent(self, _):
        p, s = QPainter(self), self.scope
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        soft.inset(p, QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 3)
        b = QRectF(self.rect()).adjusted(12, 8, -12, -20)
        self.setToolTip(self.scope.mode._buttons[s.mode.value()].toolTip())
        getattr(self, "_" + s.mode.value())(p, b)

    def _marks(self, p, b, marks):
        _small(p)
        for x, text in marks:
            w = 60
            left = min(max(b.left(), b.left() + x * b.width() - w / 2), b.right() - w)
            how = Qt.AlignmentFlag.AlignLeft if left == b.left() else Qt.AlignmentFlag.AlignRight if left == b.right() - w else Qt.AlignmentFlag.AlignHCenter
            p.drawText(QRectF(left, b.bottom() + 3, w, 14), how, text)

    def _wave(self, p, b):
        x = self.scope.samples()
        # Start where the wave crosses upwards, so a steady note stands still.
        n = len(x) // 2
        rise = np.flatnonzero((x[:n - 1] <= 0) & (x[1:n] > 0))
        x = x[rise[0]:rise[0] + n] if len(rise) else x[:n]
        mid = b.center().y()
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.drawLine(QPointF(b.left(), mid), QPointF(b.right(), mid))
        k = max(1, len(x) // 400)
        y = np.clip(x[::k], -1, 1)
        p.setPen(QPen(soft.fill(b, "violet"), 1.8))
        p.drawPolyline(QPolygonF([QPointF(b.left() + b.width() * i / max(1, len(y) - 1), mid - float(v) * b.height() / 2)
                                  for i, v in enumerate(y)]))
        self._marks(p, b, [(0, "now"), (1, f"{1000 * n / RATE:.0f} ms later" if not self.scope.player.playing else "")])

    def _spectrum(self, p, b):
        levels = self.scope.spectrum(self.scope.samples())
        w = b.width() / len(levels)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(soft.fill(b, "blue"))
        for i, v in enumerate(levels):
            if v > 0.01:
                p.drawRoundedRect(QRectF(b.left() + i * w + 1, b.bottom() - v * b.height(), w - 2, v * b.height()), 2, 2)
        span = np.log(self.scope.BANDS[-1] / self.scope.BANDS[0])
        self._marks(p, b, [(np.log(f / self.scope.BANDS[0]) / span, t) for f, t in ((50, "50 Hz"), (250, "250"), (1000, "1 kHz"), (4000, "4 kHz"), (16000, "16 kHz"))])

    def _histogram(self, p, b):
        share = self.scope.share
        if share is None:
            _small(p)
            p.drawText(b, Qt.AlignmentFlag.AlignCenter, "Counting…" if self.scope.player.duration else "Open a video first")
        else:
            w, top = b.width() / len(share), max(float(share.max()), 1e-6)
            p.setPen(Qt.PenStyle.NoPen)
            for i, v in enumerate(share):
                h = v / top * b.height()
                if h > 0.5:
                    p.setBrush(soft.fill(b, "pink" if i == len(share) - 1 and self.scope.top > -0.1 else "violet"))
                    p.drawRoundedRect(QRectF(b.left() + i * w + 1, b.bottom() - h, w - 2, h), 2, 2)
        self._marks(p, b, [(0, "−60 dB"), (1 / 3, "−40"), (2 / 3, "−20"), (1, "loudest")])
