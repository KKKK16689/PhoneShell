"""无线连接对话框与通用提示。"""

from __future__ import annotations

from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from app.ui.theme import APP_STYLESHEET


class WirelessDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("无线连接")
        self.setModal(True)
        self.setMinimumWidth(420)
        self.setStyleSheet(APP_STYLESHEET)
        self.action = ""

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 16)
        layout.setSpacing(12)

        title = QLabel("通过 Wi-Fi 连接安卓设备")
        title.setProperty("role", "title")
        layout.addWidget(title)

        hint = QLabel(
            "Android 11 及以上：在「开发者选项 → 无线调试」中配对，填入配对端口和 6 位配对码。\n"
            "Android 10 及以下：先用 USB 连接并开启 tcpip 5555，再填 IP 和 5555 端口。"
        )
        hint.setProperty("role", "muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        form.setSpacing(10)
        self.host = QLineEdit()
        self.host.setPlaceholderText("例如 192.168.1.23")
        self.port = QLineEdit("5555")
        self.pair_port = QLineEdit()
        self.pair_port.setPlaceholderText("可选，例如 37123")
        self.code = QLineEdit()
        self.code.setPlaceholderText("可选，6 位配对码")
        form.addRow("设备 IP", self.host)
        form.addRow("连接端口", self.port)
        form.addRow("配对端口", self.pair_port)
        form.addRow("配对码", self.code)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("取消")
        cancel.clicked.connect(self.reject)
        pair = QPushButton("配对并连接")
        pair.setProperty("accent", True)
        pair.clicked.connect(self._pair_connect)
        connect = QPushButton("仅连接")
        connect.clicked.connect(self._connect)
        buttons.addWidget(cancel)
        buttons.addWidget(connect)
        buttons.addWidget(pair)
        layout.addLayout(buttons)

    def _connect(self) -> None:
        if not self.host.text().strip():
            self.host.setFocus()
            return
        self.action = "connect"
        self.accept()

    def _pair_connect(self) -> None:
        if not self.host.text().strip() or not self.code.text().strip():
            self.host.setFocus()
            return
        self.action = "pair_connect"
        self.accept()

    def values(self) -> dict[str, str]:
        return {
            "host": self.host.text().strip(),
            "port": self.port.text().strip() or "5555",
            "pair_port": self.pair_port.text().strip(),
            "code": self.code.text().strip(),
            "action": self.action,
        }


def show_error(parent, title: str, message: str) -> None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Critical)
    box.setWindowTitle(title)
    box.setText(message)
    box.setStyleSheet(APP_STYLESHEET)
    box.exec()


def show_info(parent, title: str, message: str) -> None:
    box = QMessageBox(parent)
    box.setIcon(QMessageBox.Information)
    box.setWindowTitle(title)
    box.setText(message)
    box.setStyleSheet(APP_STYLESHEET)
    box.exec()
