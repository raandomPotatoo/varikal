"""Writes what the PC program's sound effects do to a known signal. Run like golden.py."""
import json
from pathlib import Path

import numpy as np

from varikal.core.model import AudioFx, Sound
from varikal.media import effects, loudness, mix

RATE, N = 48000, 96000


def signal():
    """The same sound the Kotlin test makes: a voice-like tone, hiss, clicks and a rumble burst."""
    t = np.arange(N) / RATE
    seed, noise = 12345, np.empty(2 * N)
    for i in range(2 * N):
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        noise[i] = seed / 0x40000000 - 1
    on = ((t % .5) < .35) * np.minimum(1, (t % .5) * 50)
    voice = sum(np.sin(2 * np.pi * 220 * k * t) / k for k in range(1, 9)) * .15 * on
    x = np.stack([voice + .01 * noise[::2], .8 * voice + .01 * noise[1::2]])
    x[:, 30000:30003] += .6
    x[:, 60000:66000] += .3 * np.sin(2 * np.pi * 40 * t[:6000])
    return x.astype(np.float32)


x = signal()
CASES = dict(rumble=dict(rumble=.5), hum=dict(hum=50), gate=dict(gate=.8), tone=dict(highpass=90., bass=4., presence=3., treble=-5., warmth=2., air=3.),
             drive=dict(drive=.3), comp=dict(comp_on=True, comp_threshold=-24., comp_ratio=4., comp_makeup=5.), echo=dict(echo=.3, echo_time=.2),
             reverb=dict(reverb=.4, reverb_size=.8), double=dict(double=.5), gain=dict(gain=12.), denoise=dict(denoise=.6), deess=dict(deess=.8), pops=dict(pops=.6))
out = {}
for name, over in CASES.items():
    y = effects.render(x, AudioFx(**over))
    out[name] = dict(fx=over, y=[[round(float(v), 5) for v in c[::53]] for c in y])
out["loudness"] = loudness.measure(x)
a = x[:, :48000]
pieces = [Sound(id="o", end=1.0, offset=.2, fade_out=.3), Sound(id="b", path="b", begin=.5, end=1.5, offset=.1, gain=-6)]
out["mix"] = [[round(float(v), 5) for v in c[::53]] for c in mix.mix(pieces, {"v": a, "b": x}, 1.5, lambda s: s.path or "v")]
Path("android/app/src/test/resources/golden/sound.json").write_text(json.dumps(out, separators=(",", ":")))
