"""手机壳窗口的自定义标题栏。"""

from __future__ import annotations

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QMenu, QWidget

from app.ui.theme import ACCENT, MUTED, TEXT


class IconButton(QWidget):
    clicked = Signal()
    toggled = Signal(bool)

    def __init__(self, kind: str, tooltip: str, checkable: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.kind = kind
        self.checkable = checkable
        self.checked = False
        self._hover = False
        self.setFixedSize(26, 26)
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover, True)

    def set_checked(self, checked: bool) -> None:
        if self.checked == checked:
            return
        self.checked = checked
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            if self.checkable:
                self.checked = not self.checked
                self.toggled.emit(self.checked)
            self.clicked.emit()
            self.update()
        super().mousePressEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        if self._hover:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 18))
            painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)

        color = QColor(TEXT)
        if self.checked:
            color = QColor(ACCENT)
        if self.kind == "close" and self._hover:
            color = QColor("#FF6B6B")
        if self.kind == "record" and self.checked:
            color = QColor("#FF5A5A")

        rect = QRectF(self.rect()).adjusted(6, 6, -6, -6)
        _draw_icon(painter, rect, self.kind, color, self.checked)
        painter.end()


class TitleBar(QWidget):
    pinToggled = Signal(bool)
    screenshotRequested = Signal()
    recordToggled = Signal(bool)
    rotateRequested = Signal()
    scaleSelected = Signal(float)
    qualitySelected = Signal(int, str)
    colorSelected = Signal(str)
    fullscreenRequested = Signal()
    closeRequested = Signal()
    dragStarted = Signal()
    dragMoved = Signal(QPoint)
    dragFinished = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedHeight(42)
        self.setMouseTracking(True)
        self._drag_origin: QPoint | None = None
        self._device_name = "iQOO Neo 10 Pro+"
        self._status = "正在准备"
        self._scale = 0.36
        self._max_size = 1920
        self._bit_rate = "12M"

        self.pin_button = IconButton("pin", "始终置顶", checkable=True, parent=self)
        self.shot_button = IconButton("camera", "截图", parent=self)
        self.record_button = IconButton("record", "录屏", checkable=True, parent=self)
        self.rotate_button = IconButton("rotate", "旋转", parent=self)
        self.scale_button = IconButton("scale", "缩放比例", parent=self)
        self.color_button = IconButton("palette", "外壳配色", parent=self)
        self.close_button = IconButton("close", "关闭", parent=self)

        self.pin_button.toggled.connect(self.pinToggled.emit)
        self.shot_button.clicked.connect(self.screenshotRequested.emit)
        self.record_button.toggled.connect(self.recordToggled.emit)
        self.rotate_button.clicked.connect(self.rotateRequested.emit)
        self.scale_button.clicked.connect(self._show_scale_menu)
        self.color_button.clicked.connect(self._show_color_menu)
        self.close_button.clicked.connect(self.closeRequested.emit)

        self._buttons = [
            self.pin_button,
            self.shot_button,
            self.record_button,
            self.rotate_button,
            self.scale_button,
            self.color_button,
            self.close_button,
        ]
        self._layout_buttons()

    # ------------------------------------------------------------------ 状态
    def set_device(self, name: str, status: str) -> None:
        self._device_name = name
        self._status = status
        self.update()

    def set_pin(self, checked: bool) -> None:
        self.pin_button.set_checked(checked)

    def set_recording(self, recording: bool) -> None:
        self.record_button.set_checked(recording)

    def set_scale(self, scale: float) -> None:
        self._scale = scale
        self.update()

    def set_quality(self, max_size: int, bit_rate: str) -> None:
        self._max_size = max_size
        self._bit_rate = bit_rate

    def _layout_buttons(self) -> None:
        x = self.width() - 8
        for button in reversed(self._buttons):
            x -= button.width() + 2
            button.move(x, (self.height() - button.height()) // 2)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._layout_buttons()
        super().resizeEvent(event)

    # ------------------------------------------------------------------ 菜单
    def _show_scale_menu(self) -> None:
        menu = _dark_menu(self)
        for label, value in [
            ("25%", 0.25),
            ("30%", 0.30),
            ("36%", 0.36),
            ("45%", 0.45),
            ("50%", 0.50),
            ("60%", 0.60),
        ]:
            action = menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(abs(self._scale - value) < 0.001)
            action.triggered.connect(lambda _checked=False, v=value: self.scaleSelected.emit(v))

        menu.addSeparator()
        quality_menu = _dark_menu(menu)
        quality_menu.setTitle("有线画质")
        for label, max_size, bit_rate in [
            ("超清 (1920 · 16M)", 1920, "16M"),
            ("高清 (1920 · 12M)", 1920, "12M"),
            ("均衡 (1440 · 8M)", 1440, "8M"),
            ("流畅 (1080 · 6M)", 1080, "6M"),
        ]:
            action = quality_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self._max_size == max_size and self._bit_rate == bit_rate)
            action.triggered.connect(
                lambda _checked=False, s=max_size, b=bit_rate: self.qualitySelected.emit(s, b)
            )
        menu.addMenu(quality_menu)
        menu.exec(self.scale_button.mapToGlobal(QPoint(0, self.scale_button.height() + 4)))

    def _show_color_menu(self) -> None:
        menu = _dark_menu(self)
        for key, label in [("dark", "疾影黑"), ("white", "驰光白"), ("pixel", "超级像素")]:
            action = menu.addAction(label)
            action.triggered.connect(lambda _checked=False, k=key: self.colorSelected.emit(k))
        menu.exec(self.color_button.mapToGlobal(QPoint(0, self.color_button.height() + 4)))

    # ------------------------------------------------------------------ 拖动
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            window = self.window()
            self._drag_origin = event.globalPosition().toPoint() - window.frameGeometry().topLeft()
            self.dragStarted.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None and event.buttons() & Qt.LeftButton:
            self.dragMoved.emit(event.globalPosition().toPoint())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._drag_origin is not None:
            self._drag_origin = None
            self.dragFinished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.fullscreenRequested.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 12, 12)

        gradient = QLinearGradient(0, 0, 0, self.height())
        gradient.setColorAt(0.00, QColor("#2B2E35"))
        gradient.setColorAt(0.12, QColor("#202329"))
        gradient.setColorAt(0.55, QColor("#14161A"))
        gradient.setColorAt(1.00, QColor("#0B0C0E"))
        painter.fillPath(path, gradient)

        painter.setClipping(False)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor(255, 255, 255, 26), 1.0))
        painter.drawPath(path)
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1.0))
        painter.drawLine(16, 1, max(17, self.width() - 16), 1)

        glow = QRadialGradient(QPointF(17, 14), 10)
        glow.setColorAt(0.0, QColor(50, 213, 131, 82))
        glow.setColorAt(1.0, QColor(50, 213, 131, 0))
        painter.setPen(Qt.NoPen)
        painter.setBrush(glow)
        painter.drawEllipse(QPointF(17, 14), 10, 10)
        painter.setBrush(QColor(ACCENT))
        painter.drawEllipse(QRectF(14, 11, 6, 6))

        buttons_width = sum(button.width() + 2 for button in self._buttons) + 8
        text_width = max(40, self.width() - buttons_width - 28 - 12)
        separator_x = self.width() - buttons_width - 8
        painter.setPen(QPen(QColor(255, 255, 255, 12), 1.0))
        painter.drawLine(separator_x, 9, separator_x, self.height() - 9)

        painter.setPen(QColor(TEXT))
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(13)
        font.setWeight(QFont.DemiBold)
        painter.setFont(font)
        name = painter.fontMetrics().elidedText(self._device_name, Qt.ElideRight, text_width)
        painter.drawText(QRectF(28, 3, text_width, 20), Qt.AlignVCenter, name)

        painter.setPen(QColor(MUTED))
        font.setPixelSize(10)
        font.setWeight(QFont.Normal)
        painter.setFont(font)
        status = painter.fontMetrics().elidedText(self._status, Qt.ElideRight, text_width)
        painter.drawText(QRectF(28, 21, text_width, 16), Qt.AlignVCenter, status)

        painter.setPen(QPen(QColor(0, 0, 0, 90), 1))
        painter.drawLine(0, self.height() - 1, self.width(), self.height() - 1)
        painter.end()


def _dark_menu(parent: QWidget) -> QMenu:
    menu = QMenu(parent)
    menu.setStyleSheet(
        """
        QMenu {
            background: #1B1C20;
            color: #EDEDEF;
            border: 1px solid rgba(255,255,255,0.10);
            border-radius: 8px;
            padding: 6px;
        }
        QMenu::item {
            padding: 6px 26px 6px 14px;
            border-radius: 6px;
        }
        QMenu::item:selected { background: rgba(255,255,255,0.08); }
        QMenu::indicator { width: 12px; }
        """
    )
    return menu


def _draw_icon(painter: QPainter, rect: QRectF, kind: str, color: QColor, checked: bool) -> None:
    pen = QPen(color)
    pen.setWidthF(1.6)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    painter.setPen(pen)
    painter.setBrush(Qt.NoBrush)
    cx, cy = rect.center().x(), rect.center().y()

    if kind == "pin":
        painter.drawEllipse(QRectF(cx - 4, cy - 6, 8, 8))
        painter.drawLine(cx, cy + 2, cx, cy + 7)
    elif kind == "camera":
        painter.drawRoundedRect(QRectF(rect.left() + 1, rect.top() + 3, rect.width() - 2, rect.height() - 6), 2, 2)
        painter.drawEllipse(QRectF(cx - 3, cy - 3, 6, 6))
        painter.drawLine(rect.left() + 4, rect.top() + 3, rect.left() + 7, rect.top() + 3)
    elif kind == "record":
        painter.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))
        if checked:
            painter.setBrush(color)
            painter.drawEllipse(QRectF(cx - 3, cy - 3, 6, 6))
    elif kind == "rotate":
        painter.drawArc(QRectF(cx - 6, cy - 6, 12, 12), 40 * 16, 270 * 16)
        painter.setBrush(color)
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(cx + 5, cy - 7),
                    QPointF(cx + 9, cy - 4),
                    QPointF(cx + 4, cy - 2),
                ]
            )
        )
    elif kind == "scale":
        painter.drawLine(cx - 5, cy + 5, cx + 5, cy - 5)
        painter.drawLine(cx + 5, cy - 5, cx + 5, cy - 1)
        painter.drawLine(cx + 5, cy - 5, cx + 1, cy - 5)
        painter.drawLine(cx - 5, cy + 5, cx - 5, cy + 1)
        painter.drawLine(cx - 5, cy + 5, cx - 1, cy + 5)
    elif kind == "fullscreen":
        for sx, sy in [(-1, -1), (1, -1), (-1, 1), (1, 1)]:
            x = cx + sx * 6
            y = cy + sy * 5
            painter.drawLine(x, y, x - sx * 4, y)
            painter.drawLine(x, y, x, y - sy * 4)
    elif kind == "close":
        painter.drawLine(cx - 5, cy - 5, cx + 5, cy + 5)
        painter.drawLine(cx + 5, cy - 5, cx - 5, cy + 5)
    elif kind == "palette":
        painter.drawEllipse(QRectF(cx - 6, cy - 6, 12, 12))
        painter.setBrush(color)
        painter.drawEllipse(QRectF(cx - 2, cy - 2, 4, 4))
