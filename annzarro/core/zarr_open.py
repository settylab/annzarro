"""Open a zarr store, around the consolidated-listing bug of zarr 3.0 to 3.3 (issue #220).

A zarr format 2 store keeps a consolidated listing, ``.zmetadata``. zarr 3.0 to 3.3 turns its flat keys into a tree with
``ConsolidatedMetadata._flat_to_nested``, which sorts the node paths by depth only and then groups them with
``itertools.groupby`` into a dict keyed by parent. A parent whose children are not contiguous after that sort (the
listing names a child of ``a``, then a child of ``b``, then another child of ``a``) lands in two runs, and the later run
replaces the earlier one: the children of the first run are lost. The store is valid and other readers open it, but
``zarr.open_group`` raises ``GroupNotFoundError`` or opens a group that is missing members (``KeyError: 'obs/x' not
found in consolidated metadata``). zarr 3.4 fixes it and needs Python 3.12; zarr 2 does not read the listing this way.

On zarr 3.0 to 3.3 every store this module opens (a local one by ``open_group``, a remote one through ``repairing``) is
read through a store that hands zarr a repaired ``.zmetadata``: the same document with the nodes in an order the zarr
grouping reads right (by depth, then by parent). The listing is still the consolidated one, so nothing is read node by
node and a remote store stays listable. A listing that is already in that order is passed through untouched. The repair is
logged once for each store, and nothing is written to a dataset. Where a local open still fails with ``GroupNotFoundError``
or ``KeyError`` although the store has its ``.zgroup`` and a ``.zmetadata``, it is tried once from the nodes' own metadata
(``unconsolidated.open_group``), and the original error is raised if that fails too: a store that is really broken costs
one more attempt only after it failed that way.
"""
import json
import logging
import os
import threading
from typing import Any, Optional

import zarr

from . import store_confine

logger = logging.getLogger(__name__)

_ZARR_MAJOR_MINOR = tuple(int(p) for p in zarr.__version__.split(".")[:2] if p.isdigit())
_LISTING_FILE = ".zmetadata"

_lock = threading.Lock()
_logged = set()
_classes = {}


def listing_bug_possible() -> bool:
    """Whether the installed zarr is one that mis-reads a consolidated format 2 listing (3.0 to 3.3)."""
    return (3, 0) <= _ZARR_MAJOR_MINOR < (3, 4)


def _nodes(metadata: dict) -> dict:
    """The nodes of a ``.zmetadata`` mapping, in the order they first appear: path -> its keys. The root's own ``.zgroup``
    and ``.zattrs`` (no ``/`` before the dot) are not nodes."""
    nodes = {}
    for key in metadata:
        if "/." in key:
            nodes.setdefault(key.rsplit("/.", 1)[0], []).append(key)
    return nodes


def listing_scrambled(metadata: Any) -> bool:
    """Whether the ``metadata`` of a ``.zmetadata`` document (its flat ``{"<node>/.zgroup": ...}`` mapping) has a parent
    whose children are not contiguous once the nodes are sorted by depth, as zarr 3.0 to 3.3 sorts them."""
    if not isinstance(metadata, dict):
        return False
    previous = None
    seen = set()
    # a top-level node is its own "parent" key in zarr's grouping and loses nothing when a later run replaces it: left out
    for node in sorted((n for n in _nodes(metadata) if "/" in n), key=lambda n: n.count("/")):      # stable, as zarr's sort
        parent = node.rsplit("/", 1)[0]
        if parent != previous:
            if parent in seen:
                return True
            seen.add(parent)
            previous = parent
    return False


def repair_listing(raw: bytes) -> Optional[bytes]:
    """The ``.zmetadata`` document ``raw`` with its nodes ordered so that zarr 3.0 to 3.3 reads every parent's children,
    or None when it needs no repair (or is not a listing this module understands)."""
    try:
        doc = json.loads(raw)
        metadata = doc["metadata"]
    except (ValueError, KeyError, TypeError):
        return None
    if not listing_scrambled(metadata):
        return None
    nodes = _nodes(metadata)
    first = {node: i for i, node in enumerate(nodes)}
    order = sorted(nodes, key=lambda n: (n.count("/"), n.rsplit("/", 1)[0] if "/" in n else "", first[n]))
    ordered = {k: metadata[k] for k in metadata if "/." not in k}
    for node in order:
        for key in nodes[node]:
            ordered[key] = metadata[key]
    doc["metadata"] = ordered
    return json.dumps(doc, allow_nan=True).encode("utf-8")


def _say_once(where: str, why: str) -> None:
    with _lock:
        if where in _logged:
            return
        _logged.add(where)
    logger.warning("Reading %s with its consolidated listing (.zmetadata) put in order: %s. zarr %s mis-reads a listing "
                   "like this (zarr 3.4 reads it, and needs Python 3.12).", where, why, zarr.__version__)


def repairing(base: type) -> type:
    """A subclass of the zarr 3 store class `base` whose reads of ``.zmetadata`` are repaired (``repair_listing``). Made once
    for each `base`."""
    with _lock:
        made = _classes.get(base)
    if made is not None:
        return made

    class Repairing(base):
        async def get(self, key, prototype, byte_range=None):
            buf = await super().get(key, prototype, byte_range)
            if key != _LISTING_FILE or buf is None or byte_range is not None:
                return buf
            fixed = repair_listing(buf.to_bytes())
            if fixed is None:
                return buf
            _say_once(str(getattr(self, "root", None) or getattr(self, "path", None) or self),
                      "it names the children of one group in separate runs")
            return prototype.buffer.from_bytes(fixed)

    Repairing.__name__ = "Repairing" + base.__name__
    with _lock:
        _classes[base] = Repairing
    return Repairing


def _is_listing_failure(exc: BaseException) -> bool:
    return isinstance(exc, KeyError) or type(exc).__name__ == "GroupNotFoundError"


def open_group(path) -> Any:
    """The root group of the local zarr store at ``path``, read-only. A drop-in for ``zarr.open_group(path, mode="r")``."""
    path = str(path)
    if not listing_bug_possible():
        return zarr.open_group(store_confine.local_store(path), mode="r")
    LocalStore = store_confine.store_class()
    from . import unconsolidated
    try:
        return zarr.open_group(repairing(LocalStore)(path, read_only=True), mode="r")
    except Exception as exc:
        stored = any(os.path.exists(os.path.join(path, name)) for name in (".zgroup", "zarr.json"))
        if not (_is_listing_failure(exc) and stored and os.path.exists(os.path.join(path, _LISTING_FILE))):
            raise
        try:
            root = unconsolidated.open_group(path)
        except Exception:
            raise exc
        _say_once(path, f"opening it with the listing failed ({type(exc).__name__}); read from the nodes' own metadata")
        return root


def _reset_for_tests() -> None:
    with _lock:
        _logged.clear()
