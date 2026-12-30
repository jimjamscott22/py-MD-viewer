"""Contents dock: the current document's headings, with a reading line.

Headings are read from the rendered page (``window.mdviewHeadings()`` in
``page.js``), so the list always matches what is on screen, including after
a live reload. Each row shows the heading's own ``#`` marks. The line on the
left fills as the page scrolls. Clicking a heading scrolls the page to it.
"""

from __future__ import annotations

from PyQt6.QtCore import QModelIndex, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
)

from .theme import Theme

ANCHOR_ROLE = Qt.ItemDataRole.UserRole + 1
LEVEL_ROLE = Qt.ItemDataRole.UserRole + 2
ORDER_ROLE = Qt.ItemDataRole.UserRole + 3
LINE_WIDTH = 2


def paint_placeholder(view: QAbstractItemView, text: str, margin: int) -> None:
    """Say what an empty list is for."""
    painter = QPainter(view.viewport())
    painter.setPen(view.palette().placeholderText().color())
    area = view.viewport().rect().adjusted(margin, margin, -margin, -margin)
    painter.drawText(area, Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, text)


class HeadingDelegate(QStyledItemDelegate):
    """Draws ``## Heading`` beside its part of the reading line."""

    def __init__(self, panel: "TocPanel"):
        super().__init__(panel)
        self._panel = panel

    def sizeHint(self, option: QStyleOptionViewItem, _index: QModelIndex) -> QSize:  # noqa: N802
        return QSize(0, option.fontMetrics.height() + self._panel.theme.space["space-2"])

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        theme = self._panel.theme
        color = {name: QColor(value) for name, value in theme.color.items()}
        rect = option.rect
        order = index.data(ORDER_ROLE)
        current = order == self._panel.current_index
        painter.save()
        if option.state & QStyle.StateFlag.State_MouseOver:
            painter.fillRect(rect, color["panel"])
        line = QRect(rect.left(), rect.top(), LINE_WIDTH, rect.height())
        painter.fillRect(line, color["hairline"])
        line.setHeight(round(rect.height() * self._panel.fill_of(order)))
        painter.fillRect(line, color["phosphor"])

        gap = theme.space["space-2"]
        text_rect = rect.adjusted(LINE_WIDTH + gap, 0, -gap, 0)
        marks = "#" * index.data(LEVEL_ROLE) + " "
        align = Qt.AlignmentFlag.AlignVCenter | Qt.TextFlag.TextSingleLine
        painter.setFont(option.font)
        painter.setPen(color["phosphor" if current else "ink-muted"])
        painter.drawText(text_rect, align, marks)
        text_rect.setLeft(text_rect.left() + option.fontMetrics.horizontalAdvance(marks))
        painter.setPen(color["phosphor" if current else "ink"])
        text = option.fontMetrics.elidedText(
            index.data(), Qt.TextElideMode.ElideRight, text_rect.width()
        )
        painter.drawText(text_rect, align, text)
        if option.state & QStyle.StateFlag.State_HasFocus:
            painter.setPen(color["edge"])
            painter.drawRect(rect.adjusted(LINE_WIDTH, 0, -1, -1))
        painter.restore()


class TocPanel(QTreeWidget):
    headingActivated = pyqtSignal(str)  # heading id

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.current_index = -1
        self._fraction = 0.0
        self._at_end = False
        self._items: list[QTreeWidgetItem] = []  # document order
        self.setHeaderHidden(True)
        self.setUniformRowHeights(True)
        # The marks show the depth, so rows are flush and nothing collapses.
        self.setIndentation(0)
        self.setItemsExpandable(False)
        self.setExpandsOnDoubleClick(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAccessibleName("Contents")
        self.setItemDelegate(HeadingDelegate(self))
        self.itemActivated.connect(self._on_item)
        self.itemClicked.connect(self._on_item)

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.viewport().update()

    def set_headings(self, headings: list[tuple[int, str, str]]) -> None:
        """Rebuild from ``(level, id, text)`` tuples in document order."""
        self.clear()
        self._items = []
        self.current_index = -1
        # Stack of (level, item); a heading nests under the nearest shallower one.
        stack: list[tuple[int, QTreeWidgetItem]] = []
        for order, (level, anchor, text) in enumerate(headings):
            while stack and stack[-1][0] >= level:
                stack.pop()
            item = QTreeWidgetItem([text])
            item.setData(0, ANCHOR_ROLE, anchor)
            item.setData(0, LEVEL_ROLE, level)
            item.setData(0, ORDER_ROLE, order)
            item.setToolTip(0, text)
            if stack:
                stack[-1][1].addChild(item)
            else:
                self.addTopLevelItem(item)
            stack.append((level, item))
            self._items.append(item)
        self.expandAll()

    def set_reading(self, index: int, fraction: float, at_end: bool) -> None:
        """Mark heading ``index`` as current, ``fraction`` of its section read."""
        index = min(index, len(self._items) - 1)
        moved = index != self.current_index
        self.current_index = index
        self._fraction = min(max(fraction, 0.0), 1.0)
        self._at_end = at_end
        if moved and index >= 0:
            self.scrollToItem(self._items[index])
        self.viewport().update()

    def fill_of(self, order: int) -> float:
        """How much of row ``order``'s part of the line is filled, 0 to 1."""
        if self._at_end or order < self.current_index:
            return 1.0
        return self._fraction if order == self.current_index else 0.0

    def current_anchor(self) -> str | None:
        if self.current_index < 0:
            return None
        return self._items[self.current_index].data(0, ANCHOR_ROLE)

    def anchors(self) -> list[str]:
        """Heading ids in document order."""
        return [item.data(0, ANCHOR_ROLE) for item in self._items]

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        super().paintEvent(event)
        if not self._items:
            paint_placeholder(self, "Headings appear here", self.theme.space["space-1"])

    def _on_item(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        self.headingActivated.emit(item.data(0, ANCHOR_ROLE))
