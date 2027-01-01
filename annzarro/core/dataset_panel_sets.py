"""Panel sets stored in a dataset: ``uns["annzarro"]["panel_sets"]`` (design 0.9.1, "panel sets stored in the dataset").

Layout, in AnnData's own ``uns`` (zarr format 2 and 3, and h5ad)::

    uns/annzarro/panel_sets/
        version   "1.0"          version of this sub-tree alone
        default   "<key>"        optional: the set offered when the dataset opens
        sets/
            <key>  "<JSON text>"  one string per set: the document of a ``.panelset.json`` file

Only strings and nested groups (dicts) are used, so anndata reads and writes every member unchanged. A set is a
JSON string because a panel set holds lists of objects, mixed-type lists and ``null``, which anndata cannot store.

This module has two sides. The read side lists and reads the sets of a local zarr store, a remote zarr store or an
h5ad file. A set from a dataset is untrusted input, handled like a pasted link: its size is checked before it is
read, it must parse as a JSON object, and only a whitelist of its keys survives (``clean_set``); the dataset and
store paths it names are dropped, so a set can never point the server anywhere else. The read side never writes,
and a local zarr store is read from its files, never from its consolidated listing.

The write side (zarr directories here, .h5ad files in ``h5ad_panel_sets.py``) never opens the real store in a writing mode and
never rewrites a file in place. ``replace_member`` builds the new node, with whatever ancestors are missing, inside a
small zarr group of its own beside the target (``.az-new-<id>``) and moves it into place by directory rename;
replacing an existing member is two renames, with the old node parked as ``.az-old-<id>`` in between. A reader sees
the old node, no node, or the new node, never a partial one. ``sweep`` (run first under the dataset lock) finishes or
undoes whatever a crash left. A consolidated store has its listing patched, only the ``uns/annzarro`` entries, by a
temporary file and an atomic rename; ``zarr.consolidate_metadata`` is never used.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import threading
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import dataset_info, dataset_schema, store_confine
from .user_error import UserFacingError
from ..utils import json_bounds
from ..utils.host_words import hw
from annzarro.utils import private_files

__all__ = ["GROUP", "SUBTREE", "SETS", "DEFAULT", "VERSION", "CURRENT_VERSION", "SUPPORTED_VIEW_VERSION",
           "MAX_SET_BYTES", "MAX_SETS", "MAX_TOTAL_BYTES", "MAX_KEY_READ", "MAX_KEY_WRITE", "MAX_NAME_CHARS",
           "MAX_DEPTH", "SET_KEYS", "LIMITS", "REFUSALS", "MIN_FREE_BYTES", "PanelSetError", "clean_set", "read_listing",
           "read_set", "key_for", "can_write", "lock_state", "dataset_lock", "read_lock", "replace_member", "remove_member", "sweep", "save_set", "delete_set",
           "set_default"]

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


_ABSOLUTE = re.compile(r"^(?:/|~|[A-Za-z]:[\\/]|\\\\)")
_SHARED_STORE = ("path", "name", "outside", "fp")
_SHARED_FP = ("v", "n_obs", "n_var", "cells", "genes", "data", "meta", "groups")


def shared_set(document: Any) -> Any:
    """A copy of a panel set as a file to hand on: no absolute path, no field names; a dataset outside the data directory
    by its file name. The same lists as static/js/utils/shared-store.js, which the page's own downloads use."""
    if not isinstance(document, dict):
        return document
    name = lambda path: re.split(r"[\\/]", path.rstrip("\\/"))[-1]
    absolute = lambda path: isinstance(path, str) and bool(_ABSOLUTE.match(path))
    out = {k: v for k, v in document.items() if k != "datasetAbs"}
    if absolute(out.get("dataset")):
        out["dataset"] = name(out["dataset"])
    view = out.get("view")
    store = view.get("store") if isinstance(view, dict) else None
    if isinstance(store, dict):
        kept = {k: v for k, v in store.items() if k in _SHARED_STORE}
        if absolute(kept.get("path")):
            kept["path"], kept["outside"] = name(kept["path"]), True
        elif store.get("abs"):
            kept["outside"] = False
        if isinstance(kept.get("fp"), dict):
            kept["fp"] = {k: v for k, v in kept["fp"].items() if k in _SHARED_FP}
        out["view"] = {**view, "store": kept}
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
    raise UserFacingError(f"{name} is not JSON")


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
    """The member ``name`` of ``group``, None when there is none. A group whose own link storage is damaged raises:
    "no such member" and "cannot look" must not be the same answer."""
    if group is None:
        return None
    if type(group).__module__.startswith("h5py"):
        return group[name] if name in [str(k) for k in group.keys()] else None
    try:
        # zarr's keys() read every member, and one beside it that does not read would hide this one. Only names that stand in this
        # module are asked for here: a user's would be taken as a path
        return group[name]
    except KeyError:
        return None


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


def _whole(root, path: str) -> None:
    """Where no sets are found: raises when a folder on the way to them holds something and is no group. Sets may lie in it, and one
    that is saved there would be found by nobody."""
    node, folder = root, path
    for name in ("uns", GROUP, SUBTREE, SETS):
        node, folder = _child(node, name), os.path.join(folder, name)
        if node is None or not dataset_info._is_group(node):
            if os.path.isdir(folder) and os.listdir(folder):
                raise ValueError(f"{name}: a folder that is no group")
            return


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
    return sorted(n for n in (str(k) for k in sets.keys()) if n and not n.startswith(".") and len(n) <= MAX_KEY_READ)


def _empty(note: Optional[str] = None, **extra) -> Dict[str, Any]:
    return {"present": False, "version": None, "newer": None, "default": None, "sets": [], "note": note,
            "truncated": False, "limits": dict(LIMITS), **extra}


# ---- reading ---------------------------------------------------------------------------------

def _read_listing(path: str) -> Dict[str, Any]:
    """The panel sets stored in the dataset at ``path`` (a local zarr store, an .h5ad file or a remote zarr store).

    ``{"present", "version", "newer", "default", "sets", "note", "truncated", "limits"}``. ``sets`` is sorted by
    key, each ``{"key", "name", "timestamp", "annzarro", "open", "total", "styleOnly", "bytes", "version"}`` and, for a set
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
            if sets is None:
                _whole(root, path)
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


def read_listing(path: str) -> Dict[str, Any]:
    """The panel sets stored in the dataset at ``path``; see ``_read_listing`` for the shape.

    For an .h5ad file a save that was interrupted (``h5ad_panel_sets.interrupted_write``) adds ``"notice"``, the
    sentence that says so and names the repair command."""
    out = _read_listing(str(path))
    if os.path.isfile(str(path)) and out.get("unreadable"):
        from . import h5ad_panel_sets
        interrupted = h5ad_panel_sets.interrupted_write(str(path))
        if interrupted:
            out["notice"] = interrupted["message"]
            out["note"] = interrupted["message"]
    return out


#: The ``version`` of a set whose text cannot be read.
UNREADABLE = "unreadable"


def _version(text: str) -> str:
    """Which set stands under a key: of the text as it is stored, so another one is told from it whatever it is called."""
    return hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()[:32]


def is_version(value) -> bool:
    """Whether ``value`` has the form of a set's ``version``."""
    return isinstance(value, str) and (value == UNREADABLE or re.fullmatch("[0-9a-f]{32}", value) is not None)


def _still(listing: Dict[str, Any], key: str, version: Optional[str]) -> None:
    """Refuse (``exists``, with the version that stands there) unless the set under ``key`` is the one the user was asked about.
    None: nobody was asked about a version."""
    if version is not None and version != _version_at(listing, key):
        raise _taken(listing, key, "another")


def _version_at(listing: Dict[str, Any], key: str) -> str:
    return next(s["version"] for s in listing["sets"] if s["key"] == key)


def _taken(listing: Dict[str, Any], key: str, words: str = "exists") -> PanelSetError:
    """The refusal ``exists`` with the version of the set that stands under ``key``: the one to be asked about."""
    error = PanelSetError("exists", _REQUEST_ERRORS[words])
    error.version = _version_at(listing, key)
    return error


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
        return {**_problem(item, exc, len(text.encode("utf-8", errors="replace"))), "version": _version(text)}, spent
    opened, total = _counts(doc)
    view = doc.get("view") if isinstance(doc.get("view"), dict) else {}
    item.update(name=doc["name"], timestamp=doc.get("timestamp", ""),
                annzarro=view.get("annzarro") if isinstance(view.get("annzarro"), str) else None,
                open=opened, total=total, styleOnly=doc.get("styleOnly") is True,
                bytes=len(text.encode("utf-8", errors="replace")), version=_version(text))
    return item, spent


def _problem(item: Dict[str, Any], error: PanelSetError, size: int) -> Dict[str, Any]:
    item.update(name=item["key"], bytes=size, problem=error.reason, message=error.message, version=UNREADABLE)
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


# ================================================================================================
# writing (zarr directories)
# ================================================================================================

#: Free space a write asks for (the stage is a few KB; this leaves room for the listing and the file system).
MIN_FREE_BYTES = 16 * 1024 * 1024
_NEW = ".az-new-"
_OLD = ".az-old-"
_TMP = ".az-tmp-"
#: ``uns/annzarro/panel_sets/sets`` as the path parts of each level.
_CHAIN = ("uns", GROUP, SUBTREE, SETS)
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}

#: Why a write is refused, by code (US spelling; the UI shows these sentences). ``policy_off``, ``admins_only``,
#: ``outside_roots`` (roots are the caller's), ``in_use`` and ``cannot_lock`` (h5ad) belong to the layers around this module.
class _Refusals(dict):
    """The refusals by code. Four of them name the place the app runs on, which the desktop app calls this computer
    (utils/host_words.py); they are worked out when read, from the table, so the web sentences are as they always were."""

    _HERE = {
        "policy_off": lambda: f"Saving into datasets is turned off{hw('offSuffix')}.",
        "admins_only": lambda: f"Only administrators may save into datasets {hw('onHere')}.",
        "outside_roots": lambda: f"This dataset is outside {hw('actorPoss')} data directories.",
        "needs_zarr3": lambda: f"This store is zarr format 3, which {hw('thisActorPoss')} zarr library cannot write.",
    }

    def __getitem__(self, code):
        return self._HERE[code]() if code in self._HERE else super().__getitem__(code)

    def get(self, code, default=None):
        return self[code] if code in self else default


REFUSALS = _Refusals({
    "policy_off": "", "admins_only": "", "outside_roots": "", "needs_zarr3": "",
    "remote": "This dataset is opened from a remote address, which AnnZarro only reads.",
    "read_only": "This dataset is read-only for AnnZarro (no write permission on {where}).",
    "in_use": "This file is open in another program or another AnnZarro; close it there to save here.",
    "stale_write_flag": "This file is marked as open for writing, but no program has it open.",
    "cannot_lock": "On this storage AnnZarro cannot detect whether another program is using this file. Saving while it is open "
                   "elsewhere can damage the file. Close it everywhere else first.",
    "confirm_needed": "On this storage AnnZarro cannot detect whether another program is using this file. Saving while it is "
                      "open elsewhere can damage the file. Close it everywhere else first.",
    "no_space": "Not enough free disk space to save into this dataset.",
    "newer_format": "This dataset's panel sets were written by a newer AnnZarro (format {version}).",
    "listing_unreadable": "The store's consolidated metadata cannot be read, so AnnZarro will not change it.",
    "unsupported_store": "AnnZarro saves into zarr directories and .h5ad files only.",
    "gate_busy": "This dataset is busy; try again in a moment.",
    "symlinked": "{where} is a link, and AnnZarro does not write through links.",
})
#: Reasons of a write that is not a refusal of the store: the request itself is wrong.
_REQUEST_ERRORS = {
    "bad_name": "A panel set needs a name with letters or digits.",
    "exists": "A panel set with that name is already in this dataset.",
    "another": "This panel set was changed in the dataset meanwhile.",
    "not_found": "This dataset has no panel set with that name.",
    "too_many": f"A dataset holds at most {MAX_SETS} panel sets.",
    "set_too_large": "This panel set is too large to store in a dataset ({size}; the limit is " f"{_size_text(MAX_SET_BYTES)}).",
    "total_too_large": "The panel sets of this dataset would be too large together.",
    "write_failed": "The dataset could not be written: {why}",
}


def _refuse(reason: str, **fields) -> PanelSetError:
    table = REFUSALS if reason in REFUSALS else _REQUEST_ERRORS
    return PanelSetError(reason, table[reason].format(**fields) if fields or "{" in table[reason] else table[reason])


def key_for(name: str, existing=()) -> str:
    """The key a set called ``name`` is stored under: ``session_store.sanitize_name``, trimmed, at most
    ``MAX_KEY_WRITE`` characters. Two keys that differ only in case are one set (macOS and Windows fold case), so
    a name that matches a key of ``existing`` ignoring case gives that key. ``PanelSetError`` ``bad_name`` when
    nothing is left, the name starts with ``.`` or it is a Windows device name."""
    from ..server.session_store import sanitize_name
    key = sanitize_name(name if isinstance(name, str) else "").strip()[:MAX_KEY_WRITE].strip()
    if not key or key.startswith(".") or key.upper() in _RESERVED_NAMES or not any(c.isalnum() for c in key):
        raise _refuse("bad_name")
    folded = key.casefold()
    return next((k for k in existing if isinstance(k, str) and k.casefold() == folded), key)


def _format_of(path: str) -> Optional[int]:
    if os.path.exists(os.path.join(path, "zarr.json")):
        return 3
    if os.path.exists(os.path.join(path, ".zgroup")):
        return 2
    return None


def _chain_dirs(path: str) -> List[Tuple[str, ...]]:
    """The existing levels on the way to the sets, as path parts, root first."""
    out: List[Tuple[str, ...]] = [()]
    for depth in range(1, len(_CHAIN) + 1):
        if not os.path.isdir(os.path.join(path, *_CHAIN[:depth])):
            break
        out.append(_CHAIN[:depth])
    return out


def _listing_file(path: str, fmt: int) -> Optional[str]:
    """The file that holds the consolidated listing, or None when the store has none."""
    if fmt == 2:
        name = os.path.join(path, ".zmetadata")
        return name if os.path.isfile(name) else None
    try:
        with store_confine.open_checked(os.path.join(path, "zarr.json")) as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    return os.path.join(path, "zarr.json") if isinstance(doc, dict) and doc.get("consolidated_metadata") else None


def _read_listing_doc(path: str, fmt: int) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """``(whole document, the dict of entries)`` of the consolidated listing, ``(None, None)`` when there is none;
    a PanelSetError ``listing_unreadable`` when there is one that does not parse."""
    name = _listing_file(path, fmt)
    if name is None:
        if fmt == 3:
            try:
                with store_confine.open_checked(os.path.join(path, "zarr.json")) as fh:
                    if not isinstance(json.load(fh), dict):
                        raise ValueError("root document")
            except (OSError, ValueError):
                raise _refuse("listing_unreadable") from None
        return None, None
    try:
        with store_confine.open_checked(name) as fh:
            doc = json.load(fh)
        entries = doc["metadata"] if fmt == 2 else doc["consolidated_metadata"]["metadata"]
        if not isinstance(doc, dict) or not isinstance(entries, dict):
            raise ValueError("listing")
    except (OSError, ValueError, KeyError, TypeError):
        raise _refuse("listing_unreadable") from None
    return doc, entries


def can_write(path: str, roots: Optional[List[str]] = None) -> Tuple[bool, Optional[str], Optional[str]]:
    """``(True, None, None)`` when AnnZarro may save panel sets into the store at ``path``, else
    ``(False, reason, message)`` with a code of ``REFUSALS`` and its sentence.

    Nothing is created to find out: ``os.access`` on the directories a write would change, and the checks of the
    design (a local zarr directory, no links on the way, a consolidated listing that parses, the sets' own version,
    free space). ``roots`` (optional): the directories a hosted server may write into; outside them is refused.
    """
    try:
        _check_writable(str(path), roots)
    except PanelSetError as exc:
        return False, exc.reason, exc.message
    return True, None, None


def _within(real: str, roots: Optional[List[str]]) -> bool:
    return roots is None or any(real == os.path.realpath(r) or real.startswith(os.path.realpath(r).rstrip(os.sep) + os.sep)
                                for r in roots)


def _check_h5ad(path: str, roots: Optional[List[str]]) -> str:
    """``"h5ad"`` when a save into the .h5ad file at ``path`` may go ahead (the lock is asked separately, by
    ``lock_state``, because it changes from second to second); else a PanelSetError."""
    real = os.path.realpath(path)
    if not _within(real, roots):
        raise _refuse("outside_roots")
    if not os.access(path, os.W_OK):
        raise _refuse("read_only", where=os.path.basename(real))
    try:
        if shutil.disk_usage(os.path.dirname(real)).free < MIN_FREE_BYTES:
            raise _refuse("no_space")
    except OSError:
        pass
    try:
        version = _stored_version_on_disk(path)
    except Exception:
        version = None
    if version is not None and version[0] > CURRENT_VERSION[0]:
        raise _refuse("newer_format", version=dataset_schema.format_version(version))
    return "h5ad"


def _check_writable(path: str, roots: Optional[List[str]] = None):
    """The zarr format of the store at ``path`` (``"h5ad"`` for an .h5ad file) when a write may go ahead; else a
    PanelSetError. See ``can_write``."""
    from .remote import is_remote_path
    from .zarr_reader import zarr_format_problem
    if is_remote_path(path):
        raise _refuse("remote")
    if os.path.isfile(path) and path.lower().endswith(".h5ad"):
        return _check_h5ad(path, roots)
    if not os.path.isdir(path) or path.rstrip("/").lower().endswith(".zip"):
        raise _refuse("unsupported_store")
    fmt = _format_of(path)
    if fmt is None:
        raise _refuse("unsupported_store")
    if zarr_format_problem(path):
        raise _refuse("needs_zarr3")
    real = os.path.realpath(path)
    if not _within(real, roots):
        raise _refuse("outside_roots")
    levels = _chain_dirs(path)
    for level in levels[1:]:
        here = os.path.join(path, *level)
        if os.path.islink(here) or not os.path.realpath(here).startswith(real + os.sep):
            raise _refuse("symlinked", where="/".join(level))
    name = os.path.basename(real.rstrip(os.sep))
    for level in levels:
        if not os.access(os.path.join(path, *level), os.W_OK | os.X_OK):
            raise _refuse("read_only", where=f"{name}/{'/'.join(level)}" if level else name)
    _read_listing_doc(path, fmt)
    try:
        if shutil.disk_usage(path).free < MIN_FREE_BYTES:
            raise _refuse("no_space")
    except OSError:
        pass
    try:
        version = _stored_version_on_disk(path)
    except Exception:
        version = None
    if version is not None and version[0] > CURRENT_VERSION[0]:
        raise _refuse("newer_format", version=dataset_schema.format_version(version))
    return fmt


def _stored_version_on_disk(path: str) -> Optional[Tuple[int, int]]:
    root, close = dataset_info._open_group(path, False, on_disk=True)
    try:
        panel_sets, _sets = _sets_group(root)
        return _stored_version(panel_sets) if panel_sets is not None else None
    finally:
        close()


# ---- the lock ----------------------------------------------------------------------------------

_thread_locks: Dict[str, threading.RLock] = {}
_thread_locks_guard = threading.Lock()


@contextlib.contextmanager
def dataset_lock(path: str, state_dir: Optional[str] = None) -> Iterator[None]:
    """The one lock of a dataset: ``atomic_store.locked(<state_dir>/dataset-locks/<sha1 of the real path>)`` (a
    thread lock plus ``flock``, so it holds across workers), or, without a ``state_dir``, a lock of this process. A server with another
    state directory does not know it: see :func:`_between_servers`."""
    real = os.path.realpath(path)
    if os.path.isfile(path):                   # an .h5ad file: the lock is also the gate our own readers wait at
        from . import h5ad_gate
        try:
            with h5ad_gate.exclusive(path, state_dir):
                yield
        except _lock_timeout() as exc:
            raise _refuse("gate_busy") from exc
        return
    if state_dir:
        from ..server import atomic_store
        directory = os.path.join(state_dir, "dataset-locks")
        private_files.private_dir(directory)
        with atomic_store.locked(os.path.join(directory, hashlib.sha1(real.encode("utf-8", "replace")).hexdigest())):
            yield
        return
    with _thread_locks_guard:
        lock = _thread_locks.setdefault(real, threading.RLock())
    with lock:
        yield


def _lock_timeout():
    from ..server import atomic_store
    return atomic_store.LockTimeout


# ---- staging and swapping ----------------------------------------------------------------------

def _fsync_path(name: str) -> None:
    try:
        fd = os.open(name, os.O_RDONLY)
    except OSError:
        return                       # Windows cannot open a directory
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _fsync_tree(root: str) -> None:
    for here, dirs, files in os.walk(root, topdown=False):
        for name in files:
            _fsync_path(os.path.join(here, name))
        _fsync_path(here)


def _rmtree(name: str) -> None:
    shutil.rmtree(name, ignore_errors=True)


def _build(group, value) -> None:
    """``value`` (a text, or a dict of such values, as ``{name: value}``) as the members of ``group``."""
    from . import dataset_annotate
    for name, item in value.items():
        if isinstance(item, dict):
            _build(dataset_annotate._dict_group(group, name), item)
        else:
            dataset_annotate._put_text(group, name, item)


def _stage(parent: str, token: str, name: str, value, fmt: int) -> str:
    """A new zarr group ``<parent>/.az-new-<token>`` (a valid node of its own) holding the member ``name``."""
    import zarr
    from .store_check import _ZARR3
    stage = os.path.join(parent, _NEW + token)
    os.mkdir(stage)                                             # a folder of this write's own: one that is there is an error
    try:
        group = zarr.open_group(store_confine.local_store(stage, read_only=False), mode="w-", **({"zarr_format": fmt} if _ZARR3 else {}))
    except Exception:
        _rmtree(stage)
        raise
    if isinstance(value, dict):
        from . import dataset_annotate
        _build(dataset_annotate._dict_group(group, name), value)
    else:
        from . import dataset_annotate
        dataset_annotate._put_text(group, name, value)
    _fsync_tree(stage)
    return stage


def _wrap(missing: Tuple[str, ...], value, now: str):
    """``(name, subtree)`` to stage for the member ``missing`` (the path parts from the first missing ancestor down
    to the target) holding ``value``: the missing groups, each with the members a fresh group of its kind carries."""
    node = value
    for depth in range(len(missing) - 1, 0, -1):
        group_name = missing[depth - 1]
        children = {missing[depth]: node}
        if group_name == GROUP:
            children = {"schema": dataset_schema.SCHEMA_NAME, "schema_version": now, **children}
        elif group_name == SUBTREE:
            children = {VERSION: dataset_schema.format_version(CURRENT_VERSION), **children}
        node = children
    return missing[0], node


def _replace(path: str, fmt: int, parts: Tuple[str, ...], value) -> None:
    """Put ``value`` (text, or a dict) at ``parts`` under the store root; the primitive of every write.

    Creates missing groups as part of the staged node. No listing patch (the caller patches once per operation).
    """
    from secrets import token_hex
    token = token_hex(4)
    first = len(parts)
    for depth in range(1, len(parts) + 1):                      # the highest ancestor that does not exist
        if not os.path.lexists(os.path.join(path, *parts[:depth])):
            first = depth - 1
            break
    exists = first == len(parts)
    top = parts[:len(parts)] if exists else parts[:first + 1]
    parent = os.path.join(path, *top[:-1])
    name = top[-1]
    now = dataset_schema.format_version(dataset_schema.CURRENT_VERSION)
    if exists:
        staged_name, staged_value = name, value
    else:
        staged_name, staged_value = _wrap(parts[first:], value, now)
    stage = _stage(parent, token, staged_name, staged_value, fmt)
    target = os.path.join(parent, name)
    old = os.path.join(parent, _OLD + token)
    parked = False
    try:
        if exists:
            os.rename(target, old)
            parked = True
        os.rename(os.path.join(stage, staged_name), target)
    except OSError as exc:
        if parked and not os.path.lexists(target):
            with contextlib.suppress(OSError):
                os.rename(old, target)
        _rmtree(stage)
        raise _refuse("write_failed", why=_why(exc)) from exc
    except Exception:
        if parked and not os.path.lexists(target):
            with contextlib.suppress(OSError):
                os.rename(old, target)
        _rmtree(stage)
        raise
    _fsync_path(parent)
    _rmtree(old)
    _rmtree(stage)


def _why(exc: OSError) -> str:
    """The reason a write failed that a client may be told: the operating system's wording ("No space left on device"), which
    names no path; the full error goes to the log."""
    logging.getLogger(__name__).error("Writing a panel set failed: %s", exc)
    return os.strerror(exc.errno) if exc.errno else "the file system refused the write"      # strerror may be HDF5's text


def _remove(path: str, parts: Tuple[str, ...]) -> bool:
    """Take the member at ``parts`` away (one rename, then the delete of what nobody reads). False if it was not there."""
    from secrets import token_hex
    target = os.path.join(path, *parts)
    if not os.path.lexists(target):
        return False
    parent = os.path.dirname(target)
    old = os.path.join(parent, _OLD + token_hex(4))
    try:
        os.rename(target, old)
    except OSError as exc:
        raise _refuse("write_failed", why=_why(exc)) from exc
    _fsync_path(parent)
    _rmtree(old)
    return True


def sweep(path: str) -> int:
    """Finish or undo what a crash left in the store at ``path``; the number of leftovers dealt with.

    For each ``.az-old-<id>`` beside which a ``.az-new-<id>`` group names the member (its one child), and whose
    target is missing, the old node is renamed back (the write did not complete). Every other ``.az-old-*`` and
    ``.az-new-*`` is deleted: the write completed, or it was a removal. Only the levels on the way to the sets are
    looked at. Run under the dataset lock before every write; readers skip these names (a leading dot).
    """
    dealt = 0
    for level in _chain_dirs(path):
        here = os.path.join(path, *level)
        try:
            names = sorted(os.listdir(here))
        except OSError:
            continue
        stages = {n[len(_NEW):]: n for n in names if n.startswith(_NEW)}
        for name in names:
            if not name.startswith(_OLD):
                continue
            token = name[len(_OLD):]
            staged = stages.get(token)
            members = []
            if staged:
                try:
                    members = [m for m in os.listdir(os.path.join(here, staged)) if not m.startswith(".z") and m != "zarr.json"]
                except OSError:
                    members = []
            if len(members) == 1 and not os.path.lexists(os.path.join(here, members[0])):
                with contextlib.suppress(OSError):
                    os.rename(os.path.join(here, name), os.path.join(here, members[0]))
                    dealt += 1
                    continue
            _rmtree(os.path.join(here, name))
            dealt += 1
        for token, name in stages.items():
            _rmtree(os.path.join(here, name))
            dealt += 1
        for name in names:               # a temporary listing file of a write that never finished
            if _TMP in name and name.startswith((".zmetadata", "zarr.json")):
                with contextlib.suppress(OSError):
                    os.remove(os.path.join(here, name))
    for parts in (("uns", GROUP, SUBTREE, SETS), ("uns", GROUP, SUBTREE), ("uns", GROUP)):
        with contextlib.suppress(OSError):          # one with nothing in it, not even its own metadata, is no group: made anew by the write
            os.rmdir(os.path.join(path, *parts))
    return dealt


# ---- the consolidated listing ------------------------------------------------------------------

_PREFIX = f"uns/{GROUP}"
_DOCS_2 = (".zgroup", ".zarray", ".zattrs")


def _load(name: str):
    """The document in the file ``name``; None where there is none to be read, a link that no read may follow included."""
    try:
        with store_confine.open_checked(name) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def _disk_entries(path: str, fmt: int, top: Tuple[str, ...], deep: bool) -> Dict[str, Any]:
    """The metadata documents under the directory ``top`` of the store, keyed as the listing keys them. ``deep`` False
    reads the documents of ``top`` itself only. Skipped are directories that start with a dot (staging), what no read of the
    store may follow (``store_confine``; a look that fails counts as such), a document that does not parse, what a directory that
    cannot be listed holds, and a directory that is a link to one above it: the save itself has been written by then."""
    out: Dict[str, Any] = {}
    stack = [(top, ())]
    while stack:
        level, above = stack.pop()
        here = os.path.join(path, *level)
        rel = "/".join(level)
        real = os.path.realpath(here)
        if real in above or not store_confine.permitted(here):
            continue
        if fmt == 2:
            found = {f"{rel}/{doc}": _load(os.path.join(here, doc)) for doc in _DOCS_2}
        else:
            found = {rel: _load(os.path.join(here, "zarr.json"))}
        out.update({key: doc for key, doc in found.items() if doc is not None})
        if not deep:
            continue
        try:
            names = sorted(os.listdir(here))
        except OSError:
            continue
        for name in names:
            if name.startswith(".") or not os.path.isdir(os.path.join(here, name)):
                continue
            # a chunk directory ("0", "c") sits inside an array: arrays have no members
            if (fmt == 2 and os.path.isfile(os.path.join(here, ".zarray"))) or (
                    fmt == 3 and out.get(rel, {}).get("node_type") == "array"):
                continue
            stack.append((level + (name,), (*above, real)))
    return out


def _group_shape(path: str, entries: Dict[str, Any], fmt: int) -> Optional[Dict[str, Any]]:
    """The ``consolidated_metadata`` value this listing adds to its group entries, or None when it adds none.

    zarr 3 writes an empty ``consolidated_metadata`` into the listing's group entries (not into the group's own file);
    zarr 2 writes none, and a store may hold a mix. Judged on up to 20 groups of the store outside ``uns/annzarro``: the
    value is returned when the listing carries it where the group's file on disk does not, and no sampled group
    shows otherwise.
    """
    found, against, seen = None, False, 0
    for key, doc in entries.items():
        if seen >= 20:
            break
        if fmt == 2 and key.endswith(".zgroup"):
            node = key.rsplit("/", 1)[0] if "/" in key else ""
            name = os.path.join(path, *([node] if node else []), ".zgroup")
        elif fmt == 3 and isinstance(doc, dict) and doc.get("node_type") == "group":
            node = key
            name = os.path.join(path, *node.split("/"), "zarr.json")
        else:
            continue
        if not node or node == _PREFIX or node.startswith(_PREFIX + "/") or not isinstance(doc, dict):
            continue                  # (zarr 3 leaves the root's own entry without it)
        on_disk = _load(name)
        if on_disk is None:
            continue
        seen += 1
        if "consolidated_metadata" in doc and "consolidated_metadata" not in on_disk:
            found = doc["consolidated_metadata"]
        elif "consolidated_metadata" not in doc:
            against = True
    return None if against else found


def _patch_listing(path: str, fmt: int) -> bool:
    """Make the consolidated listing of the store describe ``uns/annzarro`` as it is on disk now.

    Drops every entry under the prefix, inserts the documents found on disk in the listing's own key form (a group's
    entry carries the empty ``consolidated_metadata`` when the listing's other groups do), and adds ``uns`` itself when
    the listing lacks it. The entries stand in an order that zarr 3.0 to 3.3 reads (``zarr_open.in_order``), whichever zarr
    writes them. One read, one temporary file in the store's directory, one atomic rename. False when the store has no
    consolidated listing.
    """
    from . import zarr_open
    doc, entries = _read_listing_doc(path, fmt)
    if doc is None:
        return False
    before = json.loads(json.dumps(doc))
    shape = _group_shape(path, entries, fmt)
    key_of = (lambda k: k) if fmt == 3 else (lambda k: k.rsplit("/", 1)[0])
    for key in [k for k in entries if key_of(k) == _PREFIX or key_of(k).startswith(_PREFIX + "/")]:
        del entries[key]
    found: Dict[str, Any] = {}
    if os.path.isdir(os.path.join(path, "uns")):
        if not any(key_of(k) == "uns" for k in entries):
            found.update(_disk_entries(path, fmt, ("uns",), deep=False))
        if os.path.isdir(os.path.join(path, "uns", GROUP)):
            found.update(_disk_entries(path, fmt, ("uns", GROUP), deep=True))
    for key, value in found.items():
        is_group = (fmt == 2 and key.endswith(".zgroup")) or (fmt == 3 and isinstance(value, dict) and value.get("node_type") == "group")
        if is_group and shape is not None and isinstance(value, dict):
            value = {**value, "consolidated_metadata": json.loads(json.dumps(shape))}
        entries[key] = value
    ordered = zarr_open.in_order(entries)             # an entry that was added stands at the end, apart from the others of its group
    if doc == before and ordered is None:
        return True                                   # already right: the file is left alone
    if ordered is not None:
        entries.clear()
        entries.update(ordered)
    name = _listing_file(path, fmt)
    temp = os.path.join(path, f"{os.path.basename(name)}{_TMP}{secrets.token_hex(4)}")
    try:
        with open(temp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, indent=4 if fmt == 2 else 2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(temp, name)
    except OSError as exc:
        with contextlib.suppress(OSError):
            os.remove(temp)
        raise _refuse("write_failed", why=_why(exc)) from exc
    _fsync_path(path)
    return True


# ---- public primitives ---------------------------------------------------------------------------

class _ZarrBackend:
    """What the operations below need of a zarr directory store."""

    def __init__(self, path: str, fmt: int):
        self.path, self.fmt = path, fmt

    def replace(self, parts, value) -> None:
        _replace(self.path, self.fmt, tuple(parts), value)

    def remove(self, parts) -> bool:
        return _remove(self.path, tuple(parts))

    def bump_schema(self) -> None:
        _bump_schema(self.path, self.fmt)

    def finish(self, ok: bool = True) -> None:
        _patch_listing(self.path, self.fmt)


#: A reader waits so long for a save of another server, longer than one takes, and then reads all the same
READER_WAITS_S = 4.0


@contextlib.contextmanager
def _between_servers(path: str, shared: bool = False):
    """Hold the zarr store at ``path`` against another server, by a file of ``obs`` that no save of ours touches. Not an .h5ad file: a save
    into one that somebody else has open is refused (``in_use``).

    Who saves takes his turn first, by the same file of ``var``, and holds it while he waits; who reads asks whether somebody has it before going
    in. So no reader goes in ahead of a save that waits, and it waits for the one of each server that is in."""
    def held(group, wait=READER_WAITS_S):
        from ..server import atomic_store
        names = [os.path.join(path, group, name) for name in ("zarr.json", ".zgroup")]
        name = next((one for one in names if os.path.isfile(one)), None)
        return atomic_store.locked_between_servers(name, shared, wait if shared else None) if name else contextlib.nullcontext(True)
    if shared:
        with held("var") as free:
            pass
        with held("obs", READER_WAITS_S if free else 0):
            yield
    else:
        with held("var"), held("obs"):
            yield


@contextlib.contextmanager
def _under_lock(path: str, state_dir: Optional[str], roots: Optional[List[str]], confirm_unlocked: bool = False):
    """The dataset lock, then the preconditions, then the sweep; yields the backend to write through.

    An .h5ad file is also probed for a lock held by another program (``in_use``, or ``confirm_needed`` where locking
    cannot be detected and the caller did not confirm).
    """
    with dataset_lock(path, state_dir), _between_servers(path):
        fmt = _check_writable(path, roots)
        if fmt == "h5ad":
            from . import h5ad_panel_sets
            h5ad_panel_sets.sweep_clones(path)
            lock = h5ad_panel_sets.lock_state(path, state_dir)
            if lock == "in_use":
                raise _refuse("in_use")
            if lock == "undetectable" and not confirm_unlocked:
                raise _refuse("confirm_needed")
            from . import h5ad_write_flag
            if h5ad_write_flag.write_flag_set(path):
                raise _refuse("stale_write_flag")
            backend = h5ad_panel_sets.H5Backend(path, lock, state_dir)
        else:
            sweep(path)
            backend = _ZarrBackend(path, fmt)
        ok = False
        before = _known_fingerprint(path)
        try:
            yield backend
            ok = True
        finally:
            backend.finish(ok)
        if ok:
            _carry_fingerprint(path, before)


@contextlib.contextmanager
def read_lock(path: str, state_dir: Optional[str] = None) -> Iterator[None]:
    """What a reader of the sets (list, load, the offer) holds: the dataset lock for a zarr directory, so it never
    observes the swap window of a save. A local .h5ad file needs none (every read takes the shared gate in
    ``h5ad_reader._open``, which the writer waits for) and a remote store is never written."""
    if os.path.isdir(str(path)):
        with _between_servers(str(path), shared=True):      # waited for before the lock of this server is held: readers wait side by side
            pass
        with dataset_lock(str(path), state_dir), _between_servers(str(path), shared=True):
            yield
    else:
        yield


def _known_fingerprint(path: str):
    """The full fingerprint of the dataset when it is already known (never computed here: hashing the names can take minutes)."""
    try:
        from . import fingerprint
        fingerprint.look_anew(path)
        return fingerprint.cached(path)
    except Exception:
        return None


def _carry_fingerprint(path: str, before) -> None:
    """A save moves the store's cache key but not its cells or genes: keep their digests (``fingerprint.carry_over``)."""
    if before:
        from . import fingerprint
        fingerprint.carry_over(path, before)


def lock_state(path: str, state_dir: Optional[str] = None) -> str:
    """``free``, ``in_use``, ``undetectable`` or ``unknown`` for the .h5ad file at ``path``; ``not_applicable`` for a
    zarr directory (no lock). See ``h5ad_panel_sets.lock_state``."""
    if not os.path.isfile(str(path)):
        return "not_applicable"
    from . import h5ad_panel_sets
    return h5ad_panel_sets.lock_state(str(path), state_dir)


def replace_member(path: str, parts: Tuple[str, ...], value, state_dir: Optional[str] = None,
                   roots: Optional[List[str]] = None, confirm_unlocked: bool = False) -> None:
    """Replace (or create) the member at ``parts`` below the store root with ``value`` (a text, or a dict of texts and dicts).

    ``parts`` must lie under ``uns/annzarro``. Atomic as the module docstring says; the consolidated listing, if any,
    is patched afterwards. Raises PanelSetError (a refusal, or ``write_failed``; nothing changed then).
    """
    path = str(path)
    _only_ours(parts)
    with _under_lock(path, state_dir, roots, confirm_unlocked) as be:
        be.replace(parts, value)


def remove_member(path: str, parts: Tuple[str, ...], state_dir: Optional[str] = None,
                  roots: Optional[List[str]] = None, confirm_unlocked: bool = False) -> bool:
    """Remove the member at ``parts`` (one rename). False when it was not there."""
    path = str(path)
    _only_ours(parts)
    with _under_lock(path, state_dir, roots, confirm_unlocked) as be:
        return be.remove(parts)


def _only_ours(parts) -> None:
    if tuple(parts[:2]) != ("uns", GROUP) or len(parts) < 3 or any(not isinstance(p, str) or not p or "/" in p or p.startswith(".") for p in parts):
        raise UserFacingError(f"{tuple(parts)!r} is not a member of uns/{GROUP}")


def _state(path: str) -> Dict[str, Any]:
    """The listing as the writer needs it, read from the files (never the consolidated listing)."""
    listing = read_listing(path)
    if listing.get("newer") == "major":
        raise _refuse("newer_format", version=listing["version"])
    if listing.get("unreadable"):                  # not the same as none: one of that name would be replaced unasked
        raise PanelSetError("unreadable", listing["note"])
    return listing


def _bump_schema(path: str, fmt: int) -> None:
    """Raise ``uns/annzarro/schema_version`` to the current version when it is below it (or absent)."""
    group = os.path.join(path, "uns", GROUP)
    text = None
    try:
        root, close = dataset_info._open_group(path, False, on_disk=True)
        try:
            node = root["uns"][GROUP]
            status, text, _n = _text_of(node["schema_version"], 1024) if dataset_info._has(node, "schema_version") else ("missing", None, 0)
        finally:
            close()
    except Exception:
        return
    declared = dataset_schema.parse_version(text) if text else None
    if declared is not None and declared >= dataset_schema.CURRENT_VERSION:
        return
    if text and declared is None and status == "ok":
        return                        # a marker we cannot read as a version is the author's; leave it
    if not os.path.isdir(group):
        return
    if not os.path.lexists(os.path.join(group, "schema")):
        _replace(path, fmt, ("uns", GROUP, "schema"), dataset_schema.SCHEMA_NAME)
    _replace(path, fmt, ("uns", GROUP, "schema_version"), dataset_schema.format_version(dataset_schema.CURRENT_VERSION))


def _text_set(document, name: str, key: str) -> Tuple[str, int]:
    """``(JSON text, bytes)`` of the cleaned ``document`` as stored under ``key``; limits are checked here."""
    if isinstance(document, str):
        try:
            document = json.loads(document)
        except ValueError:
            raise PanelSetError("not_a_set", _PROBLEMS["not_a_set"]) from None
        if json_bounds.too_deep(document):
            raise RecursionError          # the route answers it as a body nested too deeply
    if isinstance(document, dict):
        document = {**document, "name": name}
    text = json.dumps(clean_set(document, key), ensure_ascii=False, separators=(",", ":"))
    size = len(text.encode("utf-8"))
    if size > MAX_SET_BYTES:
        raise _refuse("set_too_large", size=_size_text(size))
    return text, size


def save_set(path: str, name: str, document, overwrite=False, default: Optional[bool] = None,
             state_dir: Optional[str] = None, roots: Optional[List[str]] = None,
             confirm_unlocked: bool = False) -> Dict[str, Any]:
    """Store ``document`` (a panel set, cleaned as ``clean_set`` does) in the dataset under the key of ``name``.

    ``overwrite`` False refuses a name that is taken (``exists``); a set's ``version`` replaces that one and no other. ``default`` True makes it the dataset's default,
    False clears the default when it is this set, None leaves the default alone. Steps (each leaves a consistent
    store): the set, then the default, then the schema marker when it is older. ``confirm_unlocked``: the caller accepts
    a write into an .h5ad file on storage where another program's lock cannot be detected. Returns
    ``{"key", "created", "default", "bytes"}``. Raises PanelSetError.
    """
    path = str(path)
    with _under_lock(path, state_dir, roots, confirm_unlocked) as be:
        listing = _state(path)
        existing = [s["key"] for s in listing["sets"]]
        key = key_for(name, existing)
        text, size = _text_set(document, name if isinstance(name, str) else key, key)
        created = key not in existing
        if not created and not overwrite:
            raise _taken(listing, key)
        if not created and overwrite is not True:
            _still(listing, key, overwrite)
        if created and os.path.lexists(os.path.join(path, "uns", GROUP, SUBTREE, SETS, key)):
            raise PanelSetError("unreadable", "What this dataset holds under that name cannot be read.")
        if created and (len(existing) >= MAX_SETS or listing["truncated"]):
            raise _refuse("too_many")
        others = sum(s["bytes"] for s in listing["sets"] if s["key"] != key)
        if others + size > MAX_TOTAL_BYTES or any(s.get("problem") == "total_limit" for s in listing["sets"]):
            raise _refuse("total_too_large")
        be.replace(("uns", GROUP, SUBTREE, SETS, key), text)
        if default is True:
            be.replace(("uns", GROUP, SUBTREE, DEFAULT), key)
        elif default is False and listing["default"] == key:
            be.remove(("uns", GROUP, SUBTREE, DEFAULT))
        be.bump_schema()
        now_default = key if default is True else (None if default is False and listing["default"] == key else listing["default"])
        return {"key": key, "created": created, "default": now_default, "bytes": size}


def delete_set(path: str, key: str, state_dir: Optional[str] = None, roots: Optional[List[str]] = None,
               confirm_unlocked: bool = False, version: Optional[str] = None) -> Dict[str, Any]:
    """Remove the set stored under ``key`` (a key the dataset lists); with ``version``, only while that one stands there. The default pointer goes first when it names this
    set, so a crash between the two leaves a set without a default, never a dangling default."""
    path = str(path)
    with _under_lock(path, state_dir, roots, confirm_unlocked) as be:
        listing = _state(path)
        if not isinstance(key, str) or key not in [s["key"] for s in listing["sets"]]:
            raise _refuse("not_found")
        _still(listing, key, version)
        if listing["default"] == key:
            be.remove(("uns", GROUP, SUBTREE, DEFAULT))
        be.remove(("uns", GROUP, SUBTREE, SETS, key))
        return {"key": key, "default": None if listing["default"] == key else listing["default"]}


def set_default(path: str, key: Optional[str], state_dir: Optional[str] = None,
                roots: Optional[List[str]] = None, confirm_unlocked: bool = False) -> Dict[str, Any]:
    """Make ``key`` (a usable set of the dataset) the default, or clear the default with ``None``."""
    path = str(path)
    with _under_lock(path, state_dir, roots, confirm_unlocked) as be:
        listing = _state(path)
        if key is None:
            be.remove(("uns", GROUP, SUBTREE, DEFAULT))
        else:
            usable = [s["key"] for s in listing["sets"] if "problem" not in s]
            if not isinstance(key, str) or key not in usable:
                raise _refuse("not_found")
            be.replace(("uns", GROUP, SUBTREE, DEFAULT), key)
        return {"default": key}
