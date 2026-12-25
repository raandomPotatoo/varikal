"""Draws captions. The preview and the exported video both use this one painter.

``frame_state`` reduces a moment in time to a small hashable description of
what is on screen. Export compares states to skip redrawing identical frames.
"""

from __future__ import annotations

from bisect import bisect_right
from collections import OrderedDict
from dataclasses import dataclass, replace

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QImage, QPainter, QPainterPath, QPainterPathStroker,
                           QTransform)

from ..core.model import Cue, Project, Style

FADE = 0.08  # seconds for a word's colour to change


@dataclass
class WordBox:
    path: QPainterPath   # at its place, relative to the block's centre
    outline: QPainterPath | None
    rect: QRectF


@dataclass
class Layout:
    words: list[WordBox]
    rect: QRectF         # block bounds relative to its centre
    em: float
    shadow: QImage | None = None
    shadow_at: QPointF | None = None


@dataclass(frozen=True)
class WordState:
    phase: float     # 0 upcoming, 1 being sung
    done: float      # 0 not finished, 1 finished
    fill: float      # share of the word already sung
    opacity: float
    scale: float


@dataclass(frozen=True)
class CueState:
    opacity: float
    scale: float
    rise: float                      # share of the type size
    words: tuple[WordState, ...]
    box: tuple[float, float, float] | None   # from word, to word, progress
    down: float = 0.0                # moved down by this many pixels, in a scroll


def _ease(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


SCROLL = 0.45           # seconds for the lines to move up by one
PAUSE = 7.0             # with a longer break in the singing, the lines leave the screen
LEAD = 2.5              # and come back this many seconds before it goes on


def scroll_at(cues: list[Cue], t: float) -> tuple[float, float]:
    """Where a scroll of lyrics is at ``t``: which line is in the middle, as a number that slides, and its opacity."""
    if not cues:
        return 0.0, 0.0
    i = max(0, bisect_right(cues, t, key=lambda c: c.start) - 1)
    seen = min(1.0, max(0.0, (t - cues[i].start + LEAD) / 0.5)) if i == 0 else 1.0
    if i + 1 == len(cues):
        return float(i), min(seen, max(0.0, 1 - (t - cues[i].end - 1.0) / 0.5) if t > cues[i].end + 1.0 else 1.0)
    here, after = cues[i], cues[i + 1]
    if after.start - here.end > PAUSE:          # out, on to the next line unseen, and back in
        if t < after.start - LEAD - 0.5:
            return float(i), min(seen, max(0.0, min(1.0, 1 - (t - here.end - 1.0) / 0.5)))
        return float(i + 1), min(1.0, max(0.0, (t - after.start + LEAD) / 0.5))
    move = min(SCROLL, (after.start - here.start) * 0.6)
    k = (t - after.start + move) / move if move > 0 else 0.0
    return i + (_glide(k) if k > 0 else 0.0), seen


def _glide(x: float) -> float:
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def frame_state(cue: Cue, style: Style, t: float) -> CueState:
    r = lambda v: round(v, 3)
    span = min(style.anim, (cue.end - cue.start) / 2)
    into = _ease((t - cue.start) / span) if span > 0 else 1.0
    left = _ease((cue.end - t) / span) if span > 0 else 1.0
    opacity, scale, rise = 1.0, 1.0, 0.0
    if style.enter != "none":
        opacity = into
    if style.enter == "rise":
        rise = (1 - into) * 0.5
    elif style.enter == "pop":
        scale = 0.8 + 0.2 * into
    if style.leave == "fade":
        opacity = min(opacity, left)

    mode, words, box = style.karaoke, [], None
    for i, w in enumerate(cue.words):
        if mode == "none":
            words.append(WordState(0, 0, 0, 1, 1))
            continue
        phase = min(1.0, max(0.0, (t - w.start) / FADE + 0.5))
        done = min(1.0, max(0.0, (t - w.end) / FADE + 0.5))
        fill = min(1.0, max(0.0, (t - w.start) / max(0.01, w.end - w.start)))
        grow = 1.0
        if mode == "pop":
            grow = 1 + 0.16 * _ease((t - w.start) / 0.12 if t >= w.start else 0) * (1 - _ease((t - w.end) / 0.15))
        words.append(WordState(r(phase), r(done), r(fill) if mode == "fill" else 0.0,
                               r(phase) if mode == "reveal" else 1.0, r(grow)))
        if mode == "box" and t >= w.start - FADE / 2:
            box = (max(0, i - 1), i, r(_ease((t - w.start + FADE / 2) / 0.12)) if i else 1.0)
    return CueState(r(opacity), r(scale), r(rise), tuple(words), box)


class CaptionPainter:
    """Lays captions out for one frame size and paints them at any moment."""

    def __init__(self, cache: int = 64):
        self._cache: OrderedDict[tuple, Layout] = OrderedDict()
        self._limit = cache

    # --- layout -----------------------------------------------------------
    def layout(self, cue: Cue, style: Style, w: int, h: int) -> Layout:
        key = (tuple((x.text, x.br) for x in cue.words), w, h, style.font, style.weight, style.italic,
               style.size, style.case, style.letter_spacing, style.line_height, style.align, style.width,
               style.outline, style.shadow, style.shadow_blur, style.shadow_color)
        hit = self._cache.get(key)
        if hit is None:
            hit = self._cache[key] = self._build(cue, style, w, h)
            if len(self._cache) > self._limit:
                self._cache.popitem(last=False)
        else:
            self._cache.move_to_end(key)
        return hit

    def _build(self, cue: Cue, s: Style, w: int, h: int) -> Layout:
        em = max(4.0, s.size / 100 * min(w, h))
        font = QFont(s.font)
        font.setPixelSize(1000)      # measure large, then scale: size-independent layout
        font.setWeight(QFont.Weight(s.weight))
        font.setItalic(s.italic)
        font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, s.letter_spacing * 10)
        fm = QFontMetricsF(font)
        k = em / 1000
        cased = {"upper": str.upper, "lower": str.lower,
                 "title": lambda x: x[:1].upper() + x[1:]}.get(s.case, str)
        texts = [cased(x.text) for x in cue.words]
        widths = [fm.horizontalAdvance(x) * k for x in texts]
        space = fm.horizontalAdvance(" ") * k

        lines = self._wrap(widths, [x.br for x in cue.words], space, s.width * w)
        step = em * s.line_height
        cap = (fm.ascent() - fm.descent()) / 2 * k
        line_width = [sum(widths[i] for i in ln) + space * (len(ln) - 1) for ln in lines]
        block = max(line_width)
        top = -step * len(lines) / 2
        boxes: list[WordBox] = []
        for n, ln in enumerate(lines):
            x = {"left": -block / 2, "right": block / 2 - line_width[n]}.get(s.align, -line_width[n] / 2)
            base = top + step * (n + 0.5) + cap
            for i in ln:
                path = QPainterPath()
                path.addText(0, 0, font, texts[i])
                path.setFillRule(Qt.FillRule.WindingFill)
                path = QTransform().translate(x, base).scale(k, k).map(path)
                outline = None
                if s.outline > 0:
                    pen = QPainterPathStroker()
                    pen.setWidth(s.outline / 100 * em * 2)
                    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                    outline = pen.createStroke(path)
                    outline.setFillRule(Qt.FillRule.WindingFill)
                boxes.append(WordBox(path, outline, QRectF(x, top + step * n, widths[i], step)))
                x += widths[i] + space
        rect = QRectF(-block / 2, top, block, step * len(lines))
        out = Layout(boxes, rect, em)
        if QColor(s.shadow_color).alpha() and (s.shadow or s.shadow_blur) and s.karaoke != "reveal":
            self._shadow(out, s)
        return out

    @staticmethod
    def _wrap(widths, breaks, space, limit) -> list[list[int]]:
        """Greedy line count, then balanced so lines come out similar in length."""
        def fill(idx, cap):
            out, cur, used = [], [], 0.0
            for i in idx:
                if cur and used + space + widths[i] > cap:
                    out.append(cur)
                    cur, used = [], 0.0
                used += widths[i] + (space if cur else 0)
                cur.append(i)
            return out + [cur]

        lines, para = [], []
        for i in range(len(widths)):
            para.append(i)
            if breaks[i] or i == len(widths) - 1:
                best = fill(para, limit)
                if len(best) > 1:
                    lo, hi = max(widths[j] for j in para), limit
                    for _ in range(12):
                        mid = (lo + hi) / 2
                        trial = fill(para, mid)
                        if len(trial) <= len(best):
                            hi, best = mid, trial
                        else:
                            lo = mid
                lines += best
                para = []
        return lines

    @staticmethod
    def _shadow(layout: Layout, s: Style):
        """A soft shadow for the whole block, blurred by shrinking and regrowing."""
        blur = s.shadow_blur / 100 * layout.em
        pad = blur * 3 + layout.em * (0.3 + s.outline / 50)
        area = layout.rect.adjusted(-pad, -pad, pad, pad)
        shrink = max(1.0, blur / 1.5)
        w, h = max(1, round(area.width() / shrink)), max(1, round(area.height() / shrink))
        img = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(w / area.width(), h / area.height())
        p.translate(-area.topLeft())
        solid = QColor(s.shadow_color)
        solid.setAlpha(255)
        for b in layout.words:
            p.fillPath(b.path, solid)
            if b.outline:
                p.fillPath(b.outline, solid)
        p.end()
        smooth = Qt.TransformationMode.SmoothTransformation
        for size in ((max(1, w * 2 // 3), max(1, h * 2 // 3)), (w, h)) if blur > 0 else ():
            img = img.scaled(*size, Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        layout.shadow = img.scaled(max(1, round(area.width())), max(1, round(area.height())),
                                   Qt.AspectRatioMode.IgnoreAspectRatio, smooth)
        layout.shadow_at = area.topLeft() + QPointF(0, s.shadow / 100 * layout.em)

    # --- what is on screen ------------------------------------------------
    def scene(self, project: Project, t: float, w: int, h: int, cues: list[Cue] | None = None) -> list[tuple[Cue, Style, CueState]]:
        """Every caption to paint at ``t``. The preview and the saved video both ask here."""
        look = lambda c: project.style.merged(c.style)
        if project.style.lines != "scroll" or cues is not None:
            return [(c, s, frame_state(c, s, t)) for c in (project.cues_at(t) if cues is None else cues) for s in [look(c)]]
        cues = project.cues
        at, seen = scroll_at(cues, t)
        if seen <= 0:
            return []
        around, dim, i = int(project.style.around), project.style.dim / 100, int(at)
        first, last = max(0, i - around - 1), min(len(cues) - 1, i + around + 2)
        styles = {k: self._in_scroll(look(cues[k])) for k in range(first, last + 1)}
        places = self._places(cues, styles, first, last, w, h)
        middle = places[i] + ((places[i + 1] - places[i]) * (at - i) if i < last else 0.0)
        out = []
        for k in range(first, last + 1):
            far = abs(k - at)
            shown = 1 - (1 - dim) * far if far <= 1 else dim * max(0.0, 1 - max(0.0, far - around))
            if around == 0:
                shown = max(0.0, 1 - far)
            if shown <= 0.004:
                continue
            st = frame_state(cues[k], styles[k], t)
            out.append((cues[k], styles[k], replace(
                st, opacity=round(shown * seen, 3), scale=round(1 - 0.14 * min(1.0, far), 3), rise=0.0,
                box=st.box if t < cues[k].end + 0.1 else None, down=round((places[k] - middle) * 2) / 2)))
        return out

    @staticmethod
    def _in_scroll(s: Style) -> Style:
        """Lines come and go by scrolling, and waiting words must be readable."""
        return replace(s, enter="none", leave="none", karaoke="word" if s.karaoke == "reveal" else s.karaoke)

    def _places(self, cues, styles, first: int, last: int, w: int, h: int) -> dict[int, float]:
        """How far down each line's middle is, counted from the first of them."""
        out, y, before = {}, 0.0, 0.0
        for k in range(first, last + 1):
            lay = self.layout(cues[k], styles[k], w, h)
            half = lay.rect.height() / 2 + lay.em * 0.18
            y += before + half if k > first else 0.0
            out[k], before = y, half
        return out

    def whole_area(self, project: Project, w: int, h: int) -> QRectF:
        """Everything the captions could ever touch."""
        area, cues = QRectF(), project.cues
        if project.style.lines != "scroll":
            for c in cues:
                area = area.united(self.ink_rect(c, project.style.merged(c.style), w, h))
            return area
        styles = {k: self._in_scroll(project.style.merged(c.style)) for k, c in enumerate(cues)}
        places, reach = self._places(cues, styles, 0, len(cues) - 1, w, h) if cues else {}, int(project.style.around) + 1
        for k, c in enumerate(cues):
            ink = self.ink_rect(c, styles[k], w, h)
            for j in (max(0, k - reach), min(len(cues) - 1, k + reach)):        # the ends of this line's journey
                area = area.united(ink.translated(0, places[k] - places[j]))
        return area

    # --- geometry ---------------------------------------------------------
    def block_rect(self, cue: Cue, style: Style, w: int, h: int) -> QRectF:
        """The text block on the frame, for hit-testing and handles."""
        return self.layout(cue, style, w, h).rect.translated(style.x * w, style.y * h)

    def ink_rect(self, cue: Cue, style: Style, w: int, h: int) -> QRectF:
        """Everything the caption could ever touch while it animates."""
        lay = self.layout(cue, style, w, h)
        m = lay.em * (0.65 + (style.outline * 2 + style.shadow + style.shadow_blur * 3) / 100)
        if style.box or style.karaoke == "box":
            m = max(m, lay.em * (style.box_pad / 100 + 0.2))
        return lay.rect.translated(style.x * w, style.y * h).adjusted(-m, -m, m, m)

    # --- painting ---------------------------------------------------------
    def paint(self, p: QPainter, cue: Cue, style: Style, t: float, w: int, h: int,
              state: CueState | None = None):
        st = state or frame_state(cue, style, t)
        if st.opacity <= 0:
            return
        lay = self.layout(cue, style, w, h)
        p.save()
        p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
        p.translate(style.x * w, style.y * h + st.rise * lay.em + st.down)
        p.scale(st.scale, st.scale)
        p.setOpacity(st.opacity)
        p.setPen(Qt.PenStyle.NoPen)

        if style.box:
            pad = style.box_pad / 100 * lay.em
            radius = style.box_radius / 100 * lay.em
            p.setBrush(QColor(style.box_color))
            p.drawRoundedRect(lay.rect.adjusted(-pad, -pad / 2, pad, pad / 2), radius, radius)
        if lay.shadow is not None:
            p.setOpacity(st.opacity * QColor(style.shadow_color).alphaF())
            p.drawImage(lay.shadow_at, lay.shadow)
            p.setOpacity(st.opacity)
        if st.box:
            self._word_box(p, lay, style, st.box)

        for part in ("outline", "fill"):       # all outlines first, so none covers a letter
            for box, ws in zip(lay.words, st.words):
                if ws.opacity <= 0 or (part == "outline" and box.outline is None):
                    continue
                p.save()
                p.setOpacity(st.opacity * ws.opacity)
                if ws.scale != 1:
                    c = box.rect.center()
                    p.translate(c)
                    p.scale(ws.scale, ws.scale)
                    p.translate(-c)
                if part == "outline":
                    p.fillPath(box.outline, QColor(style.outline_color))
                else:
                    self._word(p, box, style, ws)
                p.restore()
        p.restore()

    @staticmethod
    def _word(p: QPainter, box: WordBox, s: Style, ws: WordState):
        if s.karaoke == "fill":
            sung = _mix(s.active_color, s.sung_color, ws.done)
            if ws.fill <= 0 or ws.fill >= 1:
                p.fillPath(box.path, sung if ws.fill >= 1 else QColor(s.color))
                return
            ink = box.path.boundingRect().adjusted(-2, -2, 2, 2)
            x = ink.left() + ink.width() * ws.fill
            for clip, colour in ((QRectF(x, ink.top(), ink.right() - x, ink.height()), QColor(s.color)),
                                 (QRectF(ink.left(), ink.top(), x - ink.left(), ink.height()), sung)):
                p.save()
                p.setClipRect(clip)
                p.fillPath(box.path, colour)
                p.restore()
            return
        p.fillPath(box.path, _mix(_mix(s.color, s.active_color, ws.phase), s.sung_color, ws.done))

    @staticmethod
    def _word_box(p: QPainter, lay: Layout, s: Style, move: tuple[float, float, float]):
        a, b, k = move
        ra, rb = lay.words[int(a)].rect, lay.words[int(b)].rect
        if abs(ra.top() - rb.top()) > 1:       # new line: appear there, do not fly across
            ra = rb
        lerp = lambda u, v: u + (v - u) * k
        r = QRectF(lerp(ra.x(), rb.x()), rb.y(), lerp(ra.width(), rb.width()), rb.height())
        pad, tall = 0.16 * lay.em, min(rb.height(), lay.em * 1.2)
        r = QRectF(r.x() - pad, r.center().y() - tall / 2, r.width() + 2 * pad, tall)
        p.setBrush(QColor(s.word_box_color))
        p.drawRoundedRect(r, 0.2 * lay.em, 0.2 * lay.em)


def _mix(a: str | QColor, b: str | QColor, k: float) -> QColor:
    a, b = QColor(a), QColor(b)
    if k <= 0 or a == b:
        return a
    if k >= 1:
        return b
    return QColor.fromRgbF(*(max(0.0, min(1.0, x + (y - x) * k)) for x, y in zip(a.getRgbF(), b.getRgbF())))
