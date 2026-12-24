"""The Flask app's JavaScript, run in QtWebEngine against a real server."""

import json
import threading

import pytest
from PyQt6 import sip
from PyQt6.QtCore import QUrl
from PyQt6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from werkzeug.serving import make_server

from md_preview_core.files import invalidate_file_cache
from md_preview_server.app import create_app, notify_tree_changed

NAME = "C# \"q\" & what?.md"


@pytest.fixture
def server(tmp_path):
    (tmp_path / "dir").mkdir()
    (tmp_path / "dir" / NAME).write_text("# Odd\n\na &lt; b <tag> text\n", encoding="utf-8")
    (tmp_path / "plain.md").write_text("# Plain\n", encoding="utf-8")
    invalidate_file_cache()
    app = create_app(tmp_path)
    http = make_server("127.0.0.1", 0, app, threaded=True)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{http.server_port}"
    http.shutdown()


@pytest.fixture
def page(qapp, helpers):
    profile = QWebEngineProfile()
    page = QWebEnginePage(profile)

    def js(script):
        return helpers.run_js(page, script)

    def goto(url):
        page.load(QUrl(url))
        assert helpers.wait_until(
            lambda: js("location.href !== 'about:blank' && document.readyState === 'complete'")
        )

    page.js, page.goto = js, goto
    yield page
    sip.delete(page)  # Qt wants the page gone before its profile
    sip.delete(profile)


PIN = "document.querySelector('#sidebar-tree .directory .pin-btn')"
LINK = "document.querySelector('#sidebar-tree .directory .file a')"


def test_odd_filenames_survive_sidebar_refresh(page, server, helpers):
    page.goto(server + "/")
    page.js("window.stale = document.querySelector('#sidebar-tree .file-tree'); 1")
    notify_tree_changed()
    assert helpers.wait_until(lambda: page.js("!window.stale.isConnected"))
    assert page.js(f"{PIN}.closest('[data-path]').getAttribute('data-path')") == f"dir/{NAME}"
    page.goto(page.js(f"{LINK}.href"))
    assert helpers.wait_until(lambda: page.js("document.querySelector('.doc-title')?.textContent") == NAME)
    assert page.js("document.querySelectorAll('#sidebar-tree .file.active').length") == 1


def test_file_can_be_pinned_from_a_fresh_page(page, server):
    page.goto(server + "/")
    page.js(f"{PIN}.click()")
    assert page.js(f"{PIN}.title") == "Unpin"
    assert json.loads(page.js("localStorage.getItem('mdv-favorites')"))[0]["path"] == f"dir/{NAME}"


def test_row_buttons_act_on_their_own_file(page, server):
    page.goto(server + "/")
    row = "document.querySelector('#sidebar-tree .directory .file')"
    page.js(f"{row}.querySelector('[data-action=rename]').click()")
    assert page.js("document.getElementById('rename-old-path').value") == f"dir/{NAME}"
    page.js(f"{row}.querySelector('[data-action=delete]').click()")
    assert page.js("document.getElementById('delete-file-name').textContent") == f"dir/{NAME}"


def test_low_effects_default_can_be_overridden(page, server):
    page.goto(server + "/")
    page.js("document.documentElement.setAttribute('data-low-effects', 'true')")
    page.js("document.getElementById('effects-mode-toggle').click()")
    page.goto(server + "/view/plain.md")
    assert page.js("document.documentElement.hasAttribute('data-low-effects')") is False


def test_recent_files_can_be_collapsed_and_removed(page, server):
    page.goto(server + "/view/plain.md")
    page.js("document.querySelector('.sidebar-section-heading').click()")
    recent = "document.querySelector('.quick-access-list')"
    assert page.js(f"getComputedStyle({recent}).display") == "none"
    page.js(f"{recent}.querySelector('[data-action=remove-recent]').click()")
    assert page.js("localStorage.getItem('mdv-recent-files')") == "[]"


def test_collapsed_folder_stays_collapsed_after_refresh(page, server, helpers):
    page.goto(server + "/")
    page.js("document.querySelector('#sidebar-tree .folder-toggle').click(); window.stale = document.querySelector('#sidebar-tree .file-tree'); 1")
    notify_tree_changed()
    assert helpers.wait_until(lambda: page.js("!window.stale.isConnected"))
    assert page.js("document.querySelectorAll('#sidebar-tree .directory.collapsed').length") == 1


def test_search_highlight_does_not_break_entities(page, server, helpers):
    page.goto(server + "/")
    page.js("document.getElementById('search-mode-toggle').click();"
            "var i = document.getElementById('search-input'); i.value = 'lt';"
            "i.dispatchEvent(new Event('input')); 1")
    snippet = "document.querySelector('.search-snippet')?.textContent"
    assert helpers.wait_until(lambda: page.js(snippet))
    assert "a &lt; b <tag> text" in page.js(snippet)


def test_assistant_finds_the_open_document(page, server, helpers):
    page.goto(server + "/view/plain.md")
    page.js("""window.sent = null; var real = window.fetch;
        window.fetch = function (url, options) {
            if (url !== '/api/ai/ask') return real(url, options);
            window.sent = JSON.parse(options.body).document_content;
            return Promise.resolve(new Response('{"success": true, "response": "ok"}'));
        };
        document.getElementById('ai-assistant-input').value = 'hi';
        document.getElementById('ai-assistant-form').dispatchEvent(new Event('submit', {cancelable: true})); 1""")
    assert helpers.wait_until(lambda: page.js("window.sent") == "# Plain\n")
