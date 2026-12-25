"""The phone as a camera, scrolling lyrics, the practice song and what publishing hands to the phone."""

import http.client
import json
import ssl
import subprocess
import time

import numpy as np
import pytest
import soundfile as sf
from PySide6.QtTest import QTest

from test_ui import fill, wait, window  # noqa: F401
from varikal.core.model import LANGUAGES, Cue, Project, Sound, Word
from varikal.media import audio, phone
from varikal.media.export import ExportOptions, export
from varikal.media.ffmpeg import ffmpeg_path
from varikal.media.pieces import settle
from varikal.media.probe import probe
from varikal.media.video import FrameReader

R = 48000


class Caller:
    """The phone's side, without a phone."""

    def __init__(self, link):
        self.link = link

    def __call__(self, method, page, body=None, secret=None, **headers):
        where = "127.0.0.1", self.link.port
        c = http.client.HTTPSConnection(*where, context=ssl._create_unverified_context(), timeout=10) if self.link.secure \
            else http.client.HTTPConnection(*where, timeout=10)
        c.request(method, f"/{self.link.secret if secret is None else secret}/{page}", body, headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, data, r.headers


@pytest.fixture
def camera(tmp_path):
    news = []
    link = phone.PhoneLink("camera", lambda k, v: news.append((k, v)), folder=tmp_path)
    yield link, Caller(link), news
    link.close()


def test_only_the_scanned_address_gets_in(camera):
    link, call, news = camera
    assert link.url().startswith("https://") and link.secret in link.url()
    for wrong in ("", "x", link.secret[:-1], link.secret + "x"):
        for method, page in (("GET", ""), ("GET", "next?after=0"), ("POST", "chunk?take=a&n=0")):
            assert call(method, page, b"x" if method == "POST" else None, secret=wrong)[0] == 404
    assert not news
    status, page, _ = call("GET", "")
    assert status == 200 and b"Turn on the camera" in page
    assert ("here", True) in news


def test_pages_only_come_from_their_folder(camera):
    _, call, _ = camera
    for page in ("../../__init__.py", "..%2f..%2f__init__.py", "camera.html", "video/x"):
        assert call("GET", page)[0] == 404


def test_orders_reach_the_phone_at_once_and_pieces_are_put_together(camera, tmp_path):
    link, call, news = camera
    assert abs(json.loads(call("GET", "time")[1])["now"] - time.perf_counter()) < 0.5
    link.order("film", take="t1", at=1.0)
    first = json.loads(call("GET", "next?after=0")[1])
    assert first["do"] == "film" and first["take"] == "t1"
    call("POST", "chunk?take=t1&n=0", b"ab")
    call("POST", "chunk?take=t1&n=0", b"ab")            # sent twice, as after a hiccup
    call("POST", "chunk?take=t1&n=1", b"cd")
    end = {"kind": "end", "take": "t1", "pieces": 2, "began": 5.5, "type": "video/mp4"}
    call("POST", "say", json.dumps(end).encode())
    call("POST", "say", json.dumps(end).encode())
    takes = [v for k, v in news if k == "take"]
    assert len(takes) == 1 and takes[0]["began"] == 5.5
    assert open(takes[0]["path"], "rb").read() == b"abcd"
    call("POST", "chunk?take=t2&n=0", b"ab")            # one with a piece missing is not used
    call("POST", "say", json.dumps({**end, "take": "t2"}).encode())
    assert news[-1][0] == "problem" and len(list(tmp_path.glob("Phone*"))) == 1
    assert call("POST", "say", b"nonsense")[0] == 400


def test_a_clip_is_taken_whole_or_not_at_all(tmp_path):
    news = []
    link = phone.PhoneLink("clip", lambda k, v: news.append((k, v)), folder=tmp_path)
    call = Caller(link)
    data = bytes(range(256)) * 20000
    assert not link.secure and b"Choose the video" in call("GET", "")[1]
    assert call("POST", "clip?name=IMG%201.MOV", data)[0] == 200
    path = next(v for k, v in news if k == "clip")
    assert path.endswith(".mov") and open(path, "rb").read() == data
    assert call("POST", "clip?name=x.exe", b"hello")[0] == 400
    c = http.client.HTTPConnection("127.0.0.1", link.port)
    c.putrequest("POST", f"/{link.secret}/clip?name=a.mp4")
    c.putheader("Content-Length", "1000")
    c.endheaders()
    c.send(b"only this")
    c.close()
    end = time.time() + 5
    while not any(k == "problem" for k, _ in news) and time.time() < end:
        time.sleep(0.02)
    assert any(k == "problem" for k, _ in news) and len(list(tmp_path.glob("Phone*"))) == 1
    link.close()


def test_a_finished_video_can_be_fetched_in_parts(tmp_path):
    path = tmp_path / "മഴ reel.mp4"
    path.write_bytes(bytes(range(100)))
    news = []
    link = phone.PhoneLink("give", lambda k, v: news.append(k), give=path, give_text="Title")
    call = Caller(link)
    about = json.loads(call("GET", "about")[1])
    assert about == {"name": path.name, "size": 100, "text": "Title"}
    status, data, h = call("GET", "video/x", Range="bytes=10-19")
    assert status == 206 and data == bytes(range(10, 20)) and h["Content-Range"] == "bytes 10-19/100"
    assert call("GET", "video/x", Range="bytes=-5")[1] == bytes(range(95, 100))
    assert call("GET", "video/x", Range="bytes=500-")[0] == 416
    status, data, h = call("GET", "video/x?save=1")
    assert status == 200 and len(data) == 100 and h["Content-Disposition"].startswith("attachment") and "given" in news
    link.close()


def singing(secs=9.0, seed=0):
    r, t = np.random.default_rng(seed), np.arange(int(secs * 16000)) / 16000
    level = np.repeat(r.random(int(secs * 5)) > 0.4, 3200).astype("f4")
    note = np.repeat(r.choice([180, 200, 225, 240, 270], int(secs * 2.5) + 1), 6400)
    phase = 2 * np.pi * np.cumsum(note[:len(t)]) / 16000
    return (sum(np.sin(k * phase) / k for k in range(1, 9)) * level[:len(t)] * 0.1).astype("f4")


def test_phone_sound_decides_unless_the_clocks_disagree():
    whole, r = singing(), np.random.default_rng(1)
    take = whole[16000:]                                                # on the timeline from 0.5 s
    room = lambda x: np.convolve(x, r.normal(size=1600) * np.exp(-np.arange(1600) / 300) * 0.2 + np.eye(1, 1600)[0])[:len(x)]
    other = room(whole[8000:]).astype("f4") * 0.3 + r.normal(size=len(whole) - 8000).astype("f4") * 0.01
    at, sure = phone.place(take, 0.5, other, 0.12)                      # began half a second before the take
    assert sure and at == pytest.approx(0.0, abs=0.01)
    assert phone.place(take, 0.5, other, None)[0] == pytest.approx(0.0, abs=0.01)
    assert phone.place(take, 0.5, other, 3.0) == (3.0, False)           # too far off to be believed
    assert phone.place(take, 0.5, np.zeros(16000, "f4"), 0.2) == (0.2, False)


def test_sideways_recordings_are_turned_upright(make_video, tmp_path):
    good = make_video("up.mp4", size="360x640", secs=1)
    r = FrameReader(probe(str(good)), 640)
    seen = r.frame_at(0.3).reformat(width=168, height=300, format="gray").to_ndarray()
    r.close()
    assert phone.upright(str(good), seen) == 0
    for flt, turn in (("transpose=2", 90), ("transpose=1", 270)):
        side = tmp_path / f"{turn}.mp4"
        subprocess.run([ffmpeg_path(), "-y", "-loglevel", "error", "-i", str(good), "-vf", flt, str(side)], check=True)
        assert phone.upright(str(side), seen) == turn


def test_browser_recordings_become_ordinary_files(make_video, tmp_path):
    good = make_video("w.mp4", size="320x240", secs=2)
    for codec, ending in (("libvpx-vp9", ".mp4"), ("libvpx", ".mkv")):
        raw = tmp_path / f"{codec}.webm"
        with open(raw, "wb") as f:          # through a pipe, so it has no length and no index, as from a phone
            subprocess.run([ffmpeg_path(), "-loglevel", "error", "-i", str(good), "-c:v", codec, "-deadline", "realtime", "-c:a", "libopus",
                            "-f", "webm", "-live", "1", "-"], stdout=f, check=True)
        out = phone.tidy(raw)
        info = probe(out)
        assert out.endswith(ending) and not raw.exists()
        assert info.duration == pytest.approx(2, abs=0.15) and info.has_audio and 25 < info.fps < 35


# --- on the timeline -------------------------------------------------------------
def test_phone_video_gives_a_song_its_picture(window, make_video, tmp_path):
    w = window
    song = tmp_path / "song.wav"
    sf.write(song, np.zeros(8 * R, "f4"), R)
    w.new_project(str(song))
    film = str(make_video("film.mp4", size="360x640", secs=6))
    assert not w.doc.media.has_video
    assert w.doc.add_camera(film, -1.0, 0.0, 4.0)
    p = w.doc.project
    assert p.video == film and w.doc.canvas == (360, 640) and w.doc.length == pytest.approx(4.0)
    assert (p.shots[0].begin, p.shots[0].offset, p.shots[0].path) == (1.0, 0.0, "")
    assert p.sounds[0].path == str(song) and not p.sounds[0].muted and p.sounds[1].muted
    wait(lambda: not w.preview.image.isNull())
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), "master"))
    assert probe(out).duration == pytest.approx(4.0, abs=0.1)
    path = p.path
    w.doc.save()
    w.open_project(path)
    assert w.doc.media.has_video and len(w.doc.project.sounds) == 2
    w.new_project(str(song))
    w.doc.add_camera(film, -1.0, 0.0, 4.0)
    w.doc.undo()
    assert not w.doc.media.has_video and w.doc.project.video == str(song) and not w.doc.project.shots
    w.doc.redo()
    assert w.doc.media.has_video and w.doc.project.video == film


def test_phone_video_covers_only_the_part_that_was_sung(window, make_video):
    film = str(make_video("verse.mp4", size="360x640", secs=3))
    assert not window.doc.add_camera(film, 2.0, 2.0, 4.0)
    shots = window.doc.project.shots
    assert [(round(s.offset, 2), round(s.stop, 2), bool(s.path)) for s in shots] == [(0, 2, False), (2, 4, True), (4, 6, False)]
    assert shots[2].begin == pytest.approx(4.0, abs=0.01) and window.doc.length == pytest.approx(6, abs=0.05)


def test_scrolling_is_the_same_in_preview_and_file(app, make_video, tmp_path):
    from varikal.render.captions import CaptionPainter, scroll_at
    cues = [Cue.from_words([Word(t, a, a + 0.5), Word("la", a + 0.5, a + 0.9)]) for t, a in (("one", 0.5), ("two", 1.5), ("three", 2.5), ("four", 13.0))]
    assert scroll_at(cues, 1.0) == (0.0, 1.0) and scroll_at(cues, 1.5)[0] == 1.0 and 0 < scroll_at(cues, 1.3)[0] < 1
    assert scroll_at(cues, 8.0)[1] == 0 and scroll_at(cues, 12.0) == (3.0, pytest.approx(1.0)) and scroll_at(cues, 20.0)[1] == 0
    steps = [scroll_at(cues, t)[0] for t in np.arange(0, 15, 0.02)]
    assert all(b >= a for a, b in zip(steps, steps[1:]))
    p = Project(video=str(make_video("s.mp4", secs=4)), cues=cues[:3])
    settle(p)
    p.style.lines, p.style.around = "scroll", 1.0
    painter = CaptionPainter()
    now = painter.scene(p, 2.0, 360, 640)
    assert [c.words[0].text for c, _, _ in now] == ["one", "two", "three"]
    assert now[0][2].down < 0 == now[1][2].down < now[2][2].down and now[1][2].opacity == 1 > now[0][2].opacity
    area = painter.whole_area(p, 360, 640)
    for t in np.arange(0, 4, 0.05):
        for c, s, st in painter.scene(p, t, 360, 640):
            assert area.adjusted(-1, -1, 1, 1).contains(painter.layout(c, s, 360, 640).rect.translated(s.x * 360, s.y * 640 + st.down)), t
    out = export(p, ExportOptions(str(tmp_path / "o.mp4"), "lossless"))

    def rows(path):
        r = FrameReader(probe(path), 4000)
        a = r.frame_at(2.0).to_ndarray(format="gray").astype(int)
        r.close()
        return a
    changed = np.flatnonzero((np.abs(rows(out) - rows(p.video)) > 40).any(1))
    bands = np.split(changed, np.flatnonzero(np.diff(changed) > 8) + 1)
    assert len(bands) == 3, [(b[0], b[-1]) for b in bands]


# --- help -------------------------------------------------------------------------
@pytest.mark.parametrize("part", range(4))
def test_every_example_step_does_what_it_says(window, part, monkeypatch):
    import sys
    from varikal.ui.guides import guides, is_example
    from varikal.ui.tour import Tour
    errors = []
    monkeypatch.setattr(sys, "excepthook", lambda t, e, tb: errors.append(repr(e)))
    mine = window.doc.project.path
    names = list(guides(window))
    for name in names[part::4]:
        lang = list(LANGUAGES)[len(name) % 3]
        g = guides(window)[name]
        assert window.open_example(lang, not g.empty) and is_example(window.doc.project)
        assert bool(window.doc.project.cues) is not g.empty
        wait(lambda: window.player.ready and bool(window._tracks))
        tour = Tour(window, g.steps, True)
        for i, step in enumerate(g.steps):
            assert tour.i == i and tour.act.isVisible() == (step.do is not None)
            if step.do:
                before = json.dumps(window.doc.project.to_dict()) + window.lyrics.text.toPlainText() + window.preview.phone
                tour.act.click()
                QTest.qWait(30)
                assert tour.result.isVisible() and tour.rect().contains(tour.card.geometry()), (name, step.title)
                assert json.dumps(window.doc.project.to_dict()) + window.lyrics.text.toPlainText() + window.preview.phone != before, (name, step.title)
            tour.go(1)
        assert not errors, (name, errors)
    monkeypatch.setattr("varikal.ui.main_window.ask", lambda *a, **k: True)
    window._tour_over(mine)
    QTest.qWait(50)
    assert window.doc.project.path == mine


def test_help_finds_guides_by_what_they_say(window):
    from varikal.ui.tour import HelpDialog
    d = HelpDialog(window)
    d.show()
    d.search.setText("wi-fi")
    assert d.names["Film with your phone"].isVisible() and not d.names["Cut and rearrange"].isVisible()
    d.search.setText("noise")
    assert d.chosen == "Clean up and change sound"
    d.search.setText("")
    assert all(b.isVisibleTo(d) for b in d.names.values())
    d._try()
    assert d.steps and d.example == "ml"
    only = HelpDialog(window, topic="Publish", only=True)
    assert "Send to phone" in only.lines.text()
    only.close()


def test_the_practice_songs_fit_their_words():
    from varikal.ui.guides import EXAMPLES, example_cues
    for lang in LANGUAGES:
        cues, info = example_cues(lang), probe(str(EXAMPLES / f"{lang}.mp4"))
        assert len(cues) == 4 and info.has_audio and cues[-1].end < info.duration
        assert all(w.native and w.text.isascii() for c in cues for w in c.words)
        # The voice is there while words are sung and gone between the lines.
        x, m = audio.load(str(EXAMPLES / f"{lang}.mp4")).mean(0), audio.load(str(EXAMPLES / "music.m4a")).mean(0)
        n = min(len(x), len(m))
        voice = x[:n] - m[:n]
        level = lambda a, b: np.sqrt((voice[int(a * R):int(b * R)] ** 2).mean())
        assert min(level(c.start, c.end) for c in cues) > 5 * max(level(a.end + 0.3, b.start - 0.05) for a, b in zip(cues, cues[1:]))


def test_publish_makes_a_reel_and_offers_the_phone(window, monkeypatch):
    from varikal.ui import youtube
    fill(window)
    d = youtube.YouTubeDialog(window.doc, window.player, window)
    d.kind._buttons["reel"].click()
    assert "Instagram" in d.upload.text() and "#reels" in d.text.toPlainText() and d.sharp.isHidden()
    d._start()
    wait(lambda: d.saved_to, 60)
    info = probe(d.saved_to)
    assert d.saved_to.endswith("reel.mp4") and min(info.width, info.height) <= 1080 and not d.phone_button.isHidden()
    seen = []
    monkeypatch.setattr(youtube.PhoneDialog, "exec", lambda s: seen.append((s.panel.phone.link.give, s.panel.phone.link.give_text)) or s.reject())
    d.phone_button.click()
    assert str(seen[0][0]) == d.saved_to and seen[0][1] == d.text.toPlainText()
    d.close()


def test_separated_parts_replace_the_song(window, tmp_path):
    for n in ("m", "v"):
        sf.write(tmp_path / f"{n}.wav", np.zeros(6 * R, "f4"), R)
    fill(window)
    window.doc.add_split("original", str(tmp_path / "m.wav"), str(tmp_path / "v.wav"))
    p = window.doc.project
    assert [(s.name, s.muted, s.backing) for s in p.sounds] == [("Original", True, False), ("Music", False, True), ("Singer", False, False)]
    assert p.sung().name == "Singer"
    window.doc.undo()
    assert len(p.sounds) == 1 or len(window.doc.project.sounds) == 1


# --- by cable ---------------------------------------------------------------------
def test_a_phone_on_the_cable_is_told_by_its_driver(tmp_path, monkeypatch):
    from varikal.media import cable
    for name, driver in (("lo", ""), ("eth0", "e1000"), ("usb0", "rndis_host")):
        (tmp_path / "net" / name / "device").mkdir(parents=True)
        if driver:
            (tmp_path / "drivers" / driver).mkdir(parents=True)
            (tmp_path / "net" / name / "device" / "driver").symlink_to(tmp_path / "drivers" / driver)
    asked = []
    import fcntl
    monkeypatch.setattr(fcntl, "ioctl", lambda s, n, name: asked.append(name[:4]) or b"\0" * 20 + bytes([192, 168, 42, 7]) + b"\0" * 8)
    assert cable._linux(tmp_path / "net") == ["192.168.42.7"] and asked == [b"usb0"]
    real = ("Remote NDIS based Internet Sharing Device", "UsbNcm Host Device", "Apple Mobile Device Ethernet #2", "SAMSUNG Mobile USB Remote NDIS Network Device")
    assert all(cable.NAMES.search(n) for n in real)
    assert not any(cable.NAMES.search(n) for n in ("Intel(R) Wi-Fi 6 AX200", "TAP-Windows Adapter V9", "Realtek PCIe GbE", "Hyper-V Virtual Ethernet"))


def test_the_code_appears_when_the_cable_does(window, monkeypatch):
    from PySide6.QtCore import QSettings
    from varikal.media import cable
    from varikal.ui.phone_link import PhonePanel
    plugged = []
    monkeypatch.setattr(cable, "addresses", lambda: list(plugged))
    panel = PhonePanel()
    panel.show()
    assert panel.open("camera") == "" and panel.tile.code is not None
    panel.by._buttons["usb"].click()
    assert panel.tile.code is None and "USB tethering" in panel.how.text() and panel.address.isHidden()
    plugged.append("127.0.0.2")
    panel._show_way()
    assert panel.tile.code is not None and "127.0.0.2" in panel.address.text()
    der = ssl.get_server_certificate(("127.0.0.1", panel.phone.link.port))         # the new address is in the certificate at once
    from cryptography import x509
    names = x509.load_pem_x509_certificate(der.encode()).extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "127.0.0.2" in map(str, names.get_values_for_type(x509.IPAddress))
    panel._heard("here", True)
    plugged.clear()
    panel._show_way()
    assert panel.tile.code is not None                      # a phone that is talking keeps its place
    panel._heard("here", False)
    assert panel.tile.code is None
    panel.shut()
    again = PhonePanel()
    assert again.by.value() == "usb"
    QSettings().setValue("phone_by", "wifi")
