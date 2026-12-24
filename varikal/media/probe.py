"""Facts about a media file that the rest of the app relies on."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import av

VIDEO_TYPES = (".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi")
IMAGE_TYPES = (".jpg", ".jpeg", ".png", ".webp", ".bmp")
AUDIO_TYPES = (".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus")


class MediaError(RuntimeError):
    pass


@dataclass
class MediaInfo:
    path: str
    duration: float
    has_video: bool
    has_audio: bool
    width: int = 0          # as displayed, after rotation
    height: int = 0
    fps: float = 30.0
    rotation: int = 0       # degrees counter-clockwise to turn decoded frames
    pix_fmt: str = "yuv420p"
    color_range: int = 0    # raw ffmpeg enum values, 0/2 meaning unspecified
    color_space: int = 2
    color_primaries: int = 2
    color_transfer: int = 2
    audio_codec: str = ""
    still: bool = False     # a photo, which can be shown for as long as you like

    @property
    def matrix(self) -> str:
        """The YUV matrix players will assume for this video."""
        if self.color_space in (9, 10):
            return "bt2020"
        if self.color_space in (5, 6):
            return "bt601"
        if self.color_space == 1:
            return "bt709"
        return "bt709" if min(self.width, self.height) >= 720 else "bt601"

    @property
    def full_range(self) -> bool:
        return self.color_range == 2 or self.pix_fmt.startswith("yuvj")

    @property
    def is_hdr(self) -> bool:
        return self.color_transfer in (16, 18)


def probe(path: str | Path) -> MediaInfo:
    try:
        with av.open(str(path)) as c:
            v = next((s for s in c.streams.video if not s.disposition & s.disposition.attached_pic), None)
            a = c.streams.audio[0] if c.streams.audio else None
            if not v and not a:
                raise MediaError(f"{Path(path).name} has no video or audio in it.")
            length = float(c.duration / av.time_base) if c.duration else 0.0
            if not length:
                s = v or a
                length = float(s.duration * s.time_base) if s.duration else 0.0
            info = MediaInfo(str(path), length, bool(v), bool(a),
                             audio_codec=a.codec_context.name if a else "")
            if v:
                cc = v.codec_context
                frame = next(c.decode(v), None)
                rot = int(getattr(frame, "rotation", 0) or 0) % 360 if frame else 0
                w, h = cc.width, cc.height
                info.width, info.height = (h, w) if rot in (90, 270) else (w, h)
                info.rotation = rot
                info.fps = float(v.average_rate or v.guessed_rate or 30)
                if Path(path).suffix.lower() in IMAGE_TYPES:
                    info.still, info.duration, info.fps = True, 3600.0, 30.0
                info.pix_fmt = cc.pix_fmt or "yuv420p"
                info.color_range = int(cc.color_range or 0)
                info.color_space = int(cc.colorspace if cc.colorspace is not None else 2)
                info.color_primaries = int(cc.color_primaries if cc.color_primaries is not None else 2)
                info.color_transfer = int(cc.color_trc if cc.color_trc is not None else 2)
            return info
    except (av.FFmpegError, OSError) as e:
        raise MediaError(f"Could not open {Path(path).name}: {e}") from e
