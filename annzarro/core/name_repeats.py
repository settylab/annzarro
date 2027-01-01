"""Whether a dataset's cell names repeat (colour audit, suspect 10), computed once per dataset state.

A name lookup takes the FIRST cell of a name, so with repeated names every later duplicate takes the first one's values. The page
says so when names repeat; this is where that is counted: once for the WHOLE obs index (never per subset or part), under the read
budget, in memory of 8 bytes a name (64-bit hashes of the names, sorted, adjacent ones compared: no set of the names), and kept on
disk per dataset state, so neither a part step nor a restart reads the names again. Above ``MAX_NAMES`` it is not checked, and says so.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from typing import Callable, Dict

import numpy as np

from . import name_index, read_guard
from .name_index import NameChunks
from .remote import counted
from annzarro.utils import private_files

#: Cells above which the names are not checked (8 bytes a name, twice while sorted).
MAX_NAMES = 20_000_000


def _names_of(chunk):
    """The names of one chunk: strings, or newline-joined UTF-8 with the item byte lengths."""
    if isinstance(chunk, tuple):
        joined, lengths = chunk
        out, pos = [], 0
        for ln in np.asarray(lengths).tolist():
            out.append(bytes(joined[pos:pos + ln]))
            pos += ln + 1
        return out
    return [("" if v is None else str(v)).encode("utf-8", "surrogatepass") for v in chunk]


def _hashes(names) -> np.ndarray:
    blake = hashlib.blake2b
    return np.fromiter((int.from_bytes(blake(n, digest_size=8).digest(), "little") for n in names), dtype=np.uint64, count=len(names))


def count_repeats(source) -> int:
    """How many names repeat an earlier one in ``source`` (a list of names or NameChunks), by 64-bit hashes of the names."""
    chunks = source if isinstance(source, NameChunks) else [source]
    parts = [_hashes(_names_of(chunk)) for chunk in chunks]
    if not parts:
        return 0
    hashes = np.concatenate(parts)
    hashes.sort()
    return int(np.count_nonzero(hashes[1:] == hashes[:-1]))


def _file(dataset_path: str) -> str:
    from ..utils.paths import cache_dir
    key = hashlib.sha1(os.path.realpath(str(dataset_path)).encode("utf-8", "surrogateescape")).hexdigest()
    return os.path.join(str(cache_dir()), "name_repeats", key + ".json")


def _signature(dataset_path: str) -> str:
    return json.dumps(name_index._signature(dataset_path), default=str)


_locks: Dict[str, threading.Lock] = {}
_locks_lock = threading.Lock()


@counted()
def _kept(path: str, sig: str):
    try:
        with open(path, encoding="utf-8") as fh:
            kept = json.load(fh)
        if kept.get("signature") == sig:
            return kept["result"]
    except (OSError, ValueError, KeyError):
        pass
    return None


def repeats(dataset_path: str, load_names: Callable, n_hint=None) -> Dict:
    """``{"known": bool, "repeats": int or None, "n": int or None, "limit": MAX_NAMES}``, from the disk cache when the dataset
    is as it was, else counted now and kept. One count per dataset at a time (a second tab waits for the first and reads its answer),
    admitted to the read budget BEFORE the names are read: ``n_hint`` is how many cells there are, when the caller knows (a source
    that arrives as a plain list is otherwise sized only once it is in memory)."""
    sig = _signature(dataset_path)
    path = _file(dataset_path)
    found = _kept(path, sig)
    if found is not None:
        return found
    with _locks_lock:
        lock = _locks.setdefault(path, threading.Lock())
    with lock:
        found = _kept(path, sig)            # the count another request made while this one waited
        if found is not None:
            return found
        if n_hint is not None and n_hint > MAX_NAMES:
            result = {"known": False, "repeats": None, "n": int(n_hint), "limit": MAX_NAMES}
        else:
            with read_guard.admit(16 * int(n_hint or 0) + (1 << 20)):
                source = load_names()
                n = source.n if isinstance(source, NameChunks) else len(source)
                if n is not None and n > MAX_NAMES:
                    result = {"known": False, "repeats": None, "n": int(n), "limit": MAX_NAMES}
                else:
                    result = {"known": True, "repeats": count_repeats(source), "n": None if n is None else int(n), "limit": MAX_NAMES}
        try:
            private_files.private_dir(os.path.dirname(path))
            tmp = f"{path}.{os.getpid()}.tmp"
            with private_files.open_private(tmp, "w", encoding="utf-8") as fh:
                json.dump({"signature": sig, "result": result}, fh)
            os.replace(tmp, path)
        except OSError:
            pass          # not kept: counted again next time
        return result
