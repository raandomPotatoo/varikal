"""The computer's side of "Connect to PC", for LinkTest: the program's own server, given orders as the Sing window gives them.

    python tools/pc_link.py <empty folder>

Prints one JSON value a line: first the code the phone would scan, then whatever the phone says.
"""

import json
import struct
import sys
import time
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from varikal.media import phone  # noqa: E402

folder = Path(sys.argv[1])
said = []


def tell(kind, value):
    said.append(kind)
    sys.stdout.write(json.dumps([kind, len(value) if isinstance(value, bytes) else value]) + "\n")     # in one piece: several threads talk
    sys.stdout.flush()


def wait(kind):
    end = time.monotonic() + 20
    while kind not in said and time.monotonic() < end:
        time.sleep(0.02)


phone.addresses = lambda: ["127.0.0.1"]
link = phone.PhoneLink("camera", tell, folder=folder)
link.lyrics = [{"words": [["mazha", 1.0, 1.5], ["peyyunnu", 1.6, 2.4]], "end": 2.6}]
dots = phone.code(link.code("127.0.0.1"))
big = dots.repeat(6, 0).repeat(6, 1).astype("uint8")
rows = b"".join(b"\0" + r.tobytes() for r in (big if big.max() > 1 else 255 - big * 255))
part = lambda k, d: struct.pack(">I", len(d)) + k + d + struct.pack(">I", zlib.crc32(k + d))  # noqa: E731
(folder / "code.png").write_bytes(b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", big.shape[1], big.shape[0], 8, 0, 0, 0, 0)) + part(b"IDAT", zlib.compress(rows)) + part(b"IEND", b""))
print(json.dumps(["code", link.code("127.0.0.1")]), flush=True)
wait("ready")
link.order("film", take="one", at=0.0)
wait("filming")
print(json.dumps(["now", time.perf_counter()]), flush=True)
link.order("roll", pos=2.5, at=time.perf_counter() + 0.2)
time.sleep(0.5)
link.order("stop", keep=True)
wait("take")
wait("clip")
link.close()
