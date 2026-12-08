"""基于 QThreadPool 的轻量后台任务辅助工具。"""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal

try:
    from shiboken6 import isValid as _is_valid
except ImportError:  # pragma: no cover
    def _is_valid(obj: Any) -> bool:
        return obj is not None


class _TaskSignals(QObject):
    finished = Signal(object)
    failed = Signal(object)


_ACTIVE_LOCK = threading.Lock()
_ACTIVE_REFS: set[tuple["_FunctionTask", _TaskSignals]] = set()


class _FunctionTask(QRunnable):
    def __init__(self, fn: Callable[[], Any], signals: _TaskSignals) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._fn = fn
        self._signals = signals

    def run(self) -> None:
        try:
            result = self._fn()
        except Exception as exc:
            if _is_valid(self._signals):
                self._signals.failed.emit(exc)
        else:
            if _is_valid(self._signals):
                self._signals.finished.emit(result)


def run_in_background(
    fn: Callable[[], Any],
    on_result: Callable[[Any], None] | None = None,
    on_error: Callable[[Exception], None] | None = None,
    parent: QObject | None = None,
) -> None:
    """在全局 QThreadPool 中执行耗时函数，并将结果通过队列信号投递回主线程。"""
    signals = _TaskSignals()
    task = _FunctionTask(fn, signals)
    ref = (task, signals)

    def _release() -> None:
        with _ACTIVE_LOCK:
            _ACTIVE_REFS.discard(ref)
        if _is_valid(signals):
            signals.deleteLater()

    def _handle_result(value: Any) -> None:
        try:
            if on_result is not None and (parent is None or _is_valid(parent)):
                on_result(value)
        finally:
            _release()

    def _handle_error(exc: Exception) -> None:
        try:
            if on_error is not None and (parent is None or _is_valid(parent)):
                on_error(exc)
        finally:
            _release()

    with _ACTIVE_LOCK:
        _ACTIVE_REFS.add(ref)

    signals.finished.connect(_handle_result, Qt.QueuedConnection)
    signals.failed.connect(_handle_error, Qt.QueuedConnection)
    QThreadPool.globalInstance().start(task)
