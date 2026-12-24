"""Colours, stylesheet and icons.

Pale blue surfaces, or slate ones in dark mode, that look moulded from one sheet
(see ``soft.py``). Colour
is kept for meaning: violet marks what is chosen or being sung, blue is a
caption, orange asks for a check, and pink is only ever the playhead.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, QSettings, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtSvg import QSvgRenderer

from ..core.paths import data_dir

UI_FONT = "Varikal UI"      # Quicksand at three weights, renamed as its licence asks

# Each name below becomes a module attribute, e.g. ``theme.TEXT``. Read them when
# painting rather than copying them, because ``use`` swaps the whole set.
LIGHT = dict(
    BG="#E3EDF8", CARD="#EDF4FC", WELL="#DBE6F3", HOVER="#F8FBFF", LINE="#C3D3E6",
    TEXT="#2B3A55", MUTED="#4C5F7D", FAINT="#8C9DB8",       # FAINT is for disabled things and tick marks only
    ACCENT="#6A4FCB", ACCENT_SOFT="#DCD9F8", PLAYHEAD="#E8407F", CHECK="#E07B2E", GOOD="#1F8A5B",
    TOP="#F4F9FE", BOTTOM="#E1ECF7",                        # a raised thing, lit from the top left
    TOP_HOVER="#FFFFFF", BOTTOM_HOVER="#EDF5FD", KNOB="#FFFFFF", KNOB_LOW="#EAF2FB",
    CARD_TOP="#F0F6FD", CARD_BOTTOM="#E2ECF7", TRACK="#CBD9EA", FLOAT="#FAFCFF", MENU="#F4F8FD",
    WINDOW_A="#ECF4FD", WINDOW_B="#D5E3F2", PRESS_A="#CFDCEB", PRESS_B="#DBE6F3", PRESS_C="#E3EDF8",
    EDGE="#BCCDE2 #F6FAFF #FBFDFF #C3D3E6", BOX_EDGE="#FFFFFF #D3E0EE #C3D3E6 #FFFFFF", SCROLL="#B4C6DD",
    RIM="#BEFFFFFF", SHADE="#8FADCF", SHINE="#FFFFFF", SHADE_BY=1.0, SHINE_BY=1.0, CAPTION_INK="#15304A")
DARK = dict(
    BG="#242B38", CARD="#2A3241", WELL="#1E242F", HOVER="#364052", LINE="#414C60",
    TEXT="#E8EDF7", MUTED="#AAB7CE", FAINT="#6B7890",
    ACCENT="#B3A3FF", ACCENT_SOFT="#454070", PLAYHEAD="#FF6B9F", CHECK="#F5A05C", GOOD="#62D6A2",
    TOP="#343E50", BOTTOM="#29313F",
    TOP_HOVER="#404B60", BOTTOM_HOVER="#323C4D", KNOB="#CBD5E6", KNOB_LOW="#9AA8C0",
    CARD_TOP="#2D3646", CARD_BOTTOM="#262E3B", TRACK="#181D27", FLOAT="#364052", MENU="#2D3646",
    WINDOW_A="#272F3D", WINDOW_B="#1F2530", PRESS_A="#181D26", PRESS_B="#1E242F", PRESS_C="#232A36",
    EDGE="#161B24 #343E50 #3A4559 #1A202A", BOX_EDGE="#465269 #2A3241 #1E242F #465269", SCROLL="#4C5970",
    RIM="#1EFFFFFF", SHADE="#0B0E14", SHINE="#5A6985", SHADE_BY=1.35, SHINE_BY=0.28, CAPTION_INK="#0F2438")
globals().update(LIGHT)
dark = False

HUES = {"violet": ("#5768E2", "#8E4BCB"), "blue": ("#64B0F6", "#62D3D6"),
        "orange": ("#F6C35A", "#F08F5C"), "pink": ("#F5739C", "#E26ADB")}


def use(is_dark: bool):
    """Switch every colour. ``apply`` does this and also updates what is on screen."""
    global dark
    dark = is_dark
    globals().update(DARK if is_dark else LIGHT)
    icon.cache_clear()


def _slope(a: str, b: str) -> str:
    return f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {a}, stop:1 {b})"


def _qss() -> str:
    _WINDOW, _RAISED = _slope(WINDOW_A, WINDOW_B), _slope(TOP_HOVER, BOTTOM)
    _PRESSED = f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {PRESS_A}, stop:0.18 {PRESS_B}, stop:1 {PRESS_C})"
    _EDGE = f"border: 1px solid; border-color: {EDGE};"
    return f"""
* {{ font-family: "{UI_FONT}"; font-size: 13px; font-weight: 600; color: {TEXT}; }}
QMainWindow, QDialog {{ background: {_WINDOW}; }}
QDialog#soft {{ background: transparent; }}
QWidget#panel, QTabWidget#panel {{ background: transparent; }}
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {MUTED}; }}
QLabel[role="heading"] {{ font-size: 15px; font-weight: 700; }}
QLabel[role="title"] {{ font-size: 24px; font-weight: 500; }}
QLabel#toast {{ background: {FLOAT}; border: 1px solid {TOP_HOVER}; border-radius: 14px; padding: 11px 16px; }}
QToolTip {{ background: {FLOAT}; color: {TEXT}; border: 1px solid {LINE}; padding: 7px 10px; font-weight: 500; }}

QMenuBar {{ background: transparent; padding: 0; }}
QMenuBar::item {{ padding: 5px 11px; border-radius: 9px; background: transparent; }}
QMenuBar::item:selected {{ background: {HOVER}; }}
QMenu {{ background: {MENU}; border: 1px solid {LINE}; padding: 6px; }}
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

QPushButton {{ background: {_RAISED}; border: 1px solid {TOP_HOVER}; border-radius: 11px; padding: 8px 16px; font-weight: 700; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: {_PRESSED}; }}
QPushButton:disabled {{ color: {FAINT}; }}
QPushButton:focus {{ border-color: {ACCENT}; }}
QPushButton[soft="true"] {{ padding: 14px 24px; }}
QPushButton[soft="segment"] {{ padding: 9px 4px; }}

QLineEdit, QPlainTextEdit, QDoubleSpinBox, QSpinBox {{
  background: {_PRESSED}; {_EDGE} border-radius: 10px; padding: 6px 9px;
  selection-background-color: {ACCENT}; selection-color: {FLOAT}; }}
QPlainTextEdit {{ background: {WELL}; }}
QComboBox {{ background: {_RAISED}; border: 1px solid; border-color: {BOX_EDGE}; border-radius: 10px; padding: 7px 11px; }}
QLineEdit:focus, QPlainTextEdit:focus, QDoubleSpinBox:focus, QSpinBox:focus, QComboBox:focus {{ border: 1px solid {ACCENT}; }}
QDoubleSpinBox, QSpinBox {{ padding: 4px 8px 4px 4px; }}
QDoubleSpinBox::up-button, QDoubleSpinBox::down-button, QSpinBox::up-button, QSpinBox::down-button {{ width: 0; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("@down"); width: 14px; height: 14px; }}
QComboBox QAbstractItemView {{ background: {MENU}; border: 1px solid {LINE}; selection-background-color: {ACCENT_SOFT};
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
QScrollBar::handle {{ background: {SCROLL}; border-radius: 3px; min-width: 40px; min-height: 30px; margin: 3px; }}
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
    "cut": '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/><path d="M8.300 8L20 19M8.300 16L20 5"/>',
    "mark_in": '<path d="M9 4H5v16h4"/><path d="M10 12h9M15 8l4 4-4 4"/>',
    "mark_out": '<path d="M15 4h4v16h-4"/><path d="M14 12H5M9 8l-4 4 4 4"/>',
    "cut_out": '<path d="M4 5v14M20 5v14"/><path d="M9 9l6 6M15 9l-6 6"/>',
    "link": '<path d="M10 14a4 4 0 0 0 6 .500l3-3a4 4 0 0 0-5.700-5.700L12 7"/><path d="M14 10a4 4 0 0 0-6-.500l-3 3a4 4 0 0 0 5.700 5.700L12 17"/>',
    "ripple": '<rect x="3" y="7" width="6" height="10" rx="1.500"/><path d="M12 12h9M17.500 8.500L21 12l-3.500 3.500M12 7v10"/>',
    "trim_start": '<path d="M12 4v16"/><path d="M12 7h8v10h-8"/><path d="M4 7h4M4 17h4M4 7v10" stroke-dasharray="2 2"/>',
    "trim_end": '<path d="M12 4v16"/><path d="M12 7H4v10h8"/><path d="M20 7h-4M20 17h-4M20 7v10" stroke-dasharray="2 2"/>',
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
    "stage": '<path d="M4 20l6.500-8.500"/><circle cx="14" cy="8" r="4.500"/><path d="M11 5l6 6"/><path d="M19 15v5M17 21a1.500 1.500 0 1 0 2-1.400M19 15l3-1"/>',
    "mobile": '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M10.500 4.800h3"/>',
    "photo": '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.500" cy="9.500" r="1.500"/><path d="M4 18l5-5 3.500 3.500L16 12l5 5"/>',
    "phone": '<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M6 6h12M6 16h12" stroke-dasharray="2 2"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "add": '<path d="M12 5v14M5 12h14"/>',
    "zoom_in": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500L21 21M10.500 7.500v6M7.500 10.500h6"/>',
    "zoom_out": '<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500L21 21M7.500 10.500h6"/>',
    "fit": '<path d="M3 5v14M21 5v14M6 12h12M9 9l-3 3 3 3M15 9l3 3-3 3"/>',
    "mic": '<rect x="9" y="2.500" width="6" height="11.500" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3.500M8.500 21.500h7"/>',
    "record": '<circle cx="12" cy="12" r="6.500" fill="#E8407F" stroke="#E8407F"/>',
    "stop": '<rect x="6.500" y="6.500" width="11" height="11" rx="2.500" fill="{c}"/>',
    "sync": '<rect x="2.500" y="4" width="12" height="6" rx="2"/><rect x="9.500" y="14" width="12" height="6" rx="2"/><path d="M9.500 10v3M14.500 11v3"/>',
    "palette": '<path d="M12 3a9 9 0 0 0 0 18c1.600 0 2.200-1 1.800-2.200-.5-1.500.4-2.800 2-2.800H18a3 3 0 0 0 3-3c0-5.500-4-10-9-10z"/><path d="M7.500 12h.01M9.500 7.800h.01M14.500 7.800h.01" stroke-width="2.600"/>',
    "youtube": '<rect x="2.500" y="5" width="19" height="14" rx="4"/><path d="M10 9v6l5-3z" fill="{c}"/>',
    "moon": '<path d="M20 14.500A8.500 8.500 0 0 1 9.500 4a8.500 8.500 0 1 0 10.500 10.500z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 2.500v2M12 19.500v2M2.500 12h2M19.500 12h2M5.300 5.300l1.400 1.400M17.300 17.300l1.400 1.400M5.300 18.700l1.400-1.400M17.300 6.700l1.400-1.400"/>',
    "help": '<path d="M9 9.200a3 3 0 1 1 4.300 2.700c-.9.500-1.300 1-1.300 2.100M12 17.500h.01"/>',
    "min": '<path d="M7 12h10"/>',
    "max": '<rect x="7" y="7" width="10" height="10" rx="2.500"/>',
    "restore": '<rect x="6" y="9" width="9" height="9" rx="2"/><path d="M10 6.500h6a2 2 0 0 1 2 2v6"/>',
    "close": '<path d="M7.500 7.500l9 9M16.500 7.500l-9 9"/>',
    "mute": '<path d="M4 9v6h4l5 4V5L8 9zM17 9.500l5 5M22 9.500l-5 5"/>',
    "camera": '<path d="M4 7.500h3.500L9 5h6l1.500 2.500H20a1 1 0 0 1 1 1V18a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8.500a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.500"/>',
    "music": '<path d="M9 18V6l11-2.500v12"/><circle cx="6.500" cy="18" r="2.500"/><circle cx="17.500" cy="15.500" r="2.500"/>',
    "left": '<path d="M4 6h16M4 12h10M4 18h13"/>',
    "center": '<path d="M4 6h16M7 12h10M5.500 18h13"/>',
    "right": '<path d="M4 6h16M10 12h10M7 18h13"/>',
}


def pixmap(name: str, color: str = "", size: int = 20, ratio: float = 2.0) -> QPixmap:
    color = color or TEXT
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
def icon(name: str, color: str = "") -> QIcon:
    ic = QIcon(pixmap(name, color))
    ic.addPixmap(pixmap(name, ACCENT), QIcon.Mode.Normal, QIcon.State.On)
    ic.addPixmap(pixmap(name, FAINT), QIcon.Mode.Disabled, QIcon.State.Off)
    return ic


def dress(target, name: str):
    """Give a button or action an icon that follows the theme."""
    target.setProperty("themeIcon", name)
    target.setIcon(icon(name))


def dress_label(target, name: str, size: int = 18):
    target.setProperty("themePixmap", name)
    target.setProperty("themePixmapSize", size)
    target.setPixmap(pixmap(name, MUTED, size))


def palette() -> QPalette:
    pal, R = QPalette(), QPalette.ColorRole
    for role, colour in ((R.Window, BG), (R.Base, CARD), (R.AlternateBase, WELL), (R.Button, CARD), (R.Text, TEXT),
                         (R.WindowText, TEXT), (R.ButtonText, TEXT), (R.Highlight, ACCENT), (R.HighlightedText, FLOAT),
                         (R.ToolTipBase, FLOAT), (R.ToolTipText, TEXT), (R.PlaceholderText, FAINT), (R.Link, ACCENT)):
        pal.setColor(role, QColor(colour))
    return pal


def wants_dark(app) -> bool:
    mode = QSettings().value("theme", "light", str)
    return mode == "dark" or (mode == "system" and app.styleHints().colorScheme() == Qt.ColorScheme.Dark)


def apply(app, is_dark: bool | None = None):
    """Set the theme and bring everything already on screen along."""
    use(wants_dark(app) if is_dark is None else is_dark)
    app.setPalette(palette())
    app.setStyleSheet(stylesheet())
    for w in app.allWidgets():
        for target in (w, *w.actions()):
            if name := target.property("themeIcon"):
                target.setIcon(icon(name))
        if name := w.property("themePixmap"):
            w.setPixmap(pixmap(name, MUTED, w.property("themePixmapSize")))
        if hasattr(w, "rethemed"):          # for those that keep drawings or coloured text
            w.rethemed()
        w.update()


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
        soft.inset(p, track, 10, 2.5, TRACK)
    knob = QRectF(23 if on else 3, 4, 16, 16)
    p.setOpacity(0.5 if dim else 1)
    soft.raised(p, knob, 8, 1, "#FFFFFF" if on else KNOB, "#EEF4FB" if on else KNOB_LOW)
    p.end()
    return px


def _radio(on: bool) -> QPixmap:
    from . import soft

    px = QPixmap(88, 88)
    px.fill(Qt.GlobalColor.transparent)
    p = QPainter(px)
    p.scale(4, 4)
    soft.inset(p, QRectF(1, 1, 20, 20), 10, 2.5, TRACK)
    if on:
        soft.lit(p, QRectF(6, 6, 10, 10), "violet", 5, 0)
    p.end()
    return px


def stylesheet() -> str:
    """The stylesheet with its small images, which Qt can only read from files."""
    folder = data_dir("cache", "theme")
    css, tone = _qss(), "dark" if dark else "light"
    for name, px in (("down", pixmap("down", MUTED, 32, 1.0)), ("switch_off", _switch(False)), ("switch_on", _switch(True)),
                     ("switch_dim", _switch(False, True)), ("radio_off", _radio(False)), ("radio_on", _radio(True))):
        path = folder / f"{name}_{tone}.png"
        px.save(str(path))
        css = css.replace(f'"@{name}"', f'"{path.as_posix()}"')
    return css


def alpha(color: str, a: int) -> QColor:
    c = QColor(color)
    c.setAlpha(a)
    return c
