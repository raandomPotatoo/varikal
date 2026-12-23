"""The open project, with undo, autosave and change signals."""

from __future__ import annotations

import copy
import time
from contextlib import contextmanager
from dataclasses import asdict, fields
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from ..core.lyricfile import LyricFileError, parse
from ..core.model import AudioFx, Cue, Project, Style, Word
from ..core.paths import data_dir, projects_dir
from ..media.probe import MediaInfo
from ..text.learner import SpellingLearner
from ..text.phonetic import similarity

SECTIONS = {"cues": "cues_changed", "style": "style_changed", "fx": "fx_changed"}
UNDO_LIMIT = 200


class Document(QObject):
    cues_changed = Signal()
    style_changed = Signal()
    fx_changed = Signal()
    selection_changed = Signal()
    project_changed = Signal()      # another project or video was opened
    history_changed = Signal()
    saved = Signal()
    learned = Signal(str)
    notice = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.project = Project()
        self.media: MediaInfo | None = None
        self.learner = SpellingLearner(data_dir() / "spelling.json")
        self.selection: list[str] = []
        self.style_scope = "all"            # or "selected"
        self.dirty = False
        self._undo: list[tuple] = []
        self._redo: list[tuple] = []
        self._open: tuple | None = None     # an edit in progress, e.g. a drag
        self._save_timer = QTimer(self, singleShot=True, interval=1500)
        self._save_timer.timeout.connect(self.save)
        self._watch = QFileSystemWatcher(self)
        self._watch.fileChanged.connect(lambda _: self._reload_timer.start())
        self._reload_timer = QTimer(self, singleShot=True, interval=300)
        self._reload_timer.timeout.connect(self._reload_lyrics)
        self._own_text = ""

    # --- opening and saving -------------------------------------------------
    def replace(self, project: Project, media: MediaInfo | None):
        self.flush()
        self.project, self.media = project, media
        self.selection = []
        self._undo, self._redo, self._open = [], [], None
        self.dirty = False
        self._remember_text()
        self.project_changed.emit()
        self.selection_changed.emit()
        self.history_changed.emit()

    @staticmethod
    def new_path(video: str) -> str:
        """A fresh project folder named after the video."""
        stem = Path(video).stem or "Untitled"
        name, n = stem, 2
        while (projects_dir() / name).exists():
            name, n = f"{stem} {n}", n + 1
        return str(projects_dir() / name / f"{name}.varikal")

    def save(self, path: str | None = None):
        self._save_timer.stop()
        if path:
            self.project.path = path
        if not self.project.path:
            return
        try:
            self.project.save()
        except OSError as e:
            self.notice.emit(f"The project could not be saved: {e.strerror or e}. "
                             "Free some space or use Save as to choose another folder.")
            return
        self.dirty = False
        self._remember_text()
        self.saved.emit()

    def flush(self):
        """Write anything still waiting to be autosaved."""
        if self.dirty:
            self.save()

    def _remember_text(self):
        if self._watch.files():
            self._watch.removePaths(self._watch.files())
        lp = self.project.lyrics_path
        if lp and lp.exists():
            self._own_text = lp.read_text("utf-8")
            self._watch.addPath(str(lp))

    def _reload_lyrics(self):
        """The timed lyrics were edited in a text editor."""
        lp = self.project.lyrics_path
        if not lp or not lp.exists():
            return
        if str(lp) not in self._watch.files():      # many editors replace the file
            self._watch.addPath(str(lp))
        try:
            text = lp.read_text("utf-8")
            if text == self._own_text:
                return
            cues = parse(text)
        except (OSError, UnicodeDecodeError):
            return
        except LyricFileError as e:
            self.notice.emit(f"{lp.name} was not reloaded. {e}")
            return
        self.adopt_cues(cues, "Edit in text editor")
        self.notice.emit(f"Reloaded {lp.name}")

    def adopt_cues(self, cues: list[Cue], label: str):
        """Take cues from a text file, keeping styles and ids of matching captions."""
        old = list(self.project.cues)
        for c in cues:
            match = min(old, key=lambda o: abs(o.start - c.start), default=None)
            if match and (abs(match.start - c.start) < 0.5 or match.text == c.text):
                old.remove(match)
                c.id, c.style = match.id, match.style
                c.edited = match.edited or match.text != c.text
                confs = {(w.text, round(w.start, 1)): w.conf for w in match.words}
                for w in c.words:
                    w.conf = confs.get((w.text, round(w.start, 1)), 1.0)
        with self.edit(label, "cues"):
            self.project.cues = cues

    # --- undo ---------------------------------------------------------------
    def _snap(self, sections):
        return {s: copy.deepcopy(getattr(self.project, s)) for s in sections}

    def begin(self, label: str, *sections: str):
        if self._open is None:
            self._open = (label, sections, self._snap(sections))

    def commit(self, merge: str = ""):
        if self._open is None:
            return
        label, sections, before = self._open
        self._open = None
        if all(before[s] == getattr(self.project, s) for s in sections):
            return
        now = time.monotonic()
        last = self._undo[-1] if self._undo else None
        if merge and last and last[3] == merge and not self._redo and (
                merge.startswith("once:") or now - last[4] < 1.0):
            self._undo[-1] = (last[0], last[1], last[2], merge, now)
        else:
            self._undo.append((label, sections, before, merge, now))
            del self._undo[:-UNDO_LIMIT]
        self._redo.clear()
        self._touched(sections)
        self.history_changed.emit()

    def cancel(self):
        """Abandon a drag."""
        if self._open:
            _, sections, before = self._open
            self._open = None
            for s, v in before.items():
                setattr(self.project, s, v)
            self._touched(sections)

    @contextmanager
    def edit(self, label: str, *sections: str, merge: str = ""):
        self.commit()
        self.begin(label, *sections)
        try:
            yield self.project
        except BaseException:
            self.cancel()
            raise
        if "cues" in sections:
            self.project.sort()
        self.commit(merge)

    def live(self, section: str = "cues"):
        """Announce a change in the middle of a drag."""
        getattr(self, SECTIONS[section]).emit()

    def _touched(self, sections):
        for s in sections:
            getattr(self, SECTIONS[s]).emit()
        if "cues" in sections:
            self.select([i for i in self.selection if self.project.cue(i)])
        self.touch()

    def touch(self):
        self.dirty = True
        if self.project.path:
            self._save_timer.start()

    def undo(self):
        self._swap(self._undo, self._redo)

    def redo(self):
        self._swap(self._redo, self._undo)

    def _swap(self, source, target):
        self.commit()
        if not source:
            return
        label, sections, state, *_ = source.pop()
        target.append((label, sections, self._snap(sections), "", 0.0))
        for s, v in state.items():
            setattr(self.project, s, v)
        self._touched(sections)
        self.history_changed.emit()

    @property
    def undo_label(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    @property
    def redo_label(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    # --- selection ----------------------------------------------------------
    def select(self, ids: list[str]):
        if ids != self.selection:
            self.selection = ids
            self.selection_changed.emit()

    def selected(self) -> list[Cue]:
        return [c for c in self.project.cues if c.id in self.selection]

    # --- look ---------------------------------------------------------------
    def style_target(self) -> list[Cue]:
        """Captions a style change applies to; empty means the whole project."""
        return self.selected() if self.style_scope == "selected" else []

    def current_style(self) -> Style:
        target = self.style_target()
        return self.project.style.merged(target[0].style) if target else self.project.style

    def style_of(self, cue: Cue) -> Style:
        return self.project.style.merged(cue.style)

    def set_style(self, values: dict, label: str = "Change style", merge: str = ""):
        cues = self.style_target()
        with self.edit(label, "cues" if cues else "style", merge=merge or "style:" + ",".join(sorted(values))):
            if cues:
                base = asdict(self.project.style)
                for c in cues:
                    c.style = {k: v for k, v in {**c.style, **values}.items() if base.get(k) != v}
            else:
                self.project.style = Style.from_dict({**asdict(self.project.style), **values})
        if cues:
            self.style_changed.emit()

    def set_fx(self, values: dict, label: str = "Change audio"):
        with self.edit(label, "fx", merge="fx:" + ",".join(sorted(values))):
            self.project.fx = AudioFx.from_dict({**asdict(self.project.fx), **values})

    # --- text ---------------------------------------------------------------
    def set_text(self, cue_id: str, text: str):
        """Change a caption's words and learn from the difference."""
        cue = self.project.cue(cue_id)
        if cue is None or not text.strip() or text.split() == cue.text.split() and text.strip() == cue.text:
            return
        before = {w.start: (w.native, w.text) for w in cue.words}
        with self.edit("Edit words", "cues"):
            cue.set_text(text)
            cue.edited = True
            lessons = []
            for w in cue.words:
                native, old = before.get(w.start, ("", ""))
                if not old or old == w.text:
                    continue
                lesson = self.learner.learn(native, old, w.text)
                if lesson:
                    lessons.append(lesson)
                if native and similarity(old, w.text) < 0.6:
                    w.native = ""       # a different word: the original script is wrong too
        if lessons:
            self.learner.save()
            self.learned.emit("Learned: " + "; ".join(lessons[:2]))

    def add_cue(self, t: float, end_limit: float) -> str:
        """An empty-ish caption at the playhead, squeezed into the free space."""
        cues = self.project.cues
        start = max([t] + [c.end for c in cues if c.start <= t < c.end])
        end = min([start + 2.0, end_limit] + [c.start for c in cues if c.start > start])
        if end - start < 0.2:
            self.notice.emit("There is no room for a caption here. Move the playhead to a gap.")
            return ""
        cue = Cue([Word("New", start, 0), Word("caption", 0, 0)], start, end, edited=True)
        cue.retime_evenly()
        with self.edit("Add caption", "cues"):
            cues.append(cue)
        self.select([cue.id])
        return cue.id

    def style_fields(self) -> set[str]:
        return {f.name for f in fields(Style)}
