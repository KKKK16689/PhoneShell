"""可选兜底：把 scrcpy 窗口嵌入 Qt 容器（默认不启用）。"""

from __future__ import annotations

from PySide6.QtGui import QWindow
from PySide6.QtWidgets import QWidget


def try_embed(hwnd: int, parent: QWidget) -> QWidget | None:
    """保留的嵌入实验入口。

    悬浮模式是默认方案；这里仅在明确需要时调用。
    失败时返回 None，由调用方继续使用悬浮模式。
    """
    try:
        foreign = QWindow.fromWinId(hwnd)
        if foreign is None:
            return None
        container = QWidget.createWindowContainer(foreign, parent)
        container.setFocusPolicy(container.focusPolicy())
        return container
    except Exception:
        return None
