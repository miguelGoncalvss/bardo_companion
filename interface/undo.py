"""Undo instead of "Tem certeza?": a deletion waits a few seconds before it happens.

Pages hide the item at once and call :meth:`PendingDeletes.schedule`; the toast offers
"Desfazer" while the timer runs. The deletion is committed when the timer ends, when
something needs it done (``commit_now``), or when Bardo closes (``flush``). Without a
toast (a page used on its own, as in tests) there is nothing to undo with, so the
deletion happens immediately.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from interface.components.toast import Toast

UNDO_SECONDS = 6.0


class PendingDeletes(QObject):
    changed = Signal()

    def __init__(self) -> None:
        super().__init__()
        self._pending: dict[str, tuple[QTimer, Callable[[], None]]] = {}
        self._toast: Toast | None = None
        self._labels = ("Desfazer", "Fechar")

    def attach(self, toast: Toast, undo_label: str, close_label: str) -> None:
        self._toast = toast
        self._labels = (undo_label, close_label)

    def detach(self) -> None:
        self._toast = None

    def _toast_alive(self) -> bool:
        import shiboken6

        return self._toast is not None and shiboken6.isValid(self._toast)

    def set_labels(self, undo_label: str, close_label: str) -> None:
        self._labels = (undo_label, close_label)

    def schedule(self, key: str, message: str, commit: Callable[[], None]) -> None:
        """Delete ``key`` in a few seconds unless the user clicks "Desfazer"."""
        if key in self._pending:
            return
        if not self._toast_alive():
            commit()
            self.changed.emit()
            return
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(lambda: self.commit_now(key))
        self._pending[key] = (timer, commit)
        timer.start(int(UNDO_SECONDS * 1000))
        undo, close = self._labels
        assert self._toast is not None
        self._toast.show_message(message, undo, lambda: self.cancel(key), UNDO_SECONDS, close)
        self.changed.emit()

    def offer_undo(self, message: str, undo: Callable[[], None]) -> None:
        """For changes already made that can be put back (e.g. a deleted style)."""
        if self._toast is not None and self._toast_alive():
            undo_label, close = self._labels
            self._toast.show_message(message, undo_label, undo, UNDO_SECONDS, close)

    def is_pending(self, key: str) -> bool:
        return key in self._pending

    def pending_with_prefix(self, prefix: str) -> set[str]:
        return {key[len(prefix) :] for key in self._pending if key.startswith(prefix)}

    def commit_now(self, key: str) -> None:
        entry = self._pending.pop(key, None)
        if entry is None:
            return
        timer, commit = entry
        timer.stop()
        commit()
        self.changed.emit()

    def cancel(self, key: str) -> None:
        entry = self._pending.pop(key, None)
        if entry is not None:
            entry[0].stop()
            self.changed.emit()

    def flush(self) -> None:
        """Commit everything now (Bardo is closing)."""
        for key in list(self._pending):
            self.commit_now(key)


_instance: PendingDeletes | None = None


def pending_deletes() -> PendingDeletes:
    """The app-wide queue (created on first use, inside the running QApplication)."""
    global _instance
    if _instance is None:
        _instance = PendingDeletes()
    return _instance


def reset_pending_deletes() -> None:
    """Forget the queue (tests that build several windows)."""
    global _instance
    if _instance is not None:
        _instance.flush()
    _instance = None
