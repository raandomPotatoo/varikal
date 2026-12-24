"""Connects the pieces of a project to the files behind them."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from ..core.model import Piece, Project
from .probe import MediaError, MediaInfo, probe


@lru_cache(maxsize=256)
def _probe(path: str, _changed: float) -> MediaInfo:
    return probe(path)


def info_of(path: str) -> MediaInfo:
    """What is in a file, read once for as long as the file does not change."""
    try:
        changed = os.stat(path).st_mtime
    except OSError as e:
        raise MediaError(f"{Path(path).name} has been moved or deleted.") from e
    return _probe(str(path), changed)


def file_length(p: Project, piece: Piece) -> float:
    try:
        return info_of(p.file_of(piece)).duration
    except MediaError:
        return piece.end


def settle(p: Project, info: MediaInfo | None = None) -> list[str]:
    """Give every piece a real end. Returns the names of files that are missing."""
    missing = []
    if info is None and p.video:
        info = info_of(p.video)
    if info is not None and not info.has_video:
        p.shots = [s for s in p.shots if s.path]
    for x in p.pieces():
        try:
            if x.path:
                long = info_of(x.path).duration
            else:
                long = info.duration if info else 0.0
            if x.end <= 0:
                x.end = long
        except MediaError:
            missing.append(Path(x.path).name)
    return list(dict.fromkeys(missing))
