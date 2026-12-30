"""The window's single top row: menus, file path and the main actions."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QAction, QColor, QPainter
from PyQt6.QtWidgets import QHBoxLayout, QMenuBar, QPushButton, QSizePolicy, QToolButton, QWidget

from .icons import ICON_SIZE
from .theme import Theme

SEPARATOR = " / "


class PathLabel(QWidget):
    """``folder / folder / name``, centred; the folders give way first."""

    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self._folders = ""
        self._name = ""
        self._theme = theme
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)

    def set_theme(self, theme: Theme) -> None:
        self._theme = theme
        self.update()

    def set_path(self, folders: list[str], name: str) -> None:
        self._folders = "".join(f"{folder}{SEPARATOR}" for folder in folders)
        self._name = name
        self.setAccessibleName(self.text())
        self.setToolTip(self.text())
        self.update()

    def text(self) -> str:
        return self._folders + self._name

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(0, self.fontMetrics().height())

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt API)
        return QSize(self.fontMetrics().horizontalAdvance(self.text()), self.fontMetrics().height())

    def paintEvent(self, _event) -> None:  # noqa: N802 (Qt API)
        metrics = self.fontMetrics()
        name = metrics.elidedText(self._name, Qt.TextElideMode.ElideMiddle, self.width())
        room = self.width() - metrics.horizontalAdvance(name)
        folders = self._folders
        if metrics.horizontalAdvance(folders) > room:
            folders = metrics.elidedText(folders, Qt.TextElideMode.ElideLeft, room)
        folders_width = metrics.horizontalAdvance(folders)
        x = (self.width() - folders_width - metrics.horizontalAdvance(name)) // 2
        baseline = (self.height() - metrics.height()) // 2 + metrics.ascent()
        painter = QPainter(self)
        painter.setPen(QColor(self._theme.color["ink-muted"]))
        painter.drawText(x, baseline, folders)
        painter.setPen(QColor(self._theme.color["ink"]))
        painter.drawText(x + folders_width, baseline, name)


class TopBar(QWidget):
    def __init__(self, theme: Theme, parent=None):
        super().__init__(parent)
        self.setObjectName("top-bar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._space = theme.space
        self.menu_bar = QMenuBar(self)
        self.menu_bar.setNativeMenuBar(False)
        self.menu_bar.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        self.path = PathLabel(theme, self)

    def build(
        self, *, files: QAction, find: QAction, contents: QAction, edit: QAction, save: QAction
    ) -> None:
        """Lay out the row once the menus have created their actions."""
        self.edit_button = self._push_button("Edit", edit, primary=True)
        self.save_button = self._push_button("Save", save, primary=True)
        self.done_button = self._push_button("Done", edit)
        self.done_button.setToolTip("Close the editor (Ctrl+E)")
        layout = QHBoxLayout(self)
        margin = self._space["space-2"]
        layout.setContentsMargins(margin, self._space["space-1"], margin, self._space["space-1"])
        layout.setSpacing(margin)
        layout.addWidget(self._icon_button(files))
        layout.addWidget(self.menu_bar)
        layout.addWidget(self.path, 1)
        layout.addWidget(self._icon_button(find))
        for button in (self.done_button, self.save_button, self.edit_button):
            layout.addWidget(button)
        layout.addWidget(self._icon_button(contents))
        self.set_mode(has_document=False, editing=False)

    def set_mode(self, *, has_document: bool, editing: bool) -> None:
        """One main action at a time: Edit while reading, Save while editing."""
        self.edit_button.setVisible(has_document and not editing)
        self.save_button.setVisible(editing)
        self.done_button.setVisible(editing)

    def _icon_button(self, action: QAction) -> QToolButton:
        button = QToolButton(self)
        button.setDefaultAction(action)
        button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        button.setIconSize(QSize(ICON_SIZE, ICON_SIZE))
        button.setAccessibleName(action.text().replace("&", ""))
        return button

    def _push_button(self, text: str, action: QAction, *, primary: bool = False) -> QPushButton:
        button = QPushButton(text, self)
        button.setProperty("primary", primary)
        # A click must not take the keyboard away from the editor.
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        button.setToolTip(f"{text} ({action.shortcut().toString()})")
        button.clicked.connect(action.trigger)
        return button
