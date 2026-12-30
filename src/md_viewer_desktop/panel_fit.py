"""Hides side panels when the window is too narrow, and brings them back."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer
from PyQt6.QtWidgets import QDockWidget, QMainWindow

SIDES = (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea)


class PanelFit(QObject):
    """Keeps ``document_width()`` pixels free for the document.

    ``docks`` maps each panel to its usual width, in the order they give way.
    A panel's ``toggleViewAction()`` is how the user opens or closes it: one
    closed that way stays closed, and one opened that way is never hidden
    until everything fits again. Call :meth:`start` once the saved layout is
    restored, :meth:`update` when ``document_width()`` changes, and
    :meth:`show_all` before saving the layout.
    """

    def __init__(self, window: QMainWindow, docks: dict[QDockWidget, int], document_width: Callable[[], int]):
        super().__init__(window)
        self._window = window
        self._widths = dict(docks)
        self._document_width = document_width
        self._open: set[QDockWidget] = set()  # what the user wants to see
        self._pinned: set[QDockWidget] = set()  # opened although there was no room
        self._started = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._apply)
        for dock in docks:
            dock.toggleViewAction().triggered.connect(self._on_toggled)

    def start(self) -> None:
        self._started = True
        self._open = {dock for dock in self._widths if not dock.isHidden()}
        self._window.installEventFilter(self)
        self._apply()

    def update(self) -> None:
        if self._started:
            self._measure()
            self._apply()

    def show_all(self) -> None:
        """Show every panel the user has open, whether or not it fits."""
        self._timer.stop()
        self._set_shown(self._open)

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.Resize:
            self._measure()  # before the window squeezes the panels
            self._timer.start(0)
        return False

    def _on_toggled(self, shown: bool) -> None:
        dock = next(dock for dock in self._widths if dock.toggleViewAction() is self.sender())
        for group in (self._open, self._pinned):
            group.add(dock) if shown else group.discard(dock)
        self.update()

    def _measure(self) -> None:
        if self._timer.isActive() or not self._window.isVisible():
            return  # sizes are about to change, or were never laid out
        for dock in self._widths:
            if not dock.isHidden() and self._window.dockWidgetArea(dock) in SIDES:
                self._widths[dock] = dock.width()

    def _fits(self, docks: set[QDockWidget]) -> bool:
        used = sum(
            max((self._widths[d] for d in docks if self._window.dockWidgetArea(d) == side), default=0)
            for side in SIDES
        )
        return used + self._document_width() <= self._window.width()

    def _apply(self) -> None:
        shown = set(self._open)
        if self._fits(shown):
            self._pinned.clear()
        for dock in self._widths:
            if self._fits(shown):
                break
            if dock not in self._pinned and self._window.dockWidgetArea(dock) in SIDES:
                shown.discard(dock)
        self._set_shown(shown)

    def _set_shown(self, shown: set[QDockWidget]) -> None:
        for dock, width in self._widths.items():
            if dock.isHidden() == (dock in shown):
                dock.setVisible(dock in shown)
                if dock in shown:
                    self._window.resizeDocks([dock], [width], Qt.Orientation.Horizontal)
