"""基于第二个 scrcpy 进程的设备画面录制。"""

from __future__ import annotations

import signal
import subprocess
import time
from datetime import datetime
from pathlib import Path

from app.config import IS_WINDOWS, output_dir
from app.core.scrcpy_runner import recording_command, scrcpy_environment


class Recorder:
    def __init__(self, serial: str, max_size: int = 1920, max_fps: int = 60, bit_rate: str = "12M") -> None:
        self.serial = serial
        self.max_size = max_size
        self.max_fps = max_fps
        self.bit_rate = bit_rate
        self.process: subprocess.Popen[bytes] | None = None
        self.target: Path | None = None
        self.last_error: str = ""

    def recording(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def start(self) -> Path | None:
        if self.recording():
            return self.target
        self.last_error = ""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_serial = "".join(ch for ch in self.serial if ch.isalnum() or ch in "-_") or "device"
        self.target = output_dir() / f"{safe_serial}_{stamp}.mp4"
        flags = 0
        if IS_WINDOWS:
            flags = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
        try:
            self.process = subprocess.Popen(
                recording_command(
                    self.serial,
                    str(self.target),
                    max_size=self.max_size,
                    max_fps=self.max_fps,
                    bit_rate=self.bit_rate,
                ),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                stdin=subprocess.DEVNULL,
                env=scrcpy_environment(),
                creationflags=flags,
            )
        except OSError as exc:
            self.last_error = str(exc)
            self.process = None
            return None
        time.sleep(1.0)
        if self.process.poll() is not None:
            if self.process.stderr is not None:
                try:
                    raw = self.process.stderr.read().decode("utf-8", errors="replace")
                    lines = [line.strip() for line in raw.splitlines() if line.strip()]
                    if lines:
                        self.last_error = lines[-1]
                except Exception:
                    pass
                finally:
                    try:
                        self.process.stderr.close()
                    except Exception:
                        pass
            self.process = None
            return None
        return self.target

    def stop(self) -> Path | None:
        process = self.process
        target = self.target
        self.process = None
        if process is None or process.poll() is not None:
            return target if target and target.exists() else None
        try:
            if IS_WINDOWS:
                process.send_signal(signal.CTRL_BREAK_EVENT)
            else:
                process.send_signal(signal.SIGINT)
            process.wait(timeout=8)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.terminate()
                process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    process.kill()
                except OSError:
                    pass
        if target and target.exists() and target.stat().st_size > 0:
            return target
        return None
