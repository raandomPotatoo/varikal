"""Get a video ready for YouTube or Instagram.

Posting itself happens on their own pages, or in their apps on the phone. Doing
it from here would need a developer key and access to the user's account.
"""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import QRectF, QSettings, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QPainter
from PySide6.QtWidgets import QCheckBox, QHBoxLayout, QLineEdit, QPlainTextEdit, QTabWidget, QVBoxLayout, QWidget

from ..core.lyricfile import dump_srt
from ..core.model import LANGUAGES, Cue, Frame
from ..media.export import ExportOptions, ExportThread
from ..media.loudness import YOUTUBE
from .chrome import SoftDialog
from .dialogs import reveal
from .phone_link import PhoneDialog
from .preview import paint_camera, paint_phone, phone_glass, phone_in
from .widgets import NoScrollSpin, Segmented, SoftProgress, button, label, labelled

SHORT_LIMIT = 180.0          # seconds, for upright or square videos
CLAIM_LIMIT = 60.0           # a longer Short with a copyright claim is blocked
TITLE_LIMIT, TEXT_LIMIT, TAG_LIMIT = 100, 5000, 500
UPLOAD_PAGE = "https://www.youtube.com/upload"
REELS_PAGE = "https://www.instagram.com/"
REEL_LIMIT = 180.0           # longer ones can be posted but are not shown to people who do not follow you
NAMES = {"long": "youtube", "short": "youtube short", "reel": "reel"}      # goes into the file name
KINDS = {"long": "YouTube video", "short": "YouTube Short", "reel": "Instagram Reel"}


def checks(kind: str, canvas: tuple[int, int], seconds: float) -> list[tuple[bool, str]]:
    """(fine, what to know) for each rule that matters."""
    w, h = canvas
    out = []
    if kind == "short":
        out.append((w <= h, "The shape is right for a Short." if w <= h else
                    "A Short must be upright or square. Choose 9:16 below."))
        out.append((seconds <= SHORT_LIMIT, f"{seconds:.0f} seconds fits; Shorts may be up to 3 minutes." if seconds <= SHORT_LIMIT else
                    f"{seconds:.0f} seconds is too long. Shorts may be up to 3 minutes, so choose a part below."))
        if CLAIM_LIMIT < seconds <= SHORT_LIMIT:
            out.append((False, "Over 1 minute, YouTube blocks a Short that gets a copyright claim. "
                               "For a song you do not own, keep it under 1 minute or upload it as a normal video."))
    elif kind == "reel":
        out.append((w * 16 == h * 9, "The shape fills the screen." if w * 16 == h * 9 else "A Reel looks best at 9:16. Choose it below."))
        out.append((seconds <= REEL_LIMIT, f"{seconds:.0f} seconds fits." if seconds <= REEL_LIMIT else
                    f"{seconds:.0f} seconds is long. Instagram shows Reels of up to 3 minutes to new people."))
    else:
        out.append((w > h or seconds > SHORT_LIMIT, "This will be a normal video." if w > h or seconds > SHORT_LIMIT else
                    "Upright or square videos of up to 3 minutes always become Shorts. Choose 16:9 below for a normal video."))
    return out


def draft(kind: str, name: str, language: str, cues: list[Cue]) -> tuple[str, str, str]:
    """A first title, description and tags to edit."""
    lang = LANGUAGES.get(language, "")
    mix = {"ml": "manglish", "ta": "tanglish", "hi": "hinglish"}.get(language, "lyrics")
    first = cues[0].text.replace("\n", " ") if cues else ""
    title = f"{name} | {lang} lyrics in English letters"[:TITLE_LIMIT]
    tags = [f"{lang.lower()} song", f"{lang.lower()} lyrics", f"{mix} lyrics", "lyrics video"]
    marks = f"#{lang.lower()}song #{mix} #lyrics" + {"short": " #shorts", "reel": " #reels"}.get(kind, "")
    lines = [c.text.replace("\n", " ") for c in cues]
    words = "\n".join(lines) if kind == "long" else first
    text = f"{name}, sung in {lang} with the words in English letters.\n\n" + (f"Lyrics:\n{words}\n\n" if words else "") + marks
    return title, text[:TEXT_LIMIT], ", ".join(tags)[:TAG_LIMIT]


class Sketch(QWidget):
    """The moment in the preview, in the shape chosen here, on a phone."""

    def __init__(self, dialog, preview):
        super().__init__()
        self.dialog, self.preview = dialog, preview
        self.setFixedSize(230, 180)
        self.setToolTip("How the video will look on a phone, at the moment shown in the preview")
        self.setAccessibleName("Preview of the chosen shape")

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        frame = self.dialog.frame()
        w, h = self.dialog.doc.project.canvas(self.dialog.doc.media, frame)
        body, screen = phone_in(QRectF(self.rect()).adjusted(3, 3, -3, -3), w > h)
        paint_phone(p, body, screen)
        k = min(screen.width() / w, screen.height() / h)
        fr = QRectF(0, 0, w * k, h * k)
        fr.moveCenter(screen.center())
        p.save()
        p.setClipPath(phone_glass(screen))
        self.preview.sketch(p, fr, frame)
        p.restore()
        paint_camera(p, screen)


class YouTubeDialog(SoftDialog):
    def __init__(self, doc, player, parent=None):
        super().__init__("Publish", parent)
        self.add_help("Publish")
        self.doc, self.player, self.thread_, self.saved_to = doc, player, None, ""
        self.setMinimumSize(620, 700)
        col = self.body
        self.kind = Segmented(KINDS, {"long": "A wide video, or any video over 3 minutes",
                                      "short": "Upright or square, up to 3 minutes, shown in the Shorts feed",
                                      "reel": "Upright, for Instagram. At most 1080 pixels wide"})
        w, h = doc.canvas
        self.sketch = Sketch(self, parent.preview) if getattr(parent, "preview", None) and doc.media.has_video else None
        self.kind.set("short" if w <= h and doc.length <= SHORT_LIMIT else "long")
        self.kind.changed.connect(self._kind_changed)
        col.addWidget(self.kind)
        tabs = QTabWidget()
        tabs.addTab(self._video_tab(), "Video")
        tabs.addTab(self._words_tab(), "Title and description")
        tabs.setTabToolTip(0, "Shape, length, quality and loudness")
        tabs.setTabToolTip(1, "Text to paste when you post the video")
        col.addWidget(tabs, 1)
        self.bar = SoftProgress()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        col.addWidget(self.bar)
        self.status = label("", "muted", True)
        col.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_button = button("Close", self.reject)
        self.show_button = button("Show file", lambda: reveal(self.saved_to), tip="Open the folder with the finished video")
        self.upload = button("Open YouTube", self._open_page, tip="Copies the title and opens YouTube's upload page in your browser")
        self.phone_button = button("Send to phone", self._to_phone, tip="Scan a code to get the finished video and its description on your phone,\n"
                                                                        "and post it from the app")
        self.go = button("Make the video", self._start, primary=True, tip="Save a copy with the settings this site handles best")
        self.show_button.hide()
        self.phone_button.hide()
        for b in (self.close_button, self.show_button, self.phone_button, self.upload, self.go):
            row.addWidget(b)
        col.addLayout(row)
        self._kind_changed()

    # --- video --------------------------------------------------------------
    def _video_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("panel")
        col = QVBoxLayout(w)
        col.setContentsMargins(6, 12, 6, 6)
        col.setSpacing(10)
        self.notes = label("", "", True)
        self.notes.setTextFormat(Qt.TextFormat.RichText)
        col.addWidget(self.notes)
        self.shape = Segmented({"original": "Same", "9:16": "9:16", "1:1": "1:1", "16:9": "16:9"}, {
            "original": "The shape it has now", "9:16": "Upright, fills a phone", "1:1": "Square", "16:9": "Wide, fills a TV or laptop"})
        frame = self.doc.project.frame
        self.shape.set(frame.shape if frame.shape in ("9:16", "1:1", "16:9") else "original")
        self.shape.changed.connect(lambda _: self._check())
        col.addWidget(labelled("Shape", self.shape))
        self.fill = Segmented({"crop": "Fill", "blur": "Blurred sides", "black": "Black sides"}, {
            "crop": "Cut the edges off to fill the frame", "blur": "Keep the whole picture over a blurred copy",
            "black": "Keep the whole picture with black beside it"})
        self.fill.set(frame.fill)
        self.fill.changed.connect(lambda _: self._check())
        col.addWidget(labelled("Fit", self.fill))
        self.lo, self.hi = self.doc.project.saved_range(self.doc.media)
        self.start, self.end = NoScrollSpin(), NoScrollSpin()
        times = QWidget()
        row = QHBoxLayout(times)
        row.setContentsMargins(0, 0, 0, 0)
        for spin, value, text in ((self.start, self.lo, "from"), (self.end, self.hi, "to")):
            spin.setRange(self.lo, self.hi)
            spin.setDecimals(1)
            spin.setSuffix(" s")
            spin.setValue(value)
            spin.setAccessibleName(f"Save {text}")
            spin.setToolTip("The part of the timeline to save, in seconds")
            spin.valueChanged.connect(lambda _: self._check())
            row.addWidget(label(text, "muted"))
            row.addWidget(spin, 1)
            row.addWidget(button("Playhead", lambda s=spin: s.setValue(self.player.position()), tip="Use the moment shown in the preview"))
        col.addWidget(labelled("Part", times))
        self.sharp = QCheckBox("Enlarge for better quality")
        self.sharp.setChecked(True)
        self.sharp.setToolTip("Saves at 1440 pixels on the shorter side. YouTube tends to give larger uploads a better encoding,\n"
                              "so captions stay crisper. The file is larger and takes longer to make.")
        self.loud = QCheckBox("Set the loudness")
        self.loud.setChecked(True)
        self.loud.setToolTip(f"Brings the sound to {YOUTUBE:.0f} LUFS. YouTube and Instagram turn loud videos down, and quiet ones stay quiet.")
        self.srt = QCheckBox("Also save a subtitle file")
        self.srt.setToolTip("Upload it under Subtitles so viewers can search the words and translate them")
        row, left = QHBoxLayout(), QVBoxLayout()
        for b in (self.sharp, self.loud, self.srt):
            b.toggled.connect(lambda _: self._check())
            left.addWidget(b)
        left.addStretch(1)
        row.addLayout(left, 1)
        if self.sketch:
            row.addWidget(self.sketch)
        col.addLayout(row)
        col.addStretch(1)
        return w

    # --- words --------------------------------------------------------------
    def _words_tab(self) -> QWidget:
        w = QWidget()
        w.setObjectName("panel")
        col = QVBoxLayout(w)
        col.setContentsMargins(6, 12, 6, 6)
        self.title, self.text, self.tags = QLineEdit(), QPlainTextEdit(), QLineEdit()
        self._drafted = True
        for name, field, limit, tip in (
                ("Title", self.title, TITLE_LIMIT, "Put the song's name first; phones show only the first 40 letters or so"),
                ("Description", self.text, TEXT_LIMIT, "The first two lines show without a click. Credit the singer and composer here"),
                ("Tags", self.tags, TAG_LIMIT, "Other spellings people might search for, separated by commas")):
            row = QHBoxLayout()
            count = label("", "muted")
            row.addWidget(label(name, "heading"))
            row.addStretch(1)
            row.addWidget(count)
            read = field.toPlainText if field is self.text else field.text
            row.addWidget(button("Copy", lambda read=read, name=name: self._copy(read(), name), tip=f"Copy the {name.lower()} to paste when you post"))
            col.addLayout(row)
            field.setAccessibleName(name)
            field.setToolTip(tip)
            show = lambda *_, c=count, r=read, n=limit: c.setText(
                f"{len(r())} of {n}" if len(r()) <= n else f"{len(r()) - n} too many")
            field.textChanged.connect(show)
            if field is not self.text:
                field.textEdited.connect(self._edited)
            col.addWidget(field, 1 if field is self.text else 0)
        self.text.textChanged.connect(lambda: self.text.hasFocus() and self._edited())
        return w

    def _edited(self, *_):
        self._drafted = False

    def _copy(self, text: str, name: str):
        QGuiApplication.clipboard().setText(text)
        self.status.setText(f"{name} copied.")

    # --- state --------------------------------------------------------------
    def frame(self) -> Frame:
        return Frame(self.shape.value(), self.fill.value(), self.doc.project.frame.pan)

    def _kind_changed(self, *_):
        kind, m = self.kind.value(), self.doc.media
        if kind in ("short", "reel") and m.width > m.height and self.shape.value() in ("original", "16:9"):
            self.shape.set("9:16")
        if kind == "long" and self.shape.value() in ("9:16", "1:1"):
            self.shape.set("16:9" if m.width <= m.height else "original")
        if self._drafted:       # do not write over the user's own words
            name = Path(self.doc.project.path or self.doc.project.video).stem
            title, text, tags = draft(kind, name, self.doc.project.language, self.doc.project.cues)
            self.title.setText(title)
            self.text.setPlainText(text)
            self.tags.setText(tags)
        reel = kind == "reel"
        self.sharp.setVisible(not reel)         # Instagram makes everything 1080 wide again
        self.srt.setVisible(not reel)
        self.upload.setText("Open Instagram" if reel else "Open YouTube")
        self.upload.setToolTip("Copies the description and opens Instagram in your browser. Posting from the phone gives you more choices" if reel else
                               "Copies the title and opens YouTube's upload page in your browser")
        self._check()

    def seconds(self) -> float:
        return max(0.0, self.end.value() - self.start.value()) / self.doc.project.fx.rate

    def _check(self):
        from . import theme
        size = self.doc.project.canvas(self.doc.media, self.frame())
        self.fill.setEnabled(size != self.doc.project.canvas(self.doc.media, Frame("original")))
        if self.sketch:
            self.sketch.update()
        lines = [f"<p style='margin:3px 0'><span style='color:{theme.GOOD if ok else theme.CHECK}'>{'●' if ok else '▲'}</span>&nbsp; {text}</p>"
                 for ok, text in checks(self.kind.value(), size, self.seconds())]
        self.notes.setText("".join(lines))
        self.go.setEnabled(self.seconds() > 0.5 and self.thread_ is None)
        self.go.setText("Make the video")

    # --- saving -------------------------------------------------------------
    def _start(self):
        p = copy.deepcopy(self.doc.project)
        p.frame = self.frame()
        folder = Path(p.path).parent if p.path else Path(p.video).parent
        out = folder / f"{Path(p.video).stem} {NAMES[self.kind.value()]}.mp4"
        if out.exists() and self.go.text() != "Replace file":
            self.status.setText(f"{out.name} already exists.")
            self.go.setText("Replace file")
            return
        end = None if self.end.value() >= self.hi - 0.05 else self.end.value()
        start = None if self.start.value() <= self.lo + 0.05 else self.start.value()
        self.thread_ = ExportThread(p, ExportOptions(
            str(out), "instagram" if self.kind.value() == "reel" else "youtube", QSettings().value("export/gpu", False, bool), start, end,
            0 if self.kind.value() == "reel" else 1440 if self.sharp.isChecked() else 1080, YOUTUBE if self.loud.isChecked() else None), self)
        self.thread_.progress.connect(lambda f, t: (self.bar.setValue(round(f * 1000)), self.status.setText(t)))
        self.thread_.finished_ok.connect(self._done)
        self.thread_.failed.connect(self._failed)
        self._busy(True)
        self.thread_.start()

    def _busy(self, on: bool):
        for w in (self.kind, self.shape, self.fill, self.start, self.end, self.sharp, self.loud, self.srt, self.go):
            w.setEnabled(not on)
        self.bar.setVisible(on)
        self.close_button.setText("Stop" if on else "Close")
        if not on:
            self.thread_.wait()
            self.thread_ = None
            self._check()

    def _done(self, path: str):
        self.saved_to = path
        extra = ""
        if self.srt.isChecked() and self.kind.value() != "reel":
            cues, rate, start = [], self.doc.project.fx.rate, self.start.value()
            for c in copy.deepcopy(self.doc.project.cues):
                if c.end > start and c.start < self.end.value():
                    c.shift(-start)
                    c.start, c.end = max(0.0, c.start) / rate, min(c.end, self.end.value() - start) / rate
                    cues.append(c)
            Path(path).with_suffix(".srt").write_text(dump_srt(cues), "utf-8")
            extra = " with its subtitle file"
        self._busy(False)
        self.show_button.show()
        self.phone_button.show()
        self.status.setText(f"Saved {Path(path).name}{extra}. " + (
            "Press Send to phone and post it from the Instagram app." if self.kind.value() == "reel" else
            "Press Open YouTube, drop the file there, then paste the title and description. Or send it to your phone."))

    def _failed(self, why: str):
        self._busy(False)
        self.status.setText(why or "Stopped. Nothing was saved.")

    def _open_page(self):
        reel = self.kind.value() == "reel"
        QGuiApplication.clipboard().setText(self.text.toPlainText() if reel else self.title.text())
        QDesktopServices.openUrl(QUrl(REELS_PAGE if reel else UPLOAD_PAGE))
        if self.saved_to:
            reveal(self.saved_to)
        self.status.setText("The description is copied. Press Create on the page, choose the video, then paste it." if reel else
                            "The title is copied. Drop the video on the page, then paste it.")

    def _to_phone(self):
        words = self.text.toPlainText() if self.kind.value() == "reel" else f"{self.title.text()}\n\n{self.text.toPlainText()}"
        PhoneDialog(self, give=self.saved_to, text=words).exec()

    def reject(self):
        if self.thread_ is not None:
            self.thread_.requestInterruption()
            return
        super().reject()
