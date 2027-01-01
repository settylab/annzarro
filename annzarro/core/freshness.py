"""Which version of a dataset a reply was read from: one token per dataset.

Two caches answer a repeated read without touching the store: the browser's
HTTP cache, revalidated with an ETag (server/http_cache.py), and the
server's result cache (core/caching.py). Both must agree on whether the
store changed. They did not: the ETag followed a stat() fingerprint of the
store while the result cache was keyed by request alone, so after an
anndata rewrite the new tag was sent with the old body from the result
cache, and the browser kept that body under a tag it did not match.

``token(path)`` is the one answer both use. A request computes it once
(``pinned``): the ETag it sends and the result-cache entries it reads or
writes carry the same token, so a body is never served under a tag it was
not read under. ``current(path)`` is the pinned token inside a request and
a fresh one outside.

The token is computed WITHOUT reading any data, from two parts:

* a stat() fingerprint of the store: anndata rewrites recreate groups (so does AnnZarro's own save of a
  panel set into a dataset, if enabled: it moves the same stat() values and the token with them),
  which moves their directory mtimes; zarr rewrites an array's metadata
  file; an .h5ad file has its mtime and size. An in-place write of chunk
  files (``g['obs/x'][:] = v``) moves none of these, but for the names of
  cells and genes, whose own files are looked at too (axis_marks.py).
* the dataset's generation: a small file per dataset in the state
  directory (``~/.annzarro/freshness``), replaced on every bump. A cache
  reset bumps it, and so does every refresh (``revalidate``: POST
  /api/v1/data/refresh, open to every user), whatever its walk found: a
  chunk file rewritten in place under its old name moves nothing a walk can
  see on a store too large to walk, or on a network file system whose
  mtimes lie (operator decision 44). Every server process on the machine, each
  gunicorn worker included, stats the same file, so one bump reaches all of
  them; a reset used to clear only the worker that answered it.

Of a remote store a few files are asked for their tags and times (axis_marks.py): are they others than before, a new
generation begins. Its replies get no ETag.
"""

import contextlib
import contextvars
import hashlib
import json
import logging
import os
import tempfile
import threading
import time
from typing import Optional

from . import axis_marks, store_confine
from .remote import is_remote_path
from annzarro.utils import private_files

logger = logging.getLogger(__name__)

# Members whose stat changes when a store, or one of its groups, is rewritten.
_FINGERPRINT_MEMBERS = (".zgroup", ".zattrs", "zarr.json", ".zmetadata",
                        "X", "obs", "var", "layers", "obsm", "varm", "obsp",
                        "varp", "uns")


def store_fingerprint(dataset_path) -> Optional[str]:
    """A stat()-only fingerprint of a local store or file; None if unavailable."""
    if not dataset_path or is_remote_path(dataset_path):
        return None
    if not store_confine.permitted(dataset_path):
        return None
    try:
        st = os.stat(dataset_path)
    except OSError:
        return None
    if not os.path.isdir(dataset_path):
        return f"{st.st_mtime_ns}:{st.st_size}"
    parts = [str(st.st_mtime_ns)]
    for member in _FINGERPRINT_MEMBERS:
        try:
            if not store_confine.permitted(os.path.join(dataset_path, member)):
                continue
            mst = os.stat(os.path.join(dataset_path, member))
            parts.append(f"{member}:{mst.st_mtime_ns}:{mst.st_size}")
        except OSError:
            pass
    return "|".join(parts)


# --- generations ---------------------------------------------------------

_ALL = "all"
# bumps that could not be written (no writable state directory): this process only
_local = {}
_local_lock = threading.Lock()


def _generation_dir():
    from ..utils.paths import user_state_dir
    return user_state_dir() / "freshness"


def _key(dataset_path) -> str:
    if dataset_path is None:
        return _ALL
    name = str(dataset_path)
    if not is_remote_path(name):
        name = os.path.realpath(name)
    return hashlib.sha1(name.encode("utf-8", "surrogateescape")).hexdigest()


def generation(dataset_path=None) -> str:
    """The dataset's generation (``None``: the one every dataset shares)."""
    key = _key(dataset_path)
    try:
        st = os.stat(_generation_dir() / key)
        gen = f"{st.st_ino}:{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        gen = "0"
    local = _local.get(key)
    return gen if local is None else f"{gen}+{local}"


def state(dataset_path) -> dict:
    """What the last bump recorded for the dataset ({} if none)."""
    try:
        with open(_generation_dir() / _key(dataset_path), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


_state_cache = {}


def recorded(dataset_path) -> dict:
    """``state(dataset_path)``, read again only when the generation moved: the
    readers ask on every open (whether to skip stale consolidated metadata)."""
    key, gen = _key(dataset_path), generation(dataset_path)
    hit = _state_cache.get(key)
    if hit is not None and hit[0] == gen:
        return hit[1]
    value = state(dataset_path)
    _state_cache[key] = (gen, value)
    return value


def bump(dataset_path=None, **recorded) -> None:
    """Start a new generation of the dataset (``None``: of every dataset).

    The file is replaced, not rewritten, so its inode changes and every
    process sees a new generation on its next stat(). ``recorded`` is kept
    in the file for the next refresh (``state``).
    """
    if dataset_path is not None and is_remote_path(dataset_path):
        from . import moments_cache               # the raw chunk bytes a remote store caches are of the old generation
        moments_cache.drop_remote_cache_of(str(dataset_path))
    key = _key(dataset_path)
    # What an earlier bump recorded (a stale consolidated metadata finding)
    # holds until a refresh records otherwise: a cache reset right after a
    # refresh (the desktop's Refresh does both) used to drop it, and the
    # store was read through the stale metadata again.
    kept = {k: v for k, v in state(dataset_path).items() if k not in ("dataset_path", "time", "reason")} \
        if dataset_path is not None else {}
    body = {**kept, "dataset_path": None if dataset_path is None else str(dataset_path),
            "time": time.time(), **recorded}
    folder = _generation_dir()
    try:
        private_files.private_dir(folder)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{key}.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(body, f)
        os.replace(tmp, folder / key)
    except OSError as exc:
        logger.warning(f"Freshness of {dataset_path or 'all datasets'} kept in this process only: {exc}")
        with _local_lock:
            _local[key] = _local.get(key, 0) + 1


def token(dataset_path) -> Optional[str]:
    """The dataset's current freshness token, or None for a missing local path."""
    if not dataset_path:
        return None
    names = axis_marks.names(dataset_path) if is_remote_path(dataset_path) else None        # may begin a new generation: before it is read
    gen = f"{generation(dataset_path)}/{generation(None)}"
    if is_remote_path(dataset_path):
        return f"remote|{names}|{gen}"
    fingerprint = store_fingerprint(dataset_path)
    return None if fingerprint is None else f"{fingerprint}|{axis_marks.names(dataset_path)}|{gen}"


# --- refresh: is the store on disk still what was served? -----------------

#: A refresh walks every file of a store; past this many seconds it stops
#: (a store too large to fingerprint fully, e.g. 95.6M cells).
DEEP_BUDGET_S = 3.0
#: A refresh walks a dataset at most this often (``server.refresh_min_interval_s``);
#: one asked for sooner waits for the next walk (``revalidate``).
REFRESH_MIN_INTERVAL_S = 10.0


def deep_fingerprint(dataset_path, budget_s: float = DEEP_BUDGET_S):
    """``(digest, complete)``: a digest of every file's path, mtime and size,
    and False when the walk stopped at ``budget_s`` (digest None). (None,
    True) for a remote or missing store, which has no files to walk.

    This is what sees an in-place chunk write. It reads no data, but it
    stats every chunk file, so it runs on a refresh, never per request.
    """
    if not dataset_path or is_remote_path(dataset_path):
        return None, True
    if not store_confine.permitted(dataset_path):
        return None, True
    try:
        st = os.stat(dataset_path)
    except OSError:
        return None, True
    if not os.path.isdir(dataset_path):
        return f"file:{st.st_mtime_ns}:{st.st_size}", True
    digest = hashlib.sha1()
    deadline = time.monotonic() + budget_s
    stack, seen = [str(dataset_path)], 0
    while stack:
        folder = stack.pop()
        if time.monotonic() > deadline:
            return None, False
        if not store_confine.permitted(folder):
            continue
        try:
            with os.scandir(folder) as entries:
                for entry in sorted(entries, key=lambda e: e.name):
                    seen += 1
                    if seen % 1024 == 0 and time.monotonic() > deadline:
                        return None, False
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                            continue
                        est = entry.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    digest.update(f"{entry.path}\0{est.st_mtime_ns}\0{est.st_size}\n"
                                  .encode("utf-8", "surrogateescape"))
        except OSError:
            continue
    return digest.hexdigest(), True


def _checked_file(dataset_path):
    # beside the generation file, not in it: recording a walk that found
    # nothing must not start a new generation
    return _generation_dir() / f"{_key(dataset_path)}.checked"


def last_check(dataset_path) -> dict:
    try:
        with open(_checked_file(dataset_path), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _record_check(dataset_path, body) -> None:
    folder = _generation_dir()
    try:
        private_files.private_dir(folder)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=f".{_key(dataset_path)}.c.")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(body, f)
        os.replace(tmp, _checked_file(dataset_path))
    except OSError as exc:
        logger.warning(f"Refresh of {dataset_path} not recorded: {exc}")


# per dataset in this process: one walk at a time, and at most one walk
# scheduled for the end of the interval
_run_locks = {}
_scheduled = {}           # key -> (floor, threading.Timer)
_walks_lock = threading.Lock()


def _run_lock(key):
    with _walks_lock:
        return _run_locks.setdefault(key, threading.Lock())


def _from_record(record) -> dict:
    """The answer a recorded walk gives, without walking again."""
    status = record.get("status", "full")
    return {"changed": bool(record.get("changed", False)), "checked": status == "full",
            "status": status, "refreshed": True, **(record.get("inspected") or {}), "waited_s": 0.0, "shared": True}


def revalidate(dataset_path, min_interval_s: float = REFRESH_MIN_INTERVAL_S,
               budget_s: float = DEEP_BUDGET_S, inspect=None, after=None) -> dict:
    """A refresh: walk the store and start a new generation, always.

    Every cache of derived values (the result cache, the ETags, the grouping
    cache, the name index, the rankings) is keyed on the generation, so a
    refresh drops what the server remembered of the dataset in every worker,
    whether or not the walk saw a change. The walk still reports what it
    found (``changed``, ``status``, the consolidated metadata finding).

    Any user may ask for this, so it is bounded, but never answered with a
    walk older than the call: a user who writes from Jupyter and presses
    Refresh must see the write. And it never holds the request: a worker
    that slept here for the rate limit stalled every other user of a sync
    gunicorn worker (issue #83).

    * Every walk starts a new generation: a store whose chunk files were
      overwritten in place looks unchanged to a stat() walk, and a user asking
      for a refresh means "read it again". The rate limit below is what keeps
      one user from making every other user re-read at will.
    * A dataset is walked at most once per ``min_interval_s``, across
      processes (the last walk is recorded beside the generation file).
      Outside the window the walk runs now (bounded by ``budget_s``).
      Inside it, or while another walk runs, one walk is scheduled for the
      window's end, shared by every caller, and the call answers at once
      ``{"status": "scheduled", "after": t, "retry_after_s": s}``. Asking
      again with ``after=t`` returns the result of the first walk that
      started at or after ``t`` once there is one (and ``scheduled`` again
      until then).
    * A walk stops at ``budget_s``: a store too large to fingerprint fully
      answers ``status: "partial"`` (``changed`` is then unknown, False
      unless the consolidated metadata moved) and is bumped all the same.

    ``inspect()`` returns further state recorded with the walk (whether the
    consolidated metadata is stale); a change in it is a change of the store.
    Returns ``{"changed", "checked", "status", "waited_s", ...inspected}``.
    """
    key = _key(dataset_path)
    now = time.time()
    floor = now if after is None else min(float(after), now)
    record = last_check(dataset_path)
    if after is not None and record.get("started", 0) >= floor:
        return _from_record(record)
    due = max(floor, record.get("started", 0) + min_interval_s)
    if due <= now:
        lock = _run_lock(key)
        if lock.acquire(blocking=False):
            try:
                return {**_walk(dataset_path, budget_s, inspect, time.time()), "waited_s": 0.0}
            finally:
                lock.release()
        due = now                                 # a walk is running: the next one
    _schedule(dataset_path, key, floor, due, budget_s, inspect)
    return {"changed": None, "checked": False, "status": "scheduled", "waited_s": 0.0,
            "after": floor, "retry_after_s": round(max(0.2, due - now) + 0.2, 1)}


def _schedule(dataset_path, key, floor, due, budget_s, inspect):
    """Make sure a walk that starts at or after ``floor`` runs at ``due``."""
    with _walks_lock:
        pending = _scheduled.get(key)
        if pending is not None and pending[0] >= floor:
            return                                # it already covers this call
        timer = threading.Timer(max(0.0, due - time.time()), _scheduled_walk,
                                args=(dataset_path, key, floor, budget_s, inspect))
        timer.daemon = True
        _scheduled[key] = (floor, timer)
    timer.start()


def _scheduled_walk(dataset_path, key, floor, budget_s, inspect):
    with _run_lock(key):                          # after a walk that is running
        with _walks_lock:
            pending = _scheduled.get(key)
            if pending is not None and pending[0] == floor:
                del _scheduled[key]
        if last_check(dataset_path).get("started", 0) >= floor:
            return                                # another process walked meanwhile
        try:
            _walk(dataset_path, budget_s, inspect, time.time())
        except Exception as exc:                  # a background thread: log, never raise
            logger.warning(f"Scheduled refresh of {dataset_path} failed: {exc}")


def _walk(dataset_path, budget_s, inspect, started):
    previous = last_check(dataset_path)
    deep, complete = deep_fingerprint(dataset_path, budget_s)
    inspected = inspect() if inspect else {}
    status = "remote" if (deep is None and complete) else ("full" if complete else "partial")
    before = state(dataset_path)
    changed = any(before.get(k) != v for k, v in inspected.items())
    if status == "full" and previous.get("deep") != deep:
        changed = True
    bump(dataset_path, reason="refresh", **inspected)        # always: see revalidate
    _record_check(dataset_path, {"started": started, "time": time.time(),
                                 "deep": deep if status == "full" else previous.get("deep"),
                                 "status": status, "inspected": inspected, "changed": changed})
    result = {"changed": changed, "checked": status == "full", "status": status, "refreshed": True, **inspected}
    if status == "partial":
        result["message"] = (f"Store too large to fingerprint fully in {budget_s:g} s: the walk cannot say what "
                             "changed, so everything remembered of it was dropped and is read again.")
    return result


_pinned = contextvars.ContextVar("annzarro_freshness_pinned", default=None)


@contextlib.contextmanager
def pinned(dataset_path):
    """Compute the token once for the work inside (one request) and yield it."""
    tok = token(dataset_path) if dataset_path else None
    reset = _pinned.set((str(dataset_path), tok) if dataset_path else None)
    try:
        yield tok
    finally:
        _pinned.reset(reset)


def current(dataset_path) -> Optional[str]:
    """The pinned token for ``dataset_path`` inside ``pinned``, else a fresh one."""
    pin = _pinned.get()
    if pin is not None and pin[0] == str(dataset_path):
        return pin[1]
    return token(dataset_path)
