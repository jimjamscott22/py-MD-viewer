"""Window layout: tabs over the editor, top bar, contents line, start screen."""

import json
import os
from itertools import combinations
from pathlib import Path

import pytest
from PyQt6 import sip
from PyQt6.QtCore import Qt, QUrl
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QLabel

from md_viewer_desktop.document_tabs import DocumentTabs
from md_viewer_desktop.document_view import resolve_request, start_path, start_url
from md_viewer_desktop.main_window import MainWindow
from md_viewer_desktop.theme import contrast_ratio, load_named_theme, load_theme

LONG = "# Top\n\n" + "".join(f"## Part {n}\n\n" + "text\n\n" * 20 for n in range(1, 5)) + "## Last\n\nend\n"
ODD_NAME = "a & <b> #1 +2%.md"


@pytest.fixture
def window(qapp, settings, tmp_path):
    (tmp_path / "long.md").write_text(LONG, encoding="utf-8")
    (tmp_path / "plain.md").write_text("no headings here\n", encoding="utf-8")
    (tmp_path / "short.md").write_text("# One\n\n## Two\n", encoding="utf-8")
    (tmp_path / ODD_NAME).write_text("# Odd\n", encoding="utf-8")
    win = MainWindow(qapp, load_theme(), settings)
    win.resize(1200, 800)
    win.show()
    win.base = tmp_path
    yield win
    win.close()
    sip.delete(win)


def open_and_wait(window, helpers, name):
    window.open_path(window.base / name)
    assert helpers.wait_until(lambda: window.view.url().path().endswith(".md"))
    assert helpers.wait_until(lambda: "word" in window.stats_label.text())


def click(window, helpers, script):
    helpers.run_js(window.view.page(), script)


# ── Tabs ────────────────────────────────────────────────────────────


@pytest.fixture
def tabs(qapp):
    widget = DocumentTabs(QLabel("side"), QLabel("footer"))
    for name in "abc":
        widget.addTab(QLabel(name), name)
    yield widget
    sip.delete(widget)


def labels(tabs):
    return [(tabs.tabText(i), tabs.widget(i).text()) for i in range(tabs.count())]


def shown(tabs):
    return tabs.currentWidget().text(), tabs._stack.currentWidget().text()


def test_moved_tabs_keep_their_pages(tabs):
    tabs.setCurrentIndex(0)
    tabs.tabBar().moveTab(0, 2)
    assert labels(tabs) == [("b", "b"), ("c", "c"), ("a", "a")]
    assert shown(tabs) == ("a", "a")
    tabs.setCurrentIndex(0)
    assert shown(tabs) == ("b", "b")


@pytest.mark.parametrize("current, closed, expected", [(2, 0, "c"), (1, 1, "c"), (2, 2, "b"), (0, 2, "a")])
def test_closing_a_tab_keeps_bar_and_page_together(tabs, current, closed, expected):
    tabs.setCurrentIndex(current)
    page = tabs.widget(closed)
    tabs.removeTab(closed)
    assert tabs.indexOf(page) == -1
    assert shown(tabs) == (expected, expected)
    assert all(text == name for text, name in labels(tabs))


def test_tab_bar_spans_editor_and_preview(window):
    window.open_path(window.base / "short.md")
    before = window.tabs.tabBar().width()
    window.toggle_editor()
    assert window.editor_stack.isVisible()
    assert window.tabs.tabBar().width() == before == window.splitter.width()


# ── Top bar and status bar ──────────────────────────────────────────


def test_top_bar_follows_the_document(window):
    bar = window.top_bar
    assert not bar.edit_button.isVisible() and not bar.save_button.isVisible()
    window.open_path(window.base / "short.md")
    assert bar.path.text() == f"{window.base.name} / short.md"
    assert bar.edit_button.isVisible() and not bar.save_button.isVisible()
    bar.edit_button.click()
    assert window.view.editor is not None
    assert bar.save_button.isVisible() and not bar.edit_button.isVisible()
    bar.done_button.click()
    assert window.view.editor is None
    assert bar.edit_button.isVisible() and not bar.done_button.isVisible()


def test_actions_moved_off_the_toolbar_keep_menu_and_shortcut(window):
    in_menus = [a for menu in window.top_bar.menu_bar.actions() for a in menu.menu().actions()]
    for action in (
        window.open_action, window.open_folder_action, window.reload_action, window.save_action,
        window.zoom_in_action, window.zoom_out_action, window.print_action,
    ):
        assert action in in_menus
        assert not action.shortcut().isEmpty()
    assert window.export_pdf_action in in_menus


def test_status_bar_counts_words(window, helpers):
    open_and_wait(window, helpers, "plain.md")
    assert window.stats_label.text() == "3 words · 1 min read"
    window.close_tab(0)
    assert window.stats_label.text() == ""


def test_open_editor_follows_theme(window):
    window.open_path(window.base / "short.md")
    window.toggle_editor()
    window.set_theme("paper")
    color = window.view.editor._highlighter._formats["heading"].foreground().color().name()
    assert color == load_named_theme("paper").color["ink"]
    assert not window.view.editor.dirty


# ── Contents line ───────────────────────────────────────────────────


def test_reading_line_follows_scrolling(window, helpers):
    open_and_wait(window, helpers, "long.md")
    assert helpers.wait_until(lambda: window.toc.current_anchor() == "top")
    assert window.toc.fill_of(5) == 0
    click(window, helpers, "window.scrollTo({top: 1e6, behavior: 'instant'})")
    assert helpers.wait_until(lambda: window.toc.current_anchor() == "last")
    assert helpers.wait_until(lambda: window.toc.fill_of(5) == 1)


def test_clicked_heading_stays_current_until_scrolled(window, helpers):
    open_and_wait(window, helpers, "long.md")
    assert helpers.wait_until(lambda: window.toc.current_anchor() == "top")
    window.toc.headingActivated.emit("part-4")
    assert helpers.wait_until(lambda: window.toc.current_anchor() == "part-4")
    helpers.wait_until(lambda: False, 1200)  # let the smooth scroll settle
    assert window.toc.current_anchor() == "part-4"
    click(window, helpers, "window.scrollTo({top: 0, behavior: 'instant'})")
    assert helpers.wait_until(lambda: window.toc.current_anchor() == "top")


def test_contents_without_scrolling_or_headings(window, helpers):
    open_and_wait(window, helpers, "short.md")
    assert helpers.wait_until(lambda: window.toc.current_anchor() == "one")
    assert window.toc.fill_of(1) == 1  # it all fits, so it is all read
    open_and_wait(window, helpers, "plain.md")
    assert helpers.wait_until(lambda: window.toc.anchors() == [])
    window.toc.set_reading(3, 0.5, False)  # a late reply for the previous page
    assert window.toc.current_anchor() is None


# ── Start screen ────────────────────────────────────────────────────


def test_start_screen_opens_recent_files(window, helpers):
    window.open_path(window.base / ODD_NAME)
    window.close_tab(0)
    recent = "document.querySelector('.start-recent')"
    assert helpers.wait_until(lambda: window.view.url().path() == "/welcome")
    assert helpers.wait_until(lambda: helpers.run_js(window.view.page(), f"!!{recent}"))
    assert helpers.run_js(window.view.page(), f"{recent}.querySelector('strong').textContent") == ODD_NAME
    click(window, helpers, f"{recent}.click()")
    assert helpers.wait_until(lambda: window.view.current_path == ODD_NAME)


def test_start_screen_buttons(window, helpers, monkeypatch):
    calls = []
    monkeypatch.setattr(window, "choose_file", lambda: calls.append("file"))
    monkeypatch.setattr(window, "choose_folder", lambda: calls.append("folder"))
    assert helpers.wait_until(
        lambda: helpers.run_js(window.view.page(), "document.querySelectorAll('.start-button').length") == 2
    )
    for index, expected in enumerate(["file", "folder"]):
        click(window, helpers, f"document.querySelectorAll('.start-button')[{index}].click()")
        assert helpers.wait_until(lambda: calls[-1:] == [expected])


def test_documents_cannot_use_start_screen_actions(window, helpers):
    target = window.base / "short.md"
    (window.base / "evil.md").write_text(f"[x]({start_url('recent', target)})\n", encoding="utf-8")
    open_and_wait(window, helpers, "evil.md")
    click(window, helpers, "document.querySelector('.markdown-body a').click()")
    assert helpers.wait_until(lambda: "link blocked" in window.status_label.text())
    assert window.view.current_path == "evil.md"


@pytest.mark.parametrize("key", ["terminal", "amber", "dracula", "nord", "paper"])
def test_theme_recolours_window_and_page_alike(window, qapp, helpers, key):
    open_and_wait(window, helpers, "short.md")
    window.set_theme(key)
    color = load_named_theme(key).color
    assert f"background: {color['ground']}" in qapp.styleSheet()
    assert window.toc.theme.color == color
    ground = helpers.run_js(
        window.view.page(), "getComputedStyle(document.documentElement).getPropertyValue('--color-bg').trim()"
    )
    assert ground == color["ground"]


def test_neighbouring_code_blocks_keep_a_gap(window, helpers):
    (window.base / "code.md").write_text("```python\na = 1\n```\n\n```json\n{}\n```\n")
    open_and_wait(window, helpers, "code.md")
    gap = helpers.run_js(
        window.view.page(),
        "(() => { const [a, b] = [...document.querySelectorAll('.codehilite')].map(e => e.getBoundingClientRect());"
        " return b.top - a.bottom; })()",
    )
    assert gap >= 16


# ── Review fixes ────────────────────────────────────────────────────


@pytest.mark.parametrize("name", [ODD_NAME, "caf\u00e9 \u65e5.md", os.fsdecode(b"caf\xe9.md")])
def test_start_address_keeps_any_file_name(name):
    path = Path("/tmp") / name
    assert start_path(QUrl(start_url("recent", path))) == str(path)
    page = resolve_request(None, "app", "/welcome", "", None, [path]).body.decode("utf-8")
    assert "start-recent" in page


def test_start_screen_survives_a_file_name_that_is_not_utf8(window, helpers):
    path = window.base / os.fsdecode(b"caf\xe9.md")
    try:
        path.write_text("# hi\n", encoding="utf-8")
    except OSError:
        pytest.skip("this file system only takes UTF-8 names")
    window._settings.add_recent_file(path)
    window.view.show_welcome()
    names = "[...document.querySelectorAll('.start-recent strong')].map(e => e.textContent).join()"
    assert helpers.wait_until(lambda: helpers.run_js(window.view.page(), names) == "caf\ufffd.md")


def test_unreadable_recent_file_is_left_out(window, monkeypatch):
    blocked, fine = window.base / "short.md", window.base / "plain.md"
    window._settings.recent_files = [blocked, fine]
    is_file = Path.is_file

    def strict(self, **kwargs):  # Python < 3.14, in a folder that can't be entered
        if self == blocked:
            raise PermissionError(13, "Permission denied")
        return is_file(self, **kwargs)

    monkeypatch.setattr(Path, "is_file", strict)
    assert window._recent_files() == [fine]


def test_clicking_save_leaves_the_keyboard_in_the_editor(window, qapp, helpers):
    window.open_path(window.base / "short.md")
    window.activateWindow()
    window.toggle_editor()
    editor = window.view.editor
    assert helpers.wait_until(editor.hasFocus)
    QTest.keyClicks(editor, "x")
    QTest.mouseClick(window.top_bar.save_button, Qt.MouseButton.LeftButton)
    assert not editor.dirty
    assert qapp.focusWidget() is editor


def test_heading_clicked_twice_lets_go_when_the_page_scrolls(window, helpers):
    open_and_wait(window, helpers, "long.md")
    page = window.view.page()
    for _ in range(2):
        window.toc.headingActivated.emit("part-2")
        assert helpers.wait_until(lambda: window.toc.current_anchor() == "part-2")
        helpers.wait_until(lambda: False, 1200)  # let the smooth scroll settle
    helpers.run_js(page, "window.scrollTo({top: 1e6, behavior: 'instant'})")
    assert helpers.wait_until(lambda: window.toc.current_anchor() == "last")


@pytest.mark.parametrize("key", ["jamielab", "terminal", "amber", "dracula", "nord"])
def test_pie_slices_are_distinct_and_labelled_readably(window, helpers, key):
    slices = "".join(f'  "s{n}" : 10\n' for n in range(12))
    (window.base / "pie.md").write_text(f"# P\n\n```mermaid\npie\n{slices}```\n", encoding="utf-8")
    window.set_theme(key)
    open_and_wait(window, helpers, "pie.md")
    script = (
        "JSON.stringify([...document.querySelectorAll('.pieCircle')].map(e =>"
        " getComputedStyle(e).fill.match(/\\d+/g).map(Number)))"
    )
    assert helpers.wait_until(lambda: len(json.loads(helpers.run_js(window.view.page(), script) or "[]")) == 12)
    fills = json.loads(helpers.run_js(window.view.page(), script))
    for a, b in combinations(fills, 2):
        assert sum((x - y) ** 2 for x, y in zip(a, b)) ** 0.5 > 25, (a, b)
    ground = load_named_theme(key).color["ground"]
    for fill in fills:
        assert contrast_ratio("#" + "".join(f"{v:02x}" for v in fill), ground) >= 3


def test_finished_gantt_task_text_is_readable(window, helpers):
    (window.base / "gantt.md").write_text(
        "# G\n\n```mermaid\ngantt\n dateFormat YYYY-MM-DD\n section S\n Done :done, d1, 2026-01-02, 9d\n```\n",
        encoding="utf-8",
    )
    window.set_theme("terminal")
    open_and_wait(window, helpers, "gantt.md")
    script = (
        "(() => { const hex = e => '#' + getComputedStyle(e).fill.match(/\\d+/g).slice(0, 3)"
        ".map(v => (+v).toString(16).padStart(2, '0')).join('');"
        " const bar = document.querySelector('rect.task'), text = document.querySelector('text.taskText');"
        " return bar && text ? [hex(bar), hex(text)] : null; })()"
    )
    assert helpers.wait_until(lambda: helpers.run_js(window.view.page(), script))
    bar, text = helpers.run_js(window.view.page(), script)
    assert contrast_ratio(text, bar) >= 4.5
