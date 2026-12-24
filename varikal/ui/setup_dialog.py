"""Fetches the speech tools the first time they are needed.

They are several gigabytes, and which ones are right depends on the graphics
card, so the installer leaves them out.
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QProcessEnvironment
from PySide6.QtWidgets import QHBoxLayout

from ..core.paths import data_dir
from .chrome import SoftDialog
from .widgets import SoftProgress, button, label

NEEDED = ("torch", "torchaudio", "faster_whisper", "transformers", "demucs")
# Torch and torchaudio are a matched pair, and Windows gets no GPU support from the ordinary index.
PAIR = ["torch==2.11.0", "torchaudio==2.11.0"]
CUDA = ["torch==2.11.0", "torchaudio==2.11.0", "--index-url", "https://download.pytorch.org/whl/cu128"]
REST = [*PAIR, "faster-whisper>=1.2,<2", "transformers>=4.56,<6", "peft>=0.17", "demucs>=4.1,<5"]


def speech_ready() -> bool:
    return all(importlib.util.find_spec(m) for m in NEEDED)


def python() -> str:
    """The console Python beside whatever is running, so pip can print."""
    exe = Path(sys.executable)
    beside = exe.with_name("python.exe")
    return str(beside if sys.platform == "win32" and beside.exists() else exe)


# Windows cannot replace files the running app has open, so these must stay at the version they are.
IN_USE = ("numpy", "av", "cffi", "soundfile", "pycparser", "typing_extensions")


def keep_file() -> str:
    lines = []
    for name in IN_USE:
        try:
            lines.append(f"{name}=={importlib.metadata.version(name)}")
        except importlib.metadata.PackageNotFoundError:
            pass
    path = data_dir("cache") / "keep.txt"
    path.write_text("\n".join(lines), "utf-8")
    return str(path)


def steps() -> list[tuple[str, list[str]]]:
    gpu = sys.platform == "win32" and shutil.which("nvidia-smi")
    out = [("Getting the NVIDIA graphics card tools, about 3 GB", CUDA)] if gpu else []
    more = ["nvidia-cublas-cu12>=12.6,<13"] if gpu else []
    return out + [("Getting the speech tools", REST + more)]


class SetupDialog(SoftDialog):
    def __init__(self, parent=None):
        super().__init__("Set up speech tools", parent)
        self.setFixedWidth(540)
        self.queue, self.process, self.stopped, self.last = [], None, False, ""
        size = "about 4 GB, with support for your NVIDIA graphics card" if len(steps()) > 1 else "about 1 GB"
        self.body.addWidget(label("Listening to singing and timing lyrics need extra tools. They are downloaded once, "
                                  f"{size}, and then work without the internet.", "", True))
        self.bar = SoftProgress()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        self.status = label("", "muted", True)
        self.body.addWidget(self.bar)
        self.body.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_button = button("Not now", self.reject)
        self.go = button("Download", self._start, primary=True)
        row.addWidget(self.close_button)
        row.addWidget(self.go)
        self.body.addLayout(row)

    def _start(self):
        self.queue, self.stopped = steps(), False
        self.total, self.log = len(self.queue), open(data_dir("logs") / "setup.log", "wb")
        self.go.hide()
        self.bar.show()
        self.close_button.setText("Stop")
        self._next()

    def _next(self):
        if not self.queue:
            importlib.invalidate_caches()
            self._end("Ready." if speech_ready() else f"Something is missing. Details are in {data_dir('logs') / 'setup.log'}.")
            if speech_ready():
                self.accept()
            return
        self.title_, args = self.queue.pop(0)
        self.done_ = self.total - len(self.queue) - 1
        self.seen = 0
        self.status.setText(self.title_)
        self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONIOENCODING", "utf-8")
        self.process.setProcessEnvironment(env)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._finished)
        self.process.start(python(), ["-m", "pip", "install", "--progress-bar", "off", "--disable-pip-version-check", "-c", keep_file(), *args])

    def _read(self):
        data = bytes(self.process.readAllStandardOutput())
        self.log.write(data)
        self.log.flush()
        for line in data.decode("utf-8", "replace").splitlines():
            line = line.strip()
            if line:
                self.last = line if line.startswith("ERROR") or not self.last.startswith("ERROR") else self.last
            if line.startswith(("Downloading", "Installing")):
                self.seen += 1
                what = line.split("/")[-1].split(" (")[0].split("-")[0] if line.startswith("Downloading") else "Installing"
                size = line[line.rfind("("):] if "(" in line else ""
                self.status.setText(f"{self.title_}\n{what} {size}")
        share = 1 - 0.94 ** self.seen           # the number of parts is not known ahead
        self.bar.setValue(round(1000 * (self.done_ + share) / self.total))

    def _finished(self, code: int, _status):
        if self.stopped:
            self._end("Stopped. What was downloaded is kept, so starting again is quicker.")
        elif code:
            self._end(f"That did not work. Check the internet connection and free disk space, then try again.\n{self.last[:200]}")
        else:
            self._next()

    def _end(self, text: str):
        self.process = None
        self.log.close()
        self.status.setText(text)
        self.bar.hide()
        self.go.setText("Try again")
        self.go.show()
        self.close_button.setText("Close")

    def reject(self):
        if self.process is not None:
            self.stopped = True
            self.process.kill()
            return
        super().reject()
