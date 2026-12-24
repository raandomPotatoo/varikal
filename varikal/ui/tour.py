"""Short guided tours that point at the real controls. Every one can be skipped."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPoint, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout, QWidget

from . import soft, theme
from .chrome import SoftDialog, app_pixmap
from .widgets import SoftButton, button, label

# Each step: heading, text, and a function that finds what to point at (None is the middle).
# A step may also open the right page first.


def chapters(w) -> dict[str, tuple[str, list]]:
    page = lambda name: (lambda: w.inspector.show_page(name))
    tool = lambda key: (lambda: w.tool_button(key))
    return {
        "First captions": ("Open a video, add the words, fix them and save", [
            ("Start with a video", "Drop a video here, or click to choose one. Your original file is never changed.", lambda: w.preview, None),
            ("Choose the language", "Malayalam, Tamil or Hindi. The words always appear in English letters.",
             lambda: w.lyrics.language, lambda: w.lyrics.setCurrentIndex(0)),
            ("Have the lyrics?", "Paste them here, then press Time these lyrics. This gives the best result.", lambda: w.lyrics.text, None),
            ("No lyrics?", "Write down the lyrics listens to the singing and types what it hears.", lambda: w.lyrics.transcribe_button,
             lambda: w.lyrics.show_control(w.lyrics.transcribe_button)),
            ("Fix the words", "Double-click a caption to correct it. Varikal remembers how you spell things.", lambda: w.lyrics,
             lambda: w.lyrics.setCurrentIndex(1)),
            ("Fix the timing", "Drag captions and single words here. Drag their ends to change how long they last.", lambda: w.timeline.view, None),
            ("Make it yours", "Pick a look, then change the font, colours and movement.", lambda: w.inspector, page("Look")),
            ("Save it", "Save video burns the captions in. YouTube prepares a normal video or a Short.", lambda: w.export_button, None)]),
        "Cut and rearrange": ("Remove, move, join and fade parts of the video", [
            ("Cut at the playhead", "Click where you want the cut and press the scissors, or C. The sound is cut with the picture.",
             lambda: w.timeline, None),
            ("Delete or move a part", "Click a clip and press Delete, or drag it past its neighbour to swap them. Captions go along.",
             lambda: w.timeline.view, None),
            ("Trim", "Drag either end of a clip. Drag back out to restore it: your file is never changed.", lambda: w.timeline.view, None),
            ("Move the rest along", "Turn this on and everything after a caption, word or clip moves when you resize it. "
             "Hold Alt to switch it for one drag.", lambda: w.timeline.ripple_button, None),
            ("More", "Right-click a clip for fades, duplicating and joining another video. Ctrl+Z undoes anything.", lambda: w.timeline.view, None)]),
        "Line up sound and picture": ("When the sound is early or late", [
            ("Drag a clip", "The picture and each sound are clips. Drag one sideways to move it in time.", lambda: w.timeline.view, None),
            ("Or type the seconds", "Set exactly when each clip starts, or nudge it by a hundredth of a second.", lambda: w.inspector, page("Sync")),
            ("Let it find the match", "Add a studio version of the song and press Match to the original sound. It lines itself up.",
             lambda: w.inspector.clips.file, page("Sync"))]),
        "Colour": ("Brightness, curves and vignette", [
            ("Right-click the picture", "That opens the picture menu: colour, shape and saving a still.", lambda: w.preview, None),
            ("Adjust the picture", "Start from a look or use the sliders. Turn off Use these changes to compare.", lambda: w.inspector, page("Colour")),
            ("Bend the curve", "Click the line to add a point. Up is brighter. Red, Green and Blue work the same way.",
             lambda: w.inspector.colour.curve, lambda: w.inspector.colour.ensureWidgetVisible(w.inspector.colour.curve, 0, 60)),
            ("See it on a phone", "Shows the video on a phone, upright and then sideways, in the shape you chose.", lambda: w.phone_button, None)]),
        "Record and shape your voice": ("Microphone, meters and effects", [
            ("Record", "Sing over the video. Your take becomes its own sound in the timeline.", tool("record"), None),
            ("Sing karaoke", "The music plays in your headphones while the microphone records only you.", tool("karaoke"), None),
            ("Watch the sound", "Waveform, spectrum and a histogram of the whole song's loudness.", lambda: w.inspector.scope_, page("Effects")),
            ("Effects", "Remove noise and rumble, change the voice, pitch, speed, reverb and tone. The timeline and captions follow along.", lambda: w.inspector, page("Effects"))]),
        "YouTube": ("Normal videos and Shorts", [
            ("Prepare the video", "Checks length and shape, sets the loudness and writes a title and description to start from.",
             lambda: w.youtube_button, None)]),
    }


class Tour(QWidget):
    """Dims the window, lights one control and explains it."""

    ended = Signal()

    def __init__(self, window, steps: list):
        super().__init__(window)
        self.window_, self.steps, self.i = window, steps, 0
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
        self.i += by
        if self.i >= len(self.steps):
            self.stop()
        else:
            self.i = max(0, self.i)
            self._show()

    def _show(self):
        title, text, target, prepare = self.steps[self.i]
        if prepare:
            prepare()
        self.count.setText(f"{self.i + 1} of {len(self.steps)}")
        self.title.setText(title)
        self.text.setText(text)
        self.back.setVisible(self.i > 0)
        last = self.i == len(self.steps) - 1
        self.next.setText("Done" if last else "Next")
        self.skip.setVisible(not last)
        self.place()

    def place(self):
        self.setGeometry(self.window_.rect())
        self.window_.layout().activate()
        target = self.steps[self.i][2]()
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
        at = next((q for q in map(clamp, spots) if fits(q)), None) if not h.isNull() else None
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
        p.fillPath(shade, QColor(14, 18, 30, 150))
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
        if e.type() == QEvent.Type.Resize:
            self.place()
        return False

    def stop(self):
        self.window_.removeEventFilter(self)
        self.hide()
        self.deleteLater()
        self.ended.emit()


class HelpDialog(SoftDialog):
    """Pick a tour. The first time, it also says hello."""

    def __init__(self, window, first: bool = False):
        super().__init__("Welcome to Varikal" if first else "Tutorial", window)
        self.setFixedWidth(560)
        self.steps = None
        if first:
            row = QHBoxLayout()
            mark = label("")
            mark.setPixmap(app_pixmap(56))
            row.addWidget(mark)
            row.addSpacing(8)
            row.addWidget(label("Put sung lyrics on your videos, in English letters and in time with the voice. "
                                "Everything happens on this computer.", "", True), 1)
            self.body.addLayout(row)
        self.body.addWidget(label("Pick a tour. Each takes a minute or less, and you can stop at any time.", "muted", True))
        for name, (about, steps) in chapters(window).items():
            b = SoftButton(f"{name}")
            b.setToolTip(about)
            b.clicked.connect(lambda _=False, s=steps: self._take(s))
            row = QHBoxLayout()
            b.setMinimumWidth(260)
            row.addWidget(b)
            row.addWidget(label(about, "muted", True), 1)
            self.body.addLayout(row)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Skip for now" if first else "Close", self.reject,
                             tip="You can open the tutorial from the Help menu at any time" if first else ""))
        self.body.addLayout(row)

    def _take(self, steps):
        self.steps = steps
        self.accept()
