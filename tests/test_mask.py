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


def test_ring_mask_cuts_screen_but_keeps_punch(app) -> None:
    window = build_window(app)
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


def test_full_mask_includes_screen(app) -> None:
    window = build_window(app)
    geo = window.chassis.geometry_data
    offset = window.chassis.pos()
    path = window._mask_path(include_hole=False)
    center = QPointF(offset.x() + geo.screen.center().x(), offset.y() + geo.screen.center().y())
    assert path.contains(center) is True
