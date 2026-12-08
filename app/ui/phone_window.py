"""悬浮机壳窗口：机壳与 scrcpy 窗口协同，支持平滑穿透、多屏 DPI 对齐与硬件键交互。"""

from __future__ import annotations

import os
import threading
from datetime import datetime

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QBitmap, QColor, QGuiApplication, QPainter, QPainterPath, QPixmap, QWindow
from PySide6.QtWidgets import QWidget

from app.config import output_dir
from app.core.adb import Adb, AdbError, Device
from app.core.recorder import Recorder
from app.core.scrcpy_runner import (
    ScrcpyOptions,
    ScrcpyRunner,
    is_wireless_serial,
    stream_profile,
)
from app.core.settings import Settings
from app.core.workers import run_in_background
from app.ui.chassis import KEY_TOOLTIPS, ChassisWidget, load_skin
from app.ui.titlebar import TitleBar

if os.name == "nt":
    from app.platform import win32 as wm
else:
    from app.platform import x11 as wm

TITLE_HEIGHT = 42
SHADOW_EXPAND = 20
PARK_POSITION = -20000

HARDWARE_KEYCODES: dict[str, int] = {
    "volume_up": 24,
    "volume_down": 25,
    "power": 26,
    "back": 4,
    "home": 3,
    "recents": 187,
}


class PhoneWindow(QWidget):
    closed = Signal(str)

    def __init__(
        self,
        device: Device,
        settings: Settings,
        adb: Adb,
        mock: bool = False,
        position: QPoint | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.device = device
        self.settings = settings
        self.adb = adb
        self.mock = mock
        self.serial = device.serial
        self._use_alpha_cutout = os.name == "nt"

        flags = Qt.Tool | Qt.FramelessWindowHint | Qt.Window
        if settings.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setMouseTracking(True)

        self.runner: ScrcpyRunner | None = None
        self.recorder: Recorder | None = None
        self.scrcpy_hwnd: int | None = None
        self.foreign_window: QWindow | None = None
        self._attach_attempts = 0
        self._was_running = False
        self._closing = False
        self._scrcpy_fullscreen = False
        self._recording_busy = False
        self._screenshot_busy = False
        self._rotation_busy = False
        self._orientation_polling = False
        self._original_accel_rotation: int | None = None

        self._dragging = False
        self._drag_offset = QPoint()
        self._drag_static: QPixmap | None = None

        self._base_status = "Mock 模式" if mock else "正在连接"
        self._fit_scale: float | None = None

        skin = load_skin(settings.skin)
        self.chassis = ChassisWidget(
            skin,
            settings.color,
            mock=mock,
            alpha_cutout=self._use_alpha_cutout and not mock,
            parent=self,
        )
        self.chassis.set_scale(settings.scale)
        self.titlebar = TitleBar(self)
        self.titlebar.set_device(device.display_name, self._base_status)
        self.titlebar.set_scale(settings.scale)
        self.titlebar.set_quality(settings.max_size, settings.bit_rate)
        self.titlebar.set_pin(settings.always_on_top)
        self.chassis.set_rotation(0)

        self._connect_signals()
        self._relayout()
        if position is not None:
            self.move(position)
        else:
            self._center_on_screen()

        self._sync_timer = QTimer(self)
        self._sync_timer.setInterval(200 if os.name == "nt" else 400)
        self._sync_timer.timeout.connect(self._sync)
        self._sync_timer.start()

        self._orientation_timer = QTimer(self)
        self._orientation_timer.setInterval(1500)
        self._orientation_timer.timeout.connect(self._poll_orientation)

        QTimer.singleShot(0, self._initial_start)

    # ------------------------------------------------------------------ 初始化
    def _connect_signals(self) -> None:
        self.titlebar.pinToggled.connect(self._toggle_pin)
        self.titlebar.screenshotRequested.connect(self._screenshot)
        self.titlebar.recordToggled.connect(self._toggle_record)
        self.titlebar.rotateRequested.connect(self._rotate)
        self.titlebar.scaleSelected.connect(self.set_scale)
        self.titlebar.qualitySelected.connect(self._set_quality)
        self.titlebar.colorSelected.connect(self._set_color)
        self.titlebar.fullscreenRequested.connect(self._fit_to_screen)
        self.titlebar.closeRequested.connect(self.close)
        self.titlebar.dragStarted.connect(self._begin_drag)
        self.titlebar.dragMoved.connect(self._drag_move)
        self.titlebar.dragFinished.connect(self._end_drag)
        self.chassis.hardwareKeyPressed.connect(self._on_hardware_key)

    def _initial_start(self) -> None:
        if self._closing:
            return
        self._relayout()
        self.show()
        self._fit_initial()
        self._apply_mask()
        if self.mock:
            self._set_status("Mock 模式 · 可拖动/缩放/点按键")
            return
        self._adapt_skin_async()

    def _adapt_skin_async(self) -> None:
        """后台查询屏幕真实比例与当前方向，不阻塞窗口首次呈现。"""
        def query() -> tuple[tuple[int, int] | None, int]:
            size = None
            rotation = 0
            try:
                size = self.adb.size(self.serial)
            except AdbError:
                pass
            try:
                rotation = self.adb.rotation(self.serial)
            except AdbError:
                pass
            return size, rotation

        def done(result: tuple[tuple[int, int] | None, int]) -> None:
            if self._closing:
                return
            size, rotation = result
            if size is not None:
                skin = dict(self.chassis.skin)
                skin["screen"] = dict(skin["screen"])
                skin["screen"]["width"], skin["screen"]["height"] = size
                self.chassis.skin = skin
            if rotation:
                self.chassis.set_rotation(rotation)
            else:
                self.chassis._refresh_geometry()
            self._relayout()
            self._fit_initial()
            self._apply_mask()
            self._orientation_timer.start()
            QTimer.singleShot(80, self._start_scrcpy)

        run_in_background(query, on_result=done, on_error=lambda _e: QTimer.singleShot(80, self._start_scrcpy), parent=self)

    def _fit_initial(self) -> None:
        """首次显示时把过高的机壳缩到屏幕可用高度内（不改写保存的比例）。"""
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        factor = min(
            available.height() * 0.94 / max(1, self.height()),
            available.width() * 0.94 / max(1, self.width()),
        )
        if factor >= 1.0:
            return
        self.chassis.set_scale(self.chassis.scale * factor * 0.96)
        self.titlebar.set_scale(self.chassis.scale)
        self._relayout()
        self._center_on_screen()

    def _center_on_screen(self) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        x = available.center().x() - self.width() // 2
        y = available.center().y() - self.height() // 2
        self.move(max(available.left(), x), max(available.top(), y))

    # ------------------------------------------------------------------ 布局与穿透遮罩
    def _relayout(self) -> None:
        geo = self.chassis.geometry_data
        # 控制条贴近机壳顶部，形成一个整体，而不是一块悬空工具条。
        self.titlebar.setGeometry(geo.outer.x(), TITLE_HEIGHT - 20, geo.outer.width(), TITLE_HEIGHT)
        self.chassis.move(0, TITLE_HEIGHT)
        self.titlebar.raise_()
        self.setFixedSize(self.chassis.width(), TITLE_HEIGHT + self.chassis.height())
        self._apply_mask(include_hole=not self._dragging)

    def _mask_path(self, include_hole: bool) -> QPainterPath:
        title_rect = QRectF(self.titlebar.geometry()).adjusted(0, 0, 0, 4)
        title_path = QPainterPath()
        title_path.addRoundedRect(title_rect, 12, 12)

        geo = self.chassis.geometry_data
        outer = geo.outer.translated(self.chassis.pos()).adjusted(
            -SHADOW_EXPAND, -SHADOW_EXPAND, SHADOW_EXPAND, SHADOW_EXPAND
        )
        body_path = QPainterPath()
        body_path.addRoundedRect(
            QRectF(outer),
            geo.corner_radius + geo.frame + SHADOW_EXPAND,
            geo.corner_radius + geo.frame + SHADOW_EXPAND,
        )
        visible = title_path.united(body_path)

        if include_hole and not self.mock:
            screen = geo.screen.translated(self.chassis.pos())
            screen_path = QPainterPath()
            screen_path.addRoundedRect(QRectF(screen), geo.corner_radius, geo.corner_radius)

            punch_center = geo.punch_center + self.chassis.pos()
            punch = QPainterPath()
            punch.addEllipse(QPointF(punch_center), geo.punch_radius, geo.punch_radius)

            hole = screen_path.subtracted(punch)
            visible = visible.subtracted(hole)
        return visible

    def _apply_mask(self, include_hole: bool = True) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return
        if self._use_alpha_cutout:
            # Windows 分层窗口依靠 alpha=0 原生穿透，无需 1-bit setMask，彻底消除圆角与打孔锯齿。
            self.chassis.set_alpha_cutout(include_hole and not self.mock)
            if not self.mask().isEmpty():
                self.clearMask()
            self.update()
            return

        self.chassis.set_alpha_cutout(False)
        bitmap = QBitmap(self.width(), self.height())
        # X11 下 QBitmap 黑色为不透明、白色为透明。
        bitmap.fill(QColor(255, 255, 255))
        painter = QPainter(bitmap)
        painter.setRenderHint(QPainter.Antialiasing, False)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(0, 0, 0))
        painter.drawPath(self._mask_path(include_hole))
        painter.end()
        self.setMask(bitmap)
        self.update()

    # ------------------------------------------------------------------ 坐标与 scrcpy
    def _physical_rect(self, rect: QRect) -> QRect:
        """将逻辑矩形换算为物理像素坐标（回退路径，用于 Linux / 离屏测试）。"""
        dpr = self.devicePixelRatioF() or 1.0
        if abs(dpr - 1.0) < 0.01:
            return rect
        return QRect(
            round(rect.x() * dpr),
            round(rect.y() * dpr),
            round(rect.width() * dpr),
            round(rect.height() * dpr),
        )

    def _scrcpy_target_rect(self) -> QRect:
        """计算 scrcpy 窗口的精确物理像素目标区域，兼容多显示器异构 DPI。"""
        if os.name == "nt" and self.isVisible():
            win_rect = wm.window_rect(int(self.winId()))
            if win_rect is not None and win_rect[2] > 0 and win_rect[3] > 0:
                local = self.screen_rect()
                dpr = self.devicePixelRatioF() or 1.0
                return QRect(
                    win_rect[0] + round(local.x() * dpr),
                    win_rect[1] + round(local.y() * dpr),
                    round(local.width() * dpr),
                    round(local.height() * dpr),
                )
        return self._physical_rect(self.screen_rect_global())

    def screen_rect(self) -> QRect:
        geo = self.chassis.geometry_data
        return geo.screen.translated(self.chassis.pos())

    def screen_rect_global(self) -> QRect:
        return QRect(self.mapToGlobal(self.screen_rect().topLeft()), self.screen_rect().size())

    def _start_scrcpy(self) -> None:
        if self._closing or self.mock:
            return
        rect = self._scrcpy_target_rect()
        max_size, max_fps, bit_rate, audio = stream_profile(
            self.serial,
            self.settings.max_size,
            self.settings.max_fps,
            self.settings.bit_rate,
            self.settings.audio,
        )
        options = ScrcpyOptions(
            serial=self.serial,
            window_title=f"PhoneShell-{self.serial}",
            width=rect.width(),
            height=rect.height(),
            x=rect.x(),
            y=rect.y(),
            max_size=max_size,
            max_fps=max_fps,
            bit_rate=bit_rate,
            audio=audio,
            always_on_top=False,
        )
        self.runner = ScrcpyRunner(options)
        try:
            self.runner.start()
        except OSError as exc:
            self._set_status(f"启动失败：{exc}", timeout=0)
            return
        self._was_running = True
        self._scrcpy_fullscreen = False
        self._set_status("正在连接画面")
        self._attach_attempts = 0
        QTimer.singleShot(250, self._attach_scrcpy)

    def _restart_scrcpy(self) -> None:
        if self.mock or self._closing:
            return
        self._release_scrcpy()
        self.scrcpy_hwnd = None
        self._was_running = False
        if self.runner is not None:
            self.runner.stop()
            self.runner = None
        QTimer.singleShot(150, self._start_scrcpy)

    def _attach_scrcpy(self) -> None:
        if self.mock or self.runner is None or self._closing:
            return
        if not self.runner.running():
            detail = self.runner.last_error()
            msg = f"scrcpy 已退出：{detail}" if detail else "scrcpy 已退出"
            self._set_status(msg, timeout=0)
            return
        pid = self.runner.process.pid if self.runner.process else None
        hwnd = wm.find_window(f"PhoneShell-{self.serial}", pid=pid)
        if not hwnd:
            # 某些 Python/启动器会把窗口放到子进程里，按标题兜底查找。
            hwnd = wm.find_window(f"PhoneShell-{self.serial}")
        if not hwnd:
            self._attach_attempts += 1
            if self._attach_attempts < 40:
                QTimer.singleShot(250, self._attach_scrcpy)
            else:
                detail = self.runner.last_error()
                msg = f"未找到投屏窗口：{detail}" if detail else "未找到投屏窗口"
                self._set_status(msg, timeout=0)
            return

        handle_changed = hwnd != self.scrcpy_hwnd
        self.scrcpy_hwnd = hwnd
        rect = self._scrcpy_target_rect()
        wm.move_window(hwnd, rect.x(), rect.y(), rect.width(), rect.height())

        if handle_changed:
            self._adopt_scrcpy(hwnd)
            wm.raise_above(int(self.winId()), hwnd)
            self._apply_mask()

        self._base_status = "无线已连接" if is_wireless_serial(self.serial) else "已连接"
        self._set_status(self._base_status, timeout=0)

    def _adopt_scrcpy(self, hwnd: int) -> None:
        if os.name == "nt":
            try:
                wm.set_owner(int(self.winId()), hwnd)
            except Exception:
                pass
            return
        try:
            if self.foreign_window is None or int(self.foreign_window.winId()) != hwnd:
                self.foreign_window = QWindow.fromWinId(hwnd)
            if self.foreign_window is not None and self.windowHandle() is not None:
                self.windowHandle().setTransientParent(self.foreign_window)
        except Exception:
            self.foreign_window = None

    def _release_scrcpy(self) -> None:
        if os.name == "nt":
            try:
                wm.set_owner(int(self.winId()), 0)
            except Exception:
                pass
            return
        try:
            if self.windowHandle() is not None:
                self.windowHandle().setTransientParent(None)
        except Exception:
            pass

    def _is_scrcpy_fullscreen(self, current: tuple[int, int, int, int]) -> bool:
        """检测 scrcpy 是否处于 F11 / Ctrl+F 全屏状态。"""
        if self.scrcpy_hwnd:
            mon = wm.monitor_rect(self.scrcpy_hwnd)
            if mon is not None:
                return (
                    abs(current[0] - mon[0]) <= 8
                    and abs(current[1] - mon[1]) <= 8
                    and current[2] >= mon[2] - 8
                    and current[3] >= mon[3] - 8
                )
        for screen in QGuiApplication.screens():
            geo = screen.geometry()
            dpr = screen.devicePixelRatio() or 1.0
            mw = round(geo.width() * dpr)
            mh = round(geo.height() * dpr)
            if current[2] >= mw - 8 and current[3] >= mh - 8:
                return True
        return False

    def _sync(self) -> None:
        if self.mock or self._closing:
            return
        if self.runner is None:
            return
        if not self.runner.running():
            if self._was_running:
                self._was_running = False
                detail = self.runner.last_error()
                status = f"连接已断开：{detail}" if detail else "连接已断开"
                self._base_status = status
                self._set_status(status, timeout=0)
                if self._scrcpy_fullscreen:
                    self._scrcpy_fullscreen = False
                    self.show()
                QTimer.singleShot(2500, self.close)
            return
        if not self.scrcpy_hwnd or not wm.is_window(self.scrcpy_hwnd):
            self._attach_attempts = 0
            self._attach_scrcpy()
            return
        if self._dragging:
            return
        current = wm.window_rect(self.scrcpy_hwnd)
        if current is not None and self._is_scrcpy_fullscreen(current):
            if not self._scrcpy_fullscreen:
                self._scrcpy_fullscreen = True
                self._release_scrcpy()
                self.hide()
            return
        if self._scrcpy_fullscreen:
            self._scrcpy_fullscreen = False
            self.show()
            target = self._scrcpy_target_rect()
            wm.move_window(self.scrcpy_hwnd, target.x(), target.y(), target.width(), target.height())
            self._adopt_scrcpy(self.scrcpy_hwnd)
            wm.raise_above(int(self.winId()), self.scrcpy_hwnd)
            self._apply_mask()
            return

        target = self._scrcpy_target_rect()
        if (
            current is None
            or abs(current[0] - target.x()) > 4
            or abs(current[1] - target.y()) > 4
            or abs(current[2] - target.width()) > 4
            or abs(current[3] - target.height()) > 4
        ):
            wm.move_window(self.scrcpy_hwnd, target.x(), target.y(), target.width(), target.height())
        # 不再每 200ms 重排 Z 序：机壳已经是 scrcpy 的 owner，系统会维持“机壳在上”。
        # 频繁 SetWindowPos 会让 DWM 反复重组窗口，是卡顿的主要来源之一。

    # ------------------------------------------------------------------ 拖动
    def _begin_drag(self) -> None:
        if self._dragging:
            return
        self._dragging = True
        cursor = self.cursor().pos()
        self._drag_offset = cursor - self.pos()
        if self.mock:
            self._apply_mask(include_hole=False)
            return

        self._release_scrcpy()
        rect = self.screen_rect_global()
        screen = QGuiApplication.screenAt(rect.center()) or QGuiApplication.primaryScreen()
        pixmap = QPixmap()
        if screen is not None:
            origin = screen.geometry().topLeft()
            pixmap = screen.grabWindow(
                0,
                rect.x() - origin.x(),
                rect.y() - origin.y(),
                rect.width(),
                rect.height(),
            )
        self._drag_static = pixmap if not pixmap.isNull() else None
        self.chassis.set_static_pixmap(self._drag_static)
        if self.scrcpy_hwnd:
            self._park_scrcpy()
        self._apply_mask(include_hole=False)

    def _drag_move(self, global_pos: QPoint) -> None:
        if not self._dragging:
            return
        self.move(global_pos - self._drag_offset)

    def _end_drag(self) -> None:
        if not self._dragging:
            return
        self._dragging = False
        if self.mock:
            self._apply_mask()
            return
        if self.scrcpy_hwnd:
            rect = self._scrcpy_target_rect()
            wm.move_window(self.scrcpy_hwnd, rect.x(), rect.y(), rect.width(), rect.height())
            self._adopt_scrcpy(self.scrcpy_hwnd)
            wm.raise_above(int(self.winId()), self.scrcpy_hwnd)
        self.chassis.set_static_pixmap(None)
        self._drag_static = None
        self._apply_mask()

    def _park_scrcpy(self) -> None:
        if not self.scrcpy_hwnd:
            return
        rect = self._scrcpy_target_rect()
        wm.move_window(self.scrcpy_hwnd, PARK_POSITION, PARK_POSITION, rect.width(), rect.height())

    def moveEvent(self, event) -> None:  # noqa: N802
        super().moveEvent(event)
        if not self._dragging and not self._scrcpy_fullscreen and not self.mock and self.scrcpy_hwnd:
            rect = self._scrcpy_target_rect()
            wm.move_window(self.scrcpy_hwnd, rect.x(), rect.y(), rect.width(), rect.height())

    # ------------------------------------------------------------------ 操作
    def set_scale(self, scale: float) -> None:
        self.chassis.set_scale(scale)
        self.titlebar.set_scale(self.chassis.scale)
        self.settings.scale = self.chassis.scale
        self.settings.save()
        self._relayout()
        if not self.mock and self.scrcpy_hwnd and not self._scrcpy_fullscreen:
            rect = self._scrcpy_target_rect()
            wm.move_window(self.scrcpy_hwnd, rect.x(), rect.y(), rect.width(), rect.height())

    def _set_quality(self, max_size: int, bit_rate: str) -> None:
        self.settings.max_size = max_size
        self.settings.bit_rate = bit_rate
        self.settings.save()
        self.titlebar.set_quality(max_size, bit_rate)
        if self.mock:
            self._set_status(f"画质已设为 {max_size} · {bit_rate}")
            return
        if is_wireless_serial(self.serial):
            self._set_status("已保存有线画质（无线保持低延迟档）")
            return
        self._set_status(f"切换画质：{max_size} · {bit_rate}")
        self._restart_scrcpy()

    def _set_color(self, key: str) -> None:
        self.chassis.set_color(key)
        self.settings.color = key
        self.settings.save()

    def _apply_rotation_ui(self, rotation: int) -> None:
        if rotation % 4 == self.chassis.rotation:
            return
        self.chassis.set_rotation(rotation)
        self._relayout()
        if not self.mock and self.scrcpy_hwnd and not self._scrcpy_fullscreen:
            rect = self._scrcpy_target_rect()
            wm.move_window(self.scrcpy_hwnd, rect.x(), rect.y(), rect.width(), rect.height())

    def _poll_orientation(self) -> None:
        """双向横竖屏联动：手机进入横屏游戏/全屏视频时自动旋转机壳。"""
        if (
            self.mock
            or self._closing
            or self._dragging
            or self._scrcpy_fullscreen
            or self._rotation_busy
            or self._orientation_polling
            or not self.scrcpy_hwnd
        ):
            return
        self._orientation_polling = True

        def query() -> int:
            return self.adb.rotation(self.serial)

        def done(rotation: int) -> None:
            self._orientation_polling = False
            if self._closing or self._dragging or self._scrcpy_fullscreen:
                return
            if rotation % 4 != self.chassis.rotation:
                self._apply_rotation_ui(rotation)

        def fail(_exc: Exception) -> None:
            self._orientation_polling = False

        run_in_background(query, on_result=done, on_error=fail, parent=self)

    def _rotate(self) -> None:
        if self._rotation_busy:
            return
        current = self.chassis.rotation
        target = 1 if current % 2 == 0 else 0
        if self.mock:
            self._apply_rotation_ui(target)
            self._set_status("已旋转")
            return
        self._rotation_busy = True
        self._set_status("正在旋转…")

        def task() -> int:
            if self._original_accel_rotation is None:
                self._original_accel_rotation = self.adb.get_auto_rotation(self.serial)
            self.adb.set_rotation(self.serial, target)
            return target

        def done(new_rotation: int) -> None:
            self._rotation_busy = False
            if self._closing:
                return
            self._apply_rotation_ui(new_rotation)
            self._set_status("已旋转")
            QTimer.singleShot(1200, self._after_rotate)

        def fail(exc: Exception) -> None:
            self._rotation_busy = False
            if not self._closing:
                self._set_status(f"旋转失败：{exc}")

        run_in_background(task, on_result=done, on_error=fail, parent=self)

    def _after_rotate(self) -> None:
        if self.mock or self._closing:
            return

        def query() -> tuple[tuple[int, int] | None, int | None]:
            try:
                return self.adb.size(self.serial), self.adb.rotation(self.serial)
            except AdbError:
                return None, None

        def done(result: tuple[tuple[int, int] | None, int | None]) -> None:
            if self._closing:
                return
            size, rotation = result
            if size is not None:
                skin = dict(self.chassis.skin)
                skin["screen"] = dict(skin["screen"])
                skin["screen"]["width"], skin["screen"]["height"] = size
                self.chassis.skin = skin
            if rotation is not None:
                self.chassis.set_rotation(rotation)
            self._relayout()
            self._attach_attempts = 0
            if not self.scrcpy_hwnd or not wm.is_window(self.scrcpy_hwnd):
                self._attach_scrcpy()
            elif self.scrcpy_hwnd and not self._scrcpy_fullscreen:
                rect = self._scrcpy_target_rect()
                wm.move_window(self.scrcpy_hwnd, rect.x(), rect.y(), rect.width(), rect.height())

        run_in_background(query, on_result=done, parent=self)

    def _on_hardware_key(self, key: str) -> None:
        label = KEY_TOOLTIPS.get(key, key)
        if self.mock:
            self._set_status(f"Mock：已触发 {label}")
            return
        keycode = HARDWARE_KEYCODES.get(key)
        if keycode is None:
            return

        def task() -> None:
            self.adb.keyevent(self.serial, keycode)

        def fail(exc: Exception) -> None:
            if not self._closing:
                self._set_status(f"{label}失败：{exc}")

        run_in_background(task, on_error=fail, parent=self)

    def _screenshot(self) -> None:
        if self.mock:
            self._set_status("Mock 模式不支持截图")
            return
        if self._screenshot_busy:
            return
        self._screenshot_busy = True
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_serial = "".join(ch for ch in self.serial if ch.isalnum() or ch in "-_") or "device"
        target = output_dir() / f"{safe_serial}_{stamp}.png"
        self._set_status("正在截图…", timeout=0)

        def task():
            return self.adb.screenshot(self.serial, target)

        def done(saved) -> None:
            self._screenshot_busy = False
            if not self._closing:
                self._set_status(f"截图已保存：{saved.name}")

        def fail(exc: Exception) -> None:
            self._screenshot_busy = False
            if not self._closing:
                self._set_status(f"截图失败：{exc}")

        run_in_background(task, on_result=done, on_error=fail, parent=self)

    def _toggle_record(self, checked: bool) -> None:
        if self.mock:
            self.titlebar.set_recording(False)
            self._set_status("Mock 模式不支持录屏")
            return
        if self._recording_busy:
            self.titlebar.set_recording(not checked)
            return
        self._recording_busy = True
        if checked:
            if self.recorder is None:
                max_size, max_fps, bit_rate, _audio = stream_profile(
                    self.serial,
                    self.settings.max_size,
                    self.settings.max_fps,
                    self.settings.bit_rate,
                    self.settings.audio,
                )
                self.recorder = Recorder(
                    self.serial,
                    max_size=max_size,
                    max_fps=max_fps,
                    bit_rate=bit_rate,
                )
            recorder = self.recorder
            self._set_status("正在启动录屏…", timeout=0)

            def start_task():
                return recorder.start()

            def start_done(target) -> None:
                self._recording_busy = False
                if self._closing:
                    return
                if target is None:
                    self.titlebar.set_recording(False)
                    err = recorder.last_error
                    self._set_status(f"录屏启动失败：{err}" if err else "录屏启动失败")
                else:
                    self._set_status(f"录屏中：{target.name}", timeout=0)

            def start_fail(exc: Exception) -> None:
                self._recording_busy = False
                if not self._closing:
                    self.titlebar.set_recording(False)
                    self._set_status(f"录屏启动失败：{exc}")

            run_in_background(start_task, on_result=start_done, on_error=start_fail, parent=self)
            return

        recorder = self.recorder
        if recorder is None:
            self._recording_busy = False
            self.titlebar.set_recording(False)
            return
        self._set_status("正在保存录屏…", timeout=0)

        def stop_task():
            return recorder.stop()

        def stop_done(target) -> None:
            self._recording_busy = False
            self.titlebar.set_recording(False)
            if self._closing:
                return
            if target is None:
                self._set_status("录屏已停止（文件为空）")
            else:
                self._set_status(f"录屏已保存：{target.name}")

        run_in_background(stop_task, on_result=stop_done, on_error=lambda _e: stop_done(None), parent=self)

    def _toggle_pin(self, checked: bool) -> None:
        self.settings.always_on_top = checked
        self.settings.save()
        self.setWindowFlag(Qt.WindowStaysOnTopHint, checked)
        self.show()
        if self.scrcpy_hwnd and not self._scrcpy_fullscreen:
            self._adopt_scrcpy(self.scrcpy_hwnd)
        self._apply_mask()
        if self.scrcpy_hwnd and not self._scrcpy_fullscreen:
            wm.raise_above(int(self.winId()), self.scrcpy_hwnd)

    def _fit_to_screen(self) -> None:
        screen = QGuiApplication.screenAt(self.geometry().center()) or QGuiApplication.primaryScreen()
        if screen is None:
            return
        available = screen.availableGeometry()
        if self._fit_scale is None:
            self._fit_scale = self.chassis.scale
            target_height = available.height() * 0.88
            base = self.chassis.geometry_data.outer.height() / max(0.001, self.chassis.scale)
            scale = target_height / max(1.0, base)
            self.set_scale(max(0.2, min(0.8, scale)))
            self.move(
                available.center().x() - self.width() // 2,
                available.center().y() - self.height() // 2,
            )
        else:
            self.set_scale(self._fit_scale)
            self._fit_scale = None
            self._center_on_screen()
        self._apply_mask()

    # ------------------------------------------------------------------ 状态
    def _set_status(self, text: str, timeout: int = 4500) -> None:
        self.titlebar.set_device(self.device.display_name, text)
        if timeout > 0:
            QTimer.singleShot(timeout, self._reset_status)

    def _reset_status(self) -> None:
        if not self._closing:
            self.titlebar.set_device(self.device.display_name, self._base_status)

    # ------------------------------------------------------------------ 关闭
    def closeEvent(self, event) -> None:  # noqa: N802
        self._closing = True
        self._sync_timer.stop()
        self._orientation_timer.stop()
        if self._original_accel_rotation is not None and not self.mock:
            restore_val = self._original_accel_rotation
            self._original_accel_rotation = None
            threading.Thread(
                target=self._restore_auto_rotation_bg,
                args=(self.adb, self.serial, restore_val),
                daemon=True,
            ).start()
        if self.recorder is not None:
            self.recorder.stop()
        if self.runner is not None:
            self.runner.stop()
        self.closed.emit(self.serial)
        super().closeEvent(event)

    @staticmethod
    def _restore_auto_rotation_bg(adb: Adb, serial: str, value: int) -> None:
        try:
            adb.set_auto_rotation(serial, value)
        except Exception:
            pass
