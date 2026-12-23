"""Colours, stylesheet and icons.

Pale blue surfaces that look moulded from one sheet (see ``soft.py``). Colour
is kept for meaning: violet marks what is chosen or being sung, blue is a
caption, orange asks for a check, and pink is only ever the playhead.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..core.paths import data_dir

BG = "#E3EDF8"
CARD = "#EDF4FC"
WELL = "#DBE6F3"
HOVER = "#F8FBFF"
LINE = "#C3D3E6"
TEXT = "#2B3A55"
MUTED = "#536684"
FAINT = "#8C9DB8"         # disabled things and tick marks only
ACCENT = "#6A4FCB"
ACCENT_SOFT = "#DCD9F8"
PLAYHEAD = "#E8407F"
CHECK = "#E07B2E"
UI_FONT = "Varikal UI"      # Quicksand at three weights, renamed as its licence asks

HUES = {"violet": ("#6070EC", "#9450D2"), "blue": ("#64B0F6", "#62D3D6"),
        "orange": ("#F6C35A", "#F08F5C"), "pink": ("#F5739C", "#E26ADB")}
_WINDOW = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ECF4FD, stop:1 #D5E3F2)"
_RAISED = "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #F8FBFF, stop:1 #E0EBF7)"
_PRESSED = "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #CFDCEB, stop:0.18 #DBE6F3, stop:1 #E3EDF8)"
_EDGE = "border: 1px solid; border-color: #BCCDE2 #F6FAFF #FBFDFF #C3D3E6;"

QSS = f"""
* {{ font-family: "{UI_FONT}"; font-size: 13px; font-weight: 600; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {_WINDOW}; }}
QWidget#panel, QTabWidget#panel {{ background: transparent; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="heading"] {{ font-size: 15px; font-weight: 700; }}
QLabel[role="title"] {{ font-size: 24px; font-weight: 500; }}
QLabel#toast {{ background: #FAFCFF; border: 1px solid #FFFFFF; border-radius: 14px; padding: 11px 16px; }}
QToolTip {{ background: #FAFCFF; color: {TEXT}; border: 1px solid {LINE}; padding: 5px 7px; }}

QMenuBar {{ background: transparent; padding: 5px 12px 0 12px; }}
QMenuBar::item {{ padding: 5px 11px; border-radius: 9px; background: transparent; }}
QMenuBar::item:selected {{ background: {HOVER}; }}
QMenu {{ background: #F4F8FD; border: 1px solid {LINE}; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 14px; border-radius: 8px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; }}
QMenu::item:disabled {{ color: {FAINT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 5px 8px; }}

QToolBar {{ background: transparent; border: none; spacing: 1px; padding: 10px 14px 8px 18px; }}
QToolBar::separator {{ background: transparent; width: 20px; }}
QToolBar QToolButton {{ padding: 6px 6px 5px 6px; border-radius: 11px; color: {MUTED}; font-size: 11px; font-weight: 700; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 10px; padding: 5px; }}
QToolButton:hover {{ background: {HOVER}; color: {TEXT}; }}
QToolButton:pressed, QToolButton:checked {{ background: {_PRESSED}; }}
QToolButton:disabled {{ color: {FAINT}; }}
QToolButton:focus {{ border: 1px solid {ACCENT}; }}

QPushButton {{ background: {_RAISED}; border: 1px solid #FFFFFF; border-radius: 11px; padding: 8px 16px; font-weight: 700; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: {_PRESSED}; }}
QPushButton:disabled {{ color: {FAINT}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton[soft="true"] {{ padding: 14px 24px; }}
QPushButton[soft="segment"] {{ padding: 9px 4px; }}

QLineEdit, QPlainTextEdit, QDoubleSpinBox, QSpinBox {{
  background: {_PRESSED}; {_EDGE} border-radius: 10px; padding: 6px 9px;
  selection-background-color: {ACCENT}; selection-color: #FFFFFF; }}
QPlainTextEdit {{ background: {WELL}; }}
QComboBox {{ background: {_RAISED}; border: 1px solid; border-color: #FFFFFF #D3E0EE #C3D3E6 #FFFFFF; border-radius: 10px; padding: 7px 11px; }}
QLineEdit:focus, QPlainTextEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QDoubleSpinBox, QSpinBox {{ padding: 4px 5px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{ width: 0; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("@down"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: #F4F8FD; border: 1px solid {LINE}; selection-background-color: {ACCENT_SOFT};
  selection-color: {TEXT}; outline: none; }}
QCheckBox, QRadioButton {{ spacing: 10px; padding: 2px; border-radius: 8px; border: 1px solid transparent; }}
QCheckBox:focus, QRadioButton:focus {{ border-color: {ACCENT}; }}
QCheckBox:disabled, QRadioButton:disabled {{ color: {FAINT}; }}
QCheckBox::indicator {{ width: 42px; height: 24px; image: url("@switch_off"); }}
QCheckBox::indicator:checked {{ image: url("@switch_on"); }}
QCheckBox::indicator:disabled {{ image: url("@switch_dim"); }}
QRadioButton::indicator {{ width: 22px; height: 22px; image: url("@radio_off"); }}
QRadioButton::indicator:checked {{ image: url("@radio_on"); }}

QTabWidget::pane {{ border: none; background: transparent; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; }}
QTabBar::tab {{ background: transparent; color: {MUTED}; padding: 8px 12px; margin: 5px 1px 5px 1px; font-weight: 700;
  border: 1px solid transparent; border-radius: 11px; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QTabBar::tab:selected {{ color: {ACCENT}; background: {_PRESSED}; {_EDGE} }}
QTabBar::tab:focus {{ border: 1px solid {ACCENT}; }}

QSlider {{ min-height: 26px; }}
QSlider::groove:horizontal {{ height: 8px; background: transparent; }}
QSlider::handle:horizontal {{ background: transparent; width: 18px; height: 18px; margin: -5px 0; }}

QListView {{ background: transparent; border: none; outline: none; }}
QTableWidget {{ background: {WELL}; {_EDGE} gridline-color: {LINE}; border-radius: 12px; outline: none; }}
QTableWidget::item {{ padding: 4px 8px; }}
QTableWidget::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{ background: transparent; color: {MUTED}; border: none; padding: 7px; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 13px; margin: 0; }}
QScrollBar::handle {{ background: #B4C6DD; border-radius: 3px; min-width: 40px; min-height: 30px; margin: 3px; }}
QScrollBar::handle:hover {{ background: {FAINT}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QSplitter::handle {{ background: transparent; }}
"""

_ICONS = {
    "new": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/><path d="M14 3v5h5M12 12v6M9 15h6"/>',
    "open": '<path d="M3 19V6a1 1 0 0 1 1-1h5l2 3h8a1 1 0 0 1 1 1v2"/><path d="M3 19l3-8h16l-3 8z"/>',
    "save": '<path d="M5 3h11l4 4v12a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V4z"/><path d="M8 3v5h7V3M8 21v-7h8v7"/>',
    "film": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M8 4v16M16 4v16M3 9h5M3 15h5M16 9h5M16 15h5"/>',
    "ear": '<path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4"/>',
    "paste": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v3H9zM8 11h8M8 15h5"/>',
    "tap": '<path d="M9 11V5a2 2 0 0 1 4 0v6l5 1.500a2 2 0 0 1 1.500 2.200L19 20H10l-4.500-5a1.700 1.700 0 0 1 2.500-2.200z"/><path d="M6 7a5 5 0 0 1 10 0"/>',
    "split": '<path d="M12 3v18" stroke-dasharray="3 2.500"/><path d="M9 7H4v10h5M15 7h5v10h-5"/>',
    "merge": '<path d="M3 7h6v10H3zM15 7h6v10h-6zM9 12h6"/><path d="M11 10l-2 2 2 2M13 10l2 2-2 2"/>',
    "trash": '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/>',
    "undo": '<path d="M8 5L4 9l4 4"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/>',
    "redo": '<path d="M16 5l4 4-4 4"/><path d="M20 9H10a6 6 0 0 0 0 12h3"/>',
    "magnet": '<path d="M5 4h4v8a3 3 0 0 0 6 0V4h4v8a7 7 0 0 1-14 0zM5 8h4M15 8h4"/>',
    "text": '<path d="M7 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z"/><path d="M9 8h6M9 12h6M9 16h3"/>',
    "learn": '<path d="M12 4L2 9l10 5 10-5z"/><path d="M6 11.500V17c3 2.500 9 2.500 12 0v-5.500M22 9v6"/>',
    "export": '<path d="M12 15V3M8 7l4-4 4 4"/><path d="M4 14v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5"/>',
    "play": '<path d="M7 4.500v15l12-7.500z" fill="{c}"/>',
    "pause": '<path d="M7 5h3v14H7zM14 5h3v14h-3z" fill="{c}"/>',
    "prev": '<path d="M17 6l-7 6 7 6zM7 6v12" />',
    "next": '<path d="M7 6l7 6-7 6zM17 6v12"/>',
    "loop": '<path d="M17 2l3 3-3 3"/><path d="M4 11V9a4 4 0 0 1 4-4h12M7 22l-3-3 3-3"/><path d="M20 13v2a4 4 0 0 1-4 4H4"/>',
    "volume": '<path d="M4 9v6h4l5 4V5L8 9z"/><path d="M16.500 9a4 4 0 0 1 0 6M19 6.500a8 8 0 0 1 0 11"/>',
    "phone": '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M6 6h12M6 16h12" stroke-dasharray="2 2"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "add": '<path d="M12 5v14M5 12h14"/>',
    "zoom_in": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500L21 21M10.500 7.500v6M7.500 10.500h6"/>',
    "zoom_out": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500L21 21M7.500 10.500h6"/>',
    "fit": '<path d="M3 5v14M21 5v14M6 12h12M9 9l-3 3 3 3M15 9l3 3-3 3"/>',
    "left": '<path d="M4 6h16M4 12h10M4 18h13"/>',
    "center": '<path d="M4 6h16M7 12h10M5.500 18h13"/>',
    "right": '<path d="M4 6h16M10 12h10M7 18h13"/>',
}


def pixmap(name: str, color: str = TEXT, size: int = 20, ratio: float = 2.0) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">'
           f'{_ICONS[name].replace("{c}", color)}</svg>')
    px = QPixmap(round(size * ratio), round(size * ratio))
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px.width(), px.height()))
    p.end()
    px.setDevicePixelRatio(ratio)
    return px


@lru_cache(maxsize=None)
def icon(name: str, color: str = TEXT) -> QIcon:
    ic = QIcon(pixmap(name, color))
    ic.addPixmap(pixmap(name, ACCENT), QIcon.Mode.Normal, QIcon.State.On)
    ic.addPixmap(pixmap(name, FAINT), QIcon.Mode.Disabled, QIcon.State.Off)
    return ic


def _switch(on: bool, dim: bool = False) -> QPixmap:
    from . import soft

    px = QPixmap(42 * 4, 24 * 4)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.scale(4, 4)
    track = QRectF(1, 2, 40, 20)
    if on:
        soft.lit(p, track, "violet", 10, 0)
    else:
        soft.inset(p, track, 10, 2.5, "#CBD9EA")
    knob = QRectF(23 if on else 3, 4, 16, 16)
    p.setOpacity(0.5 if dim else 1)
    soft.raised(p, knob, 8, 1, "#FFFFFF", "#EEF4FB")
    p.end()
    return px


def _radio(on: bool) -> QPixmap:
    from . import soft

    px = QPixmap(88, 88)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.scale(4, 4)
    soft.inset(p, QRectF(1, 1, 20, 20), 10, 2.5, "#CBD9EA")
    if on:
        soft.lit(p, QRectF(6, 6, 10, 10), "violet", 5, 0)
    p.end()
    return px


def stylesheet() -> str:
    """The stylesheet with its small images, which Qt can only read from files."""
    folder = data_dir("cache", "theme")
    css = QSS
    for name, px in (("down", pixmap("down", MUTED, 32, 1.0)), ("switch_off", _switch(False)), ("switch_on", _switch(True)),
                     ("switch_dim", _switch(False, True)), ("radio_off", _radio(False)), ("radio_on", _radio(True))):
        path = folder / f"{name}.png"
        px.save(str(path))
        css = css.replace(f'"@{name}"', f'"{path.as_posix()}"')
    return css


def alpha(color: str, a: int) -> QColor:
    c = QColor(color)
    c.setAlpha(a)
    return c
