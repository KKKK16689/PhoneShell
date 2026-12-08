"""iQOO Neo 10 Pro+ 手机外壳绘制与几何计算。"""

from __future__ import annotations

import json
from dataclasses import dataclass

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from app.config import assets_dir

SHADOW_MARGIN = 24


@dataclass
class ChassisGeometry:
    screen: QRect
    outer: QRect
    corner_radius: float
    punch_center: QPoint
    punch_radius: float
    frame: int
    bezel_top: int
    bezel_side: int
    bezel_bottom: int
    margin: int

    @property
    def window_size(self) -> tuple[int, int]:
        return self.outer.width() + self.margin * 2, self.outer.height() + self.margin * 2


def load_skin(skin_id: str = "iqoo_neo10_pro_plus") -> dict:
    path = assets_dir() / "skins" / f"{skin_id}.json"
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def build_geometry(
    skin: dict,
    scale: float,
    rotation: int = 0,
    margin: int = SHADOW_MARGIN,
) -> ChassisGeometry:
    base_w = int(skin["screen"]["width"])
    base_h = int(skin["screen"]["height"])
    if rotation % 2 == 1:
        base_w, base_h = base_h, base_w

    screen_w = max(160, int(round(base_w * scale)))
    screen_h = max(120, int(round(base_h * scale)))

    # 边框、圆角、打孔的物理尺寸以屏幕短边为基准，横竖屏保持一致。
    unit = min(base_w, base_h) * scale
    ratios = skin["ratios"]
    corner = unit * float(ratios["corner_radius"])
    bezel_top = max(2, int(round(unit * float(ratios["bezel_top"]))))
    bezel_side = max(2, int(round(unit * float(ratios["bezel_side"]))))
    bezel_bottom = max(2, int(round(unit * float(ratios["bezel_bottom"]))))
    frame = max(2, int(round(unit * float(ratios["frame"]))))

    outer_w = screen_w + bezel_side * 2 + frame * 2
    outer_h = screen_h + bezel_top + bezel_bottom + frame * 2
    outer = QRect(margin, margin, outer_w, outer_h)
    screen = QRect(
        margin + frame + bezel_side,
        margin + frame + bezel_top,
        screen_w,
        screen_h,
    )

    punch_r = max(4.0, unit * float(ratios["punch_diameter"]) / 2.0)
    punch_offset = max(2.0, max(screen_w, screen_h) * float(ratios["punch_top_offset"]))
    if rotation % 2 == 1:
        # 横屏时打孔在左侧或右侧边缘，垂直居中。
        if rotation % 4 == 1:
            punch_x = screen.left() + punch_r + punch_offset
        else:
            punch_x = screen.right() - punch_r - punch_offset
        punch_center = QPoint(int(round(punch_x)), screen.center().y())
    else:
        # 竖屏时打孔在顶部；倒置时在底部。
        if rotation % 4 == 2:
            punch_y = screen.bottom() - punch_r - punch_offset
        else:
            punch_y = screen.top() + punch_r + punch_offset
        punch_center = QPoint(screen.center().x(), int(round(punch_y)))

    return ChassisGeometry(
        screen=screen,
        outer=outer,
        corner_radius=corner,
        punch_center=punch_center,
        punch_radius=punch_r,
        frame=frame,
        bezel_top=bezel_top,
        bezel_side=bezel_side,
        bezel_bottom=bezel_bottom,
        margin=margin,
    )


class ChassisWidget(QWidget):
    """只绘制手机外壳；屏幕洞口让下方 scrcpy 窗口的画面透出来。"""

    def __init__(self, skin: dict, color_key: str = "dark", mock: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.skin = skin
        self.color_key = color_key if color_key in skin["colors"] else "dark"
        self.mock = mock
        self.rotation = 0
        self.scale = 0.36
        self.static_pixmap: QPixmap | None = None
        self._mock_cache: QPixmap | None = None
        self._mock_cache_key: tuple[int, int] | None = None
        self._cache: QPixmap | None = None
        self._cache_dpr = 0.0

        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAutoFillBackground(False)
        self.geometry_data = build_geometry(self.skin, self.scale, self.rotation)
        self._apply_size()

    # ------------------------------------------------------------------ 状态
    def set_scale(self, scale: float) -> None:
        self.scale = max(0.15, min(0.9, scale))
        self._refresh_geometry()

    def set_rotation(self, rotation: int) -> None:
        self.rotation = rotation % 4
        self._refresh_geometry()

    def set_color(self, color_key: str) -> None:
        if color_key in self.skin["colors"]:
            self.color_key = color_key
            self._invalidate()

    def set_mock(self, mock: bool) -> None:
        self.mock = mock
        self._invalidate()

    def set_static_pixmap(self, pixmap: QPixmap | None) -> None:
        """拖动时用静态截图顶替实时画面。"""
        self.static_pixmap = pixmap
        self._invalidate()

    def _invalidate(self) -> None:
        self._cache = None
        self.update()

    def _refresh_geometry(self) -> None:
        self.geometry_data = build_geometry(self.skin, self.scale, self.rotation)
        self._apply_size()
        self._invalidate()

    def _apply_size(self) -> None:
        width, height = self.geometry_data.window_size
        self.setFixedSize(width, height)

    def resizeEvent(self, event) -> None:  # noqa: N802
        self._cache = None
        super().resizeEvent(event)

    # ------------------------------------------------------------------ 坐标
    def screen_rect(self) -> QRect:
        return self.geometry_data.screen

    def screen_rect_global(self) -> QRect:
        return self.geometry_data.screen.translated(self.mapToGlobal(QPoint(0, 0)))

    def punch_center(self) -> QPoint:
        return self.geometry_data.punch_center

    def punch_radius(self) -> float:
        return self.geometry_data.punch_radius

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        dpr = self.devicePixelRatioF() or 1.0
        if self._cache is None or abs(self._cache_dpr - dpr) > 0.01:
            self._cache = self._render_cache(dpr)
            self._cache_dpr = dpr
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._cache)

    def _render_cache(self, dpr: float) -> QPixmap:
        """外壳是静态的，缓存成一张图；拖动/重绘时只贴图，避免每帧重画渐变和阴影。"""
        width = max(1, int(round(self.width() * dpr)))
        height = max(1, int(round(self.height() * dpr)))
        pixmap = QPixmap(width, height)
        pixmap.setDevicePixelRatio(dpr)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        self._paint_chassis(painter)
        painter.end()
        return pixmap

    def _paint_chassis(self, painter: QPainter) -> None:
        geo = self.geometry_data
        colors = self.skin["colors"][self.color_key]
        self._paint_shadow(painter, geo)
        self._paint_body(painter, geo, colors)
        self._paint_screen_content(painter, geo)
        self._paint_punch_hole(painter, geo)
        self._paint_buttons(painter, geo, colors)

    def _paint_screen_content(self, painter: QPainter, geo: ChassisGeometry) -> None:
        screen_path = self._rounded(geo.screen, geo.corner_radius)
        if self.static_pixmap is not None:
            painter.save()
            painter.setClipPath(screen_path)
            painter.drawPixmap(geo.screen, self.static_pixmap)
            painter.restore()
        elif self.mock:
            self._paint_mock_screen(painter, geo)

    # ------------------------------------------------------------------ 细节
    @staticmethod
    def _rounded(rect: QRect, radius: float) -> QPainterPath:
        path = QPainterPath()
        path.addRoundedRect(QRectF(rect), radius, radius)
        return path

    def _paint_shadow(self, painter: QPainter, geo: ChassisGeometry) -> None:
        """多层半透明圆角矩形叠出柔和投影，只在缓存重建时执行一次。"""
        painter.save()
        painter.setPen(Qt.NoPen)
        layers = 24
        for index in range(layers, 0, -1):
            spread = index * 0.70
            alpha = max(1, int(1 + (layers - index) * 1.05))
            rect = QRectF(geo.outer).adjusted(-spread, -spread + 4, spread, spread + 6)
            radius = geo.corner_radius + geo.frame + spread
            painter.setBrush(QColor(0, 2, 6, alpha))
            painter.drawRoundedRect(rect, radius, radius)
        painter.restore()

    def _paint_body(self, painter: QPainter, geo: ChassisGeometry, colors: dict) -> None:
        frame_top = QColor(colors["frame"][0])
        frame_bottom = QColor(colors["frame"][1])
        outer_path = self._rounded(geo.outer, geo.corner_radius + geo.frame)

        # 金属中框：左上高光、右下暗部，再叠一层很细的拉丝。
        metal = QLinearGradient(QPointF(geo.outer.topLeft()), QPointF(geo.outer.bottomRight()))
        metal.setColorAt(0.00, frame_top.lighter(138))
        metal.setColorAt(0.10, frame_top.lighter(112))
        metal.setColorAt(0.30, frame_top)
        metal.setColorAt(0.52, frame_bottom.lighter(132))
        metal.setColorAt(0.72, frame_bottom.lighter(112))
        metal.setColorAt(0.90, frame_bottom)
        metal.setColorAt(1.00, frame_top.darker(108))
        painter.fillPath(outer_path, metal)

        painter.save()
        painter.setClipPath(outer_path)
        for y in range(geo.outer.top() + 2, geo.outer.bottom() - 2, 3):
            alpha = 9 if (y // 3) % 2 else 4
            painter.setPen(QPen(QColor(255, 255, 255, alpha), 0.7))
            painter.drawLine(geo.outer.left() + 2, y, geo.outer.right() - 2, y)
        painter.restore()

        # 屏幕周围的黑玻璃。
        inner_rect = geo.outer.adjusted(geo.frame, geo.frame, -geo.frame, -geo.frame)
        inner_path = self._rounded(inner_rect, geo.corner_radius)
        glass = QLinearGradient(QPointF(inner_rect.topLeft()), QPointF(inner_rect.bottomRight()))
        glass.setColorAt(0.00, QColor("#121418"))
        glass.setColorAt(0.35, QColor("#08090B"))
        glass.setColorAt(0.68, QColor("#050607"))
        glass.setColorAt(1.00, QColor("#101216"))
        painter.fillPath(inner_path, glass)

        # 玻璃靠近中框处的暗部。
        painter.setPen(QPen(QColor(0, 0, 0, 150), max(2.0, geo.frame * 0.9)))
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(self._rounded(inner_rect.adjusted(2, 2, -2, -2), max(2.0, geo.corner_radius - 2)))

        # 屏幕边缘的玻璃亮线（洞口内被遮罩裁掉，只留下外沿）。
        screen_path = self._rounded(geo.screen, geo.corner_radius)
        painter.setPen(QPen(QColor(255, 255, 255, 36), 1.0))
        painter.drawPath(screen_path)

        # 中框外缘的明暗倒角。
        rim = QLinearGradient(QPointF(geo.outer.topLeft()), QPointF(geo.outer.bottomRight()))
        rim.setColorAt(0.00, QColor(255, 255, 255, 100))
        rim.setColorAt(0.32, QColor(255, 255, 255, 12))
        rim.setColorAt(0.62, QColor(0, 0, 0, 70))
        rim.setColorAt(1.00, QColor(0, 0, 0, 140))
        painter.setPen(QPen(QBrush(rim), 1.2))
        painter.drawPath(outer_path)

        painter.setPen(QPen(QColor(0, 0, 0, 120), 1.0))
        painter.drawPath(self._rounded(inner_rect, geo.corner_radius))

        corner = int(geo.corner_radius)
        painter.setPen(QPen(QColor(255, 255, 255, 14), 1.0))
        painter.drawLine(
            inner_rect.left() + corner,
            inner_rect.top() + 1,
            inner_rect.right() - corner,
            inner_rect.top() + 1,
        )

    def _paint_punch_hole(self, painter: QPainter, geo: ChassisGeometry) -> None:
        center = geo.punch_center
        radius = geo.punch_radius
        painter.save()

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#030405"))
        painter.drawEllipse(center, radius, radius)

        lens = QRadialGradient(
            QPointF(center.x() - radius * 0.22, center.y() - radius * 0.22),
            max(2.0, radius * 0.95),
        )
        lens.setColorAt(0.0, QColor(30, 44, 78))
        lens.setColorAt(0.55, QColor(6, 8, 14))
        lens.setColorAt(1.0, QColor(0, 0, 0))
        painter.setBrush(lens)
        painter.drawEllipse(center, radius * 0.70, radius * 0.70)

        ring = QPen(QColor(74, 80, 94, 200))
        ring.setWidthF(max(1.0, radius * 0.09))
        painter.setPen(ring)
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(center, radius * 0.90, radius * 0.90)

        glint = QRectF(
            center.x() - radius * 0.30,
            center.y() - radius * 0.42,
            radius * 0.38,
            radius * 0.30,
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(150, 200, 255, 80))
        painter.drawEllipse(glint)
        painter.restore()

    def _paint_buttons(self, painter: QPainter, geo: ChassisGeometry, colors: dict) -> None:
        frame_top = QColor(colors["frame"][0])
        frame_bottom = QColor(colors["frame"][1])
        buttons = self.skin.get("buttons", {})
        gradient = QLinearGradient(
            QPointF(geo.outer.right(), geo.outer.top()),
            QPointF(geo.outer.right(), geo.outer.bottom()),
        )
        gradient.setColorAt(0.0, frame_top.lighter(112))
        gradient.setColorAt(0.5, frame_bottom)
        gradient.setColorAt(1.0, frame_top.darker(118))
        painter.save()

        def draw_button(top_ratio: float, length_ratio: float, width: int) -> None:
            y = int(geo.outer.top() + geo.outer.height() * top_ratio)
            h = max(8, int(geo.outer.height() * length_ratio))
            x = geo.outer.right() - 1
            rect = QRectF(x, y, width, h)
            painter.setPen(Qt.NoPen)
            painter.setBrush(gradient)
            painter.drawRoundedRect(rect, width / 2, width / 2)
            painter.setPen(QPen(QColor(255, 255, 255, 46), 0.8))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(rect, width / 2, width / 2)

        volume = buttons.get("volume", {})
        draw_button(
            float(volume.get("top", 0.215)),
            float(volume.get("length", 0.105)) / 2 - 0.002,
            4,
        )
        draw_button(
            float(volume.get("top", 0.215)) + float(volume.get("length", 0.105)) / 2 + 0.003,
            float(volume.get("length", 0.105)) / 2 - 0.002,
            4,
        )
        power = buttons.get("power", {})
        draw_button(float(power.get("top", 0.355)), float(power.get("length", 0.072)), 4)
        painter.restore()

    # ------------------------------------------------------------------ Mock 画面
    def _paint_mock_screen(self, painter: QPainter, geo: ChassisGeometry) -> None:
        rect = geo.screen
        cache_key = (rect.width(), rect.height(), self.rotation)
        if self._mock_cache is None or self._mock_cache_key != cache_key:
            self._mock_cache = self._render_mock_pixmap(rect.size())
            self._mock_cache_key = cache_key

        painter.save()
        clip = self._rounded(rect, geo.corner_radius)
        painter.setClipPath(clip)
        painter.drawPixmap(rect.topLeft(), self._mock_cache)
        painter.restore()

    def _render_mock_pixmap(self, size) -> QPixmap:
        width, height = size.width(), size.height()
        pixmap = QPixmap(width, height)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing, True)

        gradient = QLinearGradient(0, 0, width, height)
        gradient.setColorAt(0.0, QColor("#0A1230"))
        gradient.setColorAt(0.45, QColor("#241A63"))
        gradient.setColorAt(0.78, QColor("#5B2BC4"))
        gradient.setColorAt(1.0, QColor("#B03BE8"))
        painter.fillRect(0, 0, width, height, gradient)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 16))
        painter.drawEllipse(QPointF(width * 0.18, height * 0.20), width * 0.30, width * 0.30)
        painter.setBrush(QColor(0, 220, 255, 18))
        painter.drawEllipse(QPointF(width * 0.88, height * 0.08), width * 0.24, width * 0.24)
        painter.setBrush(QColor(255, 90, 200, 14))
        painter.drawEllipse(QPointF(width * 0.55, height * 0.92), width * 0.42, width * 0.30)

        font = self._font(max(9, int(width * 0.024)), bold=True)
        painter.setFont(font)
        painter.setPen(QColor(255, 255, 255, 235))
        margin = int(width * 0.045)
        painter.drawText(QRect(margin, int(height * 0.025), width // 3, int(height * 0.06)), Qt.AlignLeft | Qt.AlignVCenter, "9:41")

        self._paint_status_icons(painter, width, height)
        self._paint_clock(painter, width, height)
        self._paint_app_grid(painter, width, height)
        self._paint_dock(painter, width, height)

        painter.end()
        return pixmap

    def _paint_status_icons(self, painter: QPainter, width: int, height: int) -> None:
        right = width - int(width * 0.045)
        top = int(height * 0.037)
        bar_w = max(2, int(width * 0.004))
        for index in range(4):
            h = int(height * (0.008 + index * 0.004))
            painter.setBrush(QColor(255, 255, 255, 220))
            painter.drawRoundedRect(QRectF(right - 70 + index * 6, top + (16 - h), bar_w, h), 1, 1)

        painter.setBrush(Qt.NoBrush)
        pen = QPen(QColor(255, 255, 255, 220))
        pen.setWidthF(max(1.2, width * 0.002))
        painter.setPen(pen)
        painter.drawArc(QRectF(right - 34, top + 4, 16, 14), 45 * 16, 90 * 16)
        painter.drawArc(QRectF(right - 31, top + 7, 10, 9), 45 * 16, 90 * 16)

        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 230))
        painter.drawRoundedRect(QRectF(right - 12, top + 3, 11, 7), 2, 2)
        painter.setBrush(QColor(255, 255, 255, 120))
        painter.drawRect(QRectF(right, top + 5, 2, 3))

    def _paint_clock(self, painter: QPainter, width: int, height: int) -> None:
        painter.setPen(QColor(255, 255, 255, 245))
        painter.setFont(self._font(max(26, int(width * 0.105)), bold=False))
        painter.drawText(QRect(0, int(height * 0.105), width, int(height * 0.16)), Qt.AlignCenter, "09:41")
        painter.setPen(QColor(255, 255, 255, 175))
        painter.setFont(self._font(max(9, int(width * 0.025)), bold=False))
        painter.drawText(QRect(0, int(height * 0.225), width, int(height * 0.05)), Qt.AlignCenter, "12月8日  星期一")

    def _paint_app_grid(self, painter: QPainter, width: int, height: int) -> None:
        palette = [
            "#FF6B6B", "#4ECDC4", "#FFD93D", "#6C5CE7",
            "#00B894", "#FD79A8", "#0984E3", "#E17055",
            "#A29BFE", "#55EFC4", "#FAB1A0", "#74B9FF",
        ]
        columns, rows = 4, 3
        icon = max(18, int(width * 0.082))
        gap_x = int(width * 0.075)
        gap_y = int(height * 0.075)
        start_x = (width - (columns * icon + (columns - 1) * gap_x)) // 2
        start_y = int(height * 0.33)

        for index in range(columns * rows):
            row, col = divmod(index, columns)
            x = start_x + col * (icon + gap_x)
            y = start_y + row * (icon + gap_y)
            color = QColor(palette[index % len(palette)])
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(x, y, icon, icon), icon * 0.24, icon * 0.24)
            self._paint_app_glyph(painter, x, y, icon, index)
            painter.setPen(QColor(255, 255, 255, 210))
            painter.setFont(self._font(max(7, int(width * 0.018)), bold=False))
            painter.drawText(
                QRect(x - gap_x // 2, y + icon + 3, icon + gap_x, int(height * 0.04)),
                Qt.AlignCenter,
                ["相机", "相册", "音乐", "设置", "地图", "日历", "天气", "商店"][index % 8],
            )

    @staticmethod
    def _paint_app_glyph(painter: QPainter, x: int, y: int, icon: int, index: int) -> None:
        painter.save()
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 205))
        cx, cy = x + icon / 2, y + icon / 2
        radius = icon * 0.20
        kind = index % 4
        if kind == 0:
            painter.drawEllipse(QPointF(cx, cy), radius, radius)
        elif kind == 1:
            painter.drawRoundedRect(QRectF(cx - radius, cy - radius, radius * 2, radius * 2), radius * 0.35, radius * 0.35)
        elif kind == 2:
            path = QPainterPath()
            path.moveTo(cx, cy - radius)
            path.lineTo(cx + radius, cy + radius * 0.75)
            path.lineTo(cx - radius, cy + radius * 0.75)
            path.closeSubpath()
            painter.drawPath(path)
        else:
            painter.setBrush(Qt.NoBrush)
            pen = QPen(QColor(255, 255, 255, 205))
            pen.setWidthF(max(2.0, icon * 0.055))
            painter.setPen(pen)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)
        painter.restore()

    def _paint_dock(self, painter: QPainter, width: int, height: int) -> None:
        icon = max(18, int(width * 0.075))
        gap = int(width * 0.055)
        total = icon * 4 + gap * 3
        x = (width - total) // 2
        y = height - int(height * 0.16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(255, 255, 255, 28))
        painter.drawRoundedRect(
            QRectF(x - gap * 0.7, y - gap * 0.55, total + gap * 1.4, icon + gap * 1.1),
            icon * 0.36,
            icon * 0.36,
        )
        colors = ["#00B894", "#0984E3", "#FD79A8", "#FFD93D"]
        for index in range(4):
            px = x + index * (icon + gap)
            painter.setBrush(QColor(colors[index]))
            painter.drawRoundedRect(QRectF(px, y, icon, icon), icon * 0.24, icon * 0.24)
            self._paint_app_glyph(painter, px, y, icon, index + 1)

    @staticmethod
    def _font(size: int, bold: bool) -> QFont:
        font = QFont("Microsoft YaHei UI")
        font.setPixelSize(max(7, size))
        font.setBold(bold)
        return font
