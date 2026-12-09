"""PhoneShell 全局路径与运行环境工具。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

APP_NAME = "PhoneShell"
APP_DISPLAY_NAME = "PhoneShell"
APP_VERSION = "0.2.0"

IS_WINDOWS = os.name == "nt"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def base_dir() -> Path:
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def assets_dir() -> Path:
    return base_dir() / "assets"


def app_icon_path() -> Path | None:
    icons = assets_dir() / "icons"
    names = ("phoneshell.ico", "phoneshell.png") if IS_WINDOWS else ("phoneshell.png", "phoneshell.ico")
    for name in names:
        candidate = icons / name
        if candidate.exists():
            return candidate
    return None


def vendor_dir() -> Path:
    return base_dir() / "vendor" / ("win" if IS_WINDOWS else "linux")


def tool_path(name: str) -> str:
    """优先使用随包携带的可执行文件，其次回退到系统 PATH。"""
    filename = f"{name}.exe" if IS_WINDOWS else name
    candidate = vendor_dir() / filename
    if candidate.exists():
        return str(candidate)
    return filename


def scrcpy_server_path() -> Path | None:
    candidate = vendor_dir() / "scrcpy-server"
    return candidate if candidate.exists() else None


def config_dir() -> Path:
    if IS_WINDOWS:
        root = Path(os.environ.get("APPDATA") or Path.home())
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    target = root / APP_NAME
    target.mkdir(parents=True, exist_ok=True)
    return target


def output_dir() -> Path:
    """截图与录屏输出目录。"""
    if IS_WINDOWS:
        root = Path(os.environ.get("USERPROFILE") or Path.home()) / "Pictures"
    else:
        root = Path.home() / "Pictures"
    target = root / APP_NAME
    target.mkdir(parents=True, exist_ok=True)
    return target


def no_window_flags() -> int:
    if IS_WINDOWS:
        return 0x08000000  # CREATE_NO_WINDOW
    return 0
