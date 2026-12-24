"""Left side: get lyrics in, then correct them caption by caption."""

from __future__ import annotations

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QLabel, QLineEdit, QListView, QPlainTextEdit,
                               QStyle, QStyledItemDelegate, QTabWidget, QVBoxLayout, QWidget)

from ..core.lyricfile import clock
from ..core.model import LANGUAGES
from ..ml import models
from ..text.romanize import Romanizer, script_of
from . import soft, theme
from .chrome import ask_text
from .document import Document
from .widgets import Form, Segmented, button, label, labelled

BREAK = " / "
DOUBTFUL = 0.35


class CueModel(QAbstractListModel):
    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc

    def rowCount(self, _=QModelIndex()):
        return len(self.doc.project.cues)

    def flags(self, index):
        return super().flags(index) | Qt.ItemFlag.ItemIsEditable

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or index.row() >= self.rowCount():
            return None
        cue = self.doc.project.cues[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return cue.text.replace("\n", BREAK)
        if role == Qt.ItemDataRole.UserRole:
            return cue
        if role == Qt.ItemDataRole.ToolTipRole:
            native = " ".join(w.native for w in cue.words if w.native)
            return native or None
        return None

    def setData(self, index, value, role=Qt.ItemDataRole.EditRole):
        cue = self.doc.project.cues[index.row()]
        self.doc.set_text(cue.id, value.replace("/", "\n"))
        return True


class CueDelegate(QStyledItemDelegate):
    """Time above, words below; the word being sung is lit, doubtful ones underlined."""

    def __init__(self, panel: "LyricsPanel"):
        super().__init__(panel)
        self.panel = panel
        self.small = QFont(theme.UI_FONT)
        self.small.setPixelSize(11)
        self.big = QFont(theme.UI_FONT)
        self.big.setPixelSize(14)

    def _flow(self, cue, width: float):
        """(word, rect) pairs, wrapped to the width."""
        fm = QFontMetricsF(self.big)
        x, y, out = 0.0, 0.0, []
        for w in cue.words:
            ww = fm.horizontalAdvance(w.text)
            if x and x + ww > width:
                x, y = 0.0, y + fm.height() + 2
            out.append((w, QRectF(x, y, ww, fm.height())))
            x += ww + fm.horizontalAdvance(" ")
            if w.br:
                x, y = 0.0, y + fm.height() + 2
        return out, y + fm.height()

    def sizeHint(self, option, index):
        cue = index.data(Qt.ItemDataRole.UserRole)
        width = self.panel.list.viewport().width() - 42
        return QSize(100, int(self._flow(cue, width)[1]) + 48) if cue else QSize(100, 40)

    def paint(self, p: QPainter, option, index):
        cue = index.data(Qt.ItemDataRole.UserRole)
        if cue is None:
            return
        r, t = QRectF(option.rect), self.panel.t
        now = cue.start <= t < cue.end
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if option.state & QStyle.StateFlag.State_Selected:
            soft.raised(p, r.adjusted(7, 5, -7, -7), 12, 3, theme.TOP_HOVER, theme.BOTTOM_HOVER)
        elif option.state & QStyle.StateFlag.State_MouseOver:
            p.fillPath(soft.rounded(r.adjusted(7, 5, -7, -7), 12), theme.alpha(theme.HOVER, 170))
        if now:
            soft.lit(p, QRectF(r.left() + 11, r.top() + 14, 4, r.height() - 30), "violet", 2, 2, vertical=True)
        p.setFont(self.small)
        p.setPen(QColor(theme.MUTED))
        p.drawText(r.adjusted(22, 12, -20, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                   f"{clock(cue.start)[:-1]}")
        p.drawText(r.adjusted(22, 12, -20, 0), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
                   f"{cue.end - cue.start:.1f} s")
        p.setFont(self.big)
        p.translate(r.left() + 22, r.top() + 28)
        for w, wr in self._flow(cue, r.width() - 42)[0]:
            p.setPen(QColor(theme.ACCENT if now and w.start <= t < w.end else theme.TEXT))
            p.drawText(wr.adjusted(0, 0, 8, 0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, w.text)
            if w.conf < DOUBTFUL:
                p.fillRect(QRectF(wr.left(), wr.bottom() - 1, wr.width(), 2), QColor(theme.CHECK))
        p.restore()

    def createEditor(self, parent, option, index):
        e = QLineEdit(parent)
        e.setAccessibleName("Caption words")
        e.setProperty("cue", self.panel.doc.project.cues[index.row()].id)
        return e

    def setModelData(self, editor, model, index):
        # The list can change while the box is open, for example by Undo, so the row is not to be trusted.
        self.panel.doc.set_text(editor.property("cue"), editor.text().replace("/", "\n"))

    def updateEditorGeometry(self, editor, option, index):
        editor.setGeometry(option.rect.adjusted(12, 24, -12, 0).intersected(option.rect))
        editor.setFixedHeight(34)


class LyricsPanel(QTabWidget):
    transcribe = Signal()
    align = Signal()
    seek = Signal(float)

    def __init__(self, doc: Document):
        super().__init__()
        self.doc, self.t = doc, 0.0
        self._row = -1
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setMinimumWidth(330)
        self.addTab(self._source_tab(), "Lyrics")
        self.addTab(self._captions_tab(), "Captions")
        self.setTabToolTip(0, "Get the words in, by pasting or by listening")
        self.setTabToolTip(1, "Read through and correct the captions")
        doc.project_changed.connect(self._load)
        doc.cues_changed.connect(self._refresh)
        doc.selection_changed.connect(self._show_selection)
        self._load()

    # --- getting lyrics in --------------------------------------------------
    def _source_tab(self) -> QWidget:
        f = self.source = Form()
        f.add(label("Song language", "heading"))
        self.language = Segmented(LANGUAGES, {k: f"Songs sung in {v}" for k, v in LANGUAGES.items()})
        self.language.changed.connect(self._set_language)
        f.add(self.language)

        f.heading("If you have the lyrics")
        f.add(label("Paste them in English letters or the original script. Each line becomes a caption.", "muted", True))
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Njan ninne kandu\nഞാൻ നിന്നെ കണ്ടു")
        self.text.setMinimumHeight(150)
        self.text.setAccessibleName("Pasted lyrics")
        self.text.setToolTip("Paste the lyrics here. Leave a line break where a caption should end.")
        self.text.textChanged.connect(self._text_changed)
        f.add(self.text)
        self.convert = button("Write in English letters", self._convert, tip="Change pasted Malayalam, Tamil or Hindi script to English letters.\nThe words stay the same; nothing is translated.")
        f.add(self.convert)
        self.partial = QCheckBox("Only part of the song is sung")
        self.partial.setToolTip("Leaves out lines that are not sung instead of squeezing them all in")
        f.add(self.partial)
        self.align_button = button("Time these lyrics", self.align.emit, primary=True, tip="Find the moment each pasted word is sung")
        f.add(self.align_button)

        f.heading("If you do not")
        f.add(label("Listen to the singing and write down what is heard. Expect to correct some words, "
                    "more so in Malayalam and Tamil.", "muted", True))
        self.model = QComboBox()
        self.model.setAccessibleName("Speech model")
        self.model.setToolTip("Who does the listening. The first one is usually best for your language.")
        self.model.setMinimumContentsLength(10)
        self.model.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.model.currentIndexChanged.connect(self._explain_model)
        f.add(labelled("Model", self.model))
        self.model_hint = label("", "muted", True)
        f.add(self.model_hint)
        self.transcribe_button = button("Write down the lyrics", self.transcribe.emit, primary=True, tip="Listen to the singing and type what is heard")
        f.add(self.transcribe_button)

        f.heading("Options")
        self.separate = QCheckBox("Separate the voice first")
        self.separate.setChecked(True)
        self.separate.setToolTip("Slower, but much better for songs")
        f.add(self.separate)
        self.gpu = QCheckBox("Use the graphics card")
        self.gpu.setToolTip("Much faster if you have an NVIDIA card")
        self.gpu.setChecked(True)
        f.add(self.gpu)
        self.gpu_hint = label("Checking this computer…", "muted", True)
        f.add(self.gpu_hint)
        self.length = QComboBox()
        self.length.setAccessibleName("Caption length")
        self.length.setToolTip("How many words to show at once. Short ones suit upright videos.")
        for name, limits in {"Short, up to 3 words": (3, 18), "Medium, up to 6 words": (6, 30),
                             "Whole lines": (14, 64)}.items():
            self.length.addItem(name, limits)
        self.length.setCurrentIndex(1)
        f.add(labelled("Captions", self.length))
        f.finish()
        return f

    def fill_models(self):
        lang = self.doc.project.language
        self.model.blockSignals(True)
        self.model.clear()
        for m in models.trained():
            if m["language"] == lang:
                self.model.addItem(f"Yours, {m['name'][3:]}", m["path"])
        for repo in models.TUNED[lang]:
            self.model.addItem(f"{LANGUAGES[lang]}, by {repo.split('/')[0]}", repo)
        for name, (text, _) in models.GENERAL.items():
            self.model.addItem(text, name)
        self.model.addItem("Another model…", "custom")
        want = models.active_for(lang) or models.TUNED[lang][0]
        self.model.setCurrentIndex(max(0, self.model.findData(want)))
        self.model.blockSignals(False)
        self._explain_model()

    def _explain_model(self):
        name = self.model.currentData()
        if name == "custom":
            text = ask_text(self, "Another model", "Hugging Face name or folder of a Whisper model:")
            if text:
                self.model.insertItem(0, text, text)
                self.model.setCurrentIndex(0)
            else:
                self.model.setCurrentIndex(self.model.findData(models.TUNED[self.doc.project.language][0]))
            return
        mine = next((m for m in models.trained() if m["path"] == name), None)
        if name in models.GENERAL:
            hint = models.GENERAL[name][1]
        elif mine:
            hint = f"Trained here on {mine['clips']} clips. Letters wrong in testing: {mine['cer_after']:.0%}."
        else:
            hint = f"{name} on Hugging Face, tuned for one language. Downloads up to 3 GB once."
        self.model_hint.setText(hint)

    def set_hardware(self, info: dict):
        if info.get("gpu"):
            memory = f", {info['memory_gb']:.0f} GB" if info["memory_gb"] else ""
            self.gpu_hint.setText(info["gpu"] + memory)
            self.gpu.setEnabled(True)
        else:
            self.gpu_hint.setText("No supported graphics card found, so the processor is used.")
            self.gpu.setChecked(False)
            self.gpu.setEnabled(False)
        self.fill_models()

    def _set_language(self, lang: str):
        self.doc.project.language = lang
        self.doc.touch()
        self.fill_models()

    def _text_changed(self):
        text = self.text.toPlainText()
        self.convert.setEnabled(script_of(text) is not None)
        self.align_button.setEnabled(bool(text.strip()) and self.doc.has_sound)
        if text != self.doc.project.lyrics:
            self.doc.project.lyrics = text
            self.doc.touch()
            found = script_of(text)
            if found and found != self.doc.project.language:
                self.language.set(found)
                self._set_language(found)
            # Nobody sings much faster than this; more text means only a part is used.
            if self.doc.media and self.doc.media.duration:
                self.partial.setChecked(len(text) / self.doc.media.duration > 13)

    def _convert(self):
        cursor = self.text.textCursor()
        cursor.select(cursor.SelectionType.Document)
        cursor.insertText(Romanizer(self.doc.learner).text(self.text.toPlainText()))   # keeps Ctrl+Z

    def set_busy(self, busy: bool):
        ready = self.doc.has_sound and not busy
        self.transcribe_button.setEnabled(ready)
        self.align_button.setEnabled(ready and bool(self.text.toPlainText().strip()))

    def job_options(self) -> dict:
        words, chars = self.length.currentData()
        p = self.doc.project
        return dict(video=p.file_of(p.sung()) if p.sung() else p.video, language=self.doc.project.language, model=self.model.currentData(),
                    separate=self.separate.isChecked(), gpu=self.gpu.isChecked(), max_words=words, max_chars=chars,
                    lyrics=self.text.toPlainText(), partial=self.partial.isChecked())

    # --- captions -----------------------------------------------------------
    def _captions_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("panel")
        col = QVBoxLayout(w)
        col.setContentsMargins(0, 6, 0, 0)
        self.empty = QLabel("No captions yet. Add lyrics in the Lyrics tab, or press the plus button "
                            "in the toolbar to type one.")
        self.empty.setProperty("role", "muted")
        self.empty.setWordWrap(True)
        self.empty.setContentsMargins(16, 10, 16, 10)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.model_view = CueModel(self.doc)
        self.list = QListView()
        self.list.setModel(self.model_view)
        self.list.setItemDelegate(CueDelegate(self))
        self.list.setMouseTracking(True)
        self.list.setResizeMode(QListView.ResizeMode.Adjust)
        self.list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed)
        self.list.setAccessibleName("Captions")
        self.list.clicked.connect(self._clicked)
        self.list.selectionModel().selectionChanged.connect(self._list_selected)
        self.hint = label("Double-click a caption to correct it. Type / for a new line.\n"
                          "Underlined words are the ones to check.", "muted", True)
        self.hint.setContentsMargins(16, 6, 16, 8)
        col.addWidget(self.empty)
        col.addWidget(self.list, 1)
        col.addWidget(self.hint)
        return w

    def _load(self):
        self.language.set(self.doc.project.language)
        self.text.blockSignals(True)
        self.text.setPlainText(self.doc.project.lyrics)
        self.text.blockSignals(False)
        self.fill_models()
        self._text_changed()
        self.set_busy(False)
        self._refresh()
        self.setCurrentIndex(1 if self.doc.project.cues else 0)

    def _refresh(self):
        self.model_view.layoutChanged.emit()
        some = bool(self.doc.project.cues)
        self.empty.setVisible(not some)
        self.list.setVisible(some)
        self.hint.setVisible(some)
        self._show_selection()

    def _show_selection(self):
        sm = self.list.selectionModel()
        sm.blockSignals(True)
        sm.clearSelection()
        for row, c in enumerate(self.doc.project.cues):
            if c.id in self.doc.selection:
                index = self.model_view.index(row)
                sm.select(index, sm.SelectionFlag.Select)
                if len(self.doc.selection) == 1:
                    sm.setCurrentIndex(index, sm.SelectionFlag.NoUpdate)
                    self.list.scrollTo(index)
        sm.blockSignals(False)
        self.list.viewport().update()

    def _list_selected(self, *_):
        rows = sorted(i.row() for i in self.list.selectionModel().selectedIndexes())
        self.doc.select([self.doc.project.cues[r].id for r in rows if r < len(self.doc.project.cues)])

    def _clicked(self, index):
        cue = index.data(Qt.ItemDataRole.UserRole)
        if cue and len(self.doc.selection) == 1:
            self.seek.emit(cue.start + 0.001)

    def edit_cue(self, cue_id: str):
        self.setCurrentIndex(1)
        for row, c in enumerate(self.doc.project.cues):
            if c.id == cue_id:
                index = self.model_view.index(row)
                self.list.scrollTo(index)
                self.list.setFocus()
                self.list.setCurrentIndex(index)
                self.list.edit(index)

    def show_control(self, widget: QWidget):
        self.setCurrentIndex(0)
        self.source.ensureWidgetVisible(widget, 0, 60)

    def set_time(self, t: float, playing: bool):
        self.t = t
        row = next((i for i, c in enumerate(self.doc.project.cues) if c.start <= t < c.end), -1)
        if row != self._row and row >= 0 and playing and self.currentIndex() == 1:
            self.list.scrollTo(self.model_view.index(row), QAbstractItemView.ScrollHint.EnsureVisible)
        self._row = row
        if self.currentIndex() == 1:
            self.list.viewport().update()
