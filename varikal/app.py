"""Start the app."""

from __future__ import annotations

import sys
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication

from . import APP_NAME, __version__
from .core.paths import ASSETS


def create_app(argv: list[str]) -> QApplication:
    from .render.fonts import load_fonts
    from .ui import theme

    if sys.platform == "win32":
        # Without its own id, Windows files the app under Python and shows Python's icon in the taskbar.
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Varikal.Varikal")
    app = QApplication.instance() or QApplication(argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(str(ASSETS / ("icon.ico" if sys.platform == "win32" else "icon.png"))))
    app.setStyle("Fusion")
    load_fonts()
    app.setFont(QFont(theme.UI_FONT))
    theme.apply(app)
    return app


def _report(kind, error, trace):
    """The installed app has no console, so write problems down where they can be found."""
    from datetime import datetime

    from .core.paths import data_dir
    text = "".join(traceback.format_exception(kind, error, trace))
    try:
        with open(data_dir("logs") / "varikal.log", "a", encoding="utf-8") as f:
            f.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  Varikal {__version__}\n{text}\n")
    except OSError:
        pass
    if sys.stderr:
        sys.stderr.write(text)


def run() -> int:
    """Start, and say why if that fails."""
    sys.excepthook = _report
    try:
        return main()
    except Exception as e:
        _report(type(e), e, e.__traceback__)
        if sys.platform == "win32":
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, f"Varikal could not start.\n\n{e}", APP_NAME, 0x10)
        return 1


def main() -> int:
    app = create_app(sys.argv)
    from .ui import theme
    from .ui.chrome import Splash

    splash = Splash()
    splash.show()
    splash.step(0.15, "Getting the tools ready")
    from .ui.main_window import MainWindow      # most of the loading time is in here

    splash.step(0.7, "Setting up the editor")
    window = MainWindow()
    splash.step(1.0, "Ready")
    window.show()
    splash.close()
    app.styleHints().colorSchemeChanged.connect(lambda _: theme.apply(app))
    if len(sys.argv) > 1:
        window.open_any(sys.argv[1])
    QTimer.singleShot(400, window.welcome)
    return app.exec()
