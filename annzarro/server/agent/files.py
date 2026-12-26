"""Reading the agent files so that a revocation is seen at once.

``atomic_store.watched`` re-reads a file when its stamp ``(inode, mtime_ns, size)`` moves. Two writes within one filesystem time tick
that leave the size alone can reuse the inode and show the same stamp (seen on a RAM-backed temporary directory), and a token that was
revoked would then still be found in a worker's cache. For files that decide who may do what, that is not acceptable, so a file
changed within the last ``SETTLE_S`` seconds is read again each time; an older one costs one ``stat``.
"""
from __future__ import annotations

import copy
import os
import threading
import time

from annzarro.server import atomic_store

#: A file whose mtime is younger than this is never served from the cache.
SETTLE_S = 2.0


class Cached:
    def __init__(self, path, default, form=None):
        self.path, self.default, self.form = path, default, form
        self._stamp, self._value = None, None
        self._lock = threading.Lock()

    def get(self):
        stamp = atomic_store.stamp(self.path)
        if stamp is None:
            return copy.deepcopy(self.default)
        with self._lock:
            young = time.time() - stamp[1] / 1e9 < SETTLE_S
            if stamp != self._stamp or young or self._value is None:
                self._value = atomic_store.read_json(self.path, self.default, self.form)
                self._stamp = stamp
            return self._value


_files = {}
_registry = threading.Lock()


def cached(path, default, form=None):
    key = os.path.realpath(path)
    with _registry:
        found = _files.get(key)
        if found is None:
            found = _files[key] = Cached(key, default, form)
        return found
