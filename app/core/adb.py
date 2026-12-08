"""adb 设备发现、连接与常用设备信息查询。"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.config import no_window_flags, tool_path


class AdbError(RuntimeError):
    pass


@dataclass
class Device:
    serial: str
    state: str
    model: str = ""
    product: str = ""
    device: str = ""
    transport_id: str = ""

    @property
    def online(self) -> bool:
        return self.state == "device"

    @property
    def display_name(self) -> str:
        if self.model:
            return self.model.replace("_", " ")
        return self.serial


class Adb:
    def __init__(self, executable: str | None = None) -> None:
        self.executable = executable or tool_path("adb")

    # ------------------------------------------------------------------ 基础执行
    def _run(
        self,
        args: list[str],
        timeout: float = 25.0,
        serial: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        command = [self.executable]
        if serial:
            command += ["-s", serial]
        command += args
        try:
            return subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                creationflags=no_window_flags(),
            )
        except FileNotFoundError as exc:
            raise AdbError(f"找不到 adb：{self.executable}") from exc
        except subprocess.TimeoutExpired as exc:
            raise AdbError(f"adb 命令超时：{' '.join(args)}") from exc

    def _check(
        self,
        args: list[str],
        timeout: float = 25.0,
        serial: str | None = None,
    ) -> str:
        result = self._run(args, timeout=timeout, serial=serial)
        if result.returncode != 0:
            message = (result.stderr or result.stdout or "").strip()
            raise AdbError(message or f"adb 命令失败：{' '.join(args)}")
        return result.stdout

    # ------------------------------------------------------------------ 设备列表
    def devices(self) -> list[Device]:
        output = self._check(["devices", "-l"], timeout=15)
        devices: list[Device] = []
        for line in output.splitlines():
            line = line.strip()
            if not line or line.startswith("List of devices"):
                continue
            parts = line.split()
            if len(parts) < 2:
                continue
            serial, state = parts[0], parts[1]
            extras: dict[str, str] = {}
            for token in parts[2:]:
                if ":" in token:
                    key, value = token.split(":", 1)
                    extras[key] = value
            devices.append(
                Device(
                    serial=serial,
                    state=state,
                    model=extras.get("model", ""),
                    product=extras.get("product", ""),
                    device=extras.get("device", ""),
                    transport_id=extras.get("transport_id", ""),
                )
            )
        return devices

    # ------------------------------------------------------------------ 连接管理
    def connect(self, host: str, port: int = 5555) -> str:
        return self._check(["connect", f"{host}:{port}"], timeout=20).strip()

    def disconnect(self, host: str, port: int = 5555) -> str:
        return self._check(["disconnect", f"{host}:{port}"], timeout=15).strip()

    def pair(self, host: str, port: int, code: str) -> str:
        return self._check(["pair", f"{host}:{port}", code], timeout=30).strip()

    def tcpip(self, serial: str, port: int = 5555) -> str:
        return self._check(["tcpip", str(port)], serial=serial, timeout=20).strip()

    def mdns_services(self) -> list[str]:
        try:
            output = self._check(["mdns", "services"], timeout=10)
        except AdbError:
            return []
        return [line.strip() for line in output.splitlines() if "_adb-tls" in line]

    # ------------------------------------------------------------------ 设备信息
    def getprop(self, serial: str, prop: str) -> str:
        try:
            return self._check(["shell", "getprop", prop], serial=serial, timeout=10).strip()
        except AdbError:
            return ""

    def model(self, serial: str) -> str:
        return self.getprop(serial, "ro.product.model") or self.getprop(
            serial, "ro.product.marketname"
        )

    def android_version(self, serial: str) -> str:
        return self.getprop(serial, "ro.build.version.release")

    def sdk_int(self, serial: str) -> int:
        raw = self.getprop(serial, "ro.build.version.sdk")
        try:
            return int(raw)
        except ValueError:
            return 0

    def size(self, serial: str) -> tuple[int, int]:
        """返回设备当前方向下的屏幕像素尺寸。"""
        output = self._check(["shell", "wm", "size"], serial=serial, timeout=10)
        physical = _parse_wm_size(output, "Physical size")
        override = _parse_wm_size(output, "Override size")
        width, height = override or physical or (1080, 2400)
        if self.rotation(serial) in (1, 3):
            return height, width
        return width, height

    def rotation(self, serial: str) -> int:
        try:
            output = self._check(["shell", "dumpsys", "input"], serial=serial, timeout=12)
            match = re.search(r"SurfaceOrientation:\s*(\d)", output)
            if match:
                return int(match.group(1)) % 4
        except AdbError:
            pass
        try:
            raw = self._check(
                ["shell", "settings", "get", "system", "user_rotation"],
                serial=serial,
                timeout=8,
            ).strip()
            return int(raw) % 4
        except (AdbError, ValueError):
            return 0

    def set_rotation(self, serial: str, rotation: int) -> None:
        rotation = rotation % 4
        self._check(
            ["shell", "settings", "put", "system", "accelerometer_rotation", "0"],
            serial=serial,
            timeout=8,
        )
        self._check(
            ["shell", "settings", "put", "system", "user_rotation", str(rotation)],
            serial=serial,
            timeout=8,
        )

    def density(self, serial: str) -> int:
        output = self._check(["shell", "wm", "density"], serial=serial, timeout=10)
        match = re.search(r"Override density:\s*(\d+)", output) or re.search(
            r"Physical density:\s*(\d+)", output
        )
        return int(match.group(1)) if match else 420

    def screen_off(self, serial: str) -> bool:
        try:
            output = self._check(
                ["shell", "dumpsys", "power"], serial=serial, timeout=10
            )
        except AdbError:
            return False
        return "Display Power: state=OFF" in output

    # ------------------------------------------------------------------ 截图
    def screenshot(self, serial: str, target: Path) -> Path:
        command = [self.executable, "-s", serial, "exec-out", "screencap", "-p"]
        try:
            result = subprocess.run(
                command,
                capture_output=True,
                timeout=25,
                creationflags=no_window_flags(),
            )
        except FileNotFoundError as exc:
            raise AdbError(f"找不到 adb：{self.executable}") from exc
        except subprocess.TimeoutExpired as exc:
            raise AdbError("截图超时") from exc
        if result.returncode != 0 or not result.stdout:
            message = result.stderr.decode("utf-8", "replace").strip()
            raise AdbError(message or "截图失败")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result.stdout)
        return target


def _parse_wm_size(output: str, label: str) -> tuple[int, int] | None:
    match = re.search(rf"{label}:\s*(\d+)x(\d+)", output)
    if not match:
        return None
    return int(match.group(1)), int(match.group(2))
