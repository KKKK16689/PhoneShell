import os

import pytest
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


def test_drag_parks_scrcpy_and_realigns(app, monkeypatch) -> None:
    window = PhoneWindow(Device(serial="TEST", state="device"), Settings(), FakeAdb(), mock=False)
    window._relayout()
    calls: list[tuple[int, int, int, int, int]] = []
    monkeypatch.setattr(
        "app.ui.phone_window.wm.move_window",
        lambda hwnd, x, y, w, h: calls.append((hwnd, x, y, w, h)),
    )
    window.scrcpy_hwnd = 4242

    window._begin_drag()
    assert window._dragging is True
    parked = calls[-1]
    assert parked[0] == 4242
    assert parked[1] == -20000 and parked[2] == -20000

    window.move(700, 80)
    window._end_drag()

    assert window._dragging is False
    assert window.chassis.static_pixmap is None
    aligned = calls[-1]
    expected = window._physical_rect(window.screen_rect_global())
    assert aligned[0] == 4242
    assert aligned[1] == expected.x()
    assert aligned[2] == expected.y()


def test_scale_moves_and_resizes_scrcpy(app, monkeypatch) -> None:
    window = PhoneWindow(Device(serial="TEST", state="device"), Settings(), FakeAdb(), mock=False)
    window._relayout()
    window.scrcpy_hwnd = 4242
    calls: list[tuple[int, int, int, int, int]] = []
    monkeypatch.setattr(
        "app.ui.phone_window.wm.move_window",
        lambda hwnd, x, y, w, h: calls.append((hwnd, x, y, w, h)),
    )
    monkeypatch.setattr(window.settings, "save", lambda: None)

    window.set_scale(0.25)
    expected = window._physical_rect(window.screen_rect_global())
    assert calls[-1][0] == 4242
    assert calls[-1][3] == expected.width()
    assert calls[-1][4] == expected.height()

    ratio = window.screen_rect().width() / window.screen_rect().height()
    assert abs(ratio - 9 / 19.8) < 0.01
