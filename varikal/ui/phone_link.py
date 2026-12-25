"""The phone in the interface: its code to scan, its live picture, and what arrives from it."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PySide6.QtCore import QObject, QRectF, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QVBoxLayout, QWidget

from ..core.paths import projects_dir
from ..media import audio, cable, mix, phone
from . import soft, theme
from .chrome import SoftDialog
from .widgets import Segmented, button, label

# What to do for each use, after the phone and the computer can reach each other.
HOW = {
    "camera": "With the Varikal app on Android: <i>Connect to PC, Scan the code</i>. No warning appears.<br>"
              "Without it, scan the code with the phone's camera and open the link. The phone warns that the page is not private. "
              "It is this computer, so go on:<br>"
              "iPhone: <i>Show Details, visit this website</i><br>Android: <i>Advanced, Proceed</i>",
    "ready": "The camera is on. Press Record and sing: the phone starts and stops by itself.<br><br>"
             "The lyrics also scroll on the phone, close to its camera, so you can look at it while you sing.",
    "clip": "Scan the code. Start filming in the phone's camera app, press Record here and sing. Stop both, then choose the video on the "
            "phone's page. It is lined up by its sound.",
    "send": "Scan the code with the phone's camera, open the link and choose a video there.",
    "give": "Scan the code with the phone's camera and open the link. Save the video there and post it from the app.",
}
WIFI = "Use the same Wi-Fi on the phone and this computer."
CABLE = "The cable is connected."
PLUG = ("Connect the phone with a USB cable that carries data, then turn on:<br>"
        "Android: <i>Settings, Hotspot and tethering, USB tethering</i><br>"
        "iPhone: <i>Settings, Personal Hotspot, Allow Others to Join</i>. Windows also needs Apple's iTunes for this.")
FIREWALL = "If the page does not open, allow Varikal in the Windows message about networks, and check that both use the same Wi-Fi."
FIREWALL_CABLE = ("If the page does not open, allow Varikal on public networks too: Windows often counts the cable as one. "
                  "While the cable is shared, this computer may use the phone's mobile data.")


class Phone(QObject):
    """A ``PhoneLink`` whose news arrives as signals, in the window's own thread."""

    said = Signal(str, object)
    _raw = Signal(str, object)

    def __init__(self, mode: str, parent=None, **more):
        super().__init__(parent)
        self.here, self.ready = False, False
        self._raw.connect(self._hear, Qt.ConnectionType.QueuedConnection)
        self.link = phone.PhoneLink(mode, self._raw.emit, **more)
        self._watch = QTimer(self, interval=1000)
        self._watch.timeout.connect(self.link.check)
        self._watch.start()

    def _hear(self, kind: str, value):
        if self.link is None:
            return
        if kind == "here":
            self.here = value
            self.ready = self.ready and value
        elif kind == "ready":
            self.ready = True
        self.said.emit(kind, value)

    def close(self):
        self._watch.stop()
        if self.link is not None:
            link, self.link = self.link, None
            link.close()


class PhoneTile(QWidget):
    """The code to scan, or what the phone sees once its camera is on."""

    def __init__(self, size: int = 208):
        super().__init__()
        self.setFixedSize(size, size)
        self.code: QImage | None = None
        self.picture, self.text, self.filming = QImage(), "", False
        self.setAccessibleName("Code for the phone, then its picture")
        self.setToolTip("Scan this with the phone's camera. Once connected, you see here what the phone sees.")

    def show_code(self, url: str):
        dark = phone.code(url)
        grey = np.where(dark, 20, 255).astype(np.uint8)
        h, w = grey.shape
        self.code = QImage(grey.tobytes(), w, h, w, QImage.Format.Format_Grayscale8).copy()
        self.picture = QImage()
        self.update()

    def show_nothing(self):
        self.code, self.picture = None, QImage()
        self.update()

    def show_picture(self, data: bytes):
        img = QImage.fromData(data, "JPEG")
        if not img.isNull():
            self.picture = img
            self.update()

    def say(self, text: str = "", filming: bool = False):
        self.text, self.filming = text, filming
        self.update()

    def paintEvent(self, _):
        p, r = QPainter(self), QRectF(self.rect()).adjusted(4, 3, -4, -6)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        soft.raised(p, r, 16, 4)
        inner = r.adjusted(7, 7, -7, -7)
        p.setClipPath(soft.rounded(inner, 11))
        if not self.picture.isNull():
            p.fillRect(inner, QColor("#05060A"))
            size = self.picture.size().scaled(inner.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio)
            to = QRectF(0, 0, size.width(), size.height())
            to.moveCenter(inner.center())
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            p.drawImage(to, self.picture)
        elif self.code is None:
            theme_icon = theme.pixmap("mobile", theme.MUTED, 56, self.devicePixelRatioF())
            p.setOpacity(0.55)
            p.drawPixmap(QRectF(inner.center().x() - 28, inner.center().y() - 40, 56, 56).toRect(), theme_icon)
            p.setOpacity(1)
        else:
            p.fillRect(inner, QColor("white"))          # codes are read best in black on white, in the dark look too
            step = int(min(inner.width(), inner.height()) // self.code.width())
            side = step * self.code.width()
            to = QRectF(0, 0, side, side)
            to.moveCenter(inner.center().toPoint())
            p.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            p.drawImage(to, self.code)
        if self.text:
            band = QRectF(inner.left(), inner.bottom() - 30, inner.width(), 30)
            p.fillRect(band, QColor(5, 6, 10, 190))
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.filming:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#FF4B5C"))
                p.drawEllipse(QRectF(band.left() + 12, band.center().y() - 5, 10, 10))
            p.setPen(QColor("white"))
            p.drawText(band, Qt.AlignmentFlag.AlignCenter, self.text)


class PhonePanel(QWidget):
    """The tile, what to do, and the address, for one way of using the phone."""

    said = Signal(str, object)

    def __init__(self, tile: int = 208):
        super().__init__()
        self.phone: Phone | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.tile = PhoneTile(tile)
        row.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.by = Segmented({"wifi": "Wi-Fi", "usb": "USB cable"},
                            {"wifi": "The phone and this computer are on the same Wi-Fi",
                             "usb": "The phone is connected with a cable and shares its connection.\nSteadier than Wi-Fi, and it works where there is none"})
        self.by.set("usb" if cable.supported() and QSettings().value("phone_by", "wifi", str) == "usb" else "wifi")
        self.by.changed.connect(self._change_way)
        self.by.setVisible(cable.supported())
        self.way_changed = lambda: None             # a window may want to change its own text too
        self._wired, self._linked = "", False
        self._look = QTimer(self, interval=1500)    # notices the cable going in or out
        self._look.timeout.connect(self._show_way)
        col.addWidget(self.by)
        self.how = label("", "muted", True)
        self.how.setTextFormat(Qt.TextFormat.RichText)
        self.address = label("", "", True)
        self.address.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.address.setToolTip("Type this in the phone's browser if it cannot read the code")
        self.place = QComboBox()
        self.place.setAccessibleName("Network")
        self.place.setToolTip("This computer is on more than one network. If the page does not open, choose another and scan again.")
        self.place.activated.connect(lambda _: self._show_code())
        col.addWidget(self.how)
        col.addWidget(self.address)
        col.addWidget(self.place)
        col.addStretch(1)
        row.addLayout(col, 1)

    def open(self, mode: str, text: str = "", **more) -> str:
        """Start listening for a phone. Returns what went wrong, if anything."""
        self.shut()
        try:
            self.phone = Phone(mode, self, **more)
        except (OSError, ImportError) as e:
            self.tile.show_nothing()
            self.how.setText("")
            return f"The connection for the phone could not be opened. {e}"
        self.phone.said.connect(self._heard)
        self._way = text or mode
        self._linked = False
        self.place.clear()
        self.place.addItems(self.phone.link.places)
        self._show_way(True)
        self._look.start()
        return ""

    @property
    def hint(self) -> str:
        """What to try when the phone cannot open the page."""
        return FIREWALL_CABLE if self.by.value() == "usb" else FIREWALL

    def _change_way(self, way: str):
        QSettings().setValue("phone_by", way)
        self._show_way(True)
        self.way_changed()

    def _show_way(self, always: bool = False):
        """The code and steps for the way chosen, or how to plug in while the cable is not there."""
        if self.phone is None or self._linked:
            return              # a connected phone needs no code, and must not lose its picture
        usb = self.by.value() == "usb"
        wired = self.phone.link.cable() if usb else ""
        if not always and wired == self._wired:
            return
        self._wired = wired
        self.how.setToolTip(self.hint)
        self.how.setText(PLUG if usb and not wired else f"{CABLE if usb else WIFI} {HOW[self._way]}")
        self.address.setVisible(bool(wired) or not usb)
        self.place.setVisible(not usb and self.place.count() > 1)
        if usb and not wired:
            self.tile.show_nothing()
            self.tile.say("Waiting for the cable")
        else:
            self._show_code()

    def _show_code(self):
        place = self._wired or self.place.currentText()
        url = self.phone.link.url(place)
        self.tile.show_code(self.phone.link.code(place))
        self.tile.say()
        self.address.setText(url.replace("/", "/\u200b"))       # lets the long address wrap

    def _heard(self, kind: str, value):
        if kind == "peek":
            self.tile.show_picture(value)
            return
        if kind == "here":
            self._linked = value
            if value:
                self.tile.say("Connected")
            else:
                self._show_way(True)
        elif kind == "ready":
            self.tile.say("Camera ready")
            self.how.setText(HOW["ready"])
            self.address.hide()
            self.place.hide()
        elif kind == "filming":
            self.tile.say("Filming", True)
        elif kind == "sending":
            self.tile.say("Sending the video")
        elif kind == "coming":
            self.tile.say(f"Receiving, {value:.0%}")
        elif kind in ("take", "clip"):
            self.tile.say("Received")
        self.said.emit(kind, value)

    def shut(self):
        self._look.stop()
        if self.phone is not None:
            old, self.phone = self.phone, None
            old.close()
            old.deleteLater()


class Fitter(QThread):
    """Prepares a phone's video and finds where it belongs: by its sound, or else by the clocks."""

    done = Signal(dict)
    failed = Signal(str)

    def __init__(self, path: str, reference, at: float, guess: float | None, seen: np.ndarray | None, rewrap: bool, parent=None):
        """``reference`` is a sound file, or a project whose whole sound is the thing to match."""
        super().__init__(parent)
        self.path, self.reference, self.at, self.guess, self.seen, self.rewrap = path, reference, at, guess, seen, rewrap

    def run(self):
        try:
            path = phone.tidy(self.path) if self.rewrap else self.path
            turn = phone.upright(path, self.seen)
            offset, sure = self.at if self.guess is None else self.guess, False
            if phone.probe(path).has_audio and self.reference is not None:
                offset, sure = phone.place(self._heard(), self.at, audio.load(path, audio.SPEECH_RATE, 1), self.guess)
            self.done.emit({"path": path, "offset": offset, "sure": sure, "turn": turn})
        except Exception as e:
            self.failed.emit(str(e))

    def _heard(self) -> np.ndarray:
        if isinstance(self.reference, str):
            return audio.load(self.reference, audio.SPEECH_RATE, 1)
        project, info = self.reference
        whole = mix.project_sound(project, info)
        step = audio.RATE // audio.SPEECH_RATE
        mono = whole.mean(0) if whole is not None else np.zeros(0, np.float32)
        return mono[:len(mono) // step * step].reshape(-1, step).mean(1)


def grey_of(img: QImage) -> np.ndarray | None:
    """The phone's own picture as numbers, to compare its video with."""
    if img.isNull():
        return None
    g = img.convertToFormat(QImage.Format.Format_Grayscale8)
    return np.frombuffer(g.constBits(), np.uint8).reshape(g.height(), g.bytesPerLine())[:, :g.width()].copy()


class PhoneDialog(SoftDialog):
    """Bring a video in from the phone, or send a finished one to it."""

    arrived = Signal(str)

    def __init__(self, parent=None, give: str = "", text: str = "", folder: str = ""):
        super().__init__("Send to your phone" if give else "Get a video from your phone", parent)
        self.setMinimumWidth(560)
        self.panel = PhonePanel(230)
        self.status = label("", "muted", True)
        self.body.addWidget(self.panel)
        self.body.addWidget(self.status)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button("Close", self.reject, tip="Close the connection to the phone"))
        self.body.addLayout(row)
        self.panel.said.connect(self._heard)
        if give:
            problem = self.panel.open("give", give=Path(give), give_text=text)
        else:
            problem = self.panel.open("clip", "send", folder=Path(folder) if folder else projects_dir())
        self.panel.way_changed = lambda: self.status.setText(self.panel.hint)
        self.status.setText(problem or self.panel.hint)

    def _heard(self, kind: str, value):
        if kind == "given":
            self.panel.tile.say("Saved on the phone")
            self.status.setText("The phone has the video. You can close this now.")
        elif kind == "problem":
            self.status.setText(value)
        elif kind == "clip":
            self.arrived.emit(value)
            self.accept()

    def done(self, result: int):
        self.panel.shut()
        super().done(result)
