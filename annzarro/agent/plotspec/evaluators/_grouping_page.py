"""What the page makes of a grouping that a plot reads as an axis: the groups in the grouping's display order, and the groups it has turned off.

The page attaches both to the axis of a Count plot whose input is a grouping (``groupSources().orderOf``, ``utils/grouping-order.js``
``groupingOrder`` and ``utils/group-visible.js``): ``order``, the ids (``g:<key>``) of every group in display order, the empty ones the
grouping knows included, and ``off``, the ids of the groups the grouping's stored ``visible`` turns off. Both are stored configuration,
so they change the numbers: a group that is off is no bar, and a count of it leaves every other count.

This is a port of the part of ``groupingOrder`` that a plain grouping needs, held to the page by ``test_grouping_page.py`` (the vectors the
page's own function wrote, ``annzarro/tests/data/grouping_page_vectors.json``). What the port does not model it refuses (``needs_page``),
never guesses: a rule by name (the page's collator), a manual order (anchors) or a legacy list of keys, a factor's own order rule, a
grouping nested in this one (its off levels and order reach this one's groups), and a stored entry or label that names a group the
data lacks (it adds an empty group the port would have to place).
"""
import json

from annzarro.agent.plotspec import requests as rq

_SMALL = "@small"
_TAIL = ("@other", "@na", _SMALL)
_STATE = "_grouping_page"


def refused(reason, message=None, limit=None):
    """``evaluate.Refused`` (imported late: ``evaluate`` imports the evaluators)."""
    from annzarro.agent.plotspec.evaluate import Refused
    return Refused(reason, message, limit)


def key_text(key):
    """The page's ``keyText``: the canonical JSON of a group key (``JSON.stringify`` of an array of strings)."""
    return json.dumps(list(key), separators=(",", ":"), ensure_ascii=False)


def level_id(key):
    """The id of a group as a level of another grouping's axis (``groupLevelId``)."""
    return f"g:{key_text(key)}"


def _is_tail_id(level):
    if level in _TAIL:
        return True
    if isinstance(level, str) and level.startswith("g:"):
        try:
            key = json.loads(level[2:])
        except ValueError:
            return False
        return isinstance(key, list) and bool(key) and all(_is_tail_id(k) for k in key)
    return False


def own_off(visible):
    """The page's ``ownOffOf`` over a NORMALISED ``visible`` (``{mode, keys}`` or none): ``key -> bool``, the group is off (the collected small group never is)."""
    if not visible:
        return lambda key: False
    named = {key_text(k) for k in visible["keys"]}
    only = visible["mode"] == "only"
    return lambda key: list(key) != [_SMALL] and ((key_text(key) not in named) if only else (key_text(key) in named))


def _unsupported(what):
    return refused("needs_page", f"The display order of a grouping with {what} is the page's.")


def _check_supported(config, keys_of_groups, infos):
    parts = config.get("partitionings") or []
    if any((p.get("source") or {}).get("type") == rq._GROUP for p in parts):
        raise _unsupported("a grouping inside it")
    order = config.get("order")
    if isinstance(order, dict):
        if isinstance(order.get("keys"), list):
            raise _unsupported("a stored list of keys as its order")
        if order.get("mode") == "manual" and order.get("anchors"):
            raise _unsupported("a manual order")
        if order.get("by") == "name":
            raise _unsupported("an order by name (the page's collator)")
    for p in parts:
        if p.get("order") and not p.get("binning"):
            raise _unsupported("an order rule on a factor")
    if len(parts) == 1:
        p = parts[0]
        named = list((p.get("labels") or {})) + list(((p.get("colors") or {}).get("overrides") or {}))
        if any(level not in set(infos[0]["ids"]) for level in named):
            raise _unsupported("a name or colour for a level the data lacks")
    for entry in config.get("groupOverrides") or []:
        if isinstance(entry, dict) and isinstance(entry.get("key"), list) and key_text(entry["key"]) not in keys_of_groups:
            raise _unsupported("an entry for a group the data lacks")


def _default_ranks(infos):
    """For each factor, ``{level id: place}``: its levels as the engine lists them, the reserved ones last (``factorLevelOrder`` with no rule)."""
    out = []
    for info in infos:
        ids = list(info["ids"])
        plain = [i for i in ids if not _is_tail_id(i)]
        tail = [i for i in ids if _is_tail_id(i)]
        out.append({level: k for k, level in enumerate(plain + tail)})
    return out


def _page_order(config, groups, infos):
    """The page's ``groupingOrder`` for a plain grouping: ``(all, off)``, every group in display order as ``{key, index, n}`` and the keys that are off."""
    keys = {key_text(g["key"]) for g in groups}
    _check_supported(config, keys, infos)
    ranks = _default_ranks(infos)
    rank_of = lambda i, level: ranks[i].get(level, float("inf"))            # noqa: E731

    def compare(a, b):
        for i in range(len(infos)):
            d = rank_of(i, a["key"][i]) - rank_of(i, b["key"][i])
            if d != 0:
                return -1 if d < 0 else 1
        return 0

    real = [{"key": list(g["key"]), "index": k, "n": int(g.get("n") or 0)} for k, g in enumerate(groups)]
    bodies = [g for g in real if g["key"] != [_SMALL]]
    small = [g for g in real if g["key"] == [_SMALL]]
    empties = []
    if len(infos) == 1:
        for level, n in zip(infos[0]["ids"], infos[0]["counts"]):
            key = [level]
            if not n and key_text(key) not in keys and not _is_tail_id(level):
                empties.append({"key": key, "index": -1, "n": 0})
    from functools import cmp_to_key
    empties.sort(key=cmp_to_key(compare))
    merged, r, e = [], 0, 0
    while r < len(bodies) or e < len(empties):
        if e >= len(empties) or (r < len(bodies) and compare(bodies[r], empties[e]) <= 0):
            merged.append(bodies[r])
            r += 1
        else:
            merged.append(empties[e])
            e += 1
    spot = {key_text(g["key"]): k for k, g in enumerate(merged)}
    order = config.get("order") if isinstance(config.get("order"), dict) else {}
    by, reverse = order.get("by"), order.get("reverse") is True
    if by == "size":
        cells = sorted((g for g in merged if g["index"] >= 0), key=lambda g: ((g["n"] if reverse else -g["n"]), spot[key_text(g["key"])]))
        sequence = cells + [g for g in merged if g["index"] < 0]
    elif reverse:
        sequence = merged[::-1]
    else:
        sequence = merged
    every = sequence + small
    is_off = own_off(config.get("visible"))
    return every, [key_text(g["key"]) for g in every if is_off(g["key"])]


def page_of(config, groups, partitionings):
    """``_page_of`` over a RAW stored grouping: it is read as the page reads it first (``_normalize``)."""
    from annzarro.agent.plotspec.evaluators import _normalize as nm
    return _page_of(nm.page_reading(nm.normalize_grouping(config)), groups, partitionings)


def _page_of(config, groups, partitionings):
    """The page's order and off levels of the NORMALISED grouping ``config`` whose reply holds ``groups`` (``{key, n}``) and ``partitionings`` (``levels`` as ``{id, n}``).

    Returns ``{"order": [level ids], "off": [level ids], "groups": [reply index at each place]}``; raises ``Refused`` (``needs_page``) outside the port.
    """
    infos = [{"ids": [lv["id"] for lv in (part.get("levels") or [])], "counts": [int(lv.get("n") or 0) for lv in (part.get("levels") or [])]}
             for part in partitionings]
    every, off = _page_order(config, groups, infos)
    return {"order": [level_id(g["key"]) for g in every], "off": [level_id(g["key"]) for g in every if key_text(g["key"]) in off],
            "groups": [g["index"] for g in every if g["index"] >= 0]}


def page_grouping(ctx, panel):
    """What the page attaches to an axis that is the grouping ``panel``: ``page_of`` over the groups of the cells shown.

    The groups are the product's own reply (``groups.build``'s function); the order and the off levels are the page's.

    Raises:
        Refused: ``input_not_ok`` for a grouping not in the document, ``needs_page`` for a stored order or entry this port does not model.
    """
    cache = ctx.__dict__.setdefault(_STATE, {})
    if panel not in cache:
        from annzarro.agent.plotspec.evaluators import groups as G
        config = ctx.config(panel)
        if not config or "partitionings" not in config:
            raise refused("input_not_ok", f"The grouping {panel} is not in the document.")
        result = G._grouping_of(ctx, config, G._shown_rows(ctx))
        cache[panel] = _page_of(config, result.groups, result.partitionings)
    return cache[panel]
