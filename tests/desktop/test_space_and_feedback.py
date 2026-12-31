"""Side panels that make room, wrapped rows, and status messages that expire."""

import pytest
from PyQt6 import sip
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QLabel

from md_viewer_desktop import status_messages
from md_viewer_desktop.main_window import SEARCH_TAB, MainWindow
from md_viewer_desktop.row_text import RowText
from md_viewer_desktop.status_messages import StatusMessages
from md_viewer_desktop.theme import load_theme

LONG_HEADING = "Including the development dependencies and everything else that is needed"


@pytest.fixture
def make_window(qapp, settings, tmp_path):
    (tmp_path / "a.md").write_text(f"# A\n\n## {LONG_HEADING}\n\nneedle\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("# B\n", encoding="utf-8")
    windows = []

    def make(width=1200):
        win = MainWindow(qapp, load_theme(), settings)
        win.base = tmp_path
        if width:
            win.resize(width, 700)
        win.show()
        qapp.processEvents()
        windows.append(win)
        return win

    yield make
    for win in windows:
        if not sip.isdeleted(win):
            win.close()
            sip.delete(win)


@pytest.fixture
def resize(qapp, helpers):
    def to(window, width):
        window.resize(width, 700)
        helpers.wait_until(lambda: False, 60)

    return to


def panels(window):
    return not window.files_dock.isHidden(), not window.toc_dock.isHidden()


# ── Panels ──────────────────────────────────────────────────────────


def test_contents_then_files_give_way_and_return(make_window, resize):
    window = make_window()
    widths = window.files_dock.width(), window.toc_dock.width()
    assert panels(window) == (True, True)
    resize(window, 800)
    assert panels(window) == (True, False)
    resize(window, 600)
    assert panels(window) == (False, False)
    resize(window, 1200)
    assert panels(window) == (True, True)
    assert (window.files_dock.width(), window.toc_dock.width()) == widths


def test_editing_needs_more_room(make_window, resize):
    window = make_window()
    window.open_path(window.base / "a.md")
    resize(window, 800)
    window.toggle_editor()
    assert panels(window) == (False, False)
    window.toggle_editor()
    assert panels(window) == (True, False)


def test_closed_panel_stays_closed(make_window, resize):
    window = make_window()
    window.toggle_files_action.trigger()
    resize(window, 600)
    resize(window, 1200)
    assert panels(window) == (False, True)


def test_panel_opened_in_a_narrow_window_stays(make_window, resize):
    window = make_window()
    resize(window, 700)
    assert panels(window) == (False, False)
    window.toggle_toc_action.trigger()
    assert panels(window) == (False, True)
    resize(window, 650)
    assert panels(window) == (False, True)
    resize(window, 1200)
    assert panels(window) == (True, True)
    resize(window, 700)  # there was room again, so the usual rule is back
    assert panels(window) == (False, False)


def test_panels_hidden_for_room_are_saved_as_open(make_window, resize):
    window = make_window()
    resize(window, 600)
    window.close()
    again = make_window(None)
    assert again.width() == 600
    assert panels(again) == (False, False)
    resize(again, 1200)
    assert panels(again) == (True, True)


def test_saved_panel_widths_count_at_startup(make_window, qapp, resize):
    from PyQt6.QtCore import Qt

    window = make_window()
    window.resizeDocks([window.files_dock], [600], Qt.Orientation.Horizontal)
    qapp.processEvents()
    assert window.files_dock.width() == 600
    window.close()
    again = make_window(1200)  # 600 + 240 leaves too little for the document
    assert panels(again) == (True, False)
    resize(again, 700)
    assert panels(again) == (False, False)
    resize(again, 1400)
    assert panels(again) == (True, True)
    assert again.files_dock.width() == 600


# ── Files and Search tabs ───────────────────────────────────────────


def test_search_shares_the_left_panel(make_window):
    window = make_window()
    assert not window.toggle_search_action.isChecked()
    window.toggle_files_action.trigger()
    window.open_content_search()
    assert panels(window)[0] and window.side_tabs.currentIndex() == SEARCH_TAB
    assert window.search_panel.isVisible() and not window.tree.isVisible()
    assert window.toggle_search_action.isChecked()
    window.toggle_search_action.trigger()
    assert not panels(window)[0] and not window.toggle_search_action.isChecked()
    window.toggle_files_action.trigger()
    assert window.tree.isVisible()


def test_layout_saved_by_the_previous_version_is_restored(make_window, settings, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QDockWidget, QMainWindow, QTextEdit

    old = QMainWindow()
    old.setCentralWidget(QTextEdit())
    left, right = Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea
    for name, area in (("files-dock", left), ("toc-dock", right), ("search-dock", left)):
        dock = QDockWidget(name, old)
        dock.setObjectName(name)
        old.addDockWidget(area, dock)
    old.resize(1200, 700)
    old.show()
    qapp.processEvents()
    settings.window_state, settings.geometry = old.saveState(), old.saveGeometry()
    sip.delete(old)
    window = make_window(1200)  # the headless screen clamps restored sizes to 800
    assert panels(window) == (True, True)
    assert window.files_dock.height() > 500


# ── Rows ────────────────────────────────────────────────────────────


def test_long_heading_wraps(make_window, helpers):
    window = make_window()
    window.open_path(window.base / "a.md")
    assert helpers.wait_until(lambda: len(window.toc.anchors()) == 2)
    helpers.wait_until(lambda: False, 60)
    short, long = (window.toc.visualItemRect(item).height() for item in window.toc._items)
    assert long == short + window.toc.fontMetrics().lineSpacing()


@pytest.mark.parametrize("text", ["word " * 60, "x" * 300, "😀 wide " * 40])
def test_row_text_stops_at_two_lines(qapp, text):
    row = RowText(text, QFont(), 120, marks=[(0, 2)])
    assert row.line_count == 2
    assert row.text().endswith("…")
    assert RowText("short", QFont(), 120).line_count == 1
    assert RowText("", QFont(), 0).line_count == 1


# ── Status bar ──────────────────────────────────────────────────────


def test_messages_expire_but_errors_stay(qapp, helpers, monkeypatch):
    monkeypatch.setattr(status_messages, "CLEAR_AFTER_MS", 30)
    label = QLabel()
    status = StatusMessages(label)
    status.set_idle("editing · a.md")
    status.show("saved")
    assert label.text() == "saved"
    status.set_idle("editing · b.md")
    assert label.text() == "saved"
    assert helpers.wait_until(lambda: label.text() == "editing · b.md", 1000)
    for kwargs in ({"state": "error"}, {"state": "warning"}, {"keep": True}):
        status.show("saved")
        status.show("stays", **kwargs)
        helpers.wait_until(lambda: False, 100)
        assert label.text() == "stays"
    status.dismiss()
    assert label.text() == "editing · b.md" and label.property("state") == ""


def test_editing_shows_only_while_editing(make_window):
    window = make_window()
    window.open_path(window.base / "a.md")
    window.toggle_editor()
    assert window.status_label.text() == "editing · a.md"
    window.open_path(window.base / "b.md")
    window.tabs.setCurrentIndex(1)
    window._status.dismiss()
    assert window.status_label.text() == ""
    window.tabs.setCurrentIndex(0)
    assert window.status_label.text() == "editing · a.md"
    window.toggle_editor()
    assert window.status_label.text() == ""


def test_live_reload_warning_comes_back_after_messages(make_window, monkeypatch):
    from md_viewer_desktop.watcher_bridge import WatcherBridge

    start = WatcherBridge.start

    def limited(self, root):
        start(self, root)
        self.warning = "live reload is off"

    monkeypatch.setattr(WatcherBridge, "start", limited)
    window = make_window()
    window.open_path(window.base / "a.md")
    window.open_path(window.base / "b.md")
    window.tabs.setCurrentIndex(0)
    assert window.status_label.text() == "live reload is off"
    assert window.status_label.property("state") == "warning"
    window.show_status("saved")
    window._status.dismiss()
    assert window.status_label.text() == "live reload is off"
