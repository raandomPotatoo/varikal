"""What Help says, and the practice song its examples run on.

Each guide is a list of steps. A step points at a real control, and can carry
an action that does the real thing on the practice song, so the reader sees
what happens before trying it on their own video.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from ..core.model import LANGUAGES, AudioFx, Cue, Project, Word
from ..core.paths import ASSETS, projects_dir
from ..media import effects
from ..media.grade import PRESETS as LOOKS
from ..media.probe import probe

EXAMPLES = ASSETS / "example"
VERSE = 5.04            # where the second line of the practice song begins


@dataclass
class Step:
    title: str
    text: str
    target: Callable                    # finds the control to point at
    before: Callable | None = None      # opens the right page first
    do: Callable | None = None          # shows it on the practice song
    label: str = "Do it for me"
    result: str = ""                    # what to notice afterwards


@dataclass
class Guide:
    group: str
    about: str
    steps: list[Step]
    empty: bool = False                 # practise on the song without its captions


# --- the practice song ----------------------------------------------------------
def example_cues(lang: str) -> list[Cue]:
    lines = json.loads((EXAMPLES / "songs.json").read_text("utf-8"))[lang]
    return [Cue.from_words([Word(text, a, b, native) for text, native, a, b in line]) for line in lines]


def is_example(p: Project) -> bool:
    return bool(p.path) and (projects_dir() / "Varikal example") in Path(p.path).parents


def make_example(lang: str, captions: bool = True) -> tuple[Project, object]:
    """A fresh practice project, in place of the one from last time."""
    lang = lang if lang in LANGUAGES else "ml"
    folder = projects_dir() / "Varikal example" / LANGUAGES[lang]
    folder.mkdir(parents=True, exist_ok=True)
    for source, name in ((EXAMPLES / f"{lang}.mp4", "Example song.mp4"), (EXAMPLES / "music.m4a", "Example music.m4a")):
        if not (folder / name).exists() or (folder / name).stat().st_size != source.stat().st_size:
            shutil.copyfile(source, folder / name)
    p = Project(video=str(folder / "Example song.mp4"), language=lang, cues=example_cues(lang) if captions else [])
    p.path = str(folder / f"Example {LANGUAGES[lang]}.varikal")
    return p, probe(p.video)


# --- what the steps do ------------------------------------------------------------
def play(w, start: float = 1.2, seconds: float = 0.0):
    """Play a stretch of the song, once the sound is ready."""
    from PySide6.QtCore import QTimer
    w.player.loop = None
    w.player.seek(start)

    def go(tries: int = 40):
        if w.player.ready:
            w.player.play()
            if seconds:
                QTimer.singleShot(int(seconds * 1000), w, w.player.pause)
        elif tries:
            QTimer.singleShot(100, w, lambda: go(tries - 1))
    QTimer.singleShot(350, w, go)           # a change in the sound first has to reach the player


def guides(w) -> dict[str, Guide]:
    """All guides for the window ``w``, by name."""
    d = w.doc
    page = lambda name: (lambda: w.inspector.show_page(name))
    tool = lambda key: (lambda: w.tool_button(key))
    lang = lambda: d.project.language

    def paste():
        w.lyrics.setCurrentIndex(0)
        w.lyrics.text.setPlainText("\n".join(" ".join(x.text for x in c.words) for c in example_cues(lang())))

    def timed():
        with d.edit("Time lyrics", "cues") as p:
            p.cues = example_cues(lang())
        w.lyrics.setCurrentIndex(1)
        play(w)

    def look(name):
        def go():
            w.inspector._apply_preset(name)
            play(w, 1.2, 5)
        return go

    def first(t=VERSE + 0.2):
        return next(iter(d.project.cues_at(t)), None) or d.project.cues[0]

    def reword():
        c = first()
        d.select([c.id])
        w.player.seek(c.start + 0.1)
        words = [x.text for x in c.words]
        d.set_text(c.id, " ".join([words[0].capitalize(), *words[1:]]))

    def later():
        c = first()
        d.select([c.id])
        with d.edit("Move caption", "cues"):
            c.shift(0.4)
        w.player.seek(c.start)

    def longer():
        c = first()
        d.select([c.id])
        with d.edit("Resize caption", "cues"):
            c.trim(end=c.end + 0.5)
        w.player.seek(c.end - 0.05)

    def style(values, start=1.2, whole=False):
        def go():
            d.set_style(values, "Change style", whole=whole)
            play(w, start, 5)
        return go

    def cut():
        w.player.seek(VERSE)
        d.cut(VERSE)

    def drop():
        one = d.project.shot_at(VERSE + 0.5)
        if len(d.project.shots) < 2:
            d.cut(VERSE)
            one = d.project.shot_at(VERSE + 0.5)
        d.select_clip(one.id)
        if one.offset < VERSE - 0.1:
            return
        d.cut(VERSE + 3.6)
        d.delete_clip(d.project.shot_at(VERSE + 0.5).id)
        play(w, VERSE - 1.5, 4)

    def fade():
        d.set_piece(d.project.shots[0].id, "Fade in", fade_in=1.5)
        play(w, 0.0, 3)

    def slip():
        d.move_track("original", 0.5)
        play(w, VERSE - 0.5, 4)

    def unslip():
        d.move_track("original", 0.0)
        play(w, VERSE - 0.5, 4)

    def tint():
        d.set_grade(LOOKS[next(k for k in LOOKS if not _plain(LOOKS[k]))], "Look")
        w.player.seek(6.0)

    def shape():
        d.set_frame(shape="1:1")
        w.player.seek(6.0)

    def effect(name):
        def go():
            d.aim_fx("")
            d.set_fx(asdict(AudioFx(**effects.PRESETS[name])), f"Apply {name}")
            play(w, 1.2, 6)
        return go

    def split():
        """The parts of the practice song were made apart, so this needs no waiting."""
        if not any(s.backing for s in d.project.sounds):
            d.add_backing(str(Path(d.project.video).with_name("Example music.m4a")), "Music", "original")
        d.set_sound("original", "Mute sound", muted=True)
        play(w, 1.2, 6)

    def singer_back():
        for s in d.project.sounds:
            if s.backing and not s.muted:
                d.set_sound(s.track, "Mute sound", muted=True)
        d.set_sound("original", "Mute sound", muted=False)
        play(w, 1.2, 6)

    view = lambda: w.timeline.view
    return {
        # --- captions
        "First captions": Guide("Captions", "Open a video, add its words, and save it with the words burned in.", [
            Step("Start with a video", "Press New, or drop a video or song on the middle of the window. Your own file is never changed.", lambda: w.preview),
            Step("Choose the language", "Malayalam, Tamil or Hindi. The words always appear in English letters, as sung. Nothing is translated.",
                 lambda: w.lyrics.language, lambda: w.lyrics.setCurrentIndex(0)),
            Step("Have the lyrics? Paste them", "Paste the words here, one line for each caption. Lyrics in their own script work too: press Write in English letters.",
                 lambda: w.lyrics.text, lambda: w.lyrics.setCurrentIndex(0), paste, "Paste the example", "The words of the practice song are in the box."),
            Step("Time them to the singing", "Time these lyrics listens to the song and finds the moment each word is sung. The first time, it downloads the speech tools.",
                 lambda: w.lyrics.align_button, lambda: (w.lyrics.setCurrentIndex(0), w.lyrics.show_control(w.lyrics.align_button)), timed, "Show me the result",
                 "Each word lights up as it is sung. The captions are also in the timeline below."),
            Step("No lyrics?", "Write down the lyrics listens and types what it hears. Expect a few words to correct.", lambda: w.lyrics.transcribe_button,
                 lambda: (w.lyrics.setCurrentIndex(0), w.lyrics.show_control(w.lyrics.transcribe_button))),
            Step("Pick a look", "Click a ready-made look, then change its font, colours and size below. Drag the words in the picture to move them.",
                 lambda: w.inspector, page("Look"), look("Kuthu"), "Try a look", "The same words in another look. Ctrl+Z goes back."),
            Step("Save it", "Save video burns the captions in. Near-lossless is right for posting. Publish makes the right file for YouTube and Instagram.",
                 lambda: w.export_button)], True),
        "Correct words and timing": Guide("Captions", "Fix a wrong word, or one that lights up too early or late.", [
            Step("Correct a word", "Double-click a caption here or in the picture, type, and press Enter. Varikal remembers your spelling for next time.",
                 lambda: w.lyrics, lambda: w.lyrics.setCurrentIndex(1), reword, result="The first word of the second caption now has a capital letter."),
            Step("Move a caption", "Drag its block sideways. It snaps to the playhead and its neighbours; hold Alt to place it freely.",
                 view, None, later, result="The second caption now starts 0.4 seconds later."),
            Step("Make it longer or shorter", "Drag either end of the block. The row below has the single words, which drag the same way.",
                 view, None, longer, result="It now stays half a second longer."),
            Step("Take the rest along", "With this on, everything after a caption, word or clip moves when you resize it.", lambda: w.timeline.ripple_button),
            Step("Exact numbers", "Type the start and end of each word of the chosen caption, in seconds.", lambda: w.inspector, page("Timing")),
            Step("Tap along", "If the timing is far off, press this, play the song and tap the space bar at every word.", tool("tap"))]),
        "Scrolling lyrics": Guide("Captions", "Several lines that move up with the song, as in a karaoke bar.", [
            Step("Turn on scrolling", "Choose Scroll with the song. The line being sung is in the middle and the others wait around it.",
                 lambda: w.inspector._style["lines"], lambda: (w.inspector.show_page("Motion"), _reveal(w, "lines")),
                 style({"lines": "scroll"}, whole=True), result="Watch the lines move up in time with the singing."),
            Step("How many lines", "Lines around sets how many show before and after. Their strength sets how clearly.",
                 lambda: w.inspector._style["around"], lambda: (w.inspector.show_page("Motion"), _reveal(w, "around")),
                 style({"lines": "scroll", "around": 2, "dim": 30}, whole=True), result="Two lines on each side now, and fainter."),
            Step("How the words fill", "Choose what happens to each word as it is sung: a sweep of colour, a marker, or a little jump.",
                 lambda: w.inspector._style["karaoke"], lambda: (w.inspector.show_page("Motion"), _reveal(w, "karaoke")),
                 style({"karaoke": "box"}), result="A box now follows the voice."),
            Step("One press for all of it", "The look called Karaoke sets scrolling, colours and place together.", lambda: w.inspector, page("Look"), look("Karaoke"))]),
        "Teach it your spelling": Guide("Captions", "Varikal gets better at your songs and your way of writing.", [
            Step("Just correct words", "Every correction is remembered and used the next time that word comes up.", lambda: w.lyrics, lambda: w.lyrics.setCurrentIndex(1)),
            Step("Train on your songs", "Teach can also learn from songs you have finished, on this computer. It works best with several songs and a graphics card.",
                 tool("learn"))]),
        # --- karaoke
        "Sing karaoke": Guide("Karaoke", "Music in your headphones, your voice through the microphone, the words scrolling in front of you.", [
            Step("Open a song", "Any song or video. Time its lyrics first and they scroll while you sing.", lambda: w.preview),
            Step("Take the singer out", "Separate singer and music makes two tracks from one song. Then the singer can be silenced and only the music stays.",
                 lambda: w.timeline, None, split, "Hear it without the singer", "The same song, now with only the music."),
            Step("Open Karaoke", "Choose your microphone and headphones, press Test to hear a tone, and pick the music to sing to.", tool("karaoke")),
            Step("Check your level", "Sing your loudest part. The bars should reach the dashed lines and never turn pink.", tool("karaoke")),
            Step("Press Record", "After a count of three the music starts. Sing the line in the middle; it fills with colour as the words come. Press Stop when you are done.",
                 tool("karaoke")),
            Step("Is your voice late?", "Wireless headphones play a little late. Move Voice timing to the right, often to between 150 and 300 ms, and sing again.", tool("karaoke")),
            Step("Listen and polish", "Your take has its own lane in the timeline. Set its volume under Sound, Sync, and its sound under Sound, Effects.",
                 lambda: w.inspector, page("Sync"))]),
        "Film with your phone": Guide("Karaoke", "The phone films while you sing, and its video joins the project in time with your voice.", [
            Step("Wi-Fi or cable", "Use the same Wi-Fi on both, or choose USB cable and turn on USB tethering on the phone. The video goes straight from one to the "
                 "other, not through the internet.", tool("karaoke")),
            Step("Choose Phone camera", "In the Karaoke window, press Phone camera and scan the code with the phone.", tool("karaoke")),
            Step("Accept the warning", "The phone says the page is not private, because this computer made its own certificate. On an iPhone press Show Details, "
                 "then visit this website. On Android press Advanced, then Proceed.", tool("karaoke")),
            Step("Turn on the camera", "Press the button on the phone and allow the camera and microphone. You see its picture in the Karaoke window, "
                 "and the lyrics scroll on the phone too. Keep the phone upright for Reels and Shorts, and do not turn it while filming.", tool("karaoke")),
            Step("Record", "Press Record on the computer. The phone starts and stops by itself, sends its video, and it is lined up with your voice.", tool("karaoke")),
            Step("Or use the phone's own app", "Choose Phone's own app to film with the normal camera app and send the clip afterwards. There is no warning, "
                 "and the picture is the best your phone can make.", tool("karaoke")),
            Step("Picture early or late?", "Move the picture by hundredths of a second here.", lambda: w.inspector, page("Sync"))]),
        "Separate singer and music": Guide("Karaoke", "Two tracks from one song: the music and the singer.", [
            Step("Start it", "Open the Sound menu and choose Separate singer and music. It works on this computer and takes a while. The first time, it "
                 "downloads the speech tools.", lambda: w.title_bar.menus, None, split, "Show me the result", "The original is silent and a new lane plays only the music."),
            Step("Silence one of them", "Each part has its own volume and a mute button. Mute the singer to sing yourself, or the music to hear only the voice.",
                 lambda: w.inspector, page("Sync"), singer_back, "Bring the singer back", "The whole song again."),
            Step("What to expect", "A faint trace of the singer can stay, most of all with heavy echo or a choir. Your own voice covers it.", lambda: w.timeline)]),
        # --- video
        "Cut and rearrange": Guide("Video", "Remove, move, join and fade parts of the video.", [
            Step("Cut at the playhead", "Click where you want the cut and press the scissors, or C. The sound is cut with the picture.",
                 lambda: w.timeline, None, cut, result="There are now two clips, with a cut at 5 seconds."),
            Step("Delete a part", "Click a clip and press Delete. What follows moves up, with its captions.", view, None, drop,
                 result="The second line is gone and the third follows the first."),
            Step("Trim", "Drag either end of a clip. Drag back out to restore it: your file is never changed.", view),
            Step("Move a part", "Drag a clip past its neighbour to swap them.", view),
            Step("Fade in and out", "Click a clip, then set Fade in and Fade out here. Speed is here too.", lambda: w.inspector, page("Sync"), fade,
                 result="The video now comes up from black."),
            Step("Undo anything", "Ctrl+Z takes back one step at a time, as far back as you like.", tool("undo"), None, lambda: (w.player.pause(), d.undo()), "Undo once")]),
        "Line up sound and picture": Guide("Video", "When the sound is early or late.", [
            Step("Hear the problem", "Lips and voice do not match when the sound starts late.", view, None, slip, "Make it wrong", "The sound now comes half a second late."),
            Step("Drag a clip", "The picture and each sound are clips. Drag one sideways to move it in time. Turn off the chain button to move one alone.", view),
            Step("Or type the seconds", "Set exactly when each one starts, or nudge it by a hundredth of a second.", lambda: w.inspector, page("Sync"), unslip,
                 "Put it right", "Back in step."),
            Step("Let it find the match", "Add a studio version of the song and press Match to the original sound. It lines itself up.",
                 lambda: w.inspector.clips.file, page("Sync"))]),
        "Colour and shape": Guide("Video", "Brightness, curves, vignette, and the right shape for each app.", [
            Step("Use a look", "Start from a look, then adjust it with the sliders below.", lambda: w.inspector, page("Colour"), tint, "Try a look",
                 "The picture has new colours. Turn off Use these changes to compare."),
            Step("Bend the curve", "Click the line to add a point and drag it. Up is brighter. Red, Green and Blue work the same way.",
                 lambda: w.inspector.colour.curve, lambda: (w.inspector.show_page("Colour"), w.inspector.colour.ensureWidgetVisible(w.inspector.colour.curve, 0, 60))),
            Step("Choose the shape", "9:16 fills a phone, 1:1 is square, 16:9 is wide. Fill cuts the edges off; blurred sides keep the whole picture.",
                 lambda: w.inspector, page("Shape"), shape, "Make it square", "The preview shows the new shape."),
            Step("See it on a phone", "Press once for an upright phone, again to turn it, and once more to close it.", lambda: w.phone_button, None,
                 lambda: w.set_phone("upright"), "Show the phone")]),
        # --- sound
        "Clean up and change sound": Guide("Sound", "Less noise, a better voice, and effects.", [
            Step("Choose what to change", "Everything together, or only one sound, such as your voice.", lambda: w.inspector, page("Effects")),
            Step("Clean it", "Clean up this sound lowers noise, pops, clicks and rumble in one press. The sliders below set how much.",
                 lambda: w.inspector, page("Effects"), effect("Clean recording"), "Clean the example"),
            Step("Add some room", "The ready-made settings are a quick start. Each only moves the sliders, so you can change everything afterwards.",
                 lambda: w.inspector, page("Effects"), effect("Karaoke stage"), "Try Karaoke stage", "The song now sounds as if on a stage."),
            Step("Watch the sound", "Waveform, spectrum, and a histogram of how loud the song is.", lambda: w.inspector.scope_, page("Effects")),
            Step("Record something else", "Record adds a voice-over or an instrument at the playhead.", tool("record"))]),
        # --- publish
        "Publish": Guide("Share", "The right file for YouTube and Instagram, and the way to your phone.", [
            Step("Press Publish", "Choose YouTube video, YouTube Short or Instagram Reel. It checks shape and length and sets the loudness.", lambda: w.youtube_button),
            Step("Edit the words", "A title and description are written for you to change, with a Copy button for each.", lambda: w.youtube_button),
            Step("Make the video", "It is saved beside your project. Your original stays as it is.", lambda: w.youtube_button),
            Step("Post from the computer", "Open YouTube copies the title and opens the upload page. Drop the file there.", lambda: w.youtube_button),
            Step("Or from the phone", "Send to phone shows a code. Scan it, save the video on the phone, and post it from the app. "
                 "There you can also add Instagram's own music tag.", lambda: w.youtube_button)]),
    }


def _plain(look: dict) -> bool:
    from ..core.model import Grade
    return Grade.from_dict(look).is_neutral()


def _reveal(w, key: str):
    form = w.inspector.stack.currentWidget().currentWidget()
    form.ensureWidgetVisible(w.inspector._style[key], 0, 60)
