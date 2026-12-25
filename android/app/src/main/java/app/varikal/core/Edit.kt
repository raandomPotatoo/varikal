package app.varikal.core

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Cutting, trimming and rearranging. Everything here works on the numbers in a [Project] and nothing else.
 * Linked pieces are treated as one, and captions go wherever the sound they were timed to goes.
 */
object Edit {
    const val E = 1e-3              // times closer than this are the same moment
    const val SHORTEST = 0.1
    private const val FOREVER = 1e9

    fun group(p: Project, id: String, linked: Boolean = p.linked): List<Piece> {
        val one = p.piece(id) ?: return emptyList()
        return if (one.link.isNotEmpty() && linked) p.pieces.filter { it.link == one.link } else listOf(one)
    }

    /** Whether these pieces carry the video, so that time closes up when they go. */
    fun leads(p: Project, pieces: List<Piece>) = pieces.any { it.track == if (p.shots.isNotEmpty()) "video" else "original" }

    internal fun coreTracks(p: Project): Set<String> {
        val links = p.shots.map { it.link }.filter { it.isNotEmpty() }.toSet()
        return setOf("video", "original", p.sungTrack) + p.sounds.filter { it.link in links }.map { it.track }
    }

    private fun put(p: Project, tracks: LinkedHashMap<String, MutableList<Piece>> = p.tracks()) {
        for ((name, all) in tracks.entries.toList().map { it.key to it.value }) {
            val lane = all.sortedBy { it.offset }
            val unknown = lane.filter { it.end == 0.0 }.map { it.id }.toSet()
            lane.zipWithNext { x, y -> if (x.stop > y.offset + E) head(x, y.offset) }
            tracks[name] = lane.filter { it.long >= 0.02 || it.id in unknown }.toMutableList()
        }
        p.shots = (tracks.remove("video") ?: mutableListOf()).map { it as Shot }.sortedBy { it.offset }.toMutableList()
        p.sounds = tracks.values.flatMap { lane -> lane.map { it as Sound }.sortedBy { it.offset } }.toMutableList()
    }

    private fun keepLane(x: Piece) { if (x is Sound) x.lane = x.track }

    private fun tail(x: Piece, t: Double): Piece = x.dup().also {
        keepLane(it)
        it.id = newId(); it.begin = x.source(t); it.offset = t; it.fadeIn = 0.0
        it.fadeOut = min(x.fadeOut, it.long)
    }

    private fun head(x: Piece, t: Double) {
        keepLane(x)
        x.end = x.source(t); x.fadeOut = 0.0
        x.fadeIn = min(x.fadeIn, x.long)
    }

    private fun mid(c: Cue) = (c.start + c.end) / 2
    private fun mid(w: Word) = (w.start + w.end) / 2

    private fun cutCues(cues: List<Cue>, a: Double, b: Double, close: Boolean): MutableList<Cue> {
        val by = if (close) b - a else 0.0
        val out = mutableListOf<Cue>()
        for (c in cues) {
            if (c.end <= a + E) { out += c; continue }
            if (c.start >= b - E) { c.shift(-by); out += c; continue }
            c.words = c.words.filter { !(a <= mid(it) && mid(it) < b) }.toMutableList()
            if (c.words.isEmpty()) continue
            for (w in c.words) {
                if (mid(w) >= b) { w.start = max(w.start, b) - by; w.end = max(w.end, b) - by } else w.end = min(w.end, a)
            }
            c.words.last().br = false
            var start = if (c.start < a) c.start else b - by
            val end = if (c.end > b) c.end - by else a
            if (c.words.none { it.start < a - E }) start = max(start, b - by)       // only the words after the cut are left
            c.start = start; c.end = max(end, start + 0.05 * c.words.size)
            c.fitWords()
            out += c
        }
        return out
    }

    /** Break captions that run across any of [times], so each half can go with its own piece. */
    private fun splitCues(p: Project, vararg times: Double) {
        for (t in times) for (c in p.cues.toList()) {
            val (left, right) = c.words.partition { mid(it) < t }
            if (left.isEmpty() || right.isEmpty() || !(c.start < t && t < c.end)) continue
            val new = c.deep(newId())
            new.words = right.map { it.copy() }.toMutableList(); new.start = t
            c.words = left.toMutableList(); c.end = t
            left.last().br = false
            for (one in listOf(c, new)) { one.end = max(one.end, one.start + 0.05 * one.words.size); one.fitWords() }
            p.cues += new
        }
    }

    // --- captions that push the others along
    private fun room(cues: List<Cue>, limit: Double) = max(0.0, limit - (cues.maxOfOrNull { it.end } ?: 0.0))

    fun pushEnd(p: Project, id: String, side: String, to: Double, limit: Double) {
        val c = p.cue(id) ?: return
        val rest: List<Cue>
        val by: Double
        if (side == "end") {
            rest = p.cues.filter { it !== c && it.start >= c.end - E }
            val was = c.end
            c.trim(end = min(to, was + room(rest + c, limit)))
            by = c.end - was
        } else {
            rest = p.cues.filter { it !== c && it.end <= c.start + E }
            val was = c.start
            c.trim(start = max(to, was - max(0.0, (rest + c).minOf { it.start })))
            by = c.start - was
        }
        rest.forEach { it.shift(by) }
    }

    fun pushMove(p: Project, ids: Set<String>, by0: Double, limit: Double) {
        val first = p.cues.filter { it.id in ids }.minOf { it.start }
        val rest = p.cues.filter { it.id in ids || it.start >= first - E }
        val before = max(0.0, p.cues.filter { it !in rest }.maxOfOrNull { it.end } ?: 0.0)
        val by = min(max(by0, min(0.0, before - first)), room(rest, limit))
        rest.forEach { it.shift(by) }
    }

    fun pushWord(p: Project, id: String, i: Int, side: String, to: Double, limit: Double) {
        val c = p.cue(id) ?: return
        val words = c.words
        val rest = p.cues.filter { it.id != id && it.start >= c.end - E }
        var before: Word? = null
        var joined = false
        val was: Double; val low: Double; val later: List<Word>
        if (side == "end") {
            was = words[i].end; low = words[i].start + MIN_WORD; later = words.drop(i + 1)
        } else {
            before = words.getOrNull(i - 1)
            joined = before != null && words[i].start - before.end < 0.021
            was = words[i].start; later = words.drop(i)
            low = if (before == null) c.start else if (joined) before.start + MIN_WORD else before.end
        }
        val by = min(max(to, low), was + room(rest + c, limit)) - was
        if (side == "end") words[i].end += by else if (joined) before!!.end += by
        for (w in later) { w.start += by; w.end += by }
        c.end += by
        rest.forEach { it.shift(by) }
    }

    // --- cutting
    /** Cut at [t]: one piece and its links, or the video with its sound. Returns the new right-hand pieces. */
    fun cut(p: Project, t: Double, id: String = ""): List<Piece> {
        val inside = (if (id.isNotEmpty()) group(p, id, true) else p.pieces.filter { it.track in coreTracks(p) })
            .filter { it.offset + SHORTEST <= t + E && t - E <= it.stop - SHORTEST }
        if (inside.isEmpty()) return emptyList()
        val left = inside[0].link.ifEmpty { newId() }
        val right = newId()
        val tracks = p.tracks()
        val made = inside.map { x ->
            val new = tail(x, t)
            val track = x.track
            head(x, t)
            x.link = left; new.link = right
            tracks[track]!! += new
            new
        }
        put(p, tracks)
        if (inside.size > 1 || inside[0].track == "video") p.linked = true
        return made
    }

    /** Take the time [a]..[b] out of the tracks in [only], or all of them. With [close], what comes later moves up. */
    fun remove(p: Project, a: Double, b: Double, only: Set<String>? = null, close: Boolean = true, words: Boolean = true) {
        if (b - a < E) return
        val sung = p.sungTrack
        val tracks = p.tracks()
        val moved = mutableSetOf<String>()
        val tails = mutableMapOf<String, String>()
        for ((name, lane) in tracks.entries.map { it.key to it.value.toList() }) {
            val hit = only == null || name in only
            if (!hit && lane.any { it.offset < b - E && it.stop > a + E }) continue     // something plays on here
            val kept = mutableListOf<Piece>()
            for (x in lane) {
                if (hit && x.offset < b - E && x.stop > a + E) {
                    if (x.stop > b + E) {
                        val t = tail(x, b)
                        if (x.offset < a - E) t.link = tails.getOrPut(x.link) { newId() } else t.id = x.id
                        if (t.long >= 0.02) kept += t
                    }
                    if (x.offset < a - E) { head(x, a); if (x.long >= 0.02) kept += x }
                } else kept += x
            }
            if (close) for (x in kept) if (x.offset >= b - E) {
                x.offset = if (hit) max(a, x.offset - (b - a)) else x.offset - (b - a)
                moved += name
            }
            tracks[name] = kept
        }
        if (only == null || sung in only) { if (words) p.cues = cutCues(p.cues, a, b, close) }
        else if (close && sung in moved) p.cues.forEach { if (mid(it) >= b) it.shift(a - b) }
        if (tails.isNotEmpty() && (only == null || "video" in only)) p.linked = true
        put(p, tracks)
        p.sort()
    }

    fun delete(p: Project, id: String, close: Boolean = true) {
        val one = p.piece(id) ?: return
        val links = group(p, id)
        val ids = links.map { it.id }.toSet()
        val a = one.offset; val b = one.stop
        val main = leads(p, links)
        remove(p, a, b, links.map { it.track }.toSet(), close && main, main)
        p.sounds.removeAll { it.id in ids && it.long < 0.25 }       // sound that stuck out a little would only be a click
    }

    fun keepOnly(p: Project, a: Double, b: Double) {
        remove(p, b, FOREVER, close = false)
        remove(p, -FOREVER, a, close = false)
        p.pieces.forEach { it.offset -= a }
        p.cues.forEach { it.shift(-a) }
    }

    fun closeGaps(p: Project): Int {
        val gaps = p.shots.zipWithNext { x, y -> x.stop to y.offset }.filter { it.second - it.first > E }
        for ((a, b) in gaps.reversed())
            remove(p, a, b, p.tracks().filterValues { lane -> lane.none { it.offset < a - E && it.stop > b + E } }.keys.toSet())
        return gaps.size
    }

    // --- trimming
    fun trimTo(p: Project, id: String, t: Double, side: String): Boolean {
        val one = p.piece(id) ?: return false
        if (one.offset + SHORTEST > t + E || t - E > one.stop - SHORTEST) return false
        val links = group(p, id, true)
        if (leads(p, links)) {
            val (a, b) = if (side == "start") one.offset to t else t to one.stop
            remove(p, a, b, links.map { it.track }.toSet())
        } else moveEdge(p, links.map { it.id }.toSet(), side, t)
        return true
    }

    /** Drag one end of a piece to [to0], with everything after it moving along. */
    fun stretch(p: Project, id: String, side: String, to0: Double, longOf: (Piece) -> Double): Double {
        val one = p.piece(id) ?: return to0
        val links = group(p, id)
        if (!leads(p, links)) {
            val (ids, lo, hi) = edgeLimits(p, id, side, longOf)
            val to = min(hi, max(lo, to0))
            moveEdge(p, ids, side, to)
            return to
        }
        fun edge(x: Piece) = if (side == "start") x.offset else x.stop
        val near = links.filter { abs(edge(it) - edge(one)) < 0.05 }
        val names = near.map { it.track }.toSet()
        val skip = near.map { it.id }.toSet()
        val to: Double
        if (side == "start") {
            val a = one.offset
            to = max(min(to0, max(a, one.stop - SHORTEST)), a - near.minOf { it.begin / it.speed })
            if (to > a) remove(p, a, to, names)
            else if (to < a) {
                open(p, a, a - to, skip)
                near.forEach { val e = it.end; it.begin -= (a - to) * it.speed; it.end = e }
            }
        } else {
            val b = one.stop
            val room = near.minOf { (longOf(it) - it.end) / it.speed }
            to = min(max(to0, min(b, one.offset + SHORTEST)), b + max(0.0, room))
            if (to < b) remove(p, to, b, names)
            else if (to > b) { open(p, b, to - b, skip); near.forEach { it.end += (to - b) * it.speed } }
        }
        put(p)
        p.sort()
        return to
    }

    fun edgeLimits(p: Project, id: String, side: String, longOf: (Piece) -> Double): Triple<Set<String>, Double, Double> {
        val one = p.piece(id)!!
        fun edge(x: Piece) = if (side == "start") x.offset else x.stop
        val at = edge(one)
        val together = group(p, id).filter { it === one || abs(edge(it) - at) < 0.05 }
        var lo = -FOREVER; var hi = FOREVER
        for (x in together) {
            val others = p.tracks()[x.track]!!.filter { it !== x }
            if (side == "start") {
                lo = max(lo, max(x.offset - x.begin / x.speed, others.filter { it.stop <= x.offset + E }.maxOfOrNull { it.stop } ?: -FOREVER))
                hi = min(hi, x.stop - SHORTEST)
            } else {
                lo = max(lo, x.offset + SHORTEST)
                hi = min(hi, min(x.offset + (longOf(x) - x.begin) / x.speed, others.filter { it.offset >= x.stop - E }.minOfOrNull { it.offset } ?: FOREVER))
            }
        }
        return Triple(together.map { it.id }.toSet(), min(lo, at), max(hi, at))
    }

    fun moveEdge(p: Project, ids: Set<String>, side: String, t: Double) {
        for (x in p.pieces) if (x.id in ids) {
            if (side == "start") { x.begin = max(0.0, x.source(t)); x.offset = t } else x.end = x.source(t)
            x.fadeIn = min(x.fadeIn, x.long); x.fadeOut = min(x.fadeOut, x.long)
        }
    }

    // --- moving
    /** Captions sung in the given pieces. */
    fun carried(p: Project, ids: Set<String>): Set<String> {
        val lane = p.tracks()[p.sungTrack] ?: return emptySet()
        if (lane.size == 1) return if (lane[0].id in ids) p.cues.map { it.id }.toSet() else emptySet()
        return p.cues.filter { c -> lane.any { it.id in ids && it.offset <= mid(c) && mid(c) < it.stop } }.map { it.id }.toSet()
    }

    fun shift(p: Project, ids: Set<String>, cues: Set<String>, by: Double) {
        p.pieces.forEach { if (it.id in ids) it.offset += by }
        p.cues.forEach { if (it.id in cues) it.shift(by) }
    }

    fun seams(p: Project, id: String): List<Double> {
        val one = p.piece(id) ?: return emptyList()
        return p.tracks()[one.track]!!.filter { it !== one }.flatMap { listOf(it.offset, it.stop) }.toSortedSet().toList()
    }

    /** Lift a piece out and put it in at the seam [to]. The pieces it passes close up behind it. */
    fun reorder(p: Project, id: String, to: Double) {
        val links = group(p, id)
        if (links.isEmpty()) return
        val one = links.firstOrNull { it.track == "video" } ?: p.piece(id)!!
        val a = one.offset; val b = one.stop
        val ids = links.map { it.id }.toMutableSet()
        if (a - E <= to && to <= b + E) return
        val (mine, passed) = if (to > b) to - b to a - b else to - a to b - a
        val (lo, hi) = if (to > b) b to to else to to a
        val everything = p.linked && leads(p, links)
        val others = mutableSetOf<String>()
        for (lane in p.tracks().values) {
            if (lane.none { it.id in ids }) {
                if (!everything || lane.any { x -> listOf(a, b, to).any { x.offset < it - E && x.stop > it + E } }) continue
                ids += lane.filter { it.offset >= a - E && it.stop <= b + E }.map { it.id }
            }
            others += lane.filter { it.id !in ids && it.offset >= lo - E && it.stop <= hi + E }.map { it.id }
        }
        val sung = (p.tracks()[p.sungTrack] ?: emptyList()).map { it.id }.toSet()
        if (sung.any { it in ids || it in others }) splitCues(p, a, b, to)
        val w0 = carried(p, ids intersect sung); val w1 = carried(p, others intersect sung)
        shift(p, ids, w0, mine)
        shift(p, others, w1 - w0, passed)
        put(p)
        p.sort()
    }

    fun setSpeed(p: Project, id: String, speed: Double) {
        val one = p.piece(id) ?: return
        val links = group(p, id, true)
        if (abs(one.speed - speed) < 1e-6) return
        val main = leads(p, links)
        val ids = links.map { it.id }.toSet()
        val ratio = one.speed / speed
        val a = one.offset; val old = one.stop
        val sung = p.sungTrack
        fun scale(t: Double) = a + (t - a) * ratio
        val by = scale(old) - old
        val tracks = p.tracks()
        if (links.any { it.track == sung }) {
            splitCues(p, a, old)
            for (c in p.cues) {
                if (a <= mid(c) && mid(c) < old) {
                    for (w in c.words) { w.start = scale(w.start); w.end = scale(w.end) }
                    c.start = scale(c.start); c.end = scale(c.end)
                } else if (main && mid(c) >= old) c.shift(by)
            }
        }
        if (main) for ((name, lane) in tracks) {
            val rest = lane.filter { it.id !in ids }
            if (by < 0 && rest.any { it.offset < old - E && it.stop > a + E }) continue
            val later = rest.filter { it.offset >= old - E }.map { it.id }.toSet()
            val words = if (later.isNotEmpty() && name == sung && lane.none { it.id in ids }) p.cues.filter { mid(it) >= old }.map { it.id }.toSet() else emptySet()
            shift(p, later, words, by)
        }
        for (x in links) {
            x.offset = scale(x.offset); x.speed = speed
            x.fadeIn = min(x.fadeIn, x.long); x.fadeOut = min(x.fadeOut, x.long)
        }
        put(p)
        p.sort()
    }

    /** Add a sound made from another one, piece for piece, so both stay in step. Returns its track. */
    fun mirrorTrack(p: Project, track: String, path: String, name: String, backing: Boolean = true): String {
        val lane = newId()
        p.sounds += (p.tracks()[track] ?: emptyList()).filterIsInstance<Sound>()
            .map { it.copy(id = newId(), lane = lane, path = path, name = name, gain = 0.0, muted = false, backing = backing) }
        return lane
    }

    private fun open(p: Project, t: Double, long: Double, skip: Set<String> = emptySet()) {
        val later = p.pieces.filter { it.offset >= t - E && it.id !in skip }.map { it.id }.toSet()
        val lane = p.tracks()[p.sungTrack] ?: emptyList()
        val begins = lane.any { it.id in later || (it.id in skip && it.offset >= t - E) }
        shift(p, later, if (begins) p.cues.filter { mid(it) >= t }.map { it.id }.toSet() else emptySet(), long)
    }

    fun duplicate(p: Project, id: String): String {
        val one = p.piece(id) ?: return ""
        val links = group(p, id)
        val link = newId()
        var made = ""
        val long = one.long
        val sung = links.firstOrNull { it.track == p.sungTrack }
        if (sung != null) splitCues(p, sung.offset, sung.stop)
        val words = if (sung == null) emptyList() else p.cues.filter { sung.offset <= mid(it) && mid(it) < sung.stop }.map { it.deep() }
        val copies = links.map { x ->
            x.dup().also {
                keepLane(it)
                it.id = newId(); it.link = if (links.size > 1 || x.link.isNotEmpty()) link else ""; it.offset = x.offset + long
                if (x === one) made = it.id
            }
        }
        open(p, one.stop, long)
        words.forEach { it.id = newId(); it.shift(long) }
        p.cues += words
        p.shots += copies.filterIsInstance<Shot>()
        p.sounds += copies.filterIsInstance<Sound>()
        put(p)
        p.linked = p.linked || links.size > 1
        p.sort()
        return made
    }

    /** Add pieces that belong together, at the end of the picture or at [at], where the rest makes room. */
    fun insert(p: Project, new: List<Piece>, at: Double? = null) {
        val end = p.shots.maxOfOrNull { it.stop } ?: 0.0
        val long = new.maxOf { it.long }
        val link = newId()
        var t = at ?: end
        if (t >= end - E) t = end else {
            val here = p.shotAt(t)
            if (here != null && t - here.offset > E) {
                if (here.stop - t < SHORTEST) t = here.stop
                else if (t - here.offset < SHORTEST) t = here.offset
                else cut(p, t)
            }
            open(p, t, long)
        }
        for (x in new) { x.offset = t; x.link = link; if (x is Shot) p.shots += x else p.sounds += x as Sound }
        put(p)
        p.linked = true
        p.sort()
    }

    /** Put a new picture where it belongs in time, in place of what was seen there. True when nothing old is left. */
    fun layOver(p: Project, shot: Shot): Boolean {
        val left = mutableListOf<Shot>()
        for (x in p.shots) {
            if (x.stop <= shot.offset + E || x.offset >= shot.stop - E) { left += x; continue }
            val after = if (x.stop > shot.stop + SHORTEST) tail(x, shot.stop) as Shot else null
            if (x.offset < shot.offset - SHORTEST) { head(x, shot.offset); left += x }
            if (after != null) left += after
        }
        p.shots = (left + shot).sortedBy { it.offset }.toMutableList()
        if (left.isNotEmpty()) return false
        p.pieces.forEach { if (it.path.isEmpty()) it.path = p.video }
        p.video = shot.path
        shot.path = ""
        return true
    }
}
