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

import soundfile as sf
from PySide6.QtCore import QRectF, QThread, Signal
from PySide6.QtGui import QImage, QPainter

from ..core.model import Project
from ..render.captions import CaptionPainter, frame_state
from . import audio, effects
from .ffmpeg import ffmpeg_path, popen_flags, run
from .probe import MediaInfo, probe

QUALITIES = {
    "lossless": ("Lossless", "No compression loss at all. Large files for editing and archiving. "
                             "Phones and Instagram cannot open them."),
    "master": ("Near-lossless", "Looks identical to the original and plays everywhere. Best to upload."),
    "instagram": ("Instagram", "At most 1080 pixels wide, sized for quick upload."),
}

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
        crf = 12 if opts.quality == "master" else 17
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
def _removed_after(path: Path):
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def export(project: Project, opts: ExportOptions, progress=lambda f, m: None, cancelled=lambda: False) -> str:
    info = probe(project.video)
    if not info.has_video:
        raise ExportError("This project has only audio, so there is no video to add captions to.")
    out = Path(opts.output)
    if out.resolve() == Path(project.video).resolve():
        raise ExportError("Choose another name. Saving over the original video would destroy it.")
    out.parent.mkdir(parents=True, exist_ok=True)

    w, h, rate = info.width, info.height, project.fx.rate
    fps = min(120.0, info.fps) * rate
    painter = CaptionPainter()
    ox, oy, ow, oh = caption_area(project, painter, w, h)
    over_fmt, strip_fmt, enc_fmt = _FORMATS.get(info.pix_fmt, _FORMATS["yuv420p"])

    sound_part = out.with_name(out.stem + ".part.wav")
    with tempfile.TemporaryDirectory(prefix="varikal-") as tmp, _removed_after(sound_part):
        inputs = ["-i", project.video]
        changed_sound = info.has_audio and not project.fx.is_neutral()
        if changed_sound:
            progress(0.0, "Rendering the audio")
            wav = str(sound_part)       # beside the video: ffmpeg may not see the temp folder
            sf.write(wav, effects.render(audio.load(project.video), project.fx).T, audio.RATE, subtype="FLOAT")
            inputs += ["-i", wav]
        strip = 2 if changed_sound else 1

        # Captions lead by a quarter frame so timestamp rounding cannot make them lag.
        chain = [
            f"[0:v:0]{f'setpts=PTS/{rate:.9f}' if rate != 1 else 'null'}[base]",
            f"[{strip}:v]settb=1/90000,setpts=PTS-{0.25 / fps:.9f}/TB,"
            f"scale=out_color_matrix={info.matrix}:out_range={'pc' if info.full_range else 'tv'},"
            f"format={strip_fmt}[text]",
            f"[base][text]overlay={ox}:{oy}:format={over_fmt}:eof_action=pass[mixed]",
        ]
        final = "[mixed]"
        if opts.quality == "instagram" and min(w, h) > 1080:
            chain.append("[mixed]scale='if(lt(iw,ih),1080,-2)':'if(lt(iw,ih),-2,1080)':flags=lanczos[small]")
            final = "[small]"
        elif opts.quality != "lossless" and (w % 2 or h % 2):
            chain.append("[mixed]crop=trunc(iw/2)*2:trunc(ih/2)*2[even]")
            final = "[even]"

        sound = []
        if changed_sound:
            codec = ["-c:a", "alac"] if opts.quality == "lossless" else ["-c:a", "aac", "-b:a", "320k"]
            sound = ["-map", "1:a:0", *codec]
        elif info.has_audio:
            # Untouched sound is copied bit for bit when the container allows it.
            fits = info.audio_codec in {"aac", "mp3", "alac", "ac3", "eac3"} or out.suffix.lower() == ".mkv"
            sound = ["-map", "0:a:0", "-c:a", "copy" if fits else "aac"] + ([] if fits else ["-b:a", "320k"])

        part = out.with_name(out.stem + ".part" + out.suffix)
        cmd = [ffmpeg_path(), "-hide_banner", "-y", "-loglevel", "error", *inputs,
               "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{ow}x{oh}", "-r", f"{fps:.6f}", "-i", "pipe:0",
               "-filter_complex", ";".join(chain), "-map", final, *sound,
               *video_args(info, opts, enc_fmt), "-fps_mode:v", "passthrough", "-map_metadata", "0",
               "-movflags", "+faststart", str(part)]
        log = open(os.path.join(tmp, "log.txt"), "w+", encoding="utf-8", errors="replace")
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=log, stderr=log, **popen_flags())
        try:
            total = max(1, ceil(info.duration / rate * fps))
            try:
                for n, data in enumerate(_strips(project, painter, total, fps, rate, w, h, (ox, oy, ow, oh))):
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


def _strips(project, painter, total, fps, rate, w, h, area):
    """Yield one RGBA caption strip per frame, redrawing only when it changes."""
    ox, oy, ow, oh = area
    styles = {c.id: project.style.merged(c.style) for c in project.cues}
    last, data = None, b""
    for n in range(total):
        t = n / fps * rate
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
