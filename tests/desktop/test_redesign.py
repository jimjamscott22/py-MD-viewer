"""Window layout: tabs over the editor, top bar, contents line, start screen."""

import pytest
from PyQt6 import sip
from PyQt6.QtWidgets import QLabel

from md_viewer_desktop.document_tabs import DocumentTabs
from md_viewer_desktop.document_view import start_url
from md_viewer_desktop.main_window import MainWindow
from md_viewer_desktop.theme import load_named_theme, load_theme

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
