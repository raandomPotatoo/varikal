"""The open project, with undo, autosave and change signals."""

from __future__ import annotations

import copy
import time
from contextlib import contextmanager
from dataclasses import asdict, fields
from pathlib import Path

from PySide6.QtCore import QFileSystemWatcher, QObject, QTimer, Signal

from ..core import edit
from ..core.lyricfile import LyricFileError, parse
from ..core.model import AudioFx, Cue, Frame, Grade, Project, Shot, Sound, Style, Word
from ..core.paths import data_dir, projects_dir
from ..media.pieces import file_length, info_of, settle
from ..media.probe import MediaError, MediaInfo
from ..text.learner import SpellingLearner
from ..text.phonetic import similarity

SECTIONS = {"cues": "cues_changed", "style": "style_changed", "fx": "fx_changed", "track_fx": "track_fx_changed", "grade": "grade_changed",
            "frame": "frame_changed", "shots": "clips_changed", "sounds": "clips_changed", "linked": "clips_changed", "video": "video_changed"}
CLIPS = ("shots", "sounds", "linked", "cues")      # what cutting and moving may change
UNDO_LIMIT = 200
PHOTO = 4.0         # seconds a photo stays when it is added; drag its end to change that


class Document(QObject):
    cues_changed = Signal()
    style_changed = Signal()
    fx_changed = Signal()
    track_fx_changed = Signal()     # settings of one sound
    fx_target_changed = Signal()
    grade_changed = Signal()
    frame_changed = Signal()
    clips_changed = Signal()        # a sound or the picture was moved, added, muted or removed
    video_changed = Signal()        # the project's own video is another file now
    clip_selected = Signal()
    marks_changed = Signal()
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
        self.clip = ""                      # the id of the piece of picture or sound that is chosen, or nothing
        self.marks: tuple[float | None, float | None] = (None, None)      # a stretch marked in the timeline
        self._fx_target = ""                # the sound the effects page changes; empty means everything together
        self.ripple = False                 # resizing or moving something takes everything after it along
        self.follow_sound = True            # captions move along with the sound they were timed to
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
        missing = settle(project, media) if media else []
        self.selection, self.clip, self.marks, self._fx_target = [], "", (None, None), ""
        self._undo, self._redo, self._open = [], [], None
        self.dirty = False
        self._remember_text()
        self.project_changed.emit()
        self.selection_changed.emit()
        self.history_changed.emit()
        if missing:
            self.notice.emit(f"{', '.join(missing)} could not be found. Put it back where it was, or delete its pieces.")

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

    def retry(self, change):
        """During a drag: go back to how things were, then apply ``change(project)`` to that."""
        for s, v in self._open[2].items():
            setattr(self.project, s, copy.deepcopy(v))
        result = change(self.project)
        self.live("sounds")
        self.live()
        return result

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
        if "video" in sections:
            try:
                self.media = info_of(self.project.video)
            except MediaError as e:
                self.notice.emit(str(e))
            sections = ["video", *(s for s in sections if s != "video")]       # the others look at the new one
        for name in dict.fromkeys(SECTIONS[s] for s in sections):
            getattr(self, name).emit()
        if self.clip and not self.project.piece(self.clip):
            self.select_clip("")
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
            if ids:
                self.select_clip("")        # Delete and Split act on one kind of thing at a time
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

    def set_style(self, values: dict, label: str = "Change style", merge: str = "", whole: bool = False):
        """Change the look of the chosen captions, or of all. ``whole`` is for what only makes sense for all."""
        cues = [] if whole else self.style_target()
        with self.edit(label, "cues" if cues else "style", merge=merge or "style:" + ",".join(sorted(values))):
            if cues:
                base = asdict(self.project.style)
                for c in cues:
                    c.style = {k: v for k, v in {**c.style, **values}.items() if base.get(k) != v}
            else:
                self.project.style = Style.from_dict({**asdict(self.project.style), **values})
        if cues:
            self.style_changed.emit()

    @property
    def fx_target(self) -> str:
        return self._fx_target if self._fx_target in self.project.tracks() else ""

    def aim_fx(self, track: str):
        """Choose which sound the effects page changes."""
        self._fx_target = track
        self.fx_target_changed.emit()

    def current_fx(self) -> AudioFx:
        t = self.fx_target
        return self.project.track_fx.get(t, AudioFx()) if t else self.project.fx

    def set_fx(self, values: dict, label: str = "Change audio"):
        t = self.fx_target
        with self.edit(label, "track_fx" if t else "fx", merge=f"fx:{t}:" + ",".join(sorted(values))) as p:
            new = AudioFx.from_dict({**asdict(self.current_fx()), **values})
            if t:
                new.tempo = 1.0         # speed belongs to the whole video or to a clip
                p.track_fx[t] = new
            else:
                p.fx = new

    def set_grade(self, values: dict, label: str = "Adjust picture", merge: str = ""):
        with self.edit(label, "grade", merge=merge or "grade:" + ",".join(sorted(values))):
            self.project.grade = Grade.from_dict({**asdict(self.project.grade), **values})

    def set_frame(self, **values):
        with self.edit("Change video shape", "frame", merge="frame:" + ",".join(sorted(values))):
            self.project.frame = Frame.from_dict({**asdict(self.project.frame), **values})

    # --- clips --------------------------------------------------------------
    @property
    def dragging(self) -> bool:
        return self._open is not None

    @property
    def has_sound(self) -> bool:
        """Whether there is anything to listen to for lyrics."""
        s = self.project.sung()
        return self.media is not None and s is not None and bool(s.path or self.media.has_audio)

    @property
    def length(self) -> float:
        return self.project.length(self.media)

    @property
    def canvas(self) -> tuple[int, int]:
        """Size of the finished video."""
        return self.project.canvas(self.media) if self.media else (0, 0)

    def select_clip(self, clip: str):
        if clip != self.clip:
            self.clip = clip
            if clip:
                self.select([])
            self.clip_selected.emit()

    def shot_shown(self, t: float):
        """The piece of picture to show at ``t``; at the very end that is still the last one."""
        return self.project.shot_at(min(t, self.length - 0.002))

    def file_length(self, piece) -> float:
        return file_length(self.project, piece)

    # Moving one piece, with those it is linked to.
    def clip_offset(self, clip: str) -> float:
        x = self.project.piece(clip)
        return x.offset if x else 0.0

    def place_clip(self, clip: str, at: float):
        """Put a piece at ``at`` seconds. Use inside ``edit`` or between ``begin`` and ``commit``."""
        p = self.project
        ids = {x.id for x in edit.group(p, clip)}
        if ids:
            edit.shift(p, ids, edit.carried(p, ids, self.follow_sound), at - self.clip_offset(clip))

    def move_clip(self, clip: str, at: float):
        at = self.clip_limits(clip, at)
        if abs(at - self.clip_offset(clip)) > 1e-6:
            with self.edit(self._moving(clip), *CLIPS, merge="clip:" + clip):
                self.place_clip(clip, at)

    def _moving(self, clip: str) -> str:
        return "Move video" if self.project.piece(clip).track == "video" else "Move sound"

    def clip_limits(self, clip: str, at: float) -> float:
        """Keep a piece off its neighbours, and where some of it can still be seen or heard."""
        p, one = self.project, self.project.piece(clip)
        lo, hi = -1e9, 600.0 + self.length
        for x in edit.group(p, clip):
            by = x.offset - one.offset
            others = [y for y in p.tracks()[x.track] if y is not x]
            lo = max([lo, -max(0.0, x.long - 0.5) - by] + [y.stop - by for y in others if y.stop <= x.offset + edit.E])
            hi = min([hi] + [y.offset - x.long - by for y in others if y.offset >= x.stop - edit.E])
        return round(min(max(hi, lo), max(lo, at)), 3)

    # Moving a whole track against the others, however many pieces it has.
    def move_track(self, track: str, at: float):
        lane = self.project.tracks().get(track, [])
        if not lane:
            return
        first = min(lane, key=lambda x: x.offset)
        at = round(min(600.0, max(-max(0.0, first.long - 0.5), at)), 3)
        if abs(at - first.offset) < 1e-6:
            return
        with self.edit("Move video" if track == "video" else "Move sound", *CLIPS, merge="track:" + track) as p:
            ids = {x.id for x in lane}
            edit.shift(p, ids, edit.carried(p, ids, self.follow_sound), at - first.offset)

    def add_sound(self, path: str, name: str, offset: float = 0.0, label: str = "Add sound") -> str:
        s = Sound(path=path, name=name, offset=round(offset, 3))
        s.end = info_of(path).duration
        with self.edit(label, "sounds"):
            self.project.sounds.append(s)
        self.select_clip(s.id)
        return s.id

    def add_backing(self, path: str, name: str, like: str = "") -> str:
        """Add music to sing to, from zero or in step with the sound it was ``like`` made from. Returns its track."""
        with self.edit("Add karaoke track", "sounds") as p:
            if like:
                return edit.mirror_track(p, like, path, name)
            s = Sound(path=path, name=name, end=info_of(path).duration, backing=True)
            p.sounds.append(s)
            return s.track

    def add_split(self, track: str, music: str, singer: str):
        """Put the music and the singer of a sound in its place, each on its own."""
        with self.edit("Separate singer and music", "sounds") as p:
            for path, name, backing in ((music, "Music", True), (singer, "Singer", False)):
                lane = edit.mirror_track(p, track, path, name)
                for s in p.tracks()[lane]:
                    s.backing, s.muted = backing, False
            for s in p.tracks()[track]:
                s.muted = True

    def set_sound(self, track: str, label: str = "Change sound", **values):
        """Change every piece of a sound."""
        with self.edit(label, "sounds", merge=f"sound:{track}:" + ",".join(values)):
            for s in self.project.sounds:
                if track in (s.track, s.id):
                    for k, v in values.items():
                        setattr(s, k, v)

    def set_piece(self, clip: str, label: str, **values):
        """Change one piece, and its linked pieces where the setting means something for them."""
        with self.edit(label, "shots", "sounds", merge=f"piece:{clip}:" + ",".join(values)) as p:
            for x in edit.group(p, clip, True):
                for k, v in values.items():
                    if hasattr(x, k):
                        setattr(x, k, min(v, x.long) if k.startswith("fade") else v)

    def set_speed(self, clip: str, speed: float):
        with self.edit("Change clip speed", *CLIPS, merge="speed:" + clip) as p:
            edit.set_speed(p, clip, min(4.0, max(0.25, speed)))

    def place_picture(self, clips: list[str], **values):
        """Turn, mirror, zoom or move the picture of some clips."""
        with self.edit("Place picture", "shots", merge="place:" + ",".join(clips) + ",".join(values)) as p:
            for s in p.shots:
                if s.id in clips:
                    for k, v in values.items():
                        setattr(s, k, v)

    def remove_sound(self, track: str):
        with self.edit("Remove sound", "sounds"):
            self.project.sounds = [s for s in self.project.sounds if s.track != track]
        self.select_clip("")

    # --- cutting -------------------------------------------------------------
    def cut(self, t: float, clip: str = "") -> bool:
        """Cut the video and its sound at ``t``, or only the given piece and what is linked to it."""
        with self.edit("Cut", *CLIPS) as p:
            made = edit.cut(p, t, clip)
        if made:
            self.select_clip(next((x.id for x in made if x.track == "video"), made[0].id))
        else:
            self.notice.emit("There is nothing to cut here. Move the playhead inside a clip.")
        return bool(made)

    def _last_picture(self, ids: set[str]) -> bool:
        p = self.project
        main = p.shots or [s for s in p.sounds if not s.extra]
        return bool(main) and all(x.id in ids for x in main)

    def delete_clip(self, clip: str, close: bool = True):
        p, one = self.project, self.project.piece(clip)
        if one is None:
            return
        links = edit.group(p, clip)
        if self._last_picture({x.id for x in links}):
            self.notice.emit("This is all that is left of the video, so it cannot be deleted. Cut it first, then delete a part.")
            return
        with self.edit("Delete clip", *CLIPS) as p:
            edit.delete(p, clip, close)
        self.select_clip("")

    def trim_clip(self, clip: str, t: float, side: str):
        with self.edit("Trim clip", *CLIPS) as p:
            done = edit.trim_to(p, clip, t, side)
        if not done:
            self.notice.emit("Move the playhead inside the clip first, to where it should be trimmed.")

    def duplicate_clip(self, clip: str):
        with self.edit("Duplicate clip", *CLIPS) as p:
            new = edit.duplicate(p, clip)
        self.select_clip(new)

    def reorder_clip(self, clip: str, to: float):
        with self.edit("Move clip", *CLIPS) as p:
            edit.reorder(p, clip, to)

    def close_gaps(self):
        with self.edit("Close gaps", *CLIPS) as p:
            n = edit.close_gaps(p)
        self.notice.emit(f"Closed {n} gap{'s' if n > 1 else ''}." if n else "There are no gaps between the clips.")

    def close_gap(self, a: float, b: float):
        with self.edit("Close gap", *CLIPS) as p:
            edit.close_one(p, a, b)

    def add_video(self, path: str, t: float | None = None):
        """Join another video on at the end, or put it in at ``t``."""
        try:
            info = info_of(path)
        except MediaError as e:
            self.notice.emit(str(e))
            return
        if not info.has_video or not self.media or not self.media.has_video:
            self.notice.emit(f"{Path(path).name} has no picture in it." if not info.has_video else "This project has only sound.")
            return
        new = [Shot(path=path, end=PHOTO if info.still else info.duration)]
        if info.has_audio:
            new.append(Sound(path=path, end=info.duration, lane="original"))
        with self.edit("Add video", *CLIPS) as p:
            edit.insert(p, new, t)
        self.select_clip(new[0].id)

    def add_camera(self, path: str, offset: float, start: float, stop: float, turn: int = 0) -> bool:
        """Show what a phone filmed from ``start`` to ``stop``. Its own sound comes along, silenced."""
        long = info_of(path).duration
        begin = min(max(0.0, start - offset), max(0.0, long - 0.2))
        end = min(long, max(begin + 0.2, stop - offset))
        shot = Shot(path=path, offset=round(offset + begin, 3), begin=begin, end=end, turn=turn)
        with self.edit("Add phone video", "video", *CLIPS) as p:
            alone = edit.lay_over(p, shot)
            if info_of(path).has_audio:
                p.sounds.append(Sound(path=path, name="Phone microphone", offset=shot.offset, begin=begin, end=end, muted=True, backing=True))
        self.select_clip(shot.id)
        return alone

    def set_linked(self, on: bool):
        with self.edit("Link clips" if on else "Unlink clips", "linked") as p:
            p.linked = on

    # A stretch between two marks.
    def mark(self, start: float | None, end: float | None):
        if start is not None and end is not None and end - start < edit.SHORTEST:
            start, end = (start, None) if self.marks[0] != start else (None, end)
        self.marks = start, end
        self.marks_changed.emit()

    @property
    def marked(self) -> tuple[float, float] | None:
        """The marked stretch. With one mark set, it runs to that end of the timeline."""
        a, b = self.marks
        if a is None and b is None:
            return None
        a, b = max(0.0, a or 0.0), min(self.length, self.length if b is None else b)
        return (a, b) if b - a >= edit.SHORTEST else None

    def cut_marked(self, keep: bool = False):
        """Remove the marked stretch from the video and its sound, or remove everything else."""
        if not self.marked:
            return
        a, b = self.marked
        inside = {x.id for x in self.project.shots or self.project.sounds if x.offset >= a - edit.E and x.stop <= b + edit.E}
        if not keep and self._last_picture(inside) or keep and not any(
                x.offset < b and x.stop > a for x in self.project.shots or self.project.sounds):
            self.notice.emit("Nothing would be left of the video.")
            return
        with self.edit("Keep marked part" if keep else "Cut out marked part", *CLIPS) as p:
            edit.keep_only(p, a, b) if keep else edit.remove(p, a, b, edit.core_tracks(p))
        self.mark(None, None)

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
