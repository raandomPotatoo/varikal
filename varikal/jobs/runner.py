"""Starts worker processes for the interface and relays their progress."""

from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from ..core.paths import data_dir
from .worker import MARK

PACKAGE_ROOT = str(Path(__file__).resolve().parents[2])


class Job(QObject):
    progress = Signal(float, str)
    done = Signal(dict)
    failed = Signal(str)       # empty when the user stopped it

    def __init__(self, kind: str, parent=None, **params):
        super().__init__(parent)
        self.kind = kind
        self._dir = tempfile.TemporaryDirectory(prefix="varikal-job-")
        self._result = Path(self._dir.name) / "result.json"
        spec = Path(self._dir.name) / "job.json"
        spec.write_text(json.dumps({"kind": kind, "result": str(self._result), **params}, ensure_ascii=False), "utf-8")
        self._error, self._stopped, self._pending, self._closed = "", False, b"", False
        self._log = open(data_dir("logs") / f"{kind}.log", "wb")
        self._p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONPATH", os.pathsep.join(filter(None, [PACKAGE_ROOT, env.value("PYTHONPATH")])))
        env.insert("PYTHONIOENCODING", "utf-8")
        self._p.setProcessEnvironment(env)
        self._p.readyReadStandardOutput.connect(self._read)
        self._p.readyReadStandardError.connect(self._read_err)
        self._p.finished.connect(self._finished)
        self._p.errorOccurred.connect(self._start_failed)
        self._args = ["-m", "varikal.jobs.worker", str(spec)]

    def start(self) -> "Job":
        self._p.start(sys.executable, self._args)
        return self

    def stop(self):
        self._stopped = True
        self._p.kill()

    def wait(self, ms: int = 5000):
        self._p.waitForFinished(ms)

    def _read_err(self):
        if not self._closed:
            self._log.write(bytes(self._p.readAllStandardError()))

    def _read(self):
        if self._closed:
            return
        self._pending += bytes(self._p.readAllStandardOutput())
        *lines, self._pending = self._pending.split(b"\n")
        for raw in lines:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith(MARK):
                self._log.write(raw + b"\n")
                continue
            msg = json.loads(line[len(MARK):])
            if "progress" in msg:
                self.progress.emit(msg["progress"], msg["message"])
            self._error = msg.get("error", self._error)

    def _start_failed(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._error = "The background process could not start."
            self._finished(1, None)

    def _finished(self, code, _status):
        if self._closed:
            return
        self._read()
        self._read_err()
        self._closed = True
        self._log.close()
        result = None
        if code == 0 and self._result.exists():
            result = json.loads(self._result.read_text("utf-8"))
        self._dir.cleanup()
        if self._stopped:
            self.failed.emit("")
        elif result is None:
            self.failed.emit(self._error or f"The job stopped unexpectedly. Details are in {data_dir('logs')}.")
        else:
            self.done.emit(result)
