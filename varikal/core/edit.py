"""Cutting, trimming and rearranging the pieces of a project.

Every function works on the numbers in a ``Project`` and nothing else. Two rules
hold throughout: pieces that are linked are treated as one, and captions go
wherever the sound they were timed to goes.
"""

from __future__ import annotations

from copy import copy, deepcopy

from .model import MIN_WORD, Cue, Piece, Project, Shot, new_id

E = 1e-3            # times closer than this are the same moment
SHORTEST = 0.1      # seconds; anything smaller cannot be grabbed or seen
FOREVER = 1e9


def group(p: Project, piece_id: str, linked: bool | None = None) -> list[Piece]:
    """The piece and, while linking is on, everything linked to it."""
    one = p.piece(piece_id)
    if one is None:
        return []
    if one.link and (p.linked if linked is None else linked):
        return [x for x in p.pieces() if x.link == one.link]
    return [one]


def leads(p: Project, pieces: list[Piece]) -> bool:
    """Whether these pieces carry the video, so that time closes up when they go. Extra sounds do not."""
    return any(x.track == ("video" if p.shots else "original") for x in pieces)


def core_tracks(p: Project) -> set[str]:
    """The tracks that belong together: the picture, its sound and whatever the lyrics are sung on.

    Cutting the video cuts these. Background music and other extras play on.
    """
    links = {x.link for x in p.shots if x.link}
    return {"video", "original", p.sung_track()} | {s.track for s in p.sounds if s.link in links}


def _put(p: Project, tracks: dict[str, list[Piece]]):
    """Store changed tracks, in order of time within each track.

    Should two pieces of a track meet after an edit on unlinked clips, the earlier one gives way.
    """
    for name, lane in tracks.items():
        lane = sorted(lane, key=lambda x: x.offset)
        unknown = {x.id for x in lane if not x.end}         # their file is missing; keep them until it is back
        for x, y in zip(lane, lane[1:]):
            if x.stop > y.offset + E:
                _head(x, y.offset)
        tracks[name] = [x for x in lane if x.long >= 0.02 or x.id in unknown]
    p.shots = sorted(tracks.pop("video", []), key=lambda s: s.offset)
    p.sounds = [s for lane in tracks.values() for s in sorted(lane, key=lambda s: s.offset)]


def _keep_lane(piece: Piece):
    """A copy of a sound needs to say which lane it belongs to, as its id will differ."""
    if piece.track != "video":
        piece.lane = piece.track


def _tail(piece: Piece, t: float) -> Piece:
    """What is left of ``piece`` from ``t`` on, as a new piece."""
    right = copy(piece)
    _keep_lane(right)
    right.id, right.begin, right.offset, right.fade_in = new_id(), piece.source(t), t, 0.0
    right.fade_out = min(piece.fade_out, right.long)
    return right


def _head(piece: Piece, t: float):
    """Shorten ``piece`` so it ends at ``t``."""
    _keep_lane(piece)
    piece.end, piece.fade_out = piece.source(t), 0.0
    piece.fade_in = min(piece.fade_in, piece.long)


# --- captions --------------------------------------------------------------
def _middle(c) -> float:
    return (c.start + c.end) / 2


def _cut_cues(cues: list[Cue], a: float, b: float, close: bool) -> list[Cue]:
    """Take ``a``..``b`` out of the captions. One that is cut in half keeps the words still sung."""
    by, out = (b - a if close else 0.0), []
    for c in cues:
        if c.end <= a + E:
            out.append(c)
            continue
        if c.start >= b - E:
            c.shift(-by)
            out.append(c)
            continue
        c.words = [w for w in c.words if not a <= _middle(w) < b]
        if not c.words:
            continue
        for w in c.words:
            if _middle(w) >= b:
                w.start, w.end = max(w.start, b) - by, max(w.end, b) - by
            else:
                w.end = min(w.end, a)
        c.words[-1].br = False
        start = c.start if c.start < a else b - by
        end = c.end - by if c.end > b else a
        if not any(w.start < a - E for w in c.words):       # only the words after the cut are left
            start = max(start, b - by)
        c.start, c.end = start, max(end, start + 0.05 * len(c.words))
        c.fit_words()
        out.append(c)
    return out


def _split_cues(p: Project, *times: float):
    """Break captions that run across any of ``times``, so each half can go with its own piece."""
    for t in times:
        for c in list(p.cues):
            left, right = [w for w in c.words if _middle(w) < t], [w for w in c.words if _middle(w) >= t]
            if not left or not right or not c.start < t < c.end:
                continue
            new = deepcopy(c)
            new.id, new.words, new.start = new_id(), deepcopy(right), t
            c.words, c.end = left, t
            left[-1].br = False
            for one in (c, new):
                one.end = max(one.end, one.start + 0.05 * len(one.words))
                one.fit_words()
            p.cues.append(new)


# --- captions that push the others along -----------------------------------
def _room(cues: list[Cue], limit: float) -> float:
    """How much later captions can go before the last one leaves the video."""
    return max(0.0, limit - max((c.end for c in cues), default=0.0))


def push_end(p: Project, cue_id: str, side: str, to: float, limit: float):
    """Resize a caption. Every caption on the side of the moving edge goes with it."""
    c = p.cue(cue_id)
    if side == "end":
        rest = [o for o in p.cues if o is not c and o.start >= c.end - E]
        was = c.end
        c.trim(end=min(to, was + _room([c, *rest], limit)))
        by = c.end - was
    else:
        rest = [o for o in p.cues if o is not c and o.end <= c.start + E]
        was = c.start
        c.trim(start=max(to, was - max(0.0, min(o.start for o in [c, *rest]))))
        by = c.start - was
    for o in rest:
        o.shift(by)


def push_move(p: Project, ids: set[str], by: float, limit: float):
    """Move captions together with all that come after them."""
    first = min(c.start for c in p.cues if c.id in ids)
    rest = [c for c in p.cues if c.id in ids or c.start >= first - E]
    before = max([0.0] + [c.end for c in p.cues if c not in rest])
    by = min(max(by, min(0.0, before - first)), _room(rest, limit))
    for c in rest:
        c.shift(by)


def push_word(p: Project, cue_id: str, i: int, side: str, to: float, limit: float):
    """Change when a word starts or ends. The words and captions that come later keep their distance."""
    c = p.cue(cue_id)
    words, rest = c.words, [o for o in p.cues if o.id != cue_id and o.start >= c.end - E]
    if side == "end":
        w, was, low, later = words[i], words[i].end, words[i].start + MIN_WORD, words[i + 1:]
    else:
        before = words[i - 1] if i else None
        joined = before is not None and words[i].start - before.end < 0.021
        was, later = words[i].start, words[i:]
        low = c.start if before is None else before.start + MIN_WORD if joined else before.end
    by = min(max(to, low), was + _room([c, *rest], limit)) - was
    if side == "end":
        w.end += by
    elif joined:
        before.end += by
    for w in later:
        w.start, w.end = w.start + by, w.end + by
    c.end += by
    for o in rest:
        o.shift(by)


# --- cutting ---------------------------------------------------------------
def cut(p: Project, t: float, piece_id: str = "") -> list[Piece]:
    """Cut at ``t``: one piece and its links, or the video with its sound. Returns the new right-hand pieces."""
    inside = [x for x in (group(p, piece_id, True) if piece_id else [x for x in p.pieces() if x.track in core_tracks(p)])
              if x.offset + SHORTEST <= t + E and t - E <= x.stop - SHORTEST]
    if not inside:
        return []
    left, right, made = inside[0].link or new_id(), new_id(), []
    tracks = p.tracks()
    for x in inside:
        new = _tail(x, t)
        _head(x, t)
        x.link, new.link = left, right
        tracks[x.track].append(new)
        made.append(new)
    _put(p, tracks)
    if len(inside) > 1 or inside[0].track == "video":
        p.linked = True         # or the halves of the picture and its sound would drift apart
    return made


def remove(p: Project, a: float, b: float, only: set[str] | None = None, close: bool = True, words: bool = True):
    """Take the time ``a``..``b`` out of the tracks in ``only`` (or all of them).

    With ``close``, everything that comes later moves up. A sound that plays
    straight through and is not in ``only``, such as background music, is left alone.
    ``words`` says whether captions sung in that time go too.
    """
    if b - a < E:
        return
    sung, tracks, moved, tails = p.sung_track(), p.tracks(), set(), {}
    for name, lane in tracks.items():
        hit, kept = only is None or name in only, []
        if not hit and any(x.offset < b - E and x.stop > a + E for x in lane):
            continue            # something plays on here, so moving what follows would land on top of it
        for x in lane:
            if hit and x.offset < b - E and x.stop > a + E:
                if x.stop > b + E:
                    tail = _tail(x, b)
                    if x.offset < a - E:
                        tail.link = tails.setdefault(x.link, new_id())      # both ends of a hole are pieces of their own
                    else:
                        tail.id = x.id
                    if tail.long >= 0.02:
                        kept.append(tail)
                if x.offset < a - E:
                    _head(x, a)
                    if x.long >= 0.02:
                        kept.append(x)
            else:
                kept.append(x)
        for x in kept if close else ():
            if x.offset >= b - E:
                x.offset = max(a, x.offset - (b - a)) if hit else x.offset - (b - a)
                moved.add(name)
        tracks[name] = kept
    if only is None or sung in only:
        if words:
            p.cues = _cut_cues(p.cues, a, b, close)
    elif close and sung in moved:
        for c in p.cues:
            if _middle(c) >= b:
                c.shift(a - b)
    if tails and (only is None or "video" in only):
        p.linked = True
    _put(p, tracks)
    p.sort()


def delete(p: Project, piece_id: str, close: bool = True):
    """Remove a piece and what is linked to it. Taking away only a sound moves nothing and keeps the captions."""
    one = p.piece(piece_id)
    if one is None:
        return
    links = group(p, piece_id)
    ids, a, b = {x.id for x in links}, one.offset, one.stop
    main = leads(p, links)
    remove(p, a, b, {x.track for x in links}, close and main, main)
    # Linked sound that stuck out a little past the picture would only be a leftover click.
    crumbs = {x.id for x in p.pieces() if x.id in ids and x.long < 0.25}
    p.sounds = [x for x in p.sounds if x.id not in crumbs]


def keep_only(p: Project, a: float, b: float):
    """Remove everything outside ``a``..``b`` and start the timeline there."""
    remove(p, b, FOREVER, close=False)
    remove(p, -FOREVER, a, close=False)
    for x in p.pieces():
        x.offset -= a
    for c in p.cues:
        c.shift(-a)


def close_gaps(p: Project) -> int:
    """Pull shots together wherever the picture is black in between. Returns how many gaps there were."""
    gaps = [(x.stop, y.offset) for x, y in zip(p.shots, p.shots[1:]) if y.offset - x.stop > E]
    for a, b in reversed(gaps):
        close_one(p, a, b)
    return len(gaps)


def close_one(p: Project, a: float, b: float):
    """Take a gap in the picture out of every track that does not play on through it."""
    remove(p, a, b, {name for name, lane in p.tracks().items() if not any(x.offset < a - E and x.stop > b + E for x in lane)})


# --- trimming --------------------------------------------------------------
def trim_to(p: Project, piece_id: str, t: float, side: str) -> bool:
    """Drop what comes before (``start``) or after (``end``) ``t`` in a piece, and close up.

    Closing up shifts things, so linked pieces always come along, whatever the switch says.
    """
    one = p.piece(piece_id)
    if one is None or not one.offset + SHORTEST <= t + E or not t - E <= one.stop - SHORTEST:
        return False
    links = group(p, piece_id, True)
    if leads(p, links):
        a, b = (one.offset, t) if side == "start" else (t, one.stop)
        remove(p, a, b, {x.track for x in links})
    else:
        move_edge(p, [x.id for x in links], side, t)
    return True


def stretch(p: Project, piece_id: str, side: str, to: float, long_of) -> float:
    """Drag one end of a piece to ``to``, with everything after it moving along.

    Pulling inwards trims, pulling outwards brings back what was trimmed. An
    extra sound has nothing to push, so it is trimmed on its own. Returns where
    the edge ended up, in the time before the drag.
    """
    one, links = p.piece(piece_id), group(p, piece_id)
    if not leads(p, links):
        ids, lo, hi = edge_limits(p, piece_id, side, long_of)
        to = min(hi, max(lo, to))
        move_edge(p, ids, side, to)
        return to
    near = [x for x in links if abs((x.offset if side == "start" else x.stop) - (one.offset if side == "start" else one.stop)) < 0.05]
    if side == "start":
        a = one.offset
        to = max(min(to, max(a, one.stop - SHORTEST)), a - min(x.begin / x.speed for x in near))
        if to > a:
            remove(p, a, to, {x.track for x in near})
        elif to < a:
            by, ids = a - to, {x.id for x in near}
            ends = {x.id: x.end for x in near}
            _open(p, a, by, skip=ids)
            for x in near:
                x.begin, x.end = x.begin - by * x.speed, ends[x.id]
    else:
        b = one.stop
        room = min((long_of(x) - x.end) / x.speed for x in near)
        to = min(max(to, min(b, one.offset + SHORTEST)), b + max(0.0, room))
        if to < b:
            remove(p, to, b, {x.track for x in near})
        elif to > b:
            _open(p, b, to - b, skip={x.id for x in near})
            for x in near:
                x.end += (to - b) * x.speed
    _put(p, p.tracks())
    p.sort()
    return to


def edge_limits(p: Project, piece_id: str, side: str, long_of) -> tuple[list[str], float, float]:
    """Which pieces an edge drags along, and how far it may go. ``long_of(piece)`` is its file's length."""
    one = p.piece(piece_id)
    at = one.offset if side == "start" else one.stop
    together = [x for x in group(p, piece_id) if x is one or abs((x.offset if side == "start" else x.stop) - at) < 0.05]
    lo, hi = -FOREVER, FOREVER
    for x in together:
        others = [y for y in p.tracks()[x.track] if y is not x]
        if side == "start":
            lo = max([lo, x.offset - x.begin / x.speed] + [y.stop for y in others if y.stop <= x.offset + E])
            hi = min(hi, x.stop - SHORTEST)
        else:
            lo = max(lo, x.offset + SHORTEST)
            hi = min([hi, x.offset + (long_of(x) - x.begin) / x.speed] + [y.offset for y in others if y.offset >= x.stop - E])
    return [x.id for x in together], min(lo, at), max(hi, at)


def move_edge(p: Project, ids: list[str], side: str, t: float):
    """Put one end of some pieces at ``t``, showing more or less of their files."""
    for x in p.pieces():
        if x.id in ids:
            if side == "start":
                x.begin, x.offset = max(0.0, x.source(t)), t
            else:
                x.end = x.source(t)
            x.fade_in, x.fade_out = min(x.fade_in, x.long), min(x.fade_out, x.long)


# --- moving ----------------------------------------------------------------
def carried(p: Project, ids: set[str], follow: bool = True) -> set[str]:
    """Captions sung in the given pieces."""
    track = p.sung_track()
    lane = p.tracks().get(track, [])
    if not follow:
        return set()
    if len(lane) == 1:
        return {c.id for c in p.cues} if lane[0].id in ids else set()
    return {c.id for c in p.cues if any(x.id in ids and x.offset <= _middle(c) < x.stop for x in lane)}


def shift(p: Project, ids: set[str], cues: set[str], by: float):
    for x in p.pieces():
        if x.id in ids:
            x.offset += by
    for c in p.cues:
        if c.id in cues:
            c.shift(by)


def seams(p: Project, piece_id: str) -> list[float]:
    """Where a piece could be put in between the others of its track."""
    one = p.piece(piece_id)
    return sorted({t for x in p.tracks()[one.track] if x is not one for t in (x.offset, x.stop)})


def reorder(p: Project, piece_id: str, to: float):
    """Lift a piece out and put it in at the seam ``to``. The pieces it passes close up behind it."""
    links = group(p, piece_id)
    if not links:
        return
    one = next((x for x in links if x.track == "video"), p.piece(piece_id))
    a, b, ids = one.offset, one.stop, {x.id for x in links}
    if a - E <= to <= b + E:
        return
    mine, passed = (to - b, a - b) if to > b else (to - a, b - a)
    lo, hi = (b, to) if to > b else (to, a)
    everything = p.linked and leads(p, links)
    others: set[str] = set()
    for name, lane in p.tracks().items():
        if not any(x.id in ids for x in lane):
            # A sound that plays across a seam, like background music, stays where it is with its whole lane.
            if not everything or any(x.offset < t - E and x.stop > t + E for x in lane for t in (a, b, to)):
                continue
            ids |= {x.id for x in lane if x.offset >= a - E and x.stop <= b + E}
        others |= {x.id for x in lane if x.id not in ids and x.offset >= lo - E and x.stop <= hi + E}
    sung = {x.id for x in p.tracks().get(p.sung_track(), [])}
    if sung & (ids | others):
        _split_cues(p, a, b, to)
    words = carried(p, ids & sung), carried(p, others & sung)
    shift(p, ids, words[0], mine)
    shift(p, others, words[1] - words[0], passed)
    _put(p, p.tracks())
    p.sort()


def set_speed(p: Project, piece_id: str, speed: float):
    """Play a piece and what is linked to it faster or slower. Its captions keep up and the rest makes room."""
    one, links = p.piece(piece_id), group(p, piece_id, True)
    if one is None or abs(one.speed - speed) < 1e-6:
        return
    main, ids, ratio = leads(p, links), {x.id for x in links}, one.speed / speed
    a, old, sung = one.offset, one.stop, p.sung_track()
    scale = lambda t: a + (t - a) * ratio
    by, tracks = scale(old) - old, p.tracks()
    if any(x.track == sung for x in links):
        _split_cues(p, a, old)
        for c in p.cues:
            if a <= _middle(c) < old:
                for w in c.words:
                    w.start, w.end = scale(w.start), scale(w.end)
                c.start, c.end = scale(c.start), scale(c.end)
            elif main and _middle(c) >= old:
                c.shift(by)
    for name, lane in tracks.items() if main else ():
        rest = [x for x in lane if x.id not in ids]
        if by < 0 and any(x.offset < old - E and x.stop > a + E for x in rest):
            continue                # something plays on here
        later = {x.id for x in rest if x.offset >= old - E}
        words = {c.id for c in p.cues if _middle(c) >= old} if later and name == sung and not any(x.id in ids for x in lane) else set()
        shift(p, later, words, by)
    for x in links:
        x.offset, x.speed = scale(x.offset), speed
        x.fade_in, x.fade_out = min(x.fade_in, x.long), min(x.fade_out, x.long)
    _put(p, p.tracks())
    p.sort()


def mirror_track(p: Project, track: str, path: str, name: str) -> str:
    """Add a sound made from another one, piece for piece, so both stay in step. Returns its track."""
    lane, new = new_id(), []
    for x in p.tracks().get(track, []):
        y = copy(x)
        y.id, y.lane, y.path, y.name, y.gain, y.muted, y.backing = new_id(), lane, path, name, 0.0, False, True
        new.append(y)
    p.sounds += new
    return lane


def _open(p: Project, t: float, long: float, skip: set[str] = frozenset()):
    """Make room: everything that starts at or after ``t`` moves later, except the pieces in ``skip``."""
    later = {x.id for x in p.pieces() if x.offset >= t - E and x.id not in skip}
    lane = p.tracks().get(p.sung_track(), [])
    begins = any(x.id in later or x.id in skip and x.offset >= t - E for x in lane)     # the singing here moves too
    words = {c.id for c in p.cues if _middle(c) >= t} if begins else set()
    shift(p, later, words, long)


def duplicate(p: Project, piece_id: str) -> str:
    """Play a piece twice in a row, words included. Returns the copy's id."""
    one = p.piece(piece_id)
    if one is None:
        return ""
    links, link, made = group(p, piece_id), new_id(), ""
    long, track = one.long, p.sung_track()
    sung = next((x for x in links if x.track == track), None)
    if sung:
        _split_cues(p, sung.offset, sung.stop)
    words = [deepcopy(c) for c in p.cues if sung and sung.offset <= _middle(c) < sung.stop]
    copies = []
    for x in links:
        new = deepcopy(x)
        _keep_lane(new)
        new.id, new.link, new.offset = new_id(), link if len(links) > 1 or x.link else "", x.offset + long
        copies.append(new)
        if x is one:
            made = new.id
    _open(p, one.stop, long)
    for c in words:
        c.id = new_id()
        c.shift(long)
    p.cues += words
    p.shots += [x for x in copies if x.track == "video"]
    p.sounds += [x for x in copies if x.track != "video"]
    _put(p, p.tracks())
    p.linked = p.linked or len(links) > 1
    p.sort()
    return made


def insert(p: Project, new: list[Piece], t: float | None = None):
    """Add pieces that belong together, at the end of the picture or at ``t``, where the rest makes room."""
    end = max((s.stop for s in p.shots), default=0.0)
    long, link = max(x.long for x in new), new_id()
    if t is None or t >= end - E:
        t = end
    else:
        here = p.shot_at(t)
        if here and t - here.offset > E:
            if here.stop - t < SHORTEST:
                t = here.stop
            elif t - here.offset < SHORTEST:
                t = here.offset
            else:
                cut(p, t)
        _open(p, t, long)
    for x in new:
        x.offset, x.link = t, link
        (p.shots if x.track == "video" else p.sounds).append(x)
    _put(p, p.tracks())
    p.linked = True
    p.sort()


def lay_over(p: Project, shot: Shot) -> bool:
    """Put a new picture where it belongs in time, in place of what was seen there.

    When nothing of the old picture is left, the new file becomes the
    project's own video, so the finished video takes its size and shape from
    it. Returns whether that happened.
    """
    left = []
    for x in p.shots:
        if x.stop <= shot.offset + E or x.offset >= shot.stop - E:
            left.append(x)
            continue
        after = _tail(copy(x), shot.stop) if x.stop > shot.stop + SHORTEST else None
        if x.offset < shot.offset - SHORTEST:
            _head(x, shot.offset)
            left.append(x)
        if after:
            left.append(after)
    p.shots = sorted([*left, shot], key=lambda x: x.offset)
    if left:
        return False
    for x in p.pieces():            # what came from the old video now has to say so
        if not x.path:
            x.path = p.video
    p.video, shot.path = shot.path, ""
    return True
