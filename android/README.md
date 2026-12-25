# Varikal for Android

Lyrics on videos for Malayalam, Tamil and Hindi songs, in English letters. It edits on its own, and it can be the camera for
[Varikal on a Windows PC](../README.md). Android 10 or newer; made for phones, tablets and foldables, upright and sideways, light and dark.

## What it does

Everything the PC program does except learning your spelling: writes down or times lyrics, tap along, looks and motion, scrolling lyrics, cutting
and joining, colour and curves, shape, sound clean-up and effects, karaoke with recording and camera, separating the singer from the music,
publishing, and guides with a practice song.

Songs, videos and lyrics stay on the phone. The internet is used to fetch two files, once each, when they are first needed:
328 MB for listening to words and 166 MB for separating the singer. Long jobs run while the app is open.

## Build

Open this folder in Android Studio, or with JDK 17 and the Android SDK:

```bash
./gradlew assembleDebug
```

Tests that need nothing else:

```bash
./gradlew testDebugUnitTest
```

`SpeechTest` also runs when `SPEECH_MODEL`, `SPEECH_CLIPS` and `SPEECH_VOICE` are set, and `LinkTest`, against the PC program's own server, when
`PC_PYTHON` is. `EngineTest` needs a phone or emulator: `./gradlew connectedDebugAndroidTest`. `tools/golden*.py` make the numbers the PC program
gives, which the tests compare with.

## Where things are

```
core/     the project file (the same as the PC's), editing, romanising, curves
speech/   listening, timing lyrics, separating, and fetching the files for it
audio/    mixing and effects          render/   drawing captions
media/    decoding, drawing, playing, recording, filming, saving
link/     talking to the PC           ui/       the screens
```

To publish it, see [play/publish.md](play/publish.md).
