# Varikal

Karaoke-style captions for Malayalam, Tamil and Hindi songs, written in English letters
(Manglish, Tanglish, Hinglish), timed word by word and burned into your video.
It transliterates; it never translates. *Varikal* (വരികൾ) means "lyrics".

Everything runs on your computer. The internet is used only to download the speech tools and each speech model once.

## Install

**Windows 10 or 11:** run `Varikal-Setup-1.1.0.exe`. Python is included and no administrator password is needed.
The app is not signed, so Windows may say it protected your PC: choose *More info*, then *Run anyway*.
The first time you ask Varikal to listen or to time lyrics, it offers to download the speech tools
(about 4 GB with an NVIDIA card, 1 GB without). Allow about 15 GB of free space with the models.

**Windows, from the source:** install Python 3.10 to 3.13, double-click `install.bat`, then `run.bat`.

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

## Line up sound and picture

The picture and every sound are clips in the timeline. Drag one sideways, or type its exact start in **Sound > Sync**.
**Record** adds a microphone take, **Add sound** adds a studio version or music, and *Match to the original sound*
lines up two recordings of the same performance by itself. Captions follow the sound they were made from.

## Colour, curves and shape

Right-click the picture for brightness, contrast, warmth, RGB curves, vignette, ready-made looks and video shape.
The preview uses the same filters as the saved video.

## YouTube

**YouTube** checks length and shape for a normal video or a Short, sets the loudness to -14 LUFS, can enlarge the picture and
writes a title, description and tags to edit. It then opens YouTube's upload page. It does not upload by itself: that needs
a Google developer key and access to your channel.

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
| S, M, A | Split, join, add |
| R | Record |
| Ctrl + U | YouTube |
| F1 | Tutorial |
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
