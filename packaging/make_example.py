"""Makes the practice songs behind Help, "Try it on the example".

    apt install espeak-ng;  pip install pyworld
    python packaging/make_example.py

Words, tune, voice and picture are all made here, so they are free to ship.
"""

import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
OUT = ROOT / "varikal/assets/example"
R, BEAT, FPS = 48000, 0.72, 24
# Four lines a song, each of three words: (native, in English letters)
SONGS = {
    "ml": ["മഴ|mazha പെയ്യുന്നു|peyyunnu മനസ്സിൽ|manassil", "പാട്ട്|paattu പാടാം|paadaam നമുക്ക്|namukku",
           "താളം|thaalam പിടിക്കാം|pidikkaam ഒന്നായി|onnaayi", "ഈ|ee രാവിൽ|raavil ഒരുമിച്ച്|orumichu"],
    "ta": ["மழை|mazhai பெய்யுது|peyyudhu மனசுல|manasula", "பாட்டு|paattu பாடலாம்|paadalaam வாங்க|vaanga",
           "தாளம்|thaalam போடலாம்|podalaam சேர்ந்து|serndhu", "இந்த|indha இரவில்|iravil ஒன்றாக|ondraaga"],
    "hi": ["बारिश|baarish बरसे|barse मन में|man-mein", "गीत|geet गाएँ|gaayein मिलके|milke",
           "ताल|taal बजाएँ|bajaayein साथ में|saath-mein", "आज|aaj रात|raat हम सब|hum-sab"],
}
# For each word: start and length in beats, and the notes it moves through.
TUNE = [[(0, 1, (64, 67)), (1, 1.5, (69, 67, 69)), (2.5, 1.3, (67, 64))], [(0, 1, (62, 64)), (1, 1.5, (67, 64, 62)), (2.5, 1.3, (60, 62))],
        [(0, 1, (64, 67)), (1, 1.5, (69, 72, 71)), (2.5, 1.3, (69, 67))], [(0, 1, (64, 62)), (1, 1.5, (62, 64, 62)), (2.5, 1.3, (62, 60))]]
CHORDS = [(48, 55, 64), (43, 55, 62), (45, 57, 64), (48, 55, 64)]
LEAD, LINE = 2, 5            # beats before the singing, and from one line to the next
LONG = (LEAD + LINE * 4 + 1.5) * BEAT
hz = lambda n: 440 * 2 ** ((n - 69) / 12)


def sing(lang: str, text: str, notes, seconds: float) -> np.ndarray:
    import pyworld as pw
    with tempfile.NamedTemporaryFile(suffix=".wav") as f:
        subprocess.run(["espeak-ng", "-v", lang, "-s", "120", "-p", "45", "-w", f.name, text], check=True)
        x, rate = sf.read(f.name)
    on = np.flatnonzero(np.abs(x) > 0.01)
    x = x[max(0, on[0] - 200):on[-1] + 200]
    f0, t = pw.harvest(x, rate, f0_floor=60, f0_ceil=400)
    spec, air = pw.cheaptrick(x, f0, t, rate), pw.d4c(x, f0, t, rate)
    n = round(seconds / 0.005)
    # Beginnings and ends keep their speed; the middle is held.
    keep = min(len(f0) // 3, 14)
    where = np.interp(np.arange(n), [0, keep, n - keep, n], [0, keep, len(f0) - keep, len(f0) - 1]).round().astype(int).clip(0, len(f0) - 1)
    note = np.interp(np.arange(n), *zip(*[(p, m) for i, m in enumerate(notes) for p in ((i + 0.15) * n / len(notes), (i + 0.85) * n / len(notes))]))
    shake = 0.25 * np.sin(2 * np.pi * 5.4 * np.arange(n) * 0.005) * np.clip(np.arange(n) / n * 2 - 0.5, 0, 1)
    pitch = np.where(f0[where] > 0, hz(note - 5 + shake), 0.0)
    y = pw.synthesize(pitch, spec[where].copy(order="C"), air[where].copy(order="C"), rate)
    y = np.interp(np.arange(round(len(y) * R / rate)) * rate / R, np.arange(len(y)), y)
    edge = min(len(y) // 4, 900)
    y[:edge] *= np.linspace(0, 1, edge)
    y[-edge:] *= np.linspace(1, 0, edge)
    return y / (np.abs(y).max() + 1e-9)


def music() -> np.ndarray:
    n, rng = round(LONG * R), np.random.default_rng(5)
    out = np.zeros((2, n))

    def put(at: float, y: np.ndarray, left: float = 0.7, right: float = 0.7):
        i = round(at * BEAT * R)
        y = y[:max(0, n - i)]
        out[0, i:i + len(y)] += y * left
        out[1, i:i + len(y)] += y * right

    def pluck(note: float, secs: float, bright: float) -> np.ndarray:
        t = np.arange(round(secs * R)) / R
        return sum(np.sin(2 * np.pi * hz(note) * k * t + k) * np.exp(-t * (1.6 + k * bright)) / k ** 1.3 for k in range(1, 9)) * np.minimum(1, t * 400)

    beats = LEAD + LINE * 4
    for b in range(beats + 1):
        c = CHORDS[max(0, b - LEAD) // LINE % 4]
        put(b, 0.17 * pluck(c[0], 1.6, 0.9), 0.75, 0.65)
        for k, note in enumerate((c[1], c[2], c[1] + 12, c[2])):
            if b < beats:
                put(b + k / 4, 0.055 * pluck(note + 12 * (k == 3), 1.0, 1.6), 0.4 + 0.2 * (k % 2), 0.8 - 0.2 * (k % 2))
        if 0 < b < beats:
            t = np.arange(round(0.25 * R)) / R
            put(b, 0.22 * np.sin(2 * np.pi * (70 * t + 14 * (1 - np.exp(-t * 30)) / 3)) * np.exp(-t * 16))
            put(b + 0.5, 0.035 * np.diff(rng.normal(size=len(t) + 1)) * np.exp(-t * 60), 0.5, 0.8)
    return out * np.minimum(1, np.linspace(LONG / 0.8, 0, n))


def picture(folder: Path) -> str:
    """Rain over hills at dusk, upright."""
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
    app = QGuiApplication.instance() or QGuiApplication(["x", "-platform", "offscreen"])        # noqa: F841
    from varikal.media.ffmpeg import ffmpeg_path
    w, h, path, rng = 720, 1280, str(folder / "picture.mp4"), np.random.default_rng(2)
    drops = rng.random((70, 3))
    ff = subprocess.Popen([ffmpeg_path(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra", "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-",
                           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
                           "-color_trc", "bt709", "-color_range", "tv", "-c:v", "libx264", "-preset", "veryslow", "-crf", "30", path], stdin=subprocess.PIPE)
    for f in range(round(LONG * FPS)):
        t, img = f / FPS, QImage(w, h, QImage.Format.Format_RGB32)
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        sky = QLinearGradient(0, 0, 0, h)
        for at, c in ((0, "#1C2250"), (0.45, "#5B4A8C"), (0.72, "#D9828B"), (1, "#F2B27C")):
            sky.setColorAt(at, QColor(c))
        p.fillRect(0, 0, w, h, sky)
        moon = QPointF(520 - t * 3, 270)
        glow = QRadialGradient(moon, 260)
        glow.setColorAt(0, QColor(255, 240, 210, 110))
        glow.setColorAt(1, QColor(255, 240, 210, 0))
        p.fillRect(0, 0, w, h, glow)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#FFF1D6"))
        p.drawEllipse(moon, 62, 62)
        for k, (base, colour) in enumerate(((900, "#6B4A80"), (1000, "#4A3668"), (1110, "#2B2349"))):
            hill = QPainterPath(QPointF(0, h))
            for x in range(0, w + 41, 40):
                hill.lineTo(x, base + 60 * math.sin(x / (170 - 30 * k) + k * 2 + t * 0.05 * (k + 1)) + 22 * math.sin(x / 61 + k))
            hill.lineTo(w, h)
            p.setBrush(QColor(colour))
            p.drawPath(hill)
        p.setBrush(Qt.BrushStyle.NoBrush)
        for x, y, s in drops:
            at = QPointF(x * (w + 80) - 40, (y * h + t * (430 + 260 * s)) % (h + 60) - 40)
            p.setPen(QPen(QColor(220, 230, 255, round(50 + 70 * s)), 1.5 + s))
            p.drawLine(at, at + QPointF(-4, 24 + 18 * s))
        p.end()
        ff.stdin.write(bytes(img.constBits()))
    ff.stdin.close()
    assert ff.wait() == 0
    return path


def main():
    from varikal.media.ffmpeg import run
    OUT.mkdir(parents=True, exist_ok=True)
    band, cues = music(), {}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        film = picture(tmp)
        sf.write(tmp / "music.wav", band.T, R)
        run(["-y", "-i", str(tmp / "music.wav"), "-c:a", "aac", "-b:a", "128k", str(OUT / "music.m4a")])
        for lang, lines in SONGS.items():
            voice, cues[lang] = np.zeros(band.shape[1]), []
            for i, line in enumerate(lines):
                words = []
                pairs = [w.split("|") for w in line.replace("मन में", "मन\u00a0में").replace("साथ में", "साथ\u00a0में").replace("हम सब", "हम\u00a0सब").split(" ")]
                for (native, latin), (beat, long, notes) in zip(pairs, TUNE[i], strict=True):
                    a, secs = (LEAD + LINE * i + beat) * BEAT, long * BEAT * 0.97
                    y = sing(lang, native.replace("\u00a0", " "), notes, secs)
                    voice[round(a * R):round(a * R) + len(y)] += 0.32 * y[:len(voice) - round(a * R)]
                    words.append([latin.replace("-", " "), native.replace("\u00a0", " "), round(a, 3), round(a + secs, 3)])
                cues[lang].append(words)
            wet = voice.copy()
            for d, g in ((0.031, 0.18), (0.047, 0.14), (0.071, 0.10), (0.113, 0.06)):       # a little room
                k = round(d * R)
                wet[k:] += g * voice[:-k]
            if len(sys.argv) > 1:       # the parts on their own, for checking how well they are separated
                sf.write(Path(sys.argv[1]) / f"voice_{lang}.wav", np.stack([wet, wet]).T, R)
            sf.write(tmp / "song.wav", (band + wet).T, R)
            r = run(["-y", "-i", film, "-i", str(tmp / "song.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "128k", "-shortest",
                     "-movflags", "+faststart", str(OUT / f"{lang}.mp4")])
            assert r.returncode == 0, r.stderr
    (OUT / "songs.json").write_text(json.dumps(cues, ensure_ascii=False, indent=1), "utf-8")


if __name__ == "__main__":
    main()
