"""Small reusable controls."""

from __future__ import annotations

import math
import re

from PySide6.QtCore import QEvent, QPointF, QRectF, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QButtonGroup, QColorDialog, QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QProgressBar,
                               QPushButton, QScrollArea, QSizePolicy, QSlider, QStyle, QToolBar, QToolButton, QVBoxLayout, QWidget)

from . import soft, theme

LABEL_WIDTH = 96


def label(text: str, role: str = "", wrap: bool = False) -> QLabel:
    w = QLabel(text)
    if role:
        w.setProperty("role", role)
    w.setWordWrap(wrap)
    return w


class SoftButton(QPushButton):
    """``primary`` glows, ``segment`` sits inside a well and rises when chosen, ``choice`` presses in when chosen."""

    def __init__(self, text: str = "", kind: str = "plain"):
        super().__init__(text)
        self.kind = kind
        self.setProperty("primary", kind == "primary")
        self.setProperty("soft", "segment" if kind in ("segment", "choice") else "true")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def minimumSizeHint(self):
        return QSize(self.fontMetrics().horizontalAdvance(self.text()) + (12 if self.kind in ("segment", "choice") else 34), self.sizeHint().height())

    def _body(self) -> QRectF:
        r = QRectF(self.rect())
        return r.adjusted(3, 3, -3, -3) if self.kind in ("segment", "choice") else r.adjusted(7, 5, -7, -8)

    def paintEvent(self, _):
        p = QPainter(self)
        r, on, down, live = self._body(), self.isChecked(), self.isDown(), self.isEnabled()
        ink, radius = theme.TEXT if live else theme.FAINT, 11
        if self.kind == "primary" and live:
            soft.lit(p, r, "violet", radius, 2 if down else 4)
            ink = "#FFFFFF"
            if self.underMouse() and not down:
                p.fillPath(soft.rounded(r, radius), theme.alpha("#FFFFFF", 28))
        elif self.kind == "segment":
            if on:
                soft.raised(p, r, 9, 2, theme.TOP_HOVER, theme.BOTTOM_HOVER)
            ink = theme.ACCENT if on else theme.TEXT if self.underMouse() else theme.MUTED
        elif on or down:
            soft.inset(p, r, radius, 3)
            ink = theme.ACCENT if on else ink
        else:
            hover = self.underMouse() and live
            depth = 2 if self.kind == "choice" else 3
            soft.raised(p, r, radius, depth, *((theme.TOP_HOVER, theme.BOTTOM_HOVER) if hover else ()))
        if self.hasFocus():
            soft.focus(p, r.adjusted(-2, -2, 2, 2), radius + 2)
        if not self.icon().isNull():
            s = self.iconSize()
            state = self.icon().State.On if on else self.icon().State.Off
            p.drawPixmap(QPointF(r.center().x() - s.width() / 2, r.center().y() - s.height() / 2),
                         self.icon().pixmap(s, self.devicePixelRatioF(), self.icon().Mode.Normal, state))
        p.setPen(QColor(ink))
        p.setFont(self.font())
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideRight, int(r.width()) - 4))


def button(text: str, on_click=None, primary: bool = False, tip: str = "") -> QPushButton:
    b = SoftButton(text, "primary" if primary else "plain")
    if tip:
        b.setToolTip(tip)
    if on_click:
        b.clicked.connect(lambda *_: on_click())
    return b


class SoftTool(QToolButton):
    """A raised icon tile that stays pressed in while it is on."""

    def __init__(self, raised: bool):
        super().__init__()
        self.raised = raised
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def sizeHint(self):
        n = self.iconSize().width() + (26 if self.raised else 12)
        return QSize(n, n)

    def paintEvent(self, _):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(5, 4, -5, -6) if self.raised else QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.isDown() or self.isChecked():
            soft.inset(p, r, 10, 3)
        elif self.raised:
            soft.raised(p, r, 10, 3, theme.TOP_HOVER if self.underMouse() else "")
        elif self.underMouse():
            p.fillPath(soft.rounded(r, 8), QColor(theme.HOVER))
        if self.hasFocus():
            soft.focus(p, r.adjusted(-1, -1, 1, 1), 11)
        s, ic = self.iconSize(), self.icon()
        px = ic.pixmap(s, self.devicePixelRatioF(), ic.Mode.Normal if self.isEnabled() else ic.Mode.Disabled,
                       ic.State.On if self.isChecked() else ic.State.Off)
        p.drawPixmap(QPointF(r.center().x() - s.width() / 2, r.center().y() - s.height() / 2), px)


class RingButton(SoftTool):
    """The play button, ringed by how far through the song it is."""

    def __init__(self):
        super().__init__(True)
        self.share = 0.0

    def sizeHint(self):
        return QSize(70, 70)

    def set_share(self, share: float):
        if abs(share - self.share) > 0.0005:
            self.share = share
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        r = QRectF(self.rect()).adjusted(7, 6, -7, -8)
        soft.raised(p, r, r.width() / 2, 4)
        soft.inset(p, r.adjusted(4, 4, -4, -4), r.width() / 2 - 4, 3)
        soft.ring(p, r.center(), r.width() / 2 - 7.5, 6, self.share)
        cap = r.adjusted(12, 12, -12, -12)
        if self.isDown():
            soft.inset(p, cap, cap.width() / 2, 2)
        else:
            soft.raised(p, cap, cap.width() / 2, 2, theme.TOP_HOVER, theme.BOTTOM_HOVER if self.underMouse() else theme.BOTTOM)
        if self.hasFocus():
            soft.focus(p, r, r.width() / 2)
        s = 18
        p.drawPixmap(QPointF(r.center().x() - s / 2, r.center().y() - s / 2), self.icon().pixmap(QSize(s, s), self.devicePixelRatioF()))


def tool(icon: str, tip: str, on_click=None, checkable: bool = False, size: int = 18, raised: bool = False,
         kind=None) -> QToolButton:
    b = kind() if kind else SoftTool(raised)
    theme.dress(b, icon)
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.setCheckable(checkable)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    if on_click:
        b.clicked.connect(lambda *_: on_click())
    return b


class TimeLabel(QWidget):
    """The time now, the whole length and the speed. Every digit has its own place, so nothing moves while it counts."""

    def __init__(self):
        super().__init__()
        self._parts: tuple[str, str, str] = ("", "", "")
        self._short = False
        self.setAccessibleName("Time now")

    def show_time(self, parts: tuple[str, str, str]):
        shape = lambda p: [re.sub(r"\d", "0", x) for x in p]
        resized = shape(parts) != shape(self._parts) or not self.minimumWidth()
        self._parts = parts
        if resized:
            self._fit()
        self.update()

    def text(self) -> str:
        return "".join(self._parts)

    def _advance(self, c: str) -> float:
        m = QFontMetricsF(self.font())
        return max(m.horizontalAdvance(d) for d in "0123456789") if c.isdigit() else m.horizontalAdvance(c)

    def width_of(self, parts) -> int:
        return math.ceil(sum(self._advance(c) for c in "".join(parts))) + 2

    def _fit(self):
        self.setFixedWidth(self.width_of(self._parts))

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._fit()

    def paintEvent(self, _):
        p, x = QPainter(self), 0.0
        for text, colour in zip(self._parts, (theme.TEXT, theme.MUTED, theme.ACCENT)):
            p.setPen(QColor(colour))
            for c in text:
                w = self._advance(c)
                p.drawText(QRectF(x, 0, w, self.height()), Qt.AlignmentFlag.AlignCenter, c)
                x += w


def dress_mark(icon: str, size: int = 18) -> QLabel:
    """A small picture that is only decoration."""
    w = QLabel()
    theme.dress_label(w, icon, size)
    return w


class Card(QWidget):
    """A raised sheet holding one widget."""

    MARGIN = 9

    def __init__(self, child: QWidget, pad: tuple[int, int, int, int] = (6, 4, 6, 6), radius: int = 18):
        super().__init__()
        self.radius = radius
        self._look, self._sheet = None, None
        m = self.MARGIN
        col = QVBoxLayout(self)
        col.setContentsMargins(m + pad[0], m + pad[1], m + pad[2], m + pad[3])
        col.addWidget(child)

    def paintEvent(self, _):
        m = self.MARGIN
        look = (self.size(), self.devicePixelRatioF(), theme.dark)
        if self._look != look:
            # Kept as a picture: Qt repaints the card whenever anything on it moves, such as the playhead.
            self._look, ratio = look, look[1]
            self._sheet = QPixmap(QSize(round(self.width() * ratio), round(self.height() * ratio)))
            self._sheet.setDevicePixelRatio(ratio)
            self._sheet.fill(Qt.GlobalColor.transparent)
            p = QPainter(self._sheet)
            soft.raised(p, QRectF(self.rect()).adjusted(m, m, -m, -m), self.radius, 5, theme.CARD_TOP, theme.CARD_BOTTOM)
            p.end()
        QPainter(self).drawPixmap(0, 0, self._sheet)


class ToolStrip(QToolBar):
    """A toolbar whose groups sit on raised plates."""

    def minimumSizeHint(self):
        """Never hold the window open: names, then the last tools, give way on narrow screens."""
        return QSize(300, super().minimumSizeHint().height())

    def paintEvent(self, _):
        p, box = QPainter(self), QRectF()
        for a in [*self.actions(), None]:
            w = self.widgetForAction(a) if a else None
            if type(w) is QToolButton:
                if w.isVisible():
                    box = box.united(QRectF(w.geometry()))
            elif not box.isNull():
                soft.raised(p, box.adjusted(-6, -4, 6, 4), 15, 4)
                box = QRectF()


class SoftSlider(QSlider):
    """A groove filled with colour, from zero when the range has two sides."""

    def __init__(self, orientation=Qt.Orientation.Horizontal, hue: str = "violet"):
        super().__init__(orientation)
        self.hue = hue
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)

    def _at(self, value: int) -> float:
        return 9 + QStyle.sliderPositionFromValue(self.minimum(), self.maximum(), value, self.width() - 18)

    def paintEvent(self, _):
        p, y = QPainter(self), self.height() / 2
        soft.inset(p, QRectF(2, y - 5, self.width() - 4, 10), 5, 2.5)
        x = self._at(self.value())
        zero = self._at(0) if self.minimum() < 0 < self.maximum() else 4.0
        a, b = min(x, zero), max(x, zero)
        if b - a > 3 and self.isEnabled():
            soft.lit(p, QRectF(a, y - 3, b - a, 6), self.hue, 3, 2.5)
        soft.raised(p, QRectF(x - 8, y - 8, 16, 16), 8, 2, theme.KNOB, theme.KNOB_LOW)
        if self.hasFocus() or self.underMouse():
            soft.focus(p, QRectF(x - 8, y - 8, 16, 16), 8)


class SoftProgress(QProgressBar):
    def __init__(self):
        super().__init__()
        self.setTextVisible(False)
        self.setFixedHeight(18)

    def paintEvent(self, _):
        p, y = QPainter(self), self.height() / 2
        r = QRectF(3, y - 5, self.width() - 6, 10)
        soft.inset(p, r, 5, 2.5)
        share = (self.value() - self.minimum()) / max(1, self.maximum() - self.minimum())
        if share > 0:
            soft.lit(p, QRectF(r.left() + 2, y - 3, max(6.0, (r.width() - 4) * min(1.0, share)), 6), "violet", 3, 3)


class NoScrollSlider(SoftSlider):
    """Ignores the wheel, so scrolling a panel never changes a value by accident."""

    def wheelEvent(self, e):
        e.ignore()


class NoScrollSpin(QDoubleSpinBox):
    def __init__(self):
        super().__init__()
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def wheelEvent(self, e):
        e.ignore()


class SliderRow(QWidget):
    """Label, slider and exact value. Double-click the label to reset."""

    changed = Signal(float)

    def __init__(self, text: str, lo: float, hi: float, step: float = 1.0, suffix: str = "",
                 default: float = 0.0, scale: float = 1.0, tip: str = "",
                 hue: str = "violet"):
        super().__init__()
        self._step, self._scale, self._default = step, scale, default
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        name = label(text, "muted")
        name.setFixedWidth(LABEL_WIDTH)
        self.setToolTip((tip + "\n" if tip else "") + "Double-click the name to reset.")
        name.mouseDoubleClickEvent = lambda e: self._emit(self._default)
        self.slider = NoScrollSlider(hue=hue)
        self.slider.setRange(round(lo / step), round(hi / step))
        self.slider.setAccessibleName(text)
        self.slider.setMinimumWidth(50)
        self.spin = NoScrollSpin()
        self.spin.setRange(lo, hi)
        self.spin.setSingleStep(step)
        self.spin.setDecimals(0 if step >= 1 else 1 if step >= 0.1 else 2)
        self.spin.setSuffix(suffix)
        self.spin.setFixedWidth(68)
        self.spin.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.spin.setKeyboardTracking(False)
        self.spin.setAccessibleName(text)
        row.addWidget(name)
        row.addWidget(self.slider, 1)
        row.addWidget(self.spin)
        self.slider.valueChanged.connect(lambda v: self._emit(v * self._step / self._scale))
        self.spin.valueChanged.connect(lambda v: self._emit(v / self._scale))

    def _emit(self, value: float):
        value = round(value, 5)
        self.set(value)
        self.changed.emit(value)

    def set(self, value: float):
        shown = value * self._scale
        with QSignalBlocker(self.slider), QSignalBlocker(self.spin):
            self.slider.setValue(round(shown / self._step))
            if not self.spin.hasFocus() or abs(self.spin.value() - shown) > self._step / 2:
                self.spin.setValue(shown)


class ColorRow(QWidget):
    changed = Signal(str)

    def __init__(self, text: str, opacity: bool = False, tip: str = ""):
        super().__init__()
        self._color, self._opacity, self._text = "#FFFFFF", opacity, text
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        name = label(text, "muted")
        name.setFixedWidth(LABEL_WIDTH)
        self.swatch = _Swatch(text)
        self.swatch.clicked.connect(self._pick)
        self.setToolTip(f"{tip or text}. Click to choose.")
        row.addWidget(name)
        row.addWidget(self.swatch)
        row.addStretch(1)

    def set(self, color: str):
        self._color = color
        self.swatch.color = QColor(color)
        self.swatch.update()

    def _pick(self):
        start = self._color
        from .chrome import SoftDialog       # it is built from the controls in this file
        frame, d = SoftDialog(self._text, self), QColorDialog(QColor(start))
        Option = QColorDialog.ColorDialogOption
        d.setOption(Option.ShowAlphaChannel, self._opacity)
        d.setOptions(d.options() | Option.DontUseNativeDialog | Option.NoButtons)      # native ones do not report live
        d.setWindowFlags(Qt.WindowType.Widget)
        d.setStyleSheet("QDialog { background: transparent; }")
        d.currentColorChanged.connect(self._live)
        frame.body.addWidget(d)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Cancel", frame.reject))
        row.addWidget(button("Use this colour", frame.accept, primary=True))
        frame.body.addLayout(row)
        if frame.exec() != frame.DialogCode.Accepted:
            self._live(QColor(start))

    def _live(self, c: QColor):
        text = c.name(QColor.NameFormat.HexArgb if self._opacity else QColor.NameFormat.HexRgb).upper()
        self.set(text)
        self.changed.emit(text)


class _Swatch(QPushButton):
    def __init__(self, name: str):
        super().__init__()
        self.color = QColor("white")
        self.setFixedSize(76, 32)
        self.setAccessibleName(name)
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        soft.raised(p, QRectF(self.rect()).adjusted(3, 3, -4, -5), 9, 2, theme.TOP_HOVER)
        r = self.rect().adjusted(6, 6, -7, -8)
        p.setClipPath(soft.rounded(QRectF(r), 6))
        if self.color.alpha() < 255:
            p.fillRect(r, QColor("#888"))
            for i in range(r.width() // 6 + 1):
                for j in range(r.height() // 6 + 1):
                    if (i + j) % 2:
                        p.fillRect(r.x() + i * 6, r.y() + j * 6, 6, 6, QColor("#BBB"))
        p.setBrush(self.color)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRect(r)
        p.setClipping(False)
        if self.hasFocus() or self.underMouse():
            soft.focus(p, QRectF(self.rect()).adjusted(3, 3, -4, -5), 9)


class Segmented(QWidget):
    """A row of mutually exclusive choices."""

    changed = Signal(str)

    def __init__(self, options: dict[str, str], tips: dict[str, str] | None = None, icons: bool = False):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(2, 2, 2, 2)
        row.setSpacing(0)
        self._group = QButtonGroup(self)
        self._buttons: dict[str, QPushButton] = {}
        for key, text in options.items():
            b = SoftButton("" if icons else text, "segment")
            if icons:
                theme.dress(b, key)
            b.setAccessibleName(text)
            b.setToolTip((tips or {}).get(key, text if icons else ""))
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            self._group.addButton(b)
            self._buttons[key] = b
            row.addWidget(b)

    def paintEvent(self, _):
        soft.inset(QPainter(self), QRectF(self.rect()).adjusted(1, 1, -1, -1), 12, 3)

    def set(self, key: str):
        if key in self._buttons:
            self._buttons[key].setChecked(True)

    def value(self) -> str:
        return next((k for k, b in self._buttons.items() if b.isChecked()), "")


def labelled(text: str, widget: QWidget) -> QWidget:
    w = QWidget()
    w.setToolTip(widget.toolTip())
    row = QHBoxLayout(w)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(8)
    name = label(text, "muted")
    name.setFixedWidth(LABEL_WIDTH)
    row.addWidget(name)
    row.addWidget(widget, 1)
    return w


class Form(QScrollArea):
    """A scrolling column of headed groups."""

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        body = QWidget()
        self.column = QVBoxLayout(body)
        self.column.setContentsMargins(12, 10, 12, 20)
        self.column.setSpacing(8)
        self.setWidget(body)

    def heading(self, text: str):
        if self.column.count():
            self.column.addSpacing(12)
        self.column.addWidget(label(text, "heading"))

    def add(self, widget: QWidget) -> QWidget:
        self.column.addWidget(widget)
        return widget

    def finish(self):
        self.column.addStretch(1)
        for box in self.findChildren(QComboBox):
            box.installEventFilter(self)

    def eventFilter(self, obj, e):
        """Scrolling the page must not change a list that happens to be under the pointer."""
        if e.type() == QEvent.Type.Wheel and isinstance(obj, QComboBox):
            QApplication.sendEvent(self.verticalScrollBar(), e)
            return True
        return super().eventFilter(obj, e)
