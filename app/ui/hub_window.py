"""设备 Hub：发现、连接、打开手机壳窗口。"""

from __future__ import annotations

import os
import threading
import time

from PySide6.QtCore import QObject, QPoint, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.core import bluetooth
from app.core.adb import Adb, AdbError, Device
from app.core.bluetooth import normalize_name, parse_mdns_endpoints, select_endpoint, split_endpoint
from app.core.settings import Settings
from app.core.workers import run_in_background
from app.mock.fake_device import mock_device
from app.ui.dialogs import WirelessDialog, show_error, show_info
from app.ui.phone_window import PhoneWindow
from app.ui.theme import APP_STYLESHEET, MUTED


class _BluetoothSignals(QObject):
    done = Signal(bool, str, str)


def _bluetooth_connect_worker(
    adb: Adb,
    endpoints: list[str],
    phone_name: str,
    signals: _BluetoothSignals,
) -> None:
    """后台线程：尝试历史地址与 mDNS 发现的无线调试端口，并精确校验目标上线。"""
    candidates = [endpoint for endpoint in endpoints if endpoint]
    seen = set(candidates)
    try:
        # 若没有历史地址，首轮直接先做一次 mDNS 发现（适配 Android 11+ 动态无线端口）。
        if not candidates:
            for endpoint in parse_mdns_endpoints(adb.mdns_services()):
                if endpoint not in seen:
                    seen.add(endpoint)
                    candidates.append(endpoint)

        for round_index in range(2):
            for endpoint in list(candidates)[:6]:
                parsed = split_endpoint(endpoint)
                if parsed is None:
                    continue
                try:
                    adb.connect(*parsed)
                except AdbError:
                    continue
                time.sleep(0.9)
                try:
                    devices = adb.devices()
                except AdbError:
                    devices = []
                matched = any(
                    device.online
                    and (
                        device.serial == endpoint
                        or (
                            ":" in device.serial
                            and phone_name
                            and (
                                bluetooth.name_matches(phone_name, device.model)
                                or bluetooth.name_matches(phone_name, device.display_name)
                            )
                        )
                    )
                    for device in devices
                )
                if matched:
                    signals.done.emit(True, endpoint, "")
                    return
            if round_index == 0:
                for endpoint in parse_mdns_endpoints(adb.mdns_services()):
                    if endpoint not in seen:
                        seen.add(endpoint)
                        candidates.append(endpoint)
                if not candidates:
                    break
        signals.done.emit(False, "", "未找到可用的无线调试地址")
    except Exception:
        signals.done.emit(False, "", "自动重连异常")


class HubWindow(QWidget):
    def __init__(self, adb: Adb, settings: Settings, allow_mock: bool = True) -> None:
        super().__init__()
        self.adb = adb
        self.settings = settings
        self.allow_mock = allow_mock
        self.devices: list[Device] = []
        self.windows: dict[str, PhoneWindow] = {}
        self._cascade = 0
        self._refreshing = False
        self._wireless_busy = False
        self._bt_connecting = False
        self._bt_last_attempt = 0.0
        self._bt_thread: threading.Thread | None = None
        self._bt_signals: _BluetoothSignals | None = None

        self.setWindowTitle("PhoneShell")
        self.setObjectName("HubRoot")
        self.setMinimumSize(640, 560)
        self.resize(680, 600)
        self.setStyleSheet(APP_STYLESHEET)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 22, 24, 18)
        root.setSpacing(14)

        title = QLabel("PhoneShell")
        title.setProperty("role", "title")
        root.addWidget(title)
        subtitle = QLabel("把安卓手机装进 iQOO Neo 10 Pro+ 的手机壳里")
        subtitle.setProperty("role", "muted")
        root.addWidget(subtitle)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.refresh_button = QPushButton("刷新设备")
        self.refresh_button.clicked.connect(self.refresh)
        self.wireless_button = QPushButton("无线连接")
        self.wireless_button.clicked.connect(self._wireless)
        self.open_button = QPushButton("打开设备")
        self.open_button.setProperty("accent", True)
        self.open_button.clicked.connect(self._open_selected)
        self.mock_button = QPushButton("Mock 预览")
        self.mock_button.clicked.connect(self._open_mock)
        toolbar.addWidget(self.refresh_button)
        toolbar.addWidget(self.wireless_button)
        toolbar.addStretch(1)
        if allow_mock:
            toolbar.addWidget(self.mock_button)
        toolbar.addWidget(self.open_button)
        root.addLayout(toolbar)

        self.list = QListWidget()
        self.list.setWordWrap(True)
        self.list.setSpacing(2)
        self.list.itemDoubleClicked.connect(lambda _item: self._open_selected())
        root.addWidget(self.list, 1)

        self.status = QLabel("正在检测设备…")
        self.status.setProperty("role", "muted")
        root.addWidget(self.status)

        bluetooth_row = QHBoxLayout()
        bluetooth_row.setSpacing(8)
        self.bluetooth_check = QCheckBox("蓝牙在线时自动重连 Wi-Fi")
        self.bluetooth_check.setChecked(self.settings.bluetooth_auto_connect)
        self.bluetooth_check.toggled.connect(self._toggle_bluetooth)
        bluetooth_row.addWidget(self.bluetooth_check)
        bluetooth_row.addStretch(1)
        self.bluetooth_settings_button: QPushButton | None = None
        if os.name == "nt":
            self.bluetooth_settings_button = QPushButton("蓝牙设置")
            self.bluetooth_settings_button.clicked.connect(self._open_bluetooth_settings)
            bluetooth_row.addWidget(self.bluetooth_settings_button)
        root.addLayout(bluetooth_row)

        self.bluetooth_status = QLabel("蓝牙自动重连已开启，等待检测…")
        self.bluetooth_status.setProperty("role", "muted")
        self.bluetooth_status.setWordWrap(True)
        self.bluetooth_status.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(self.bluetooth_status)

        help_text = QLabel(
            "首次连接：手机开启「开发者选项 → USB 调试」，数据线连接后在手机上点「允许」。\n"
            "iQOO / OriginOS 还需要开启「USB 调试（安全设置）」，否则只能看画面、不能点击控制。\n"
            "蓝牙只用来检测手机是否在附近；投屏画面仍然走 USB 或 Wi-Fi。"
        )
        help_text.setProperty("role", "muted")
        help_text.setWordWrap(True)
        help_text.setStyleSheet(f"color: {MUTED}; font-size: 12px;")
        root.addWidget(help_text)

        QTimer.singleShot(100, self.refresh)
        QTimer.singleShot(900, self._auto_open_last)
        self._bt_timer = QTimer(self)
        self._bt_timer.setInterval(5000)
        self._bt_timer.timeout.connect(self._poll_bluetooth)
        self._bt_timer.start()
        QTimer.singleShot(1200, self._poll_bluetooth)

    # ------------------------------------------------------------------ 设备列表
    def refresh(self) -> None:
        if self._refreshing:
            return
        self._refreshing = True
        self.refresh_button.setEnabled(False)
        selected = self._selected_serial()
        self.status.setText("正在刷新设备…")

        def task() -> list[Device]:
            return self.adb.devices()

        def done(devices: list[Device]) -> None:
            self._refreshing = False
            self.refresh_button.setEnabled(True)
            self._apply_devices(devices, selected)

        def fail(exc: Exception) -> None:
            self._refreshing = False
            self.refresh_button.setEnabled(True)
            self.devices = []
            self.list.clear()
            item = QListWidgetItem("未找到 adb，可先用「Mock 预览」查看外壳")
            item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)
            self.status.setText(str(exc))

        run_in_background(task, on_result=done, on_error=fail, parent=self)

    def _apply_devices(self, devices: list[Device], selected: str) -> None:
        self.devices = [device for device in devices if device.state in ("device", "unauthorized", "offline")]
        self.list.clear()
        if not self.devices:
            item = QListWidgetItem("未检测到设备，请连接数据线或使用无线连接")
            item.setFlags(Qt.NoItemFlags)
            self.list.addItem(item)
            self.status.setText("未检测到设备")
            return

        for device in self.devices:
            suffix = {
                "device": "已连接",
                "unauthorized": "未授权 · 请在手机上允许",
                "offline": "离线",
            }.get(device.state, device.state)
            item = QListWidgetItem(f"{device.display_name}\n{device.serial}   ·   {suffix}")
            item.setData(Qt.UserRole, device)
            item.setSizeHint(QSize(0, 66))
            self.list.addItem(item)
            if selected and device.serial == selected:
                self.list.setCurrentItem(item)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self._remember_wireless_endpoints()
        self.status.setText(f"发现 {len(self.devices)} 台设备")

    def _selected_serial(self) -> str:
        item = self.list.currentItem()
        if item is None:
            return ""
        device = item.data(Qt.UserRole)
        return device.serial if isinstance(device, Device) else ""

    def _selected_device(self) -> Device | None:
        item = self.list.currentItem()
        if item is None:
            return None
        device = item.data(Qt.UserRole)
        return device if isinstance(device, Device) else None

    # ------------------------------------------------------------------ 打开
    def _open_selected(self) -> None:
        device = self._selected_device()
        if device is None:
            self.status.setText("请先选择一台设备")
            return
        if not device.online:
            show_error(self, "设备不可用", "设备尚未授权或已离线，请先在手机上允许 USB 调试。")
            return
        self._open_device(device)

    def _open_mock(self) -> None:
        self._open_device(mock_device(), mock=True)

    def _open_device(self, device: Device, mock: bool = False) -> None:
        if device.serial in self.windows:
            window = self.windows[device.serial]
            window.show()
            window.raise_()
            window.activateWindow()
            return

        offset = self._cascade * 36
        self._cascade = (self._cascade + 1) % 6
        position = self.mapToGlobal(QPoint(70 + offset, 60 + offset))
        window = PhoneWindow(
            device=device,
            settings=self.settings,
            adb=self.adb,
            mock=mock,
            position=position,
        )
        window.closed.connect(self._on_window_closed)
        self.windows[device.serial] = window
        window.show()
        if not mock:
            self.settings.last_serial = device.serial
            self.settings.save()

    def _on_window_closed(self, serial: str) -> None:
        self.windows.pop(serial, None)

    def _auto_open_last(self) -> None:
        if not self.settings.auto_open_last or not self.settings.last_serial:
            return
        self.open_serial(self.settings.last_serial)

    def open_serial(self, serial: str) -> bool:
        for device in self.devices:
            if device.serial == serial and device.online:
                self._open_device(device)
                return True
        return False

    # ------------------------------------------------------------------ 无线
    def _wireless(self) -> None:
        if self._wireless_busy:
            return
        dialog = WirelessDialog(self)
        if dialog.exec() != WirelessDialog.Accepted:
            return
        values = dialog.values()
        host = values["host"]
        try:
            port = int(values["port"])
            pair_port = int(values["pair_port"]) if values["action"] == "pair_connect" and values["pair_port"] else None
        except ValueError:
            show_error(self, "无线连接失败", "端口号必须为数字。")
            return
        if values["action"] == "pair_connect" and pair_port is None:
            show_error(self, "无线连接失败", "请填写手机上「无线调试」显示的配对端口。")
            return

        self._wireless_busy = True
        self.wireless_button.setEnabled(False)
        self.status.setText(f"正在连接 {host}:{port}…")

        def task() -> str:
            if values["action"] == "pair_connect" and pair_port is not None:
                self.adb.pair(host, pair_port, values["code"])
            return self.adb.connect(host, port)

        def done(message: str) -> None:
            self._wireless_busy = False
            self.wireless_button.setEnabled(True)
            self.settings.last_wireless_endpoint = f"{host}:{port}"
            self.settings.save()
            show_info(self, "无线连接", message or "连接成功，正在刷新设备列表。")
            QTimer.singleShot(500, self.refresh)

        def fail(exc: Exception) -> None:
            self._wireless_busy = False
            self.wireless_button.setEnabled(True)
            self.status.setText("无线连接失败")
            show_error(self, "无线连接失败", str(exc))

        run_in_background(task, on_result=done, on_error=fail, parent=self)

    # ------------------------------------------------------------------ 蓝牙辅助
    def _remember_wireless_endpoints(self) -> None:
        endpoints = dict(self.settings.wireless_endpoints)
        changed = False
        for device in self.devices:
            if not device.online or ":" not in device.serial:
                continue
            if device.model:
                key = normalize_name(device.model)
                if key and endpoints.get(key) != device.serial:
                    endpoints[key] = device.serial
                    changed = True
            if self.settings.last_wireless_endpoint != device.serial:
                self.settings.last_wireless_endpoint = device.serial
                changed = True
            if device.model and self.settings.last_wireless_model != device.model:
                self.settings.last_wireless_model = device.model
                changed = True
        if changed:
            self.settings.wireless_endpoints = endpoints
            self.settings.save()

    def _toggle_bluetooth(self, checked: bool) -> None:
        self.settings.bluetooth_auto_connect = checked
        self.settings.save()
        self._poll_bluetooth()

    def _open_bluetooth_settings(self) -> None:
        QDesktopServices.openUrl(QUrl("ms-settings:bluetooth"))

    def _known_bluetooth_keywords(self) -> list[str]:
        values: list[str] = []
        if self.settings.last_wireless_model:
            values.append(self.settings.last_wireless_model)
        values.extend(self.settings.wireless_endpoints.keys())
        for device in self.devices:
            if device.online and device.model:
                values.append(device.model)
        return [value for value in values if value]

    def _phone_already_online(self, phone_name: str) -> bool:
        for device in self.devices:
            if not device.online:
                continue
            if bluetooth.name_matches(phone_name, device.model) or bluetooth.name_matches(
                phone_name, device.display_name
            ):
                return True
        return False

    def _poll_bluetooth(self) -> None:
        if self._bt_connecting:
            return
        if not self.settings.bluetooth_auto_connect:
            self.bluetooth_status.setText("蓝牙自动重连已关闭")
            return
        if not bluetooth.available():
            self.bluetooth_status.setText("蓝牙不可用：系统没有可用的蓝牙 API")
            return
        if not bluetooth.radio_on():
            self.bluetooth_status.setText("蓝牙已关闭 · 在系统设置中打开蓝牙后会自动检测")
            return
        try:
            devices = bluetooth.connected_devices()
        except Exception:
            devices = []
        if not devices:
            self.bluetooth_status.setText("蓝牙已开启 · 未检测到已连接的手机")
            return
        phone = bluetooth.match_phone(devices, self._known_bluetooth_keywords())
        if phone is None:
            names = "、".join(device.name for device in devices[:2])
            self.bluetooth_status.setText(f"蓝牙已连接：{names}（未匹配到手机）")
            return
        if self._phone_already_online(phone.name):
            self.bluetooth_status.setText(f"蓝牙：{phone.name} 已连接，设备已在线")
            return
        endpoint = select_endpoint(
            self.settings.wireless_endpoints,
            self.settings.last_wireless_endpoint,
            phone.name,
        )
        now = time.monotonic()
        if now - self._bt_last_attempt < 30:
            return
        self._bt_last_attempt = now
        self._start_bluetooth_connect(endpoint, phone.name)

    def _start_bluetooth_connect(self, endpoint: str, phone_name: str = "") -> None:
        self._bt_connecting = True
        if endpoint:
            self.bluetooth_status.setText(f"正在通过 {endpoint} 自动重连…")
        else:
            self.bluetooth_status.setText("蓝牙在线 · 正在通过局域网 mDNS 自动发现手机…")
        self._bt_signals = _BluetoothSignals()
        self._bt_signals.done.connect(self._on_bluetooth_connect_done, Qt.QueuedConnection)
        self._bt_thread = threading.Thread(
            target=_bluetooth_connect_worker,
            args=(self.adb, [endpoint] if endpoint else [], phone_name, self._bt_signals),
            daemon=True,
        )
        self._bt_thread.start()

    def _on_bluetooth_connect_done(self, ok: bool, endpoint: str, _message: str) -> None:
        self._bt_connecting = False
        if not ok:
            self.bluetooth_status.setText("蓝牙在线，自动重连失败 · 可手动无线连接一次更新地址")
            return
        self.settings.last_wireless_endpoint = endpoint
        self.settings.save()
        self.refresh()
        self.bluetooth_status.setText(f"已通过 {endpoint} 自动重连")
        if self.settings.auto_open_last:
            QTimer.singleShot(150, lambda: self.open_serial(endpoint))

    # ------------------------------------------------------------------ 关闭
    def closeEvent(self, event) -> None:  # noqa: N802
        self._bt_timer.stop()
        for window in list(self.windows.values()):
            window.close()
        self.windows.clear()
        super().closeEvent(event)
        QApplication.instance().quit()
