"""Export and training windows."""

from __future__ import annotations

import copy
import os
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QSettings, Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QHeaderView, QLineEdit,
                               QRadioButton, QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout,
                               QWidget)

from ..core.model import LANGUAGES, Project
from ..core.paths import projects_dir
from ..jobs.runner import Job
from ..media.export import QUALITIES, ExportOptions, ExportThread
from ..media.probe import AUDIO_TYPES, VIDEO_TYPES
from ..ml import models
from .chrome import SoftDialog, ask
from .document import Document
from .phone_link import PhoneDialog
from .widgets import Segmented, SoftProgress, button, label, labelled


def reveal(path: str):
    """Show a file in the system's file manager."""
    if sys.platform == "win32":
        QProcess.startDetached("explorer", ["/select,", os.path.normpath(path)])
    elif sys.platform == "darwin":
        QProcess.startDetached("open", ["-R", path])
    else:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(path).parent)))


class ExportDialog(SoftDialog):
    def __init__(self, doc: Document, parent=None):
        super().__init__("Save video", parent)
        self.doc, self.thread_, self.saved_to = doc, None, ""
        self.setMinimumWidth(540)
        prefs = QSettings()
        col = self.body
        self.choices: dict[str, QRadioButton] = {}
        for key, (name, text) in QUALITIES.items():
            r = QRadioButton(name)
            r.setToolTip(text)
            r.toggled.connect(self._suggest)
            self.choices[key] = r
            col.addWidget(r)
            note = label(text, "muted", True)
            note.setContentsMargins(35, 0, 0, 6)
            col.addWidget(note)
        self.gpu = QCheckBox("Encode with the graphics card if possible")
        self.gpu.setChecked(prefs.value("export/gpu", False, bool))
        self.gpu.setToolTip("Faster. The processor gives slightly smaller files at the same quality.")
        col.addWidget(self.gpu)
        row = QHBoxLayout()
        self.path = QLineEdit()
        self.path.setAccessibleName("Save as")
        self.path.setToolTip("Where the finished video goes. Your original is never overwritten")
        row.addWidget(self.path, 1)
        row.addWidget(button("Choose…", self._browse, tip="Pick a folder and name"))
        col.addSpacing(6)
        col.addLayout(row)
        self.bar = SoftProgress()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        self.status = label("", "muted", True)
        self.status.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        col.addWidget(self.bar)
        col.addWidget(self.status)
        col.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_button = button("Close", self.reject)
        self.show_button = button("Show in folder", lambda: reveal(self.saved_to), tip="Open the folder with the finished video")
        self.show_button.hide()
        self.phone_button = button("Send to phone", lambda: PhoneDialog(self, give=self.saved_to).exec(),
                                   tip="Scan a code to get the finished video on your phone")
        self.phone_button.hide()
        self.go = button("Save video", self._start, primary=True, tip="Burn the captions in and save")
        for b in (self.close_button, self.show_button, self.phone_button, self.go):
            row.addWidget(b)
        col.addLayout(row)
        self._custom = False
        self.path.textEdited.connect(lambda _: setattr(self, "_custom", True))
        self.choices[prefs.value("export/quality", "lossless", str)
                     if prefs.value("export/quality", "lossless", str) in QUALITIES else "lossless"].setChecked(True)

    def quality(self) -> str:
        return next(k for k, r in self.choices.items() if r.isChecked())

    def _suggest(self, on: bool = True):
        if not on or self._custom:
            return
        video = Path(self.doc.project.video)
        folder = Path(self.doc.project.path).parent if self.doc.project.path else video.parent
        name = {"lossless": "captioned lossless", "master": "captioned", "instagram": "instagram"}[self.quality()]
        self.path.setText(str(folder / f"{video.stem} {name}.mp4"))

    def _browse(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save video", self.path.text(), "Video (*.mp4 *.mov *.mkv)",
                                              options=QFileDialog.Option.DontConfirmOverwrite)
        if path:
            self._custom = True
            self.path.setText(path)

    def _start(self):
        out = self.path.text().strip()
        if not out:
            return
        if not out.lower().endswith((".mp4", ".mov", ".mkv")):
            out += ".mp4"
            self.path.setText(out)
        if Path(out).exists() and self.go.text() != "Replace file":
            self.status.setText(f"{Path(out).name} already exists. Press Replace file, or choose another name.")
            self.go.setText("Replace file")
            self.path.textChanged.connect(self._fresh_name)
            return
        prefs = QSettings()
        prefs.setValue("export/quality", self.quality())
        prefs.setValue("export/gpu", self.gpu.isChecked())
        self.thread_ = ExportThread(copy.deepcopy(self.doc.project),
                                    ExportOptions(out, self.quality(), self.gpu.isChecked()), self)
        self.thread_.progress.connect(self._progress)
        self.thread_.finished_ok.connect(self._done)
        self.thread_.failed.connect(self._failed)
        self._busy(True)
        self.thread_.start()

    def _fresh_name(self):
        self.go.setText("Save video")
        self.status.setText("")

    def _busy(self, on: bool):
        for w in (*self.choices.values(), self.gpu, self.path, self.go):
            w.setEnabled(not on)
        self.bar.setVisible(on)
        self.close_button.setText("Stop" if on else "Close")
        self.show_button.setVisible(False)
        self.phone_button.setVisible(False)

    def _progress(self, f: float, text: str):
        self.bar.setValue(round(f * 1000))
        self.status.setText(text)

    def _done(self, path: str):
        self.saved_to = path
        self._busy(False)
        self.go.setText("Save video")
        self.show_button.show()
        self.phone_button.setVisible(self.quality() != "lossless")      # phones cannot open those
        self.status.setText(f"Saved {Path(path).name}, {Path(path).stat().st_size / 2**20:.0f} MB.")

    def _failed(self, why: str):
        self._busy(False)
        self.go.setText("Save video")
        self.status.setText(why or "Stopped. Nothing was saved.")

    def reject(self):
        if self.thread_ and self.thread_.isRunning():
            self.thread_.requestInterruption()
            self.thread_.wait(10000)
            return
        super().reject()


def _needs(table: QTableWidget, b):
    """A button that can only be pressed while something in ``table`` is selected."""
    b.setEnabled(False)
    table.itemSelectionChanged.connect(lambda: b.setEnabled(bool(table.selectedIndexes())))
    return b


class TrainDialog(SoftDialog):
    """Teach the app: songs to learn from, models made here, spellings learned."""

    def __init__(self, doc: Document, options: dict, parent=None):
        super().__init__("Teach Varikal", parent)
        self.doc, self.options, self.job = doc, options, None
        self.resize(720, 660)
        col = self.body
        self.tabs = QTabWidget()
        self.tabs.addTab(self._songs_tab(), "Train on songs")
        self.tabs.addTab(self._models_tab(), "Your models")
        self.tabs.addTab(self._spelling_tab(), "Learned spellings")
        col.addWidget(self.tabs, 1)
        self.bar = SoftProgress()
        self.bar.setRange(0, 1000)
        self.bar.hide()
        self.status = label("", "muted", True)
        col.addWidget(self.bar)
        col.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        self.close_button = button("Close", self.reject)
        self.go = button("Start training", self._start, primary=True, tip="Train on these songs now. This can take hours without a graphics card")
        row.addWidget(self.close_button)
        row.addWidget(self.go)
        col.addLayout(row)
        self.tabs.currentChanged.connect(lambda i: self.go.setVisible(i == 0))
        self._count()

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        w.setObjectName("panel")
        col = QVBoxLayout(w)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(9)
        return w, col

    @staticmethod
    def _table(*heads: str) -> QTableWidget:
        t = QTableWidget(0, len(heads))
        t.setHorizontalHeaderLabels(heads)
        t.verticalHeader().hide()
        t.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        t.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        for i in range(len(heads)):
            t.horizontalHeader().setSectionResizeMode(i, QHeaderView.ResizeMode.Stretch)
        return t

    # --- songs --------------------------------------------------------------
    def _songs_tab(self) -> QWidget:
        w, col = self._page()
        col.addWidget(label("Add songs as video or sound files, each with its lyrics in a text file. Lyrics may be in "
                            "English letters or the original script, timed or not. Everything stays on this computer.",
                            "muted", True))
        self.language = Segmented(LANGUAGES, {k: f"Teach {v} songs" for k, v in LANGUAGES.items()})
        self.language.set(self.doc.project.language)
        self.language.changed.connect(lambda _: self._count())
        col.addWidget(self.language)
        self.songs = self._table("Song", "Lyrics")
        self.songs.setMinimumHeight(130)
        self.songs.setToolTip("Double-click a song to choose other lyrics for it")
        self.songs.cellDoubleClicked.connect(self._change_lyrics)
        col.addWidget(self.songs, 1)
        row = QHBoxLayout()
        row.addWidget(button("Add songs…", self._add_songs, tip="Choose songs; each needs its lyrics in a text file"))
        row.addWidget(_needs(self.songs, button("Remove", self._remove_song, tip="Take the selected songs off the list")))
        row.addStretch(1)
        col.addLayout(row)
        self.corrections = QCheckBox()
        self.corrections.setToolTip("Your own corrections are the best lessons")
        self.corrections.setChecked(True)
        col.addWidget(self.corrections)
        self.count = label("", "muted", True)
        col.addWidget(self.count)
        self.base = QComboBox()
        for key, text in {"small": "Small, trains on most computers", "medium": "Medium, wants a GPU with 10 GB",
                          "large-v3-turbo": "Large turbo, wants a GPU with 12 GB"}.items():
            self.base.addItem(text, key)
        self.base.setAccessibleName("Model to train")
        self.base.setToolTip("Larger models hear better but need more memory")
        col.addWidget(labelled("Model", self.base))
        self.rounds = QComboBox()
        for n, text in {3: "Quick, 3 rounds", 6: "Normal, 6 rounds", 12: "Thorough, 12 rounds"}.items():
            self.rounds.addItem(text, n)
        self.rounds.setCurrentIndex(1)
        self.rounds.setAccessibleName("Training length")
        self.rounds.setToolTip("More rounds help when there are many songs, and take longer")
        col.addWidget(labelled("Length", self.rounds))
        return w

    def _count(self):
        lang = self.language.value()
        self.project_paths = []
        clips = 0
        for path in projects_dir().glob("*/*.varikal"):
            try:
                p = Project.load(path)
            except (OSError, ValueError, KeyError, TypeError):
                continue
            n = sum(c.edited for c in p.cues)
            if p.language == lang and n:
                self.project_paths.append(str(path))
                clips += n
        if self.doc.project.path and self.doc.project.path not in self.project_paths:
            n = sum(c.edited for c in self.doc.project.cues)
            if n and self.doc.project.language == lang:
                self.project_paths.append(self.doc.project.path)
                clips += n
        self.corrections.setText(f"Also learn from captions you corrected ({clips})")
        self.corrections.setEnabled(clips > 0)
        from ..ml.train import load_dataset
        stored = len(load_dataset(lang))
        self.count.setText(f"{stored} clips are already stored from earlier training and will be used again."
                           if stored else "The more songs the better. Start with at least a few minutes of singing.")

    def _add_songs(self):
        kinds = " ".join("*" + e for e in VIDEO_TYPES + AUDIO_TYPES)
        paths, _ = QFileDialog.getOpenFileNames(self, "Add songs", "", f"Video or sound ({kinds})")
        for path in paths:
            stem = Path(path).with_suffix("")
            guess = next((str(stem) + e for e in (".lyrics.txt", ".txt", ".lrc", ".srt") if Path(str(stem) + e).exists()), "")
            if not guess:
                guess, _ = QFileDialog.getOpenFileName(self, f"Lyrics for {Path(path).name}", str(Path(path).parent),
                                                       "Lyrics (*.txt *.lrc *.srt)")
            if not guess:
                continue
            r = self.songs.rowCount()
            self.songs.insertRow(r)
            for c, p in enumerate((path, guess)):
                item = QTableWidgetItem(Path(p).name)
                item.setData(Qt.ItemDataRole.UserRole, p)
                item.setToolTip(p)
                self.songs.setItem(r, c, item)

    def _change_lyrics(self, row: int, _col: int):
        path, _ = QFileDialog.getOpenFileName(self, "Choose lyrics", "", "Lyrics (*.txt *.lrc *.srt)")
        if path:
            self.songs.item(row, 1).setText(Path(path).name)
            self.songs.item(row, 1).setData(Qt.ItemDataRole.UserRole, path)

    def _remove_song(self):
        for r in sorted({i.row() for i in self.songs.selectedIndexes()}, reverse=True):
            self.songs.removeRow(r)

    def _start(self):
        self.doc.flush()
        get = lambda r, c: self.songs.item(r, c).data(Qt.ItemDataRole.UserRole)
        songs = [{"media": get(r, 0), "lyrics": get(r, 1)} for r in range(self.songs.rowCount())]
        self.job = Job("train", self, language=self.language.value(), songs=songs,
                       projects=self.project_paths if self.corrections.isChecked() else [],
                       base=self.base.currentData(), epochs=self.rounds.currentData(),
                       separate=self.options["separate"], gpu=self.options["gpu"])
        self.job.progress.connect(self._progress)
        self.job.done.connect(self._done)
        self.job.failed.connect(self._failed)
        self._busy(True)
        self.job.start()

    def _busy(self, on: bool):
        self.tabs.setEnabled(not on)
        self.go.setEnabled(not on)
        self.bar.setVisible(on)
        self.close_button.setText("Stop" if on else "Close")
        if not on:
            self.job = None

    def _progress(self, f: float, text: str):
        self.bar.setValue(round(f * 1000))
        self.status.setText(text)

    def _done(self, r: dict):
        self._busy(False)
        change = f"Wrong letters in testing went from {r['cer_before']:.0%} to {r['cer_after']:.0%}. "
        if r["active"]:
            verdict = "It also beats the model you were using, so it is now in use."
        elif r["cer_after"] >= r["cer_before"]:
            verdict = "That is not better, so the model you were using stays. More songs usually help."
        elif r.get("cer_usual") is None:
            verdict = ("It could not be compared with the model you were using, so that one stays. "
                       "You can switch under Your models.")
        else:
            verdict = (f"The model you were using is still better, at {r['cer_usual']:.0%}, so it stays. "
                       "More songs usually help.")
        self.status.setText(change + verdict + ("\n" + "\n".join(r["notes"]) if r["notes"] else ""))
        self._count()
        self._fill_models()

    def _failed(self, why: str):
        self._busy(False)
        self.status.setText(why or "Stopped. Clips that were already prepared are kept.")
        self._count()

    def reject(self):
        if self.job:
            self.job.stop()
            return
        super().reject()

    # --- models -------------------------------------------------------------
    def _models_tab(self) -> QWidget:
        w, col = self._page()
        self.models = self._table("Model", "Clips", "Wrong letters before", "after", "In use")
        col.addWidget(self.models, 1)
        row = QHBoxLayout()
        for b in (button("Use this model", lambda: self._set_model(True), tip="Listen with the selected model from now on"),
                  button("Stop using it", lambda: self._set_model(False), tip="Go back to the ready-made model"),
                  button("Delete", self._delete_model, tip="Delete the selected model from this computer")):
            row.addWidget(_needs(self.models, b))
        row.addStretch(1)
        col.addLayout(row)
        self._fill_models()
        return w

    def _fill_models(self):
        items = models.trained()
        self.models.setRowCount(len(items))
        for r, m in enumerate(items):
            for c, text in enumerate((f"{LANGUAGES[m['language']]}, {m['name'][3:]}", str(m["clips"]),
                                      f"{m['cer_before']:.0%}", f"{m['cer_after']:.0%}", "Yes" if m["active"] else "")):
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, m["path"])
                self.models.setItem(r, c, item)

    def _model_path(self) -> str | None:
        row = self.models.currentRow()
        return self.models.item(row, 0).data(Qt.ItemDataRole.UserRole) if row >= 0 else None

    def _set_model(self, on: bool):
        if path := self._model_path():
            models.set_active(path, on)
            self._fill_models()

    def _delete_model(self):
        if path := self._model_path():
            if ask(self, "Delete model", "Delete this model? The training clips are kept.", "Delete", "Keep"):
                models.remove(path)
                self._fill_models()

    # --- spelling -----------------------------------------------------------
    def _spelling_tab(self) -> QWidget:
        w, col = self._page()
        col.addWidget(label("Every correction you make teaches the app how you spell. Remove anything it got wrong.",
                            "muted", True))
        self.words = self._table("Heard", "You write")
        col.addWidget(self.words, 1)
        row = QHBoxLayout()
        row.addWidget(_needs(self.words, button("Forget selected", self._forget, tip="Remove the selected spellings")))
        row.addWidget(button("Forget everything", self._forget_all, tip="Remove every learned spelling"))
        row.addStretch(1)
        col.addLayout(row)
        self._fill_words()
        return w

    def _fill_words(self):
        learner = self.doc.learner
        rows = [("word", n, r) for n, r in reversed(learner.words.items())]
        rows += [("mishear", h, max(o, key=o.get)) for h, o in learner.mishears.items() if o]
        self.words.setRowCount(len(rows))
        for r, (kind, a, b) in enumerate(rows):
            item = QTableWidgetItem(a)
            item.setData(Qt.ItemDataRole.UserRole, kind)
            self.words.setItem(r, 0, item)
            self.words.setItem(r, 1, QTableWidgetItem(b))

    def _forget(self):
        for r in {i.row() for i in self.words.selectedIndexes()}:
            item = self.words.item(r, 0)
            forget = self.doc.learner.forget_word if item.data(Qt.ItemDataRole.UserRole) == "word" else \
                self.doc.learner.forget_mishear
            forget(item.text())
        self.doc.learner.save()
        self._fill_words()

    def _forget_all(self):
        if ask(self, "Forget spellings", "Forget every spelling the app has learned?", "Forget all", "Keep"):
            self.doc.learner.reset()
            self.doc.learner.save()
            self._fill_words()
