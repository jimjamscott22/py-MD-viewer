"""Text for one list row: wrapped to a few lines, with some words marked."""

from __future__ import annotations

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QPainter, QTextCharFormat, QTextLayout, QTextOption


def _utf16(text: str) -> int:
    """Length as Qt counts it: characters outside the BMP take two units."""
    return sum(2 if ord(char) > 0xFFFF else 1 for char in text)


class RowText:
    """``text`` laid out in ``width`` pixels; the last allowed line is elided.

    ``marks`` are ``(start, end)`` character ranges drawn bold in their own colour.
    """

    def __init__(
        self, text: str, font: QFont, width: int, *, max_lines: int = 2,
        marks: list[tuple[int, int]] | None = None,
    ):
        self._font = font
        self._width = max(width, 1)
        self._marks = [(_utf16(text[:start]), _utf16(text[start:end])) for start, end in marks or []]
        self._line_height = QFontMetrics(font).lineSpacing()
        self._layout = self._lay_out(text)
        if self._layout.lineCount() > max_lines:
            line = self._layout.lineAt(max_lines - 1)
            units = text.encode("utf-16-le", "surrogatepass")
            head, rest = (
                part.decode("utf-16-le", "surrogatepass")
                for part in (units[: line.textStart() * 2], units[line.textStart() * 2 :])
            )
            bold = QFont(font)
            bold.setBold(bool(self._marks) or font.bold())  # marked words may be wider
            rest = QFontMetrics(bold).elidedText(rest, Qt.TextElideMode.ElideRight, self._width)
            self._layout = self._lay_out(head + rest)
        self._lines = min(self._layout.lineCount(), max_lines)

    @property
    def line_count(self) -> int:
        return self._lines

    @property
    def height(self) -> int:
        return self._lines * self._line_height

    def text(self) -> str:
        """What is shown, including any ellipsis."""
        return self._layout.text()

    def draw(self, painter: QPainter, x: int, y: int, color: QColor, mark_color: QColor | None = None) -> None:
        painter.setPen(color)
        extra = []
        if mark_color is not None:
            marked = QTextCharFormat()
            marked.setForeground(mark_color)
            extra = self._ranges(marked)
        for number in range(self._lines):
            self._layout.lineAt(number).setPosition(QPointF(0, number * self._line_height))
        self._layout.draw(painter, QPointF(x, y), extra)

    def _ranges(self, text_format: QTextCharFormat) -> list[QTextLayout.FormatRange]:
        ranges = []
        for start, length in self._marks:
            item = QTextLayout.FormatRange()
            item.start, item.length, item.format = start, length, text_format
            ranges.append(item)
        return ranges

    def _lay_out(self, text: str) -> QTextLayout:
        layout = QTextLayout(text, self._font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        bold = QTextCharFormat()
        bold.setFontWeight(QFont.Weight.Bold)
        layout.setFormats(self._ranges(bold))
        layout.beginLayout()
        while (line := layout.createLine()).isValid():
            line.setLineWidth(self._width)
        layout.endLayout()
        return layout
