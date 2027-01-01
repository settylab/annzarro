"""Which cells and genes the numbers of a request mean: one short mark, given with the names and sent back with each number.

A page keeps the names of the cells and genes it shows and asks for values by their place. The place of a cell is its
place in the file the names were read from; a file written anew may hold another cell there. So ``/data/subset`` gives a
mark with the cells it describes, the page sends it (``mark=``) with every request that goes by place, and the server
answers only while the places still mean the same cells and genes (``Asked``; the hooks are in server/axis_guard.py).

The mark is ``<names>.<rows>``:

* ``names``: the files the names of cells and genes lie in (the index column of ``obs`` and ``var``, its chunks among
  them), each with inode, size and time. Nothing of a folder and not the inode's own time: a new root of hard-linked files
  has new folders and moves that time, and its names are the same files. Another column, layer or panel set moves none of
  it. An .h5ad is one file. When the files are others, the names decide: a digest of them, kept by this mark
  (``digest``), so a store written anew with the same cells goes on.
* ``rows``: a digest of the rows of the part of the cells shown, ``a`` for every cell.

A store on the network is asked for what it says of a few files, without reading them (``_see_remote``): its listing, and
the first, the middle and the last chunk of the names of cells and of genes, by their tags, else by their times and sizes. When
these are others the names are not read to compare them: the page is told. A change in other chunks alone is not seen.
"""

import contextlib
import contextvars
import hashlib
import json
import logging
import os
import threading
import time
from collections import deque
from concurrent.futures import Future
from concurrent.futures import TimeoutError as NotYet
from pathlib import Path
from typing import Optional

from . import store_confine
from .remote import is_remote_path, read_since

logger = logging.getLogger(__name__)

ALL = "a"
#: A look at the files is shared for this long by the requests of one process, before they read. After a read it never is.
KEEP_S = 1.0
#: The same for a store on the network, where each look is a round trip. After a read a new look is made there too.
KEEP_REMOTE_S = 5.0
#: An address that does not answer in time is not asked again for so long at first, and twice as long each time, up to this. Meanwhile
#: it counts as it was when it answered last: what it holds is read as ever, and a file written anew is noticed at its next answer
SILENT_MOST_S = 60.0
#: A digest nobody asked for yet is reckoned this long after a dataset was opened, behind the reads of the opening.
RECKON_AFTER_S = 5.0
#: Of the requests whose files are others one for each dataset waits this long for the digest of the names as they are now;
#: the others, and that one behind it, are answered ``Comparing``, and the page asks again by itself.
WAIT_S = 5.0
#: An answer that is under way holds its thread already: at its end it waits this long
END_WAIT_S = 20.0
#: One process reckons a dataset's digest; another waits this long for it, behind every request
LOCK_S = 600.0
#: An opening that meets a file just being written looks again for this long
OPEN_WAIT_S = 2.0
#: Digests kept for each dataset, a small file each: a page may stay open over many exchanges of its root
KEPT = 500

_lock = threading.Lock()
_looks = {}         # what was looked at -> (when the look began, what it saw)
_looking = {}       # what is looked at -> the lock of its lookers
_silent = {}        # a store on the network that did not answer -> (until when it is not asked, for how long)
_listed = {}        # a store on the network -> {a file: what it was known by last}, or None: its tags say nothing
_same = {}          # (dataset, one names' mark, another) -> whether their names are the same
_reckoning = {}     # (dataset, names' mark) -> Future
_queue = deque()    # those of _reckoning not begun
_reckoner: Optional[threading.Thread] = None
_waiting = set()    # the datasets a request waits for
_enabled = True
_digest_kept = {}   # (dataset, names' mark) -> digest: where the state folder cannot be written, too


# --- the files -------------------------------------------------------------

def _files(folder: str, below: str = "") -> list:
    """Every file below ``folder`` with its inode, size and time, by name."""
    if not store_confine.permitted(folder):
        return []
    out = []
    with os.scandir(folder) as entries:
        for entry in entries:
            name = f"{below}/{entry.name}"
            if entry.is_dir():
                out += _files(entry.path, name)
            else:
                st = entry.stat()
                out.append((name, st.st_ino, st.st_size, st.st_mtime_ns))
    return sorted(out)


def _index_of(table: str) -> str:
    """The name of the index column of ``obs`` or ``var``, as the table's own document says it."""
    for document, inner in (("zarr.json", "attributes"), (".zattrs", None)):
        try:
            if store_confine.permitted(os.path.join(table, document)):
                with open(os.path.join(table, document), encoding="utf-8") as fh:
                    said = json.load(fh)
                return str((said.get(inner) or {} if inner else said).get("_index", "_index"))
        except FileNotFoundError:
            continue
    return "_index"


def _see(root: str, columns) -> list:
    """The files of the names (``columns`` None), or those of some columns of the cells: their codes and their categories."""
    if columns is None:
        seen = []
        for table in ("obs", "var"):
            folder = os.path.join(root, table)
            index = _index_of(folder)
            # a table of an old store is one array: its files are the table's own
            own = os.path.join(folder, index)
            seen.append((table, index, _files(own if os.path.isdir(own) else folder)))
        return seen
    seen = []
    for name in columns:
        folders = [os.path.join(root, "obs", name), os.path.join(root, "obs", "__categories", name)]
        found = [_files(folder) for folder in folders if ".." not in name.split("/") and os.path.isdir(folder)]
        if not any(found):
            return None
        seen.append((name, found))
    return seen


def _seen_remote(url: str, opening: bool) -> Optional[list]:
    try:
        return _see_remote(url, opening)
    except Exception as exc:        # what is wrong with it, the read itself says
        logger.info("%s does not say whether it was written anew: %s", url, exc)
        return None


def _name_chunks(root) -> list:
    """The first, the middle and the last file of the names of the cells and of the genes, by their keys in the store of ``root``."""
    keys = []
    for table in ("obs", "var"):
        node = root[table]
        array = node if hasattr(node, "shape") else node[str(node.attrs.get("_index", "_index"))]
        each = (getattr(array, "shards", None) or array.chunks)[0]          # a shard is one file
        count = max(1, -(-array.shape[0] // max(1, each)))
        for place in sorted({0, count // 2, count - 1}):
            meta = getattr(array, "metadata", None)
            keys.append(array._chunk_key((place,)) if meta is None or not hasattr(meta, "encode_chunk_key")
                        else f"{array.path}/{meta.encode_chunk_key((place,))}")
    return keys


def _comes_back(looks) -> bool:
    """Whether a file is known by one thing, by another and by the first again in looks one right after the other: no file does that, only
    a server that is several, each with tags of its own for the same file. A file put back from a backup has its old tag, and keeps it."""
    marks = [mark for mark, before in zip(looks, [None] + looks) if mark and mark != before]
    return len(set(marks)) < len(marks)


def _see_remote(url: str, opening: bool) -> Optional[list]:
    """What a store on the network says of the files of its names. Is anything it says, of its listing too, other than at the last look,
    a new generation of the dataset begins, and what was kept of it is read anew. None where a file of the names is not told.
    What it does not say once (refused, or not in time) is no change. A store whose tags come and go (:func:`_comes_back`) says nothing
    from then on: one mark for whatever it holds, so its pages are told of a change once and never again."""
    from . import freshness, get_reader
    from .remote import MARKS_WAIT_S, at_most, file_marks
    reader = get_reader(url)
    if url not in _listed:              # opened before anybody looked: from when it is, nobody knows
        reader.forget_remote(url, time.monotonic() - KEEP_REMOTE_S)
    for _ in range(2):
        if url in _listed and _listed[url] is None:
            return ["its tags say nothing"]
        with contextlib.nullcontext() if opening else at_most(MARKS_WAIT_S):       # as long as each question of file_marks may take
            root = reader._get_remote_root(url)
            chunks = _name_chunks(root)
        # those of its format alone: over http a file that is not there is asked for twice, one after the other
        keys = (["zarr.json"] if getattr(getattr(root, "metadata", None), "zarr_format", 2) == 3 else [".zmetadata", ".zattrs"]) + chunks
        said, seen = dict(zip(keys, file_marks(url, keys))), _listed.setdefault(url, {})
        others = [key for key, mark in said.items() if mark and key in seen and mark != seen[key]]
        if others and any(map(_comes_back, map(list, zip([seen[key] for key in others], [said[key] for key in others],
                                                         *(file_marks(url, others) for _ in range(3)))))):
            logger.warning("%s gives the same file different tags: that it was written anew cannot be seen", url)
            _listed[url] = None
        seen.update((key, mark) for key, mark in said.items() if mark)
        if not others:
            break
        freshness.bump(url, reason="written_anew")
    return None if any(key not in seen for key in chunks) else [seen[key] for key in chunks]


def _look(dataset_path, columns=None, since: Optional[float] = None) -> Optional[str]:
    """What the files are like, as a short text; None where they cannot say it. A look that began at ``since`` or later
    will do (default: ``KEEP_S`` ago; infinity: none but a new one); those who ask at once share one."""
    remote = is_remote_path(dataset_path)
    if not dataset_path or remote and columns is not None:
        return None
    root = str(dataset_path)
    what = (root, columns)
    since = time.monotonic() - (KEEP_REMOTE_S if remote else KEEP_S) if since is None else since
    with _lock:
        mine = _looking.setdefault(what, threading.Lock())
    with mine:
        kept = _looks.get(what)
        if kept is not None and kept[0] >= since:
            return kept[1]
        opening, last = since == float("inf"), kept and kept[1]
        until, waited = _silent.get(root, (0.0, 0.0))
        if time.monotonic() < until and not opening:
            return last
        began = time.monotonic()
        try:
            if remote:
                seen = _seen_remote(root, opening)
                if seen is None:
                    waited = min(SILENT_MOST_S, 2 * waited or KEEP_REMOTE_S)
                    _silent[root] = (time.monotonic() + waited, waited)
                    return last
                _silent.pop(root, None)
            elif not store_confine.permitted(root):
                return None
            elif os.path.isdir(root):
                seen = _see(root, columns)
            else:
                st = os.stat(root)
                seen = [st.st_ino, st.st_size, st.st_mtime_ns]
        except (OSError, ValueError):           # a file that goes as it is looked at: no answer, and none is kept
            _looks.pop(what, None)
            return None
        text = hashlib.blake2b(json.dumps(seen).encode("utf-8", "surrogatepass"), digest_size=9).hexdigest()
        with _lock:
            if len(_looks) > 512:
                _looks.clear(), _looking.clear()
            _looks[what] = (began, text)
        return text


def configure(watch=True) -> None:
    """The server setting ``watch_names``: off, no mark is given and none is asked for (when the server starts)."""
    global _enabled
    _enabled = bool(watch)


def enabled() -> bool:
    return _enabled


def names(dataset_path, since: Optional[float] = None) -> Optional[str]:
    """The mark of the files the names of cells and genes lie in."""
    return None if not _enabled else _look(dataset_path, None, since)


def opened(dataset_path) -> Optional[str]:
    """The same for an opening: looked at anew; on the network a look not older than ``KEEP_REMOTE_S`` will do, for its end looks once more."""
    kept = _looks.get((str(dataset_path), None)) if _enabled and is_remote_path(dataset_path) else None
    return kept[1] if kept and kept[0] >= time.monotonic() - KEEP_REMOTE_S else names(dataset_path, float("inf"))


def columns(dataset_path, wanted, since: Optional[float] = None) -> Optional[str]:
    """The same of the files of some columns of the cells; None when one of them is not a column with files of its own."""
    return _look(dataset_path, tuple(wanted), since)


def rows(subset) -> str:
    """The mark of the rows of a part (core/subset.py), made once and kept with it."""
    if subset is None:
        return ALL
    if subset.mark is None:
        subset.mark = hashlib.blake2b(memoryview(subset.indices), digest_size=9).hexdigest()
    return subset.mark


# --- the names themselves ----------------------------------------------------

def _digests(dataset_path) -> Path:
    from annzarro.utils.paths import user_state_dir
    real = os.path.realpath(str(dataset_path))
    return user_state_dir() / "fingerprints" / "names" / hashlib.sha1(real.encode("utf-8", "surrogateescape")).hexdigest()


def digest(dataset_path, mark: str) -> Optional[str]:
    """The digest of the names that lay in the files of ``mark``, if it was reckoned while they were there."""
    if not mark.isalnum():
        return None
    kept = _digest_kept.get((str(dataset_path), mark))
    if kept is not None:
        return kept
    try:
        return (_digests(dataset_path) / mark).read_text(encoding="utf-8") or None
    except OSError:
        return None


def _reckon(dataset_path, mark: str) -> Optional[str]:
    """The digest of the names, read by one process of the server while the others' reckoners wait for what it keeps."""
    from annzarro.server import atomic_store
    from annzarro.utils import private_files
    folder = _digests(dataset_path)
    try:
        for one in (folder.parent.parent, folder.parent, folder):
            private_files.private_dir(one)
    except OSError as exc:
        logger.warning("The digest of the names of %s is kept in memory alone: %s", dataset_path, exc)
        return _reckon_alone(dataset_path, mark, None)
    with atomic_store.locked(str(folder), timeout=LOCK_S):
        return _reckon_alone(dataset_path, mark, folder)


def _reckon_alone(dataset_path, mark: str, folder: Optional[Path]) -> Optional[str]:
    """Read the names and keep their digest under ``mark``, if their files were those of ``mark`` before and after."""
    from annzarro.utils import private_files
    from . import fingerprint, get_reader
    known = digest(dataset_path, mark)
    if known is not None or names(dataset_path, time.monotonic()) != mark:
        return known
    found = fingerprint.data_part(get_reader(dataset_path), dataset_path)["data"]
    if names(dataset_path, time.monotonic()) != mark:
        return None
    with _lock:
        if len(_digest_kept) > 512:
            _digest_kept.clear()
        _digest_kept[(str(dataset_path), mark)] = found
    if folder is None:
        return found
    try:
        tmp = folder / f".{mark}.{os.getpid()}.{threading.get_ident()}"
        with private_files.open_private(tmp, "w", encoding="utf-8") as fh:
            fh.write(found)
        os.replace(tmp, folder / mark)
        old = sorted((p for p in folder.iterdir() if not p.name.startswith(".")), key=lambda p: p.stat().st_mtime_ns)
        for path in old[:-KEPT]:
            path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("The digest of the names of %s is not kept: %s", dataset_path, exc)
    return found


def reckon(dataset_path, mark: str, first: bool = False) -> Future:
    """Reckon the digest of ``mark`` behind the requests, one at a time in each process; what a request waits for goes
    ``first``. The Future."""
    global _reckoner
    key = (str(dataset_path), mark)
    with _lock:
        future = _reckoning.setdefault(key, Future())
        if key not in _queue and not future.running():
            _queue.append(key)
        if first and key in _queue:
            _queue.remove(key)
            _queue.appendleft(key)
        if _reckoner is None:
            _reckoner = threading.Thread(target=_reckon_all, name="names", daemon=True)
            _reckoner.start()
    return future


def _reckon_all() -> None:
    """The reckoner: until nothing is left to reckon."""
    global _reckoner
    while True:
        with _lock:
            if not _queue:
                _reckoner = None
                return
            key = _queue.popleft()
            future = _reckoning[key]
            future.set_running_or_notify_cancel()
        try:
            found, failed = _reckon(*key), None
        except Exception as exc:
            found, failed = None, exc
        with _lock:
            _reckoning.pop(key, None)
        future.set_result(found) if failed is None else future.set_exception(failed)


def reckon_soon(dataset_path, mark: str) -> None:
    """After an opening: the digest is there before the file is written anew, for afterwards nobody can reckon it."""
    if not is_remote_path(dataset_path) and digest(dataset_path, mark) is None:
        timer = threading.Timer(RECKON_AFTER_S, reckon, (dataset_path, mark))
        timer.daemon = True
        timer.start()


class Comparing(Exception):
    """The file was written anew and its names are not compared yet: the request is to be asked again."""

    def __init__(self):
        super().__init__("The dataset was written anew and its cells are being compared. Try again in a moment.")


def _awaited(dataset_path, now: str, ending: bool) -> Optional[str]:
    """The digest of ``now``: waited for by one request of a dataset, for the page asks many at once and each would hold a
    thread of the server, and by an answer that is ``ending``. Comparing for the others."""
    future, path = reckon(dataset_path, now, first=True), str(dataset_path)
    with _lock:
        alone = path not in _waiting
        if alone:
            _waiting.add(path)
    try:
        return future.result(timeout=END_WAIT_S if ending else WAIT_S if alone else 0)
    except NotYet:
        raise Comparing() from None
    except Exception as exc:
        logger.warning("The names of %s cannot be compared: %s", dataset_path, exc)
        return None
    finally:
        if alone:
            _waiting.discard(path)


def _numbered(dataset_path) -> bool:
    """Whether numbers stand for the names of its cells or genes (core/axis_length.py); Comparing where that is not known now."""
    from . import get_reader
    try:
        return bool(get_reader(dataset_path).numbered(dataset_path))
    except Exception as exc:
        logger.info("%s does not say now whether it has names: %s", dataset_path, exc)
        raise Comparing() from exc


def same_names(dataset_path, theirs: str, now: str, ending: bool = False) -> bool:
    """Whether the names in the files of ``theirs`` were those that lie in the files of ``now``. No where nobody knows
    those of ``theirs`` any more; Comparing while those of ``now`` cannot be read: the page asks on, and not for ever."""
    if theirs == now:
        return True
    if is_remote_path(dataset_path):
        return False
    if _numbered(dataset_path):         # numbers are the same in any order of the cells
        return False
    key = (str(dataset_path), theirs, now)
    if key not in _same:
        before = digest(dataset_path, theirs)
        if before is None:
            return False
        current = digest(dataset_path, now) or _awaited(dataset_path, now, ending)
        if current is None:         # written anew once more meanwhile, or not whole yet: nobody knows
            raise Comparing()
        if len(_same) > 512:
            _same.clear()
        _same[key] = before == current
    return _same[key]


# --- one request -------------------------------------------------------------

REASON, MESSAGE = "cells_changed", "The dataset has changed. Refresh it."


class CellsChanged(Exception):
    """The numbers of the request mean other cells or genes than the ones its page shows."""

    def __init__(self):
        super().__init__(MESSAGE)


class Asked:
    """What one request says of its numbers, held against the file before and after the read."""

    def __init__(self, dataset_path, mark: str, now: Optional[str] = None):
        self.dataset_path, self.part = dataset_path, None
        self.names, _, self.rows = mark.partition(".")
        self.now = now or names(dataset_path)
        if self.now is not None and not same_names(dataset_path, self.names, self.now):
            raise CellsChanged()

    def hold(self, subset) -> None:
        """The part the request was resolved to: the page's own, or another it asks about (``rows`` empty)."""
        if self.now is None:
            return
        if self.rows and self.rows != rows(subset):
            raise CellsChanged()
        self.part = subset

    def unmoved(self) -> bool:
        """After the read: whether the files are the ones they were before it. On the network the last look will do where nothing was read since."""
        kept = _looks.get((str(self.dataset_path), None))
        if is_remote_path(self.dataset_path) and kept and kept[1] == self.now and not read_since(kept[0]):
            return True
        ended, part = time.monotonic(), self.part
        return names(self.dataset_path, ended) == self.now and (
            part is None or part.files is None or columns(self.dataset_path, part.spec.columns(), ended) == part.files)

    def still(self, ending: bool = False) -> bool:
        """After the read: whether the places still mean the same cells and genes. Where the files are others the names
        and the rows decide, as before the read: a root may be exchanged for one with the same cells at any moment.
        Comparing where the names could not be looked at though the page has their mark: the file is being written. A store on
        the network that does not say what its files are is read as it is."""
        remote = is_remote_path(self.dataset_path)
        if self.now is None:
            if self.names and _enabled and not remote:
                raise Comparing()
            return True
        if self.unmoved():
            return True
        now = names(self.dataset_path, time.monotonic())
        if now is None and not remote:
            raise Comparing()
        return now is None or same_names(self.dataset_path, self.now, now, ending) and self._same_rows()

    def _same_rows(self) -> bool:
        if self.part is None:
            return True
        from . import get_reader, subset as cell_subset
        try:
            return rows(cell_subset.get_subset(get_reader(self.dataset_path), self.dataset_path, self.part.spec)) == rows(self.part)
        except (cell_subset.SubsetError, KeyError, OSError, ValueError) as exc:
            logger.info("The part of %s cannot be compared: %s", self.dataset_path, exc)
            return False


#: The ``Asked`` of the request being answered, for the place that resolves its part (core/subset.py resolve)
asked = contextvars.ContextVar("axis_marks_asked", default=None)


def hold(subset):
    """``subset``, held against the mark of the request; raises CellsChanged."""
    one = asked.get()
    if one is not None:
        one.hold(subset)
    return subset


def _ends_the_same(one) -> bool:
    try:
        return one.still(ending=True)
    except Comparing:           # in doubt it is not given
        return False


def held_frames(pieces, frame):
    """The pieces of a computed answer (JSON lines, then the values): its result goes out only while the file is the one
    it was computed from, else an error frame does. Progress goes out as it comes."""
    one = asked.get()

    def body():
        try:
            for piece in pieces:
                if one is not None and piece.startswith(b'{"type":"result"') and not _ends_the_same(one):
                    yield frame({"type": "error", "reason": REASON, "message": MESSAGE})
                    return
                yield piece
        finally:
            pieces.close()              # a reader who goes ends the computation, as without this
    return body()
