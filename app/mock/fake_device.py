"""Mock 设备定义，用于无真机时预览外壳。"""

from __future__ import annotations

from app.core.adb import Device


def mock_device() -> Device:
    return Device(
        serial="MOCK-iQOO",
        state="device",
        model="iQOO Neo 10 Pro+",
        product="mock",
        device="mock",
    )
