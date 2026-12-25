"""The app's own window frames: title bar, round window buttons, dialogs and splash screen."""

from __future__ import annotations

import sys

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QLineEdit, QMenuBar, QToolButton, QVBoxLayout,
                               QWidget)

from .. import APP_NAME, __version__
from ..core.paths import ASSETS
from . import soft, theme
from .widgets import button, label

# macOS already has round window buttons and a menu bar of its own.
OWN_FRAME = sys.platform != "darwin"
SHADOW = 16                 # room around a dialog for its shadow


class RoundButton(QToolButton):
    """A small raised disc. ``warm`` turns pink under the mouse, for closing."""

    def __init__(self, icon: str, tip: str, on_click, warm: bool = False):
        super().__init__()
        self.warm = warm
        theme.dress(self, icon)
        self.setIconSize(QSize(16, 16))
        self.setToolTip(tip)
        self.setAccessibleName(tip.split("\n")[0])
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(38, 38)
        self.clicked.connect(lambda *_: on_click())

    def paintEvent(self, _):
        p = QPainter(self)
        r = QRectF(5, 4, 28, 28)
        hot = self.underMouse() and self.isEnabled()
        if self.isDown():
            soft.inset(p, r, 14, 3)
        elif hot and self.warm:
            soft.lit(p, r, "pink", 14, 3)
        else:
            soft.raised(p, r, 14, 3, theme.TOP_HOVER if hot else "", theme.BOTTOM_HOVER if hot else "")
        if self.hasFocus():
            soft.focus(p, r.adjusted(-1, -1, 1, 1), 15)
        name = self.property("themeIcon")
        ink = "#FFFFFF" if hot and self.warm and not self.isDown() else theme.TEXT if hot else theme.MUTED
        p.drawPixmap(QPointF(r.center().x() - 8, r.center().y() - 8), theme.pixmap(name, ink, 16, self.devicePixelRatioF() * 2))


class _DragArea(QWidget):
    """Moves its window; the system does the moving, so snapping to screen edges works."""

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and OWN_FRAME and (h := self.window().windowHandle()):
            h.startSystemMove()

    def mouseDoubleClickEvent(self, e):
        w = self.window()
        if e.button() == Qt.MouseButton.LeftButton and OWN_FRAME and hasattr(w, "toggle_maximised"):
            w.toggle_maximised()


class TitleBar(_DragArea):
    """Icon, menus, project name and the window buttons in one strip."""

    def __init__(self, window):
        super().__init__()
        self.setFixedHeight(46)
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 6, 12, 0)
        row.setSpacing(2)
        mark = QLabel()
        mark.setPixmap(app_pixmap(24))
        mark.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.menus = QMenuBar()
        self.menus.setNativeMenuBar(not OWN_FRAME)
        self.menus.setSizePolicy(self.menus.sizePolicy().Policy.Maximum, self.menus.sizePolicy().Policy.Fixed)
        self.name = label(APP_NAME, "muted")
        self.name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.name.setMinimumWidth(40)
        self.name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.theme_button = RoundButton("moon", "Dark mode", window.toggle_dark)
        self.help_button = RoundButton("help", "Help\nStep-by-step guides, with an example for each", window.open_help)
        row.addWidget(mark)
        row.addSpacing(6)
        row.addWidget(self.menus, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addWidget(self.name, 1)
        row.addWidget(self.theme_button)
        row.addWidget(self.help_button)
        if OWN_FRAME:
            row.addSpacing(14)
            self.max_button = RoundButton("max", "Maximise", window.toggle_maximised)
            row.addWidget(RoundButton("min", "Minimise", window.showMinimized))
            row.addWidget(self.max_button)
            row.addWidget(RoundButton("close", "Close", window.close, warm=True))
        self.rethemed()

    def rethemed(self):
        theme.dress(self.theme_button, "sun" if theme.dark else "moon")
        self.theme_button.setToolTip("Light mode" if theme.dark else "Dark mode")

    def show_state(self, maximised: bool):
        if OWN_FRAME:
            theme.dress(self.max_button, "restore" if maximised else "max")
            self.max_button.setToolTip("Restore the smaller window" if maximised else "Maximise")


class _Grip(QWidget):
    """An invisible strip along an edge that resizes the window."""

    WIDTH = 6

    def __init__(self, window: QWidget, edges: Qt.Edge):
        super().__init__(window)
        self.edges = edges
        E = Qt.Edge
        both = {E.LeftEdge | E.TopEdge: Qt.CursorShape.SizeFDiagCursor, E.RightEdge | E.BottomEdge: Qt.CursorShape.SizeFDiagCursor,
                E.RightEdge | E.TopEdge: Qt.CursorShape.SizeBDiagCursor, E.LeftEdge | E.BottomEdge: Qt.CursorShape.SizeBDiagCursor}
        self.setCursor(both.get(edges, Qt.CursorShape.SizeHorCursor if edges in (E.LeftEdge, E.RightEdge) else Qt.CursorShape.SizeVerCursor))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.window().windowHandle().startSystemResize(self.edges)

    def place(self, w: int, h: int):
        n, E = self.WIDTH, Qt.Edge
        left, right, top, bottom = (bool(self.edges & x) for x in (E.LeftEdge, E.RightEdge, E.TopEdge, E.BottomEdge))
        corner = (left or right) and (top or bottom)
        size = n * 2 if corner else n
        x = 0 if left else w - size if right else 2 * n
        y = 0 if top else h - size if bottom else 2 * n
        self.setGeometry(x, y, size if left or right else w - 4 * n, size if top or bottom else h - 4 * n)
        self.raise_()


def grips(window: QWidget) -> list[_Grip]:
    E = Qt.Edge
    return [_Grip(window, e) for e in (E.LeftEdge, E.RightEdge, E.TopEdge, E.BottomEdge, E.LeftEdge | E.TopEdge,
                                       E.RightEdge | E.TopEdge, E.LeftEdge | E.BottomEdge, E.RightEdge | E.BottomEdge)]


class SoftDialog(QDialog):
    """A dialog in the app's own style. Put things in ``self.body``."""

    def __init__(self, title: str, parent=None, closable: bool = True):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setObjectName("soft")
        outer = QVBoxLayout(self)
        m = SHADOW if OWN_FRAME else 0
        outer.setContentsMargins(m, m, m, m)
        outer.setSpacing(0)
        head = _DragArea()
        row = QHBoxLayout(head)
        row.setContentsMargins(22, 14, 12, 0)
        self.heading = label(title, "title")
        self.heading.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        row.addWidget(self.heading, 1)
        if OWN_FRAME:
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint)
            self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
            if closable:
                row.addWidget(RoundButton("close", "Close", self.reject, warm=True))
        self._head = row
        outer.addWidget(head)
        inner = QWidget()
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(22, 10, 22, 18)
        self.body.setSpacing(10)
        outer.addWidget(inner, 1)

    def add_help(self, topic: str):
        """A question mark that opens the steps for this window. ``topic`` is the name of a guide."""
        def show():
            from .tour import HelpDialog
            HelpDialog(self.parentWidget(), topic=topic, only=True).exec()
        self._head.insertWidget(1, RoundButton("help", f"How this works, step by step\n{topic}", show))

    def showEvent(self, e):
        super().showEvent(e)
        if isinstance(self.focusWidget(), RoundButton):     # Enter should not mean "close"
            self.setFocus()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect())
        if OWN_FRAME:
            r = r.adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(SHADOW - 2, 0, -1):           # a soft shadow in both directions, over any desktop
                p.setBrush(QColor(20, 28, 45, 5 + (SHADOW - i) // 3))
                p.drawRoundedRect(r.adjusted(-i, -i + 3, i, i + 3), 20 + i, 20 + i)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(theme.WINDOW_A))
        g.setColorAt(1, QColor(theme.WINDOW_B))
        p.setBrush(g)
        p.setPen(QColor(theme.LINE) if OWN_FRAME else Qt.PenStyle.NoPen)
        p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 20 if OWN_FRAME else 0, 20 if OWN_FRAME else 0)


def ask(parent, title: str, text: str, yes: str = "Continue", no: str = "Cancel") -> bool:
    d = SoftDialog(title, parent)
    d.setMinimumWidth(430)
    d.body.addWidget(label(text, "", True))
    d.body.addSpacing(6)
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(button(no, d.reject))
    row.addWidget(button(yes, d.accept, primary=True))
    d.body.addLayout(row)
    return d.exec() == QDialog.DialogCode.Accepted


def ask_text(parent, title: str, text: str) -> str:
    """A line of typed text, or nothing if the user changed their mind."""
    d = SoftDialog(title, parent)
    d.setMinimumWidth(460)
    d.body.addWidget(label(text, "", True))
    line = QLineEdit()
    line.setAccessibleName(text)
    line.returnPressed.connect(d.accept)
    d.body.addWidget(line)
    row = QHBoxLayout()
    row.addStretch(1)
    row.addWidget(button("Cancel", d.reject))
    row.addWidget(button("Use it", d.accept, primary=True))
    d.body.addLayout(row)
    return line.text().strip() if d.exec() == QDialog.DialogCode.Accepted else ""


def app_pixmap(size: int, ratio: float = 2.0) -> QPixmap:
    px = QPixmap(str(ASSETS / "icon.png")).scaled(round(size * ratio), round(size * ratio), Qt.AspectRatioMode.KeepAspectRatio,
                                                  Qt.TransformationMode.SmoothTransformation)
    px.setDevicePixelRatio(ratio)
    return px


class Splash(QWidget):
    """Shown while the app loads. The lyric line under the name fills as it gets ready."""

    def __init__(self):
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setFixedSize(460, 300)
        self.share, self.text = 0.0, "Starting"
        self._icon = app_pixmap(92)
        if screen := QApplication.primaryScreen():
            self.move(screen.availableGeometry().center() - self.rect().center())

    def step(self, share: float, text: str):
        self.share, self.text = share, text
        self.repaint()
        QApplication.processEvents()

    def mousePressEvent(self, _):
        self.hide()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        r = QRectF(self.rect()).adjusted(22, 18, -22, -26)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(16, 0, -1):
            p.setBrush(QColor(20, 28, 45, 5 + (16 - i) // 3))
            p.drawRoundedRect(r.adjusted(-i, -i + 4, i, i + 4), 28 + i, 28 + i)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor(theme.WINDOW_A))
        g.setColorAt(1, QColor(theme.WINDOW_B))
        p.setBrush(g)
        p.drawRoundedRect(r, 28, 28)
        p.drawPixmap(QPointF(r.center().x() - 46, r.top() + 30), self._icon)
        f = QFont(theme.UI_FONT)
        f.setPixelSize(30)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(r.left(), r.top() + 132, r.width(), 38), Qt.AlignmentFlag.AlignCenter, APP_NAME)
        bar = QRectF(r.left() + 90, r.top() + 184, r.width() - 180, 10)
        soft.inset(p, bar, 5, 2.5)
        if self.share > 0:
            soft.lit(p, QRectF(bar.left() + 2, bar.top() + 2, max(6.0, (bar.width() - 4) * min(1.0, self.share)), 6), "violet", 3, 3)
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(r.left(), r.top() + 202, r.width(), 22), Qt.AlignmentFlag.AlignCenter, self.text)
        p.drawText(r.adjusted(0, 0, -18, -12), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, __version__)


class FramelessMixin:
    """Gives a main window the app's own frame. Mix in before ``QMainWindow``."""

    def setup_frame(self):
        self._grips = []
        if OWN_FRAME:
            self.setWindowFlags(self.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowMinMaxButtonsHint)
            self._grips = grips(self)
        self.title_bar = TitleBar(self)
        self.setMenuWidget(self.title_bar)

    def toggle_maximised(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()

    def showEvent(self, e):
        super().showEvent(e)
        if sys.platform == "win32" and not getattr(self, "_native", False):
            from . import winframe
            self._native = winframe.enable(int(self.winId()))
            if self._native:        # Windows lays the frame out again now that it has changed
                QTimer.singleShot(0, lambda: winframe.refresh(int(self.winId())))

    def nativeEvent(self, kind, message):
        if getattr(self, "_native", False):
            from . import winframe
            handled = winframe.handle(message)
            if handled is not None:
                return True, handled
        return super().nativeEvent(kind, message)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._place_grips()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.Type.WindowStateChange and hasattr(self, "title_bar"):
            self.title_bar.show_state(self.isMaximized())
            self._place_grips()

    def _place_grips(self):
        for g in getattr(self, "_grips", []):
            g.setVisible(not self.isMaximized() and not self.isFullScreen())
            g.place(self.width(), self.height())
