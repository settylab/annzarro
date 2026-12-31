"""The filter and the search of the tables on the user's page, and which panels follow them: what a set changes of them, and whether its agent was
handed the view with them as they are now. A digest of each is kept with the user's views (:mod:`.views`); the page sends the settings themselves
with an accept without a press, they are compared here and let go. Two forms that may differ do differ: a needless question does no harm.
"""
from __future__ import annotations

import hashlib
import json

from . import set_conditions

#: how the search box reads its text, with what an absent key means
READS = {"searchRegex": False, "searchSmart": True, "searchCaseInsensitive": True}
#: the settings of a table the page sends
SETTINGS = ("searchBuilderConfig", "searchText", "columns", "methods", *READS)
PARTS = ("filter", "search", "follows")


def _rows(node):
    """A filter without what the page alone writes: a column's heading where its key is there, and the order of keys."""
    if not isinstance(node, dict):
        return node
    if isinstance(node.get("criteria"), list):
        return {**node, "logic": node.get("logic") or "AND", "criteria": [_rows(c) for c in node["criteria"]]}
    return {k: v for k, v in node.items() if k != "data" or not node.get("origData")}


def _parts(config, follows=()) -> dict:
    """``{part: its form}`` of a panel: only the parts it has. What follows counts where there is a filter or a search to follow."""
    config, out = config if isinstance(config, dict) else {}, {}
    rows, text = config.get("searchBuilderConfig"), config.get("searchText")
    if isinstance(rows, dict) and rows.get("criteria"):
        out["filter"] = _rows(rows)
    if text:
        out["search"] = [text, *(config.get(key, default) for key, default in READS.items())]
    if out and follows:
        out["follows"] = sorted(follows, key=str)
    return out


def has_one(config) -> bool:
    return bool(_parts(config))


def _digest(form) -> str:
    return hashlib.sha256(json.dumps(form, sort_keys=True, default=str).encode("utf-8", "surrogatepass")).hexdigest()


def _follows(panel, configs) -> list:
    """The panels that follow ``panel``'s rows, each with whether it leaves out what they leave out."""
    return [[i, bool(c.get("removeNonTableEntries"))] for i, c in configs.items() if isinstance(c, dict) and c.get("tableFilter") == panel]


def sent(panel, configs) -> dict:
    """What the page sends of a table (``static/js/agents/proposal-check.js filtersOnScreen`` makes the same)."""
    return {"config": {k: configs[panel][k] for k in SETTINGS if k in configs[panel]}, "follows": _follows(panel, configs)}


def _configs(document) -> dict:
    """``{panel id: settings}`` of a set or a view; a tile it only names has none."""
    view = document.get("view") if isinstance(document.get("view"), dict) else {}
    layout = view.get("layout") if isinstance(view.get("layout"), dict) else {}
    out, todo = {}, [layout.get("hierarchy")]
    while todo:
        node = todo.pop()
        if isinstance(node, list):
            todo.extend(node)
        elif isinstance(node, dict):
            if isinstance(node.get("id"), str):
                out[node["id"]] = {}
            todo.append(node.get("children"))
    given = layout.get("panelConfigs")
    return {**out, **(given if isinstance(given, dict) else {})}


def digests(configs) -> dict:
    """``{panel id: {part: digest}}`` of the panels that have a filter or a search."""
    found = {i: _parts(c, _follows(i, configs)) for i, c in configs.items()}
    return {i: {part: _digest(form) for part, form in parts.items()} for i, parts in found.items() if parts}


def of_document(document) -> dict:
    return digests(_configs(document))


def _columns(config) -> set:
    """What the columns hold and are computed by, without their titles."""
    columns, methods = config.get("columns"), config.get("methods")
    held = [{k: v for k, v in c.items() if k != "name" and v not in (None, "")} for c in columns if isinstance(c, dict)] if isinstance(columns, list) else []
    return {json.dumps([c, methods or {}], sort_keys=True, default=str) for c in [*held, {}]}


def _on_screen(given) -> dict:
    one = given if isinstance(given, dict) else {}
    follows = one.get("follows") if isinstance(one.get("follows"), list) else []
    return {"config": one.get("config") if isinstance(one.get("config"), dict) else {}, "follows": follows, "closed": one.get("closed") is True}


def changes(on_screen, document) -> list:
    """What opening ``document`` changes of the filters ``on_screen`` (``{panel id: {"config", "follows", "closed"}}``), one row for each table:
    ``filter`` and ``search`` as ``[words before, words after]`` or None where they stay, and ``takes``: the parts that were there and do not stay."""
    will, out = _configs(document), []
    was = {i: _on_screen(one) for i, one in on_screen.items()}
    for panel in [*was, *(i for i in will if i not in was)]:
        old = was.get(panel, _on_screen(None))
        stays = panel not in will and old["closed"]          # a closed table the set does not name stays as it is; a panel that followed it may not
        now = will.get(panel) if isinstance(will.get(panel), dict) else {}
        before, after = _parts(old["config"]), _parts(now)
        lost, columns = _columns(old["config"]) - _columns(now), _columns(old["config"]) != _columns(now)
        moved = [] if stays else [part for part, other in (("filter", bool(lost)), ("search", columns)) if before.get(part) != after.get(part) or part in before and other]
        # a panel the set does not hold closes, or stays closed: it is named as closed, and shows nothing else
        kept = _follows(panel, will)
        let_go = before and [f for f in old["follows"] if isinstance(f, list) and f and f[0] in will and f not in kept]
        takes = [part for part in moved if part in before] + (["follows"] if let_go else [])
        if moved or takes:
            words = [set_conditions.of_table(old["config"], now), set_conditions.of_table(now, old["config"])]
            out.append({"panel": panel, **{part: [w[part] for w in words] if part in moved else None for part in ("filter", "search")}, "takes": takes})
    return out


def unseen(on_screen, changed, seen) -> list:
    """The tables of ``changed`` that lose a part whose digest is not the one ``seen``."""
    out = []
    for one in changed:
        given = _on_screen(on_screen.get(one["panel"]))
        now = {part: _digest(form) for part, form in _parts(given["config"], given["follows"]).items()}
        if any(now.get(part) != (seen.get(one["panel"]) or {}).get(part) for part in one["takes"]):
            out.append(one["panel"])
    return out
