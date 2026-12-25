"""A phone as a camera, over the home network or a USB cable.

A tiny web server on this computer gives the phone a page, takes in what it
films and can hand it a finished video. Nothing goes through the internet.
The address holds a secret, so only a phone that saw the code can use it.

Everything here runs in the server's own threads; ``PhoneLink`` calls
``tell(kind, value)`` from them, and the window turns that into Qt signals.
"""

from __future__ import annotations

import base64
import datetime
import hashlib
import ipaddress
import json
import re
import secrets
import shutil
import socket
import ssl
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlsplit

import numpy as np

from ..core.paths import ASSETS, data_dir
from . import cable
from .ffmpeg import run
from .probe import VIDEO_TYPES, MediaError, probe

PAGES = ASSETS / "phone"
PORTS = {True: 8765, False: 8766}       # kept the same, so the phone needs to accept our certificate only once
CHUNK_LIMIT = 200 * 2**20
GONE_AFTER = 6.0                        # seconds without a word before the phone counts as disconnected


# --- where this computer can be reached --------------------------------------
def addresses() -> list[str]:
    """This computer's addresses on the home network, the likeliest first."""
    found = []
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.168.255.255", 9))       # sends nothing; it only picks the way out
            found.append(s.getsockname()[0])
        except OSError:
            pass
    try:
        found += socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        pass
    wired = cable.addresses()
    found = [a for a in found if a not in wired] or found
    good = [a for a in dict.fromkeys(found) if (ip := ipaddress.ip_address(a)).is_private and not ip.is_loopback and not ip.is_link_local]
    return sorted(good, key=lambda a: (a != found[0], not a.startswith("192.168."))) or ["127.0.0.1"]


def certificate(names: list[str]) -> tuple[Path, Path]:
    """A certificate for this computer, made here. Phones only allow their camera on encrypted pages."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    folder = data_dir("phone")
    cert_file, key_file = folder / "certificate.pem", folder / "key.pem"
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        old = x509.load_pem_x509_certificate(cert_file.read_bytes())
        known = {str(a) for a in old.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.IPAddress)}
        if key_file.exists() and set(names) <= known and old.not_valid_after_utc > now + datetime.timedelta(days=2):
            return cert_file, key_file
    except (OSError, ValueError, x509.ExtensionNotFound):
        pass
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Varikal on this network")])
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=390))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(n)) for n in names]), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), False)
            .sign(key, hashes.SHA256()))
    key_file.touch(mode=0o600)
    key_file.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_file.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert_file, key_file


def code(text: str) -> np.ndarray:
    """A QR code as an array of dark (True) and light squares, with its quiet border."""
    import segno
    return np.array([[bool(v) for v in row] for row in segno.make(text, error="m").matrix_iter(border=3)])


# --- the server ----------------------------------------------------------------
class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"      # there it would let two programs share the port

    def __init__(self, port: int, link: "PhoneLink", context: ssl.SSLContext | None):
        self.link, self.context = link, context
        super().__init__(("0.0.0.0", port), _Handler)

    def finish_request(self, request, client_address):
        # The handshake belongs here, in the connection's own thread, where a slow phone holds up nobody.
        request.settimeout(30)
        if self.context:
            request = self.context.wrap_socket(request, server_side=True)
        try:
            super().finish_request(request, client_address)
        finally:
            if self.context:
                request.close()

    def handle_error(self, request, client_address):
        """Phones drop connections all the time; that is no reason to complain."""


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: _Server

    def log_message(self, *_):
        pass

    def _reply(self, status: int = 200, body: bytes = b"", kind: str = "application/json", **headers):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, **values):
        self._reply(body=json.dumps(values, ensure_ascii=False).encode())

    def _where(self) -> tuple[str, dict[str, str]] | None:
        """The page asked for, or nothing when the secret is wrong."""
        url = urlsplit(self.path)
        parts = url.path.split("/", 2)
        if len(parts) < 3 or not secrets.compare_digest(parts[1].encode(), self.server.link.secret.encode()):
            self.close_connection = True
            self.rfile.read(min(65536, int(self.headers.get("Content-Length") or 0)))      # or the answer would not arrive
            self._reply(404, b"Scan the code in Varikal again.", "text/plain; charset=utf-8")
            return None
        return parts[2], {k: v[0] for k, v in parse_qs(url.query).items()}

    def do_GET(self):
        where = self._where()
        if where is None:
            return
        (page, q), link = where, self.server.link
        link.seen()
        if page == "":
            name = {"camera": "camera.html", "clip": "clip.html", "give": "give.html"}[link.mode]
            self._reply(body=(PAGES / name).read_bytes(), kind="text/html; charset=utf-8")
        elif page in ("page.css", "common.js"):
            self._reply(body=(PAGES / page).read_bytes(), kind="text/css" if page.endswith("css") else "text/javascript")
        elif page == "time":
            self._json(now=time.perf_counter())
        elif page == "next":
            self._json(**link.wait(int(q.get("after", 0))))
        elif page == "lyrics":
            self._json(lines=link.lyrics)
        elif page == "about":
            self._json(name=link.give.name if link.give else "", size=link.give.stat().st_size if link.give and link.give.exists() else 0,
                       text=link.give_text)
        elif page.startswith("video/") and link.give:
            self._file(link.give, "save" in q)
        else:
            self._reply(404)

    do_HEAD = do_GET

    def _file(self, path: Path, save: bool):
        """Send a file, or the part of it that was asked for. iPhones only play video from servers that do parts."""
        try:
            size, f = path.stat().st_size, open(path, "rb")
        except OSError:
            self._reply(404)
            return
        with f:
            lo, hi, m = 0, size - 1, re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
            if m and (m[1] or m[2]):
                lo, hi = (int(m[1]), min(size - 1, int(m[2] or size - 1))) if m[1] else (max(0, size - int(m[2])), size - 1)
                if lo > hi:
                    self._reply(416, Content_Range=f"bytes */{size}")
                    return
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", "video/quicktime" if path.suffix.lower() == ".mov" else "video/mp4")
            self.send_header("Content-Length", str(hi - lo + 1))
            self.send_header("Accept-Ranges", "bytes")
            if m:
                self.send_header("Content-Range", f"bytes {lo}-{hi}/{size}")
            self.send_header("Content-Disposition", f"{'attachment' if save else 'inline'}; filename*=UTF-8''{quote(path.name)}")
            self.end_headers()
            if self.command == "HEAD":
                return
            f.seek(lo)
            left = hi - lo + 1
            while left > 0 and (data := f.read(min(left, 1 << 18))):
                self.wfile.write(data)
                left -= len(data)
        if save and lo == 0 and hi == size - 1:
            self.server.link.tell("given", path.name)

    def do_POST(self):
        where = self._where()
        if where is None:
            return
        (page, q), link = where, self.server.link
        size = int(self.headers.get("Content-Length") or 0)
        link.seen()
        if page == "clip":
            self._clip(q.get("name", "video.mp4"), size)
            return
        if size > CHUNK_LIMIT:
            self.close_connection = True
            self._reply(413)
            return
        body = self.rfile.read(size)
        if len(body) < size:
            self.close_connection = True        # the phone will send this piece again
            return
        if page == "chunk":
            link.chunk(q.get("take", ""), int(q.get("n", 0)), body)
            self._json()
        elif page == "peek":
            link.tell("peek", body)
            self._json()
        elif page == "say":
            try:
                link.heard(json.loads(body))
            except (ValueError, KeyError, TypeError):
                self._reply(400)
                return
            self._json()
        else:
            self._reply(404)

    def _clip(self, name: str, size: int):
        """A whole video chosen on the phone, written straight to the disk."""
        link = self.server.link
        ending = Path(unquote(name)).suffix.lower()
        room = shutil.disk_usage(link.folder).free
        if ending not in VIDEO_TYPES or not size or size > room - 2**28:
            self.close_connection = True
            text = "That is not a video Varikal can open." if ending not in VIDEO_TYPES or not size else "There is not enough free space on the computer."
            self._reply(400, text.encode(), "text/plain; charset=utf-8")
            return
        path, part, done = link.new_file(ending), None, 0
        part = path.with_name(path.name + ".part")
        try:
            with open(part, "wb") as f:
                while done < size:
                    data = self.rfile.read(min(1 << 20, size - done))
                    if not data:
                        raise ConnectionError
                    f.write(data)
                    done += len(data)
                    link.seen()
                    link.tell("coming", done / size)
            part.replace(path)
        except OSError:
            part.unlink(missing_ok=True)
            self.close_connection = True
            link.tell("problem", "The video did not arrive completely. Send it again from the phone.")
            return
        self._json()
        link.tell("clip", str(path))


class PhoneLink:
    """The computer's side of the conversation with the phone.

    ``mode`` is what the phone gets to see: ``camera`` films under this
    program's control, ``clip`` sends a video from the phone's own camera app,
    and ``give`` offers the phone a finished video.
    """

    def __init__(self, mode: str, tell, folder: Path | None = None, give: Path | None = None, give_text: str = ""):
        self.mode, self.tell, self.folder, self.give, self.give_text = mode, tell, folder, give, give_text
        self.secret = secrets.token_urlsafe(9)
        self.lyrics: list[dict] = []
        self._order: dict = {"n": 0, "do": "wait"}      # what the phone was last asked to do
        self._new = threading.Condition()
        self._last_seen, self._there, self._open = 0.0, False, True
        self._takes: dict[str, dict] = {}
        self._lock = threading.Lock()
        self.places = addresses()
        self._names = [*self.places, *cable.addresses()]
        context = None
        if mode == "camera":
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(*certificate(self._names))
        self._context = context
        for port in (PORTS[bool(context)], 0):
            try:
                self._server = _Server(port, self, context)
                break
            except OSError:
                if not port:
                    raise
        self.port, self.secure = self._server.server_address[1], bool(context)
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True).start()

    def url(self, place: str = "") -> str:
        return f"{'https' if self.secure else 'http'}://{place or self.places[0]}:{self.port}/{self.secret}/"

    def code(self, place: str = "") -> str:
        """What the QR code says: the address and, for the Varikal app, how to know this computer's certificate.

        Browsers keep what comes after the # to themselves, so for them it is just the address.
        """
        if not self.secure:
            return self.url(place)
        cert = ssl.PEM_cert_to_DER_cert(certificate(self._names)[0].read_text("ascii"))
        return f"{self.url(place)}#{base64.urlsafe_b64encode(hashlib.sha256(cert).digest()[:16]).decode().rstrip('=')}"

    def cable(self) -> str:
        """This computer's address on the USB cable, or nothing while no phone shares its connection there."""
        found = cable.addresses()
        if found and self._context and found[0] not in self._names:
            self._names.append(found[0])
            self._context.load_cert_chain(*certificate(self._names))       # new connections use it from now on
        return found[0] if found else ""

    def close(self):
        with self._new:
            self._open = False
            self._new.notify_all()
        self._server.shutdown()
        self._server.server_close()
        for t in self._takes.values():
            if not t["over"]:
                t["file"].close()
                t["path"].unlink(missing_ok=True)

    # --- is it there? -----------------------------------------------------------
    def seen(self):
        self._last_seen = time.monotonic()
        if not self._there:
            self._there = True
            self.tell("here", True)

    def check(self) -> bool:
        """Call now and then. Notices when the phone has gone quiet."""
        if self._there and time.monotonic() - self._last_seen > GONE_AFTER:
            self._there = False
            self.tell("here", False)
        return self._there

    # --- orders to the phone ------------------------------------------------------
    def order(self, do: str, **more):
        with self._new:
            self._order = {"n": self._order["n"] + 1, "do": do, **more}
            self._new.notify_all()

    def wait(self, after: int) -> dict:
        """Hold the phone's question until there is something new, so it hears about it at once."""
        self.seen()
        with self._new:
            self._new.wait_for(lambda: self._order["n"] != after or not self._open, timeout=3)
            order = dict(self._order) if self._open else {"n": after, "do": "bye"}
        self.seen()
        return order

    # --- what comes back ------------------------------------------------------------
    def new_file(self, ending: str) -> Path:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H.%M.%S")
        path, n = self.folder / f"Phone {stamp}{ending}", 2
        while path.exists():
            path, n = self.folder / f"Phone {stamp} {n}{ending}", n + 1
        return path

    def chunk(self, take: str, n: int, data: bytes):
        """The next piece of a take. A piece that comes twice is taken once."""
        with self._lock:
            t = self._takes.get(take)
            if t is None:
                path = self.new_file(".part")
                t = self._takes[take] = {"path": path, "file": open(path, "wb"), "next": 0, "over": False}
            if n == t["next"] and not t["over"]:
                t["file"].write(data)
                t["next"] += 1

    def heard(self, msg: dict):
        """Something the phone says about itself or a take."""
        kind = str(msg["kind"])
        if kind == "end":
            with self._lock:
                t = self._takes.get(str(msg["take"]))
                if t is None or t["over"]:
                    return
                t["over"] = True
                t["file"].close()
            whole = t["next"] == int(msg["pieces"]) and t["next"] > 0
            if not whole:
                t["path"].unlink(missing_ok=True)
                self.tell("problem", "Part of the phone's video was lost on the way. Record again, closer to the router.")
                return
            path = self.new_file(".webm" if "webm" in str(msg.get("type", "")) else ".mp4")
            t["path"].replace(path)
            self.tell("take", {"path": str(path), "began": float(msg["began"])})
        elif kind in ("ready", "filming", "problem", "sending"):
            self.tell(kind, msg.get("value", ""))


# --- after it has arrived ---------------------------------------------------------
def tidy(path: str | Path) -> str:
    """Rewrap what a phone's browser recorded so it can be searched and has a length. The picture is not touched."""
    path = Path(path)
    vp8 = probe(path).path and _codec(path) == "vp8"
    out = path.with_name(path.stem + (".mkv" if vp8 else ".mp4"))
    tmp = out.with_name(out.stem + ".tidy" + out.suffix)
    r = run(["-y", "-loglevel", "error", "-fflags", "+genpts", "-i", str(path), "-map", "0:v:0", "-map", "0:a:0?", "-c", "copy",
             *(["-movflags", "+faststart", "-strict", "-2"] if not vp8 else []), str(tmp)])
    if r.returncode or not tmp.exists():
        tmp.unlink(missing_ok=True)
        raise MediaError("The phone's video could not be read. " + (r.stderr or "")[-200:].strip())
    path.unlink()
    tmp.replace(out)
    return str(out)


def _codec(path: Path) -> str:
    import av
    with av.open(str(path)) as c:
        return c.streams.video[0].codec_context.name if c.streams.video else ""


def upright(path: str, seen: np.ndarray | None) -> int:
    """How far to turn the video, in degrees clockwise, to match what the phone itself showed.

    Some iPhones record the sensor's own sideways picture. ``seen`` is a small
    grey picture from the phone's screen, which is always the right way up.
    """
    info = probe(path)
    if seen is None or (info.width > info.height) == (seen.shape[1] > seen.shape[0]):
        return 0
    from .video import FrameReader
    reader = FrameReader(info, 128, threads=False)
    f = reader.frame_at(0.3)
    grey = f.reformat(width=96, height=54, format="gray").to_ndarray().astype(np.float32) if f is not None else None
    reader.close()
    if grey is None:
        return 0
    grey = np.rot90(grey, info.rotation // 90)

    def alike(turn: int) -> float:
        a = np.rot90(grey, -turn // 90)
        ys = np.linspace(0, seen.shape[0] - 1, a.shape[0]).round().astype(int)
        xs = np.linspace(0, seen.shape[1] - 1, a.shape[1]).round().astype(int)
        b = seen[np.ix_(ys, xs)].astype(np.float32)
        a, b = a - a.mean(), b - b.mean()
        return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6))

    return max((90, 270), key=alike)


def place(heard: np.ndarray, at: float, phone: np.ndarray, guess: float | None) -> tuple[float, bool]:
    """Where the phone's video belongs on the timeline, and whether its sound settled that.

    ``heard`` is speech-rate sound that sits at ``at`` on the timeline. ``guess``
    is where the clocks say the video belongs; without one the sound decides alone.
    """
    from .mix import find_offset
    if min(len(heard), len(phone)) > 8000 and np.abs(phone).max() > 1e-3 and np.abs(heard).max() > 1e-3:
        by, sure = find_offset(heard, phone)
        if (guess is None and sure > 0.3) or (guess is not None and abs(at + by - guess) < 0.6 and sure > 0.3):
            return at + by, True
    return (at if guess is None else guess), False
