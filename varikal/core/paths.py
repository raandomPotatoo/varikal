"""Where Varikal keeps its files. Everything stays on this computer."""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent.parent / "assets"


def _data_root() -> Path:
    override = os.environ.get("VARIKAL_HOME")
    if override:
        return Path(override)
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local")) / "Varikal"
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support/Varikal"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "varikal"


def data_dir(*parts: str) -> Path:
    """A folder inside the app's private data directory, created on demand."""
    path = _data_root().joinpath(*parts)
    path.mkdir(parents=True, exist_ok=True)
    return path


def projects_dir() -> Path:
    override = os.environ.get("VARIKAL_PROJECTS")
    path = Path(override) if override else Path.home() / "Varikal Projects"
    path.mkdir(parents=True, exist_ok=True)
    return path


def cache_dir_for(media: str | Path) -> Path:
    """Cache folder tied to a media file's path, size and modification time."""
    p = Path(media).resolve()
    st = p.stat()
    key = hashlib.sha1(f"{p}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:16]
    return data_dir("cache", key)
