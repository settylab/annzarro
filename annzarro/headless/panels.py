"""Which panels of a panel set an export draws, and which files it writes.

All of this is decided in Python from the panel set document, **before** a browser or a server is started, so a
wrong name or a clash with an existing file is an input error (exit 2) that leaves nothing behind.

Panels that draw a Plotly graph can be exported: Cell Plot, Gene Plot, Cell-Gene Plot and Cell Count Plot. Tables,
Gene Set Analysis, Gene Signature and Cell Grouping have no image export in the app and get none here.
"""

from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Union

from annzarro.headless.errors import InputError

__all__ = ["EXPORTABLE_TYPES", "FORMATS", "PanelInfo", "ExportOptions", "list_panels", "select_panels", "parse_formats",
           "slug", "plan_outputs", "panel_type", "panels_sentence", "MAX_PIXELS"]

EXPORTABLE_TYPES = ("cell-plot", "gene-plot", "cell-gene", "cell-count")
#: File extension of each format (the app writes JPEG as ``.jpg``).
FORMATS = {"png": "png", "svg": "svg", "jpeg": "jpg", "webp": "webp"}
_FORMAT_ALIASES = {"jpg": "jpeg"}
#: ``MAX_TEXTURE_SIZE`` of SwiftShader: a side of the drawing, in pixels, above this cannot be made.
MAX_PIXELS = 8192
_RESERVED = {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)}


@dataclass(frozen=True)
class PanelInfo:
    """One panel of a set: ``id`` (the tile id), ``type``, its own ``title`` (empty when it has none), whether it is
    ``open`` in the saved layout, and whether it can be ``exportable`` as an image."""

    id: str
    type: str
    title: str
    open: bool
    exportable: bool
    uses: Tuple[str, ...] = ()

    def as_dict(self) -> Dict[str, Any]:
        return {"id": self.id, "type": self.type, "title": self.title, "open": self.open, "exportable": self.exportable,
                "uses": list(self.uses)}


def panel_type(tile_id: str) -> str:
    """``cell-plot`` from ``cell-plot-3`` (as ``panelTypeFromTileId`` in the app)."""
    return "-".join(str(tile_id).split("-")[:-1])


def _tile_ids(hierarchy: Any) -> List[str]:
    """Tile ids of a layout's hierarchy in document order, without recursion."""
    out: List[str] = []
    work = list(reversed(hierarchy)) if isinstance(hierarchy, list) else []
    while work:
        node = work.pop()
        if not isinstance(node, dict):
            continue
        if node.get("type") == "tile" and isinstance(node.get("id"), str) and node["id"]:
            out.append(node["id"])
        elif node.get("type") == "split" and isinstance(node.get("children"), list):
            work.extend(reversed(node["children"]))
    return out


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


#: Keys whose values name the panel itself or only label it; a remembered earlier source is not a use either.
_NOT_REFERENCES = ("id", "title", "history")


def _names_in(value: Any, ids: set, found: List[str]) -> None:
    """Strings in a configuration that are the id of a panel of the set, in the order they are met, without recursion."""
    stack = [value]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            stack.extend(v for k, v in reversed(list(node.items())) if k not in _NOT_REFERENCES)
        elif isinstance(node, list):
            stack.extend(reversed(node))
        elif isinstance(node, str) and node in ids and node not in found:
            found.append(node)


def _uses(configs: Dict[str, Any], all_ids: Sequence[str], plot_ids: Sequence[str]) -> Dict[str, Tuple[str, ...]]:
    """What each plot reads from other panels of the set (a table's filter, a grouping or signature it names), from the
    saved configurations alone. A string equal to another panel's id counts: it is how every reference is saved. The page
    reports the same from its own reference graph (``--json``); a test holds the two equal on the test sets."""
    ids = set(all_ids)
    out: Dict[str, Tuple[str, ...]] = {}
    for pid in plot_ids:
        found: List[str] = []
        _names_in(configs.get(pid), ids - {pid}, found)
        out[pid] = tuple(found)
    return out


def list_panels(document: Dict[str, Any]) -> List[PanelInfo]:
    """The panels of a panel set document: open ones in layout order, then closed ones.

    Reads both shapes: ``view.layout`` (``hierarchy`` and ``panelConfigs``), and the older top-level ``panelConfigs``
    of a set saved before v0.4.0 (``type``, ``title`` and ``config.active``). The selection tile is not a panel.
    """
    view = document.get("view") if isinstance(document, dict) else None
    layout = view.get("layout") if isinstance(view, dict) else None
    panels: List[PanelInfo] = []
    if isinstance(layout, dict):
        configs = layout.get("panelConfigs") if isinstance(layout.get("panelConfigs"), dict) else {}
        opened = _tile_ids(layout.get("hierarchy"))
        ordered = list(dict.fromkeys(opened + [i for i in configs if isinstance(i, str)]))
        used = _uses(configs, ordered, [t for t in ordered if panel_type(t) in EXPORTABLE_TYPES])
        for tile in ordered:
            config = configs.get(tile) if isinstance(configs.get(tile), dict) else {}
            kind = panel_type(tile)
            panels.append(PanelInfo(tile, kind, _text(config.get("title")), tile in opened, kind in EXPORTABLE_TYPES,
                                    used.get(tile, ())))
        return panels
    legacy = document.get("panelConfigs") if isinstance(document, dict) else None
    if isinstance(legacy, dict):
        inner = {t: (e.get("config") if isinstance(e, dict) and isinstance(e.get("config"), dict) else {})
                 for t, e in legacy.items() if isinstance(t, str)}
        used = _uses(inner, list(inner), [t for t, e in legacy.items() if isinstance(e, dict)
                                          and (_text(e.get("type")) or panel_type(t)) in EXPORTABLE_TYPES])
        for tile, entry in legacy.items():
            if not isinstance(entry, dict) or entry.get("isSelectionTile") or not isinstance(tile, str):
                continue
            kind = _text(entry.get("type")) or panel_type(tile)
            config = entry.get("config") if isinstance(entry.get("config"), dict) else {}
            title = _text(entry.get("title")) or _text(config.get("title"))
            panels.append(PanelInfo(tile, kind, "" if title == tile else title,
                                    config.get("active") is not False, kind in EXPORTABLE_TYPES, used.get(tile, ())))
    return sorted(panels, key=lambda p: not p.open)         # stable: open first, saved order within each


def panels_sentence(panels: Sequence[PanelInfo]) -> str:
    """What ``--list`` prints for the panels of a set."""
    if not panels:
        return "This panel set has no panels."
    lines = []
    for p in panels:
        label = f'  {p.id:<16} {p.type:<11} {"open" if p.open else "closed":<7}' + (f' "{p.title}"' if p.title else "")
        if p.uses:
            label += "  uses " + ", ".join(p.uses)
        if not p.exportable:
            label += "  (no image export)"
        lines.append(label.rstrip())
    return "\n".join(lines)


# --- choosing ---------------------------------------------------------------------

Selector = Union[None, str, Iterable[str]]


def _words(selector: Selector) -> List[str]:
    if selector is None:
        return ["open"]
    parts = [selector] if isinstance(selector, str) else list(selector)
    words = [w.strip() for part in parts for w in str(part).split(",") if w.strip()]
    return words or ["open"]


def _matches(panel: PanelInfo, word: str) -> bool:
    if word == panel.id or (panel.title and word.casefold() == panel.title.casefold()):
        return True
    if any(c in word for c in "*?["):
        pattern = word.casefold()
        return fnmatch.fnmatchcase(panel.id.casefold(), pattern) or bool(panel.title) and fnmatch.fnmatchcase(
            panel.title.casefold(), pattern)
    return False


def select_panels(panels: Sequence[PanelInfo], selector: Selector = None) -> Tuple[List[PanelInfo], List[Dict[str, str]]]:
    """The panels to export and the ones left out with a reason.

    Args:
        panels: From :func:`list_panels`.
        selector: ``open`` (the default), ``all`` (also closed panels), or tile ids and titles, ``*`` and ``?``
            globs allowed; one string with commas, or several.

    Returns:
        ``(selected, skipped)``. ``selected`` is in the set's order; ``skipped`` is ``{"panel", "reason"}`` for
        the panels of ``open`` or ``all`` that cannot be exported (tables and the like).

    Raises:
        InputError: A name matches no panel, or only panels that cannot be exported (the message lists the panels).
    """
    words = _words(selector)
    chosen: Dict[str, PanelInfo] = {}
    skipped: Dict[str, str] = {}
    for word in words:
        if word in ("open", "all"):
            for p in panels:
                if word == "open" and not p.open:
                    continue
                if p.exportable:
                    chosen[p.id] = p
                else:
                    skipped[p.id] = f"a {p.type or 'panel'} has no image export"
            continue
        hits = [p for p in panels if _matches(p, word)]
        usable = [p for p in hits if p.exportable]
        if not usable:
            why = ("matches only panels that have no image export: " + ", ".join(p.id for p in hits)) if hits \
                else "matches no panel"
            raise InputError(f"--panels {word!r} {why}.\n" + panels_sentence(panels))
        for p in usable:
            chosen[p.id] = p
    selected = [p for p in panels if p.id in chosen]
    for p in selected:
        skipped.pop(p.id, None)
    return selected, [{"panel": k, "reason": v} for k, v in skipped.items()]


# --- formats, sizes ---------------------------------------------------------------

def parse_formats(value: Union[None, str, Iterable[str]], default: str = "png") -> List[str]:
    """``["png", "svg"]`` from ``"png,svg"`` (or a list); ``jpg`` is ``jpeg``; the default is PNG."""
    parts = [value] if isinstance(value, str) else list(value or [])
    names = [n.strip().lower().lstrip(".") for part in parts for n in str(part).split(",") if n.strip()]
    out: List[str] = []
    for name in names or [default]:
        name = _FORMAT_ALIASES.get(name, name)
        if name not in FORMATS:
            raise InputError(f"--format {name!r}: choose from {', '.join(FORMATS)}.")
        if name not in out:
            out.append(name)
    return out


@dataclass(frozen=True)
class ExportOptions:
    """Overrides of the panel's own Export settings, for every selected panel; ``None`` keeps the panel's own."""

    width: Optional[int] = None
    height: Optional[int] = None
    scale: Optional[float] = None
    background: Optional[str] = None       # "transparent" or "opaque"

    def __post_init__(self) -> None:
        for name in ("width", "height"):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or not isinstance(value, int) or value < 16):
                raise InputError(f"--{name} takes a whole number of pixels, 16 or more, not {value!r}.")
        if self.scale is not None and (isinstance(self.scale, bool) or not isinstance(self.scale, (int, float))
                                       or not 0.25 <= self.scale <= 8):
            raise InputError(f"--scale takes a number from 0.25 to 8, not {self.scale!r}.")
        if self.background not in (None, "transparent", "opaque"):
            raise InputError(f"--background takes transparent or opaque, not {self.background!r}.")
        scale = self.scale or 1
        for name, value in (("width", self.width), ("height", self.height)):
            if value is not None and value * scale > MAX_PIXELS:
                raise InputError(f"--{name} {value} x --scale {scale:g} = {value * scale:g} pixels is more than the "
                                 f"{MAX_PIXELS} the drawing context allows; lower one of them.")

    def as_page(self) -> Dict[str, Any]:
        """The overrides as ``annzarroHeadless.exportPanel`` takes them (only those that are set)."""
        out: Dict[str, Any] = {}
        for name in ("width", "height", "scale"):
            if getattr(self, name) is not None:
                out[name] = getattr(self, name)
        if self.background is not None:
            out["transparent"] = self.background == "transparent"
        return out


# --- files ------------------------------------------------------------------------

def slug(text: str, limit: int = 60) -> str:
    """ASCII letters, digits, ``-`` and ``_`` only; never a separator, a leading dot or a Windows reserved name."""
    out = re.sub(r"[^A-Za-z0-9_-]+", "-", text or "").strip("-_")[:limit].strip("-_")
    if out.upper() in _RESERVED:
        out = "_" + out
    return out


def _stem(panel: PanelInfo) -> str:
    ident = slug(panel.id) or "panel"
    title = slug(panel.title) if panel.title and panel.title != panel.id else ""
    return f"{ident}_{title}" if title and title.lower() != ident.lower() else ident


_IMAGE_SUFFIXES = {".png": "png", ".svg": "svg", ".jpg": "jpeg", ".jpeg": "jpeg", ".webp": "webp"}


def plan_outputs(selected: Sequence[PanelInfo], formats: Sequence[str], out: Union[str, Path, None] = ".",
                 *, no_clobber: bool = False, formats_given: bool = False) -> List[Tuple[PanelInfo, str, Path]]:
    """``(panel, format, path)`` for every file to write, decided before anything is drawn.

    ``out`` is a directory (default ``.``): files are ``<id>.<ext>`` or ``<id>_<title>.<ext>`` when the panel has a
    title of its own. Or a file name ending in an image extension: its extension sets the format, and with several
    panels each is ``<stem>-<id>.<ext>``. Two panels never share a file name.

    Raises:
        InputError: ``out`` conflicts with ``--format``, or ``no_clobber`` and a file exists.
    """
    target = Path(out if out not in (None, "") else ".").expanduser()
    suffix = target.suffix.lower()
    files: List[Tuple[PanelInfo, str, Path]] = []
    if suffix in _IMAGE_SUFFIXES and not target.is_dir():
        fmt = _IMAGE_SUFFIXES[suffix]
        if formats_given and list(formats) != [fmt]:
            raise InputError(f"--out {target.name} is a {fmt.upper()} file name but --format asks for "
                             f"{', '.join(formats)}; give a directory to write several formats.")
        for panel in selected:
            path = target if len(selected) == 1 else target.with_name(f"{target.stem}-{slug(panel.id) or 'panel'}{target.suffix}")
            files.append((panel, fmt, path))
    else:
        used: Dict[str, int] = {}
        for panel in selected:
            stem = _stem(panel)
            used[stem.lower()] = used.get(stem.lower(), 0) + 1
            if used[stem.lower()] > 1:
                stem = f"{stem}-{used[stem.lower()]}"
            for fmt in formats:
                files.append((panel, fmt, target / f"{stem}.{FORMATS[fmt]}"))
    if no_clobber:
        existing = [str(p) for _, _, p in files if p.exists()]
        if existing:
            raise InputError("--no-clobber: these files exist already:\n  " + "\n  ".join(existing))
    return files
