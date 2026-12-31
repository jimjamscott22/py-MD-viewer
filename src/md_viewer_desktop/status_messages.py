"""What the status bar says, and for how long."""

from __future__ import annotations

from PyQt6.QtCore import QObject, QTimer
from PyQt6.QtWidgets import QLabel

CLEAR_AFTER_MS = 5000


class StatusMessages(QObject):
    """Shows passing messages over an idle text.

    Plain messages clear by themselves. Warnings and errors stay until the
    next message or :meth:`dismiss`, as does anything shown with ``keep``.
    """

    def __init__(self, label: QLabel):
        super().__init__(label)
        self._label = label
        self._idle = ("", "")  # text, state
        self._showing = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(CLEAR_AFTER_MS)
        self._timer.timeout.connect(self.dismiss)

    def show(self, message: str, state: str = "", *, keep: bool = False) -> None:
        self._showing = True
        self._render(message, state)
        if state or keep:
            self._timer.stop()
        else:
            self._timer.start()

    def set_idle(self, text: str, state: str = "") -> None:
        """What to fall back to; it never covers a message."""
        self._idle = (text, state)
        if not self._showing:
            self._render(text, state)

    def dismiss(self) -> None:
        self._timer.stop()
        self._showing = False
        self._render(*self._idle)

    def _render(self, text: str, state: str) -> None:
        self._label.setText(text)
        if (self._label.property("state") or "") != state:
            self._label.setProperty("state", state)
            self._label.style().unpolish(self._label)
            self._label.style().polish(self._label)
