"""Markdown-to-HTML rendering pipeline with optional caching."""

from collections import OrderedDict
import html
import re
import threading
from pathlib import Path
from typing import Any

import markdown
import yaml

# Any closed fence, so a ```mermaid example nested in a longer fence is left alone.
_FENCE_RE = re.compile(
    r"^(`{3,}|~{3,})([^\n`]*)\n(.*?)^\1[`~]*[ \t\r]*$",
    re.MULTILINE | re.DOTALL,
)


def _preprocess_mermaid(text: str) -> str:
    """Replace Mermaid fences with raw HTML divs for client rendering."""

    def _replace(match: re.Match) -> str:
        if match.group(2).strip() != "mermaid":
            return match.group(0)
        # Escaped: `<<interface>>` or `<br/>` must reach Mermaid as text.
        source = html.escape(match.group(3).rstrip("\r\n"), quote=False)
        return f'<div class="mermaid">\n{source}\n</div>'

    return _FENCE_RE.sub(_replace, text)


# path → (mtime_ns, size, rendered). One entry per file: an edited document
# replaces its old rendering instead of piling up next to it.
_render_cache: OrderedDict[
    str, tuple[int, int, tuple[str, dict[str, Any]]]
] = OrderedDict()
_render_cache_lock = threading.Lock()
_renderer_local = threading.local()
_MAX_CACHE_SIZE = 200
_MAX_CACHE_CHARS = 16_000_000  # keeps large documents from filling a small machine's RAM
_YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

_EXTENSIONS = [
    "pymdownx.arithmatex",
    "fenced_code",
    "codehilite",
    "tables",
    "toc",
    "sane_lists",
    "smarty",
]
_EXTENSION_CONFIGS = {
    "codehilite": {
        "css_class": "codehilite",
        "linenums": False,
        "guess_lang": False,
    },
    "toc": {"permalink": False},
    "pymdownx.arithmatex": {"generic": True},
}

_FRONTMATTER_RE = re.compile(r"^---[ \t]*\r?\n(.*?)\r?\n---[ \t]*\r?\n", re.DOTALL)


def extract_frontmatter(text: str) -> tuple[str, dict[str, Any]]:
    """Strip and parse YAML frontmatter from Markdown text.

    A leading ``---`` block that isn't a YAML mapping is ordinary content
    between two rules, so it stays in the document.
    """
    text = text.removeprefix("\ufeff")  # BOM, common in files from Windows
    match = _FRONTMATTER_RE.match(text)
    if not match:
        return text, {}
    try:
        metadata = yaml.load(match.group(1), Loader=_YAML_LOADER) or {}
    except (yaml.YAMLError, ValueError):  # ValueError: impossible dates
        return text, {}
    if not isinstance(metadata, dict):
        return text, {}
    return text[match.end():], metadata


def render_markdown(text: str) -> str:
    """Convert Markdown text to HTML, stripping frontmatter."""
    body, _ = extract_frontmatter(text)
    return _do_render(body)


def render_markdown_with_meta(text: str) -> tuple[str, dict[str, Any]]:
    """Convert Markdown text to HTML and parsed frontmatter."""
    body, metadata = extract_frontmatter(text)
    return _do_render(body), metadata


def render_markdown_cached(filepath: Path) -> str:
    """Render a file with caching by path, mtime, and size."""
    html, _ = render_markdown_cached_with_meta(filepath)
    return html


def render_markdown_cached_with_meta(filepath: Path) -> tuple[str, dict[str, Any]]:
    """Render a file with caching, returning HTML and metadata."""
    file_stat = filepath.stat()
    key = str(filepath)
    revision = (file_stat.st_mtime_ns, file_stat.st_size)

    with _render_cache_lock:
        cached = _render_cache.get(key)
        if cached is not None and cached[:2] == revision:
            _render_cache.move_to_end(key)
            return cached[2]

    result = render_markdown_with_meta(filepath.read_text(encoding="utf-8"))

    with _render_cache_lock:
        _render_cache[key] = (*revision, result)
        _render_cache.move_to_end(key)
        chars = sum(len(entry[2][0]) for entry in _render_cache.values())
        while len(_render_cache) > 1 and (
            len(_render_cache) > _MAX_CACHE_SIZE or chars > _MAX_CACHE_CHARS
        ):
            _, evicted = _render_cache.popitem(last=False)
            chars -= len(evicted[2][0])
    return result


def invalidate_render_cache() -> None:
    """Clear the entire render cache."""
    with _render_cache_lock:
        _render_cache.clear()


def _do_render(text: str) -> str:
    """Run the configured Markdown rendering pipeline."""
    text = _preprocess_mermaid(text)
    renderer = getattr(_renderer_local, "markdown", None)
    if renderer is None:
        renderer = markdown.Markdown(
            extensions=_EXTENSIONS,
            extension_configs=_EXTENSION_CONFIGS,
        )
        _renderer_local.markdown = renderer
    renderer.reset()
    return renderer.convert(text)


__all__ = [
    "extract_frontmatter",
    "invalidate_render_cache",
    "render_markdown",
    "render_markdown_cached",
    "render_markdown_cached_with_meta",
    "render_markdown_with_meta",
]
