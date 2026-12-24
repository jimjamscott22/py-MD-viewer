"""Framework-neutral Markdown file discovery, search, and path validation."""

import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path


EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    ".tox",
    ".mypy_cache",
    # Package stores and caches: tens of thousands of folders in a home
    # directory, none of them holding the user's own notes.
    ".cache",
    ".cargo",
    ".npm",
    ".nvm",
    ".pytest_cache",
    ".ruff_cache",
    ".rustup",
    "site-packages",
    "venv",
}


SNIPPET_CHARS = 200


class PathOutsideBaseError(ValueError):
    """Raised when a path resolves outside the configured base directory."""


_file_cache: dict | None = None
_file_cache_lock = threading.Lock()
_scan_generation = 0
# Paths from the latest scan. Survives invalidation so the watcher can tell a
# new file from a replaced one: (base_dir, paths).
_listed_paths: tuple[Path, frozenset[str]] | None = None


def invalidate_file_cache() -> None:
    """Clear the cached file tree/list so the next access re-scans."""
    global _file_cache, _scan_generation
    with _file_cache_lock:
        _scan_generation += 1
        _file_cache = None


def listed_paths(base_dir: Path) -> frozenset[str] | None:
    """Paths found by the latest scan of ``base_dir``; ``None`` if never scanned."""
    with _file_cache_lock:
        if _listed_paths is None or _listed_paths[0] != base_dir:
            return None
        return _listed_paths[1]


def validate_path(base_dir: Path, rel_path: str) -> Path:
    """Resolve a relative path and require it to remain within ``base_dir``."""
    rel_path = rel_path.replace("\\", "/")
    if "\0" in rel_path:
        raise PathOutsideBaseError(rel_path)
    # realpath + startswith rather than is_relative_to: same result, and the
    # form CodeQL recognises as a containment check.
    base = os.path.realpath(base_dir)
    target = os.path.realpath(os.path.join(base, rel_path))
    if target == base:
        return Path(base)
    if not target.startswith(os.path.join(base, "")):
        raise PathOutsideBaseError(rel_path)
    return Path(target)


def _iter_markdown_files(base_dir: Path, *, deadline: float | None = None):
    """Yield Markdown files without descending into excluded directories.

    Stops early once ``time.monotonic()`` passes ``deadline``.
    """
    stack = [base_dir.resolve()]
    while stack:
        if deadline is not None and time.monotonic() >= deadline:
            return
        current = stack.pop()
        try:
            with os.scandir(current) as entries:
                sorted_entries = sorted(entries, key=lambda entry: entry.name.lower())
        except (OSError, PermissionError):
            continue

        directories = []
        for entry in sorted_entries:
            if entry.name in EXCLUDED_DIRS:
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    directories.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False) and entry.name.lower().endswith(".md"):
                    yield Path(entry.path)
            except OSError:
                continue

        stack.extend(reversed(directories))


def _relative_posix(resolved_base: Path, path: Path) -> str:
    """``path.relative_to(base).as_posix()`` for scan results, without its cost."""
    return os.fspath(path)[len(os.path.join(resolved_base, "")):].replace(os.sep, "/")


def count_markdown_files(base_dir: Path) -> int:
    """Count Markdown files using the same traversal as the file list."""
    return sum(1 for _ in _iter_markdown_files(base_dir))


def count_markdown_files_within(base_dir: Path, seconds: float) -> tuple[int, bool]:
    """Count for at most about ``seconds``; returns ``(count, complete)``."""
    deadline = time.monotonic() + seconds
    count = 0
    for _ in _iter_markdown_files(base_dir, deadline=deadline):
        count += 1
    return count, time.monotonic() < deadline


def scan_files(base_dir: Path) -> dict:
    """Scan a directory once and return a nested tree and flat metadata list."""
    global _file_cache, _listed_paths
    resolved_base = base_dir.resolve()
    while True:
        with _file_cache_lock:
            if _file_cache is not None and _file_cache["base_dir"] == resolved_base:
                return _file_cache
            entry_generation = _scan_generation

        tree: dict = {}
        files: list[dict] = []
        for md_file in _iter_markdown_files(resolved_base):
            try:
                file_stat = os.stat(md_file)
            except OSError:
                continue
            relative = _relative_posix(resolved_base, md_file)
            *folders, name = relative.split("/")

            node = tree
            for part in folders:
                node = node.setdefault(part, {})
            node[name] = relative
            files.append(
                {
                    "path": relative,
                    "name": name,
                    "size": file_stat.st_size,
                    "modified": datetime.fromtimestamp(
                        file_stat.st_mtime,
                        tz=timezone.utc,
                    ).isoformat(),
                }
            )

        snapshot = {"base_dir": resolved_base, "tree": tree, "files": files}
        with _file_cache_lock:
            if _file_cache is not None and _file_cache["base_dir"] == resolved_base:
                return _file_cache
            if _scan_generation != entry_generation:
                continue
            _file_cache = snapshot
            _listed_paths = (resolved_base, frozenset(item["path"] for item in files))
            return snapshot


def build_file_tree(base_dir: Path) -> dict:
    """Return a nested dictionary representing Markdown files."""
    return scan_files(base_dir)["tree"]


def get_file_list(base_dir: Path) -> list[dict]:
    """Return a flat list of Markdown files with metadata."""
    return scan_files(base_dir)["files"]


def search_markdown_file(
    base_dir: Path,
    rel_path: str,
    query_lower: str,
    result_limit: int,
    *,
    include_navigation: bool = False,
) -> list[dict]:
    """Return matching lines and context from one Markdown file."""
    target = validate_path(base_dir, rel_path)
    try:
        text = target.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        return []
    if query_lower not in text.lower():
        return []  # most files: skip the per-line work
    lines = text.splitlines()

    matches = []
    occurrences: dict[str, int] = {}
    for index, line in enumerate(lines):
        if query_lower not in line.lower():
            continue
        start = max(0, index - 1)
        end = min(len(lines), index + 2)
        snippet = "\n".join(lines[start:end])
        if len(snippet) > SNIPPET_CHARS:
            # Keep the match visible even when it follows a long line.
            line_start = len(lines[start]) + 1 if start < index else 0
            match_end = line_start + line.lower().find(query_lower) + len(query_lower)
            offset = max(0, match_end - SNIPPET_CHARS // 2) if match_end > SNIPPET_CHARS else 0
            snippet = snippet[offset:offset + SNIPPET_CHARS]
        matches.append(
            {
                "path": rel_path,
                "line_number": index + 1,
                "snippet": snippet,
            }
        )
        if include_navigation:
            key = line.strip().lower()
            occurrences[key] = occurrences.get(key, 0) + 1
            matches[-1].update(source_line=line, occurrence=occurrences[key])
        if len(matches) >= result_limit:
            break
    return matches


def search_content(base_dir: Path, query: str, *, limit: int = 50, cancelled=None) -> dict:
    """Search Markdown source deterministically, with one extra hit for truncation.

    ``cancelled`` is an optional callable checked between files by desktop workers.
    Navigation metadata leaves the existing web search response unchanged.
    """
    if len(query) < 2:
        return {"results": [], "truncated": False}
    if limit < 1:
        raise ValueError("limit must be positive")
    results = []
    resolved_base = base_dir.resolve()
    for path in _iter_markdown_files(base_dir):
        if cancelled is not None and cancelled():
            break
        rel = _relative_posix(resolved_base, path)
        try:
            results.extend(search_markdown_file(
                base_dir, rel, query.lower(), limit + 1 - len(results), include_navigation=True,
            ))
        except PathOutsideBaseError:
            continue  # A file may have been replaced with an escaping symlink.
        if len(results) > limit:
            break
    return {"results": results[:limit], "truncated": len(results) > limit}


__all__ = [
    "EXCLUDED_DIRS",
    "PathOutsideBaseError",
    "build_file_tree",
    "count_markdown_files",
    "count_markdown_files_within",
    "get_file_list",
    "invalidate_file_cache",
    "listed_paths",
    "scan_files",
    "search_markdown_file",
    "search_content",
    "validate_path",
]
