# Varikal

Karaoke-style captions for Malayalam, Tamil and Hindi songs, written in English letters
(Manglish, Tanglish, Hinglish), timed word by word and burned into your video.
It transliterates; it never translates. *Varikal* (വരികൾ) means "lyrics".

Everything runs on your computer. The internet is used only to download the speech tools and each speech model once.

## Install

**Windows 10 or 11:** run `Varikal-Setup-1.5.0.exe`. Python is included and no administrator password is needed.
The app is not signed, so Windows may say it protected your PC: choose *More info*, then *Run anyway*.
The first time you ask Varikal to listen or to time lyrics, it offers to download the speech tools
(about 4 GB with an NVIDIA card, 1 GB without). Allow about 15 GB of free space with the models.

**Windows, from the source:** install Python 3.10 to 3.13, double-click `install.bat`, then `run.bat`.

**Android:** the phone app is in [`android/`](android/README.md). It edits on its own, and it can be the camera for the PC program.

**macOS or Linux:** with Python 3.10 to 3.13,

```bash
./install.sh
```

```bash
./run.sh
```

An NVIDIA graphics card is used automatically for the speech tools; tick a box when saving to use it for video too. On Apple silicon the GPU is used for
separating vocals, timing lyrics and training; recognising words runs on the processor.

## Make a captioned reel

1. **Drop a video** on the window. A project folder is created in `Varikal Projects` in your home folder.
2. **Get the lyrics in**, in the Lyrics tab:
   - *You have them:* paste them in either script and press **Time these lyrics**. This is the most accurate way.
     Tick *Only part of the song is sung* if you pasted more than is sung.
   - *You do not:* press **Write down the lyrics**, then correct what was misheard.
3. **Fix words** by double-clicking a caption. Words with an orange underline are the ones to check.
4. **Fix timing** by dragging captions or single words in the timeline, or use **Tap to sync** and press Space on each word.
5. **Style it.** Drag the caption in the preview to move it, its corner to resize it, its sides to change where lines
   wrap. Pick a look and a karaoke effect on the right.
6. **Save video.**

| Quality | Use it for |
| --- | --- |
| Lossless | Editing and archiving. Every pixel outside the captions is identical to the original. Large; phones and Instagram cannot open it. |
| Near-lossless | Uploading. Looks the same as the original and plays everywhere. |
| Instagram | Quick uploads, at most 1080 pixels wide. |

Burning text into a video means the picture has to be encoded again, so "no compression" is only literally true of
Lossless. Unedited sound is copied without re-encoding whenever the file type allows it. Instagram compresses every upload itself.

## Cut and rearrange

Your files are never changed; anything you cut or trim can be brought back.

- **Cut** at the playhead with the scissors or **C**. The video's own sound is cut with it. Added music plays on,
  unless the lyrics are sung on it.
- **Delete** a clip with the Delete key and the gap closes, captions included. Shift + Delete leaves the gap black.
- **Trim** by dragging either end of a clip, or press **Q** or **W** to trim its start or end to the playhead.
- **Reorder** by dragging a clip past its neighbour. **Ctrl + D** plays it twice.
- **Mark a part** with **I** and **O**, then cut it out (**X**) or keep only that part (**Shift + X**).
- **Join videos** with **Clip > Add another video or photo**, or drop them on the timeline. Other sizes are fitted to the first video.
- **Change a clip's speed** from its right-click menu or **Sound > Sync**, from 25% to 400%. The pitch stays and captions keep up.
- **Turn, mirror, zoom or move the picture** in **Picture > Shape**, for one clip or all of them.
- **Fade** a clip in or out from its right-click menu, or set the seconds in **Sound > Sync**.
- **Link picture and sound** (**L**) decides whether they move together or on their own.
- **Move the rest along** (**N**): when you resize or move a caption, word or clip, everything after it moves too.
  Dragging a caption's left end moves the captions before it. Hold **Alt** to switch it for one drag.

A video that is cut, joined or faded gets an even frame rate and its sound is encoded again. An uncut video is saved as before.

## Line up sound and picture

The picture and every sound are clips in the timeline. Drag one sideways, or type its exact start in **Sound > Sync**.
**Record** adds a microphone take, **Add sound** adds a studio version or music, and *Match to the original sound*
lines up two recordings of the same performance by itself. Captions follow the sound they were made from.

## Clean up and shape a voice

**Sound > Effects** works on everything together, or on one sound: choose it beside *Change*.

- **Clean up**: steady noise, pops and clicks, rumble, electric hum, sharp s sounds and silence between phrases. *Clean up this sound* is a good start.
- **Character**: a bigger or smaller voice on the same notes, warmth, air, grit and doubling.
- Pitch, speed, reverb, echo, tone, compression and level, as well as ready-made sounds.

Noise removal suits steady noise such as fans and hiss. It cannot remove another singer, a horn or a barking dog.

## Karaoke

1. Open a video or song and time its lyrics, then press **Karaoke** (**Ctrl + K**).
2. Choose the microphone and headphones. **Test** plays a short sound in the headphones.
3. **Add** a karaoke track from a file, or use **Remove singer** to make one from the song. That needs the speech tools.
4. Press **Record** and sing. The lyrics scroll and fill with colour, and only the music plays in the headphones.

Each take is added in step, cleaned and given some room. Use wired headphones if you can: wireless ones play late, which
*Voice timing* corrects. You do not hear your own voice through the headphones while recording.

**Sound > Separate singer and music** makes two tracks from a song, so either one can be silenced. A faint trace of the singer can stay.

### Film with your phone

Use the same Wi-Fi on both, or a **USB cable**. The video does not go through the internet. Nothing has to be
installed on the phone, but on Android the **Varikal app** is easier: choose *Connect to PC*, scan the code, and no warning appears.

- **Phone camera:** scan the code in the Karaoke window. The phone warns that the page is not private, because the computer made its own
  certificate; go on to the page and allow the camera. **Record** on the computer then starts the phone too. The lyrics scroll on both.
  Afterwards the phone's video is lined up with your voice and becomes the picture.
- **Phone's own app:** film with the normal camera app, then send the clip through the page. No warning, and the best picture your phone can make.
- **File > Get a video from your phone** does the same for any video.

**With a cable:** choose *USB cable* beside the code, plug the phone in, and share its connection: *USB tethering* on Android, *Personal Hotspot*
on an iPhone (Windows then also needs iTunes, for Apple's driver). The code appears once the cable is ready. While it is shared, the computer may
use the phone's mobile data.

The first time, Windows asks whether Varikal may use the network: allow *private networks*, and for the cable *public networks* too.

## Scrolling lyrics

**Captions > Motion > Scroll with the song** shows the lines before and after the one being sung and moves them up in time.
The look called *Karaoke* sets it up in one press.

## Colour, curves and shape

Right-click the picture for brightness, contrast, warmth, RGB curves, vignette, ready-made looks and video shape.
The preview uses the same filters as the saved video. **Ctrl + P** shows it on a phone, upright and then sideways.

## Publish

**Publish** makes the right file for a YouTube video, a YouTube Short or an Instagram Reel. It checks length and shape, sets the loudness
to -14 LUFS, and writes a title, description and tags to edit. Then either open the site's upload page, or press **Send to phone**, scan the
code and post it from the app. Varikal does not post by itself: that needs a developer key and access to your account.

## Help and examples

**F1** opens step-by-step guides. **Show me where** points at each control. **Try it on the example** opens a short practice song in
Malayalam, Tamil or Hindi and does each step for you, one at a time. Your own project is saved and comes back afterwards.

## Editing the timing in a text editor

Next to each project is a `.lyrics.txt` file. Save it in any editor and the app updates straight away.

```
[00:12.340 --> 00:15.900]
<00:12.340>njan <00:12.900>ninne <00:13.500>kandu
= ഞാൻ നിന്നെ കണ്ടു
```

SRT and LRC files can be imported and exported from the File menu.

## How it learns

- **Spelling, instantly.** Change *njan* to *njaan* and that word is always written your way. After about three
  consistent changes to the same sound, the habit is applied to new words too.
- **Repeated mistakes.** Replace a misheard word with the same correction twice and it is fixed automatically.
- **Training.** *Teach* fine-tunes a speech model on your own songs and corrections. Some clips are held back as a
  test, and the new model is used only if it beats both its starting point and the model you use now. Use a GPU; on a processor alone this takes hours.
  With 6 GB or less, keep to *Small*.
- GTX 16-series cards give blanks or nonsense in the usual 16-bit format, so Varikal uses 8 and 32-bit on them.

## How accurate is it?

Share of letters wrong with the default model for each language. This was clear read speech, which some of these
models may have been trained on. **Singing is harder, so expect more mistakes.**

| Language | Model | 12 clean sentences | 4 sentences with synthetic music |
| --- | --- | --- | --- |
| Malayalam | thennal/whisper-medium-ml | 8% | 3% |
| Tamil | vasista22/whisper-tamil-medium | 8% | 3% |
| Hindi | vasista22/whisper-hindi-medium | 2% | 8% |

The Hindi model tends to fill pauses with a radio sign-off ("praadeshik samachar..."). Varikal removes such phrases when
their timing is impossible and the aligner cannot hear them. The general *Small* model gets 83% wrong in Malayalam.

Training the Tiny model on 71 short Hindi clips took it from 48% to 26% on clips it had not seen.

## Shortcuts

| Keys | Action |
| --- | --- |
| Space | Play or pause |
| Left, Right | One frame; with Shift, one second |
| Up, Down | Previous or next caption |
| C | Cut the video at the playhead |
| Q, W | Trim the clip's start or end to the playhead |
| Delete, Shift + Delete | Delete; delete a clip and leave a gap |
| I, O, X | Mark start, mark end, cut out the marked part |
| N, L | Move the rest along; link picture and sound |
| S, M, A | Split, join, add captions |
| R | Record |
| Ctrl + K | Karaoke |
| Ctrl + P | See it on a phone |
| Ctrl + U | Publish |
| F1 | Help and examples |
| Ctrl + wheel | Zoom the timeline |
| Shift + Z | Show the whole song |
| Alt while dragging | No snapping in the preview |

## Code

```
varikal/
  core/     project model, timed-lyrics formats, splitting into captions
  text/     romaniser, spelling learner, phonetic comparison
  media/    probing, decoding, playback, recording, mixing, colour, loudness, export
  render/   the caption painter shared by preview and export
  ml/       vocal separation, recognition, alignment, training
  jobs/     background worker process and its launcher
  ui/       window, timeline, preview, panels, dialogs, tour
packaging/  builds the Windows installer, on Linux or in WSL
tools/      draws the app icon
tests/
```

If the app ever fails to start, the reason is in `varikal.log` (see `core/paths.py` for the folder).

Run the tests with `pip install -r requirements-dev.txt`, then `pytest -n 4`.

## Licences to know about

- The lyric aligner (Meta's MMS) is licensed **CC BY-NC 4.0**, for non-commercial use. If you earn money from the
  videos, check whether that covers you. Without it, use Tap to sync.
- The audio effects library, pedalboard, is GPL-3.0. That matters only if you pass the app or its installer on to others.
- The bundled fonts are under the SIL Open Font License. "Varikal UI" is Quicksand at three fixed weights with equal-width digits, renamed as its licence asks.
