"""Draws the app icon: three lyric lines, the middle one partly sung. Run after changing it."""

import os
import struct
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QBuffer, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath

app = QGuiApplication(sys.argv)
ASSETS = Path(__file__).resolve().parent.parent / "varikal" / "assets"


def draw(n: int) -> QImage:
    img = QImage(n, n, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(n / 256, n / 256)
    p.setPen(Qt.PenStyle.NoPen)
    small = n <= 24
    tile = QRectF(4, 4, 248, 248) if small else QRectF(12, 10, 232, 232)
    if n >= 48:
        for i in range(6, 0, -1):
            p.setBrush(QColor(40, 30, 90, 12))
            p.drawRoundedRect(tile.adjusted(-i, 2, i, i + 4), 58 + i, 58 + i)
    g = QLinearGradient(tile.topLeft(), tile.bottomRight())
    g.setColorAt(0, QColor("#6A83F2"))
    g.setColorAt(0.55, QColor("#7A5BE0"))
    g.setColorAt(1, QColor("#A24BC9"))
    p.setBrush(g)
    p.drawRoundedRect(tile, 58, 58)
    if n >= 32:         # light from the top left, like the rest of the app
        shine = QLinearGradient(tile.topLeft(), tile.center())
        shine.setColorAt(0, QColor(255, 255, 255, 70))
        shine.setColorAt(1, QColor(255, 255, 255, 0))
        p.setBrush(shine)
        p.drawRoundedRect(tile, 58, 58)
    h = 34 if small else 28
    rows = [(72, 66, 112), (128, 48, 160), (184, 80, 96)]
    for i, (y, x, w) in enumerate(rows):
        r = QRectF(x, y - h / 2, w, h)
        path = QPainterPath()
        path.addRoundedRect(r, h / 2, h / 2)
        p.setBrush(QColor(255, 255, 255, 255 if i == 1 else 175))
        p.drawPath(path)
        if i == 1:
            p.save()
            p.setClipRect(QRectF(x, y - h, w * 0.58, 2 * h))
            p.setBrush(QColor("#FFC83D"))
            p.drawPath(path)
            p.restore()
    p.end()
    return img


def png(img: QImage) -> bytes:
    b = QBuffer()
    b.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(b, "PNG")
    return bytes(b.data())


draw(512).save(str(ASSETS / "icon.png"))
sizes = (16, 20, 24, 32, 40, 48, 64, 128, 256)
data = [png(draw(n)) for n in sizes]
head, at = struct.pack("<HHH", 0, 1, len(sizes)), 6 + 16 * len(sizes)
for n, d in zip(sizes, data):
    head += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(d), at)
    at += len(d)
(ASSETS / "icon.ico").write_bytes(head + b"".join(data))
