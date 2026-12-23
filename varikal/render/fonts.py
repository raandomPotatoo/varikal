"""Bundled typefaces, plus any font files the user adds."""

from __future__ import annotations

import shutil
from pathlib import Path

from PySide6.QtGui import QFontDatabase

from ..core.paths import ASSETS, data_dir

FEATURED: list[str] = []


def load_fonts() -> None:
    for folder in (ASSETS / "fonts", data_dir("fonts")):
        for f in sorted([*folder.glob("*.ttf"), *folder.glob("*.otf")]):
            _register(f)


def _register(path: Path) -> list[str]:
    fid = QFontDatabase.addApplicationFont(str(path))
    names = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
    for n in names:
        if n not in FEATURED and not n.startswith(("Noto Sans", "Varikal UI")):
            FEATURED.append(n)
    return names


def add_font(path: str) -> list[str]:
    """Copy a font into the app so projects keep working if the original moves."""
    target = data_dir("fonts") / Path(path).name
    if Path(path).resolve() != target.resolve():
        shutil.copyfile(path, target)
    return _register(target)
