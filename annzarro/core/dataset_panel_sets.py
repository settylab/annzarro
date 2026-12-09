"""Panel sets stored in a dataset: ``uns["annzarro"]["panel_sets"]`` (design 0.9.1, "panel sets stored in the dataset").

Layout, in AnnData's own ``uns`` (zarr format 2 and 3, and h5ad)::

    uns/annzarro/panel_sets/
        version   "1.0"          version of this sub-tree alone
        default   "<key>"        optional: the set offered when the dataset opens
        sets/
            <key>  "<JSON text>"  one string per set: the document of a ``.panelset.json`` file

Only strings and nested groups (dicts) are used, so anndata reads and writes every member unchanged. A set is a
JSON string because a panel set holds lists of objects, mixed-type lists and ``null``, which anndata cannot store.

This module has two sides. The read side (this part) lists and reads the sets of a local zarr store, a remote zarr
store or an h5ad file. A set from a dataset is untrusted input, handled like a pasted link: its size is checked
before it is read, it must parse as a JSON object, and only a whitelist of its keys survives (``clean_set``); the
dataset and store paths it names are dropped, so a set can never point the server anywhere else. The read side
never writes, and a local zarr store is read from its files, never from its consolidated listing.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional, Tuple

from . import dataset_info, dataset_schema

__all__ = ["GROUP", "SUBTREE", "SETS", "DEFAULT", "VERSION", "CURRENT_VERSION", "SUPPORTED_VIEW_VERSION",
           "MAX_SET_BYTES", "MAX_SETS", "MAX_TOTAL_BYTES", "MAX_KEY_READ", "MAX_KEY_WRITE", "MAX_NAME_CHARS",
           "MAX_DEPTH", "SET_KEYS", "LIMITS", "PanelSetError", "clean_set", "read_listing", "read_set"]

#: Members of ``uns`` on the way to the sets, in order.
GROUP = "annzarro"
SUBTREE = "panel_sets"
SETS = "sets"
DEFAULT = "default"
VERSION = "version"
#: The version of the ``panel_sets`` sub-tree this build reads and writes.
CURRENT_VERSION: Tuple[int, int] = (1, 0)
#: The newest ``view.v`` this build opens (``VIEW_SCHEMA_VERSION`` of ``static/js/utils/deeplink.js``; a test holds them equal).
SUPPORTED_VIEW_VERSION = 2

#: One set at most (UTF-8 bytes of its JSON text), sets per dataset, bytes of all sets together.
MAX_SET_BYTES = 1024 * 1024
MAX_SETS = 50
MAX_TOTAL_BYTES = dataset_info.MAX_STORED_TEXT
#: Longest key a reader accepts (another tool may have written it) and the writer produces.
MAX_KEY_READ = 200
MAX_KEY_WRITE = 80
#: Longest display name kept, and deepest nesting of a set's JSON.
MAX_NAME_CHARS = 100
MAX_DEPTH = 64
LIMITS = {"set_bytes": MAX_SET_BYTES, "sets": MAX_SETS, "total_bytes": MAX_TOTAL_BYTES,
          "key_chars": MAX_KEY_WRITE, "name_chars": MAX_NAME_CHARS}

#: The top-level keys of a set that mean something inside a dataset; everything else is dropped.
SET_KEYS = ("name", "timestamp", "constants", "panelConfigs", "view", "styleOnly")
#: Of ``view.store.fp`` only the data tier is kept: it tells a set that travelled to other cells or genes.
FP_KEEP = ("v", "n_obs", "n_var", "cells", "genes", "data")
#: Of ``view.store`` everything that names a place is dropped.
STORE_DROP = ("path", "abs", "name")

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

_PROBLEMS = {
    "too_large": "Too large to read ({size}).",
    "not_a_set": "Not a panel set.",
    "newer": "Needs a newer AnnZarro.",
    "unreadable": "Cannot be read.",
    "total_limit": "Not read: the panel sets of this dataset together are too large.",
}


class PanelSetError(RuntimeError):
    """A panel set cannot be read or written. ``reason`` is a short code, the message says why in words."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason
        self.message = message


# ---- the sanitiser ---------------------------------------------------------------------------

def _depth(value) -> int:
    """Nesting depth of a parsed JSON value, counted without recursion."""
    deepest = 0
    stack = [(value, 1)]
    while stack:
        node, depth = stack.pop()
        if isinstance(node, dict):
            children = node.values()
        elif isinstance(node, list):
            children = node
        else:
            continue
        deepest = max(deepest, depth)
        if deepest > MAX_DEPTH:
            return deepest
        stack.extend((child, depth + 1) for child in children)
    return deepest


def _plain(text: str, limit: int) -> str:
    return _CONTROL.sub("", text).strip()[:limit]


def _view_of(view: Dict[str, Any]) -> Dict[str, Any]:
    """``view`` without the places it names (``store.path``, ``.abs``, ``.name``) and without the fingerprint's
    metadata tier."""
    out = dict(view)
    store = out.get("store")
    if isinstance(store, dict):
        kept = {k: v for k, v in store.items() if k not in STORE_DROP}
        fp = kept.get("fp")
        if isinstance(fp, dict):
            kept["fp"] = {k: v for k, v in fp.items() if k in FP_KEEP}
        out["store"] = kept
    elif "store" in out:
        del out["store"]
    return out


def clean_set(document: Any, key: Optional[str] = None) -> Dict[str, Any]:
    """The part of a panel set document that belongs inside a dataset, or a PanelSetError (``not_a_set``).

    Used on what is written and on what is read, so a set another tool put in a dataset is cleaned the same way:
    a whitelist of the top-level keys (``SET_KEYS``), no ``dataset``, ``datasetAbs``, owner or time stamps, no
    ``view.store.path/abs/name``, only the data tier of ``view.store.fp``. The name is cleaned of control
    characters and cut; with no usable name it is ``key``. A set needs a ``view`` or ``panelConfigs`` object.
    """
    if not isinstance(document, dict):
        raise PanelSetError("not_a_set", _PROBLEMS["not_a_set"])
    out: Dict[str, Any] = {}
    for name in ("constants", "panelConfigs"):
        if isinstance(document.get(name), dict):
            out[name] = document[name]
    if isinstance(document.get("view"), dict):
        out["view"] = _view_of(document["view"])
    if "view" not in out and "panelConfigs" not in out:
        raise PanelSetError("not_a_set", _PROBLEMS["not_a_set"])
    label = _plain(document["name"], MAX_NAME_CHARS) if isinstance(document.get("name"), str) else ""
    out["name"] = label or (key if key is not None else "")
    if isinstance(document.get("timestamp"), str):
        out["timestamp"] = _plain(document["timestamp"], 40)
    if document.get("styleOnly") is True:
        out["styleOnly"] = True
    return {k: out[k] for k in SET_KEYS if k in out}


def _counts(doc: Dict[str, Any]) -> Tuple[int, int]:
    """``(open, total)`` panels of a cleaned set: tiles of the saved layout and panels the set holds."""
    view = doc.get("view")
    layout = view.get("layout") if isinstance(view, dict) else None
    if isinstance(layout, dict):
        configs = layout.get("panelConfigs")
        total = len(configs) if isinstance(configs, dict) else 0
        opened, stack = 0, list(layout.get("hierarchy") or [])
        while stack:
            node = stack.pop()
            if not isinstance(node, dict):
                continue
            if node.get("type") == "tile" and node.get("id"):
                opened += 1
            elif node.get("type") == "split" and isinstance(node.get("children"), list):
                stack.extend(node["children"])
        return opened, max(total, opened)
    entries = [p for p in (doc.get("panelConfigs") or {}).values() if isinstance(p, dict) and p.get("type")
               and not p.get("isSelectionTile")]
    opened = sum(1 for p in entries if (p.get("config") or {}).get("active") is not False)
    return opened, len(entries)


def _newer(doc: Dict[str, Any]) -> bool:
    view = doc.get("view")
    version = view.get("v") if isinstance(view, dict) else None
    return isinstance(version, (int, float)) and not isinstance(version, bool) and version > SUPPORTED_VIEW_VERSION


def _size_text(size: int) -> str:
    return f"{size / 2 ** 20:.1f} MB" if size >= 2 ** 20 else f"{max(1, size // 1024)} KB"


def _refuse_constant(name):
    raise ValueError(f"{name} is not JSON")


def _parse(text: str, key: str) -> Dict[str, Any]:
    """The cleaned set in ``text`` (UTF-8 JSON), or a PanelSetError: ``too_large``, ``not_a_set`` or ``newer``."""
    size = len(text.encode("utf-8", errors="replace"))
    if size > MAX_SET_BYTES:
        raise PanelSetError("too_large", _PROBLEMS["too_large"].format(size=_size_text(size)))
    try:
        document = json.loads(text, parse_constant=_refuse_constant)
    except (ValueError, RecursionError):
        raise PanelSetError("not_a_set", _PROBLEMS["not_a_set"]) from None
    if _depth(document) > MAX_DEPTH:
        raise PanelSetError("not_a_set", _PROBLEMS["not_a_set"])
    doc = clean_set(document, key)
    if _newer(doc):
        raise PanelSetError("newer", _PROBLEMS["newer"])
    return doc


# ---- opening and walking ---------------------------------------------------------------------

def _open_root(path: str):
    """``(root, closer)`` of a local zarr store (read from its files), an h5ad file or a remote zarr store."""
    from .remote import is_remote_path, open_remote_group
    if is_remote_path(path):
        return open_remote_group(path), (lambda: None)
    return dataset_info._open_group(path, False, on_disk=True)


def _child(group, name: str):
    return group[name] if group is not None and dataset_info._has(group, name) else None


def _sets_group(root) -> Tuple[Optional[Any], Optional[Any]]:
    """``(panel_sets group, its sets group)``; each None when it is not there or not a group."""
    uns = _child(root, "uns")
    annzarro = _child(uns, GROUP) if uns is not None and dataset_info._is_group(uns) else None
    if annzarro is None or not dataset_info._is_group(annzarro):
        return None, None
    panel_sets = _child(annzarro, SUBTREE)
    if panel_sets is None or not dataset_info._is_group(panel_sets):
        return None, None
    sets = _child(panel_sets, SETS)
    return panel_sets, (sets if sets is not None and dataset_info._is_group(sets) else None)


def _text_of(node, limit: int) -> Tuple[str, Optional[str], int]:
    """``(status, text, size in bytes)`` of one stored string; status ``ok``, ``too_large`` or ``unreadable``.

    zarr says how big a node is stored, so an oversized string is refused before it is read. HDF5 does not: a
    variable-length string's storage size is the size of its pointer, so an h5ad string is read, and refused by its
    length straight after (it is never parsed). Nothing else about a set is read before this check.
    """
    stored = dataset_info._stored_bytes(node) or 0
    if stored > limit:
        return "too_large", None, stored
    status, values = dataset_info._read_strings(node)
    if status == "too_large":
        return "too_large", None, stored
    if status != "ok" or not values:
        return "unreadable", None, stored
    size = max(stored, len(values[0].encode("utf-8", errors="replace")))
    if size > limit:
        return "too_large", None, size
    return "ok", values[0], size


def _stored_version(panel_sets) -> Optional[Tuple[int, int]]:
    node = _child(panel_sets, VERSION)
    if node is None:
        return None
    status, text, _stored = _text_of(node, 1024)
    return dataset_schema.parse_version(text.strip()) if status == "ok" and text else None


def _key_names(sets) -> List[str]:
    """The keys of ``sets`` a reader lists: sorted, no staging names (``.``), none past ``MAX_KEY_READ``."""
    return sorted(n for n in dataset_info._names(sets) if n and not n.startswith(".") and len(n) <= MAX_KEY_READ)


def _empty(note: Optional[str] = None, **extra) -> Dict[str, Any]:
    return {"present": False, "version": None, "newer": None, "default": None, "sets": [], "note": note,
            "truncated": False, "limits": dict(LIMITS), **extra}


# ---- reading ---------------------------------------------------------------------------------

def read_listing(path: str) -> Dict[str, Any]:
    """The panel sets stored in the dataset at ``path`` (a local zarr store, an .h5ad file or a remote zarr store).

    ``{"present", "version", "newer", "default", "sets", "note", "truncated", "limits"}``. ``sets`` is sorted by
    key, each ``{"key", "name", "timestamp", "annzarro", "open", "total", "styleOnly", "bytes"}`` and, for a set
    that cannot be used, ``"problem"`` (a code) and ``"message"`` (a sentence) instead of the details. ``default`` is
    a key that is listed and usable, else None. A newer major version of the sub-tree lists nothing and says so in
    ``note``. A dataset whose ``uns/annzarro`` cannot be read lists no sets and says so; opening it never fails
    for that. Raises ``dataset_info.InfoError`` for a store that is not AnnData at all.
    """
    path = str(path)
    root, close = _open_root(path)
    try:
        try:
            panel_sets, sets = _sets_group(root)
            if panel_sets is None:
                return _empty()
            version = _stored_version(panel_sets) or CURRENT_VERSION
            if version[0] > CURRENT_VERSION[0]:
                return {**_empty("This dataset's panel sets were written by a newer AnnZarro "
                                 f"(format {dataset_schema.format_version(version)}), so they are not listed."),
                        "present": True, "version": dataset_schema.format_version(version), "newer": "major"}
            out = _empty()
            out.update(present=True, version=dataset_schema.format_version(version),
                       newer="minor" if version > CURRENT_VERSION else None)
            if sets is None:
                return out
            names = _key_names(sets)
            if len(names) > MAX_SETS:
                out["truncated"] = True
                out["note"] = f"Only the first {MAX_SETS} of {len(names)} panel sets are listed."
                names = names[:MAX_SETS]
            spent = 0
            for name in names:
                item, spent = _listed(sets, name, spent)
                out["sets"].append(item)
            pointer = _child(panel_sets, DEFAULT)
            if pointer is not None:
                status, text, _stored = _text_of(pointer, 1024)
                wanted = _plain(text, MAX_KEY_READ) if status == "ok" and text else ""
                if wanted and any(s["key"] == wanted and "problem" not in s for s in out["sets"]):
                    out["default"] = wanted
            return out
        except (dataset_info.InfoError, PanelSetError):
            raise
        except Exception:
            return _empty("This dataset's panel sets cannot be read.", unreadable=True)
    finally:
        close()


def _listed(sets, name: str, spent: int) -> Tuple[Dict[str, Any], int]:
    """The listing entry of one set and the running total of stored bytes."""
    item: Dict[str, Any] = {"key": name}
    if spent >= MAX_TOTAL_BYTES:
        return _problem(item, PanelSetError("total_limit", _PROBLEMS["total_limit"]), 0), spent
    try:
        status, text, stored = _text_of(sets[name], MAX_SET_BYTES)
    except Exception:
        return _problem(item, PanelSetError("unreadable", _PROBLEMS["unreadable"]), 0), spent
    spent += stored
    if status == "too_large":
        error = PanelSetError("too_large", _PROBLEMS["too_large"].format(size=_size_text(stored)))
        return _problem(item, error, stored), spent
    if status != "ok":
        return _problem(item, PanelSetError("not_a_set", _PROBLEMS["not_a_set"]), stored), spent
    try:
        doc = _parse(text, name)
    except PanelSetError as exc:
        return _problem(item, exc, len(text.encode("utf-8", errors="replace"))), spent
    opened, total = _counts(doc)
    view = doc.get("view") if isinstance(doc.get("view"), dict) else {}
    item.update(name=doc["name"], timestamp=doc.get("timestamp", ""),
                annzarro=view.get("annzarro") if isinstance(view.get("annzarro"), str) else None,
                open=opened, total=total, styleOnly=doc.get("styleOnly") is True,
                bytes=len(text.encode("utf-8", errors="replace")))
    return item, spent


def _problem(item: Dict[str, Any], error: PanelSetError, size: int) -> Dict[str, Any]:
    item.update(name=item["key"], bytes=size, problem=error.reason, message=error.message)
    return item


def read_set(path: str, key: str) -> Dict[str, Any]:
    """The cleaned document of the set called ``key``: ``{"key", "name", "set", "bytes"}``.

    ``key`` is matched against the keys the dataset lists, never joined into a path. Raises ``PanelSetError``:
    ``not_found`` (no such key, or the dataset has no sets), ``too_large``, ``not_a_set``, ``newer`` or
    ``unreadable``.
    """
    path = str(path)
    root, close = _open_root(path)
    try:
        try:
            panel_sets, sets = _sets_group(root)
            version = _stored_version(panel_sets) if panel_sets is not None else None
            if version is not None and version[0] > CURRENT_VERSION[0]:
                raise PanelSetError("newer", "This dataset's panel sets were written by a newer AnnZarro.")
            if sets is None or not isinstance(key, str) or key not in _key_names(sets):
                raise PanelSetError("not_found", "This dataset has no panel set with that name.")
            status, text, stored = _text_of(sets[key], MAX_SET_BYTES)
            if status == "too_large":
                raise PanelSetError("too_large", _PROBLEMS["too_large"].format(size=_size_text(stored)))
            if status != "ok":
                raise PanelSetError("unreadable", _PROBLEMS["unreadable"])
            doc = _parse(text, key)
            return {"key": key, "name": doc["name"], "set": doc, "bytes": len(text.encode("utf-8", errors="replace"))}
        except (dataset_info.InfoError, PanelSetError):
            raise
        except Exception as exc:
            raise PanelSetError("unreadable", _PROBLEMS["unreadable"]) from exc
    finally:
        close()
