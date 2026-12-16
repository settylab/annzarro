"""The detection rate of every gene of a sparse matrix, kept on disk beside the moments files.

A control-adjusted score bins the genes by the share of cells with a finite NON-ZERO value among those that have a value (NaN values are left out). Counting non-zero values (not
stored entries, which differ when a store keeps explicit zeros) reads every stored value once. That pass is paid once
per store here, not once per score: the figure is the same for every signature, seed and bin setting.

**Never inside the dataset.** The file is ``moments dataset dir/detection/<sha1(layer, array signature)>.npz``, so the
admin's cache reset (``moments_cache.clear``) and the moments cache's size limit (``moments_cache_total_mb``, least
recently used first) cover it. AnnZarro writes nothing into a store.

**What invalidates it.** The layer signature of ``moments_cache`` (a digest of every chunk's ``(coordinates, size,
mtime_ns, ctime_ns, inode)``, or ``(size, ETag)`` on a remote store, read from a listing, never from the consolidated
metadata) is stored with the figures and compared on every lookup: any chunk that moved makes the file unused, and the
next score counts again and replaces it. The racy-timestamp rule of the moments file applies: a file is written only
when the newest chunk was already ``RACY_S`` seconds old when the count began, and the store is listed again after the
count and must give the same signature. A store whose listing gives no stamp at all is never kept.

A problem here is never a problem of the score: any failure is a miss, and the score counts directly.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import threading
import time
from typing import Callable, Optional

import numpy as np

from . import moments_cache as mc
from annzarro.utils import private_files

logger = logging.getLogger(__name__)

ALGORITHM_VERSION = 2


def _path(view: "mc.LayerView") -> str:
    return os.path.join(mc.dataset_dir(view.dataset_path), "detection",
                        mc._digest([view.input_name, view.array_sig, ALGORITHM_VERSION])[:32] + ".npz")


def _snapshot(view: "mc.LayerView"):
    return view.snapshot(max(view.n_chunks, 1), fresh=True)


def _load(path: str, snap, view: "mc.LayerView") -> Optional[np.ndarray]:
    try:
        with np.load(path, allow_pickle=False) as z:
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
            stat = np.array(z["stat"], dtype=np.float64)
    except FileNotFoundError:
        return None
    except Exception as exc:                  # truncated, not a zip, wrong members: an unreadable file is an absent one
        logger.warning("detection: unreadable file %s removed (%s: %s)", path, type(exc).__name__, exc)
        with contextlib.suppress(OSError):
            os.remove(path)
        return None
    if meta.get("v") != ALGORITHM_VERSION or meta.get("layer_sig") != snap.layer_sig \
            or meta.get("n_var") != view.n_var or meta.get("n_obs") != view.n_obs or stat.shape != (view.n_var,):
        return None
    with contextlib.suppress(OSError):
        os.utime(path)                        # least recently used goes first when the cache is over its size
    return stat


def _save(path: str, snap, view: "mc.LayerView", stat: np.ndarray) -> None:
    if view.same_file is not None and not view.same_file():
        return
    private_files.private_dir(os.path.dirname(path))
    meta = {"v": ALGORITHM_VERSION, "layer": view.input_name, "layer_sig": snap.layer_sig, "n_obs": view.n_obs,
            "n_var": view.n_var, "dataset": str(view.dataset_path), "saved": time.time()}
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with private_files.open_private(tmp, "wb") as f:
            np.savez(f, meta=np.frombuffer(json.dumps(meta).encode("utf-8"), dtype=np.uint8), stat=stat)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    mc._evict(mc.root_dir(), keep=path)


def lookup(reader, dataset_path: str, input_name: str) -> Optional[np.ndarray]:
    """The kept detection rates of the matrix if the store is as they were counted on, else None. Lists the chunks,
    reads no value."""
    try:
        with mc.open_layer(reader, dataset_path, input_name) as view:
            if view.layout == "dense" or view.volatile():
                return None
            return _load(_path(view), _snapshot(view), view)
    except Exception as exc:
        logger.info("detection: lookup of %s failed (%s: %s)", dataset_path, type(exc).__name__, exc)
        return None


def counted(reader, dataset_path: str, input_name: str, count: Callable[[], np.ndarray]) -> np.ndarray:
    """``count()`` (the pass over the matrix) unless the kept figures are valid; what it returns is kept when the store
    held still while it was read. ``count`` raises (a stop, a failed read) as it would without the cache."""
    view_cm = None
    try:
        view_cm = mc.open_layer(reader, dataset_path, input_name)
        view = view_cm.__enter__()
        if view.layout == "dense" or view.volatile():
            view_cm.__exit__(None, None, None)
            view_cm = None
            return count()
        path, before = _path(view), _snapshot(view)
        kept = _load(path, before, view)
        if kept is not None:
            return kept
        newest = max((b.newest for b in before.blocks if b.newest is not None), default=None)
        racy = newest is not None and newest / 1e9 > mc._now() - mc.RACY_S
    except Exception as exc:
        logger.info("detection: no cache for %s (%s: %s)", dataset_path, type(exc).__name__, exc)
        if view_cm is not None:
            with contextlib.suppress(Exception):
                view_cm.__exit__(None, None, None)
        return count()
    try:
        stat = count()
        if not racy:
            try:
                after = _snapshot(view)
                if after.layer_sig == before.layer_sig:
                    _save(path, before, view, stat)
            except Exception as exc:
                logger.info("detection: not kept for %s (%s: %s)", dataset_path, type(exc).__name__, exc)
        return stat
    finally:
        with contextlib.suppress(Exception):
            view_cm.__exit__(None, None, None)
