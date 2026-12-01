"""Run blocking work off the GUI thread and deliver results back on it."""

from __future__ import annotations

import traceback
from typing import Any, Callable

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal, Slot


class _Dispatcher(QObject):
    """Lives in the GUI thread; queued signal hops callbacks onto it."""

    call = Signal(object, object)

    def __init__(self):
        super().__init__()
        self.call.connect(self._invoke, Qt.ConnectionType.QueuedConnection)

    @Slot(object, object)
    def _invoke(self, fn, arg):
        try:
            fn(arg)
        except Exception:  # never let a UI callback kill the event loop
            traceback.print_exc()


_dispatcher: _Dispatcher | None = None


def dispatcher() -> _Dispatcher:
    global _dispatcher
    if _dispatcher is None:
        _dispatcher = _Dispatcher()
    return _dispatcher


def on_gui(fn: Callable[[Any], None], arg: Any = None) -> None:
    """Schedule fn(arg) on the GUI thread (safe to call from any thread)."""
    dispatcher().call.emit(fn, arg)


class _Task(QRunnable):
    def __init__(self, fn, on_done, on_error):
        super().__init__()
        self.fn, self.on_done, self.on_error = fn, on_done, on_error
        self.setAutoDelete(True)

    def run(self):
        try:
            result = self.fn()
        except Exception as e:  # noqa: BLE001
            if self.on_error:
                on_gui(self.on_error, e)
            else:
                traceback.print_exc()
            return
        if self.on_done:
            on_gui(self.on_done, result)


_pool = QThreadPool()
_pool.setMaxThreadCount(6)


def run_async(
    fn: Callable[[], Any],
    on_done: Callable[[Any], None] | None = None,
    on_error: Callable[[Exception], None] | None = None,
    pool: QThreadPool | None = None,
) -> None:
    dispatcher()  # make sure it is created on the GUI thread
    (pool or _pool).start(_Task(fn, on_done, on_error))
