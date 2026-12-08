"""蓝牙在线检测（只做“手机是否在旁边”的触发，不传输投屏画面）。

scrcpy 的视频必须走 USB 或 TCP/IP，蓝牙只负责判断手机是否已和电脑连上。
Windows 使用系统 Bluetooth API 枚举已配对/已连接设备；Linux 尝试 bluetoothctl。
"""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Iterable

from app.config import no_window_flags

try:
    import winreg
except ImportError:  # 非 Windows
    winreg = None  # type: ignore[assignment]

# 只用于“没有任何已知机型时”的兜底判断，避免把耳机/鼠标当成手机。
PHONE_HINTS = (
    "iqoo",
    "vivo",
    "android",
    "phone",
    "pixel",
    "oneplus",
    "xiaomi",
    "redmi",
    "huawei",
    "honor",
    "oppo",
    "realme",
    "samsung",
    "meizu",
)


@dataclass
class BluetoothDevice:
    name: str
    address: str = ""
    connected: bool = False


def normalize_name(value: str) -> str:
    """去掉空格、标点和大小写差异，保留中文和字母数字。"""
    return re.sub(r"[\W_]+", "", value.lower(), flags=re.UNICODE)


def _name_matches(left: str, right: str) -> bool:
    a, b = normalize_name(left), normalize_name(right)
    if not a or not b:
        return False
    if a == b:
        return True
    if len(a) >= 4 and len(b) >= 4 and (a in b or b in a):
        return True
    return False


def name_matches(left: str, right: str) -> bool:
    """两个设备名是否指向同一台手机（忽略前缀、空格和大小写）。"""
    return _name_matches(left, right)


def match_phone(
    devices: Iterable[BluetoothDevice],
    keywords: Iterable[str] = (),
) -> BluetoothDevice | None:
    """在已连接的蓝牙设备中找到最像手机的那一台。"""
    connected = [device for device in devices if device.connected]
    keys = [key for key in keywords if key]
    for device in connected:
        for key in keys:
            if _name_matches(device.name, key):
                return device
    if len(connected) == 1:
        lowered = connected[0].name.lower()
        if any(hint in lowered for hint in PHONE_HINTS):
            return connected[0]
    return None


def select_endpoint(
    endpoints: dict[str, str],
    last_endpoint: str,
    device_name: str = "",
) -> str:
    """按蓝牙名称优先匹配历史无线地址，其次退回最近一次地址。"""
    for key, endpoint in endpoints.items():
        if device_name and _name_matches(key, device_name):
            return endpoint
    if last_endpoint:
        return last_endpoint
    if len(endpoints) == 1:
        return next(iter(endpoints.values()))
    return ""


def parse_mdns_endpoints(lines: Iterable[str]) -> list[str]:
    """从 `adb mdns services` 输出中提取可连接的 IP:port。"""
    endpoints: list[str] = []
    for line in lines:
        if "_adb-tls-connect" not in line:
            continue
        for token in reversed(line.replace("\t", " ").split()):
            if re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){3}:\d+", token):
                if token not in endpoints:
                    endpoints.append(token)
                break
    return endpoints


def split_endpoint(endpoint: str) -> tuple[str, int] | None:
    host, _, port = endpoint.rpartition(":")
    if not host or not port.isdigit():
        return None
    return host, int(port)


# ---------------------------------------------------------------------- Windows
class _SYSTEMTIME(ctypes.Structure):
    _fields_ = [
        ("wYear", ctypes.c_ushort),
        ("wMonth", ctypes.c_ushort),
        ("wDayOfWeek", ctypes.c_ushort),
        ("wDay", ctypes.c_ushort),
        ("wHour", ctypes.c_ushort),
        ("wMinute", ctypes.c_ushort),
        ("wSecond", ctypes.c_ushort),
        ("wMilliseconds", ctypes.c_ushort),
    ]


class _BLUETOOTH_ADDRESS(ctypes.Structure):
    _fields_ = [("ullLong", ctypes.c_ulonglong)]


class _BLUETOOTH_DEVICE_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("Address", _BLUETOOTH_ADDRESS),
        ("ulClassofDevice", ctypes.c_uint32),
        ("fConnected", ctypes.c_int32),
        ("fRemembered", ctypes.c_int32),
        ("fAuthenticated", ctypes.c_int32),
        ("stLastSeen", _SYSTEMTIME),
        ("stLastUsed", _SYSTEMTIME),
        ("szName", ctypes.c_wchar * 248),
    ]


class _BLUETOOTH_DEVICE_SEARCH_PARAMS(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.c_uint32),
        ("fReturnAuthenticated", ctypes.c_int32),
        ("fReturnRemembered", ctypes.c_int32),
        ("fReturnUnknown", ctypes.c_int32),
        ("fReturnConnected", ctypes.c_int32),
        ("fIssueInquiry", ctypes.c_int32),
        ("cTimeoutMultiplier", ctypes.c_ubyte),
        ("hRadio", ctypes.c_void_p),
    ]


class _BLUETOOTH_FIND_RADIO_PARAMS(ctypes.Structure):
    _fields_ = [("dwSize", ctypes.c_uint32)]


_windows_api: ctypes.WinDLL | None = None
_windows_checked = False


def _load_windows_api() -> ctypes.WinDLL | None:
    global _windows_api, _windows_checked
    if _windows_checked:
        return _windows_api
    _windows_checked = True
    if os.name != "nt":
        return None
    for dll_name in ("BluetoothApis.dll", "bthprops.cpl"):
        try:
            api = ctypes.WinDLL(dll_name)
            api.BluetoothFindFirstDevice.argtypes = [
                ctypes.POINTER(_BLUETOOTH_DEVICE_SEARCH_PARAMS),
                ctypes.POINTER(_BLUETOOTH_DEVICE_INFO),
            ]
            api.BluetoothFindFirstDevice.restype = ctypes.c_void_p
            api.BluetoothFindNextDevice.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(_BLUETOOTH_DEVICE_INFO),
            ]
            api.BluetoothFindNextDevice.restype = ctypes.c_int
            api.BluetoothFindDeviceClose.argtypes = [ctypes.c_void_p]
            api.BluetoothFindDeviceClose.restype = ctypes.c_int
            api.BluetoothFindFirstRadio.argtypes = [
                ctypes.POINTER(_BLUETOOTH_FIND_RADIO_PARAMS),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            api.BluetoothFindFirstRadio.restype = ctypes.c_void_p
            api.BluetoothFindRadioClose.argtypes = [ctypes.c_void_p]
            api.BluetoothFindRadioClose.restype = ctypes.c_int
            api.BluetoothGetDeviceInfo.argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(_BLUETOOTH_DEVICE_INFO),
            ]
            api.BluetoothGetDeviceInfo.restype = ctypes.c_uint32
            _windows_api = api
            return api
        except (AttributeError, OSError):
            continue
    return None


def _open_radio() -> tuple[int, int] | None:
    """返回 (查找句柄, 无线电句柄)，蓝牙关闭或没有适配器时返回 None。"""
    api = _load_windows_api()
    if api is None or os.name != "nt":
        return None
    params = _BLUETOOTH_FIND_RADIO_PARAMS()
    params.dwSize = ctypes.sizeof(_BLUETOOTH_FIND_RADIO_PARAMS)
    radio = ctypes.c_void_p()
    find_handle = api.BluetoothFindFirstRadio(ctypes.byref(params), ctypes.byref(radio))
    if not find_handle or not radio.value:
        if find_handle:
            api.BluetoothFindRadioClose(find_handle)
        return None
    return int(find_handle), int(radio.value)


def _close_radio(find_handle: int, radio_handle: int) -> None:
    api = _load_windows_api()
    if api is None:
        return
    try:
        api.BluetoothFindRadioClose(find_handle)
    except Exception:
        pass
    try:
        ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(radio_handle))
    except Exception:
        pass


def _windows_radio_on() -> bool:
    radio = _open_radio()
    if radio is None:
        return False
    _close_radio(*radio)
    return True


def _windows_registry_devices(api, radio_handle: int | None) -> list[BluetoothDevice]:
    """枚举已配对设备作为补充（部分蓝牙栈的 FindFirstDevice 返回空）。"""
    if winreg is None or radio_handle is None:
        return []
    try:
        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Services\BTHPORT\Parameters\Devices",
        )
    except OSError:
        return []
    addresses: list[int] = []
    try:
        index = 0
        while True:
            try:
                name = winreg.EnumKey(key, index)
            except OSError:
                break
            index += 1
            if re.fullmatch(r"[0-9A-Fa-f]{12}", name):
                addresses.append(int(name, 16))
    finally:
        winreg.CloseKey(key)

    devices: list[BluetoothDevice] = []
    for address in addresses:
        info = _BLUETOOTH_DEVICE_INFO()
        info.dwSize = ctypes.sizeof(_BLUETOOTH_DEVICE_INFO)
        info.Address.ullLong = address
        if api.BluetoothGetDeviceInfo(radio_handle, ctypes.byref(info)) != 0:
            continue
        name = str(info.szName)
        if not name:
            continue
        devices.append(
            BluetoothDevice(
                name=name,
                address=f"{address:012X}",
                connected=bool(info.fConnected),
            )
        )
    return devices


def _windows_devices() -> list[BluetoothDevice]:
    api = _load_windows_api()
    if api is None:
        return []
    radio = _open_radio()
    radio_handle = radio[1] if radio else None
    params = _BLUETOOTH_DEVICE_SEARCH_PARAMS()
    params.dwSize = ctypes.sizeof(_BLUETOOTH_DEVICE_SEARCH_PARAMS)
    params.fReturnAuthenticated = 1
    params.fReturnRemembered = 1
    params.fReturnConnected = 1
    params.fReturnUnknown = 0
    params.fIssueInquiry = 0
    params.cTimeoutMultiplier = 1
    params.hRadio = radio_handle
    info = _BLUETOOTH_DEVICE_INFO()
    info.dwSize = ctypes.sizeof(_BLUETOOTH_DEVICE_INFO)
    handle = api.BluetoothFindFirstDevice(ctypes.byref(params), ctypes.byref(info))
    devices: list[BluetoothDevice] = []
    try:
        if handle:
            while True:
                devices.append(
                    BluetoothDevice(
                        name=str(info.szName),
                        address=f"{info.Address.ullLong:012X}",
                        connected=bool(info.fConnected),
                    )
                )
                if not api.BluetoothFindNextDevice(handle, ctypes.byref(info)):
                    break
        if not devices:
            devices = _windows_registry_devices(api, radio_handle)
    finally:
        if handle:
            api.BluetoothFindDeviceClose(handle)
        if radio:
            _close_radio(*radio)
    return devices


# ---------------------------------------------------------------------- Linux
def _run(command: list[str], timeout: float = 6.0) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=no_window_flags(),
        )
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        return ""
    return result.stdout or ""


def _linux_devices() -> list[BluetoothDevice]:
    if not shutil.which("bluetoothctl"):
        return []
    devices: list[BluetoothDevice] = []
    seen: set[str] = set()
    for line in _run(["bluetoothctl", "devices", "Connected"]).splitlines():
        match = re.match(r"Device\s+([0-9A-Fa-f:]{17})\s+(.+)", line.strip())
        if match:
            devices.append(BluetoothDevice(name=match.group(2).strip(), address=match.group(1), connected=True))
            seen.add(match.group(1).upper())
    # 旧版 bluetoothctl 不支持 Connected 过滤，用 hcitool 的已连接列表补充。
    if not devices and shutil.which("hcitool"):
        for line in _run(["hcitool", "con"]).splitlines():
            match = re.search(r"([0-9A-Fa-f:]{17})", line)
            if not match:
                continue
            address = match.group(1)
            if address.upper() in seen:
                continue
            info = _run(["bluetoothctl", "info", address])
            name_match = re.search(r"^\s*Name:\s*(.+)$", info, flags=re.MULTILINE)
            connected = "Connected: yes" in info
            if name_match:
                devices.append(
                    BluetoothDevice(
                        name=name_match.group(1).strip(),
                        address=address,
                        connected=connected,
                    )
                )
                seen.add(address.upper())
    return devices


# ---------------------------------------------------------------------- 对外接口
def available() -> bool:
    if os.name == "nt":
        return _load_windows_api() is not None
    return shutil.which("bluetoothctl") is not None


def radio_on() -> bool:
    """蓝牙适配器是否已打开（关闭时系统 API 找不到 radio）。"""
    if os.name == "nt":
        return _windows_radio_on()
    if not shutil.which("bluetoothctl"):
        return False
    output = _run(["bluetoothctl", "show"])
    if not output:
        return True
    return "Powered: yes" in output


def devices() -> list[BluetoothDevice]:
    if os.name == "nt":
        return _windows_devices()
    return _linux_devices()


def connected_devices() -> list[BluetoothDevice]:
    return [device for device in devices() if device.connected]
