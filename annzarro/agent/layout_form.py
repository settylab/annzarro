"""The layout's normal form, as ``static/js/utils/layout-tree.js`` defines it (``normaliseLayout``, ``savedLayout``,
``viewVersion``): splits of two or more children, no split inside one of its own direction, no stacked split as a row.

A second reader of the same rules, so ``panel-sets check`` can say a hierarchy is not in normal form and ``--write`` can
write it in normal form without a browser. A shared vector file (annzarro/tests/data/layout_normal_form_vectors.json,
written by a Node test from the JS functions) holds the two together.
"""
from __future__ import annotations

import copy
import json
import math
from typing import Any, Dict, List, Optional

EPSILON = 1e-6


def _pane_at(split: Dict[str, Any], i: int) -> Optional[Dict[str, Any]]:
    panes = split.get("panes")
    return panes[i] if isinstance(panes, list) and i < len(panes) and isinstance(panes[i], dict) else None


def _share(split: Dict[str, Any], i: int) -> float:
    """The share of child ``i`` in percent: its pane's, else an equal share (``shareOf`` in layout-tree.js)."""
    pane = _pane_at(split, i)
    value = pane.get("percentage") if pane else None
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return float(value)
    return 100.0 / max(1, len(split.get("children") or []))


def _pane(split: Dict[str, Any], i: int) -> Dict[str, Any]:
    out: Dict[str, Any] = {"percentage": _share(split, i)}
    mine = _pane_at(split, i)
    if mine and "controlsVisible" in mine:
        out["controlsVisible"] = mine["controlsVisible"]
    return out


def _norm(node: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(node, dict):
        return None
    if node.get("type") != "split":
        leaf = dict(node)
        leaf.pop("height", None)
        return leaf
    kids: List[Dict[str, Any]] = []
    for i, child in enumerate(node.get("children") or []):
        n = _norm(child)
        if not n:
            continue
        pane = _pane(node, i)
        if n.get("type") == "split" and n.get("direction") == node.get("direction"):
            total = sum(p["percentage"] for p in n["panes"]) or 100.0
            for j, grand in enumerate(n["children"]):
                inner = {"percentage": pane["percentage"] * n["panes"][j]["percentage"] / total}
                if "controlsVisible" in n["panes"][j]:
                    inner["controlsVisible"] = n["panes"][j]["controlsVisible"]
                kids.append({"node": grand, "pane": inner})
        else:
            kids.append({"node": n, "pane": pane})
    if not kids:
        return None
    if len(kids) == 1:
        return kids[0]["node"]
    total = sum(k["pane"]["percentage"] for k in kids)
    scale = abs(total - 100.0) > EPSILON
    panes = [({**k["pane"], "percentage": k["pane"]["percentage"] * 100.0 / total} if scale else k["pane"]) for k in kids]
    return {"type": "split", "direction": node.get("direction"), "children": [k["node"] for k in kids], "panes": panes}


def normalise_layout(hierarchy: Any) -> List[Dict[str, Any]]:
    """The hierarchy in normal form (pure and idempotent; a final top-level chooser stays last)."""
    out: List[Dict[str, Any]] = []
    for top in hierarchy if isinstance(hierarchy, list) else []:
        n = _norm(top)
        if not n:
            continue
        height = top.get("height") if isinstance(top, dict) else None
        has_height = isinstance(height, (int, float)) and not isinstance(height, bool) and height > 0
        if n.get("type") == "split" and n.get("direction") == "vertical":
            for i, row in enumerate(n["children"]):
                placed = dict(row)
                if has_height:
                    placed["height"] = int(math.floor(height * n["panes"][i]["percentage"] / 100.0 + 0.5))   # Math.round
                out.append(placed)
        else:
            if has_height:
                n["height"] = height
            out.append(n)
    return out


def saved_layout(hierarchy: Any) -> List[Dict[str, Any]]:
    """The form a layout is saved, shared and loaded in: normal form, no chooser row but a final one."""
    rows = normalise_layout(hierarchy)
    last_is_chooser = bool(rows) and rows[-1].get("type") == "selector"
    return [n for i, n in enumerate(rows) if n.get("type") != "selector" or (last_is_chooser and i == len(rows) - 1)]


def view_version(hierarchy: Any) -> int:
    """2 only when some split has more than two children (0.8.4 reads everything else)."""
    def wide(node: Any) -> bool:
        if not isinstance(node, dict) or node.get("type") != "split":
            return False
        kids = node.get("children") or []
        return len(kids) > 2 or any(wide(k) for k in kids)
    return 2 if any(wide(n) for n in (hierarchy if isinstance(hierarchy, list) else [])) else 1


def _arrangement(hierarchy: Any) -> str:
    """The arrangement as text: row heights, pane shares and controls left out (``arrangementKey``)."""
    def drop(value: Any) -> Any:
        if isinstance(value, dict):
            return {k: drop(v) for k, v in value.items() if k not in ("height", "panes", "controlsVisible")}
        if isinstance(value, list):
            return [drop(v) for v in value]
        return value
    return json.dumps(drop(hierarchy), sort_keys=True)


def is_normal_form(hierarchy: Any) -> bool:
    """Whether the hierarchy is its own saved form (the arrangement; row heights and pane shares are not compared)."""
    if not isinstance(hierarchy, list):
        return False
    return _arrangement(saved_layout(copy.deepcopy(hierarchy))) == _arrangement(hierarchy)


def tile_ids(hierarchy: Any) -> List[str]:
    """The ids of the tiles of a layout hierarchy (a tile is a node of type ``tile`` with a string ``id``): depth first, in layout order,
    a node before its children. Anything that is not a list, a dict or a tile is passed over; the one walk of the tiles."""
    found: List[str] = []

    def walk(nodes: Any) -> None:
        for node in nodes if isinstance(nodes, list) else []:
            if isinstance(node, dict):
                if node.get("type") == "tile" and isinstance(node.get("id"), str):
                    found.append(node["id"])
                walk(node.get("children"))
    walk(hierarchy)
    return found
