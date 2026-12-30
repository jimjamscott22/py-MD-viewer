"""Debounced folder content search, with cancellable background workers."""

from __future__ import annotations

import re
from itertools import groupby
from pathlib import Path
from threading import Event

from PyQt6.QtCore import QEvent, QModelIndex, QObject, QRect, QRunnable, QSize, QThreadPool, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QLabel,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from md_preview_core.files import search_content

from .row_text import RowText
from .theme import Theme

HIT_ROLE = Qt.ItemDataRole.UserRole  # the search hit; unset on file rows
LINE_NUMBER_DIGITS = 4
CONTEXT_CHARS = 40  # a match further in than this starts the row
MAX_ROW_CHARS = 300


class SearchSignals(QObject):
    finished = pyqtSignal(int, object, str)


class SearchWorker(QRunnable):
    def __init__(self, root: Path, query: str, generation: int, cancelled: Event):
        super().__init__()
        self.root, self.query, self.generation, self.cancelled = root, query, generation, cancelled
        self.signals = SearchSignals()

    def run(self) -> None:
        try:
            result = search_content(self.root, self.query, cancelled=self.cancelled.is_set)
            error = ""
        except Exception as exc:
            result, error = {}, str(exc)
        if not self.cancelled.is_set():
            self.signals.finished.emit(self.generation, result, error)


class ResultDelegate(QStyledItemDelegate):
    """Draws a file name, or a matching line with the matches marked."""

    def __init__(self, panel: "SearchPanel"):
        super().__init__(panel)
        self._panel = panel

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:  # noqa: N802
        row, _ = self._row(option.font, index)
        return QSize(0, row.height + self._panel.theme.space["space-2"])

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        theme = self._panel.theme
        color = {name: QColor(value) for name, value in theme.color.items()}
        rect, gap = option.rect, theme.space["space-1"]
        row, left = self._row(option.font, index)
        painter.save()
        if index.data(HIT_ROLE) is None:
            row.draw(painter, rect.left() + left, rect.top() + gap, color["ink"])
        else:
            if option.state & (QStyle.StateFlag.State_MouseOver | QStyle.StateFlag.State_Selected):
                painter.fillRect(rect, color["panel"])
            painter.setFont(option.font)
            painter.setPen(color["ink-muted"])
            number = QRect(rect.left(), rect.top() + gap, left - gap * 2, option.fontMetrics.lineSpacing())
            painter.drawText(number, Qt.AlignmentFlag.AlignRight, str(index.data(HIT_ROLE)["line_number"]))
            row.draw(painter, rect.left() + left, rect.top() + gap, color["ink"], color["phosphor"])
            if option.state & QStyle.StateFlag.State_HasFocus:
                painter.setPen(color["edge"])
                painter.drawRect(rect.adjusted(0, 0, -1, -1))
        painter.restore()

    def _row(self, font: QFont, index: QModelIndex) -> tuple[RowText, int]:
        """The row's text and how far in it starts."""
        gap = self._panel.theme.space["space-1"]
        width = self._panel.results.viewport().width()
        hit = index.data(HIT_ROLE)
        if hit is None:
            bold = QFont(font)
            bold.setBold(True)
            return RowText(index.data(), bold, width - gap * 2), gap
        left = QFontMetrics(font).horizontalAdvance("0" * LINE_NUMBER_DIGITS) + gap * 3
        text, marks = matching_text(hit["source_line"], self._panel.query)
        return RowText(text, font, width - left - gap, marks=marks), left


def matching_text(line: str, query: str) -> tuple[str, list[tuple[int, int]]]:
    """``line`` cut to start near its first match, and where the matches are."""
    line = line.strip()
    pattern = re.compile(re.escape(query.strip()), re.IGNORECASE)
    first = pattern.search(line)
    if first is not None and first.start() > CONTEXT_CHARS:
        line = "…" + line[first.start() - CONTEXT_CHARS // 2 :]
    line = line[:MAX_ROW_CHARS]
    return line, [match.span() for match in pattern.finditer(line) if match.group()]


class SearchPanel(QWidget):
    resultActivated = pyqtSignal(object, object, str)  # root, result, query

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self.theme = theme
        self.root: Path | None = None
        self._generation = 0
        self._cancelled = Event()
        self.query = ""
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.edit = QLineEdit(self)
        self.edit.setPlaceholderText("Search Markdown contents…")
        self.edit.setAccessibleName("Search folder contents")
        self.edit.setClearButtonEnabled(True)
        self.scope = QLabel("Open a folder to search", self)
        self.scope.setWordWrap(True)
        self.status = QLabel("Enter at least 2 characters", self)
        for label in (self.scope, self.status):
            label.setProperty("muted", True)
        self.results = QTreeWidget(self)
        self.results.setAccessibleName("Content search results")
        self.results.setHeaderHidden(True)
        self.results.setIndentation(0)
        self.results.setItemsExpandable(False)
        self.results.setExpandsOnDoubleClick(False)
        self.results.setMouseTracking(True)
        self.results.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.results.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.results.setItemDelegate(ResultDelegate(self))
        self.results.viewport().installEventFilter(self)
        for widget in (self.edit, self.scope, self.status, self.results):
            layout.addWidget(widget)
        layout.setStretchFactor(self.results, 1)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(300)
        self._timer.timeout.connect(self._start_search)
        self.edit.textChanged.connect(self.refresh)
        self.results.itemActivated.connect(self._activate)
        self.results.itemClicked.connect(self._activate)

    def set_root(self, root: Path) -> None:
        self.root = root
        self.scope.setText(f"in {root.name or root}")
        self.scope.setToolTip(str(root))
        self.refresh()

    def refresh(self) -> None:
        self.cancel()
        self.results.clear()
        if self.root is None:
            self.status.setText("Open a folder to search")
        elif len(self.edit.text()) < 2:
            self.status.setText("Enter at least 2 characters")
        else:
            self.status.setText("Searching…")
            self._timer.start()

    def cancel(self) -> None:
        self._timer.stop()
        self._cancelled.set()
        self._generation += 1

    def _start_search(self) -> None:
        if self.root is None or len(self.edit.text()) < 2:
            return
        self._cancelled = Event()
        self.query = self.edit.text()
        worker = SearchWorker(self.root, self.query, self._generation, self._cancelled)
        worker.signals.finished.connect(self._finished, Qt.ConnectionType.QueuedConnection)
        QThreadPool.globalInstance().start(worker)

    def _finished(self, generation: int, result: dict, error: str) -> None:
        if generation != self._generation:
            return
        self.results.clear()
        if error:
            self.status.setText(f"search failed: {error}")
            return
        for path, hits in groupby(result["results"], key=lambda hit: hit["path"]):
            file_item = QTreeWidgetItem(self.results, [path])
            file_item.setFlags(Qt.ItemFlag.ItemIsEnabled)
            file_item.setToolTip(0, path)
            for hit in hits:
                item = QTreeWidgetItem(file_item, [f"{hit['line_number']}: {hit['source_line'].strip()}"])
                item.setData(0, HIT_ROLE, hit)
                item.setToolTip(0, f"{path}:{hit['line_number']}\n{hit['snippet']}")
        self.results.expandAll()
        count = len(self.hits())
        self.status.setText(
            "Showing first 50 matches" if result["truncated"] else
            (f"{count} matching lines" if count else "No matches")
        )

    def hits(self) -> list[QTreeWidgetItem]:
        """The matching lines, in the order shown."""
        files = (self.results.topLevelItem(i) for i in range(self.results.topLevelItemCount()))
        return [file.child(i) for file in files for i in range(file.childCount())]

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.results.viewport().update()

    def eventFilter(self, _watched: QObject, event: QEvent) -> bool:  # noqa: N802 (Qt API)
        if event.type() == QEvent.Type.Resize:
            self.results.scheduleDelayedItemsLayout()  # row heights depend on the width
        return False

    def _activate(self, item: QTreeWidgetItem, _column: int = 0) -> None:
        hit = item.data(0, HIT_ROLE)
        if self.root is not None and hit is not None:
            self.resultActivated.emit(self.root, hit, self.query)
