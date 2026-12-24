"""Colour and shape of the picture."""

from __future__ import annotations

from dataclasses import asdict

from PySide6.QtCore import QElapsedTimer, QSignalBlocker, Signal
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QCheckBox, QComboBox, QHBoxLayout, QWidget

from ..core.model import Grade
from ..media.grade import PRESETS
from .charts import CHANNELS, CurveEditor
from .document import Document
from .widgets import Form, Segmented, SliderRow, button, label, labelled

SLIDERS = {
    "Light": {
        "brightness": ("Brightness", "Lighter or darker overall. Bright parts are held back so they keep their detail."),
        "contrast": ("Contrast", "Pushes dark and bright apart for more punch, or together for a softer look."),
        "highlights": ("Highlights", "Changes only the bright parts, such as sky or a lit face."),
        "shadows": ("Shadows", "Changes only the dark parts. Raise it to see into a dark room.")},
    "Colour": {
        "saturation": ("Saturation", "Strength of colour. All the way down is black and white."),
        "warmth": ("Warmth", "Right is golden like evening sun, left is blue like early morning."),
        "tint": ("Tint", "Corrects a green or pink cast. Tube lights often need a little to the right.")},
    "Finish": {
        "sharpness": ("Sharpness", "Makes edges crisper. A little helps phone video; a lot looks harsh."),
        "vignette": ("Vignette", "Darkens the edges to draw the eye in. Left makes them lighter instead."),
        "vignette_size": ("Vignette size", "How much of the middle stays clear.")},
}


class ColourPage(Form):
    compare = Signal(bool)          # show the untouched picture for a moment

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        self.rows: dict[str, SliderRow] = {}
        self._clock = QElapsedTimer()
        self._clock.start()
        self.on = QCheckBox("Use these changes")
        self.on.setToolTip("Turn off to compare with the original picture")
        self.on.toggled.connect(lambda v: doc.set_grade({"enabled": v}, "Compare picture"))
        self.add(self.on)
        self.preset = QComboBox()
        self.preset.addItem("Choose…")
        self.preset.addItems(PRESETS)
        self.preset.setAccessibleName("Colour look")
        self.preset.setToolTip("A ready-made look to start from. You can change every part of it.")
        self.preset.activated.connect(self._preset)
        self.add(labelled("Start from", self.preset))
        for title, rows in SLIDERS.items():
            if title == "Finish":
                self._curves()
            self.heading(title)
            for key, (text, tip) in rows.items():
                low = 0 if key in ("sharpness", "vignette_size") else -100
                row = SliderRow(text, low, 100, 1, "", getattr(Grade(), key), tip=tip,
                                hue={"Light": "orange", "Colour": "pink"}.get(title, "violet"))
                row.changed.connect(lambda v, k=key: doc.set_grade({k: v}))
                self.rows[key] = row
                self.add(row)
        self.column.addSpacing(8)
        self.add(button("Back to the original picture", self._reset, tip="Undo every picture adjustment"))
        self.finish()
        for s in (doc.grade_changed, doc.project_changed):
            s.connect(self._show)
        self._show()

    def _curves(self):
        self.heading("Curves")
        self.channel = Segmented(CHANNELS, {
            "rgb": "Brightness of the whole picture", "r": "Red only: up adds red, down adds cyan",
            "g": "Green only: up adds green, down adds pink", "b": "Blue only: up adds blue, down adds yellow"})
        self.channel.set("rgb")
        self.add(self.channel)
        self.curve = CurveEditor()
        self.channel.changed.connect(self.curve.set_channel)
        self.curve.changed.connect(lambda c, visit: self.doc.set_grade({"curves": c}, "Bend curve", "once:curve" + visit))
        self.add(self.curve)
        self.add(button("Straighten this curve", self._straighten, tip="Remove every point from the curve shown"))

    def _straighten(self):
        self.doc.set_grade({"curves": {**self.doc.project.grade.curves, self.curve.channel: [[0.0, 0.0], [1.0, 1.0]]}}, "Straighten curve")

    def _preset(self, i: int):
        if i > 0:
            name = self.preset.itemText(i)
            self.doc.set_grade(asdict(Grade.from_dict(PRESETS[name])), f"Apply {name}")

    def _reset(self):
        self.doc.set_grade(asdict(Grade()), "Reset picture")

    def picture(self, img: QImage):
        """The frame on screen changed; the histogram follows a few times a second."""
        if self.isVisible() and self._clock.elapsed() > 120:
            self._clock.restart()
            self.curve.set_picture(img)

    def _show(self):
        g = self.doc.project.grade
        with QSignalBlocker(self.on), QSignalBlocker(self.preset):
            self.on.setChecked(g.enabled)
            match = next((n for n, v in PRESETS.items() if Grade.from_dict(v) == g), None)
            self.preset.setCurrentIndex(self.preset.findText(match) if match else 0)
        for key, row in self.rows.items():
            row.set(getattr(g, key))
        self.rows["vignette_size"].setEnabled(bool(g.vignette))
        if self.curve._drag is None:
            self.curve.set(g.curves)


class ShapePage(Form):
    phone_chosen = Signal(str)

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        self.add(label("The shape of the finished video. Captions keep their place in the new shape.", "muted", True))
        self.shape = Segmented({"original": "Same", "9:16": "9:16", "4:5": "4:5", "1:1": "1:1", "16:9": "16:9"}, {
            "original": "Keep the shape the video was filmed in", "9:16": "Upright: Reels, Shorts and Stories",
            "4:5": "Slightly upright: Instagram feed", "1:1": "Square: Instagram feed and Shorts",
            "16:9": "Wide: normal YouTube videos and TVs"})
        self.shape.changed.connect(lambda v: doc.set_frame(shape=v))
        self.add(self.shape)
        self.size = label("", "muted", True)
        self.add(self.size)
        self.heading("Fitting the picture")
        self.fill = Segmented({"crop": "Fill", "blur": "Blurred sides", "black": "Black sides"}, {
            "crop": "The picture covers the whole frame and its edges are cut off",
            "blur": "The whole picture stays, with a blurred copy behind it",
            "black": "The whole picture stays, with black beside it"})
        self.fill.changed.connect(lambda v: doc.set_frame(fill=v))
        self.add(self.fill)
        self.pan = SliderRow("Keep part", 0, 100, 1, " %", 0.5, 100, "Which part of the picture to keep when its edges are cut off")
        self.pan.changed.connect(lambda v: doc.set_frame(pan=v))
        self.add(self.pan)
        self.heading("See it on a phone")
        self.phone = Segmented({"off": "Off", "upright": "Upright", "sideways": "Sideways"}, {
            "off": "Show only the video", "upright": "Show the video on a phone held upright",
            "sideways": "Show the video on a phone turned on its side"})
        self.phone.set("off")
        self.phone.changed.connect(lambda v: self.phone_chosen.emit("" if v == "off" else v))
        self.add(self.phone)
        self.heading("Turn and place")
        self.which = label("", "muted", True)
        self.add(self.which)
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        self.left = button("Left", lambda: self._turn(-90), tip="A quarter turn to the left")
        self.right = button("Right", lambda: self._turn(90), tip="A quarter turn to the right")
        for b in (self.left, self.right):
            line.addWidget(b, 1)
        self.add(labelled("Turn", row))
        self.flip = QCheckBox("Mirror")
        self.flip.setToolTip("Swap left and right, as in a selfie")
        self.flip.clicked.connect(lambda _: self._mirror())
        self.add(self.flip)
        self.places = {}
        for key, text, lo, hi, default, tip in (
                ("zoom", "Zoom", 10, 400, 1.0, "Above 100 % goes closer, below leaves black around the picture"),
                ("x", "Across", -100, 100, 0.0, "Move the picture left or right"),
                ("y", "Up or down", -100, 100, 0.0, "Move the picture. Right is down, left is up")):
            one = self.places[key] = SliderRow(text, lo, hi, 1, " %", default, 100, tip)
            one.changed.connect(lambda v, k=key: doc.place_picture(self._shots(), **{k: v}))
            self.add(one)
        self.back = button("Put the picture back", lambda: doc.place_picture(
            self._shots(), turn=0, mirror=False, zoom=1.0, x=0.0, y=0.0), tip="As it was filmed: not turned, mirrored, zoomed or moved")
        self.add(self.back)
        self.finish()
        for s in (doc.frame_changed, doc.project_changed, doc.clips_changed, doc.clip_selected):
            s.connect(self._show)
        self._show()

    def _shots(self) -> list[str]:
        """The chosen clip, or every clip when none is chosen."""
        shots = self.doc.project.shots
        one = [s.id for s in shots if s.id == self.doc.clip]
        return one or [s.id for s in shots]

    def _turn(self, by: int):
        ids = self._shots()
        first = next(s for s in self.doc.project.shots if s.id == ids[0])
        self.doc.place_picture(ids, turn=(first.turn + by) % 360)

    def _mirror(self):
        ids = self._shots()
        self.doc.place_picture(ids, mirror=not next(s for s in self.doc.project.shots if s.id == ids[0]).mirror)

    def _show(self, *_):
        ids = self._shots()
        shot = next((s for s in self.doc.project.shots if ids and s.id == ids[0]), None)
        for w in (self.left, self.right, self.flip, self.back, *self.places.values()):
            w.setEnabled(shot is not None)
        self.which.setText("Changes the clip chosen in the timeline." if len(ids) == 1 and len(self.doc.project.shots) > 1 else
                           "Changes every clip. Click one in the timeline to change only that one."
                           if len(ids) > 1 else "Changes the video.")
        if shot:
            self.flip.setChecked(shot.mirror)
            for key, row in self.places.items():
                row.set(getattr(shot, key))
            self.back.setEnabled(any(s.placed for s in self.doc.project.shots if s.id in ids))
        f, m = self.doc.project.frame, self.doc.media
        self.shape.set(f.shape)
        self.fill.set(f.fill)
        self.pan.set(f.pan)
        filmed = shot.turned(m.width, m.height) if m and shot else (0, 0)
        changed = bool(m and m.has_video and f.size(*filmed) != filmed)
        self.fill.setEnabled(changed)
        self.pan.setEnabled(changed and f.fill == "crop")
        w, h = self.doc.canvas
        self.size.setText(f"The saved video will be {w} by {h} pixels." if w else "Open a video to choose its shape.")


def pages(doc: Document) -> dict[str, QWidget]:
    return {"Colour": ColourPage(doc), "Shape": ShapePage(doc)}
