"""The prober behind every dataset listing: bounded, parallel, single flight.

Listing a folder opens (probes) every store on its page for its cell and gene counts, and classifies
every name of the folder. On a slow file system each of those is a wait, and done one after another
they add up. This module owns that work:

* ``probe_counts`` is the cached, signature-checked probe of ONE store (what
  ``data_routes._probe_dataset_counts`` was). Two threads asking for the same store share one probe
  (single flight).
* ``map_ordered`` runs a function over items in a pool and returns the results in the order of the
  items. ``server.listing_probe_threads`` (default 8) sizes the pool; 1 is the kill switch, serial
  and in order, as before. ``.h5ad`` jobs go to a pool of ONE thread: h5py's global lock serialises
  them anyway, and a handful of them waiting on that lock must not hold the threads the zarr probes
  and ``stat`` calls need.
* The request thread only waits, in slices of ``WAIT_SLICE_S``. A job already running is never
  stopped (it fills the cache for the next request); only the waiting stops.

Jobs run in a copy of the submitting thread's context, so the request (``current_app``, the
requester) is visible to them, with the client probe of ``core/cancel.py`` removed: a probe that
has started finishes whether or not the client is still there.
"""
import contextvars
import hashlib
import json
import logging
import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait

from ..core.zarr_reader import ZarrFormatError
from ..utils import paths, private_files
from . import atomic_store

logger = logging.getLogger(__name__)

DEFAULT_THREADS = 8
#: Seconds the request thread waits between two looks at its futures.
WAIT_SLICE_S = 0.05
#: Names one classification job handles.
CLASSIFY_CHUNK = 16

class ProbeCache:
    """Per-entry result of probing a store, keyed by path and validated against a cheap stat signature.

    Listing used to OPEN every store on every call; with this a repeat listing costs a handful of
    stat() calls per entry and only a new or rewritten store is opened again. Only DEFINITE answers
    are cached: counts, or the ZarrFormatError of a store in a format this server cannot read. A
    failed open is never cached: it can be transient (a link swapped under the listing, an NFS
    hiccup), and a cached failure kept the store unlisted in that worker until its signature changed.

    Two layers. The memory layer is per process. The file layer is one small file per store in
    ``<cache dir>/listing-probes/`` (0700, files 0600), so the other worker processes of a server
    read one local file instead of opening the store. It holds a path-derived name, a stat signature
    and two integers, and is consulted only after the access checks the listing runs before a probe.
    A listing never fails because the file layer cannot be read or written.

    The mapping methods (``get``, ``pop``, ``[]``, ``in``, ``clear``) are those of the memory layer,
    and ``clear`` also forgets the files this process knows of. ``lookup`` is the two-layer read.
    """

    def __init__(self):
        self._mem = {}
        self._known = set()        # files this process wrote or read
        self._warned = False

    # mapping of the memory layer
    def get(self, path, default=None):
        return self._mem.get(path, default)

    def __getitem__(self, path):
        return self._mem[path]

    def __contains__(self, path):
        return path in self._mem

    def pop(self, path, *default):
        return self._mem.pop(path, *default)

    def __setitem__(self, path, value):
        self._mem[path] = value
        self._write(path, *value)

    def clear(self):
        self._mem.clear()
        for name in list(self._known):
            try:
                os.unlink(name)
            except OSError:
                pass
        self._known.clear()

    def forget_memory(self):
        """Drop the memory layer only (what another worker process does not share)."""
        self._mem.clear()

    # the file layer
    @staticmethod
    def folder():
        return paths.cache_dir() / "listing-probes"

    def _file(self, path):
        return self.folder() / (hashlib.sha1(os.path.realpath(path).encode("utf-8")).hexdigest() + ".json")

    def lookup(self, path, sig):
        """``(sig, counts)`` for ``path`` when a layer holds an answer for exactly this signature, else None."""
        hit = self._mem.get(path)
        if hit is not None and hit[0] == sig:
            return hit
        try:
            name = self._file(path)
            with open(name, "r", encoding="utf-8") as fh:
                stored = json.load(fh)
            if stored.get("v") != 1 or stored.get("sig") != repr(sig):
                return None
            counts = ZarrFormatError(stored["error"]) if "error" in stored else (int(stored["counts"][0]), int(stored["counts"][1]))
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            return None
        self._known.add(str(name))
        self._mem[path] = (sig, counts)
        return self._mem[path]

    def _write(self, path, sig, counts):
        body = {"v": 1, "sig": repr(sig)}
        if isinstance(counts, ZarrFormatError):
            body["error"] = str(counts)
        else:
            body["counts"] = [int(counts[0]), int(counts[1])]
        try:
            name = self._file(path)
            private_files.private_dir(name.parent)
            tmp = name.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            with private_files.open_private(tmp, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(body))
            os.replace(tmp, name)
            self._known.add(str(name))
        except (OSError, ValueError, TypeError) as exc:
            if not self._warned:
                self._warned = True
                logger.warning("The listing's probe results are kept in memory only: %s", exc)

    def remove(self, path=None):
        """Delete the file of ``path``, or every file when it is None (a cache reset)."""
        if path is None:
            self.clear()
            try:
                for name in self.folder().glob("*.json"):
                    name.unlink()
            except OSError:
                pass
            return
        self._mem.pop(path, None)
        try:
            self._file(path).unlink()
        except OSError:
            pass


CACHE = ProbeCache()

# entry path -> stat signature of its last failed probe. Not a result cache: it only decides that
# a store which keeps failing is logged once per signature and is not retried within one listing.
FAILURES = {}

# Members whose stat changes when a store is (re)written. anndata recreates groups on write, so
# their directory mtimes move; zarr.json covers v3 stores; .zmetadata is the consolidated metadata
# a v2 store is opened from, and an edit in place leaves every directory alone.
SIGNATURE_MEMBERS = (".zgroup", ".zattrs", ".zmetadata", "zarr.json", "obs", "var", "X")


def signature(entry_path):
    """Cheap fingerprint of a dataset entry: stat() only, never opens it.

    It follows symlinks and carries the target's device and inode, so a link retargeted at another
    store changes the signature even when the two stores' mtimes and sizes agree.
    """
    st = os.stat(entry_path)
    if not os.path.isdir(entry_path):
        return (st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size)
    parts = [st.st_dev, st.st_ino, st.st_mtime_ns]
    for member in SIGNATURE_MEMBERS:
        try:
            mst = os.stat(os.path.join(entry_path, member))
            parts.append((member, mst.st_mtime_ns, mst.st_size))
        except OSError:
            parts.append((member, None))
    return tuple(parts)


def _retry_delay():
    """Pause before the one retry of a first failure; ``data_routes._LISTING_RETRY_DELAY_S`` (tests set it)."""
    from .routes import data_routes
    return data_routes._LISTING_RETRY_DELAY_S


def _probe_once(entry_path, probe):
    """The body of ``probe_counts``: signature, cache, then the open (retried once after a first failure)."""
    try:
        sig = signature(entry_path)
    except OSError:
        return None
    cached = CACHE.lookup(entry_path, sig)
    if cached is not None:
        return cached[1]
    known_failure = FAILURES.get(entry_path) == sig
    attempts = 1 if known_failure else 2
    for attempt in range(attempts):
        try:
            counts = probe(entry_path)
        except ZarrFormatError as exc:
            # A real dataset this server cannot read. Listing it, with the reason, beats dropping
            # it: a store that silently vanishes is as unexplained as one that silently reads as empty.
            counts = exc
        except atomic_store.LockTimeout as exc:
            return exc              # being written: no failure to remember, and the read waited for it already
        except Exception as exc:
            if attempt + 1 < attempts:
                time.sleep(_retry_delay())
                continue
            if not known_failure:
                logger.warning(f"Not listing {entry_path} (retried on later listings): "
                               f"{type(exc).__name__}: {exc}")
            FAILURES[entry_path] = sig
            CACHE.pop(entry_path, None)
            return None
        if FAILURES.pop(entry_path, None) is not None:
            logger.info(f"Listing {entry_path} again: it opened after an earlier failure")
        CACHE[entry_path] = (sig, counts)
        return counts


_flight_lock = threading.Lock()
_flights = {}       # entry path -> Future of the probe in progress


def probe_counts(entry_path, probe):
    """
    (cells, genes) for a listing entry, None if it could not be read as a dataset this time, or the
    ZarrFormatError when it is one in a zarr format this server cannot read, or the LockTimeout
    when it is being written (kept nowhere). ``probe`` does the
    expensive open; it runs only when the entry's stat signature differs from the cached one, or
    when the last probe failed. A second caller for a store being probed waits for that probe.
    """
    with _flight_lock:
        flight = _flights.get(entry_path)
        leader = flight is None
        if leader:
            flight = _flights[entry_path] = Future()
    if not leader:
        return flight.result()
    try:
        result = _probe_once(entry_path, probe)
    except BaseException as exc:
        flight.set_exception(exc)
        raise
    else:
        flight.set_result(result)
        return result
    finally:
        with _flight_lock:
            _flights.pop(entry_path, None)


# --- the pools --------------------------------------------------------------

_pool_lock = threading.Lock()
_pools = {}         # (pid, "zarr" | "h5ad") -> ThreadPoolExecutor


def configured_threads():
    """``server.listing_probe_threads``: at least 1, default 8."""
    try:
        from flask import current_app
        value = current_app.config.get("listing_probe_threads", DEFAULT_THREADS)
    except RuntimeError:
        value = DEFAULT_THREADS
    try:
        return max(1, int(value))
    except (TypeError, ValueError):
        return DEFAULT_THREADS


def _pool(kind):
    """The executor of ``kind``, made on first use, one per process (a forked worker makes its own)."""
    key = (os.getpid(), kind)
    with _pool_lock:
        pool = _pools.get(key)
        if pool is None:
            size = 1 if kind == "h5ad" else configured_threads()
            pool = _pools[key] = ThreadPoolExecutor(max_workers=size, thread_name_prefix=f"listing-probe-{kind}")
        return pool


def _in_context(ctx, fn, item):
    """Run ``fn(item)`` in ``ctx`` with the request's client probe removed (see the module docstring)."""
    from ..core import cancel
    ctx.run(cancel.set_probe, None)
    return ctx.run(fn, item)


#: What ``map_ordered`` puts in place of the answer of a job that had not finished within ``budget_s``.
TIMED_OUT = object()


def map_ordered(fn, items, h5ad=None, budget_s=None):
    """``[fn(item) for item in items]``, run in the pool, in the order of ``items``.

    ``h5ad(item)`` says which pool an item goes to. With ``server.listing_probe_threads`` at 1 (or one
    item) the work runs here, in order. A failure of ``fn`` raises from here, as it would in a loop.
    With ``budget_s`` the wait ends after that many seconds and the jobs not finished are ``TIMED_OUT``
    (one already running goes on to its end; one not yet started is dropped).
    """
    items = list(items)
    from ..core import cancel
    if configured_threads() <= 1 or len(items) <= 1:
        results = []
        for item in items:
            cancel.checkpoint("listing")
            results.append(fn(item))
        return results
    cancel.checkpoint("listing")
    futures = [_pool("h5ad" if h5ad is not None and h5ad(item) else "zarr")
               .submit(_in_context, contextvars.copy_context(), fn, item) for item in items]
    deadline = None if budget_s is None else time.monotonic() + budget_s
    try:
        pending = set(futures)
        while pending and (deadline is None or time.monotonic() < deadline):
            _done, pending = wait(pending, timeout=WAIT_SLICE_S)
            cancel.checkpoint("listing")
    except BaseException:
        for future in futures:
            future.cancel()      # one that has not started never will; one that has runs to the end
        raise
    for future in futures:
        future.cancel()
    return [future.result() if future.done() and not future.cancelled() else TIMED_OUT for future in futures]


def map_chunks(fn, items, size=CLASSIFY_CHUNK):
    """``[fn(item) for item in items]`` with the items taken in chunks of ``size`` per pool job."""
    items = list(items)
    chunks = [items[i:i + size] for i in range(0, len(items), size)]
    done = map_ordered(lambda chunk: [fn(item) for item in chunk], chunks)
    return [result for chunk in done for result in chunk]


def forget_all():
    """Forget every cached probe (what the tests, and a cache reset, mean by ``clear``)."""
    CACHE.clear()
    FAILURES.clear()
