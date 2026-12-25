"""Finds a phone that shares its connection over a USB cable.

With USB tethering on, the phone shows up as a network adapter of this
computer, and the two can talk without any Wi-Fi. Adapters are told apart by
their driver, because the addresses differ from phone to phone.
"""

from __future__ import annotations

import ctypes
import re
import socket
import struct
import sys
from pathlib import Path

DRIVERS = {"rndis_host", "cdc_ncm", "cdc_ether", "ipheth"}                                  # Linux
NAMES = re.compile(r"remote ndis|rndis|usb ?ncm|apple mobile device ethernet", re.I)        # Windows


def supported() -> bool:
    return sys.platform == "win32" or sys.platform.startswith("linux")


def addresses() -> list[str]:
    """This computer's addresses on the cable; empty while no phone shares its connection."""
    try:
        if sys.platform == "win32":
            found = [a for name, a in _windows() if NAMES.search(name)]
        else:
            found = _linux()
    except (OSError, AttributeError, ValueError):
        return []
    return [a for a in dict.fromkeys(found) if not a.startswith(("169.254.", "127.", "0."))]     # not ready yet


def _linux(root: Path = Path("/sys/class/net")) -> list[str]:
    import fcntl
    out = []
    for one in sorted(root.iterdir()) if root.exists() else []:
        driver = one / "device" / "driver"
        if driver.exists() and driver.resolve().name in DRIVERS:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                try:
                    out.append(socket.inet_ntoa(fcntl.ioctl(s, 0x8915, struct.pack("256s", one.name.encode()[:15]))[20:24]))    # SIOCGIFADDR
                except OSError:
                    pass            # plugged in, but without an address so far
    return out


class _Unicast(ctypes.Structure):
    pass


_Unicast._fields_ = [("length", ctypes.c_uint32), ("flags", ctypes.c_uint32), ("next", ctypes.POINTER(_Unicast)),
                     ("address", ctypes.c_void_p), ("size", ctypes.c_int)]


class _Adapter(ctypes.Structure):
    """The first part of Windows' IP_ADAPTER_ADDRESSES; the rest is not needed."""


_Adapter._fields_ = [("length", ctypes.c_uint32), ("index", ctypes.c_uint32), ("next", ctypes.POINTER(_Adapter)), ("name", ctypes.c_char_p),
                     ("unicast", ctypes.POINTER(_Unicast)), ("anycast", ctypes.c_void_p), ("multicast", ctypes.c_void_p),
                     ("dns", ctypes.c_void_p), ("suffix", ctypes.c_wchar_p), ("description", ctypes.c_wchar_p),
                     ("friendly", ctypes.c_wchar_p), ("mac", ctypes.c_ubyte * 8), ("mac_length", ctypes.c_uint32),
                     ("adapter_flags", ctypes.c_uint32), ("mtu", ctypes.c_uint32), ("type", ctypes.c_uint32), ("status", ctypes.c_int)]


def _windows() -> list[tuple[str, str]]:
    """What each connected adapter calls itself, with its address."""
    ask = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
    size = ctypes.c_uint32(16384)
    for _ in range(4):
        room = ctypes.create_string_buffer(size.value)
        result = ask(socket.AF_INET, 0, None, room, ctypes.byref(size))
        if result != 111:           # it was large enough
            break
    if result:
        return []
    out, one = [], ctypes.cast(room, ctypes.POINTER(_Adapter))
    while one:
        a = one.contents
        u = a.unicast if a.status == 1 else None
        while u:
            if u.contents.address and u.contents.size >= 8:
                out.append((a.description or "", socket.inet_ntoa(ctypes.string_at(u.contents.address + 4, 4))))
            u = u.contents.next
        one = a.next
    return out
