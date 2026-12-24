"""Windows only: keep system behaviour on a window that draws its own frame.

A plain frameless window loses its shadow, rounded corners, snapping and the
minimise animation. Keeping the normal window styles and telling Windows that
the frame has no size gives all of those back.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

GWL_STYLE = -16
# caption, resizable edge, system menu, minimise, maximise
STYLES = 0x00C00000 | 0x00040000 | 0x00080000 | 0x00020000 | 0x00010000
WM_NCCALCSIZE, WM_NCACTIVATE = 0x0083, 0x0086
SWP = 0x0002 | 0x0001 | 0x0004 | 0x0020 | 0x0010       # no move, no size, no z-order, frame changed, no activate
DWMWA_CORNER, ROUND = 33, 2


class _NcCalcSize(ctypes.Structure):
    _fields_ = [("rect", wintypes.RECT * 3), ("pos", ctypes.c_void_p)]


def _user32():
    u = ctypes.windll.user32
    u.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    u.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    u.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
    u.DefWindowProcW.restype = ctypes.c_ssize_t
    u.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    return u


def enable(hwnd: int) -> bool:
    """True when the window now has the system styles. Without them it still works, only plainer."""
    try:
        u = _user32()
        u.SetWindowLongPtrW(hwnd, GWL_STYLE, u.GetWindowLongPtrW(hwnd, GWL_STYLE) | STYLES)
        corner = ctypes.c_int(ROUND)            # Windows 11; older versions ignore it
        ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), DWMWA_CORNER, ctypes.byref(corner), 4)
        return True
    except (AttributeError, OSError):
        return False


def refresh(hwnd: int):
    _user32().SetWindowPos(hwnd, None, 0, 0, 0, 0, SWP)


def handle(message) -> int | None:
    """An answer for the messages that would draw or size the system frame, else None."""
    msg = wintypes.MSG.from_address(int(message))
    if msg.message == WM_NCCALCSIZE and msg.wParam:
        u = _user32()
        if u.IsZoomed(wintypes.HWND(msg.hWnd)):
            # A maximised window hangs over the screen by the width of its frame.
            r = _NcCalcSize.from_address(msg.lParam).rect[0]
            pad = u.GetSystemMetrics(92)
            dx, dy = u.GetSystemMetrics(32) + pad, u.GetSystemMetrics(33) + pad
            r.left, r.right, r.top, r.bottom = r.left + dx, r.right - dx, r.top + dy, r.bottom - dy
        return 0
    if msg.message == WM_NCACTIVATE:
        # -1 asks Windows not to draw its own title bar over ours.
        return _user32().DefWindowProcW(msg.hWnd, msg.message, msg.wParam, -1)
    return None
