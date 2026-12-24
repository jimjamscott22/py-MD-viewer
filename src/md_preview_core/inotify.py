"""Linux observer that skips excluded folders and survives the inotify limit.

Stock watchdog puts a kernel watch on every folder below the root, including
``node_modules`` and ``.git``. The per-user limit is small on a Raspberry Pi
(about 65,000 with 8 GB of RAM, fewer with less), so opening a file in a home
folder either raised ``OSError`` or used up watches that other programs need.

This walks breadth-first with visible folders before hidden ones, prunes
``EXCLUDED_DIRS`` and stops at a budget, so the folders nearest the root are
always the ones being watched.

It extends watchdog internals, hence the version bound in ``pyproject.toml``.
"""

from __future__ import annotations

import errno
import os
from collections import deque

from watchdog.observers.api import DEFAULT_OBSERVER_TIMEOUT, BaseObserver
from watchdog.observers.inotify import InotifyEmitter
from watchdog.observers.inotify_buffer import InotifyBuffer
from watchdog.observers.inotify_c import Inotify
from watchdog.utils.delayed_queue import DelayedQueue

from .files import EXCLUDED_DIRS

MAX_WATCHED_DIRS = 8192

_EXCLUDED = {os.fsencode(name) for name in EXCLUDED_DIRS}


def _subdirectories(path: bytes) -> tuple[list[bytes], list[bytes]]:
    """Visible and hidden folders in ``path``, without excluded ones or links."""
    visible: list[bytes] = []
    hidden: list[bytes] = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                if entry.name in _EXCLUDED or not entry.is_dir(follow_symlinks=False):
                    continue
                (hidden if entry.name.startswith(b".") else visible).append(entry.path)
    except OSError:
        pass  # unreadable or just deleted: nothing below it to watch
    return visible, hidden


class _WatchMap(dict):
    """Path → watch descriptor, ``-1`` for unwatched folders.

    watchdog looks up the parent of every file in a newly created tree and
    would die with ``KeyError`` on folders that were skipped.
    """

    def __missing__(self, _path: bytes) -> int:
        return -1


class PrunedInotify(Inotify):
    partial = False

    def _add_dir_watch(self, path: bytes, mask: int, *, recursive: bool) -> None:
        self._wd_for_path = _WatchMap(self._wd_for_path)
        try:
            self._add_watch(path, mask)
        except OSError:
            self._close_resources()
            raise
        if not recursive:
            return
        visible, hidden = (deque(found) for found in _subdirectories(path))
        while visible or hidden:
            is_visible = bool(visible)
            current = (visible if is_visible else hidden).popleft()
            try:
                self._add_watch(current, mask)
            except OSError as exc:
                if exc.errno == errno.ENOSPC:  # budget or per-user limit reached
                    return
                continue  # deleted or unreadable since it was listed
            children, hidden_children = _subdirectories(current)
            (visible if is_visible else hidden).extend(children)
            hidden.extend(hidden_children)

    def _add_watch(self, path: bytes, mask: int) -> int:
        # Also called for folders created later; watchdog skips them on OSError.
        if not _EXCLUDED.isdisjoint(path[len(self._path):].split(b"/")):
            raise OSError(errno.EPERM, "excluded folder", path)
        if path not in self._wd_for_path and len(self._wd_for_path) >= MAX_WATCHED_DIRS:
            self.partial = True
            raise OSError(errno.ENOSPC, "watch budget reached", path)
        try:
            return super()._add_watch(path, mask)
        except OSError as exc:
            if exc.errno == errno.ENOSPC:
                self.partial = True
            raise


class _PrunedBuffer(InotifyBuffer):
    def __init__(self, path: bytes, *, recursive: bool = False, event_mask: int | None = None) -> None:
        # InotifyBuffer.__init__ builds a plain Inotify and starts the thread.
        super(InotifyBuffer, self).__init__()
        self._queue = DelayedQueue(self.delay)
        self._inotify = PrunedInotify(path, recursive=recursive, event_mask=event_mask)
        self.start()


class PrunedInotifyEmitter(InotifyEmitter):
    @property
    def partial(self) -> bool:
        buffer = self._inotify
        return buffer is not None and buffer._inotify.partial

    def on_thread_start(self) -> None:
        self._inotify = _PrunedBuffer(
            os.fsencode(self.watch.path),
            recursive=self.watch.is_recursive,
            event_mask=self.get_event_mask_from_filter(),
        )


class PrunedInotifyObserver(BaseObserver):
    def __init__(self, *, timeout: float = DEFAULT_OBSERVER_TIMEOUT) -> None:
        super().__init__(PrunedInotifyEmitter, timeout=timeout)
