"""Right side: look, movement, sound and exact timing."""

from __future__ import annotations

from dataclasses import asdict

from PySide6.QtCore import QRectF, QSignalBlocker, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QLinearGradient, QPainter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QGridLayout, QHeaderView, QPushButton,
                               QSizePolicy, QTableWidget, QTableWidgetItem, QTabWidget, QWidget)

from ..core.lyricfile import clock
from ..core.model import AudioFx, Cue, Style, Word
from ..media import effects
from ..render import fonts
from ..render.captions import CaptionPainter
from . import soft, theme
from .document import Document
from .presets import KEEP, PRESETS
from .widgets import ColorRow, Form, Segmented, SliderRow, SoftButton, button, label, labelled

WEIGHTS = {"Light": 300, "Regular": 400, "Medium": 500, "Semibold": 600, "Bold": 700, "Extra bold": 800, "Black": 900}


class FontBox(QComboBox):
    """Shows each font on the video while the list is browsed; Esc puts the old one back."""

    tried = Signal(str, str)     # font, and an id shared by one visit to the list

    def __init__(self):
        super().__init__()
        self._visits, self._before, self._chosen = 0, "", False
        self.highlighted.connect(lambda i: self.tried.emit(self.itemText(i), str(self._visits)))
        self.activated.connect(self._choose)

    def showPopup(self):
        self._visits += 1
        self._before, self._chosen = self.currentText(), False
        super().showPopup()

    def hidePopup(self):
        super().hidePopup()
        QTimer.singleShot(0, self._closed)      # "activated" arrives just after this

    def _choose(self, i: int):
        self._chosen = True
        self.tried.emit(self.itemText(i), str(self._visits))

    def _closed(self):
        if not self._chosen and self._before:
            self._chosen = True
            self.tried.emit(self._before, str(self._visits))

    def wheelEvent(self, e):
        e.ignore()


class PresetTile(QPushButton):
    """A look drawn with the real caption painter, singing when hovered."""

    painter = CaptionPainter()

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self.style_ = Style(**{**PRESETS[name], "size": Style(**PRESETS[name]).size * 4.2, "y": 0.5, "x": 0.5, "width": 1})
        self.setFixedHeight(84)
        self.setToolTip(name)
        self.setAccessibleName(f"{name} look")
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.t = 0.62
        self._timer = None

    def enterEvent(self, _):
        self.t = 0.0
        self._timer = self.startTimer(33)

    def leaveEvent(self, _):
        self._stop()

    def hideEvent(self, _):
        self._stop()

    def _stop(self):
        if self._timer is not None:
            self.killTimer(self._timer)
            self._timer = None
        self.t = 0.62
        self.update()

    def timerEvent(self, _):
        self.t = (self.t + 0.033) % 1.7
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        plate = QRectF(self.rect()).adjusted(4, 3, -4, -6)
        soft.raised(p, plate, 13, 3, "#FFFFFF" if self.underMouse() else "#F4F9FE")
        r = plate.adjusted(4, 4, -4, -20)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        g.setColorAt(0, QColor("#7F92CC"))
        g.setColorAt(1, QColor("#4C4F8C"))
        p.setBrush(g)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawRoundedRect(r, 10, 10)
        cue = Cue([Word("njan", 0.05, 0.5), Word("nee", 0.5, 1.2)], -0.4, 1.7)
        p.save()
        p.setClipPath(soft.rounded(r, 10))
        p.translate(r.topLeft())
        self.painter.paint(p, cue, self.style_, self.t, round(r.width()), round(r.height()))
        p.restore()
        f = QFont(theme.UI_FONT)
        f.setPixelSize(11)
        p.setFont(f)
        p.setOpacity(1)
        p.setPen(QColor(theme.TEXT))
        p.drawText(plate.adjusted(6, 0, -6, -4), Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignHCenter, self.name)
        if self.hasFocus():
            soft.focus(p, plate, 13)


class Inspector(QTabWidget):
    bypass_changed = Signal()

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        self.setObjectName("panel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setMinimumWidth(336)
        self._style: dict[str, object] = {}
        self._fx: dict[str, SliderRow] = {}
        self.addTab(self._look(), "Look")
        self.addTab(self._motion(), "Motion")
        self.addTab(self._audio(), "Audio")
        self.addTab(self._timing(), "Timing")
        for s in (doc.style_changed, doc.project_changed, doc.selection_changed):
            s.connect(self._show_style)
        for s in (doc.fx_changed, doc.project_changed):
            s.connect(self._show_fx)
        for s in (doc.selection_changed, doc.cues_changed, doc.project_changed):
            s.connect(self._show_timing)
        self._show_style()
        self._show_fx()
        self._show_timing()

    # --- binding helpers ----------------------------------------------------
    def _bind(self, form: Form, key: str, widget, wrap: str = ""):
        self._style[key] = widget
        widget.changed.connect(lambda v, k=key: self.doc.set_style({k: v}))
        form.add(labelled(wrap, widget) if wrap else widget)
        return widget

    def _slider(self, form, key, text, lo, hi, step=1.0, suffix="", scale=1.0, tip=""):
        return self._bind(form, key, SliderRow(text, lo, hi, step, suffix, getattr(Style(), key), scale, tip))

    # --- look ---------------------------------------------------------------
    def _look(self) -> QWidget:
        f = Form()
        self.scope = [Segmented({"all": "All captions", "selected": "Selected only"}) for _ in range(2)]
        for s in self.scope:
            s.changed.connect(self._set_scope)
        f.add(self.scope[0])
        self.reset = button("Match the other captions", self._clear_overrides)
        f.add(self.reset)

        f.heading("Ready-made looks")
        grid = QWidget()
        g = QGridLayout(grid)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(2)
        for i, name in enumerate(PRESETS):
            tile = PresetTile(name)
            tile.clicked.connect(lambda _=False, n=name: self._apply_preset(n))
            g.addWidget(tile, i // 2, i % 2)
        f.add(grid)

        f.heading("Type")
        self.font_box = FontBox()
        self.font_box.setAccessibleName("Font")
        self.font_box.setMinimumContentsLength(8)
        self.font_box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.font_box.setMaxVisibleItems(16)
        self._fill_fonts()
        self.font_box.tried.connect(self._try_font)
        f.add(labelled("Font", self.font_box))
        self.weight = QComboBox()
        self.weight.setAccessibleName("Weight")
        for name, value in WEIGHTS.items():
            self.weight.addItem(name, value)
        self.weight.activated.connect(lambda _: self.doc.set_style({"weight": self.weight.currentData()}))
        f.add(labelled("Weight", self.weight))
        self._slider(f, "size", "Size", 2, 25, 0.1, " %")
        self._bind(f, "case", Segmented({"none": "As is", "lower": "aa", "title": "Aa", "upper": "AA"}), "Letters")
        self.italic = QCheckBox("Italic")
        self.italic.toggled.connect(lambda v: self.doc.set_style({"italic": v}))
        f.add(labelled("", self.italic))
        self._slider(f, "letter_spacing", "Letter space", -8, 30, 0.5, " %")
        self._slider(f, "line_height", "Line space", 0.8, 2, 0.05)
        f.add(button("Add a font file…", self._add_font))

        f.heading("Colour")
        self._bind(f, "color", ColorRow("Text"))
        self._bind(f, "active_color", ColorRow("Being sung"))
        self._bind(f, "sung_color", ColorRow("Already sung"))

        f.heading("Outline and shadow")
        self._slider(f, "outline", "Outline", 0, 20, 0.5, " %")
        self._bind(f, "outline_color", ColorRow("Outline colour", True))
        self._slider(f, "shadow", "Shadow drop", 0, 20, 0.5, " %")
        self._slider(f, "shadow_blur", "Shadow blur", 0, 50, 1, " %")
        self._bind(f, "shadow_color", ColorRow("Shadow colour", True))

        f.heading("Background")
        self.box = QCheckBox("Panel behind the words")
        self.box.toggled.connect(lambda v: self.doc.set_style({"box": v}))
        f.add(self.box)
        self._bind(f, "box_color", ColorRow("Panel colour", True))
        self._slider(f, "box_pad", "Padding", 0, 120, 1, " %")
        self._slider(f, "box_radius", "Roundness", 0, 100, 1, " %")

        f.heading("Place")
        f.add(label("Or drag the caption in the preview. Hold Alt to turn off snapping.", "muted", True))
        places = QWidget()
        row = QGridLayout(places)
        row.setContentsMargins(0, 0, 0, 0)
        for i, (text, y) in enumerate({"Top": 0.2, "Middle": 0.5, "Lower": 0.58, "Bottom": 0.86}.items()):
            b = SoftButton(text, "choice")
            b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _=False, y=y: self.doc.set_style({"x": 0.5, "y": y}, "Place caption"))
            row.addWidget(b, 0, i)
        f.add(places)
        self._slider(f, "x", "Across", 0, 100, 0.5, " %", 100)
        self._slider(f, "y", "Down", 0, 100, 0.5, " %", 100)
        self._slider(f, "width", "Text width", 15, 100, 1, " %", 100)
        self._bind(f, "align", Segmented({"left": "Left", "center": "Centre", "right": "Right"}, icons=True), "Align")
        f.finish()
        return f

    def _fill_fonts(self):
        self.font_box.clear()
        db = [n for n in QFontDatabase.families(QFontDatabase.WritingSystem.Latin) if n not in fonts.FEATURED]
        for i, name in enumerate(fonts.FEATURED + sorted(db)):
            self.font_box.addItem(name)
            self.font_box.setItemData(i, QFont(name, 13), Qt.ItemDataRole.FontRole)
        self.font_box.insertSeparator(len(fonts.FEATURED))

    def _try_font(self, name: str, visit: str):
        if name and name != self.doc.current_style().font:
            self.doc.set_style({"font": name}, "Change font", "once:font" + visit)

    def _add_font(self):
        path, _ = QFileDialog.getOpenFileName(self, "Add a font", "", "Fonts (*.ttf *.otf)")
        if path:
            names = fonts.add_font(path)
            if names:
                self._fill_fonts()
                self.doc.set_style({"font": names[0]}, "Change font")
            else:
                self.doc.notice.emit("That file is not a font this app can read.")

    def _apply_preset(self, name: str):
        style = asdict(Style(**PRESETS[name]))
        for k in KEEP:
            if k not in PRESETS[name]:
                style.pop(k)
        self.doc.set_style(style, f"Apply {name}", "preset:" + name)

    def _set_scope(self, scope: str):
        if scope == "selected" and not self.doc.selection:
            self.doc.notice.emit("Select a caption first, then style it on its own.")
            scope = "all"
        self.doc.style_scope = scope
        self._show_style()

    def _clear_overrides(self):
        with self.doc.edit("Match style", "cues"):
            for c in self.doc.selected():
                c.style = {}
        self.doc.style_changed.emit()

    def _show_style(self):
        if self.doc.style_scope == "selected" and not self.doc.selection:
            self.doc.style_scope = "all"
        for seg in self.scope:
            seg.set(self.doc.style_scope)
        self.reset.setVisible(any(c.style for c in self.doc.selected()))
        s = self.doc.current_style()
        for key, w in self._style.items():
            w.set(getattr(s, key))
        with QSignalBlocker(self.font_box), QSignalBlocker(self.weight), QSignalBlocker(self.italic), \
                QSignalBlocker(self.box), QSignalBlocker(self.enter), QSignalBlocker(self.leave):
            i = self.font_box.findText(s.font)
            if i < 0:                      # from another computer: keep the name, say so
                self.font_box.insertItem(0, s.font)
                self.font_box.setItemData(0, "This font is not installed here", Qt.ItemDataRole.ToolTipRole)
                i = 0
            if not self.font_box.view().isVisible():
                self.font_box.setCurrentIndex(i)
            nearest = min(range(len(WEIGHTS)), key=lambda k: abs(self.weight.itemData(k) - s.weight))
            self.weight.setCurrentIndex(nearest)
            self.italic.setChecked(s.italic)
            self.box.setChecked(s.box)
            self.enter.setCurrentIndex(self.enter.findData(s.enter))
            self.leave.setCurrentIndex(self.leave.findData(s.leave))
        self._style["word_box_color"].setVisible(s.karaoke == "box")

    # --- motion -------------------------------------------------------------
    def _motion(self) -> QWidget:
        f = Form()
        f.add(self.scope[1])
        f.heading("As each word is sung")
        w = _ChoiceGrid({
            "none": ("Nothing", "Plain captions"), "word": ("Change colour", "The word switches colour"),
            "fill": ("Fill", "Colour sweeps across the word"), "box": ("Marker", "A box follows the voice"),
            "pop": ("Pop", "The word grows for a moment"), "reveal": ("Appear", "Words show up as they are sung")})
        self._bind(f, "karaoke", w)
        self._bind(f, "word_box_color", ColorRow("Marker colour", True))

        f.heading("Captions coming and going")
        self.enter, self.leave = QComboBox(), QComboBox()
        for box, name, options in ((self.enter, "enter", {"none": "Cut", "fade": "Fade", "rise": "Rise", "pop": "Pop"}),
                                   (self.leave, "leave", {"none": "Cut", "fade": "Fade"})):
            for k, text in options.items():
                box.addItem(text, k)
            box.activated.connect(lambda _, b=box, n=name: self.doc.set_style({n: b.currentData()}))
        self.enter.setAccessibleName("How captions arrive")
        self.leave.setAccessibleName("How captions leave")
        f.add(labelled("Arrive", self.enter))
        f.add(labelled("Leave", self.leave))
        self._slider(f, "anim", "Duration", 0, 1, 0.05, " s")
        f.finish()
        return f

    # --- audio --------------------------------------------------------------
    def _audio(self) -> QWidget:
        f = Form()
        self.fx_on = QCheckBox("Use these changes")
        self.fx_on.setToolTip("Turn off to hear the original")
        self.fx_on.toggled.connect(lambda v: self.doc.set_fx({"enabled": v}, "Compare audio"))
        f.add(self.fx_on)
        self.fx_preset = QComboBox()
        self.fx_preset.setAccessibleName("Audio preset")
        self.fx_preset.addItem("Choose…")
        self.fx_preset.addItems(effects.PRESETS)
        self.fx_preset.activated.connect(self._apply_fx)
        f.add(labelled("Start from", self.fx_preset))

        def knob(key, text, lo, hi, step=1.0, suffix="", scale=1.0, tip=""):
            row = SliderRow(text, lo, hi, step, suffix, getattr(AudioFx(), key), scale, tip, hue)
            row.changed.connect(lambda v, k=key: self.doc.set_fx({k: v}))
            self._fx[key] = row
            f.add(row)

        hue = "violet"
        f.heading("Pitch and speed")
        knob("pitch", "Pitch", -12, 12, 0.5, " st", tip="In semitones; 12 is one octave")
        knob("tempo", "Speed", 50, 200, 1, " %", 100, "The video and captions follow the sound")
        self.fx_note = label("", "muted", True)
        f.add(self.fx_note)
        self.fx_note.hide()
        hue = "blue"
        f.heading("Space")
        knob("reverb", "Reverb", 0, 100, 1, " %", 100)
        knob("reverb_size", "Room size", 0, 100, 1, " %", 100)
        knob("reverb_damping", "Softness", 0, 100, 1, " %", 100)
        knob("echo", "Echo", 0, 80, 1, " %", 100)
        knob("echo_time", "Echo gap", 0.05, 1, 0.01, " s")
        knob("echo_feedback", "Echo repeats", 0, 85, 1, " %", 100)
        hue = "orange"
        f.heading("Tone")
        knob("bass", "Bass", -15, 15, 0.5, " dB")
        knob("presence", "Voice", -15, 15, 0.5, " dB")
        knob("treble", "Treble", -15, 15, 0.5, " dB")
        knob("highpass", "Cut rumble", 20, 400, 5, " Hz")
        hue = "pink"
        f.heading("Compression")
        self.comp = QCheckBox("Even out loud and quiet parts")
        self.comp.toggled.connect(lambda v: self.doc.set_fx({"comp_on": v}))
        f.add(self.comp)
        knob("comp_threshold", "Threshold", -50, 0, 1, " dB")
        knob("comp_ratio", "Ratio", 1, 20, 0.5, " : 1")
        knob("comp_attack", "Attack", 0.5, 100, 0.5, " ms")
        knob("comp_release", "Release", 20, 800, 10, " ms")
        knob("comp_makeup", "Make-up", 0, 18, 0.5, " dB")
        hue = "violet"
        f.heading("Level")
        knob("gain", "Volume", -24, 18, 0.5, " dB")
        self.limiter = QCheckBox("Prevent clipping")
        self.limiter.toggled.connect(lambda v: self.doc.set_fx({"limiter": v}))
        f.add(self.limiter)
        f.finish()
        return f

    def _apply_fx(self, i: int):
        if i > 0:
            name = self.fx_preset.itemText(i)
            self.doc.set_fx(asdict(AudioFx(**effects.PRESETS[name])), f"Apply {name}")

    def _show_fx(self):
        fx = self.doc.project.fx
        for key, row in self._fx.items():
            row.set(getattr(fx, key))
        for w, v in ((self.fx_on, fx.enabled), (self.comp, fx.comp_on), (self.limiter, fx.limiter)):
            with QSignalBlocker(w):
                w.setChecked(v)
        for key in ("comp_threshold", "comp_ratio", "comp_attack", "comp_release", "comp_makeup"):
            self._fx[key].setEnabled(fx.comp_on)
        for key in ("reverb_size", "reverb_damping"):
            self._fx[key].setEnabled(fx.reverb > 0)
        for key in ("echo_time", "echo_feedback"):
            self._fx[key].setEnabled(fx.echo > 0)
        with QSignalBlocker(self.fx_preset):
            match = next((n for n, v in effects.PRESETS.items() if AudioFx(**v) == fx), None)
            self.fx_preset.setCurrentIndex(self.fx_preset.findText(match) if match else 0)

    def set_processing(self, busy: bool):
        self.fx_note.setText("Working out the new sound…")
        self.fx_note.setVisible(busy)

    # --- timing -------------------------------------------------------------
    def _timing(self) -> QWidget:
        f = Form()
        self.time_hint = label("", "muted", True)
        f.add(self.time_hint)
        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["Word", "Starts", "Ends"])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for i in (1, 2):
            self.table.setColumnWidth(i, 80)
        self.table.setMinimumHeight(260)
        self.table.setAccessibleName("Word times")
        self.table.itemChanged.connect(self._table_edited)
        f.add(self.table)
        self.even = button("Spread the words evenly", self._even)
        f.add(self.even)
        f.finish()
        return f

    def _show_timing(self):
        cues = self.doc.selected()
        one = cues[0] if len(cues) == 1 else None
        self.table.setVisible(one is not None)
        self.even.setEnabled(bool(cues))
        self.time_hint.setText(
            f"Caption from {clock(one.start)} to {clock(one.end)}. Type exact times, or drag word edges in the timeline."
            if one else f"{len(cues)} captions selected." if cues else "Select a caption to see when each word is sung.")
        if one is None:
            return
        with QSignalBlocker(self.table):
            self.table.setRowCount(len(one.words))
            for r, w in enumerate(one.words):
                for c, text in enumerate((w.text, f"{w.start:.3f}", f"{w.end:.3f}")):
                    self.table.setItem(r, c, QTableWidgetItem(text))

    def _table_edited(self, item: QTableWidgetItem):
        cues = self.doc.selected()
        if len(cues) != 1:
            return
        cue, r = cues[0], item.row()
        if item.column() == 0:
            text = "".join(item.text().split())
            if text:
                parts = [w.text for w in cue.words]
                parts[r] = text
                self.doc.set_text(cue.id, "".join(p + ("\n" if w.br else " ") for p, w in zip(parts, cue.words)).strip())
            else:
                self._show_timing()
            return
        try:
            t = float(item.text().replace(",", "."))
        except ValueError:
            self._show_timing()
            return
        with self.doc.edit("Time word", "cues"):
            setattr(cue.words[r], "start" if item.column() == 1 else "end", t)
            cue.fit_words()
        self._show_timing()

    def _even(self):
        with self.doc.edit("Spread words", "cues"):
            for c in self.doc.selected():
                c.retime_evenly()

    def sizeHint(self):
        return QSize(340, 600)


class _ChoiceGrid(QWidget):
    """Two columns of choices, for sets too long for one row."""

    changed = Signal(str)

    def __init__(self, options: dict[str, tuple[str, str]]):
        super().__init__()
        g = QGridLayout(self)
        g.setContentsMargins(0, 0, 0, 0)
        g.setSpacing(2)
        self._buttons = {}
        for i, (key, (text, tip)) in enumerate(options.items()):
            b = SoftButton(text, "choice")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            b.setToolTip(tip)
            b.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            g.addWidget(b, i // 2, i % 2)
            self._buttons[key] = b

    def set(self, key: str):
        if key in self._buttons:
            self._buttons[key].setChecked(True)
