"""Document tabs whose bar spans the editor and the preview.

``QTabWidget`` keeps its bar attached to its pages, so an editor beside it
squeezes the bar. Here the bar sits above a splitter: ``side`` (the editor) on
the left, the pages and ``footer`` (the find bar) on the right. The methods
mirror the ``QTabWidget`` ones the window uses.
"""

from __future__ import annotations

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QSplitter, QStackedWidget, QTabBar, QVBoxLayout, QWidget


class DocumentTabs(QWidget):
    currentChanged = pyqtSignal(int)

    def __init__(self, side: QWidget, footer: QWidget, parent=None):
        super().__init__(parent)
        self.setObjectName("document-tabs")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._pages: list[QWidget] = []  # in tab order

        self._bar = QTabBar(self)
        self._bar.setDocumentMode(True)
        self._bar.setDrawBase(False)
        self._bar.setExpanding(False)
        self._bar.setMovable(True)
        self._bar.setUsesScrollButtons(True)
        self._bar.setAccessibleName("Documents")

        self._stack = QStackedWidget(self)
        preview = QWidget(self)
        self._column(preview, self._stack, footer)
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        self.splitter.addWidget(side)
        self.splitter.addWidget(preview)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        rule = QWidget(self)  # the bar itself only draws under its tabs
        rule.setObjectName("tab-rule")
        rule.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        rule.setFixedHeight(1)
        layout = self._column(self, self._bar, rule, self.splitter)
        layout.setStretch(2, 1)

        self._bar.currentChanged.connect(self._on_current_changed)
        self._bar.tabMoved.connect(self._on_tab_moved)

    @staticmethod
    def _column(parent: QWidget, *widgets: QWidget) -> QVBoxLayout:
        layout = QVBoxLayout(parent)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        for widget in widgets:
            layout.addWidget(widget)
        return layout

    def _on_current_changed(self, index: int) -> None:
        if 0 <= index < len(self._pages):
            self._stack.setCurrentWidget(self._pages[index])
        self.currentChanged.emit(index)

    def _on_tab_moved(self, source: int, target: int) -> None:
        self._pages.insert(target, self._pages.pop(source))

    def tabBar(self) -> QTabBar:  # noqa: N802 (Qt API)
        return self._bar

    def count(self) -> int:
        return len(self._pages)

    def widget(self, index: int) -> QWidget | None:
        return self._pages[index] if 0 <= index < len(self._pages) else None

    def indexOf(self, page: QWidget) -> int:  # noqa: N802 (Qt API)
        return self._pages.index(page) if page in self._pages else -1

    def addTab(self, page: QWidget, label: str) -> int:  # noqa: N802 (Qt API)
        # Known here first: adding the first tab makes it current at once.
        self._pages.append(page)
        self._stack.addWidget(page)
        return self._bar.addTab(label)

    def removeTab(self, index: int) -> None:  # noqa: N802 (Qt API)
        """Take the page out without deleting it."""
        if not 0 <= index < len(self._pages):
            return
        page = self._pages.pop(index)
        self._bar.removeTab(index)
        self._stack.removeWidget(page)
        page.hide()

    def currentIndex(self) -> int:  # noqa: N802 (Qt API)
        return self._bar.currentIndex()

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802 (Qt API)
        self._bar.setCurrentIndex(index)

    def currentWidget(self) -> QWidget | None:  # noqa: N802 (Qt API)
        return self.widget(self._bar.currentIndex())

    def setCurrentWidget(self, page: QWidget) -> None:  # noqa: N802 (Qt API)
        self._bar.setCurrentIndex(self.indexOf(page))

    def tabText(self, index: int) -> str:  # noqa: N802 (Qt API)
        return self._bar.tabText(index)

    def setTabText(self, index: int, text: str) -> None:  # noqa: N802 (Qt API)
        self._bar.setTabText(index, text)

    def setTabToolTip(self, index: int, text: str) -> None:  # noqa: N802 (Qt API)
        self._bar.setTabToolTip(index, text)
