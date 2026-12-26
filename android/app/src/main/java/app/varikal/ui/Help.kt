package app.varikal.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import app.varikal.core.*

class HelpStep(val title: String, val text: String, val tab: String = "", val label: String = "Do it for me", val after: String = "", val act: ((Studio) -> Unit)? = null)
class Guide(val group: String, val about: String, val empty: Boolean = false, val steps: List<HelpStep>)

private const val VERSE = 5.04          // where the second line of the practice song begins

private fun look(s: Studio, name: String) { s.look(name); s.playFrom(1.2) }
private fun second(s: Studio) = s.project.cuesAt(VERSE + .2).firstOrNull() ?: s.project.cues.first()

/** Every guide. A step can be carried out on the practice song, so that one sees what it does. */
val GUIDES: Map<String, Guide> = linkedMapOf(
    "First captions" to Guide("Captions", "Open a video, add its words, and save it with the words burned in.", true, listOf(
        HelpStep("Start with a video", "On the first screen, tap New project and choose a video or a song. It is copied into the project, so your own file is never changed. For now, this practice song will do."),
        HelpStep("Choose the language", "Malayalam, Tamil or Hindi. The words always appear in English letters, as sung. Nothing is translated.", "Words"),
        HelpStep("Have the lyrics? Paste them", "One line for each caption. Lyrics in their own script work too: tap English letters below the box.", "Words", "Paste the example", "The words of the practice song are in the box.") { s -> s.lyrics(s.practiceCues(s.project.language).joinToString("\n") { it.text.replace('\n', ' ') }) },
        HelpStep("Time them to the singing", "Time these lyrics listens to the song and finds the moment each word is sung. The first time, it fetches a listening file.", "Words", "Show me the result", "Each word lights up as it is sung. The captions are in the timeline too.") { s -> s.tab = ""; s.practiceWords(); s.playFrom(1.2) },
        HelpStep("No lyrics?", "Write down the lyrics listens and types what it hears. Expect some words to correct.", "Words"),
        HelpStep("Pick a look", "Tap a ready-made look, then change its font, colours and size below. Drag the words in the picture to move them, or pinch them to resize.", "Look", "Try a look", "The same words in another look. The curved arrow on top goes back.") { look(it, "Kuthu") },
        HelpStep("Save it", "Save, at the top, burns the captions into a new video for your gallery, Instagram or YouTube."))),
    "Correct words and timing" to Guide("Captions", "Fix a wrong word, or one that lights up too early or late.", steps = listOf(
        HelpStep("Correct a word", "Tap a caption in the timeline and then Edit, or tap the words in the picture twice.", "", after = "The first word of the second caption now has a capital letter.") { s -> val c = second(s); s.select(setOf(c.id)); s.player.seek(c.start + .1); s.text(c.id, c.text.replaceFirstChar { it.uppercase() }) },
        HelpStep("Move a caption", "Tap it first, then drag it sideways. It stops at the playhead and at its neighbours; turn off Snap to place it freely.", "", after = "The second caption now starts 0.4 seconds later.") { s -> val id = second(s).id; s.select(setOf(id)); s.edit("Move caption") { p -> p.cue(id)!!.shift(.4) }; s.player.seek(s.project.cue(id)!!.start); s.view.refresh() },
        HelpStep("Make it longer or shorter", "Drag one of its ends. The row below shows its single words: tap one, then drag it the same way.", "", after = "It now stays half a second longer.") { s -> val id = second(s).id; s.select(setOf(id)); s.edit("Resize caption") { p -> p.cue(id)!!.let { it.trim(end = it.end + .5) } } },
        HelpStep("Take the rest along", "With Push rest on, everything after a caption, word or clip moves when you move or resize it."),
        HelpStep("Exact numbers", "Under Words, Captions, choose a caption and type the start and end of each of its words.", "Words"),
        HelpStep("Tap along", "If the timing is far off, tap this tool, let the song play, and tap the large field at every word."))),
    "Scrolling lyrics" to Guide("Captions", "Several lines that move up with the song, as in a karaoke bar.", steps = listOf(
        HelpStep("Turn on scrolling", "Choose Scroll with the song. The line being sung is in the middle and the others wait around it.", "Motion", after = "Watch the lines move up in time with the singing.") { s -> s.style(mapOf("lines" to "scroll"), whole = true); s.playFrom(1.2) },
        HelpStep("How many lines", "Lines around sets how many show before and after. Their strength sets how clearly.", "Motion", after = "Two lines on each side now, and fainter.") { s -> s.style(mapOf("lines" to "scroll", "around" to 2, "dim" to 30.0), whole = true); s.playFrom(1.2) },
        HelpStep("How the words fill", "Choose what happens to each word as it is sung: a sweep of colour, a marker, or a little jump.", "Motion", after = "A box now follows the voice.") { s -> s.style(mapOf("karaoke" to "box")); s.playFrom(1.2) },
        HelpStep("One tap for all of it", "The look called Karaoke sets scrolling, colours and place together.", "Look", "Try it") { look(it, "Karaoke") })),
    "Sing karaoke" to Guide("Karaoke", "Music in your headphones, your voice through the microphone, the words scrolling in front of you.", steps = listOf(
        HelpStep("Open a song", "Any song or video. Time its lyrics first and they scroll while you sing."),
        HelpStep("Take the singer out", "Separate singer and music, under Clips, makes two sounds from one song. Then only the music can play.", "Clips", "Hear it without the singer", "The same song, now with only the music.") { s -> s.practiceParts(false); s.playFrom(1.2) },
        HelpStep("Put on headphones", "The music must not reach the microphone. A cable is best; Bluetooth plays a little late."),
        HelpStep("Open Sing", "The last button at the bottom. Choose the music, and sing your loudest part: the bar should reach the lines and never turn pink.", label = "Open Sing") { sing(it) },
        HelpStep("Tap the red button", "After a count of three the music starts. Sing the line in the middle; it fills with colour as the words come. Tap again to stop."),
        HelpStep("Film yourself too", "Turn on Film with the camera. The video joins the project in time with your voice."),
        HelpStep("Is your voice late?", "Move Voice timing to the right, for Bluetooth often to between 150 and 300 ms, and sing again."),
        HelpStep("Listen and polish", "Your take is its own sound in the timeline. Set its loudness under Clips, and its sound under Sound.", "Sound"))),
    "Separate singer and music" to Guide("Karaoke", "Two sounds from one song: the music and the singer.", steps = listOf(
        HelpStep("Start it", "It is at the end of the Clips page. It works on this phone and takes a while; keep Varikal open. The first time, it fetches a file for it.", "Clips", "Show me the result", "The original is silent, and a new row plays only the music.") { s -> s.practiceParts(false); s.playFrom(1.2) },
        HelpStep("Silence one of them", "Each sound has its own loudness and a silent button. Silence the singer to sing yourself.", "Clips", "Bring the singer back", "The whole song again.") { s -> s.practiceParts(true); s.playFrom(1.2) },
        HelpStep("What to expect", "A faint trace of the singer can stay, most of all with heavy echo or a choir. Your own voice covers it."))),
    "Camera for your PC" to Guide("Karaoke", "Film with this phone while you sing at the computer.", steps = listOf(
        HelpStep("Wi-Fi or cable", "Use the same Wi-Fi on both, or plug in a cable and turn on USB tethering on the phone. The video goes straight from one to the other, not through the internet."),
        HelpStep("Show the code", "On the computer, open Sing karaoke and choose Phone camera. A code appears."),
        HelpStep("Scan it", "On the first screen of this app, tap Connect to PC, then Scan the code."),
        HelpStep("Record", "Press Record on the computer. The phone starts and stops by itself, shows the lyrics, and sends its video when you stop."))),
    "Cut and rearrange" to Guide("Video", "Remove, move, join and fade parts of the video.", steps = listOf(
        HelpStep("Cut at the playhead", "Move to where you want the cut and tap Cut. The sound is cut with the picture.", after = "There are now two clips, with a cut at 5 seconds.") { s -> s.player.pause(); s.player.seek(VERSE); s.choose(""); s.cut() },
        HelpStep("Delete a part", "Tap a clip, then Delete. What follows moves up, with its captions.", after = "The second line is gone and the third follows the first.") { s -> if (s.project.shots.size < 2) s.edit("Cut") { Edit.cut(it, VERSE) }; s.edit("Cut") { Edit.cut(it, VERSE + 3.6) }; s.project.shotAt(VERSE + .5)?.let { x -> s.choose(x.id); s.delete() }; s.playFrom(VERSE - 1.5) },
        HelpStep("Cut out any part", "Tap From here where the part begins and To here where it ends. Then Cut out removes it, and Keep only removes the rest."),
        HelpStep("Trim", "Tap a clip and drag one of its ends. Drag back out to restore it: your file is never changed."),
        HelpStep("Move a part", "Tap a clip and drag it past its neighbour to swap them."),
        HelpStep("Fade and speed", "Tap a clip and open Clips for its speed and fades.", "Clips", after = "The video now comes up from black.") { s -> s.project.shots.firstOrNull()?.let { s.choose(it.id); s.fade(it.id, true, 1.5); s.playFrom(0.0) } },
        HelpStep("Undo anything", "The curved arrow on top takes back one step at a time.", label = "Undo once") { it.player.pause(); it.undo() })),
    "Line up sound and picture" to Guide("Video", "When the sound is early or late.", steps = listOf(
        HelpStep("Hear the problem", "Lips and voice do not match when the sound starts late.", "Clips", "Make it wrong", "The sound now comes half a second late.") { s -> s.moveTrack("original", .5); s.playFrom(VERSE - .5) },
        HelpStep("Type the seconds", "Set exactly when each one starts, or nudge it by a hundredth of a second.", "Clips", "Put it right", "Back in step.") { s -> s.moveTrack("original", 0.0); s.playFrom(VERSE - .5) },
        HelpStep("Or drag it", "Tap the picture or a sound in the timeline and drag it. Turn off Linked to move one alone."),
        HelpStep("Let it find the match", "Add a studio version of the song and tap Match to the original sound. It lines itself up.", "Clips"))),
    "Colour and shape" to Guide("Video", "Brightness, curves, vignette, and the right shape for each app.", steps = listOf(
        HelpStep("Use a look", "Start from a look, then adjust it with the sliders below.", "Colour", "Try a look", "The picture has new colours. Turn off Use these changes to compare.") { s -> s.gradeLook("Warm evening"); s.player.seek(6.0); s.view.refresh() },
        HelpStep("Bend the curve", "Touch the line to add a point and drag it. Up is brighter. Red, Green and Blue work the same way.", "Colour"),
        HelpStep("Choose the shape", "9:16 fills a phone, 1:1 is square, 16:9 is wide. Fill cuts the edges off; blurred sides keep the whole picture.", "Shape", "Make it square", "The preview shows the new shape.") { s -> s.frame(s.project.frame.copy(shape = "1:1")); s.player.seek(6.0); s.view.refresh() })),
    "Clean up and change sound" to Guide("Sound", "Less noise, a better voice, and effects.", steps = listOf(
        HelpStep("Choose what to change", "Everything together, or only one sound, such as your voice.", "Sound"),
        HelpStep("Clean it", "Clean up this sound lowers noise, pops, clicks and rumble in one tap. The sliders below set how much.", "Sound", "Clean the example") { s -> s.fxTrack = ""; s.fxLook("Clean recording"); s.playFrom(1.2) },
        HelpStep("Add some room", "The ready-made settings only move the sliders, so you can change everything afterwards.", "Sound", "Try Karaoke stage", "The song now sounds as if on a stage.") { s -> s.fxTrack = ""; s.fxLook("Karaoke stage"); s.playFrom(1.2) },
        HelpStep("Watch the sound", "The picture at the top shows the wave, the notes from low to high, or how loud the song is.", "Sound"),
        HelpStep("What does a slider do?", "Tap its name for an explanation. Tap twice on the bar to put it back. Hold a finger on any button to read what it is for."))),
    "Publish" to Guide("Share", "The right file for YouTube and Instagram.", steps = listOf(
        HelpStep("Tap Save", "Choose Reel, Short or YouTube. It checks shape and length and sets the loudness. Just save keeps everything as it is."),
        HelpStep("Edit the words", "A title and description are written for you to change, with a copy button for each."),
        HelpStep("Make the video", "Keep Varikal open while it works. Your original stays as it is."),
        HelpStep("Post it", "Open Instagram or Open YouTube hands the video to that app with the text copied. In the app you can add its own music tag."))),
)

@Composable
fun Help(s: Studio) {
    val open = GUIDES[s.help]; var lang by remember { mutableStateOf(s.prefs.getString("practice", "ml")!!) }
    fun back() { if (s.help.isNotEmpty()) s.help = "" else s.place = if (s.folder != null) Place.EDITOR else Place.HOME }
    BackHandler { back() }
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        Row(Modifier.padding(6.dp), verticalAlignment = Alignment.CenterVertically) { Round("back", "Back", flat = true) { back() }; Title(if (open != null) s.help else "Help", Modifier.padding(start = 6.dp), 20.sp) }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) { Column(Modifier.widthIn(max = 640.dp).padding(horizontal = 18.dp).padding(bottom = 28.dp), Arrangement.spacedBy(12.dp)) {
            if (open == null) { Note("Each guide can be tried on a short practice song, so you see and hear what every step does.")
                for ((group, all) in GUIDES.entries.groupBy { it.value.group }) { Head(group); for ((name, g) in all) Row(Modifier.raised(18.dp, 5.dp, look.cardTop, look.cardBottom).fillMaxWidth().clickable { s.help = name }.padding(16.dp), verticalAlignment = Alignment.CenterVertically) { Column(Modifier.weight(1f)) { Text(name, fontWeight = FontWeight.Bold); Note(g.about) }; Icon("go", 18.dp, look.muted) } } }
            else { Note(open.about); Card(Modifier.fillMaxWidth()) { Text("See it on the practice song", fontWeight = FontWeight.Bold); Segments(LANGUAGES, lang) { lang = it; s.prefs.edit().putString("practice", it).apply() }
                    Press("Show me step by step", Modifier.fillMaxWidth(), "play", main = true) { val name = s.help; if (s.folder != null) s.close(); s.practice(lang, !open.empty); if (s.folder != null) { s.guide = name to 0; s.tab = open.steps[0].tab } } }
                open.steps.forEachIndexed { i, x -> Row(Modifier.padding(vertical = 4.dp)) { Box(Modifier.raised(15.dp, 3.dp).size(30.dp), Alignment.Center) { Text("${i + 1}", color = look.accent, fontWeight = FontWeight.Bold, fontSize = 14.sp) }; Column(Modifier.padding(start = 14.dp, top = 4.dp)) { Text(x.title, fontWeight = FontWeight.Bold); Note(x.text) } } } }
        } }
    }
}

/** The card that leads through a guide inside the editor. */
@Composable
fun Step(s: Studio, modifier: Modifier, over: Boolean = false) {
    val (name, i) = s.guide ?: return; val g = GUIDES[name] ?: return; val x = g.steps[i]; var done by remember(name, i) { mutableStateOf(false) }; var small by remember(name, i) { mutableStateOf(false) }
    fun go(to: Int) { s.guide = name to to; s.tab = g.steps[to].tab }
    // Where the card lies over the picture, it folds itself away after showing something.
    Card(modifier.widthIn(max = 460.dp).fillMaxWidth(), 14.dp) {
        Row(verticalAlignment = Alignment.CenterVertically) { Column(Modifier.weight(1f).clickable(onClickLabel = if (small) "open" else "fold") { small = !small }) { Text("$name, ${i + 1} of ${g.steps.size}", fontSize = 12.sp, color = look.muted); Text(x.title, fontWeight = FontWeight.Bold) }
            Round("down", if (small) "Open the guide" else "Fold the guide", flat = true, size = 42.dp) { small = !small }; Round("close", "End the guide", flat = true, size = 42.dp) { s.guide = null } }
        if (!small) { Note(if (done && x.after.isNotEmpty()) x.after else x.text)
            Row(Modifier.fillMaxWidth(), Arrangement.spacedBy(8.dp), Alignment.CenterVertically) { if (i > 0) Round("back", "Step before") { go(i - 1) }; Spacer(Modifier.weight(1f)); x.act?.let { a -> Press(if (done) "Again" else x.label, main = !done) { a(s); done = true; small = over } }
                Press(if (i + 1 < g.steps.size) "Next" else "Done", main = x.act == null || done) { if (i + 1 < g.steps.size) go(i + 1) else s.guide = null } } } }
}
