"""Burn captions into the video.

The original frames are never resized or colour-converted. A strip of
transparent caption frames is piped into ffmpeg and laid over them, so in
lossless mode every pixel outside the captions is identical to the source.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from math import ceil, floor
from pathlib import Path

import numpy as np
import soundfile as sf
from PySide6.QtCore import QRectF, QThread, Signal
from PySide6.QtGui import QImage, QPainter

from ..core.model import Project
from ..render.captions import CaptionPainter, frame_state
from . import audio, effects, grade, loudness, mix
from .ffmpeg import ffmpeg_path, popen_flags, run
from .pieces import info_of, settle
from .probe import MediaInfo, probe

QUALITIES = {
    "lossless": ("Lossless", "No compression loss at all. Large files for editing and archiving. "
                             "Phones and Instagram cannot open them."),
    "master": ("Near-lossless", "Looks identical to the original and plays everywhere. Best to upload."),
    "instagram": ("Instagram", "At most 1080 pixels wide, sized for quick upload."),
}
# "youtube" is a fourth quality, chosen by its own window (see ui/youtube.py).

# source format: (overlay filter format, caption strip format, encoder format)
_FORMATS = {
    "yuv420p": ("yuv420", "yuva420p", "yuv420p"),
    "yuvj420p": ("yuv420", "yuva420p", "yuvj420p"),
    "nv12": ("yuv420", "yuva420p", "yuv420p"),
    "yuv420p10le": ("yuv420p10", "yuva420p10le", "yuv420p10le"),
    "p010le": ("yuv420p10", "yuva420p10le", "yuv420p10le"),
    "yuv422p": ("yuv422", "yuva422p", "yuv422p"),
    "yuvj422p": ("yuv422", "yuva422p", "yuvj422p"),
    "yuv422p10le": ("yuv422p10", "yuva422p10le", "yuv422p10le"),
    "yuv444p": ("yuv444", "yuva444p", "yuv444p"),
}


class ExportError(RuntimeError):
    pass


class Cancelled(Exception):
    pass


@dataclass
class ExportOptions:
    output: str
    quality: str = "lossless"
    gpu: bool = False
    start: float | None = None       # part of the timeline to save; None is all of it
    end: float | None = None
    short_side: int = 0              # enlarge until the shorter side has this many pixels
    loudness: float | None = None    # bring the sound to this level, in LUFS


@lru_cache(maxsize=None)
def gpu_encoder(codec: str = "h264") -> str | None:
    """A hardware encoder that really works here, found by trying one frame."""
    for name in (f"{codec}_nvenc", f"{codec}_videotoolbox", f"{codec}_qsv", f"{codec}_amf"):
        r = run(["-f", "lavfi", "-i", "color=s=256x256:d=0.1", "-frames:v", "1", "-c:v", name, "-f", "null", "-"])
        if r.returncode == 0:
            return name
    return None


def video_args(info: MediaInfo, opts: ExportOptions, enc_fmt: str) -> list[str]:
    deep = "10" in enc_fmt
    gpu = gpu_encoder("hevc" if deep else "h264") if opts.gpu else None
    if opts.quality == "lossless":
        if gpu and gpu.endswith("_nvenc") and "420" in enc_fmt:
            args = ["-c:v", gpu, "-preset", "p5", "-tune", "lossless",
                    "-pix_fmt", "p010le" if deep else enc_fmt]
        elif deep:
            args = ["-c:v", "libx265", "-preset", "fast", "-x265-params", "lossless=1:log-level=error",
                    "-pix_fmt", enc_fmt, "-tag:v", "hvc1"]
        else:
            args = ["-c:v", "libx264", "-preset", "fast", "-qp", "0", "-pix_fmt", enc_fmt]
    else:
        crf = {"master": 12, "youtube": 15}.get(opts.quality, 17)
        fmt = "yuv420p10le" if deep else "yuvj420p" if info.full_range else "yuv420p"
        if gpu:
            quality = {"nvenc": ["-preset", "p7", "-rc", "vbr", "-cq", str(crf + 3), "-b:v", "0"],
                       "videotoolbox": ["-q:v", "85" if crf == 12 else "70"],
                       "qsv": ["-global_quality", str(crf + 2)],
                       "amf": ["-rc", "cqp", "-qp_i", str(crf + 2), "-qp_p", str(crf + 4)]}[gpu.split("_")[1]]
            args = ["-c:v", gpu, *quality, "-pix_fmt", "p010le" if deep else fmt]
        elif deep:
            args = ["-c:v", "libx265", "-preset", "medium", "-crf", str(crf),
                    "-x265-params", "log-level=error", "-pix_fmt", fmt]
        else:
            args = ["-c:v", "libx264", "-preset", "slow", "-crf", str(crf), "-profile:v", "high", "-pix_fmt", fmt]
        if deep:
            args += ["-tag:v", "hvc1"]
        if opts.quality == "youtube":       # a key frame every half second makes for clean re-encoding
            args += ["-g", str(max(1, round(info.fps / 2))), "-bf", "2"]
    # Carry the colour description over, or players will guess.
    args += ["-color_range", "pc" if info.full_range else "tv"]
    for flag, value in (("-colorspace", info.color_space), ("-color_primaries", info.color_primaries),
                        ("-color_trc", info.color_transfer)):
        if value not in (0, 2):
            args += [flag, str(value)]
    return args


def caption_area(project: Project, painter: CaptionPainter, w: int, h: int) -> tuple[int, int, int, int]:
    """The smallest even-aligned rectangle holding every caption."""
    box = QRectF()
    for c in project.cues:
        box = box.united(painter.ink_rect(c, project.style.merged(c.style), w, h))
    box = box.intersected(QRectF(0, 0, w, h))
    if box.isEmpty():
        return 0, 0, min(16, w), min(16, h)
    x, y = floor(box.left() / 2) * 2, floor(box.top() / 2) * 2
    x2, y2 = min(w, ceil(box.right() / 2) * 2), min(h, ceil(box.bottom() / 2) * 2)
    return x, y, max(2, x2 - x), max(2, y2 - y)


@contextmanager
def _removed_after(*paths: Path):
    try:
        yield
    finally:
        for path in paths:
            path.unlink(missing_ok=True)


def _part(sound: np.ndarray, start: float, length: float) -> np.ndarray:
    """A stretch of a track, filled up with silence if the track is shorter."""
    a, n = round(start * audio.RATE), round(length * audio.RATE)
    got = sound[:, a:a + n]
    return np.pad(got, ((0, 0), (0, n - got.shape[1]))) if got.shape[1] < n else got


def _plain(pix_fmt: str) -> str:
    """The video's pixel format under the name filters use; range is handled separately."""
    return {"nv12": "yuv420p", "p010le": "yuv420p10le"}.get(pix_fmt, pix_fmt.replace("yuvj", "yuv"))


def export(project: Project, opts: ExportOptions, progress=lambda f, m: None, cancelled=lambda: False) -> str:
    info = probe(project.video)
    settle(project, info)
    if not info.has_video:
        raise ExportError("This project has only audio, so there is no video to add captions to.")
    out = Path(opts.output)
    if not project.shots:
        raise ExportError("There is no picture left in this project.")
    if out.resolve() in {Path(project.file_of(x)).resolve() for x in project.pieces()} | {Path(project.video).resolve()}:
        raise ExportError("Choose another name. Saving over the original video would destroy it.")
    out.parent.mkdir(parents=True, exist_ok=True)

    (w, h), rate = project.canvas(info), project.fx.rate
    lo, hi = project.saved_range(info)
    start = min(hi, max(lo, opts.start if opts.start is not None else lo))
    end = min(hi, max(start, opts.end if opts.end is not None else hi))
    if end - start < 0.1:
        raise ExportError("There is no picture in the part you chose to save.")
    # An uncut video keeps its own frame times. Several shots are put on one even clock and joined.
    one = project.shots[0] if len(project.shots) == 1 else None
    if one and (one.fade_in or one.fade_out or one.path or one.placed or one.speed != 1):
        one = None
    into = start - one.offset + one.begin if one else 0.0       # how far into the video the saved part begins
    cut = one is None or into > 5e-4 or info.duration - (into + end - start) > 5e-4
    fps = min(120.0, info.fps) * rate
    painter = CaptionPainter()
    ox, oy, ow, oh = caption_area(project, painter, w, h)
    over_fmt, strip_fmt, enc_fmt = _FORMATS.get(info.pix_fmt, _FORMATS["yuv420p"])

    sound_part, shade_part = out.with_name(out.stem + ".part.wav"), out.with_name(out.stem + ".part.png")
    with tempfile.TemporaryDirectory(prefix="varikal-") as tmp, _removed_after(sound_part, shade_part):
        if one:
            inputs, chain = [*(["-ss", f"{into:.6f}", "-t", f"{end - start:.6f}"] if cut else []), "-i", project.video], []
        else:
            inputs, chain = _joined(project, info, start, end, (w, h))
        n_video = inputs.count("-i")
        # Untouched sound is passed through; anything else is mixed and rendered here.
        audible = [s for s in project.heard() if s.path or info.has_audio]
        changed_sound = bool(audible) and (cut or opts.loudness is not None or not project.fx.is_neutral()
                                           or not project.sound_is_original())
        if changed_sound:
            progress(0.0, "Rendering the audio")
            wav = str(sound_part)       # beside the video: ffmpeg may not see the temp folder
            sound = effects.render(mix.project_sound(project, info), project.fx)
            sound = _part(sound, start / rate, (end - start) / rate)
            if opts.loudness is not None:
                progress(0.0, "Setting the loudness")
                sound = loudness.bring_to(sound, opts.loudness)
            sf.write(wav, sound.T, audio.RATE, subtype="FLOAT")
            inputs += ["-i", wav]
        strip = n_video + bool(changed_sound)
        g = project.grade
        shade = g.vignette if g.enabled else 0
        if shade:                               # goes in after the caption strip
            grade.vignette(w, h, g.vignette, g.vignette_size).save(str(shade_part))

        # Captions lead by a quarter frame so timestamp rounding cannot make them lag.
        colour = f"color_matrix={info.matrix}"
        levels = "pc" if info.full_range else "tv"
        look = [f"setpts=PTS/{rate:.9f}"] if rate != 1 else []
        shape = grade.frame_filters(project.frame, info.width, info.height) if one else ""
        if shape:
            look.append(shape)
        if steps := grade.filters(g):           # worked out in 10-bit RGB, then back to the video's own format
            look += [f"scale=in_{colour}:in_range={levels},format=gbrp10le", *steps,
                     f"scale=out_{colour}:out_range={levels}:flags=accurate_rnd,format={_plain(info.pix_fmt)}"]
        chain += [
            f"[{'0:v:0' if one else 'joined'}]{','.join(look) or 'null'}[{'graded' if shade else 'base'}]",
            *([f"[{strip + 1}:v]scale=out_{colour}:out_range={levels},format={strip_fmt}[edges]",
               f"[graded][edges]overlay=format={over_fmt}[base]"] if shade else []),
            f"[{strip}:v]settb=1/90000,setpts=PTS-{0.25 / fps:.9f}/TB,"
            f"scale=out_color_matrix={info.matrix}:out_range={'pc' if info.full_range else 'tv'},"
            f"format={strip_fmt}[text]",
            f"[base][text]overlay={ox}:{oy}:format={over_fmt}:eof_action=pass[mixed]",
        ]
        final = "[mixed]"
        if opts.quality == "instagram" and min(w, h) > 1080:
            chain.append("[mixed]scale='if(lt(iw,ih),1080,-2)':'if(lt(iw,ih),-2,1080)':flags=lanczos[small]")
            final = "[small]"
        elif opts.short_side > min(w, h):
            n = opts.short_side
            chain.append(f"[mixed]scale='if(lt(iw,ih),{n},-2)':'if(lt(iw,ih),-2,{n})':flags=lanczos[large]")
            final = "[large]"
        elif opts.quality != "lossless" and (w % 2 or h % 2):
            chain.append("[mixed]crop=trunc(iw/2)*2:trunc(ih/2)*2[even]")
            final = "[even]"

        sound = []
        if changed_sound:
            codec = ["-c:a", "alac"] if opts.quality == "lossless" else ["-c:a", "aac", "-b:a", "384k" if opts.quality == "youtube" else "320k"]
            sound = ["-map", f"{n_video}:a:0", *codec]
        elif audible:
            # Untouched sound is copied bit for bit when the container allows it.
            fits = info.audio_codec in {"aac", "mp3", "alac", "ac3", "eac3"} or out.suffix.lower() == ".mkv"
            sound = ["-map", "0:a:0", "-c:a", "copy" if fits else "aac"] + ([] if fits else ["-b:a", "320k"])

        part = out.with_name(out.stem + ".part" + out.suffix)
        cmd = [ffmpeg_path(), "-hide_banner", "-y", "-loglevel", "error", *inputs,
               "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{ow}x{oh}", "-r", f"{fps:.6f}", "-i", "pipe:0",
               *(["-i", str(shade_part)] if shade else []),
               "-filter_complex", ";".join(chain), "-map", final, *sound,
               *video_args(info, opts, enc_fmt), "-fps_mode:v", "passthrough", "-map_metadata", "0",
               "-movflags", "+faststart", str(part)]
        if os.name == "nt" and sum(len(x) + 3 for x in cmd) > 32_000:       # the longest command Windows accepts
            raise ExportError("There are too many pieces to save at once. Save the video in two parts.")
        log = open(os.path.join(tmp, "log.txt"), "w+", encoding="utf-8", errors="replace")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=log, stderr=log, **popen_flags())
        try:
            total = max(1, ceil((end - start) / rate * fps))
            try:
                for n, data in enumerate(_strips(project, painter, total, fps, rate, w, h, (ox, oy, ow, oh), start)):
                    if cancelled():
                        raise Cancelled
                    proc.stdin.write(data)
                    if n % 10 == 0:
                        progress(n / total, f"Frame {n} of {total}")
                proc.stdin.close()
            except (BrokenPipeError, OSError):
                pass  # ffmpeg ended first; its exit code tells us whether that was fine
            progress(0.99, "Finishing the file")
            while True:
                try:
                    code = proc.wait(0.2)
                    break
                except subprocess.TimeoutExpired:
                    if cancelled():
                        raise Cancelled from None
            if code:
                log.seek(0)
                raise ExportError("The video could not be saved.\n" + log.read()[-800:].strip())
            os.replace(part, out)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            log.close()
            part.unlink(missing_ok=True)
    progress(1.0, "Saved")
    return str(out)


def _joined(p: Project, info: MediaInfo, start: float, end: float, canvas: tuple[int, int]) -> tuple[list[str], list[str]]:
    """Inputs and filters that turn the shots between ``start`` and ``end`` into one stream, ``[joined]``.

    Every shot becomes an exact number of frames, so picture and sound cannot
    drift apart however many cuts there are.
    """
    fps, fmt, (w, h) = min(120.0, info.fps), _plain(info.pix_fmt), canvas
    ours = f"color_matrix={info.matrix}", f"range={'pc' if info.full_range else 'tv'}"
    frame = lambda t: round((t - start) * fps)
    inputs, chain, names, done = [], [], [], 0

    def add(text: str):
        names.append(f"[s{len(names)}]")
        chain.append(text + names[-1])

    def black(n: int):
        add(f"color=c=black:s={w}x{h}:r={fps:.6f},trim=end_frame={n},format={fmt},setsar=1")

    for s in p.shots:
        a, b = max(s.offset, start), min(s.stop, end)
        n = frame(b) - max(done, frame(a))
        if b <= a or n < 1:
            continue
        if frame(a) > done:
            black(frame(a) - done)
        src = info_of(p.file_of(s))
        k = inputs.count("-i")
        if src.still:
            inputs += ["-i", p.file_of(s)]
        else:
            inputs += ["-ss", f"{s.source(a):.6f}", "-t", f"{(b - a) * s.speed + 0.5:.6f}", "-i", p.file_of(s)]
        steps = [f"setpts=(PTS-STARTPTS)/{s.speed:.6f},fps={fps:.6f}:start_time=0", "tpad=stop=-1:stop_mode=clone", f"trim=end_frame={n}"]
        steps += grade.turn_filters(s)
        if shape := grade.frame_filters(p.frame, *s.turned(src.width, src.height), canvas):
            steps.append(shape)
        steps += grade.place_filters(s, w, h)
        if (src.matrix, src.full_range, _plain(src.pix_fmt)) != (info.matrix, info.full_range, fmt):
            theirs = f"in_color_matrix={src.matrix}:in_range={'pc' if src.full_range else 'tv'}"
            steps.append(f"scale={theirs}:out_{ours[0]}:out_{ours[1]}:flags=accurate_rnd,format={fmt}")
        if s.fade_in and s.fade_in > a - s.offset:
            steps.append(f"fade=t=in:st={s.offset - a:.6f}:d={s.fade_in:.6f}")
        if s.fade_out and b > s.stop - s.fade_out:
            steps.append(f"fade=t=out:st={s.stop - s.fade_out - a:.6f}:d={s.fade_out:.6f}")
        steps.append("setsar=1")
        text = ",".join(steps)
        # frame_filters names its own streams; they must differ from shot to shot.
        for name in ("wide", "fit", "soft", "sharp"):
            text = text.replace(f"[{name}]", f"[{name}{k}]")
        add(f"[{k}:v:0]{text}")
        done = frame(b)
    if frame(end) > done:
        black(frame(end) - done)
    chain.append(f"{''.join(names)}concat=n={len(names)}:v=1:a=0[joined]")
    return inputs, chain


def _strips(project, painter, total, fps, rate, w, h, area, start=0.0):
    """Yield one RGBA caption strip per frame, redrawing only when it changes."""
    ox, oy, ow, oh = area
    styles = {c.id: project.style.merged(c.style) for c in project.cues}
    last, data = None, b""
    for n in range(total):
        t = start + n / fps * rate
        states = [(c, frame_state(c, styles[c.id], t)) for c in project.cues_at(t)]
        key = tuple((c.id, s) for c, s in states)
        if key != last:
            img = QImage(ow, oh, QImage.Format.Format_ARGB32_Premultiplied)
            img.fill(0)
            if states:
                p = QPainter(img)
                p.translate(-ox, -oy)
                for c, s in states:
                    painter.paint(p, c, styles[c.id], t, w, h, s)
                p.end()
            straight = img.convertToFormat(QImage.Format.Format_RGBA8888)  # must outlive constBits()
            data = bytes(straight.constBits())
            last = key
        yield data


class ExportThread(QThread):
    progress = Signal(float, str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, project: Project, opts: ExportOptions, parent=None):
        super().__init__(parent)
        self.project, self.opts = project, opts

    def run(self):
        try:
            self.finished_ok.emit(export(self.project, self.opts, self.progress.emit, self.isInterruptionRequested))
        except Cancelled:
            self.failed.emit("")
        except Exception as e:
            self.failed.emit(str(e))
