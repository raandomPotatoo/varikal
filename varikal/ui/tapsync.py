"""Tap along with the song to time words or lines by hand."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QCheckBox, QFrame, QHBoxLayout, QLabel

from ..core.model import MIN_WORD
from .document import Document
from .widgets import button

HOLD = 1.5            # longest a word lasts when no tap follows it
REACTION = 0.08       # people tap slightly after the sound


class TapSync(QFrame):
    """A bar over the timeline. Space marks the next word while the song plays."""

    finished = Signal()

    def __init__(self, doc: Document, player):
        super().__init__()
        self.doc, self.player = doc, player
        self.setObjectName("panel")
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 8, 14, 8)
        self.now = QLabel()
        self.now.setTextFormat(Qt.TextFormat.RichText)
        self.whole = QCheckBox("Tap once per caption")
        self.whole.setToolTip("Mark only where each caption starts; its words are spread evenly")
        self.whole.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.whole.toggled.connect(lambda _: self._show())
        tap = button("Tap (Space)", self.tap, primary=True, tip="Press as each word begins")
        done = button("Finish (Esc)", self.stop, tip="Keep the times so far")
        for b in (tap, done):
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        row.addWidget(self.now, 1)
        row.addWidget(self.whole)
        row.addWidget(tap)
        row.addWidget(done)
        self.active = False
        self.hide()

    def start(self):
        cues = self.doc.project.cues
        if not cues:
            self.doc.notice.emit("Add lyrics first. Paste them in the Lyrics tab, then tap along to time them.")
            return
        first = next((i for i, c in enumerate(cues) if c.id in self.doc.selection), 0)
        self.queue = [(c, i) for c in cues[first:] for i in range(len(c.words))]
        self.at, self.last = 0, None
        self.doc.begin("Tap to sync", "cues")
        self.active = True
        QApplication.instance().installEventFilter(self)
        self.show()
        self._show()
        self.player.seek(max(0.0, cues[first].start - 2.0) if first else 0.0)
        self.player.play()

    def tap(self):
        if not self.active or self.at >= len(self.queue):
            return
        t = max(0.0, self.player.position() - REACTION)
        cue, i = self.queue[self.at]
        if self.last:
            before, j = self.last
            t = max(t, before.words[j].start + MIN_WORD)
            before.words[j].end = min(t, before.words[j].start + HOLD) if not self.whole.isChecked() else t
            if before is not cue:
                self._close(before, t)
        if self.whole.isChecked():
            length = max(cue.end - cue.start, MIN_WORD * len(cue.words))
            cue.start, cue.end = t, t + length
            cue.retime_evenly()
            i = len(cue.words) - 1
            self.at += len(cue.words)
        else:
            w = cue.words[i]
            w.start, w.end = t, t + 0.3
            if i == 0:
                cue.start = t
            cue.end = t + 0.3
            self.at += 1
        self.last = (cue, i)
        self.doc.live()
        self._show()
        if self.at >= len(self.queue):
            self.stop()

    def _close(self, cue, limit: float):
        """The next caption has begun: this one must end by then."""
        if self.whole.isChecked():
            cue.end = limit
            cue.retime_evenly()
        else:
            cue.end = min(limit, cue.words[-1].end + 0.25)
        cue.fit_words()

    def stop(self):
        if not self.active:
            return
        self.active = False
        QApplication.instance().removeEventFilter(self)
        if self.last:
            cue, i = self.last
            if not self.whole.isChecked():
                cue.words[i].end = max(cue.words[i].end, cue.words[i].start + 0.6)
                rest = cue.words[i + 1:]
                cue.end = cue.words[i].end + 0.35 * len(rest)
                for k, w in enumerate(rest):       # stopped mid-caption: the rest follow on
                    w.start = cue.words[i].end + 0.35 * k
                    w.end = w.start + 0.35
                cue.fit_words()
            # Captions not reached yet must not overlap the ones just tapped.
            after = [c for c in self.doc.project.cues if self.doc.project.cues.index(c) > self.doc.project.cues.index(cue)]
            if after and after[0].start < cue.end:
                shift = cue.end - after[0].start
                for c in after:
                    c.shift(shift)
        self.doc.project.sort()
        self.doc.commit()
        self.player.pause()
        self.hide()
        self.finished.emit()

    def _show(self):
        if self.at >= len(self.queue):
            return
        from html import escape

        from . import theme
        cue, i = self.queue[self.at]
        whole = self.whole.isChecked()
        words = [f"<span style='color:{theme.ACCENT if whole or k == i else theme.MUTED if k < i else theme.TEXT}'>"
                 f"{escape(w.text)}</span>" for k, w in enumerate(cue.words)]
        self.now.setText(f"<span style='font-size:18px'>{' '.join(words)}</span>")

    def eventFilter(self, obj: QObject, e: QEvent) -> bool:
        if e.type() in (QEvent.Type.KeyPress, QEvent.Type.ShortcutOverride):
            if e.key() == Qt.Key.Key_Space:
                if e.type() == QEvent.Type.KeyPress and not e.isAutoRepeat():
                    self.tap()
                e.accept()
                return e.type() == QEvent.Type.KeyPress
            if e.key() == Qt.Key.Key_Escape:
                if e.type() == QEvent.Type.KeyPress:
                    self.stop()
                e.accept()
                return True
        return False
