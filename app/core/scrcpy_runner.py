"""scrcpy 进程参数构建与生命周期管理。"""

from __future__ import annotations

import os
import subprocess
import threading
from collections import deque
from dataclasses import dataclass, field

from app.config import config_dir, no_window_flags, scrcpy_server_path, tool_path

WIRELESS_MAX_SIZE = 1024
WIRELESS_MAX_FPS = 60
WIRELESS_BIT_RATE = "4M"


def is_wireless_serial(serial: str) -> bool:
    """IP:port、mDNS 服务名都算无线连接。"""
    return ":" in serial or "_adb-tls-connect" in serial or "._tcp" in serial


def stream_profile(
    serial: str,
    max_size: int,
    max_fps: int,
    bit_rate: str,
    audio: bool,
) -> tuple[int, int, str, bool]:
    """无线链路带宽和延迟更差，自动切到低延迟档；USB 尊重用户配置的画质上限。"""
    if is_wireless_serial(serial):
        return (
            min(max_size, WIRELESS_MAX_SIZE),
            min(max_fps, WIRELESS_MAX_FPS),
            WIRELESS_BIT_RATE,
            False,
        )
    return max_size, max_fps, bit_rate, audio


@dataclass
class ScrcpyOptions:
    serial: str
    window_title: str
    width: int
    height: int
    x: int = 0
    y: int = 0
    max_size: int = 1920
    max_fps: int = 60
    bit_rate: str = "12M"
    audio: bool = True
    always_on_top: bool = False
    extra: list[str] = field(default_factory=list)


class ScrcpyRunner:
    def __init__(self, options: ScrcpyOptions) -> None:
        self.options = options
        self.process: subprocess.Popen[bytes] | None = None
        self._log_path = config_dir() / "scrcpy.log"
        self._stderr_lock = threading.Lock()
        self._stderr_lines: deque[str] = deque(maxlen=40)
        self._stderr_thread: threading.Thread | None = None

    # ------------------------------------------------------------------ 参数
    def build_command(self) -> list[str]:
        o = self.options
        command = [
            tool_path("scrcpy"),
            "--serial",
            o.serial,
            "--window-title",
            o.window_title,
            "--window-borderless",
            "--window-x",
            str(o.x),
            "--window-y",
            str(o.y),
            "--window-width",
            str(o.width),
            "--window-height",
            str(o.height),
            "--max-size",
            str(o.max_size),
            "--max-fps",
            str(o.max_fps),
            "--video-bit-rate",
            o.bit_rate,
            "--disable-screensaver",
        ]
        if not o.audio:
            command.append("--no-audio")
        if o.always_on_top:
            command.append("--always-on-top")
        command.extend(o.extra)
        return command

    def environment(self) -> dict[str, str]:
        return scrcpy_environment()

    # ------------------------------------------------------------------ 生命周期
    def start(self) -> subprocess.Popen[bytes]:
        if self.process and self.process.poll() is None:
            return self.process
        with self._stderr_lock:
            self._stderr_lines.clear()
        self.process = subprocess.Popen(
            self.build_command(),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            env=self.environment(),
            creationflags=no_window_flags(),
        )
        if self.process.stderr is not None:
            self._stderr_thread = threading.Thread(
                target=self._drain_stderr,
                args=(self.process,),
                daemon=True,
            )
            self._stderr_thread.start()
        return self.process

    def _drain_stderr(self, process: subprocess.Popen[bytes]) -> None:
        stream = process.stderr
        if stream is None:
            return
        try:
            for raw in stream:
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                with self._stderr_lock:
                    self._stderr_lines.append(line)
        except Exception:
            pass
        finally:
            try:
                stream.close()
            except Exception:
                pass
            if process.poll() not in (None, 0):
                self._write_log()

    def _write_log(self) -> None:
        if self._log_path is None:
            return
        with self._stderr_lock:
            lines = list(self._stderr_lines)
        if not lines:
            return
        try:
            self._log_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        except OSError:
            pass

    def stderr_tail(self) -> list[str]:
        with self._stderr_lock:
            return list(self._stderr_lines)

    def last_error(self) -> str:
        """提取最具诊断价值的一行 stderr 错误输出。"""
        lines = self.stderr_tail()
        if not lines:
            return ""
        for line in reversed(lines):
            lowered = line.lower()
            if any(token in lowered for token in ("error:", "exception", "failed", "could not", "unauthorized")):
                return line
        return lines[-1]

    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def stop(self, timeout: float = 5.0) -> None:
        process = self.process
        self.process = None
        if process is None or process.poll() is not None:
            return
        try:
            process.terminate()
            process.wait(timeout=timeout)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
            except OSError:
                pass


def scrcpy_environment() -> dict[str, str]:
    env = os.environ.copy()
    server = scrcpy_server_path()
    if server:
        env["SCRCPY_SERVER_PATH"] = str(server)
    if os.name != "nt":
        # Ubuntu 下强制走 X11/XWayland，便于窗口定位与层级控制。
        env.setdefault("SDL_VIDEODRIVER", "x11")
    return env


def recording_command(
    serial: str,
    target: str,
    max_size: int = 1600,
    max_fps: int = 60,
    bit_rate: str = "12M",
) -> list[str]:
    return [
        tool_path("scrcpy"),
        "--serial",
        serial,
        "--no-window",
        "--no-control",
        "--no-audio-playback",
        "--record",
        target,
        "--record-format",
        "mp4",
        "--max-size",
        str(max_size),
        "--max-fps",
        str(max_fps),
        "--video-bit-rate",
        bit_rate,
    ]
