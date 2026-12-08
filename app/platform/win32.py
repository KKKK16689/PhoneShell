"""Windows 顶层窗口查找、移动与层级控制。"""

from __future__ import annotations

import ctypes
from ctypes import wintypes

SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040
SW_HIDE = 0
SW_SHOWNOACTIVATE = 4
GWLP_HWNDPARENT = -8
MONITOR_DEFAULTTONEAREST = 2

user32 = ctypes.WinDLL("user32", use_last_error=True)

WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.IsWindow.argtypes = [wintypes.HWND]
user32.IsWindow.restype = wintypes.BOOL
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.SetWindowPos.argtypes = [
    wintypes.HWND,
    wintypes.HWND,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_uint,
]
user32.SetWindowPos.restype = wintypes.BOOL
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

_set_long = getattr(user32, "SetWindowLongPtrW", None) or user32.SetWindowLongW
_set_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
_set_long.restype = ctypes.c_ssize_t


class _Rect(ctypes.Structure):
    _fields_ = [
        ("left", ctypes.c_long),
        ("top", ctypes.c_long),
        ("right", ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


class _MonitorInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", _Rect),
        ("rcWork", _Rect),
        ("dwFlags", wintypes.DWORD),
    ]


user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(_Rect)]
user32.GetWindowRect.restype = wintypes.BOOL
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.MonitorFromWindow.restype = wintypes.HMONITOR
user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(_MonitorInfo)]
user32.GetMonitorInfoW.restype = wintypes.BOOL


def available() -> bool:
    return True


def find_window(title_prefix: str, pid: int | None = None) -> int | None:
    found: list[int] = []

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        title = buffer.value
        if not title.startswith(title_prefix):
            return True
        if pid is not None:
            window_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
            if window_pid.value != pid:
                return True
        found.append(int(hwnd))
        return False

    user32.EnumWindows(WNDENUMPROC(callback), 0)
    return found[0] if found else None


def is_window(hwnd: int) -> bool:
    return bool(hwnd) and bool(user32.IsWindow(hwnd))


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    rect = _Rect()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def monitor_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """返回指定窗口所在显示器的真实物理像素矩形 (left, top, width, height)。"""
    if not hwnd:
        return None
    monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not monitor:
        return None
    info = _MonitorInfo()
    info.cbSize = ctypes.sizeof(_MonitorInfo)
    if not user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
        return None
    rect = info.rcMonitor
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def move_window(hwnd: int, x: int, y: int, width: int, height: int) -> None:
    user32.SetWindowPos(
        hwnd,
        0,
        int(x),
        int(y),
        max(1, int(width)),
        max(1, int(height)),
        SWP_NOZORDER | SWP_NOACTIVATE,
    )


def raise_above(hwnd: int, below_hwnd: int) -> None:
    if not hwnd or not below_hwnd:
        return
    # 把 below_hwnd 放到 hwnd 之后，等价于让 hwnd 压在 below_hwnd 上方。
    user32.SetWindowPos(
        below_hwnd,
        hwnd,
        0,
        0,
        0,
        0,
        SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE,
    )


def set_owner(hwnd: int, owner: int) -> None:
    if not hwnd or not owner:
        return
    _set_long(hwnd, GWLP_HWNDPARENT, owner)


def show_window(hwnd: int, visible: bool = True) -> None:
    user32.ShowWindow(hwnd, SW_SHOWNOACTIVATE if visible else SW_HIDE)
