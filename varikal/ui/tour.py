"""Help: guides to read, tours that point at the real controls, and examples that do it for you."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRegion
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from ..core.model import LANGUAGES
from . import soft, theme
from .chrome import SoftDialog, app_pixmap
from .guides import guides
from .widgets import Form, Segmented, SoftButton, button, label

class Tour(QWidget):
    """Dims the window, lights one control and explains it."""

    ended = Signal()

    def __init__(self, window, steps: list, live: bool = False):
        """``live`` is for the practice song: steps can be carried out, and what is lit can be used."""
        super().__init__(window)
        self.window_, self.steps, self.i, self.live = window, steps, 0, live
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.card = QFrame(self)
        self.card.setObjectName("panel")
        col = QVBoxLayout(self.card)
        col.setContentsMargins(24, 20, 24, 18)
        col.setSpacing(8)
        self.count = label("", "muted")
        self.title = label("", "heading")
        self.text = label("", "", True)
        col.addWidget(self.count)
        col.addWidget(self.title)
        col.addWidget(self.text)
        self.result = label("", "", True)
        self.act = button("", self._do, tip="See it happen on the practice song. Ctrl+Z takes it back")
        col.addWidget(self.act)
        col.addWidget(self.result)
        col.addSpacing(6)
        row = QHBoxLayout()
        self.skip = button("Skip", self.stop, tip="Leave the tour. You can take it again from the Help menu")
        self.back = button("Back", lambda: self.go(-1))
        self.next = button("Next", lambda: self.go(1), primary=True)
        row.addWidget(self.skip)
        row.addStretch(1)
        row.addWidget(self.back)
        row.addWidget(self.next)
        col.addLayout(row)
        self.card.setFixedWidth(370)
        self.card.paintEvent = self._paint_card
        self.hole = QRect()
        window.installEventFilter(self)
        self.setGeometry(window.rect())
        self.show()
        self.raise_()
        self.setFocus()
        self._show()

    def _paint_card(self, _):
        p = QPainter(self.card)
        r = QRectF(self.card.rect()).adjusted(8, 6, -8, -10)
        soft.raised(p, r, 18, 4, theme.FLOAT, theme.CARD_BOTTOM)

    def go(self, by: int):
        if self.live:
            self.window_.player.pause()
        self.i += by
        if self.i >= len(self.steps):
            self.stop()
        else:
            self.i = max(0, self.i)
            self._show()

    def _show(self):
        step = self.steps[self.i]
        if step.before:
            step.before()
        self.count.setText(f"{self.i + 1} of {len(self.steps)}")
        self.title.setText(step.title)
        self.text.setText(step.text)
        self.act.setVisible(self.live and step.do is not None)
        self.act.setText(step.label)
        self.result.hide()
        self.back.setVisible(self.i > 0)
        last = self.i == len(self.steps) - 1
        self.next.setText("Done" if last else "Next")
        self.skip.setVisible(not last)
        self.place()

    def _do(self):
        step = self.steps[self.i]
        step.do()
        self.result.setText(f"<span style='color:{theme.GOOD}'>●</span>&nbsp; {step.result or 'Done. Watch and listen.'}")
        self.result.show()
        self.place()
        self.setFocus()

    def place(self):
        self.setGeometry(self.window_.rect())
        self.window_.layout().activate()
        target = self.steps[self.i].target()
        self.hole = QRect()
        if target is not None and target.isVisible():
            self.hole = QRect(target.mapTo(self.window_, QPoint(0, 0)), target.size()).adjusted(-5, -5, 5, 5).intersected(self.rect())
        self.card.adjustSize()
        c, h, room = self.card.size(), self.hole, self.rect().adjusted(12, 12, -12, -12)
        # Beside the target if there is room, else on top of it.
        spots = [QPoint(h.right() + 10, h.center().y() - c.height() // 2), QPoint(h.left() - c.width() - 10, h.center().y() - c.height() // 2),
                 QPoint(h.center().x() - c.width() // 2, h.bottom() + 10), QPoint(h.center().x() - c.width() // 2, h.top() - c.height() - 10)]
        fits = lambda q: room.contains(QRect(q, c)) and not QRect(q, c).intersects(h)
        clamp = lambda q: QPoint(min(max(q.x(), room.left()), room.right() - c.width()), min(max(q.y(), room.top()), room.bottom() - c.height()))
        # While an example plays, the picture should stay in view if it can.
        view = self.window_.preview
        seen = QRect(view.mapTo(self.window_, QPoint(0, 0)), view.size()) if self.live else QRect()
        covers = lambda q: (lambda r: r.width() * r.height())(QRect(q, c).intersected(seen))
        side = [QPoint(room.left(), h.center().y() - c.height() // 2), QPoint(room.right(), h.center().y() - c.height() // 2)] if self.live else []
        at = min(filter(fits, map(clamp, spots + side)), key=covers, default=None) if not h.isNull() else None
        self.setMask(QRegion(self.rect()).subtracted(QRegion(self.hole.adjusted(4, 4, -4, -4)))
                     if self.live and at and not self.hole.isNull() else QRegion(self.rect()))      # clicks go through to what is lit
        self.card.move(at or clamp((h if not h.isNull() else self.rect()).center() - QPoint(c.width() // 2, c.height() // 2)))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        shade = QPainterPath()
        shade.addRect(QRectF(self.rect()))
        if not self.hole.isNull():
            light = QPainterPath()
            light.addRoundedRect(QRectF(self.hole), 14, 14)
            shade = shade.subtracted(light)
        p.fillPath(shade, QColor(14, 18, 30, 70 if self.live else 150))
        if not self.hole.isNull():
            p.setPen(QPen(QColor(theme.HUES["violet"][0]), 2.5))
            p.drawRoundedRect(QRectF(self.hole), 14, 14)

    def mousePressEvent(self, e):
        e.accept()

    def keyPressEvent(self, e):
        step = {Qt.Key.Key_Right: 1, Qt.Key.Key_Return: 1, Qt.Key.Key_Enter: 1, Qt.Key.Key_Space: 1, Qt.Key.Key_Left: -1}.get(e.key())
        if e.key() == Qt.Key.Key_Escape:
            self.stop()
        elif step:
            self.go(step)

    def eventFilter(self, obj, e):
        if e.type() == QEvent.Type.Resize and obj is self.window_:
            self.place()
        return False

    def stop(self):
        self.window_.removeEventFilter(self)
        if self.live:
            self.window_.player.pause()
        self.hide()
        self.deleteLater()
        self.ended.emit()


class HelpDialog(SoftDialog):
    """Guides on the left, the steps of one on the right. The first time, it also says hello.

    ``topic`` opens one guide. With ``only`` there is nothing else, for use from another window.
    """

    def __init__(self, window, first: bool = False, topic: str = "", only: bool = False):
        super().__init__("Welcome to Varikal" if first else topic if only else "Help", window)
        self.guides = guides(window)
        self.steps, self.example, self.chosen = None, "", ""
        self.setMinimumSize(560 if only else 900, 620)
        if first:
            row = QHBoxLayout()
            mark = label("")
            mark.setPixmap(app_pixmap(48))
            row.addWidget(mark)
            row.addSpacing(8)
            row.addWidget(label("Put sung lyrics on your videos, in English letters and in time with the voice. Sing karaoke, film it with your "
                                "phone and get it ready to post. Everything happens on this computer.", "", True), 1)
            self.body.addLayout(row)
        both = QHBoxLayout()
        both.setSpacing(16)
        self.names: dict[str, SoftButton] = {}
        self.headings = []
        if not only:
            left = QVBoxLayout()
            self.search = QLineEdit()
            self.search.setPlaceholderText("What do you want to do?")
            self.search.setAccessibleName("Search the guides")
            self.search.setToolTip("Type a word, such as karaoke, phone or noise")
            self.search.textChanged.connect(self._find)
            left.addWidget(self.search)
            menu = Form()
            menu.setFixedWidth(272)
            group = ""
            for name, g in self.guides.items():
                if g.group != group:
                    group = g.group
                    menu.heading(group)
                    self.headings.append((group, menu.column.itemAt(menu.column.count() - 1).widget()))
                b = self.names[name] = SoftButton(name, "choice")
                b.setCheckable(True)
                b.setAutoExclusive(True)
                b.setToolTip(g.about)
                b.clicked.connect(lambda _=False, n=name: self.show_guide(n))
                menu.add(b)
            menu.finish()
            left.addWidget(menu, 1)
            both.addLayout(left)
        self.page = Form()
        self.about = self.page.add(label("", "muted", True))
        self.lines = self.page.add(label("", "", True))
        self.lines.setTextFormat(Qt.TextFormat.RichText)
        self.page.finish()
        right = QVBoxLayout()
        self.head = label("", "title")
        self.head.setVisible(not only)
        right.addWidget(self.head)
        right.addWidget(self.page, 1)
        if not only:
            self.language = Segmented(LANGUAGES, {k: f"Practise on a short song in {v}" for k, v in LANGUAGES.items()})
            self.language.set(window.doc.project.language)
            row = QHBoxLayout()
            row.addWidget(label("Example song", "muted"))
            row.addWidget(self.language, 1)
            right.addLayout(row)
        both.addLayout(right, 1)
        self.body.addLayout(both, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Skip for now" if first else "Close", self.reject,
                             tip="You can open Help at any time with F1" if first else ""))
        if not only:
            self.point = button("Show me where", self._point, tip="Points at each control in your own project, without changing anything")
            self.go = button("Try it on the example", self._try, primary=True,
                             tip="Opens a short practice song and does each step for you, one at a time.\n"
                                 "Your own project is saved and comes back afterwards")
            row.addWidget(self.point)
            row.addWidget(self.go)
        self.body.addLayout(row)
        self.show_guide(topic or next(iter(self.guides)))

    def show_guide(self, name: str):
        self.chosen, g = name, self.guides[name]
        if name in self.names:
            self.names[name].setChecked(True)
        self.head.setText(name)
        self.about.setText(g.about)
        self.lines.setText("".join(
            f"<p style='margin:0 0 3px 0'><b><span style='color:{theme.ACCENT}'>{i}.</span>&nbsp; {s.title}</b></p>"
            f"<p style='margin:0 0 15px 22px'>{s.text}</p>" for i, s in enumerate(g.steps, 1)))
        self.page.verticalScrollBar().setValue(0)

    def _find(self, text: str):
        """Keep the guides that mention every word typed."""
        words, shown = text.lower().split(), []
        for name, b in self.names.items():
            g = self.guides[name]
            all_ = " ".join([name, g.group, g.about, *(f"{s.title} {s.text}" for s in g.steps)]).lower()
            fits = all(w in all_ for w in words)
            b.setVisible(fits)
            if fits:
                shown.append(name)
        for group, h in self.headings:
            h.setVisible(any(self.guides[n].group == group for n in shown))
        # A guide with the word in its name is a better answer than one that only mentions it.
        best = next((n for n in shown if words and all(w in n.lower() for w in words)), next(iter(shown), ""))
        if best and (words or not self.chosen):
            self.show_guide(best)

    def _point(self):
        self.steps = self.guides[self.chosen].steps
        self.accept()

    def _try(self):
        self.example = self.language.value()
        self._point()
