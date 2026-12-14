"""The gate between our readers of an .h5ad file and the one writer that saves panel sets into it.

HDF5 has no transaction, so a write in place (``core/dataset_panel_sets.py``, "h5ad") must happen while none of
this server's own handles on the file is open, and the server's readers must wait for the few milliseconds it takes.
Every read of an .h5ad goes through ``h5ad_reader._open``, which takes this gate **shared** for the life of the
handle; the writer takes it **exclusive**. The gate is one lock file per dataset,
``<state dir>/dataset-locks/<sha1 of the real path>.lock``: ``flock`` across processes (gunicorn workers) and a
reader count across threads (the only protection on Windows, where the desktop app is a single process). The same
lock file is the per-dataset lock of ``atomic_store.locked`` that the zarr writer takes, so one dataset has one lock.

A reader that cannot get the gate within ``atomic_store.DEFAULT_LOCK_TIMEOUT`` seconds raises
``atomic_store.LockTimeout`` (the server answers 503 busy). A gate that cannot be set up at all (a state directory
that is not writable) lets reads through: it must never make a dataset unreadable.
"""
from __future__ import annotations

import contextlib
import hashlib
import os
import threading
import time
import weakref
from typing import Dict, Iterator, Optional
from annzarro.utils import private_files

try:
    import fcntl
except ImportError:  # Windows
    fcntl = None

__all__ = ["state_root", "lock_base", "shared", "exclusive", "holds_exclusive"]

_local = threading.local()
_cond = threading.Condition()
_state: Dict[str, Dict[str, int]] = {}


def state_root(explicit: Optional[str] = None) -> str:
    """The directory this feature keeps its lock files, intent markers and undo records in."""
    if explicit:
        return str(explicit)
    from annzarro.utils.paths import user_state_dir
    return str(user_state_dir())


def lock_base(path: str, state_dir: Optional[str] = None) -> str:
    """The lock of the dataset at ``path`` (``atomic_store.locked`` adds ``.lock``)."""
    real = os.path.realpath(path)
    return os.path.join(state_root(state_dir), "dataset-locks", hashlib.sha1(real.encode("utf-8", "replace")).hexdigest())


def holds_exclusive(path: str) -> bool:
    """True in the thread that holds the exclusive gate of ``path`` (its own reads must not wait for itself)."""
    return os.path.realpath(path) in getattr(_local, "held", ())


def _timeout() -> float:
    from ..server import atomic_store
    return atomic_store.DEFAULT_LOCK_TIMEOUT


def _entry(real: str) -> Dict[str, int]:
    return _state.setdefault(real, {"readers": 0, "writing": 0})


class _Shared:
    """One reader's hold on the gate; ``release`` is idempotent."""

    def __init__(self, real: str, fd: Optional[int]):
        self.real, self.fd, self.done = real, fd, False

    def release(self) -> None:
        if self.done:
            return
        self.done = True
        if self.fd is not None:
            with contextlib.suppress(OSError):
                os.close(self.fd)          # closing drops the flock
        with _cond:
            _entry(self.real)["readers"] -= 1
            _cond.notify_all()


def shared(path: str, state_dir: Optional[str] = None, timeout: Optional[float] = None) -> Optional[_Shared]:
    """Take the gate of ``path`` shared and return the hold (``release()`` it), or None when this thread holds the
    exclusive gate already or the gate cannot be set up. Raises ``atomic_store.LockTimeout`` after ``timeout`` s."""
    from ..server import atomic_store
    real = os.path.realpath(path)
    if holds_exclusive(path):
        return None
    timeout = _timeout() if timeout is None else timeout
    deadline = time.monotonic() + timeout
    with _cond:
        while _entry(real)["writing"]:
            left = deadline - time.monotonic()
            if left <= 0:
                raise atomic_store.LockTimeout(f"{path} is being written (waited {timeout:g} s)")
            _cond.wait(min(left, 0.05))
        _entry(real)["readers"] += 1
    fd = None
    try:
        if fcntl is not None:
            base = lock_base(path, state_dir) + ".lock"
            try:
                private_files.private_dir(os.path.dirname(base))
                fd = os.open(base, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
            except OSError:
                fd = None                       # no usable state directory: reads are never refused for that
            while fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise atomic_store.LockTimeout(f"{path} is being written by another process (waited {timeout:g} s)")
                    time.sleep(0.01)
                except OSError:
                    os.close(fd)
                    fd = None
    except BaseException:
        if fd is not None:
            os.close(fd)
        with _cond:
            _entry(real)["readers"] -= 1
            _cond.notify_all()
        raise
    return _Shared(real, fd)


def attach(handle, hold: Optional[_Shared]) -> None:
    """Release ``hold`` when ``handle`` is closed or collected (whichever comes first)."""
    if hold is not None:
        weakref.finalize(handle, hold.release)


@contextlib.contextmanager
def exclusive(path: str, state_dir: Optional[str] = None, timeout: Optional[float] = None) -> Iterator[None]:
    """Hold the dataset's lock and the gate exclusively: no reader of ours has the file open, and none opens it until
    this block ends (except the calling thread's own, which are let through). Not re-entrant."""
    from ..server import atomic_store
    real = os.path.realpath(path)
    timeout = _timeout() if timeout is None else timeout
    deadline = time.monotonic() + timeout
    base = lock_base(path, state_dir)
    private_files.private_dir(os.path.dirname(base))
    with atomic_store.locked(base, timeout=timeout):
        with _cond:
            _entry(real)["writing"] += 1
            try:
                while _entry(real)["readers"]:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        raise atomic_store.LockTimeout(f"{path} is being read (waited {timeout:g} s)")
                    _cond.wait(min(left, 0.05))
            except BaseException:
                _entry(real)["writing"] -= 1
                _cond.notify_all()
                raise
        held = getattr(_local, "held", None)
        if held is None:
            held = _local.held = set()
        held.add(real)
        try:
            yield
        finally:
            held.discard(real)
            with _cond:
                _entry(real)["writing"] -= 1
                _cond.notify_all()
