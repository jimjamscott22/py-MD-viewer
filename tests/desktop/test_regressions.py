"""Desktop regression tests for bugs found in the December 2026 review."""

import errno
import subprocess
import sys

import pytest

from md_viewer_desktop import watcher_bridge
from md_viewer_desktop.editor import MarkdownEditor
from md_viewer_desktop.main_window import MainWindow
from md_viewer_desktop.settings import SessionTab
from md_viewer_desktop.single_instance import InstanceServer, encode_message
from md_viewer_desktop.theme import load_theme


@pytest.fixture
def window(qapp, settings, tmp_path):
    for name in ("a", "b", "c"):
        (tmp_path / f"{name}.md").write_text(f"# {name}\n", encoding="utf-8")
    window = MainWindow(qapp, load_theme(), settings)
    yield window
    window.close()
    window.deleteLater()
    qapp.processEvents()


def test_opening_a_file_survives_the_inotify_limit(window, tmp_path, monkeypatch, helpers):
    def fail(*_args):
        raise OSError(errno.ENOSPC, "inotify watch limit reached")

    monkeypatch.setattr(watcher_bridge, "start_watcher", fail)
    assert window.open_path(tmp_path / "a.md")
    assert "live reload is off" in window.status_label.text()
    assert helpers.wait_until(lambda: window.view.title() == "a.md")


def test_restored_background_tabs_load_when_first_shown(window, tmp_path, settings, helpers):
    settings.last_folder = tmp_path
    settings.tabs = [SessionTab(tmp_path, f"{name}.md") for name in ("a", "b", "c")]
    settings.active_tab = 1
    window.restore_session()
    first, second, third = window.views()
    assert helpers.wait_until(lambda: second.title() == "b.md")
    assert first.deferred and third.deferred
    assert third.url().isEmpty()

    (tmp_path / "c.md").write_text("---\ntitle: fresh\n---\n", encoding="utf-8")
    window.tabs.setCurrentWidget(third)
    assert helpers.wait_until(lambda: third.title() == "fresh")
    assert [tab.path for tab in settings.tabs] == ["a.md", "b.md", "c.md"]


def test_editor_text_keeps_no_break_spaces(qapp):
    editor = MarkdownEditor("a\u00a0b\nc", "1:1", load_theme())
    assert editor.text() == "a\u00a0b\nc"


def test_hidden_search_panel_does_not_search(window, tmp_path, monkeypatch):
    window.open_path(tmp_path)
    window.search_panel.edit.setText("needle")
    calls = []
    monkeypatch.setattr(window.search_panel, "refresh", lambda: calls.append(1))
    window._on_file_changed(window.base_dir, "a.md", "file_modified")
    assert calls == []
    window._on_search_dock_visible(True)
    assert calls == [1]


def test_unchanged_tree_is_not_rebuilt(window, tmp_path):
    window.open_path(tmp_path)
    item = window.tree._items["a.md"]
    window._refresh_tree()
    assert window.tree._items["a.md"] is item


def test_handoff_works_without_loading_the_browser_engine(qapp, tmp_path, helpers):
    name = f"md-viewer-test-{tmp_path.name}"
    server = InstanceServer(name)
    received = []
    server.pathsReceived.connect(received.append)
    assert server.listen()
    target = tmp_path / "a.md"
    script = (
        "import sys; from pathlib import Path\n"
        "from md_viewer_desktop.single_instance import send_to_running\n"
        f"ok = send_to_running([Path({str(target)!r})], {name!r})\n"
        "sys.exit(0 if ok and 'PyQt6.QtWebEngineCore' not in sys.modules else 1)"
    )
    process = subprocess.Popen([sys.executable, "-c", script])
    try:
        assert helpers.wait_until(lambda: process.poll() is not None)
    finally:
        process.kill()
        server.close()
    assert process.returncode == 0
    assert received == [[target]]
    assert encode_message([target]).endswith(b"\n")
