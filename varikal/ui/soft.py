"""Soft raised and pressed surfaces.

Light falls from the top left: raised things throw a blue-grey shadow to the
bottom right and a white one to the top left, and pressed things hold the same
pair inside. Shadows are rendered once per corner shape and stretched to fit.
"""

from __future__ import annotations

from functools import lru_cache
from math import ceil

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap

from . import theme


def _box(a: np.ndarray, r: int) -> np.ndarray:
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
        n = c.shape[axis]
        a = (np.take(c, range(2 * r + 1, n), axis) - np.take(c, range(0, n - 2 * r - 1), axis)) / (2 * r + 1)
    return a


def _blur(a: np.ndarray, r: float) -> np.ndarray:
    r = max(1, round(r))
    return _box(_box(_box(a, r), r), r)


def _mask(w: int, h: int, rect: QRectF, radius: float) -> np.ndarray:
    im = QImage(w, h, QImage.Format.Format_RGBA8888)
    im.fill(0)
    p = QPainter(im)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("white"))
    p.drawRoundedRect(rect, radius, radius)
    p.end()
    return np.frombuffer(im.constBits(), np.uint8).reshape(h, im.bytesPerLine())[:, 3:4 * w:4].astype(np.float32) / 255


def _layer(dark: np.ndarray, light: np.ndarray, colour: str, shine: str) -> QImage:
    """Shade under shine, as one premultiplied picture."""
    h, w = dark.shape
    d, s = QColor(colour), QColor(shine)
    out = np.zeros((h, w, 4), np.float32)
    for i, (a, b) in enumerate(((d.red(), s.red()), (d.green(), s.green()), (d.blue(), s.blue()))):
        out[..., i] = a * dark * (1 - light) + b * light
    out[..., 3] = 255 * (dark * (1 - light) + light)
    data = np.ascontiguousarray(np.clip(out + 0.5, 0, 255).astype(np.uint8))
    return QImage(data.data, w, h, w * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()


def _shift(a: np.ndarray, n: int, fill: float) -> np.ndarray:
    out = np.full_like(a, fill)
    if n > 0:
        out[n:, n:] = a[:-n, :-n]
    elif n < 0:
        out[:n, :n] = a[-n:, -n:]
    else:
        out = a
    return out


@lru_cache(maxsize=400)
def _tile(kind: str, w: int, h: int, radius: int, depth: float, colour: str, shine: str, ratio: float) -> QPixmap:
    pad = 0 if kind == "in" else ceil(depth * 3)
    W, H = round((w + 2 * pad) * ratio), round((h + 2 * pad) * ratio)
    shape = _mask(W, H, QRectF(pad * ratio, pad * ratio, w * ratio, h * ratio), radius * ratio)
    off, soft = max(1, round(depth * 0.7 * ratio)), depth * 0.55 * ratio
    if kind == "in":
        # Work on a larger field so the edges of the picture count as outside.
        big = np.pad(1 - shape, 2 * off + 4, constant_values=1.0)
        cut = slice(2 * off + 4, -(2 * off + 4))
        dark = _blur(_shift(big, off, 1), soft)[cut, cut] * shape * 0.75
        light = _blur(_shift(big, -off, 1), soft)[cut, cut] * shape * 0.85
    elif kind == "glow":
        down = np.roll(shape, off, axis=0)
        dark, light = _blur(down, soft * 1.3) * 0.55, np.zeros_like(shape)
    else:
        dark = _blur(_shift(shape, off, 0), soft) * 0.55
        light = _blur(_shift(shape, -off, 0), soft) * 0.95
    if kind != "glow":
        dark, light = np.minimum(dark * theme.SHADE_BY, 1), light * theme.SHINE_BY
    px = QPixmap.fromImage(_layer(dark, light, colour, shine))
    px.setDevicePixelRatio(1.0)
    return px


def _spread(p: QPainter, kind: str, r: QRectF, radius: float, depth: float, colour: str = ""):
    """Draw a tile over ``r``, stretching only its middle row and column."""
    if r.width() < 2 or r.height() < 2:
        return
    ratio = p.device().devicePixelRatioF()
    radius = min(radius, r.width() / 2, r.height() / 2)
    most = 2 * ceil(radius + depth * 3) + 2
    w, h = min(round(r.width()), most), min(round(r.height()), most)
    px = _tile(kind, w, h, round(radius), depth, colour or theme.SHADE, theme.SHINE, ratio)
    pad = 0 if kind == "in" else ceil(depth * 3)

    def cuts(size: int, start: float, length: float):
        a = (size - 1) // 2
        src = (0, a, a + 1, size)
        lo, hi = start, start + length
        return src, (lo, lo + a / ratio, hi - (size - a - 1) / ratio, hi)

    sx, dx = cuts(px.width(), r.left() - pad, r.width() + 2 * pad)
    sy, dy = cuts(px.height(), r.top() - pad, r.height() + 2 * pad)
    for i in range(3):
        for j in range(3):
            if dx[i + 1] > dx[i] and dy[j + 1] > dy[j]:
                p.drawPixmap(QRectF(dx[i], dy[j], dx[i + 1] - dx[i], dy[j + 1] - dy[j]), px,
                             QRectF(sx[i], sy[j], sx[i + 1] - sx[i], sy[j + 1] - sy[j]))


def fill(r: QRectF, hue: str, vertical: bool = False) -> QLinearGradient:
    g = QLinearGradient(r.topLeft(), r.bottomLeft() if vertical else r.topRight())
    a, b = theme.HUES[hue]
    g.setColorAt(0, QColor(a))
    g.setColorAt(1, QColor(b))
    return g


def raised(p: QPainter, r: QRectF, radius: float = 12, depth: float = 4, top: str = "", bottom: str = ""):
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    r = QRectF(r.toAlignedRect())
    _spread(p, "out", r, radius, depth)
    g = QLinearGradient(r.topLeft(), r.bottomRight())
    g.setColorAt(0, QColor(top or theme.TOP))
    g.setColorAt(1, QColor(bottom or theme.BOTTOM))
    p.setBrush(g)
    p.setPen(QPen(QColor(theme.RIM), 1))
    p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    p.restore()


def inset(p: QPainter, r: QRectF, radius: float = 10, depth: float = 3, colour: str = ""):
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    r = QRectF(r.toAlignedRect())
    p.setBrush(QColor(colour or theme.WELL))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(r, radius, radius)
    _spread(p, "in", r, radius, depth)
    p.restore()


def lit(p: QPainter, r: QRectF, hue: str = "violet", radius: float = 6, depth: float = 4, vertical: bool = False):
    """A coloured bar with its glow."""
    p.save()
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    radius = min(radius, r.width() / 2, r.height() / 2)
    if depth:
        _spread(p, "glow", QRectF(r.toAlignedRect()), radius, depth, theme.HUES[hue][1])
    p.setBrush(fill(r, hue, vertical))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(r, radius, radius)
    p.restore()


def focus(p: QPainter, r: QRectF, radius: float):
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(QPen(QColor(theme.ACCENT), 1.6))
    p.drawRoundedRect(r.adjusted(0.8, 0.8, -0.8, -0.8), radius, radius)
    p.restore()


def rounded(r: QRectF, radius: float) -> QPainterPath:
    path = QPainterPath()
    path.addRoundedRect(r, radius, radius)
    return path


def ring(p: QPainter, centre: QPointF, radius: float, width: float, share: float, hue: str = "violet"):
    box = QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
    p.save()
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(QPen(fill(box, hue), width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    p.drawArc(box, 90 * 16, round(-min(1.0, max(0.0, share)) * 360 * 16))
    p.restore()
