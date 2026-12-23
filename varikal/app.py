"""Start the app."""

from __future__ import annotations

import sys

from PySide6.QtGui import QColor, QFont, QPalette
from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__


def create_app(argv: list[str]) -> QApplication:
    from .render.fonts import load_fonts
    from .ui import theme

    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    pal = QPalette()
    for role, colour in ((QPalette.ColorRole.Window, theme.BG), (QPalette.ColorRole.Base, theme.CARD),
                         (QPalette.ColorRole.Button, theme.CARD), (QPalette.ColorRole.Text, theme.TEXT),
                         (QPalette.ColorRole.WindowText, theme.TEXT), (QPalette.ColorRole.ButtonText, theme.TEXT),
                         (QPalette.ColorRole.Highlight, theme.ACCENT), (QPalette.ColorRole.PlaceholderText, theme.FAINT)):
        pal.setColor(role, QColor(colour))
    app.setPalette(pal)
    load_fonts()
    app.setFont(QFont(theme.UI_FONT))
    app.setStyleSheet(theme.stylesheet())
    return app


def main() -> int:
    app = create_app(sys.argv)
    from .ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    if len(sys.argv) > 1:
        window.open_any(sys.argv[1])
    return app.exec()
