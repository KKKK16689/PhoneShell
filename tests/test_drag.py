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


def test_mixed_dpi_target_rect_uses_win32_window_origin(app, monkeypatch) -> None:
    window = PhoneWindow(Device(serial="TEST", state="device"), Settings(), FakeAdb(), mock=False)
    window._relayout()
    monkeypatch.setattr("app.ui.phone_window.os.name", "nt")
    monkeypatch.setattr(window, "isVisible", lambda: True)
    monkeypatch.setattr(window, "devicePixelRatioF", lambda: 1.5)
    monkeypatch.setattr("app.ui.phone_window.wm.window_rect", lambda _hwnd: (2560, 120, 600, 1200))

    target = window._scrcpy_target_rect()
    local = window.screen_rect()
    assert target.x() == 2560 + round(local.x() * 1.5)
    assert target.y() == 120 + round(local.y() * 1.5)
    assert target.width() == round(local.width() * 1.5)
    assert target.height() == round(local.height() * 1.5)


def test_sync_pauses_and_hides_when_scrcpy_enters_fullscreen(app, monkeypatch) -> None:
    class FakeRunner:
        def running(self) -> bool:
            return True

    window = PhoneWindow(Device(serial="TEST", state="device"), Settings(), FakeAdb(), mock=False)
    window._relayout()
    window.runner = FakeRunner()  # type: ignore[assignment]
    window.scrcpy_hwnd = 9001

    moved: list[tuple[int, int, int, int, int]] = []
    hidden = {"count": 0}
    shown = {"count": 0}
    monkeypatch.setattr("app.ui.phone_window.wm.is_window", lambda _h: True)
    monkeypatch.setattr("app.ui.phone_window.wm.monitor_rect", lambda _h: (0, 0, 2560, 1440))
    monkeypatch.setattr("app.ui.phone_window.wm.window_rect", lambda _h: (0, 0, 2560, 1440))
    monkeypatch.setattr("app.ui.phone_window.wm.move_window", lambda *a: moved.append(a))
    monkeypatch.setattr("app.ui.phone_window.wm.raise_above", lambda *a: None)
    monkeypatch.setattr(window, "hide", lambda: hidden.__setitem__("count", hidden["count"] + 1))
    monkeypatch.setattr(window, "show", lambda: shown.__setitem__("count", shown["count"] + 1))

    # 进入全屏：隐藏机壳且绝不强行 move_window
    window._sync()
    assert window._scrcpy_fullscreen is True
    assert hidden["count"] == 1
    assert moved == []

    # 退出全屏：重新显示机壳并归位 scrcpy
    monkeypatch.setattr("app.ui.phone_window.wm.window_rect", lambda _h: (200, 200, 400, 880))
    window._sync()
    assert window._scrcpy_fullscreen is False
    assert shown["count"] == 1
    assert len(moved) == 1
