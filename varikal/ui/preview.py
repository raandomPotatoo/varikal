"""The video with live captions on it. Drag the caption to move or resize it."""

from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QWidget

from ..core.model import Cue, Word
from ..media import grade
from ..render.captions import CaptionPainter, frame_state
from . import soft, theme
from .document import Document

SNAP = 8
HANDLE = 5
# Share of the frame Instagram covers with its own buttons and text on Reels.
SAFE = dict(top=0.14, bottom=0.35, side=0.06)


PHONE = 9 / 19.5         # the screen of most phones sold today


def phone_in(area: QRectF, sideways: bool = False) -> tuple[QRectF, QRectF]:
    """The largest phone that fits in ``area``: its body and its screen."""
    a = 1 / PHONE if sideways else PHONE
    rim = 0.045                                     # of the screen's short side
    w, h = (a, 1.0) if sideways else (1.0, 1 / a)
    k = min(area.width() / (w + 2 * rim), area.height() / (h + 2 * rim))
    screen = QRectF(0, 0, w * k, h * k)
    screen.moveCenter(area.center())
    return screen.adjusted(-rim * k, -rim * k, rim * k, rim * k), screen


def paint_phone(p: QPainter, body: QRectF, screen: QRectF):
    short = min(screen.width(), screen.height())
    p.setPen(QPen(QColor("#5A6478"), 1.5))
    p.setBrush(QColor("#0B0D12"))
    p.drawRoundedRect(body, short * 0.15, short * 0.15)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("black"))
    p.drawRoundedRect(screen, short * 0.11, short * 0.11)


def phone_glass(screen: QRectF) -> QPainterPath:
    path, r = QPainterPath(), min(screen.width(), screen.height()) * 0.11
    path.addRoundedRect(screen, r, r)
    return path


def paint_camera(p: QPainter, screen: QRectF):
    """The dark pill at the top of the screen."""
    short = min(screen.width(), screen.height())
    long, thick, gap = short * 0.26, short * 0.07, short * 0.035
    if screen.width() > screen.height():
        r = QRectF(screen.left() + gap, screen.center().y() - long / 2, thick, long)
    else:
        r = QRectF(screen.center().x() - long / 2, screen.top() + gap, long, thick)
    p.setPen(QPen(QColor("#1B1F29"), 1))
    p.setBrush(QColor("#05060A"))
    p.drawRoundedRect(r, thick / 2, thick / 2)


class Preview(QWidget):
    open_requested = Signal()
    file_dropped = Signal(str)
    text_requested = Signal(str)
    menu_requested = Signal(object)         # where on the screen it was right-clicked
    pictured = Signal(QImage)               # another frame is showing

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        self.image = QImage()
        self.t = 0.0
        self.playing = False
        self.show_safe = False
        self.phone = ""                     # "", "upright" or "sideways": show the video on a phone
        self._turned: tuple | None = None   # the last picture as its clip turns and mirrors it
        self.compare = False                # show the picture as it was filmed
        self._backdrop: tuple | None = None
        self._painter = CaptionPainter()
        self._drag: dict | None = None
        self._guides: list[tuple[str, float]] = []
        self._hover = False
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(QSize(200, 140))
        self.setAccessibleName("Video preview")
        self.setToolTip("Drag the caption to move it, its corner to resize it, or its sides to change where lines wrap.\n"
                        "Double-click it to correct the words. Right-click for colour, shape and more.")
        self.setToolTipDuration(6000)
        for s in (doc.cues_changed, doc.style_changed, doc.selection_changed, doc.frame_changed, doc.grade_changed,
                  doc.clips_changed):
            s.connect(self.update)
        doc.project_changed.connect(self._reset)

    def _reset(self):
        self.image, self.t = QImage(), 0.0
        self.update()

    def set_image(self, img: QImage, _t: float = 0):
        self.image, self._backdrop = img, None
        self.pictured.emit(img)
        self.update()

    def set_time(self, t: float):
        self.t = t
        self.update()

    # --- geometry -----------------------------------------------------------
    def _area(self) -> QRectF:
        """Where the video may go: the whole panel, or the phone's screen."""
        area = QRectF(self.rect()).adjusted(12, 12, -12, -12)
        return phone_in(area, self.phone == "sideways")[1] if self.phone and self.doc.media else area

    def set_phone(self, kind: str):
        self.phone = kind
        self.update()

    def frame_rect(self) -> QRectF:
        m = self.doc.media
        if not m or not m.width:
            w, h = 9, 16
        else:
            w, h = self.doc.canvas
        area = self._area()
        k = min(area.width() / w, area.height() / h)
        r = QRectF(0, 0, w * k, h * k)
        r.moveCenter(area.center())
        return r

    def shown(self) -> list[Cue]:
        cues = self.doc.project.cues_at(self.t)
        if not cues and not self.doc.project.cues and self.doc.media:
            sample = Cue([Word(x, 0, 0) for x in "Your lyrics go here".split()], self.t - 1.2, self.t + 1.2, id="sample")
            sample.retime_evenly()
            return [sample]
        return cues

    def _scene(self, t: float, w: int, h: int):
        sample = None if self.doc.project.cues else self.shown()
        return self._painter.scene(self.doc.project, t, w, h, sample)

    def _active(self) -> Cue | None:
        cues = self.shown()
        return next((c for c in cues if c.id in self.doc.selection), cues[-1] if cues else None)

    def _block(self, cue: Cue) -> QRectF:
        fr = self.frame_rect()
        r = self._painter.block_rect(cue, self.doc.style_of(cue), round(fr.width()), round(fr.height()))
        return r.translated(fr.topLeft())

    def _handles(self, cue: Cue) -> dict[str, QPointF]:
        r = self._block(cue).adjusted(-8, -4, 8, 4)
        fr, s = self.frame_rect(), self.doc.style_of(cue)
        half = s.width * fr.width() / 2
        x = fr.left() + s.x * fr.width()
        return {"size": r.bottomRight(), "width_r": QPointF(x + half, r.center().y()),
                "width_l": QPointF(x - half, r.center().y())}

    # --- painting -----------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        fr = self.frame_rect()
        if not self.doc.media:
            self._empty(p, fr)
            return
        if self.phone:
            body, screen = phone_in(QRectF(self.rect()).adjusted(12, 12, -12, -12), self.phone == "sideways")
            paint_phone(p, body, screen)
            p.save()
            p.setClipPath(phone_glass(screen))
        else:
            soft.raised(p, fr.adjusted(-7, -7, 7, 7), 14, 5)
        p.fillRect(fr, QColor("black"))
        if not self.image.isNull():
            if shot := self.doc.shot_shown(self.t):
                self._picture(p, fr, shot)
                if (level := shot.level(self.t)) < 1:
                    p.fillRect(fr, QColor(0, 0, 0, round(255 * (1 - level))))
            else:
                first = min((s.offset for s in self.doc.project.shots), default=0.0)
                p.setPen(QColor("#AAB7CE"))
                p.drawText(fr, Qt.AlignmentFlag.AlignCenter, "The picture starts later" if self.t < first else "No picture here")
        elif not self.doc.media.has_video:
            p.setPen(QColor(theme.MUTED))
            p.drawText(fr.adjusted(20, 20, -20, -20), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop
                       | Qt.TextFlag.TextWordWrap, "This project has only sound. You can time lyrics here "
                       "and save them as text; add a video to burn them in.")
        w, h = round(fr.width()), round(fr.height())
        p.save()
        p.setClipRect(fr, Qt.ClipOperation.IntersectClip if self.phone else Qt.ClipOperation.ReplaceClip)
        p.translate(fr.topLeft())
        for c, style, state in self._scene(self.t, w, h):
            if self.doc.project.style.lines != "scroll" and not self.playing and c.id in self.doc.selection + ["sample"]:
                # While editing, show the caption settled rather than mid-fade.
                state = type(state)(1.0, 1.0, 0.0, state.words, state.box)
            self._painter.paint(p, c, style, self.t, w, h, state)
        p.restore()
        if self.show_safe:
            self._safe(p, fr)
        if self.phone:
            p.restore()
            paint_camera(p, screen)
        for axis, at in self._guides:
            p.setPen(QPen(QColor(theme.PLAYHEAD), 1))
            if axis == "x":
                p.drawLine(QPointF(fr.left() + at * fr.width(), fr.top()), QPointF(fr.left() + at * fr.width(), fr.bottom()))
            else:
                p.drawLine(QPointF(fr.left(), fr.top() + at * fr.height()), QPointF(fr.right(), fr.top() + at * fr.height()))
        cue = self._active()
        if cue and not self.playing and (self._hover or self._drag or cue.id in self.doc.selection):
            self._controls(p, cue)

    def _upright(self, shot) -> QImage:
        """The picture turned and mirrored the way its clip asks for."""
        if shot is None or not (shot.turn or shot.mirror):
            return self.image
        key = (self.image.cacheKey(), shot.turn, shot.mirror)
        if self._turned is None or self._turned[0] != key:
            img = self.image.mirrored(True, False) if shot.mirror else self.image
            self._turned = key, img.transformed(QTransform().rotate(shot.turn))
            self._backdrop = None
        return self._turned[1]

    def _picture(self, p: QPainter, fr: QRectF, shot=None, frame=None):
        """The frame in the chosen shape, with its vignette. Matches the filters in ``media.grade``."""
        p.save()
        p.setClipRect(fr, Qt.ClipOperation.IntersectClip)
        if shot is not None and shot.placed:
            p.translate(fr.center() + QPointF(shot.x * fr.width(), shot.y * fr.height()))
            p.scale(shot.zoom, shot.zoom)
            p.translate(-fr.center())
        f, img = frame or self.doc.project.frame, self._upright(shot)
        iw, ih = img.width(), img.height()
        cover = max(fr.width() / iw, fr.height() / ih)
        w, h = fr.width() / cover, fr.height() / cover              # what a full crop would show
        if abs(iw / ih - fr.width() / fr.height()) < 0.02 * iw / ih:
            p.drawImage(fr, img)
        elif f.fill == "crop":
            p.drawImage(fr, img, QRectF((iw - w) * f.pan, (ih - h) * f.pan, w, h))
        else:
            if f.fill == "blur":
                if self._backdrop is None:
                    tiny = img.scaled(96, 96, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.FastTransformation)
                    tiny = tiny.scaled(24, 24, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                    self._backdrop = tiny
                b = self._backdrop
                k = b.width() / iw
                p.drawImage(fr, b, QRectF((iw - w) / 2 * k, (ih - h) / 2 * k, w * k, h * k))
                p.fillRect(fr, QColor(0, 0, 0, 89))
            fit = min(fr.width() / iw, fr.height() / ih)
            r = QRectF(0, 0, iw * fit, ih * fit)
            r.moveCenter(fr.center())
            p.drawImage(r, img)
        p.restore()
        g = self.doc.project.grade
        if g.enabled and g.vignette and not self.compare:
            k = 480 / max(fr.width(), fr.height())
            p.drawImage(fr, grade.vignette(max(2, round(fr.width() * k)), max(2, round(fr.height() * k)), g.vignette, g.vignette_size))

    def finished(self, picture: QImage, t: float) -> QImage:
        """The full-size result at ``t`` for a frame that is already graded."""
        w, h = self.doc.canvas
        out = QImage(w, h, QImage.Format.Format_RGB32)
        out.fill(QColor("black"))
        p = QPainter(out)
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        shown, self.image, self._backdrop = self.image, picture, None
        self._picture(p, QRectF(0, 0, w, h), self.doc.shot_shown(t))
        self.image, self._backdrop = shown, None
        for c, style, state in self._painter.scene(self.doc.project, t, w, h):
            self._painter.paint(p, c, style, t, w, h, state)
        p.end()
        return out

    def sketch(self, p: QPainter, fr: QRectF, frame):
        """The moment now showing, in another shape. Used where a shape is chosen in a dialog."""
        p.fillRect(fr, QColor("black"))
        kept, self._backdrop = self._backdrop, None
        shot = self.doc.shot_shown(self.t)
        if shot and not self.image.isNull():
            self._picture(p, fr, shot, frame)
        self._backdrop = kept
        p.save()
        p.setClipRect(fr, Qt.ClipOperation.IntersectClip)
        p.translate(fr.topLeft())
        size = round(fr.width()), round(fr.height())
        for c, style, state in self._scene(self.t, *size):
            self._painter.paint(p, c, style, self.t, *size, state)
        p.restore()

    def _controls(self, p: QPainter, cue: Cue):
        r = self._block(cue).adjusted(-8, -4, 8, 4)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(theme.alpha("#FFFFFF", 230), 1, Qt.PenStyle.DashLine))
        p.drawRect(r)
        p.setPen(QPen(QColor("white"), 1.5))
        p.setBrush(QColor(theme.ACCENT))
        for name, pt in self._handles(cue).items():
            if name == "size":
                p.drawEllipse(pt, HANDLE + 1, HANDLE + 1)
            else:
                p.drawRoundedRect(QRectF(pt.x() - 3, pt.y() - 10, 6, 20), 3, 3)

    def _safe(self, p: QPainter, fr: QRectF):
        shade = QColor(232, 72, 63, 48)
        top, bottom = fr.height() * SAFE["top"], fr.height() * SAFE["bottom"]
        side = fr.width() * SAFE["side"]
        p.fillRect(QRectF(fr.left(), fr.top(), fr.width(), top), shade)
        p.fillRect(QRectF(fr.left(), fr.bottom() - bottom, fr.width(), bottom), shade)
        mid = fr.height() - top - bottom
        p.fillRect(QRectF(fr.left(), fr.top() + top, side, mid), shade)
        p.fillRect(QRectF(fr.right() - side, fr.top() + top, side, mid), shade)

    def _empty(self, p: QPainter, fr: QRectF):
        soft.raised(p, fr.adjusted(-7, -7, 7, 7), 22, 5)
        soft.inset(p, fr.adjusted(5, 5, -5, -5), 16, 5, theme.HOVER if self._hover else theme.WELL)
        px = theme.pixmap("film", theme.ACCENT if self._hover else theme.MUTED, 40)
        c = fr.center()
        p.drawPixmap(QPointF(c.x() - 20, c.y() - 62), px)
        f = p.font()
        f.setPixelSize(16)
        f.setWeight(f.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(fr.left(), c.y() - 8, fr.width(), 24), Qt.AlignmentFlag.AlignCenter, "Drop a video here")
        f.setPixelSize(13)
        f.setWeight(f.Weight.Normal)
        p.setFont(f)
        p.setPen(QColor(theme.MUTED))
        p.drawText(QRectF(fr.left(), c.y() + 18, fr.width(), 20), Qt.AlignmentFlag.AlignCenter, "or click to choose one")

    # --- mouse --------------------------------------------------------------
    def _hit(self, pos: QPointF) -> tuple[Cue | None, str]:
        cue = self._active()
        if not cue or self.playing:
            return None, ""
        for name, pt in self._handles(cue).items():
            d = pos - pt
            if abs(d.x()) < 10 and abs(d.y()) < (10 if name == "size" else 14):
                return cue, name
        for c in reversed(self.shown()):
            if self._block(c).adjusted(-8, -4, 8, 4).contains(pos):
                return c, "move"
        return None, ""

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        if not self.doc.media:
            self.open_requested.emit()
            return
        cue, part = self._hit(e.position())
        if not cue:
            return
        if cue.id != "sample" and cue.id not in self.doc.selection:
            self.doc.select([cue.id])
        s = self.doc.style_of(cue)
        self._drag = dict(cue=cue, part=part, at=e.position(), x=s.x, y=s.y, size=s.size, width=s.width,
                          block=self._block(cue), fresh=str(e.timestamp()))

    def mouseMoveEvent(self, e):
        fr = self.frame_rect()
        if not self._drag:
            _, part = self._hit(e.position())
            self.setCursor({"move": Qt.CursorShape.SizeAllCursor, "size": Qt.CursorShape.SizeFDiagCursor,
                            "width_l": Qt.CursorShape.SizeHorCursor, "width_r": Qt.CursorShape.SizeHorCursor}.get(
                part, Qt.CursorShape.PointingHandCursor if not self.doc.media else Qt.CursorShape.ArrowCursor))
            return
        d = self._drag
        move = e.position() - d["at"]
        self._guides = []
        if d["part"] == "move":
            values = {}
            for axis, delta, size, stops in (("x", move.x(), fr.width(), (0.5,)),
                                             ("y", move.y(), fr.height(), (1 / 3, 0.5, 2 / 3))):
                v = min(1.0, max(0.0, d[axis] + delta / size))
                if not e.modifiers() & Qt.KeyboardModifier.AltModifier:
                    for stop in stops:
                        if abs(v - stop) * size < SNAP:
                            v = stop
                            self._guides.append((axis, stop))
                values[axis] = round(v, 4)
            self.doc.set_style(values, "Move caption", "once:place" + d["fresh"])
        elif d["part"] == "size":
            centre = d["block"].center()
            start, now = d["at"] - centre, e.position() - centre
            k = max(0.15, (now.x() + now.y()) / max(1.0, start.x() + start.y()))
            self.doc.set_style({"size": round(min(40, max(1.5, d["size"] * k)), 2)}, "Resize caption", "once:size" + d["fresh"])
        else:
            sign = 1 if d["part"] == "width_r" else -1
            width = d["width"] + sign * 2 * move.x() / fr.width()
            self.doc.set_style({"width": round(min(1.0, max(0.15, width)), 3)}, "Change text width", "once:width" + d["fresh"])

    def mouseReleaseEvent(self, _):
        self._drag, self._guides = None, []
        self.update()

    def mouseDoubleClickEvent(self, e):
        cue, _ = self._hit(e.position())
        if cue and cue.id != "sample":
            self.text_requested.emit(cue.id)

    def contextMenuEvent(self, e):
        self.menu_requested.emit(e.globalPos())

    def enterEvent(self, _):
        self._hover = True
        self.update()

    def leaveEvent(self, _):
        self._hover = False
        self.update()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls() and e.mimeData().urls()[0].isLocalFile():
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.file_dropped.emit(e.mimeData().urls()[0].toLocalFile())
