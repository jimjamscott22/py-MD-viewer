"""Regression tests for bugs found in the December 2026 review."""

import errno
import shutil
import sys
import time

import pytest

from md_preview_core import files, storage, watcher
from md_preview_core.renderer import render_markdown, render_markdown_with_meta
from md_preview_server.app import create_app


@pytest.fixture
def client(tmp_path):
    files.invalidate_file_cache()
    return create_app(tmp_path).test_client()


def wait_for(predicate, seconds=5):
    deadline = time.monotonic() + seconds
    while not predicate() and time.monotonic() < deadline:
        time.sleep(0.02)
    return predicate()


@pytest.fixture
def watch():
    observers = []

    def start(base):
        events = []
        observers.append(watcher.start_watcher(base, lambda *event: events.append(event)))
        return events, observers[-1]

    yield start
    for observer in observers:
        watcher.stop_watcher(observer)


# ── Rendering ───────────────────────────────────────────────────────


def test_text_between_leading_rules_is_not_dropped():
    assert "Hello" in render_markdown("---\nHello\n---\nWorld")
    assert "broken" in render_markdown("---\na: b: broken\n---\nWorld")


def test_impossible_frontmatter_date_does_not_crash():
    assert "World" in render_markdown("---\ndate: 2026-13-45\n---\nWorld")


def test_bom_does_not_hide_heading_or_frontmatter():
    assert "<h1" in render_markdown("\ufeff# Title")
    assert render_markdown_with_meta("\ufeff---\ntitle: T\n---\nx")[1] == {"title": "T"}


def test_mermaid_source_is_escaped():
    html = render_markdown("```mermaid\nclass A{\n<<interface>>\n}\n```")
    assert '<div class="mermaid">' in html
    assert "&lt;&lt;interface&gt;&gt;" in html


def test_mermaid_example_inside_longer_fence_stays_code():
    assert 'mermaid"' not in render_markdown("````md\n```mermaid\nA\n```\n````").replace("&quot;", '"')


# ── Storage ─────────────────────────────────────────────────────────


def test_save_keeps_crlf_line_endings(tmp_path):
    target = tmp_path / "a.md"
    target.write_bytes(b"one\r\ntwo\r\n")
    text, _ = storage.read_text_stable(target)
    storage.atomic_write_text(target, text + "three\n")
    assert target.read_bytes() == b"one\r\ntwo\r\nthree\r\n"


def test_save_through_symlink_updates_the_target(tmp_path):
    target = tmp_path / "real.md"
    target.write_text("old", encoding="utf-8")
    link = tmp_path / "link.md"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are not available")
    storage.atomic_write_text(link, "new")
    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "new"


# ── Search ──────────────────────────────────────────────────────────


def test_snippet_contains_match_after_long_line(tmp_path):
    (tmp_path / "a.md").write_text("p" * 300 + "\n" + "q" * 300 + " needle\n", encoding="utf-8")
    hit = files.search_markdown_file(tmp_path, "a.md", "needle", 5)[0]
    assert "needle" in hit["snippet"]
    assert len(hit["snippet"]) <= 200


# ── Watcher ─────────────────────────────────────────────────────────


def test_folder_moved_away_refreshes_tree(tmp_path, watch):
    root, away = tmp_path / "root", tmp_path / "away"
    (root / "sub").mkdir(parents=True)
    away.mkdir()
    (root / "sub" / "a.md").write_text("x", encoding="utf-8")
    files.scan_files(root.resolve())
    events, _ = watch(root)
    shutil.move(root / "sub", away / "sub")
    assert wait_for(lambda: any(event[1] == "tree_changed" for event in events))


def test_new_file_arriving_by_rename_refreshes_tree(tmp_path, watch):
    (tmp_path / "draft.txt").write_text("x", encoding="utf-8")
    files.invalidate_file_cache()
    files.scan_files(tmp_path)
    events, _ = watch(tmp_path)
    (tmp_path / "draft.txt").rename(tmp_path / "note.md")
    assert wait_for(lambda: ("note.md", "tree_changed", None) in events)


def test_last_of_several_quick_changes_is_reported(tmp_path):
    from watchdog.events import FileCreatedEvent, FileDeletedEvent

    target = tmp_path / "a.md"
    events = []
    handler = watcher.MarkdownFileHandler(lambda *event: events.append(event), tmp_path)
    handler.on_deleted(FileDeletedEvent(str(target)))
    target.write_text("x", encoding="utf-8")
    handler.on_created(FileCreatedEvent(str(target)))
    handler.on_created(FileCreatedEvent(str(target)))  # a true repeat
    target.unlink()
    handler.on_deleted(FileDeletedEvent(str(target)))
    assert len(events) == 3


linux_only = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="inotify")


def watched(observer):
    (emitter,) = observer.emitters
    return {path.decode() for path in emitter._inotify._inotify._wd_for_path}


@linux_only
def test_excluded_folders_are_not_watched(tmp_path, watch):
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "docs").mkdir()
    _, observer = watch(tmp_path)
    assert watched(observer) == {str(tmp_path), str(tmp_path / "docs")}


@linux_only
def test_new_project_with_excluded_folder_keeps_watcher_alive(tmp_path, watch):
    root, source = tmp_path / "root", tmp_path / "source"
    root.mkdir()
    (source / ".git" / "refs").mkdir(parents=True)
    (source / ".git" / "HEAD").write_text("x", encoding="utf-8")
    events, observer = watch(root)
    for index in range(5):
        shutil.copytree(source, root / f"clone{index}")
    assert wait_for(lambda: len([p for p in watched(observer) if "clone" in p]) == 5)
    (root / "clone0" / "a.md").write_text("x", encoding="utf-8")
    assert wait_for(lambda: any(event[0] == "clone0/a.md" for event in events))
    assert not any(".git" in path for path in watched(observer))


@linux_only
@pytest.mark.parametrize("cause", ["budget", "kernel limit"])
def test_huge_folder_is_partly_watched_nearest_first(tmp_path, watch, monkeypatch, cause):
    from md_preview_core import inotify

    (tmp_path / "docs" / "deep").mkdir(parents=True)
    (tmp_path / ".hidden").mkdir()
    if cause == "budget":
        monkeypatch.setattr(inotify, "MAX_WATCHED_DIRS", 3)
    else:
        real = inotify.Inotify._add_watch

        def limited(self, path, mask):
            if len(self._wd_for_path) >= 3:
                raise OSError(errno.ENOSPC, "inotify watch limit reached")
            return real(self, path, mask)

        monkeypatch.setattr(inotify.Inotify, "_add_watch", limited)
    _, observer = watch(tmp_path)
    assert watcher.watch_is_partial(observer)
    assert watched(observer) == {str(tmp_path), str(tmp_path / "docs"), str(tmp_path / "docs" / "deep")}


@linux_only
def test_folders_created_later_count_towards_the_budget(tmp_path, watch, monkeypatch):
    from md_preview_core import inotify

    monkeypatch.setattr(inotify, "MAX_WATCHED_DIRS", 3)
    root, source = tmp_path / "root", tmp_path / "source"
    root.mkdir()
    for index in range(6):
        (source / f"d{index}").mkdir(parents=True)
    events, observer = watch(root)
    assert not watcher.watch_is_partial(observer)
    shutil.copytree(source, root / "copy")
    assert wait_for(lambda: watcher.watch_is_partial(observer))
    assert len(watched(observer)) == 3
    (root / "a.md").write_text("x", encoding="utf-8")
    assert wait_for(lambda: any(event[0] == "a.md" for event in events))


# ── Server ──────────────────────────────────────────────────────────


def test_svg_opened_directly_cannot_run_scripts(client, tmp_path):
    (tmp_path / "i.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', encoding="utf-8"
    )
    response = client.get("/view/i.svg")
    assert response.status_code == 200
    assert response.mimetype == "image/svg+xml"
    policy = response.headers.get("Content-Security-Policy", "")
    assert "sandbox" in policy and "default-src 'none'" in policy
    assert "allow-scripts" not in policy
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_relative_image_is_served(client, tmp_path):
    (tmp_path / "i.png").write_bytes(b"\x89PNG\r\n\x1a\n\xff")
    response = client.get("/view/i.png")
    assert response.status_code == 200
    assert response.mimetype == "image/png"


@pytest.mark.parametrize(("tags", "pills"), [("foo", 1), ("5", 1), ("[a, b]", 2)])
def test_frontmatter_tags_of_any_type(client, tmp_path, tags, pills):
    (tmp_path / "a.md").write_text(f"---\ntags: {tags}\n---\nx", encoding="utf-8")
    response = client.get("/view/a.md")
    assert response.status_code == 200
    assert response.text.count('class="tag-pill"') == pills


def test_preview_accepts_non_string_frontmatter_keys(client):
    response = client.post("/api/preview", json={"content": "---\non: push\nb: 2026-01-02\n---\nx"})
    assert response.status_code == 200
    assert response.json["metadata"] == {"True": "push", "b": "2026-01-02"}


def test_null_byte_in_path_is_rejected(client):
    assert client.get("/view/a%00.md").status_code == 403


def test_delete_and_rename_only_touch_markdown(client, tmp_path):
    (tmp_path / "data.db").write_text("x", encoding="utf-8")
    deleted = client.delete("/api/delete", json={"paths": ["data.db"], "confirm": True}).json
    assert deleted["deleted"] == []
    renamed = client.put("/api/rename", json={"old_path": "data.db", "new_path": "a.md"})
    assert renamed.status_code == 400
    assert (tmp_path / "data.db").exists()


def test_api_errors_are_json(client, tmp_path):
    assert client.get("/api/content/nope.md").json["success"] is False
    (tmp_path / "file").write_text("x", encoding="utf-8")
    response = client.post("/api/create", json={"path": "file/a.md"})  # parent is a file
    assert response.status_code >= 400
    assert response.json["error"]


def test_export_title_is_escaped_and_file_is_named(client, tmp_path):
    (tmp_path / "日本.md").write_text("x", encoding="utf-8")
    assert "document.html" in client.get("/api/export/html/日本.md").headers["Content-Disposition"]
    (tmp_path / "a & b.md").write_text("x", encoding="utf-8")
    assert "<title>a &amp; b</title>" in client.get("/api/export/html/a & b.md").text


def test_pages_do_not_block_on_remote_fonts(client):
    css = client.get("/static/css/style.css").text
    assert "@import" not in css


def test_port_can_be_chosen(monkeypatch, tmp_path):
    import md_preview_server.app as app_module

    used = {}
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(app_module, "_start_watcher", lambda base: None)
    monkeypatch.setattr(app_module.Flask, "run", lambda self, **options: used.update(options))
    app_module.main(["--port", "8123"])
    assert used["port"] == 8123
    assert used["host"] == "127.0.0.1"


def test_static_urls_follow_file_changes(client):
    page = client.get("/").text
    assert "js/file-operations.js?v=" in page
    assert "css/style.css?v=" in page


@pytest.mark.parametrize(
    ("host", "status"),
    [("localhost:8000", 200), ("127.0.0.1:8000", 200), ("[::1]:8000", 200), ("evil.example:8000", 403),
     ("localhost.evil.example", 403)],
)
def test_foreign_host_names_are_rejected(client, host, status):
    assert client.get("/api/files", headers={"Host": host}).status_code == status


@pytest.mark.parametrize(
    ("origin", "status"),
    [(None, 200), ("http://localhost:8000", 200), ("http://evil.example", 403), ("null", 403),
     ("http://localhost:3000", 403)],
)
def test_other_websites_cannot_write(client, tmp_path, origin, status):
    headers = {"Host": "localhost:8000"} | ({"Origin": origin} if origin else {})
    response = client.post("/api/create", json={"path": "new.md"}, headers=headers)
    assert response.status_code == status
    assert (tmp_path / "new.md").exists() == (status == 200)


def test_validate_path_blocks_sibling_with_same_prefix(tmp_path):
    (tmp_path / "notes").mkdir()
    (tmp_path / "notes-private").mkdir()
    base = tmp_path / "notes"
    assert files.validate_path(base, "") == base.resolve()
    with pytest.raises(files.PathOutsideBaseError):
        files.validate_path(base, "../notes-private/a.md")


# Hooks for scripts only; they need no styling of their own.
UNSTYLED = {
    "name", "pin-btn", "search-mode-label", "fmt-toggle-btn", "tab-name", "history-restore-btn",
    "ai-dot", "file-meta", "dir-item-empty", "dir-item-icon", "dir-item-name",
}


def test_every_class_the_frontend_uses_is_styled():
    """A restyle once renamed classes in the CSS but not in the scripts."""
    import re
    from pathlib import Path

    import md_preview_server

    base = Path(md_preview_server.__file__).parent
    css = (base / "static/css/style.css").read_text(encoding="utf-8")
    styled = set(re.findall(r"\.([a-zA-Z][\w-]+)", css))
    used = set()
    for source in [*base.glob("templates/*.html"), *base.glob("static/js/*.js")]:
        text = re.sub(r"\{[{%].*?[%}]\}", " ", source.read_text(encoding="utf-8"))
        for names in re.findall(r"class(?:Name)?\s*=\s*[\"'`]([^\"'`]+)", text):
            used.update(names.split())
        used.update(re.findall(r"classList\.\w+\([\"']([\w-]+)[\"']", text))
    # Skip fragments that are completed at runtime, such as "depth-".
    used = {name for name in used if re.fullmatch(r"[a-zA-Z][\w-]*\w", name)}
    assert used - styled - UNSTYLED == set()
