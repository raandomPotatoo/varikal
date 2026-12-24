"""The timeline: ruler, picture, captions, single words and one lane per sound."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QLineF, QPoint, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QHBoxLayout, QScrollBar, QVBoxLayout, QWidget

from ..core.lyricfile import clock
from ..core.model import MIN_WORD, Cue
from ..media.audio import PEAKS_PER_SECOND
from . import soft, theme
from .document import Document
from .widgets import SoftSlider, tool

HEAD = 82          # width of the track names
RULER = 26
EDGE = 6           # pixels either side of an edge that grab it
SNAP = 7


class TimelineView(QWidget):
    seek = Signal(float)
    view_changed = Signal()
    text_requested = Signal(str)
    menu_requested = Signal(str, str, QPoint)      # what was right-clicked, its id, and where on the screen
    clip_opened = Signal(str)

    def __init__(self, doc: Document):
        super().__init__()
        self.doc = doc
        self.duration = 0.0
        self.pps = 60.0            # pixels per second
        self.left = 0.0            # time at the left edge
        self.t = 0.0
        self.snap = True
        self.follow = True
        self.waves: dict[str, np.ndarray] = {}        # loudness of each sound file, by path
        self.thumbs: dict[int, QImage] = {}
        self.thumb_count = 0
        self._base: QPixmap | None = None
        self._drag: dict | None = None
        self._snap_at: float | None = None
        self.setMouseTracking(True)
        self._size_up()
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAccessibleName("Timeline")
        for s in (doc.cues_changed, doc.selection_changed, doc.clip_selected):
            s.connect(self.redraw)
        for s in (doc.clips_changed, doc.project_changed):
            s.connect(self._clips_changed)

    @property
    def peaks(self) -> np.ndarray:
        """Loudness of the video's own sound."""
        return self.waves.get(self.doc.project.video, np.zeros(1, np.float32))

    def _size_up(self):
        self.setMinimumHeight(196 + 40 * (len(self.doc.project.sounds) - 1))

    def _clips_changed(self):
        self._size_up()
        if self.doc.media:
            self.duration = self.doc.length
        self.redraw()
        self.view_changed.emit()

    # --- scale --------------------------------------------------------------
    def x(self, t: float) -> float:
        return HEAD + (t - self.left) * self.pps

    def time(self, x: float) -> float:
        return self.left + (x - HEAD) / self.pps

    def span(self) -> float:
        return max(0.01, (self.width() - HEAD) / self.pps)

    def fit_scale(self) -> float:
        return (self.width() - HEAD - 12) / max(0.1, self.duration)

    def set_scale(self, pps: float, anchor: float | None = None):
        """Zoom, keeping ``anchor`` (an x position) over the same moment."""
        if anchor is None:
            px = self.x(self.t)
            anchor = px if HEAD <= px <= self.width() else (HEAD + self.width()) / 2
        at = self.time(anchor)
        self.pps = min(900.0, max(min(self.fit_scale(), 60.0), pps))
        self.set_left(at - (anchor - HEAD) / self.pps)

    def set_left(self, t: float):
        self.left = min(max(0.0, t), max(0.0, self.duration - self.span() + 12 / self.pps))
        self.redraw()
        self.view_changed.emit()

    def fit(self):
        self.pps = min(900.0, self.fit_scale()) if self.duration else 60.0
        self.set_left(0)

    def set_time(self, t: float, playing: bool = False):
        self.t = t
        px = self.x(t)
        if self._drag is None and (px > self.width() - 40 or px < HEAD):
            if not playing or self.follow:
                self.set_left(t - (self.span() * 0.1 if playing else self.span() / 2))
        self.update()

    def rethemed(self):
        self.redraw()

    def redraw(self):
        self._base = None
        self.update()

    # --- layout -------------------------------------------------------------
    def tracks(self) -> dict[str, QRectF]:
        w, free = self.width(), self.height() - RULER
        out, y, more = {}, float(RULER), len(self.doc.project.sounds) - 1
        lanes = [("Video", 0.24), ("Captions", 0.24), ("Words", 0.18), ("Sound", 0.34)]
        lanes += [(f"Sound {i + 2}", 0.26) for i in range(more)]
        total = sum(share for _, share in lanes)
        for name, share in lanes:
            h = free * share / total
            out[name] = QRectF(0, y, w, h)
            y += h
        return out

    def clips(self) -> dict[str, tuple[QRectF, float, float]]:
        """Where the picture and each sound lie: (lane, start, end) by clip id."""
        m, p, lanes = self.doc.media, self.doc.project, self.tracks()
        out = {}
        if m and m.has_video:
            out["video"] = (lanes["Video"], p.video_offset, p.video_offset + m.duration)
        for i, s in enumerate(p.sounds):
            wave = self.waves.get(p.file_of(s))
            if wave is not None and len(wave) > 1:
                out[s.id] = (lanes["Sound" if not i else f"Sound {i + 1}"], s.offset, s.offset + len(wave) / PEAKS_PER_SECOND)
        return out

    def clip_at(self, pos: QPointF) -> str:
        t = self.time(pos.x())
        return next((k for k, (lane, a, b) in self.clips().items() if pos.x() >= HEAD and lane.contains(pos) and a <= t <= b), "")

    def _clip(self, a: float, b: float, track: QRectF) -> QRectF:
        return QRectF(self.x(a), track.top() + 6, max(2.0, (b - a) * self.pps), track.height() - 12)

    # --- painting -----------------------------------------------------------
    def resizeEvent(self, _):
        self.set_left(self.left)

    def paintEvent(self, _):
        if self._base is None:
            ratio = self.devicePixelRatioF()
            self._base = QPixmap(QSize(round(self.width() * ratio), round(self.height() * ratio)))
            self._base.setDevicePixelRatio(ratio)
            self._base.fill(Qt.GlobalColor.transparent)
            p = QPainter(self._base)
            p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
            self._paint_base(p)
            p.end()
        p = QPainter(self)
        p.drawPixmap(0, 0, self._base)
        if not self.duration:
            return
        p.setClipRect(HEAD, 0, self.width() - HEAD, self.height())
        self._paint_sung(p)
        if self._snap_at is not None:
            p.setPen(QPen(QColor(theme.ACCENT), 1, Qt.PenStyle.DashLine))
            p.drawLine(QPointF(self.x(self._snap_at), RULER), QPointF(self.x(self._snap_at), self.height()))
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x = self.x(self.t)
        p.setPen(QPen(QColor(theme.PLAYHEAD), 1.5))
        p.drawLine(QPointF(x, 12), QPointF(x, self.height()))
        p.setBrush(QColor(theme.PLAYHEAD))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPolygon(QPolygonF([QPointF(x - 6, 6), QPointF(x + 6, 6), QPointF(x + 6, 13), QPointF(x, 20), QPointF(x - 6, 13)]))

    def _paint_sung(self, p: QPainter):
        """Light up the word under the playhead."""
        track = self.tracks()["Words"]
        for c in self.doc.project.cues_at(self.t):
            for w in c.words:
                if w.start <= self.t < w.end:
                    r = self._clip(w.start, w.end, track)
                    soft.lit(p, r.adjusted(0.5, 0, -0.5, 0), "violet", 7, 3)
                    if r.width() > 14:
                        p.setPen(QColor("white"))
                        p.drawText(r.adjusted(4, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                                   p.fontMetrics().elidedText(w.text, Qt.TextElideMode.ElideRight, int(r.width() - 6)))

    def _paint_base(self, p: QPainter):
        tracks = self.tracks()
        f = self.font()
        f.setPixelSize(12)
        p.setFont(f)
        for r in tracks.values():
            soft.inset(p, self._well(r), 10, 3)
        if self.duration:
            p.save()
            p.setClipRect(HEAD, 0, self.width() - HEAD, self.height())
            self._ruler(p)
            wells = QPainterPath()
            for r in tracks.values():
                wells.addRoundedRect(self._well(r), 10, 10)
            p.setClipPath(wells, Qt.ClipOperation.IntersectClip)
            for key, (lane, a, b) in self.clips().items():
                if key == "video":
                    self._video(p, lane)
                else:
                    self._sound(p, lane, self.doc.project.sound(key), a, b)
                self._clip_edge(p, key, lane, a, b)
            self._unsaved(p)
            self._captions(p, tracks["Captions"], tracks["Words"])
            p.restore()
        for name, r in tracks.items():
            p.setPen(QColor(theme.MUTED))
            if name.startswith("Sound "):
                name = self.doc.project.sounds[int(name[6:]) - 1].name
            p.drawText(QRectF(12, r.top(), HEAD - 16, r.height()), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, HEAD - 18))

    def _clip_edge(self, p: QPainter, key: str, lane: QRectF, a: float, b: float):
        """An outline for the clip that is chosen, and how far it was moved."""
        r = QRectF(self.x(a), lane.top() + 3, (b - a) * self.pps, lane.height() - 6).adjusted(1, 0, -1, 0)
        chosen = key == self.doc.clip
        if chosen or a:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(theme.ACCENT if chosen else theme.FAINT), 2 if chosen else 1))
            p.drawRoundedRect(r, 8, 8)
        if a and r.width() > 70:
            text = f"{a:+.2f} s".replace("-", "−")
            tag = QRectF(max(r.left(), HEAD) + 5, r.top() + 4, p.fontMetrics().horizontalAdvance(text) + 12, 17)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(theme.alpha(theme.FLOAT, 235))
            p.drawRoundedRect(tag, 6, 6)
            p.setPen(QColor(theme.TEXT))
            p.drawText(tag, Qt.AlignmentFlag.AlignCenter, text)

    def _unsaved(self, p: QPainter):
        """Dim whatever comes before the picture: it will not be in the saved video."""
        if self.doc.media and self.doc.media.has_video and self.doc.project.video_offset > 0:
            r = QRectF(self.x(0), RULER, self.doc.project.video_offset * self.pps, self.height() - RULER)
            p.fillRect(r, theme.alpha(theme.BG, 150))
            p.setPen(QColor(theme.MUTED))
            if r.width() > 90:
                p.drawText(r.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextWordWrap, "Not saved: no picture here")

    def _well(self, track: QRectF) -> QRectF:
        return track.adjusted(HEAD, 2, 0, -2)

    def _ruler(self, p: QPainter):
        step = next((s for s in (0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300) if s * self.pps >= 76), 600)
        n = int(self.left / step)
        while n * step <= self.left + self.span():
            t = n * step
            x = self.x(t)
            p.setPen(QColor(theme.FAINT))
            p.drawLine(QPointF(x, RULER - 7), QPointF(x, RULER))
            for k in range(1, 5):
                xs = x + k * step * self.pps / 5
                p.drawLine(QPointF(xs, RULER - 3), QPointF(xs, RULER))
            p.setPen(QColor(theme.MUTED))
            text = clock(t)[:-4] if step >= 1 else clock(t)[:-2]
            p.drawText(QRectF(x + 4, 2, 80, RULER - 6), Qt.AlignmentFlag.AlignVCenter, text)
            n += 1

    def _video(self, p: QPainter, track: QRectF):
        if not self.thumb_count or not self.thumbs:
            return
        sample = next(iter(self.thumbs.values()))
        h = track.height() - 6
        w = h * sample.width() / sample.height()
        start, long = self.x(self.doc.project.video_offset), self.doc.media.duration
        end = start + long * self.pps
        i = max(0, int((HEAD - start) / w))
        while True:
            x = start + i * w
            t = i * w / self.pps            # seconds into the video
            if x > self.width() or t > long:
                break
            want = min(self.thumb_count - 1, int((t + w / self.pps / 2) / long * self.thumb_count))
            near = min(self.thumbs, key=lambda k: abs(k - want))
            part = min(1.0, (end - x) / (w - 1))         # the last one is cut where the picture ends
            img = self.thumbs[near]
            if part > 0:
                p.drawImage(QRectF(x, track.top() + 3, (w - 1) * part, h), img, QRectF(0, 0, img.width() * part, img.height()))
            i += 1

    def _sound(self, p: QPainter, track: QRectF, sound, begin: float, end: float):
        peaks = self.waves[self.doc.project.file_of(sound)]
        mid, half = track.center().y(), track.height() / 2 - 5
        x0, x1 = max(HEAD, int(self.x(begin))), min(self.width(), int(self.x(end)))
        if x1 <= x0:
            return
        first = self.time(x0) - begin
        edges = np.clip((first + np.arange(x1 - x0 + 1) / self.pps) * PEAKS_PER_SECOND, 0, len(peaks) - 1).astype(int)
        starts, ends = edges[:-1], np.maximum(edges[1:], edges[:-1] + 1)
        if self.pps < PEAKS_PER_SECOND:
            tops = np.maximum.reduceat(peaks, starts)
            # reduceat runs to the next start, so the last bin would cover the rest of the song
            tops[-1] = peaks[starts[-1]:ends[-1]].max()
        else:
            tops = peaks[starts]
        # The drawn height follows the volume, but never leaves the lane.
        tops = np.minimum(1.0, tops * 10 ** (sound.gain / 20))
        tint = QLinearGradient(0, mid - half, 0, mid + half)
        a, b = theme.HUES["pink" if sound.path else "violet"][1], theme.HUES["orange" if sound.path else "blue"][0]
        for at, colour in ((0, a), (0.5, b), (1, a)):
            tint.setColorAt(at, QColor(theme.FAINT if sound.muted else colour))
        p.setPen(QPen(tint, 1))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        # One call with every line in it is many times faster than one call per pixel.
        high = np.maximum(0.5, tops * half)
        p.drawLines([QLineF(x0 + i, mid - y, x0 + i, mid + y) for i, y in enumerate(high.tolist())])
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

    def _captions(self, p: QPainter, track: QRectF, words: QRectF):
        right = self.left + self.span()
        fm = QFontMetricsF(p.font())
        for c in self.doc.project.cues:
            if c.end < self.left or c.start > right:
                continue
            chosen = c.id in self.doc.selection
            r = self._clip(c.start, c.end, track)
            soft.lit(p, r, "violet" if chosen else "blue", 9, 3)
            seen = QRectF(max(r.left(), HEAD), r.top(), 0, r.height())
            seen.setRight(r.right())
            if seen.width() > 22:
                p.setPen(QColor("#FFFFFF" if chosen else theme.CAPTION_INK))
                p.drawText(seen.adjusted(7, 0, -5, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                           fm.elidedText(c.text.replace("\n", " "), Qt.TextElideMode.ElideRight, seen.width() - 12))
            if self.pps * (c.end - c.start) / len(c.words) < 9:
                continue        # too small to be useful
            for w in c.words:
                wr = self._clip(w.start, w.end, words).adjusted(0.5, 0, -0.5, 0)
                soft.raised(p, wr, 7, 1.5, theme.TOP_HOVER, theme.BOTTOM_HOVER)
                if w.conf < 0.35:
                    soft.lit(p, QRectF(wr.left() + 5, wr.bottom() - 4, max(2.0, wr.width() - 10), 2.5), "orange", 1, 0)
                if wr.width() > 14:
                    p.setPen(QColor(theme.TEXT))
                    p.drawText(wr.adjusted(4, 0, -2, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                               fm.elidedText(w.text, Qt.TextElideMode.ElideRight, wr.width() - 6))

    # --- hit testing --------------------------------------------------------
    def _hit(self, pos: QPointF) -> tuple[str, Cue | None, int]:
        if pos.x() < HEAD or not self.duration:
            return "", None, 0
        tracks = self.tracks()
        t = self.time(pos.x())
        near = EDGE / self.pps
        if tracks["Captions"].contains(pos):
            # Prefer an inside edge, so two touching captions can both be trimmed.
            for c in self.doc.project.cues:
                if c.start - near <= t <= c.end + near:
                    grip = min(near, (c.end - c.start) / 4)
                    if c.start <= t <= c.start + grip or (t < c.start and not self.doc.project.cues_at(t)):
                        return "start", c, 0
                    if c.end - grip <= t <= c.end or (t > c.end and not self.doc.project.cues_at(t)):
                        return "end", c, 0
                    if c.start <= t <= c.end:
                        return "move", c, 0
        elif tracks["Words"].contains(pos):
            for c in self.doc.project.cues:
                if not c.start - near <= t <= c.end + near:
                    continue
                best = min(((abs(t - at), kind, i) for i, w in enumerate(c.words)
                            for kind, at in (("word_start", w.start), ("word_end", w.end))), default=None)
                if best and best[0] <= near:
                    return best[1], c, best[2]
                for i, w in enumerate(c.words):
                    if w.start <= t < w.end:
                        return "word", c, i
        return "scrub", None, 0

    def _snapped(self, t: float, skip: set[str]) -> float:
        self._snap_at = None
        if not self.snap:
            return t
        stops = [self.t, 0.0, self.duration]
        for c in self.doc.project.cues:
            if c.id not in skip:
                stops += (c.start, c.end)
        best = min(stops, key=lambda s: abs(s - t))
        if abs(best - t) * self.pps <= SNAP:
            self._snap_at = best
            return best
        return t

    # --- mouse --------------------------------------------------------------
    def mousePressEvent(self, e):
        pos = e.position()
        if e.button() == Qt.MouseButton.MiddleButton:
            self._drag = dict(kind="pan", at=pos.x(), left=self.left)
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            return
        if e.button() != Qt.MouseButton.LeftButton:
            return
        kind, cue, i = self._hit(pos)
        if not kind:
            return
        if clip := self.clip_at(pos):
            self.doc.select([])
            self.doc.select_clip(clip)
            self._drag = dict(kind="clip", clip=clip, x=pos.x(), at=self.doc.clip_offset(clip), moved=False)
            return
        self.doc.select_clip("")
        if kind == "scrub":
            self._drag = dict(kind="scrub")
            self.doc.select([])
            self.seek.emit(max(0.0, self.time(pos.x())))
            return
        many = e.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier)
        if many:
            ids = list(self.doc.selection)
            ids.remove(cue.id) if cue.id in ids else ids.append(cue.id)
            self.doc.select(ids)
            return
        if cue.id not in self.doc.selection:
            self.doc.select([cue.id])
        if kind == "word":
            self.seek.emit(cue.words[i].start)
            return
        self._drag = dict(kind=kind, cue=cue.id, word=i, at=self.time(pos.x()), moved=False)

    def _start_edit(self):
        d = self._drag
        label = {"move": "Move caption", "start": "Trim caption", "end": "Trim caption"}.get(d["kind"], "Time word")
        self.doc.begin(label, "cues")
        group = {c.id for c in self.doc.selected()} if d["kind"] == "move" else {d["cue"]}
        d["group"], d["moved"] = group, True
        d["was"] = {c.id: (c.start, c.end) for c in self.doc.project.cues}
        lo, hi = -1e9, 1e9
        for c in self.doc.project.cues:       # how far can the group go before hitting a neighbour?
            if c.id in group:
                lo, hi = max(lo, -c.start), min(hi, self.duration - c.end)
                for o in self.doc.project.cues:
                    if o.id not in group:
                        if o.end <= c.start + 1e-6:
                            lo = max(lo, o.end - c.start)
                        elif o.start >= c.end - 1e-6:
                            hi = min(hi, o.start - c.end)
        d["lo"], d["hi"] = min(lo, 0.0), max(hi, 0.0)
        d["done"] = 0.0

    def _drag_clip(self, pos: QPointF):
        d, doc = self._drag, self.doc
        if not d["moved"]:
            if abs(pos.x() - d["x"]) < 5:       # a click that wobbled is still a click
                return
            doc.begin("Move video" if d["clip"] == "video" else "Move sound", "video_offset", "sounds", "cues")
            _, a, b = self.clips()[d["clip"]]
            d["moved"], d["long"] = True, b - a
            d["pps"], d["left"] = self.pps, self.left
            others = [(x, y) for k, (_, x, y) in self.clips().items() if k != d["clip"]]
            d["stops"] = [(0.0, 0.0), *((x, 0.0) for x, _ in others), (self.t, 0.0), (self.t, d["long"])]
        at = d["at"] + (pos.x() - d["x"]) / self.pps
        self._snap_at = None
        if self.snap:       # stops are (moment, how far into this clip it should land)
            moment, inner = min(d["stops"], key=lambda s: abs(at + s[1] - s[0]))
            if abs(at + inner - moment) * self.pps <= SNAP:
                at, self._snap_at = moment - inner, moment
        doc.place_clip(d["clip"], doc.clip_limits(d["clip"], at))
        doc.live("sounds")
        doc.live()

    def mouseMoveEvent(self, e):
        pos, d = e.position(), self._drag
        if d and d["kind"] == "clip":
            self._drag_clip(pos)
            return
        if d is None and self.clip_at(pos):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.setToolTip("Drag to move this clip in time, or click to go here.\n"
                            "Double-click to type an exact time. Right-click for more.")
            return
        if d is None:
            kind, cue, _ = self._hit(pos)
            self.setCursor({"start": Qt.CursorShape.SizeHorCursor, "end": Qt.CursorShape.SizeHorCursor,
                            "word_start": Qt.CursorShape.SplitHCursor, "word_end": Qt.CursorShape.SplitHCursor,
                            "move": Qt.CursorShape.OpenHandCursor,
                            "word": Qt.CursorShape.PointingHandCursor}.get(kind, Qt.CursorShape.ArrowCursor))
            self.setToolTip(f"{clock(cue.start)} to {clock(cue.end)}\nDrag to move, or drag an end to change its length. "
                            "Double-click to correct the words." if cue else
                            "Click or drag to move through the video. Ctrl and the wheel zooms." if pos.y() < RULER else "")
            return
        if d["kind"] == "pan":
            self.set_left(d["left"] - (pos.x() - d["at"]) / self.pps)
            return
        t = self.time(pos.x())
        if d["kind"] == "scrub":
            self.seek.emit(min(self.duration, max(0.0, t)))
            return
        if not d["moved"]:
            if abs(t - d["at"]) * self.pps < 3:
                return
            self._start_edit()
        cue = self.doc.project.cue(d["cue"])
        if cue is None:
            return
        start, end = d["was"][cue.id]
        if d["kind"] == "move":
            dt = t - d["at"]
            a, b = self._snapped(start + dt, d["group"]), None
            if self._snap_at is None:
                b = self._snapped(end + dt, d["group"])
            dt = a - start if b is None else b - end
            dt = min(d["hi"], max(d["lo"], dt))
            for c in self.doc.project.cues:
                if c.id in d["group"]:
                    c.shift(dt - d["done"])
            d["done"] = dt
        elif d["kind"] in ("start", "end"):
            t = self._snapped(t, {cue.id})
            others = [c for c in self.doc.project.cues if c.id != cue.id]
            if d["kind"] == "start":
                floor = max([0.0] + [c.end for c in others if c.end <= start + 1e-6])
                cue.trim(start=max(floor, t))
            else:
                limit = min([self.duration] + [c.start for c in others if c.start >= end - 1e-6])
                cue.trim(end=min(limit, t))
        else:
            self._drag_word(cue, d, t)
        self.doc.live()

    @staticmethod
    def _drag_word(cue: Cue, d: dict, t: float):
        i, words = d["word"], cue.words
        w = words[i]
        if d["kind"] == "word_start":
            before = words[i - 1] if i else None
            joined = before is not None and w.start - before.end < 0.021
            lo = (before.start + MIN_WORD if joined else before.end) if before else cue.start
            w.start = min(w.end - MIN_WORD, max(lo, t))
            if joined:
                before.end = w.start
        else:
            after = words[i + 1] if i + 1 < len(words) else None
            joined = after is not None and after.start - w.end < 0.021
            hi = (after.end - MIN_WORD if joined else after.start) if after else cue.end
            w.end = max(w.start + MIN_WORD, min(hi, t))
            if joined:
                after.start = w.end

    def mouseReleaseEvent(self, _):
        d, self._drag, self._snap_at = self._drag, None, None
        if d and d["kind"] == "clip":
            if d["moved"]:
                self.doc.commit()
                by = self.doc.clip_offset(d["clip"]) - d["at"]
                what = "Picture" if d["clip"] == "video" else "Sound"
                self.doc.notice.emit(f"{what} moved {abs(by):.2f} s {'later' if by > 0 else 'earlier'}.")
            else:
                self.seek.emit(min(self.duration, max(0.0, self.time(d["x"]))))
        elif d and d.get("moved"):
            self.doc.project.sort()
            self.doc.commit()
        elif d and d["kind"] in ("move", "start", "end"):
            cue = self.doc.project.cue(d["cue"])
            if cue and not cue.start <= self.t < cue.end:
                self.seek.emit(cue.start + 0.001)
        self.redraw()

    def mouseDoubleClickEvent(self, e):
        _, cue, _ = self._hit(e.position())
        if cue:
            self.text_requested.emit(cue.id)
        elif clip := self.clip_at(e.position()):
            self.clip_opened.emit(clip)

    def contextMenuEvent(self, e):
        pos = QPointF(e.pos())
        _, cue, _ = self._hit(pos)
        if clip := self.clip_at(pos):
            self.doc.select_clip(clip)
            self.menu_requested.emit("video" if clip == "video" else "sound", clip, e.globalPos())
        elif cue:
            if cue.id not in self.doc.selection:
                self.doc.select([cue.id])
            self.menu_requested.emit("caption", cue.id, e.globalPos())

    def wheelEvent(self, e):
        dx, dy = e.angleDelta().x(), e.angleDelta().y()
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.set_scale(self.pps * 1.0015 ** dy, max(HEAD, e.position().x()))
        else:
            self.set_left(self.left - (dx or dy) / self.pps * 0.8)
        e.accept()


class Timeline(QWidget):
    """The view plus its zoom controls and scroll bar."""

    def __init__(self, doc: Document):
        super().__init__()
        self.setObjectName("panel")
        self.view = TimelineView(doc)
        self.bar = QScrollBar(Qt.Orientation.Horizontal)
        self.bar.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.zoom = SoftSlider()
        self.zoom.setRange(0, 1000)
        self.zoom.setFixedWidth(130)
        self.zoom.setAccessibleName("Timeline zoom")
        self.zoom.setToolTip("Zoom the timeline. You can also hold Ctrl and turn the mouse wheel")
        self._busy = False
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.view, 1)
        row = QHBoxLayout()
        row.setContentsMargins(HEAD, 2, 10, 3)
        row.addWidget(self.bar, 1)
        row.addSpacing(10)
        row.addWidget(tool("fit", "Show the whole song", self.view.fit, size=16))
        row.addWidget(tool("zoom_out", "Zoom out", lambda: self.view.set_scale(self.view.pps / 1.4), size=16))
        row.addWidget(self.zoom)
        row.addWidget(tool("zoom_in", "Zoom in", lambda: self.view.set_scale(self.view.pps * 1.4), size=16))
        col.addLayout(row)
        self.view.view_changed.connect(self._sync)
        self.bar.valueChanged.connect(lambda v: self._busy or self.view.set_left(v / 1000))
        self.zoom.valueChanged.connect(self._zoomed)

    def _range(self) -> tuple[float, float]:
        lo = max(0.5, min(self.view.fit_scale(), 60.0))
        return lo, 900.0

    def _zoomed(self, v: int):
        if not self._busy:
            lo, hi = self._range()
            self.view.set_scale(lo * (hi / lo) ** (v / 1000))

    def _sync(self):
        self._busy = True
        v = self.view
        page = int(v.span() * 1000)
        self.bar.setRange(0, max(0, int(v.duration * 1000) - page))
        self.bar.setPageStep(page)
        self.bar.setSingleStep(max(1, page // 20))
        self.bar.setValue(int(v.left * 1000))
        lo, hi = self._range()
        self.zoom.setValue(round(1000 * np.log(max(v.pps, lo) / lo) / np.log(hi / lo)))
        self._busy = False
