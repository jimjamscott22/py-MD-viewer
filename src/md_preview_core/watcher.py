"""File system watcher for Markdown files."""

import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Callable

from watchdog.events import (
    DirCreatedEvent,
    DirDeletedEvent,
    DirMovedEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
    FileSystemEvent,
    FileSystemEventHandler,
)
from watchdog.observers import Observer
from watchdog.observers.api import BaseObserver

from .files import EXCLUDED_DIRS, listed_paths
from .storage import get_file_revision

logger = logging.getLogger(__name__)

# Not subscribing to open/close/directory-modified events means reading files
# in a watched folder doesn't wake the process at all.
_EVENT_TYPES: list[type[FileSystemEvent]] = [
    DirCreatedEvent,
    DirDeletedEvent,
    DirMovedEvent,
    FileCreatedEvent,
    FileDeletedEvent,
    FileModifiedEvent,
    FileMovedEvent,
]

WatcherCallback = Callable[[str, str, str | None], None]


class MarkdownFileHandler(FileSystemEventHandler):
    """Watch for Markdown file changes with debounce."""

    def __init__(self, callback: WatcherCallback, base_dir: Path):
        super().__init__()
        self.callback = callback
        self.base_dir = base_dir.resolve()
        # (path, event type) → (file state when emitted, when)
        self._last_events: dict[tuple[str, str], tuple[str | None, float]] = {}
        self._lock = threading.Lock()
        self._debounce_seconds = 0.5

    def _relative(self, path: Path) -> str | None:
        try:
            rel_path = path.resolve().relative_to(self.base_dir)
        except ValueError:
            return None
        return None if EXCLUDED_DIRS.intersection(rel_path.parts[:-1]) else rel_path.as_posix()

    def _markdown_path(self, raw_path: str | bytes) -> tuple[str, Path] | None:
        path = Path(os.fsdecode(raw_path))
        if path.suffix.lower() != ".md":
            return None
        rel_path = self._relative(path)
        return None if rel_path is None else (rel_path, path)

    @staticmethod
    def _revision(path: Path) -> str | None:
        try:
            return get_file_revision(path)
        except OSError:
            return None

    def _emit(
        self,
        rel_path: str,
        event_type: str,
        revision: str | None = None,
        *,
        state: str | None = None,
    ) -> None:
        """Report an event unless it repeats the last one for this path.

        ``state`` is the file's revision on disk (``None`` once it is gone):
        delete → create → delete in quick succession are three changes, not
        one, or the last one would be lost.
        """
        now = time.monotonic()
        event_key = (rel_path, event_type)
        with self._lock:
            cutoff = now - self._debounce_seconds
            self._last_events = {
                key: entry
                for key, entry in self._last_events.items()
                if entry[1] > cutoff
            }
            last = self._last_events.get(event_key)
            if last is not None and last[0] == state:
                return
            self._last_events[event_key] = (state, now)
        self.callback(rel_path, event_type, revision)

    def _emit_modified(self, rel_path: str, path: Path) -> None:
        revision = self._revision(path)
        self._emit(rel_path, "file_modified", revision, state=revision)

    def _emit_tree_changed(self, rel_path: str, path: Path) -> None:
        self._emit(rel_path, "tree_changed", state=self._revision(path))

    def on_modified(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        markdown_path = self._markdown_path(event.src_path)
        if markdown_path is None:
            return
        self._emit_modified(*markdown_path)

    def on_created(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        markdown_path = self._markdown_path(event.src_path)
        if markdown_path is not None:
            self._emit_tree_changed(*markdown_path)

    def on_deleted(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            self._on_directory_gone(Path(os.fsdecode(event.src_path)))
            return
        markdown_path = self._markdown_path(event.src_path)
        if markdown_path is not None:
            self._emit_tree_changed(*markdown_path)

    def _on_directory_gone(self, path: Path) -> None:
        # A folder moved out of the tree (or to the Trash) is one event, with
        # none for the files inside it.
        rel_path = self._relative(path)
        if rel_path is None:
            return
        listed = listed_paths(self.base_dir)
        if listed is None or any(item.startswith(f"{rel_path}/") for item in listed):
            self._emit(rel_path, "tree_changed")

    def on_moved(self, event: FileSystemEvent) -> None:
        if event.is_directory:
            return
        source = self._markdown_path(event.src_path)
        destination_raw = getattr(event, "dest_path", "")
        destination = self._markdown_path(destination_raw) if destination_raw else None

        if source is not None:
            self._emit_tree_changed(*(destination if destination is not None else source))
        elif destination is not None:
            # Usually an atomic save (tmp → doc.md), but rsync, downloads and
            # `mv a.txt a.md` bring in files the tree doesn't show yet.
            listed = listed_paths(self.base_dir)
            if listed is not None and destination[0] not in listed:
                self._emit_tree_changed(*destination)
            self._emit_modified(*destination)


def _create_observer() -> BaseObserver:
    if sys.platform.startswith("linux"):
        from .inotify import PrunedInotifyObserver

        return PrunedInotifyObserver()
    return Observer()


def start_watcher(base_dir: Path, callback: WatcherCallback) -> BaseObserver:
    """Start watching base_dir for Markdown changes in a daemon thread.

    On Linux very large trees are only partly watched, see
    :func:`watch_is_partial`.
    """
    handler = MarkdownFileHandler(callback, base_dir)
    observer = _create_observer()
    observer.schedule(handler, str(base_dir), recursive=True, event_filter=_EVENT_TYPES)
    observer.daemon = True
    observer.start()
    if watch_is_partial(observer):
        logger.warning("%s has too many folders to watch them all", base_dir)
    return observer


def watch_is_partial(observer: BaseObserver) -> bool:
    """Whether some folders are unwatched because the tree is too large."""
    return any(getattr(emitter, "partial", False) for emitter in observer.emitters)


def stop_watcher(observer: BaseObserver) -> None:
    """Stop a running file watcher."""
    observer.stop()
    observer.join(timeout=2)


__all__ = [
    "MarkdownFileHandler",
    "WatcherCallback",
    "start_watcher",
    "stop_watcher",
    "watch_is_partial",
]
