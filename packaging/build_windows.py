"""Build Varikal-Setup.exe on Linux (or in WSL).

    sudo apt install nsis gcc-mingw-w64-x86-64
    python packaging/build_windows.py [work folder]

Takes Python itself from NuGet and the packages as ready-made Windows wheels,
adds the app and a small launcher, and wraps it all in an installer.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PYTHON = "3.12.10"          # the last 3.12 that Python offers for Windows as a ready build
VERSION = re.search(r'__version__ = "(.+)"', (ROOT / "varikal/__init__.py").read_text())[1]
MINGW = "x86_64-w64-mingw32-"

# Parts of Qt and Python the app never loads. Leaving them out halves the size.
QT_SPARE = re.compile(r"(Qml|Quick|Designer|Help|Sql|Test|UiTools|Network|DBus|Concurrent|PrintSupport|Xml|OpenGL|VirtualKeyboard|ShaderTools|Labs|Lottie|pyside6qml|vcamp)")
QT_PLUGINS = ("platforms", "styles", "imageformats", "iconengines")
PY_SPARE = ("test", "idlelib", "tkinter", "turtledemo", "lib2to3", "ensurepip", "__phello__")
# Only of use to people building or testing the libraries themselves.
DEV_ONLY = (".pyi", ".pxd", ".pyx", ".h", ".hpp", ".lib", ".cmake")


def fetch(work: Path) -> tuple[Path, Path]:
    python, wheels = work / "dl" / "python.zip", work / "wheels"
    if not python.exists():
        python.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg", python)
    if not wheels.exists():
        subprocess.run([sys.executable, "-m", "pip", "download", "-q", "-d", str(wheels), "--only-binary=:all:", "--platform", "win_amd64",
                        "--python-version", "3.12", "-r", str(ROOT / "requirements.txt")], check=True)
    return python, wheels


def lay_out(app: Path, python: Path, wheels: Path) -> list[str]:
    """Fill ``app``; returns the package folders the next version must clear first."""
    site = app / "Lib" / "site-packages"
    with zipfile.ZipFile(python) as z:
        for name in z.namelist():
            inner = name.removeprefix("tools/")
            top = inner.split("/")
            if inner == name or name.endswith("/") or top[0] in ("include", "libs") or (top[0] == "Lib" and top[1] in PY_SPARE):
                continue
            to = app / inner
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_bytes(z.read(name))
    ours = set()
    for wheel in sorted(wheels.glob("*.whl")):
        with zipfile.ZipFile(wheel) as z:
            for name in z.namelist():
                parts = name.split("/")
                if name.endswith("/") or parts[0].endswith(".data"):
                    continue
                if parts[0] != "pip" and ("tests" in parts[:-1] or name.endswith(DEV_ONLY)):
                    continue
                if parts[0] == "PySide6" and (parts[1] in ("qml", "typesystems", "glue", "include", "translations", "metatypes", "scripts", "doc", "support")
                                              and len(parts) > 2 or name.endswith((".exe", ".pyi", ".lib"))
                                              or QT_SPARE.search(parts[1]) or parts[1] == "plugins" and parts[2] not in QT_PLUGINS
                                              or parts[-1] == "qpdf.dll"):
                    continue
                to = site / name
                to.parent.mkdir(parents=True, exist_ok=True)
                to.write_bytes(z.read(name))
                ours.add(parts[0])
    shutil.copytree(ROOT / "varikal", site / "varikal", ignore=shutil.ignore_patterns("__pycache__"))
    return sorted(ours | {"varikal"})


def launcher(app: Path, work: Path):
    rc = (HERE / "launcher.rc.in").read_text()
    for key, value in (("@ICON@", str(ROOT / "varikal/assets/icon.ico")), ("@VERSION@", VERSION), ("@COMMAS@", VERSION.replace(".", ","))):
        rc = rc.replace(key, value)
    (work / "launcher.rc").write_text(rc)
    subprocess.run([MINGW + "windres", "-I", str(HERE), str(work / "launcher.rc"), str(work / "launcher.o")], check=True)
    subprocess.run([MINGW + "gcc", "-O2", "-s", "-municode", "-mwindows", "-static", str(HERE / "launcher.c"), str(work / "launcher.o"),
                    "-lshell32", "-o", str(app / "Varikal.exe")], check=True)


def main():
    work = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "build").resolve()
    app, out = work / "app", work / f"Varikal-Setup-{VERSION}.exe"
    shutil.rmtree(app, ignore_errors=True)
    folders = lay_out(app, *fetch(work))
    launcher(app, work)
    old = work / "old.nsh"
    old.write_text("\n".join(f'RMDir /r "$INSTDIR\\runtime\\Lib\\site-packages\\{f}"' if (app / "Lib/site-packages" / f).is_dir()
                             else f'Delete "$INSTDIR\\runtime\\Lib\\site-packages\\{f}"' for f in folders))
    if "--no-installer" in sys.argv:
        return
    subprocess.run(["makensis", "-V2", f"-DAPP={app}", f"-DOUT={out}", f"-DOLD={old}", f"-DVERSION={VERSION}",
                    f"-DICON={ROOT / 'varikal/assets/icon.ico'}", str(HERE / "installer.nsi")], check=True)
    print(out, f"{out.stat().st_size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
