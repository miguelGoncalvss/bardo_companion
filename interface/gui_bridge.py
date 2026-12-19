"""Run a function on the Qt main thread from a worker thread and wait for its result.

Screen grabs and clipboard access must happen on the GUI thread, but tools run inside
the chat worker thread.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal


class _Job:
    def __init__(self, fn: Callable[[], Any]) -> None:
        self.fn = fn
        self.result: Any = None
        self.error: BaseException | None = None
        self.done = threading.Event()


class GuiBridge(QObject):
    _request = Signal(object)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._request.connect(self._run)  # queued when emitted from another thread

    def call(self, fn: Callable[[], Any], timeout: float = 15.0) -> Any:
        if QThread.currentThread() is self.thread():
            return fn()
        job = _Job(fn)
        self._request.emit(job)
        if not job.done.wait(timeout):
            raise TimeoutError("The UI did not answer in time.")
        if job.error is not None:
            raise job.error
        return job.result

    def _run(self, job: _Job) -> None:
        try:
            job.result = job.fn()
        except BaseException as exc:
            job.error = exc
        finally:
            job.done.set()
