"""PhoneShell 入口。"""

from __future__ import annotations

import argparse
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication

from app.config import APP_NAME, IS_WINDOWS, app_icon_path, config_dir
from app.core.adb import Adb
from app.core.settings import Settings
from app.mock.fake_device import mock_device
from app.ui.hub_window import HubWindow
from app.ui.phone_window import PhoneWindow
from app.ui.theme import APP_STYLESHEET


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=APP_NAME, description="悬浮手机壳安卓投屏")
    parser.add_argument("--mock", action="store_true", help="不连接设备，直接预览手机壳")
    parser.add_argument("--snapshot", type=Path, help="渲染一张外壳截图后退出（需配合 --mock）")
    parser.add_argument("--device", help="启动后直接打开指定序列号的设备")
    return parser.parse_args(argv)


def _log(message: str) -> None:
    if sys.stderr is None:
        return
    try:
        print(message, file=sys.stderr)
    except Exception:
        pass


def _write_error_log() -> None:
    try:
        target = config_dir() / "error.log"
        target.write_text(traceback.format_exc(), encoding="utf-8")
    except Exception:
        pass


def _excepthook(exc_type, exc, tb) -> None:
    try:
        target = config_dir() / "error.log"
        target.write_text("".join(traceback.format_exception(exc_type, exc, tb)), encoding="utf-8")
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    try:
        return _run(argv)
    except Exception:
        _write_error_log()
        raise


def _set_windows_app_id() -> None:
    if not IS_WINDOWS:
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("KKKK16689.PhoneShell")
    except Exception:
        pass


def _run(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    _set_windows_app_id()
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    icon_path = app_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))
    app.setStyle("Fusion")
    app.setStyleSheet(APP_STYLESHEET)
    sys.excepthook = _excepthook

    settings = Settings.load()
    adb = Adb()

    use_mock = args.mock or (args.snapshot is not None and not args.device)
    if use_mock:
        window = PhoneWindow(
            device=mock_device(),
            settings=settings,
            adb=adb,
            mock=True,
        )
        window.show()
        if args.snapshot is not None:
            target = args.snapshot.expanduser().resolve()
            target.parent.mkdir(parents=True, exist_ok=True)

            def save_snapshot() -> None:
                pixmap = window.grab()
                if pixmap.save(str(target)):
                    _log(f"snapshot: {target}")
                else:
                    _log(f"snapshot failed: {target}")
                app.quit()

            QTimer.singleShot(1400, save_snapshot)
        return app.exec()

    hub = HubWindow(adb, settings)
    hub.show()
    if args.device:
        QTimer.singleShot(1200, lambda: hub.open_serial(args.device or ""))
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
