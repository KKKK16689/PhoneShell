"""X11 下的窗口查找、移动与层级控制（依赖 xdotool，可选）。"""

from __future__ import annotations

import os
import re
import shutil
import subprocess


def _run(args: list[str], timeout: float = 8.0) -> subprocess.CompletedProcess[str] | None:
    try:
        return subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None


def available() -> bool:
    return bool(os.environ.get("DISPLAY")) and shutil.which("xdotool") is not None


def find_window(title_prefix: str, pid: int | None = None) -> int | None:
    if not available():
        return None
    expression = f"^{re.escape(title_prefix)}"
    command = ["xdotool", "search"]
    if pid:
        command += ["--pid", str(pid)]
    command += ["--name", expression]
    result = _run(command)
    if result is None or result.returncode != 0:
        return None
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.isdigit():
            return int(line)
    return None


def is_window(hwnd: int) -> bool:
    result = _run(["xdotool", "getwindowname", str(hwnd)])
    return result is not None and result.returncode == 0


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    result = _run(["xdotool", "getwindowgeometry", "--shell", str(hwnd)])
    if result is None or result.returncode != 0:
        return None
    values: dict[str, int] = {}
    for line in result.stdout.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            try:
                values[key.strip()] = int(value.strip())
            except ValueError:
                continue
    if not {"X", "Y", "WIDTH", "HEIGHT"} <= set(values):
        return None
    return values["X"], values["Y"], values["WIDTH"], values["HEIGHT"]


def monitor_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    return None


def move_window(hwnd: int, x: int, y: int, width: int, height: int) -> None:
    _run(["xdotool", "windowmove", str(hwnd), str(int(x)), str(int(y))])
    _run(["xdotool", "windowsize", str(hwnd), str(max(1, int(width))), str(max(1, int(height)))])


def raise_above(hwnd: int, below_hwnd: int) -> None:
    if not hwnd or not below_hwnd:
        return
    _run(["xdotool", "windowraise", str(below_hwnd)])
    _run(["xdotool", "windowraise", str(hwnd)])


def set_owner(hwnd: int, owner: int) -> None:
    # X11 下由 Qt 的 transientParent 负责，无需额外处理。
    return


def show_window(hwnd: int, visible: bool = True) -> None:
    _run(["xdotool", "windowmap" if visible else "windowunmap", str(hwnd)])
