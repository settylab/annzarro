"""
The text index: what the local stores say about themselves, searchable without opening them.

A crawl walks every local store the server can list (``store_walk.iter_stores``: the data directory,
the admin roots and every restricted user's grants) and reads three things of each: the attribution fields
and the first ``text_index_readme_kb`` KB of the README (``dataset_info.read_info``), and the names of its
fields, which are the obs and var columns, the obsm, varm, obsp and varp keys, the layers and the ``uns``
paths (``store_details.describe_store``, metadata only). Remote stores are not crawled. The result is one gzipped JSON file in the cache directory,
shared by every worker, which loads it again when its stamp moves and answers queries from memory.

* **One crawler at a time**, across workers, by an ``flock`` on ``crawl.lock`` held for the whole run
  (a thread lock where there is no ``fcntl``). ``status.json`` carries the progress; a ``running``
  status whose heartbeat is older than ``HEARTBEAT_STALE_S`` belongs to a dead crawler.
* **Incremental, and light.** A store is read again only when its stat signature moved (or its last read
  timed out an hour ago); an unchanged store costs its signature stats. A zarr store with neither
  ``uns/README`` nor ``uns/annzarro`` has no text to read: the signature already says so, and only its
  field names are read. Entries of vanished stores are dropped.
* **Bounded.** ``text_index_workers`` threads, ``text_index_store_timeout_s`` per store (a late
  read cannot be killed: it keeps its thread, a spare one takes its place, and its answer is kept if it
  comes before the crawl ends; a crawl with as many late stores as workers at once stops as ``partial``),
  ``CRAWL_SECONDS`` and ``text_index_max_stores`` per crawl, ``text_index_max_mb`` for
  the whole index (READMEs are dropped from the largest down past it, and only then field names).
* **Kept by the keeper.** Each server process runs one thread (``start_keeper``) that starts a crawl a
  little after the server is up, continues a partial one and refreshes the index once it is older than
  ``text_index_ttl_s``. A search never starts a crawl; an administrator can ask for one (``rebuild``).

Nothing here knows who is asking. The index holds every store the crawl could list, so a reader
filters per requester after the lookup (routes/text_search.py, access.py).
"""
import gzip
import hashlib
import json
import logging
import os
import re
import threading
import time
import unicodedata
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import atomic_store, confinement, disk_looks
from .limits import LIMITS
from annzarro.utils import private_files

try:
    import fcntl
except ImportError:  # Windows: the desktop app is a single process
    fcntl = None

logger = logging.getLogger(__name__)

INDEX_VERSION = 4
HEARTBEAT_STALE_S = 30
#: one crawl stops (partial) after this long; the keeper goes on with the rest
CRAWL_SECONDS = 300
HEARTBEAT_EVERY_S = 0.5
CHECKPOINT_EVERY = 500
#: a store that could not be read, or not in time, is read again once its entry is this old, even if it did not change
RETRY_TIMEOUT_AFTER_S = 3600
#: reads of this process that passed their timeout and have not answered yet, across crawls: each holds a
#: thread that cannot be stopped, so a crawl reads only with what is left of ``text_index_workers`` for them
_late_reads = set()
_late_reads_guard = threading.Lock()
#: ``(field, weight)``: the order matters, it is the order ``matched`` lists them in
FIELDS = (("title", 8), ("name", 6), ("authors", 5), ("contacts", 5), ("description", 4), ("doi", 4),
          ("citation", 4), ("obs", 3), ("obsm", 3), ("layers", 3), ("attribution", 3), ("license", 3), ("funding", 3),
          ("provenance", 3), ("source_url", 3), ("var", 2), ("varm", 2), ("obsp", 2), ("varp", 2), ("uns", 2),
          ("readme", 1))
WEIGHTS = dict(FIELDS)
#: the kinds of field name an entry holds in ``names``, heaviest first (the order of ``fields`` in a hit)
NAME_KINDS = ("obs", "obsm", "layers", "var", "varm", "obsp", "varp", "uns")
#: all the names of one store, in bytes (a name and its separator): the lightest kinds are the ones cut
MAX_NAME_BYTES = 16 * 1024
#: names listed per kind in a hit
HIT_NAMES = 5
ABOUT_FIELDS = tuple(name for name, _ in FIELDS if name not in ("name", "readme") + NAME_KINDS)

_now = time.time          # tests move the clock here


def setting(config, key):
    """``server.<key>`` of a text-index limit, or its default."""
    value = config.get(key)
    return LIMITS[key].default if value is None else value


# -- where the index lives ---------------------------------------------------------------------------

def _data_dir(config):
    return os.path.expanduser(config.get("data_dir") or ".")


def crawl_roots(config):
    """The real roots a crawl starts from: the data directory and the active admin roots, sorted. ``Silent`` where the disk of the first does not
    tell its place: a guessed one would name another index."""
    from .admin import overlay
    roots = {confinement.told_or_silent(_data_dir(config))}
    roots.update(overlay.active_data_roots(config))
    return sorted(roots)


def index_dir(config):
    """``<cache>/text-index/<hash of the roots>``: another data directory never meets this one's index."""
    from ..utils import paths
    digest = hashlib.sha1("\0".join(crawl_roots(config)).encode("utf-8", "surrogateescape")).hexdigest()[:16]
    return paths.cache_dir() / "text-index" / digest


def _file(config, name):
    return str(index_dir(config) / name)


# -- the text of a store -----------------------------------------------------------------------------

_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_LINE_MARKUP = re.compile(r"(?m)^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+(?=\S)|\d+[.)]\s+(?=\S))")
_MARKUP = re.compile(r"[*`~|]+|(?<!\w)_+|_+(?!\w)")
_SPACE = re.compile(r"\s+")
_SKIP_KEYS = ("url", "contact_url", "doi_url", "license_url")


def plain_text(markdown):
    """README Markdown as prose: link targets, heading marks and emphasis characters removed."""
    text = _LINK.sub(r"\1", markdown or "")
    text = _LINE_MARKUP.sub("", text)
    return _SPACE.sub(" ", _MARKUP.sub("", text)).strip()


def _flatten(value):
    """The text of an attribution value: a string, or the strings of a list or object, joined."""
    if value is None or isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, list):
        return "; ".join(t for t in (_flatten(v) for v in value) if t)
    if isinstance(value, dict):
        return ", ".join(t for k, v in value.items() if k not in _SKIP_KEYS for t in [_flatten(v)] if t)
    return ""


def read_text(path, readme_bytes):
    """``(about, readme, readme_cut)`` of the store at ``path``: ``about`` maps each attribution field
    that has text to that text. Raises what ``read_info`` raises."""
    from ..core import dataset_info
    # from the files on disk: the whole-store check of the consolidated listing was most of every read
    info = dataset_info.read_info(path, ["about", "readme"], on_disk=True)
    raw = info["about"]
    about = {}
    for name in ABOUT_FIELDS:
        if name == "contacts":
            text = _flatten(raw.get("contacts")) or _flatten(raw.get("contact"))     # ``contact`` is the first of ``contacts``
        else:
            text = _flatten(raw.get(name))
        if text:
            about[name] = text
    readme = info["readme"]
    text = readme.get("text") or ""
    cut = bool(readme.get("truncated"))
    encoded = text.encode("utf-8")
    if len(encoded) > readme_bytes:
        text, cut = encoded[:readme_bytes].decode("utf-8", "ignore"), True
    return about, plain_text(text), cut


def read_names(path, trust_listing=False):
    """``(names, cut)`` of the store at ``path``: ``names`` maps each kind of ``NAME_KINDS`` that has names to
    them, one per line; ``cut`` lists the kinds whose names were capped (``store_details.MAX_NAMES`` per kind,
    ``MAX_NAME_BYTES`` in all, the lightest kinds first to go). A store that cannot be read as AnnData has none.
    ``trust_listing`` reads a consolidated store through its listing without first checking the listing against
    the disk (that check visits every metadata file); the crawl's signature covers what moves."""
    from ..core import store_details
    try:
        info = store_details.describe_store(path, trust_listing=trust_listing)
    except store_details.StoreDetailsError:
        return {}, []
    lists = {"obs": ([c["name"] for c in info["obs_columns"]], info["obs_columns_total"]),
             "var": ([c["name"] for c in info["var_columns"]], info["var_columns_total"]),
             "uns": (info["uns_paths"], info["uns_paths_total"])}
    for kind in ("obsm", "layers", "varm", "obsp", "varp"):
        lists[kind] = (info[f"{kind}_keys"], info[f"{kind}_total"])
    names, cut, room, full = {}, [], MAX_NAME_BYTES, False
    for kind in NAME_KINDS:
        listed, total = lists[kind]
        kept = []
        for name in () if full else listed:
            name = name.replace("\n", " ")
            cost = len(name.encode("utf-8", "replace")) + 1
            if cost > room:
                full = True               # out of room: this kind stops here and the lighter ones are left out
                break
            room -= cost
            kept.append(name)
        if kept:
            names[kind] = "\n".join(kept)
        if len(kept) < total:
            cut.append(kind)
    return names, cut


# -- the index file ----------------------------------------------------------------------------------
#
# In memory an entry keeps its README once, as it is. The matcher folds a field when it looks at it
# (``str.lower`` for ASCII, which is what almost all text is); only a field with other characters is
# folded once at load and kept beside the original. On disk the file is gzipped JSON lines (a header, then
# one entry per line), so it is written and read one entry at a time and the whole text is never held twice,
# not even while loading.

def readme_of(entry):
    """The README text of an entry."""
    return entry.get("readme") or ""


def _entry_chars(entry):
    return (len(entry.get("readme") or "") + sum(len(v) for v in (entry.get("about") or {}).values())
            + sum(len(v) for v in (entry.get("names") or {}).values()))


def _cap_size(entries, max_mb):
    """Drop READMEs, largest first, until the text fits ``max_mb``, and only when every README is gone, field
    names, largest first, marked cut; whether anything was dropped."""
    limit = int(max_mb * 1024 * 1024)
    total = sum(_entry_chars(e) for e in entries)
    if total <= limit:
        return False
    for entry in sorted(entries, key=lambda e: -len(e.get("readme") or "")):
        if total <= limit or not entry.get("readme"):
            break
        total -= len(entry["readme"])
        entry["readme"], entry["readme_cut"] = "", True
    if total > limit:
        def size(e):
            return sum(len(v) for v in (e.get("names") or {}).values())
        for entry in sorted(entries, key=lambda e: -size(e)):
            if total <= limit or not size(entry):
                break
            total -= size(entry)
            entry["names_cut"] = sorted({*(entry.get("names_cut") or ()), *entry["names"]}, key=NAME_KINDS.index)
            entry["names"] = {}
    return True


def _record(entry):
    """An entry as a line of the file: ``real`` is left out when it is the path."""
    if entry.get("real") == entry.get("path"):
        return {k: v for k, v in entry.items() if k != "real"}
    return entry


def write_index(config, entries, built_at, complete, capped=False, partial=False, stores_capped=False):
    """Write ``index.json.gz`` atomically, entry by entry: a reader sees the old file or the new one, never half."""
    directory = index_dir(config)
    private_files.private_dir(directory)
    target = str(directory / "index.json.gz")
    header = {"version": INDEX_VERSION, "built_at": built_at, "written_at": _now(), "complete": complete,
              "partial": partial, "capped": capped, "stores_capped": stores_capped, "count": len(entries)}
    tmp = f"{target}.{os.getpid()}.{threading.get_ident()}.tmp"
    dump = json.JSONEncoder(ensure_ascii=False, separators=(",", ":")).encode
    try:
        with private_files.open_private(tmp, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6, mtime=0) as gz:
                gz.write((dump(header) + "\n").encode("utf-8"))
                for entry in entries:
                    gz.write((dump(_record(entry)) + "\n").encode("utf-8"))
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp, target)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    atomic_store._fsync_dir(str(directory))


def fold(text):
    """``text`` as a search compares it: Unicode compatibility form, accents dropped, case folded."""
    if text.isascii():
        return text.lower()
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


_NOTHING = {}


class Loaded:
    """The index as a worker holds it: the entries, and for a field with non-ASCII text its folded form."""

    def __init__(self, header):
        self.built_at = header.get("built_at")
        self.complete = bool(header.get("complete"))
        self.capped = bool(header.get("capped"))
        self.partial = bool(header.get("partial"))
        self.stores_capped = bool(header.get("stores_capped"))
        self.entries = []
        self.lowered = []             # per entry: {kind: lower-case names} of the ASCII kinds of field names, else a shared {}
        self.folded = []              # per entry: {field: folded text} for fields that are not ASCII, else a shared {}
        self.errors = 0               # entries whose store could not be read (timeouts included)
        self.timeouts = 0             # of them, stores that did not answer in time: a later crawl reads them again

    def add(self, record):
        """Take one line of the file."""
        record.setdefault("real", record["path"])        # the same string object: no memory
        if record.get("error"):
            self.errors += 1
            self.timeouts += record["error"] == "timeout"
        extra = _NOTHING
        for name, text in fields_of(record).items():
            if text and not text.isascii():
                if extra is _NOTHING:
                    extra = {}
                extra[name] = fold(text)
        self.entries.append(record)
        self.folded.append(extra)
        # field names are searched by every query: their lower case is made once here (ASCII ones; the others are in ``folded``)
        self.lowered.append({k: v.lower() for k, v in (record.get("names") or {}).items() if v.isascii()} or _NOTHING)

    def __len__(self):
        return len(self.entries)


def fields_of(entry):
    """``{field: text}`` of an entry, the fields the matcher reads."""
    fields = {"name": entry.get("name") or "", "rel_path": entry.get("rel_path") or ""}
    fields.update(entry.get("about") or {})
    fields.update(entry.get("names") or {})
    fields["readme"] = entry.get("readme") or ""
    return fields


def folded_field(entry, extra, field):
    """The text of ``field`` as the matcher compares it."""
    text = fields_of(entry).get(field) or ""
    return extra.get(field) or text.lower()


def _read_file(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        header = json.loads(fh.readline())
        if not isinstance(header, dict) or header.get("version") != INDEX_VERSION:
            raise ValueError("not a text index of this version")
        loaded = Loaded(header)
        shared = {}                   # short attribution values repeat across stores (licence, authors, funder): keep one string
        for line in fh:
            record = json.loads(line)
            about = record.get("about")
            if about:
                for key, value in about.items():
                    if len(value) <= 120:
                        about[key] = shared.setdefault(value, value)
            loaded.add(record)
    if len(loaded) != header.get("count"):
        raise ValueError("the index file is cut short")
    return loaded


_loaded = {}                      # index file: (stamp, Loaded)
_load_lock = threading.Lock()


def load(config):
    """The index of this server, or None when there is none (or it cannot be read).

    Read again when the file's stamp moved, so a worker pays one ``stat`` per call.
    """
    path = _file(config, "index.json.gz")
    stamp = atomic_store.stamp(path)
    if stamp is None:
        return None
    hit = _loaded.get(path)
    if hit is not None and hit[0] == stamp:
        return hit[1]
    with _load_lock:
        hit = _loaded.get(path)
        if hit is not None and hit[0] == stamp:
            return hit[1]
        try:
            loaded = _read_file(path)
        except (OSError, ValueError, EOFError) as exc:
            logger.warning(f"Text index {path} cannot be read ({exc}); it is rebuilt by the next crawl")
            _loaded.pop(path, None)
            return None
        if len(_loaded) > 16:     # many short-lived configs (tests): never grow without bound
            _loaded.clear()
        _loaded[path] = (stamp, loaded)
        return loaded


# -- status ------------------------------------------------------------------------------------------

def _write_status(config, status):
    directory = index_dir(config)
    private_files.private_dir(directory)
    atomic_store.write_json(str(directory / "status.json"), status, indent=None, durable=False)


def read_status(config):
    """The crawl's status as stored, with ``state`` ``failed`` for a ``running`` one whose crawler is gone."""
    try:
        status = atomic_store.read_json(_file(config, "status.json"), default=None)
    except ValueError:
        status = None
    if not isinstance(status, dict):
        return {"state": "idle"}
    if status.get("state") == "running" and _now() - float(status.get("heartbeat") or 0) > HEARTBEAT_STALE_S:
        status = {**status, "state": "failed", "reason": "crawler_lost"}
    return status


def _invalidated_at(config):
    try:
        return os.stat(_file(config, "invalidated")).st_mtime
    except OSError:
        return 0.0


_owed = False            # a mark that could not be made: the keeper makes it


def invalidate(config):
    """Mark the index stale (the admin's Clear cache): the next search revalidates it; nothing is deleted."""
    global _owed
    try:
        directory = index_dir(config)
    except disk_looks.Silent:
        _owed = True
        return
    _owed = False
    if directory.is_dir():
        with private_files.open_private(directory / "invalidated", "w"):
            pass
        os.utime(directory / "invalidated", (_now(), _now()))


def describe(config):
    """``{state, stale, built_at, status, index}`` for the replies: what a reader may be told."""
    status = read_status(config)
    index = load(config)
    built_at = index.built_at if index is not None and index.complete else None
    stale = index is not None and (built_at is None or _now() - built_at > setting(config, "text_index_ttl_s")
                                   or built_at < _invalidated_at(config) or index.partial)
    return {"state": status.get("state", "idle"), "stale": stale, "built_at": built_at, "status": status, "index": index}


def counts(view):
    """``{stores, searchable, not_yet, unreadable}`` of the index in ``describe``'s ``view``, for those who may be
    told how many stores the server holds. ``not_yet`` are stores not reached or late (a later crawl reads them),
    ``unreadable`` those that cannot be read at all."""
    index = view["index"]
    if index is None:
        return {"stores": 0, "searchable": 0, "not_yet": 0, "unreadable": 0}
    total = view["status"].get("total") if view["state"] != "running" else None
    not_reached = max(0, int(total) - len(index)) if isinstance(total, int) else 0
    return {"stores": len(index), "searchable": len(index) - index.errors, "unreadable": index.errors - index.timeouts,
            "not_yet": not_reached + index.timeouts}


def complete(view):
    """Whether every store the server could list has its text searched."""
    index = view["index"]
    return index is not None and index.complete and not index.partial and not index.stores_capped and index.timeouts == 0


# -- the crawl ---------------------------------------------------------------------------------------

_thread_locks = {}
_thread_locks_guard = threading.Lock()


def _try_lock(config):
    """Take the crawl lock without waiting: a release callable, or None when a crawl holds it."""
    directory = index_dir(config)
    private_files.private_dir(directory)
    path = str(directory / "crawl.lock")
    if fcntl is None:
        with _thread_locks_guard:
            lock = _thread_locks.setdefault(path, threading.Lock())
        return lock.release if lock.acquire(blocking=False) else None
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return None
    return lambda: os.close(fd)


LOCK_RETRY_S = 2.0               # how long start_crawl waits for a finishing crawl to release the lock
LOCK_RETRY_STEP_S = 0.02


def start_crawl(app, force=False):
    """Start a crawl in a daemon thread unless one runs. Returns whether this call started it.

    Without ``force`` (the keeper) a crawl starts only when the index is missing, partial, or older than
    ``text_index_ttl_s``, or the last one failed; ``force`` (an administrator's rebuild) starts one now.
    The crawl lock keeps it to one crawl across all workers.
    """
    config = app.config
    view = describe(config)
    if view["state"] == "running":
        return False
    if not force and view["index"] is not None and not view["stale"] and view["state"] != "failed":
        return False
    release = _try_lock(config)
    deadline = time.monotonic() + LOCK_RETRY_S
    while release is None:
        # A crawl writes its final status (done/failed) before ``_run`` releases the lock, so for a moment
        # the status says "not running" while the lock is still held: that holder is finishing, not working.
        # Retry briefly instead of dropping the rebuild; a "running" status means a real crawl (a new one).
        if time.monotonic() >= deadline or describe(config)["state"] == "running":
            return False
        time.sleep(LOCK_RETRY_STEP_S)
        release = _try_lock(config)
    try:
        now = _now()
        previous = view["status"]
        _write_status(config, {"state": "running", "started": now, "heartbeat": now, "done": 0, "total": None, "read": 0,
                               "reused": 0, "errors": 0, "built_at": previous.get("built_at")})
        thread = threading.Thread(target=_run, args=(app, release), name="text-index-crawl", daemon=True)
        thread.start()
    except BaseException:
        release()
        raise
    return True


# -- the keeper: the index is built and kept fresh without waiting for anyone ---------------------------
#
# Each server process runs one keeper thread (``start_keeper``, from ``create_app``). It waits
# ``KEEPER_FIRST_S`` so the server is up and listening first, then every ``KEEPER_EVERY_S`` asks
# ``start_crawl`` for a crawl, which starts one only when the index is missing, older than
# ``text_index_ttl_s``, partial, or failed; the crawl lock keeps it to one crawl for all processes.
# A partial crawl is thus continued until it is done, reading only what it has not read. Nothing runs
# while the description search is off for the server (``text_index_enabled`` or the policy key).

KEEPER_FIRST_S = 15.0
KEEPER_EVERY_S = 60.0
_keepers = {}                     # index directory: the keeper thread of this process
_keepers_guard = threading.Lock()


def search_on(app):
    """Whether the description search is on for the server as a whole (config and policy)."""
    if app.config.get("text_index_enabled", True) is False:
        return False
    from .policy.routes import engine
    with app.app_context():
        resolved = engine(app).resolve(KEY, None)
        return resolved.value not in engine(app).registry.keys[KEY].type.off


def keep_once(app):
    """One round of the keeper: start a crawl if one is due. Returns whether it started one."""
    if not search_on(app):
        return False
    try:
        if _owed:
            invalidate(app.config)
        return start_crawl(app)
    except disk_looks.Silent:        # which index is this server's is not known now: it stays as it is, and the next round asks again
        return False


def start_keeper(app, first=None, every=None, force=False):
    """Start this process's keeper thread for ``app`` (once per index); returns it, or None when off.

    Which index it is depends on where the data folders really lie. That is asked beside the start: while a folder does not answer, the return is
    None, and the thread is started once all have answered. A TESTING app starts none unless ``force`` (a test of the keeper itself).
    """
    if app.config.get("text_index_enabled", True) is False or (app.testing and not force):
        return None
    first = KEEPER_FIRST_S if first is None else first
    every = KEEPER_EVERY_S if every is None else every
    started = []

    def begin():
        while True:
            os.path.realpath(_data_dir(app.config))         # waits here for as long as the disk takes
            try:
                return started.append(_keeper_of(app, str(index_dir(app.config)), first, every))
            except disk_looks.Silent:                       # it gives an error, or has just gone silent
                time.sleep(KEEPER_EVERY_S)
    confinement.beside_the_start(begin, "the data folders of the description search")
    return started[0] if started else None


def _keeper_of(app, key, first, every):
    """The keeper thread of the index ``key``, started unless it runs."""
    with _keepers_guard:
        alive = _keepers.get(key)
        if alive is not None and alive.is_alive():
            return alive
        stop = threading.Event()

        def loop():
            if stop.wait(first):
                return
            while True:
                try:
                    keep_once(app)
                except Exception as exc:          # the keeper outlives a bad round: the next one tries again
                    logger.warning(f"Text index keeper: {exc}", exc_info=True)
                if stop.wait(every):
                    return

        thread = threading.Thread(target=loop, name="text-index-keeper", daemon=True)
        thread.stop = stop.set
        _keepers[key] = thread
        thread.start()
        return thread


def _run(app, release):
    config = app.config
    try:
        with app.test_request_context("/"):      # the walk's helpers read the requester; nobody asks here
            crawl(config)
    except Exception as exc:
        logger.error(f"Text index crawl failed: {exc}", exc_info=True)
        try:
            _write_status(config, {**read_status(config), "state": "failed", "reason": "error", "heartbeat": _now()})
        except Exception:
            pass
    finally:
        release()


def _enumerate(config, deadline, max_stores):
    """``(entries, truncated)``: the local stores to index, one per real path, in walk order; ``truncated`` is ``"silent"`` where some storage did
    not answer."""
    from . import access, store_walk
    data_dir = os.path.expanduser(config.get("data_dir") or ".")
    max_depth = int(config.get("dataset_search_max_depth") or LIMITS["dataset_search_max_depth"].default)
    max_visited = max_stores * 10
    seen, found, truncated = set(), [], False

    def take(walk):
        nonlocal truncated
        stats = store_walk.WalkStats()
        for entry in walk(stats):
            if "error" in entry:            # its storage does not answer: the list is not whole
                continue
            real = os.path.realpath(entry["path"])
            if real in seen or entry.get("kind") != "store":
                continue
            if len(found) >= max_stores:
                truncated = True
                stats.truncated = True
                break
            seen.add(real)
            try:
                rel = os.path.relpath(entry["path"], data_dir)
            except ValueError:                  # Windows: another drive than the data directory
                rel = os.path.abspath(entry["path"])
            found.append({"name": entry["name"], "path": entry["path"], "real": real, "h5ad": bool(entry.get("h5ad")),
                          "rel_path": rel})
        truncated = "silent" if stats.silent else truncated or stats.truncated

    take(lambda stats: store_walk.iter_stores(config, None, None, deadline, max_depth, max_visited, stats))
    principals, error = access._read(config)
    for principal in sorted(principals) if not error else ():
        user = principal[len("user:"):] if principal.startswith("user:") else None
        if user and access._flag(principals[principal]):
            take(lambda stats, u=user: store_walk.iter_stores(config, None, u, deadline, max_depth, max_visited, stats))
    return found, truncated


#: the folders whose members are field names and which the store's own signature does not stat
SLOT_DIRS = ("layers", "obsm", "obsp", "varm", "varp")


def _probe(entry):
    """``(signature, has_text)`` of a store from stat calls alone. ``has_text`` is False for a zarr store with
    neither ``uns/README`` nor ``uns/annzarro``: it has nothing to read, and is not opened. A file (.h5ad) cannot
    say, so it is always read."""
    from ..server.routes import dataset_info as info_routes
    try:
        signature = info_routes._signature(entry["real"], False)
    except OSError:
        return None, True
    slots = []
    for slot in SLOT_DIRS + (".zmetadata",):    # a key added to a slot moves the slot's folder, not the store's
        try:
            slots.append(os.stat(os.path.join(entry["real"], slot)).st_mtime_ns)
        except OSError:
            slots.append(None)
    digest = hashlib.blake2b(repr((signature, slots)).encode("utf-8", "surrogateescape"), digest_size=8).hexdigest()
    if not isinstance(signature[0], tuple):          # (mtime, size) of a file
        return digest, True
    _uns, annzarro, readme = signature[1]
    return digest, annzarro[1] is not None or readme[1] is not None


def crawl(config):
    """Build or refresh the index. The caller holds the crawl lock; this writes ``status.json`` and the index."""
    workers = int(setting(config, "text_index_workers"))
    store_timeout = float(setting(config, "text_index_store_timeout_s"))
    max_stores = int(setting(config, "text_index_max_stores"))
    readme_bytes = int(setting(config, "text_index_readme_kb") * 1024)
    clock = time.monotonic
    began_at = clock()
    deadline = began_at + CRAWL_SECONDS
    previous = load(config)
    old = {e["real"]: e for e in previous.entries} if previous is not None else {}
    prior_built = previous.built_at if previous is not None and previous.complete else None

    stores, truncated = _enumerate(config, deadline, max_stores)
    out_of_time = clock() > deadline or truncated == "silent"         # the walk is not whole: more may exist, and the old entries stay
    stores_capped = truncated and not out_of_time
    status = {"state": "running", "started": _now(), "heartbeat": _now(), "done": 0, "total": len(stores), "read": 0,
              "reused": 0, "errors": 0, "built_at": prior_built}
    results = {}                     # real path: entry
    todo = []
    bare = []                        # no text to read: only the names of their fields
    for store in stores:
        sig, has_text = _probe(store)
        before = old.get(store["real"])
        retry = before is not None and before.get("error") and _now() - before.get("read_at", 0) > RETRY_TIMEOUT_AFTER_S
        if before is not None and sig is not None and before.get("sig") == sig and not retry:
            results[store["real"]] = {**before, "name": store["name"], "path": store["path"], "rel_path": store["rel_path"],
                                      "h5ad": store["h5ad"]}
            status["reused"] += 1
        elif not has_text:
            bare.append((store, sig))
            todo.append((store, sig, False))
        else:
            todo.append((store, sig, True))
    status["done"] = status["reused"]
    logger.info(f"Text index crawl started: {len(stores)} datasets found in {clock() - began_at:.1f} s, "
                f"{len(todo) - len(bare)} to read, {status['reused']} unchanged, {len(bare)} without text; {workers} threads, {store_timeout:g} s per dataset")
    # Stores without text have only their field names to read. They go through the pool with the others, so one
    # per-store timeout, the heartbeat and the deadline cover every read of a store's files.

    last_beat = [0.0]

    def beat():
        if clock() - last_beat[0] >= HEARTBEAT_EVERY_S:
            last_beat[0] = clock()
            status["heartbeat"] = _now()
            _write_status(config, status)

    def snapshot():
        """Everything known now: this crawl's results, and the older entries of stores not read yet."""
        kept = {real: e for real, e in old.items() if real not in results and (real in enumerated or out_of_time or partial)}
        return sorted([*results.values(), *kept.values()], key=lambda e: e["path"])

    enumerated = {s["real"] for s in stores}
    began = {}                       # real path: monotonic start of its read (the timeout counts from there, not from the submit)

    texts = {}                       # real path: whether the store has text to read before its names

    def job(store):
        began[store["real"]] = clock()
        about, readme, cut = read_text(store["real"], readme_bytes) if texts[store["real"]] else ({}, "", False)
        names, names_cut = read_names(store["real"], trust_listing=True)
        return about, readme, cut, names, names_cut

    # A read past the timeout cannot be stopped, so it keeps its thread: the pool has spare threads, and a
    # store that is late hands its place to the next one. The spares are ``workers`` per PROCESS, not per
    # crawl: late reads left by earlier crawls that still hold their threads count against them. When none
    # is left, this crawl stops (partial) before it reads, and the next one tries again once they answer.
    with _late_reads_guard:
        _late_reads.difference_update([f for f in _late_reads if f.done()])
        carried = len(_late_reads)
    max_late = max(0, workers - carried)
    todo.sort(key=lambda item: item[2])         # the quick ones first: the stores without text, as before
    for store, _sig, has_text in todo:
        texts[store["real"]] = has_text
    starved = not max_late and bool(todo)
    if starved:
        logger.warning(f"Text index: {carried} reads of earlier crawls have not answered and hold their threads; "
                       f"this crawl reads nothing until they do")
        todo = []
    pool = ThreadPoolExecutor(max_workers=workers + max_late, thread_name_prefix="text-index")
    queue = list(reversed(todo))
    info = {}
    partial = out_of_time or starved
    running, late, since_checkpoint = set(), set(), 0

    def submit():
        while queue and len(running) < workers:
            store, sig, _has_text = queue.pop()
            future = pool.submit(job, store)
            info[future] = (store, sig)
            running.add(future)

    def finish(future, entry):
        nonlocal since_checkpoint
        store = info[future][0]
        results[store["real"]] = entry
        status["read"] += texts[store["real"]]       # a store without text is not counted as read
        status["errors"] += bool(entry["error"])
        status["done"] += 1
        since_checkpoint += 1

    def late_answer(future):
        """A late read that answered after all: its result replaces the timeout entry."""
        store, sig = info[future]
        entry = _result_entry(store, sig, future)
        results[store["real"]] = entry
        status["errors"] -= not entry["error"]

    beat()
    try:
        submit()
        while running:
            if clock() > deadline:
                partial = True
                break
            done, _ = wait(running | late, timeout=HEARTBEAT_EVERY_S, return_when=FIRST_COMPLETED)
            for future in done:
                if future in late:
                    late.discard(future)
                    late_answer(future)
                else:
                    running.discard(future)
                    store, sig = info[future]
                    finish(future, _result_entry(store, sig, future))
            now = clock()
            for future in list(running):
                store, sig = info[future]
                if now - began.get(store["real"], now) > store_timeout:
                    running.discard(future)
                    late.add(future)
                    with _late_reads_guard:
                        _late_reads.add(future)
                    finish(future, _entry(store, sig, error="timeout"))
            if len(late) >= max_late:   # (max_late >= 1 here: a crawl with none left reads nothing)
                partial = True       # as many stores as spare threads never answer: stop, do not pile up
                break
            submit()
            if since_checkpoint >= CHECKPOINT_EVERY:
                since_checkpoint = 0
                write_index(config, snapshot(), prior_built, complete=False)
            beat()
        for future in [f for f in late if f.done()]:
            late_answer(future)
    finally:
        # reads still under way when the crawl ends (its deadline, an error) keep their threads too: count them
        with _late_reads_guard:
            _late_reads.update(f for f in running if f.running())
        pool.shutdown(wait=False, cancel_futures=True)

    entries = snapshot()
    capped = _cap_size(entries, float(setting(config, "text_index_max_mb")))
    finished = _now()
    write_index(config, entries, finished, complete=True, capped=capped, partial=partial, stores_capped=stores_capped)
    status.update(state="partial" if partial else "done", heartbeat=finished, built_at=finished, finished=finished,
                  capped=capped or stores_capped, total=len(stores))
    _write_status(config, status)
    timeouts = sum(1 for e in results.values() if e.get("error") == "timeout")
    why = ""
    if partial:
        why = (" (out of time)" if clock() > deadline else " (late reads of earlier crawls hold every spare thread)"
               if starved else f" ({len(late)} datasets did not answer)")
    searchable = sum(1 for e in entries if not e.get("error"))
    logger.info(f"Text index crawl {status['state']}{why} in {clock() - began_at:.1f} s: {searchable} of {len(entries)} datasets searchable, "
                f"{status['read']} read, {status['reused']} unchanged, {status['errors']} not readable"
                f"{f' ({timeouts} timed out)' if timeouts else ''}{', capped' if status['capped'] else ''}")
    return status


def _entry(store, sig, about=None, readme="", cut=False, error=None, names=None, names_cut=None):
    return {"path": store["path"], "real": store["real"], "name": store["name"], "rel_path": store["rel_path"],
            "h5ad": store["h5ad"], "sig": sig, "read_at": _now(), "about": about or {}, "readme": readme,
            "readme_cut": cut, "names": names or {}, "names_cut": names_cut or [], "error": error}


def _result_entry(store, sig, future):
    try:
        about, readme, cut, names, names_cut = future.result()
    except Exception as exc:
        logger.debug(f"Text index: {store['real']} not read: {exc}")
        return _entry(store, sig, error="unreadable")
    return _entry(store, sig, about, readme, cut, names=names, names_cut=names_cut)


# -- searching ---------------------------------------------------------------------------------------

MAX_QUERY_CHARS = 200
MAX_TERMS = 8
SEARCH_SECONDS = 1.0
SNIPPET_CHARS = 160
SNIPPET_LEAD = 40
WINDOW = 400
_TOKEN = re.compile(r'"([^"]*)"|(\S+)')


class SearchRefused(ValueError):
    """A query the server will not run; ``reason`` goes in the 400."""

    def __init__(self, reason, message):
        super().__init__(message)
        self.reason = reason


def parse_query(query):
    """The folded terms of ``query``: words and ``"quoted phrases"``. Raises SearchRefused."""
    if len(query) > MAX_QUERY_CHARS:
        raise SearchRefused("query_too_long", f"The search has {len(query)} characters; at most {MAX_QUERY_CHARS}.")
    terms = []
    for phrase, word in _TOKEN.findall(query):
        term = _SPACE.sub(" ", fold(phrase or word)).strip()
        if term and term not in terms:
            terms.append(term)
    if len(terms) > MAX_TERMS:
        raise SearchRefused("too_many_terms", f"The search has {len(terms)} terms; at most {MAX_TERMS}.")
    return terms


NAME_WEIGHT_KINDS = frozenset(NAME_KINDS)


def _weight(field):
    return WEIGHTS.get("name" if field == "rel_path" else field, 0)


def _whole_name(low, term):
    """Whether ``term`` is a whole line of ``low`` (the names of one kind, one per line)."""
    at = low.find(term)
    while at >= 0:
        end = at + len(term)
        if (at == 0 or low[at - 1] == "\n") and (end == len(low) or low[end] == "\n"):
            return True
        at = low.find(term, at + 1)
    return False


def _score(entry, extra, terms):
    """``(score, matched fields)`` of one entry, or None when a term is in none of its fields. A term that is
    a whole field name scores double."""
    best = [0.0] * len(terms)
    matched = set()
    for field, text in fields_of(entry).items():
        if not text:
            continue
        low = extra.get(field) or text.lower()
        weight = _weight(field)
        for n, term in enumerate(terms):
            pos = low.find(term)
            if pos < 0:
                continue
            matched.add("name" if field == "rel_path" else field)
            score = weight * (1.5 if pos == 0 or not low[pos - 1].isalnum() else 1.0)
            if field in NAME_WEIGHT_KINDS and _whole_name(low, term):
                score *= 2
            best[n] = max(best[n], score)
    if not all(best):
        return None
    return sum(best), [name for name, _ in FIELDS if name in matched]


def _fold_map(text):
    """``(folded, origin)``: ``text`` folded character by character, ``origin[i]`` the index in ``text`` of folded character i."""
    out, origin = [], []
    for i, char in enumerate(text):
        piece = fold(char)
        out.append(piece)
        origin.extend([i] * len(piece))
    return "".join(out), origin


def _utf16(text, index):
    """``index`` characters into ``text``, counted in UTF-16 code units (the way JavaScript counts)."""
    return index + sum(1 for c in text[:index] if ord(c) > 0xFFFF)


def _spans(text, terms, origin_offset=0):
    """``[(start, end)]`` of every occurrence of a term in ``text`` (indexes of ``text``), merged, in order."""
    folded, origin = _fold_map(text)
    spans = []
    for term in terms:
        at = folded.find(term)
        while at >= 0:
            spans.append((origin[at] + origin_offset, origin[at + len(term) - 1] + 1 + origin_offset))
            at = folded.find(term, at + max(1, len(term)))
    spans.sort()
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _snippet(original, folded, terms, field):
    """``{field, text, highlights}``: about 160 characters of ``original`` around the first hit of a term.

    ``folded`` is the field's folded text, whose hit position is only a guide: the hit is found again
    in a window of ``original`` (character by character, so the offsets are those of the text the
    reader gets), with a scan of the whole field when the guide missed (a field where folding changes lengths).
    """
    guess = min((p for p in (folded.find(t) for t in terms) if p >= 0), default=0)
    spans = []
    for lo, hi in ((max(0, guess - WINDOW), guess + WINDOW), (0, len(original))):
        spans = _spans(original[lo:hi], terms, lo)
        if spans:
            break
    if not spans:
        return {"field": field, "text": original[:SNIPPET_CHARS], "highlights": []}
    first = spans[0][0]
    start = max(0, first - SNIPPET_LEAD)
    if start:
        space = original.rfind(" ", max(0, start - 20), start)
        start = space + 1 if space >= 0 else start
    end = min(len(original), start + SNIPPET_CHARS)
    if end < len(original):
        space = original.rfind(" ", max(first + 1, end - 20), end)
        end = space if space > first else end
    body = original[start:end]
    lead = "…" if start else ""
    text = f"{lead}{body}{chr(0x2026) if end < len(original) else ''}"
    shift = len(lead)
    highlights = []
    for s, e in spans:
        if e <= start or s >= end:
            continue
        s, e = max(s, start) - start, min(e, end) - start
        highlights.append([_utf16(text, s + shift), _utf16(text, e + shift)])
    return {"field": field, "text": text, "highlights": highlights}


def _field_text(entry, field):
    if field in ("name", "rel_path"):
        return entry.get(field) or ""
    if field == "readme":
        return entry.get("readme") or ""
    return (entry.get("about") or {}).get(field, "")


def matching_names(entry, extra, terms, kind):
    """The names of ``kind`` of ``entry`` that hold a term, best first: whole names, then the earliest hit,
    then the shorter name, then the store's own order."""
    text = (entry.get("names") or {}).get(kind) or ""
    if not text:
        return []
    names = text.split("\n")
    lows = (extra.get(kind) or text.lower()).split("\n")
    ranked = []
    for i, (name, low) in enumerate(zip(names, lows)):
        spots = [low.find(t) for t in terms]
        spots = [p for p in spots if p >= 0]
        if spots:
            ranked.append((low not in terms, min(spots), len(name), i, name))
    ranked.sort()
    return [item[-1] for item in ranked]


def hit_fields(entry, extra, terms, matched):
    """``fields`` of a hit: per kind of name that matched, heaviest first, ``{kind, names, more, cut}``."""
    cut = entry.get("names_cut") or ()
    out = []
    for kind in NAME_KINDS:
        if kind in matched:
            found = matching_names(entry, extra, terms, kind)
            out.append({"kind": kind, "names": found[:HIT_NAMES], "more": max(0, len(found) - HIT_NAMES), "cut": kind in cut})
    return out


#: how many entries a search goes through between two looks at the clock. A look costs a system call, and for the process CPU
#: clock one that grows with the number of threads in the process; a few dozen entries take microseconds.
CLOCK_EVERY = 64


def search(loaded, terms, readable, folder=None, limit=50, seconds=SEARCH_SECONDS, offset=0, current=None, answers=None):
    """``(hits, more, partial)``: entries of ``loaded`` that contain every term, best first.

    ``readable(entry)`` is asked of each candidate in order, after the lookup, and a candidate it refuses is
    not returned or counted. Nor is one whose storage does not answer: ``answers(entry)`` is asked first, and what it waits for that is
    not the search's own time. ``folder`` (a real path) keeps the stores below it. ``current`` (a path) puts the
    store the user has open first when it matches. The page is ``limit`` hits from ``offset``; ``more`` counts
    the readable matches after it. A hit is ``{"entry", "score", "matched", "fields", "snippet"}``; ``fields`` is
    ``hit_fields``, the names that matched. ``partial`` says the
    clock ran out (``more`` is then a lower bound).
    """
    from .routes import dataset_folders as df
    deadline = time.monotonic() + seconds
    partial = False
    scored = []
    prefix = folder.rstrip(os.sep) + os.sep if folder else None
    for i, (entry, extra, lows) in enumerate(zip(loaded.entries, loaded.folded, loaded.lowered)):
        if lows:
            extra = {**lows, **extra}
        if i % CLOCK_EVERY == 0 and time.monotonic() > deadline:
            partial = True
            break
        if prefix is not None and not entry["real"].startswith(prefix):
            continue
        result = _score(entry, extra, terms)
        if result is not None:
            scored.append((result[0], entry, extra, result[1]))
    scored.sort(key=lambda item: (current is None or current not in (item[1]["path"], item[1]["real"]), -item[0],
                                  df.name_key(item[1])))
    hits, skipped, more = [], 0, 0
    for i, (score, entry, extra, matched) in enumerate(scored):
        if i % CLOCK_EVERY == 0 and time.monotonic() > deadline:
            partial = True
            break
        if answers is not None:
            asked = time.monotonic()
            if not answers(entry):
                deadline += time.monotonic() - asked
                continue
        if not readable(entry):
            continue
        if skipped < offset:
            skipped += 1
            continue
        if len(hits) >= limit:
            more += 1
            continue
        # the snippet comes from the best matching field that is text about the store, the name only if nothing else matched
        texty = [f for f in matched if f != "name"]
        field = max(texty or matched, key=_weight)
        if field == "name" and not any(t in folded_field(entry, extra, "name") for t in terms):
            field = "rel_path"
        fields = hit_fields(entry, extra, terms, matched)
        if field in NAME_WEIGHT_KINDS:         # only names matched: the snippet is the best of them
            names = ", ".join(next(f["names"] for f in fields if f["kind"] == field))
            snippet = _snippet(names, fold(names), terms, field)
        else:
            snippet = _snippet(_field_text(entry, field), folded_field(entry, extra, field), terms, field)
        hits.append({"entry": entry, "score": score, "matched": matched, "fields": fields, "snippet": snippet})
    return hits, more, partial


# -- the policy key ----------------------------------------------------------------------------------

KEY = "datasets.text-search.enabled"


def _declare_policy_key() -> None:
    from .policy import Bool, Key, declare
    from .policy.registry import policy_guide
    declare(Key(
        name=KEY, type=Bool(), default=True, scope="user", combine="restrict", area="features",
        config_path="server.text_index_enabled", client=True, label="Search descriptions and READMEs",
        routes=("text_search",), guide=policy_guide(KEY),
        description="Whether users may search the attribution and READMEs of the datasets they can open, and whether the server "
                    "builds the index that search reads. On by default. Off for a user hides the search from them; off for "
                    "everyone (also server.text_index_enabled: false in the config file) stops the crawl."))


_declare_policy_key()
