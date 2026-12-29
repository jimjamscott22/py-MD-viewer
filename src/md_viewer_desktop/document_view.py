"""Rendered-document view: ``mdview://`` scheme handler + QWebEngineView.

URL layout (no HTTP server involved):

``mdview://doc-<key>/<relpath>``
    ``.md`` files are rendered to a full HTML page; any other file under
    that root folder (images next to the doc) is served as-is. Relative
    links in a document therefore resolve naturally. Each root folder gets
    its own host (:meth:`SchemeHandler.add_root`), so tabs opened from
    different folders keep working side by side.
``mdview://app/<path>``
    Bundled CSS, fonts, scripts and vendored Mermaid/KaTeX.

Every doc path goes through :func:`md_preview_core.files.validate_path`.
"""

from __future__ import annotations

import hashlib
import html
import json
import mimetypes
import os
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from string import Template
from typing import Any
from urllib.parse import parse_qs, quote

from PyQt6 import sip
from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWebEngineCore import (
    QWebEnginePage,
    QWebEngineProfile,
    QWebEngineUrlRequestJob,
    QWebEngineUrlScheme,
    QWebEngineUrlSchemeHandler,
)
from PyQt6.QtWebEngineWidgets import QWebEngineView

from md_preview_core.files import PathOutsideBaseError, validate_path
from md_preview_core.renderer import render_markdown_cached_with_meta, render_markdown_with_meta

SCHEME = "mdview"
DOC_HOST = "doc"
APP_HOST = "app"

RESOURCES = Path(__file__).resolve().parent / "resources"
# style.css and codehilite.css are shared with the Flask app, not copied.
SERVER_CSS = Path(__file__).resolve().parent.parent / "md_preview_server" / "static" / "css"

_APP_ROOTS = {
    "css/style.css": SERVER_CSS / "style.css",
    "css/codehilite.css": SERVER_CSS / "codehilite.css",
}

WELCOME_PATH = "/welcome"
START_PREFIX = "/start/"  # start screen actions, see start_url()


class NotFound(LookupError):
    """The requested ``mdview://`` resource does not exist."""


@dataclass
class Response:
    body: bytes
    mime: str


def register_scheme() -> None:
    """Register ``mdview://``. Must run before ``QApplication`` exists."""
    if QWebEngineUrlScheme.schemeByName(SCHEME.encode()).name():
        return
    scheme = QWebEngineUrlScheme(SCHEME.encode())
    scheme.setSyntax(QWebEngineUrlScheme.Syntax.Host)
    Flag = QWebEngineUrlScheme.Flag
    scheme.setFlags(Flag.SecureScheme | Flag.LocalScheme | Flag.CorsEnabled)
    QWebEngineUrlScheme.registerScheme(scheme)


def is_doc_host(host: str) -> bool:
    return host == DOC_HOST or host.startswith(f"{DOC_HOST}-")


def root_host(root: Path) -> str:
    """Stable ``doc-<key>`` host for a root folder."""
    return f"{DOC_HOST}-{hashlib.sha1(str(root).encode()).hexdigest()[:12]}"


def doc_url(rel_path: str, fragment: str = "", host: str = DOC_HOST) -> QUrl:
    url = QUrl()
    url.setScheme(SCHEME)
    url.setHost(host)
    url.setPath("/" + rel_path.lstrip("/"))
    if fragment:
        url.setFragment(fragment)
    return url


def welcome_url() -> QUrl:
    return QUrl(f"{SCHEME}://{APP_HOST}{WELCOME_PATH}")


def rel_path_from_url(url: QUrl) -> str:
    return url.path(QUrl.ComponentFormattingOption.FullyDecoded).lstrip("/")


# ── Page assembly ───────────────────────────────────────────────────

_TEMPLATE: Template | None = None


def _template() -> Template:
    global _TEMPLATE
    if _TEMPLATE is None:
        _TEMPLATE = Template((RESOURCES / "page_template.html").read_text(encoding="utf-8"))
    return _TEMPLATE


def _frontmatter_html(metadata: dict[str, Any]) -> str:
    if not metadata:
        return ""
    rows = []
    for key, value in metadata.items():
        if key == "title":
            continue
        if key == "tags" and isinstance(value, list):
            rendered = "".join(
                f'<span class="tag-pill">{html.escape(str(tag))}</span>' for tag in value
            )
        else:
            rendered = html.escape(str(value))
        rows.append(
            f'<div class="frontmatter-item"><dt>{html.escape(str(key))}</dt>'
            f"<dd>{rendered}</dd></div>"
        )
    if not rows:
        return ""
    return (
        '<div class="frontmatter-card surface-panel">'
        f'<dl class="frontmatter-meta">{"".join(rows)}</dl></div>'
    )


def build_page(
    *,
    title: str,
    content: str,
    doc_theme: str,
    metadata: dict[str, Any] | None = None,
) -> str:
    """Wrap rendered Markdown in the desktop page shell."""
    styles = []
    scripts = []
    if "arithmatex" in content:
        styles.append("mdview://app/vendor/katex/katex.min.css")
        scripts += [
            "mdview://app/vendor/katex/katex.min.js",
            "mdview://app/vendor/katex/auto-render.min.js",
        ]
    if 'class="mermaid"' in content:
        scripts.append("mdview://app/vendor/mermaid/mermaid.min.js")
    scripts.append("mdview://app/js/page.js")

    return _template().substitute(
        theme=html.escape(doc_theme, quote=True),
        title=html.escape(title),
        extra_styles="".join(f'<link rel="stylesheet" href="{href}">\n' for href in styles),
        scripts="".join(f'<script src="{src}"></script>\n' for src in scripts),
        frontmatter=_frontmatter_html(metadata or {}),
        content=content,
    )


def _message_page(title: str, message: str, doc_theme: str, *, error: bool = False) -> bytes:
    css_class = "doc-message doc-message-error" if error else "doc-message"
    body = f'<p class="{css_class}">{html.escape(message)}</p>'
    return build_page(title=title, content=body, doc_theme=doc_theme).encode()


def display_path(path: Path) -> str:
    """``~/notes/a.md`` style, for menus, tooltips and the start screen."""
    try:
        return f"~/{path.relative_to(Path.home()).as_posix()}"
    except ValueError:
        return str(path)


def start_url(action: str, path: Path | None = None) -> str:
    """Address of a start screen action; only the start screen may use one."""
    # Bytes, not text: a Linux file name need not be valid UTF-8.
    query = f"?path={quote(os.fsencode(path), safe='')}" if path is not None else ""
    return f"{SCHEME}://{APP_HOST}{START_PREFIX}{action}{query}"


def start_path(url: QUrl) -> str:
    """The path carried by a :func:`start_url` address, ``""`` if none."""
    query = url.query(QUrl.ComponentFormattingOption.FullyEncoded)
    return parse_qs(query, errors="surrogateescape").get("path", [""])[0]


def _printable(text: str) -> str:
    """``text`` with undecodable file name bytes shown as a replacement mark."""
    return os.fsencode(text).decode("utf-8", "replace")


def welcome_html(recent: Sequence[Path]) -> str:
    def link(css_class: str, url: str, inner: str) -> str:
        return f'<a class="{css_class}" href="{html.escape(url, quote=True)}">{inner}</a>'

    rows = "".join(
        "<li>" + link(
            "start-recent",
            start_url("recent", path),
            f"<strong>{html.escape(_printable(path.name))}</strong>"
            f"<span>{html.escape(_printable(display_path(path.parent)))}</span>",
        ) + "</li>"
        for path in recent
    )
    recents = (
        f'<h2>Recent</h2><ul class="start-list">{rows}</ul>'
        if rows
        else '<p class="start-note">Files you open will be listed here.</p>'
    )
    return (
        '<div class="start"><h1>Open a Markdown file</h1><p class="start-actions">'
        + link("start-button start-button-primary", start_url("file"), "Open file <kbd>Ctrl+O</kbd>")
        + link("start-button", start_url("folder"), "Open folder <kbd>Ctrl+Shift+O</kbd>")
        + '</p><p class="start-note">You can also drop files or a folder on this window.</p>'
        + f"{recents}</div>"
    )


def resolve_request(
    base_dir: Path | None,
    host: str,
    path: str,
    doc_theme: str,
    overrides: dict[Path, str] | None = None,
    recent: Sequence[Path] = (),
) -> Response:
    """Map an ``mdview://<host><path>`` request to a response body.

    ``overrides`` maps resolved ``.md`` paths to unsaved editor text, rendered
    instead of the file on disk (live preview).

    Raises :class:`PathOutsideBaseError` for traversal attempts and
    :class:`NotFound` for anything missing.
    """
    rel = path.lstrip("/")
    if host == APP_HOST:
        if path == WELCOME_PATH:
            page = build_page(title="MD Viewer", content=welcome_html(recent), doc_theme=doc_theme)
            return Response(page.encode(), "text/html")
        if rel in ("css/print.css", "css/palettes.css"):
            from .theme import palettes_css, print_code_css

            build = print_code_css if rel == "css/print.css" else palettes_css
            return Response(build().encode(), "text/css")
        target = _APP_ROOTS.get(rel)
        if target is None:
            target = validate_path(RESOURCES, rel)
        if not target.is_file():
            raise NotFound(rel)
        return Response(_read_app_file(rel, target), _mime(target))

    if not is_doc_host(host) or base_dir is None:
        raise NotFound(f"{host}{path}")

    target = validate_path(base_dir, rel)
    if target.suffix.lower() == ".md":
        if not target.is_file():
            return Response(
                _message_page(rel, f"not found · {rel}", doc_theme, error=True), "text/html"
            )
        try:
            if overrides and target in overrides:
                content, metadata = render_markdown_with_meta(overrides[target])
            else:
                content, metadata = render_markdown_cached_with_meta(target)
        except (OSError, UnicodeDecodeError) as exc:
            return Response(
                _message_page(rel, f"cannot read {rel}: {exc}", doc_theme, error=True),
                "text/html",
            )
        title = str(metadata.get("title") or target.name)
        page = build_page(
            title=title,
            content=content,
            doc_theme=doc_theme,
            metadata=metadata,
        )
        return Response(page.encode(), "text/html")

    if not target.is_file():
        raise NotFound(rel)
    return Response(target.read_bytes(), _mime(target))


def _read_app_file(rel: str, target: Path) -> bytes:
    data = target.read_bytes()
    if rel == "css/style.css":
        # The web app pulls JetBrains Mono from Google Fonts; the desktop app
        # is offline-first, so drop remote @imports instead of leaking a request.
        lines = data.decode("utf-8").splitlines(keepends=True)
        data = "".join(line for line in lines if not line.lstrip().startswith("@import")).encode()
    return data


def _mime(path: Path) -> str:
    overrides = {".woff2": "font/woff2", ".woff": "font/woff", ".js": "text/javascript"}
    if path.suffix.lower() in overrides:
        return overrides[path.suffix.lower()]
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


class SchemeHandler(QWebEngineUrlSchemeHandler):
    """Serves ``mdview://`` requests from :func:`resolve_request`."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.roots: dict[str, Path] = {}
        self.doc_theme = "jamielab"
        self.overrides: dict[Path, str] = {}
        self.recent_files: Callable[[], list[Path]] = list  # for the start screen

    def add_root(self, root: Path) -> str:
        """Serve ``root`` under its own host; returns the host."""
        host = root_host(root)
        self.roots[host] = root
        return host

    def requestStarted(self, job: QWebEngineUrlRequestJob) -> None:  # noqa: N802 (Qt API)
        url = job.requestUrl()
        path = url.path(QUrl.ComponentFormattingOption.FullyDecoded)
        try:
            root = self.roots.get(url.host())
            recent = self.recent_files() if path == WELCOME_PATH else ()
            response = resolve_request(
                root, url.host(), path, self.doc_theme, self.overrides, recent
            )
        except PathOutsideBaseError:
            job.fail(QWebEngineUrlRequestJob.Error.RequestDenied)
            return
        except (NotFound, OSError):
            job.fail(QWebEngineUrlRequestJob.Error.UrlNotFound)
            return

        buffer = QBuffer(job)
        buffer.setData(response.body)
        buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        # doc pages load fonts/scripts from the app host; allow that origin hop.
        job.setAdditionalResponseHeaders(
            {QByteArray(b"Access-Control-Allow-Origin"): QByteArray(b"*")}
        )
        job.reply(response.mime.encode(), buffer)


# ── Page + view ─────────────────────────────────────────────────────


class DocumentPage(QWebEnginePage):
    """Routes link clicks: ``.md`` → app, http(s)/mailto → browser, else blocked."""

    openDocument = pyqtSignal(str, str)  # rel_path, fragment
    linkBlocked = pyqtSignal(str)
    actionRequested = pyqtSignal(str, str)  # start screen action, path ("" if none)

    EXTERNAL_SCHEMES = {"http", "https", "mailto"}

    def acceptNavigationRequest(  # noqa: N802 (Qt API)
        self, url: QUrl, nav_type: QWebEnginePage.NavigationType, is_main_frame: bool
    ) -> bool:
        scheme = url.scheme()
        if nav_type != QWebEnginePage.NavigationType.NavigationTypeLinkClicked:
            # Our own loads, reloads and history: only ever mdview://.
            return scheme == SCHEME

        if scheme in self.EXTERNAL_SCHEMES:
            QDesktopServices.openUrl(url)
            return False

        # Start screen actions, and only from the start screen itself: a
        # document must not be able to open other files or dialogs.
        if (
            scheme == SCHEME
            and url.host() == APP_HOST
            and url.path().startswith(START_PREFIX)
            and self.url() == welcome_url()
        ):
            self.actionRequested.emit(url.path().removeprefix(START_PREFIX), start_path(url))
            return False

        # Only links within the same root folder: the host is the root.
        if scheme == SCHEME and is_doc_host(url.host()) and url.host() == self.url().host():
            current = self.url()
            if url.matches(current, QUrl.UrlFormattingOption.RemoveFragment):
                return True  # in-page anchor
            rel_path = rel_path_from_url(url)
            if rel_path.lower().endswith(".md"):
                self.openDocument.emit(rel_path, url.fragment())
                return False

        self.linkBlocked.emit(url.toDisplayString())
        return False


class DocumentView(QWebEngineView):
    """A ``QWebEngineView`` showing one rendered document (one tab).

    ``root`` is the folder the document was opened from; its links and
    images resolve inside it. ``current_path`` is relative to ``root``.
    """

    # Light theme used for print / PDF (dark themes print as light-on-white).
    PRINT_THEME = "light"

    def __init__(self, profile: QWebEngineProfile, parent=None):
        super().__init__(parent)
        self._page = DocumentPage(profile, self)
        self.setPage(self._page)
        self._pending_scroll: QPointF | None = None
        self.root: Path | None = None
        self.host = DOC_HOST
        self.current_path: str | None = None
        self.editor = None  # MarkdownEditor while the tab is being edited
        # True while a restored background tab hasn't been looked at yet: it
        # costs no renderer process until then.
        self.deferred = False
        self.loadFinished.connect(self._restore_scroll)

    @property
    def document_page(self) -> DocumentPage:
        return self._page

    @property
    def abs_path(self) -> Path | None:
        if self.root is None or self.current_path is None:
            return None
        return self.root / self.current_path

    def shows_current_path(self) -> bool:
        """Whether the page on screen is ``current_path``, not the one before it."""
        url = self.url()
        return url.host() == self.host and rel_path_from_url(url) == self.current_path

    def show_welcome(self) -> None:
        self.current_path = None
        self._pending_scroll = None
        self.deferred = False
        self.load(welcome_url())

    def open_document(
        self, rel_path: str, fragment: str = "", *, root: Path | None = None,
        host: str | None = None, defer: bool = False,
    ) -> None:
        """Show ``rel_path``; with ``defer``, only once :meth:`ensure_loaded` is called."""
        if root is not None:
            self.root = root
            self.host = host or root_host(root)
        self.current_path = rel_path
        self._pending_scroll = None
        self.deferred = defer
        if not defer:
            self.load(doc_url(rel_path, fragment, self.host))

    def ensure_loaded(self) -> None:
        if self.deferred and self.current_path is not None:
            self.deferred = False
            self.load(doc_url(self.current_path, "", self.host))

    def reload_document(self) -> None:
        """Re-render the current document, keeping the scroll position."""
        if self.deferred:
            return  # will be rendered from disk when it is first shown
        self._pending_scroll = self._page.scrollPosition()
        # Rebuild the URL from state: url() is still empty if the first load
        # hasn't committed yet.
        if self.current_path is not None:
            self.load(doc_url(self.current_path, "", self.host))
        else:
            self.load(welcome_url())

    def set_doc_theme(self, doc_theme: str) -> None:
        if self.deferred:
            return  # the page is built with the current theme when it loads
        self._page.runJavaScript(f"window.mdviewSetTheme && window.mdviewSetTheme({json.dumps(doc_theme)})")

    def scroll_to_anchor(self, anchor: str) -> None:
        self._page.runJavaScript(f"window.mdviewScrollTo && window.mdviewScrollTo({json.dumps(anchor)})")

    def fetch_headings(self, callback) -> None:
        """Call ``callback(list[(level, id, text)])`` with the page headings."""

        def done(value) -> None:
            if sip.isdeleted(self):
                return
            headings = []
            for item in value or []:
                try:
                    level, anchor, text = int(item[0]), str(item[1]), str(item[2])
                except (TypeError, ValueError, IndexError):
                    continue
                headings.append((level, anchor, text))
            callback(headings)

        self._page.runJavaScript("window.mdviewHeadings ? window.mdviewHeadings() : []", done)

    def fetch_reading(self, callback) -> None:
        """Call ``callback(index, fraction, at_end)`` with the reading position."""

        def done(value) -> None:
            if not sip.isdeleted(self) and isinstance(value, list) and len(value) == 3:
                callback(int(value[0]), float(value[1]), bool(value[2]))

        self._page.runJavaScript("window.mdviewReading ? window.mdviewReading() : null", done)

    def fetch_word_count(self, callback) -> None:
        def done(value) -> None:
            if not sip.isdeleted(self) and isinstance(value, (int, float)):
                callback(int(value))

        self._page.runJavaScript("window.mdviewWords", done)

    def when_rendered(self, callback, timeout_ms: int = 5000) -> None:
        """Call ``callback()`` once Mermaid has finished (re)drawing."""
        remaining = [timeout_ms // 50]

        def poll() -> None:
            if not sip.isdeleted(self._page):
                self._page.runJavaScript("!!window.mdviewRendering", check)

        def check(busy) -> None:
            if sip.isdeleted(self):
                return
            remaining[0] -= 1
            if busy and remaining[0] > 0:
                QTimer.singleShot(50, poll)
            else:
                callback()

        poll()

    def prepare_print(self, callback) -> None:
        """Switch the page to the light theme, then call ``callback()``."""
        self.set_doc_theme(self.PRINT_THEME)
        self.when_rendered(callback)

    def _restore_scroll(self, ok: bool) -> None:
        position, self._pending_scroll = self._pending_scroll, None
        if ok and position is not None and (position.x() or position.y()):
            self._page.runJavaScript(f"window.scrollTo({position.x():.0f}, {position.y():.0f})")
