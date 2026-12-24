"""Picture adjustments, as ffmpeg filters used by both the preview and the saved video.

Every adjustment except saturation and sharpness changes each colour channel
on its own, so they all fold into one curve per channel. That keeps the work
per frame the same however many sliders are in use.
"""

from __future__ import annotations

from functools import lru_cache

import av
import numpy as np
from PySide6.QtGui import QImage

from ..core.model import Frame, Grade, Shot

POINTS = 65
PRESETS: dict[str, dict] = {
    "Original": {},
    "Bright and clean": dict(brightness=14, contrast=8, shadows=18, saturation=8),
    "Warm evening": dict(warmth=32, contrast=10, highlights=-15, saturation=8, vignette=22),
    "Cool night": dict(warmth=-34, brightness=-8, contrast=16, saturation=-10, vignette=35),
    "Punchy": dict(contrast=30, saturation=28, sharpness=25),
    "Faded film": dict(contrast=-12, saturation=-22, warmth=10,
                       curves={"rgb": [[0, 0.09], [0.5, 0.52], [1, 0.94]]}),
    "Black and white": dict(saturation=-100, contrast=18, vignette=20),
}


def spline(points: list[list[float]], x: np.ndarray) -> np.ndarray:
    """A smooth curve through the points that never overshoots them (monotone cubic)."""
    pts = np.array(sorted(points), float)
    px, py = pts[:, 0], pts[:, 1]
    if len(pts) == 2:
        return np.interp(x, px, py)
    h, d = np.diff(px), np.diff(py) / np.diff(px)
    m = np.concatenate([[d[0]], np.where(d[:-1] * d[1:] > 0, 2 * d[:-1] * d[1:] / (d[:-1] + d[1:] + 1e-12), 0), [d[-1]]])
    i = np.clip(np.searchsorted(px, x) - 1, 0, len(h) - 1)
    t = np.clip((x - px[i]) / h[i], 0, 1)
    return ((1 + 2 * t) * (1 - t) ** 2 * py[i] + t * (1 - t) ** 2 * h[i] * m[i]
            + t * t * (3 - 2 * t) * py[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])


def channel_curves(g: Grade, n: int = POINTS) -> np.ndarray:
    """Output level for ``n`` input levels, for red, green and blue."""
    x = np.linspace(0, 1, n)
    warm, tint = g.warmth / 100 * 0.22, g.tint / 100 * 0.16
    out = []
    for name, gain in (("r", 1 + warm + tint / 2), ("g", 1 - tint), ("b", 1 - warm + tint / 2)):
        y = x * gain * 2 ** (g.brightness / 100 * 1.2)
        y = np.where(y > 0.8, 0.8 + 0.2 * np.tanh((y - 0.8) / 0.2), y) if gain * g.brightness > 0 or gain > 1 else y
        # Shadows and highlights each pull on their own end and leave the other alone.
        y = np.clip(y, 0, 1)
        y = y + g.shadows / 100 * 0.45 * y * (1 - y) ** 3 * 2.4 + g.highlights / 100 * 0.45 * y ** 3 * (1 - y) * 2.4
        c = g.contrast / 100
        if c > 0:        # an S shape, so nothing is cut off
            y = (1 - c) * y + c * (y * y * (3 - 2 * y))
        elif c < 0:
            y = 0.5 + (y - 0.5) * (1 + c * 0.7)
        y = spline(g.curves["rgb"], np.clip(y, 0, 1))
        out.append(np.clip(spline(g.curves[name], np.clip(y, 0, 1)), 0, 1))
    return np.array(out)


def filters(g: Grade) -> list[str]:
    """Filters for a picture in planar RGB. The vignette is separate, see ``vignette``."""
    if g.is_neutral():
        return []
    out = []
    xs = np.linspace(0, 1, POINTS)
    ys = channel_curves(g)
    if np.abs(ys - xs).max() > 1e-4:
        curve = [" ".join(f"{a:.4f}/{b:.4f}" for a, b in zip(xs, y)) for y in ys]
        out.append(f"curves=r='{curve[0]}':g='{curve[1]}':b='{curve[2]}'")
    if g.saturation:
        s = 1 + g.saturation / 100
        lum = (0.2126, 0.7152, 0.0722)
        m = [[lum[j] * (1 - s) + (s if i == j else 0) for j in range(3)] for i in range(3)]
        names = [[f"{o}{i}" for i in "rgb"] for o in "rgb"]
        out.append("colorchannelmixer=" + ":".join(f"{names[i][j]}={m[i][j]:.5f}" for i in range(3) for j in range(3)))
    if g.sharpness:
        a = g.sharpness / 100 * 1.4
        out.append(f"unsharp=5:5:{a:.3f}:5:5:{a:.3f}")
    return out


class Grader:
    """Applies the filters to preview frames, rebuilding only when something changes."""

    def __init__(self):
        self._key, self._graph = None, None

    def apply(self, frame: av.VideoFrame, g: Grade) -> av.VideoFrame:
        steps = tuple(filters(g))
        if not steps:
            return frame
        key = (steps, frame.width, frame.height, frame.format.name)
        if key != self._key:
            graph = av.filter.Graph()
            last = graph.add_buffer(width=frame.width, height=frame.height, format=frame.format, time_base=frame.time_base)
            for text in ("format=gbrp", *steps, "format=bgra"):
                name, _, args = text.partition("=")
                node = graph.add(name, args.replace("'", ""))
                last.link_to(node)
                last = node
            last.link_to(graph.add("buffersink"))
            graph.configure()
            self._key, self._graph = key, graph
        self._graph.push(frame)
        return self._graph.pull()


@lru_cache(maxsize=4)
def vignette(w: int, h: int, amount: float, size: float) -> QImage:
    """A see-through picture that darkens (or lightens) the edges."""
    y, x = np.ogrid[-1:1:h * 1j, -1:1:w * 1j]
    far = np.sqrt((x * x + y * y) / 2)               # 0 in the middle, 1 in the corners
    start = size / 100 * 0.85
    t = np.clip((far - start) / (1.05 - start), 0, 1)
    a = (t * t * (3 - 2 * t) * min(1.0, abs(amount) / 100) * 255 + 0.5).astype(np.uint8)
    out = np.zeros((h, w, 4), np.uint8)
    out[..., 3] = a
    if amount < 0:
        out[..., :3] = a[..., None]                  # premultiplied white
    return QImage(out.tobytes(), w, h, 4 * w, QImage.Format.Format_ARGB32_Premultiplied).copy()


def turn_filters(s: Shot) -> list[str]:
    """Mirroring comes first, then turning clockwise. The preview does the same."""
    return ["hflip"] * s.mirror + {90: ["transpose=clock"], 180: ["hflip", "vflip"], 270: ["transpose=cclock"]}.get(s.turn % 360, [])


def place_filters(s: Shot, w: int, h: int) -> list[str]:
    """Zoom and move a picture that already fills the ``w`` by ``h`` frame."""
    if abs(s.zoom - 1) < 1e-6 and not s.x and not s.y:
        return []
    even = lambda v: round(v / 2) * 2           # chroma has half the resolution
    zw, zh = max(2, even(w * s.zoom)), max(2, even(h * s.zoom))
    left, top = even(w * (0.5 + s.x) - zw / 2), even(h * (0.5 + s.y) - zh / 2)
    pl, pt, pr, pb = max(0, left), max(0, top), max(0, w - left - zw), max(0, h - top - zh)
    return [f"scale={zw}:{zh}:flags=lanczos", f"pad={zw + pl + pr}:{zh + pt + pb}:{pl}:{pt}",
            f"crop={w}:{h}:{max(0, -left)}:{max(0, -top)}"]


def frame_filters(f: Frame, w: int, h: int, canvas: tuple[int, int] | None = None) -> str:
    """A filter chain that puts a ``w`` by ``h`` picture into the chosen shape, or nothing."""
    W, H = canvas or f.size(w, h)
    if (W, H) == (w, h):
        return ""
    if f.fill == "crop":
        return (f"scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
                f"crop={W}:{H}:(iw-ow)*{f.pan:.4f}:(ih-oh)*{f.pan:.4f},setsar=1")
    fit = f"scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
    if f.fill == "black":
        return f"{fit},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    # Shrinking to a few pixels and back is a very wide blur at almost no cost.
    sw, sh = (32, max(2, round(32 * H / W / 2) * 2)) if W < H else (max(2, round(32 * W / H / 2) * 2), 32)
    return (f"split[wide][fit];[wide]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"scale={sw}:{sh}:flags=area,gblur=sigma=2,scale={W}:{H}:flags=bicubic,"
            f"drawbox=c=black@0.35:t=fill[soft];[fit]{fit}[sharp];"
            "[soft][sharp]overlay=(W-w)/2:(H-h)/2:format=auto,setsar=1")
