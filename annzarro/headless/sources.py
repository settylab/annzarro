"""Where the panel set of an export comes from.

``--panel-set`` (or the ``panel_set`` argument of ``export_panels``) is classified in this order, and the result
says which it was (``ResolvedSet.label``), so the command can print it:

1. ``file:PATH`` or ``dataset:NAME``: forces that reading when a file and a stored set share a name.
2. **A link with a view** (``#view=``, or a leading ``?``): decoded here. Nothing is fetched and the host in the
   link is never contacted; the dataset it names is ignored in favour of the one given.
3. **``http://`` or ``https://`` without a view**: fetched, because the user gave it. One GET, 30 s, at most 1 MiB,
   must be a JSON object; redirects only to ``https``; no credentials or cookies added.
4. **An existing file**: a panel set ``.json``, a recipe saved as JSON, or a set from before v0.4.0.
5. **Otherwise a name in the dataset** (key, then name, then name ignoring case if that is unique).
6. **Nothing given**: the dataset's default set.

A set from a URL or a dataset is untrusted input and goes through ``clean_set``; a file is the user's own and only has
to be a JSON object. Every source ends as one panel set document, handed to the page unchanged.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from annzarro.core import dataset_info, dataset_panel_sets
from annzarro.headless.errors import ExportError, InputError
from annzarro.headless.recipe import read_recipe, view_from_link

__all__ = ["ResolvedSet", "resolve_panel_set", "list_panel_sets", "MAX_URL_BYTES", "MAX_FILE_BYTES", "URL_TIMEOUT"]

MAX_URL_BYTES = dataset_panel_sets.MAX_SET_BYTES
MAX_FILE_BYTES = 32 * 1024 * 1024
URL_TIMEOUT = 30


@dataclass
class ResolvedSet:
    """A panel set ready for the page.

    Attributes:
        document: The panel set document (``name``, ``view`` or the older ``panelConfigs``).
        kind: ``"link"``, ``"url"``, ``"file"``, ``"dataset"`` or ``"figure"``.
        label: A sentence part for the log: ``'panel set "Figure 2" from the dataset'``.
        name: The set's own name.
        notes: Things worth a line on stderr (a file that hid a stored set of the same name, a version, ...).
        version: The AnnZarro version that saved the view, when it says.
        panel: The one panel a recipe was made for (``--from``), or None.
        export: The export settings a recipe recorded (``--from``), or an empty dict.
    """

    document: Dict[str, Any]
    kind: str
    label: str
    name: str = ""
    notes: List[str] = field(default_factory=list)
    version: Optional[str] = None
    panel: Optional[str] = None
    export: Dict[str, Any] = field(default_factory=dict)


# --- the dataset's own sets --------------------------------------------------

def list_panel_sets(dataset: str) -> List[Dict[str, Any]]:
    """The panel sets stored in ``dataset``: ``{key, name, default, open, total, problem?, message?}`` each.

    Raises:
        InputError: ``dataset`` is not a dataset AnnZarro can read.
    """
    listing = _listing(dataset)
    return [{"key": s["key"], "name": s.get("name", s["key"]), "default": s["key"] == listing.get("default"),
             "open": s.get("open"), "total": s.get("total"),
             **({"problem": s["problem"], "message": s.get("message", "")} if "problem" in s else {})}
            for s in listing["sets"]]


def _listing(dataset: str) -> Dict[str, Any]:
    if not os.path.exists(str(dataset)):
        raise InputError(f"{dataset}: no such dataset")
    try:
        return dataset_panel_sets.read_listing(str(dataset))
    except dataset_info.InfoError as exc:
        raise InputError(f"{dataset} is not a dataset AnnZarro can read: {exc}") from exc


def _sets_sentence(sets: List[Dict[str, Any]]) -> str:
    if not sets:
        return "This dataset stores no panel sets."
    lines = ["The panel sets in this dataset:"]
    for s in sets:
        lines.append(f'  {s["name"]!r}' + (f' (key {s["key"]!r})' if s["name"] != s["key"] else "")
                     + ("  [default]" if s["default"] else "")
                     + (f'  [unusable: {s["message"]}]' if s.get("problem") else ""))
    return "\n".join(lines)


def _stored(dataset: str, wanted: Optional[str]) -> ResolvedSet:
    """The set of the dataset called ``wanted`` (a key or a name), or its default when ``wanted`` is None."""
    listing = _listing(dataset)
    sets = list_panel_sets(dataset)
    if listing.get("newer") == "major" or listing.get("unreadable"):
        raise InputError(listing.get("note") or "This dataset's panel sets cannot be read.")
    if wanted is None:
        default = listing.get("default")
        if not default:
            raise InputError("This dataset has no default panel set; choose one with --panel-set NAME, a file, "
                             "or a link.\n" + _sets_sentence(sets))
        key = default
    else:
        key = _match(sets, wanted)
    entry = next(s for s in sets if s["key"] == key)
    if entry.get("problem"):
        raise InputError(f'The panel set {entry["name"]!r} cannot be used: {entry.get("message")}')
    try:
        read = dataset_panel_sets.read_set(str(dataset), key)
    except dataset_panel_sets.PanelSetError as exc:
        raise InputError(f"The panel set {entry['name']!r} cannot be read: {exc.message}") from exc
    document = dataset_panel_sets.clean_set(read["set"], key)
    how = "the default of the dataset" if wanted is None else "the dataset"
    return ResolvedSet(document, "dataset", f'panel set "{document.get("name") or key}" from {how}',
                       name=document.get("name") or key,
                       version=(document.get("view") or {}).get("annzarro"))


def _match(sets: List[Dict[str, Any]], wanted: str) -> str:
    """The key of the one set that ``wanted`` names: key, then name, then name ignoring case if unique."""
    for test in (lambda s: s["key"] == wanted, lambda s: s["name"] == wanted,
                 lambda s: s["name"].casefold() == wanted.casefold()):
        hits = [s for s in sets if test(s)]
        if len(hits) == 1:
            return hits[0]["key"]
        if len(hits) > 1:
            raise InputError(f"{wanted!r} names {len(hits)} panel sets of this dataset; use one of their keys:\n"
                             + "\n".join(f'  {s["key"]!r} ({s["name"]!r})' for s in hits))
    raise InputError(f"This dataset has no panel set called {wanted!r} (and no file or address of that name).\n"
                     + _sets_sentence(sets))


# --- a link ------------------------------------------------------------------

_VIEW_QUERY = re.compile(r"[?&]view=")


def _is_link_with_view(spec: str) -> bool:
    if spec.startswith("?") or "#view=" in spec:
        return True
    return bool(re.match(r"^https?://", spec, re.I)) and bool(_VIEW_QUERY.search(spec))


def _focus_from_link(view: Dict[str, Any]) -> Dict[str, Any]:
    """As the page reads a link (static/js/utils/url-history.js focusFromLink): with no focus named, the first one a plot's unlocked column names."""
    held = lambda value: value if isinstance(value, dict) else {}  # what is no object is passed by  # noqa: E731
    constants = dict(held(view.get("constants")))
    for panel, config in held(held(view.get("layout")).get("panelConfigs")).items():
        slots = ("layer", "obsp") if panel.startswith("cell-plot") else ("varp", "layer") if panel.startswith("gene-plot") else None
        for spec in (held(config).get(axis) for axis in ("x", "y", "z", "color")) if slots else ():
            if isinstance(spec, dict) and spec.get("column") and not spec.get("locked"):
                for slot, name in zip(slots, ("focusedGene", "focusedCell")):
                    if spec.get("type") == slot and not constants.get(name):
                        constants[name] = spec["column"]
    return {**view, "constants": constants}


def _from_link(spec: str) -> ResolvedSet:
    try:
        link_dataset, view = view_from_link(spec if "://" in spec else "http://x/" + spec.lstrip("/"))
    except ExportError:
        raise
    except Exception as exc:
        raise InputError(f"The link's view cannot be read: {exc}") from exc
    if isinstance(view, dict):
        view = _focus_from_link(view)
    notes = []
    if link_dataset:
        notes.append(f"The link names the dataset {link_dataset!r}; the dataset you gave is used instead.")
    return ResolvedSet({"name": "link", "view": view}, "link", "panel set from a share link", name="link",
                       notes=notes, version=view.get("annzarro") if isinstance(view, dict) else None)


# --- an address --------------------------------------------------------------

class _OnlyHttps(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise InputError(f"{req.full_url} redirects to {newurl}, which is not an https address; not followed.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _fetch(url: str, timeout: float = URL_TIMEOUT, limit: int = MAX_URL_BYTES) -> Tuple[bytes, str]:
    opener = urllib.request.build_opener(_OnlyHttps)
    opener.addheaders = [("User-Agent", "annzarro-export"), ("Accept", "application/json")]
    try:
        with opener.open(url, timeout=timeout) as response:
            body = response.read(limit + 1)
            kind = response.headers.get("Content-Type", "")
    except InputError:
        raise
    except urllib.error.HTTPError as exc:
        raise InputError(f"{url}: the server answered {exc.code} {exc.reason}") from exc
    except (OSError, ValueError) as exc:
        raise InputError(f"{url}: could not be fetched ({getattr(exc, 'reason', exc)})") from exc
    if len(body) > limit:
        raise InputError(f"{url}: more than {limit // 1024} KB; a panel set is smaller than that.")
    return body, kind


def _from_url(url: str) -> ResolvedSet:
    body, kind = _fetch(url)
    text = body.decode("utf-8", "replace")
    if "html" in kind.lower() or text.lstrip()[:1] == "<":
        raise InputError(f"{url} is a page, not a panel set; copy the share link (with #view=) or download the set.")
    try:
        document = json.loads(text)
    except ValueError as exc:
        raise InputError(f"{url} is not a panel set (JSON): {exc}") from exc
    try:
        cleaned = dataset_panel_sets.clean_set(document)
    except dataset_panel_sets.PanelSetError:
        raise InputError(f"{url} is not a panel set.")
    return ResolvedSet(cleaned, "url", f'panel set "{cleaned.get("name") or url}" from {url}',
                       name=cleaned.get("name") or "", version=(cleaned.get("view") or {}).get("annzarro"))


# --- a file ------------------------------------------------------------------

def _from_file(path: str) -> ResolvedSet:
    target = Path(path).expanduser()
    try:
        size = target.stat().st_size
        if size > MAX_FILE_BYTES:
            raise InputError(f"{path} is {size // 2 ** 20} MB; a panel set is smaller than {MAX_FILE_BYTES // 2 ** 20} MB.")
        text = target.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise InputError(f"{path}: no such file")
    except (OSError, UnicodeDecodeError) as exc:
        raise InputError(f"{path} cannot be read: {exc}") from exc
    try:
        document = json.loads(text)
    except ValueError as exc:
        raise InputError(f"{path} is not a panel set (JSON): {exc}") from exc
    return _from_document(document, str(path), "file")


def _from_document(document: Any, where: str, kind: str, label: Optional[str] = None) -> ResolvedSet:
    panel, export = None, {}
    if isinstance(document, dict) and isinstance(document.get("panel_set"), dict):      # a recipe saved as JSON
        panel, export = document.get("panel"), document.get("export") or {}
        version = document.get("annzarro_version")
        document = document["panel_set"]
    else:
        version = None
    if not isinstance(document, dict) or not (isinstance(document.get("view"), dict)
                                              or isinstance(document.get("panelConfigs"), dict)):
        raise InputError(f"{where} is not a panel set: it has no view and no panels.")
    name = document.get("name") if isinstance(document.get("name"), str) else ""
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    return ResolvedSet(document, kind, label or f'panel set "{name or where}" from {kind} {where}', name=name,
                       version=version or view.get("annzarro"), panel=panel,
                       export=export if isinstance(export, dict) else {})


def _from_figure(path: str) -> ResolvedSet:
    try:
        recipe = read_recipe(path)
    except FileNotFoundError:
        raise InputError(f"{path}: no such file")
    except ExportError as exc:
        raise InputError(str(exc)) from exc
    except (OSError, ValueError) as exc:
        raise InputError(f"{path} cannot be read: {exc}") from exc
    resolved = _from_document(recipe, path, "figure", f"panel set from the recipe in {path}")
    return resolved


# --- the entry point -----------------------------------------------------------

def resolve_panel_set(spec: Any, dataset: str, *, from_figure: Optional[str] = None) -> ResolvedSet:
    """The panel set that ``spec`` names, for ``dataset``.

    Args:
        spec: None (the dataset's default set), a dict (the document itself), or a string as in the module
            docstring.
        dataset: The dataset the figures are drawn from; stored sets are read from it.
        from_figure: A PNG or SVG exported by ``annzarro export``; its recipe is the set (the fifth source).

    Raises:
        InputError: The set cannot be found or read. Raised before any browser is started.
    """
    if from_figure:
        return _from_figure(from_figure)
    if spec is None:
        return _stored(dataset, None)
    if isinstance(spec, dict):
        return _from_document(spec, "the document given", "file", 'panel set "%s" given as a document'
                              % (spec.get("name") or "unnamed"))
    if not isinstance(spec, (str, os.PathLike)):
        raise InputError("--panel-set takes a name, a file, an address or a share link.")
    text = os.fspath(spec)
    if text.startswith("file:") and not text.startswith("file://"):
        return _from_file(text[len("file:"):])
    if text.startswith("dataset:"):
        return _stored(dataset, text[len("dataset:"):])
    if _is_link_with_view(text):
        return _from_link(text)
    if re.match(r"^https?://", text, re.I):
        return _from_url(text)
    if os.path.isfile(os.path.expanduser(text)):
        resolved = _from_file(text)
        try:
            if any(_matches(s, text) for s in list_panel_sets(dataset)):
                resolved.notes.append(f'"{text}" is also the name of a set in the dataset; the file is used '
                                      f'(write dataset:{text} for the stored set).')
        except InputError:
            pass
        return resolved
    if os.path.isdir(os.path.expanduser(text)) or os.sep in text or text.lower().endswith(".json"):
        # looks like a path, and is not there: say that, not "no set of that name"
        try:
            return _stored(dataset, text)
        except InputError as exc:
            raise InputError(f"{text}: no such file, and {exc}") from exc
    return _stored(dataset, text)


def _matches(entry: Dict[str, Any], wanted: str) -> bool:
    return wanted in (entry["key"], entry["name"])
