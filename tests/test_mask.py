import os

import pytest
from PySide6.QtCore import QPointF
from PySide6.QtWidgets import QApplication

from app.core.adb import AdbError, Device
from app.core.settings import Settings
from app.ui.phone_window import PhoneWindow

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


class FakeAdb:
    def size(self, serial: str):
        raise AdbError("no device")

    def rotation(self, serial: str):
        raise AdbError("no device")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def build_window(app) -> PhoneWindow:
    window = PhoneWindow(Device(serial="TEST", state="device"), Settings(), FakeAdb(), mock=False)
    window._relayout()
    return window


def test_ring_mask_cuts_screen_but_keeps_punch_on_x11(app) -> None:
    window = build_window(app)
    window._use_alpha_cutout = False
    geo = window.chassis.geometry_data
    offset = window.chassis.pos()
    path = window._mask_path(include_hole=True)

    center = QPointF(offset.x() + geo.screen.center().x(), offset.y() + geo.screen.center().y())
    assert path.contains(center) is False

    punch = QPointF(offset.x() + geo.punch_center.x(), offset.y() + geo.punch_center.y())
    assert path.contains(punch) is True

    bezel = QPointF(offset.x() + geo.outer.left() + 2, offset.y() + geo.outer.center().y())
    assert path.contains(bezel) is True

    window._apply_mask()
    assert window.mask().contains(center.toPoint()) is False
    assert window.mask().contains(punch.toPoint()) is True


def test_windows_alpha_cutout_is_transparent_and_antialiased(app) -> None:
    window = build_window(app)
    window._use_alpha_cutout = True
    window._apply_mask(include_hole=True)

    # Windows 分层模式不施加 1-bit setMask，保留完整抗锯齿边缘。
    assert window.mask().isEmpty() is True

    image = window.chassis._render_cache(1.0).toImage()
    geo = window.chassis.geometry_data
    # 屏幕洞口中心完全透明（alpha == 0 -> Win32 自动点击穿透）
    assert image.pixelColor(geo.screen.center()).alpha() == 0
    # 前置挖孔摄像头保持完全不透明
    assert image.pixelColor(geo.punch_center).alpha() == 255
    # 金属边框不透明
    assert image.pixelColor(geo.outer.left() + 2, geo.outer.center().y()).alpha() == 255


def test_full_mask_includes_screen(app) -> None:
    window = build_window(app)
    geo = window.chassis.geometry_data
    offset = window.chassis.pos()
    path = window._mask_path(include_hole=False)
    center = QPointF(offset.x() + geo.screen.center().x(), offset.y() + geo.screen.center().y())
    assert path.contains(center) is True
