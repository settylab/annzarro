"""The stored configuration of a panel as the page reads it: the page's normalisers, ported once, run before any evaluator reads it.

The page normalises a stored configuration before it draws (``normalizeGrouping`` in ``static/js/utils/cell-grouping.js``, ``normalizeCellGene``
in ``static/js/panels/cell-gene/sections.js``), so a form it repairs, moves or drops (an 0.8.2 group switch, an old statistic id, a ``levels`` list
beside an empty ``ticked``) never reaches a number. ``evaluate.Context.config`` returns ``config_of(panel, stored)``, the one place an evaluator
reads a panel's configuration, so no family reads a raw one.

A panel type with no normaliser here (a count plot, a cell plot, a signature) is returned as stored. A grouping that is no recipe (no
``partitionings``) is returned as stored too: the callers say "not a grouping" for it.

What is ported, from the JavaScript, with the vectors of ``annzarro/tests/js/normalize-vectors.test.mjs`` (``annzarro/tests/data/normalize_vectors.json``):

- ``normalize_grouping``: ``normalizeGrouping``, ``normalizePartitioning``, ``normalizeLevelFields``, ``normalizeBinning`` (the grouping's profile),
  ``normalizeOrder`` / ``normalizeFactorOrder``, ``normalizeVisible``, ``withMigratedOff``, ``normalizeGroupOverrides``, ``normalizeColors``,
  ``normalizeSmall``, ``canonicalStatistic``. ``page_reading`` then applies ``ruleOf``: an order rule the build does not know reads as no rule and no
  reverse.
- ``normalize_cell_gene``: ``normalizeCellGene`` for what the numbers read (``mode``, ``cellAxis`` through ``axisWithLevels``, ``sections`` through
  ``cleanEntry``, ``color``, ``size`` and ``height`` through ``cleanStatistic`` with the statistic aliases, the style fields an old statistic id
  drops, ``view``, ``scale``, ``swap``, ``boxes``, ``cells``). The display fields it only cleans (``camera``, ``labels3d``, ``box``, ``dotSizes``, ...)
  are left as stored.

A recipe of a newer version is the page's to read: it is refused (``newer_version``).
"""
import json
import math
import re

_MISSING = object()

STATISTIC_IDS = ("zscore_mean", "mean", "mean_vs_rest", "fraction_of_cells", "mean_expressing", "sum", "sd", "count")
STATISTIC_ALIASES = {"pct_expressing": "fraction_of_cells"}
GROUP_AXIS = "cell-group"
GROUPING_VERSION = 1
SMALL_KEY = "@small"
_DEFAULT_SMALL = {"threshold": 10, "mode": "keep"}
_SMALL_MODES = ("keep", "collect", "hide")
_DEFAULT_SEPARATOR = " | "
_SOURCE_FIELDS = ("type", "key", "column", "layer")
_PARTITIONING_FIELDS = ("source", "levels", "unticked", "ticked", "fixed", "rest", "labels", "binning", "colors")
_GROUPING_FIELDS = ("version", "partitionings", "separator", "small", "offered", "layers", "detect_above", "clip", "colors", "groupOverrides", "order",
                    "visible")
_OVERRIDE_FIELDS = ("name", "label", "color", "key", "off", "keep")
_ORDER_FIELDS = ("keys", "by", "reverse", "mode", "anchors")
_KNOWN_RULES = ("size", "name")
_BINNING_METHODS = ("equal_width", "equal_count", "log", "manual", "categories")
_DEFAULT_BINS = {"equal_count": 4, "equal_width": 10, "log": 10}
_DERIVED = ("equal_count", "equal_width", "log")
_BINS_MIN, _BINS_MAX = 2, 1000
_BINNING_KNOWN = ("method", "bins", "thresholds", "zero_bin", "range", "outside", "edges_from", "edges_within")
_MODES = ("dots", "heatmap", "box", "violin", "swarm")
_SCALINGS = ("none", "var", "group", "z_groups", "z_pooled")
_Z_SCALINGS = ("z_groups", "z_pooled")
_BOXES = ("gene_groups", "group_genes", "gene_cells", "group_cells")
_ROWS = ("genes", "set", "both")
DEFAULT_LAYER = "X"
_DEFAULT_COLOR = {"stat": "mean", "layer": DEFAULT_LAYER}
_DEFAULT_SIZE = {"stat": "fraction_of_cells", "layer": DEFAULT_LAYER}

# uns-palette.js COLOUR, tested on ``s.trim()``; ASCII only, as JavaScript's /i without /u is
_COLOUR = re.compile(r"(#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})|(rgb|hsl)a?\([^)]*\)|[a-z]+)", re.IGNORECASE | re.ASCII)
_JS_SPACE = "\t\n\v\f\r                  　﻿"


def _refused(reason, message):
    from annzarro.agent.plotspec.evaluate import Refused          # imported late: evaluate imports the evaluators
    return Refused(reason, message)


def _is_obj(v):
    return isinstance(v, dict)


def _is_text(v):
    return isinstance(v, str) and v != ""


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _is_int(v):
    return _is_num(v) and (isinstance(v, int) or v.is_integer())


def _unique(items):
    return list(dict.fromkeys(items))


def _limit(name):
    from annzarro.core import cost_limits
    return cost_limits.get(name)


def _unknown(raw, known, into):
    for key in raw:
        if key not in known:
            into[key] = raw[key]
    return into


def is_colour_string(s):
    """``isColourString``: hex, rgb()/hsl() or a CSS name, after the JavaScript ``trim``."""
    return isinstance(s, str) and _COLOUR.fullmatch(s.strip(_JS_SPACE)) is not None


# ------------------------------------------------------------------------------------------------ keys, order, visible (order-schema.js, group-visible.js)

def key_text(key):
    """``keyText``: ``JSON.stringify`` of a group key."""
    return json.dumps(list(key), separators=(",", ":"), ensure_ascii=False)


def valid_key(raw):
    """``validKey``: a non-empty list of non-empty strings (a copy), else None."""
    return list(raw) if isinstance(raw, list) and raw and all(_is_text(i) for i in raw) else None


def _is_small(key):
    return isinstance(key, list) and len(key) == 1 and key[0] == SMALL_KEY


def _normalize_anchor(raw):
    if not _is_obj(raw):
        return None
    key = valid_key(raw.get("key"))
    if not key or _is_small(key):
        return None
    out = {"key": key}
    if "last" in raw:
        if raw["last"] is not True or "after" in raw:
            return None
        out["last"] = True
    elif raw.get("after", _MISSING) is None:
        out["after"] = None
    else:
        after = valid_key(raw.get("after"))
        if not after or _is_small(after) or key_text(after) == key_text(key):
            return None
        out["after"] = after
    if "pin" in raw:
        if raw["pin"] is True:
            out["pin"] = True
        elif raw["pin"] is not False:
            return None
    return out


def _normalize_anchors(raw):
    if not isinstance(raw, list):
        return []
    by_key = {}
    for item in raw:
        anchor = _normalize_anchor(item)
        if anchor is None:
            continue
        text = key_text(anchor["key"])
        by_key.pop(text, None)
        by_key[text] = anchor
    return list(by_key.values())[:_limit("groups")]


def normalize_order(raw, factor=False):
    """``normalizeOrder``: the stored order, or None when it is the default."""
    if not _is_obj(raw):
        return None
    out = {}
    if "keys" in raw and not factor and isinstance(raw["keys"], list):
        seen, keys = set(), []
        for item in raw["keys"]:
            key = valid_key(item)
            if not key or _is_small(key):
                continue
            text = key_text(key)
            if text not in seen:
                seen.add(text)
                keys.append(key)
        keys = keys[:_limit("groups")]
        if keys:
            out["keys"] = keys
    if not out.get("keys"):
        if "by" in raw and _is_text(raw["by"]):
            out["by"] = raw["by"]
        if "reverse" in raw and raw["reverse"] is True:
            out["reverse"] = True
        if ("anchors" in raw or "mode" in raw) and not factor:
            anchors = _normalize_anchors(raw["anchors"]) if "anchors" in raw else []
            if anchors:
                out["anchors"] = anchors
            if raw.get("mode") == "manual" and anchors:
                out["mode"] = "manual"
    _unknown(raw, _ORDER_FIELDS, out)
    return out or None


def normalize_factor_order(raw, binned):
    """``normalizeFactorOrder``: a factor's rule; none at all on a binned factor."""
    out = normalize_order(raw, factor=True)
    return None if out and binned else out


def rule_of(order):
    """``ruleOf``: ``(rule, reverse, known)``; a ``by`` the build does not know reads as no rule and no reverse."""
    if not _is_obj(order) or isinstance(order.get("keys"), list):
        return None, False, True
    known = "by" not in order or order["by"] in _KNOWN_RULES
    return (order["by"] if known and order.get("by") else None), bool(known and order.get("reverse") is True), known


def normalize_visible(raw):
    """``normalizeVisible``: ``{mode, keys}`` with the valid keys (one per key, the first wins, capped), or None (every group on)."""
    if not _is_obj(raw) or raw.get("mode") not in ("except", "only"):
        return None
    seen, keys = set(), []
    for item in raw["keys"] if isinstance(raw.get("keys"), list) else []:
        key = valid_key(item)
        if not key or _is_small(key):
            continue
        text = key_text(key)
        if text not in seen:
            seen.add(text)
            keys.append(key)
    keys = keys[:_limit("groups")]
    if raw["mode"] == "except" and not keys:
        return None
    out = {"mode": raw["mode"], "keys": keys}
    return _unknown(raw, ("mode", "keys"), out)


def with_migrated_off(visible, off_keys):
    """``withMigratedOff``: the groups an 0.8.2 entry turned off join ``visible`` (none stored: an ``except`` list; ``only``: taken out of it)."""
    if not off_keys:
        return visible
    cap = _limit("groups")
    texts = {key_text(k) for k in off_keys}
    if not visible:
        keys, seen = [], set()
        for k in off_keys:
            if key_text(k) not in seen:
                seen.add(key_text(k))
                keys.append(k)
        return {"mode": "except", "keys": keys[:cap]}
    if visible["mode"] == "only":
        return {**visible, "keys": [k for k in visible["keys"] if key_text(k) not in texts]}
    have, keys = {key_text(k) for k in visible["keys"]}, list(visible["keys"])
    for k in off_keys:
        if key_text(k) not in have:
            have.add(key_text(k))
            keys.append(k)
    return {**visible, "keys": keys[:cap]}


# ------------------------------------------------------------------------------------------------ the grouping (cell-grouping.js)

def _normalize_colors(raw, grouping):
    if not _is_obj(raw):
        return None
    out = {}
    if grouping and "by" in raw and raw["by"] != "own":
        if _is_int(raw["by"]) and raw["by"] >= 0:
            out["by"] = raw["by"]
    if "palette" in raw and raw["palette"] != "":
        if isinstance(raw["palette"], str):
            out["palette"] = raw["palette"]
    if not grouping and "start" in raw:
        if _is_int(raw["start"]) and 0 <= raw["start"] < 64 and raw["start"] > 0:
            out["start"] = raw["start"]
    if not grouping and "overrides" in raw and _is_obj(raw["overrides"]):
        kept = {k: v for k, v in raw["overrides"].items() if is_colour_string(v)}
        if kept:
            out["overrides"] = kept
    _unknown(raw, ("by", "palette") if grouping else ("palette", "overrides", "start"), out)
    return out or None


def _normalize_source(raw):
    if not _is_obj(raw) or not _is_text(raw.get("type")) or not _is_text(raw.get("key")):
        return None
    out = {"type": raw["type"], "key": raw["key"]}
    for field in ("column", "layer"):
        if field in raw and isinstance(raw[field], str) and raw[field] != "":
            out[field] = raw[field]
    return _unknown(raw, _SOURCE_FIELDS, out)


def _range_of(raw, method):
    if not isinstance(raw, list) or len(raw) != 2 or any(s is not None and not _is_num(s) for s in raw):
        return None
    lo, hi = raw
    if lo is None and hi is None:
        return None
    if lo is not None and hi is not None and not lo < hi:
        return None
    if method == "log" and lo is not None and lo <= 0:
        return None
    return [lo, hi]


def normalize_binning(raw):
    """``normalizeBinning`` with the grouping's profile (default method equal_count, edges of all cells, no choice of ``outside``)."""
    if raw is None:
        raw = {}
    if not _is_obj(raw):
        return {"method": "equal_count"}
    method = raw.get("method", "equal_count")
    if method not in _BINNING_METHODS:
        method = "equal_count"
    out = {"method": method}
    if method in _DEFAULT_BINS and "bins" in raw:
        if _is_int(raw["bins"]) and _BINS_MIN <= raw["bins"] <= _BINS_MAX and raw["bins"] != _DEFAULT_BINS[method]:
            out["bins"] = raw["bins"]
    if method == "manual":
        numbers = [v for v in raw["thresholds"] if _is_num(v)] if isinstance(raw.get("thresholds"), list) else []
        out["thresholds"] = sorted(set(numbers))
    if "zero_bin" in raw and raw["zero_bin"] is True and method != "categories":
        out["zero_bin"] = True
    if method in ("equal_width", "log") and raw.get("range") is not None:
        found = _range_of(raw["range"], method)
        if found:
            out["range"] = found
    if "outside" in raw and raw["outside"] == "exclude" and method not in ("manual", "categories"):
        out["outside"] = "exclude"
    if "edges_from" in raw and raw["edges_from"] in ("shown", "all"):
        if method != "manual" and raw["edges_from"] != ("shown" if method == "categories" else "all"):
            out["edges_from"] = raw["edges_from"]
    if raw.get("edges_within") == "kept" and method in _DERIVED:
        out["edges_within"] = "kept"
    return _unknown(raw, _BINNING_KNOWN, out)


def _normalize_level_fields(raw, out):
    """``normalizeLevelFields``: ``levels`` (an older link's list), ``unticked``, ``ticked`` and ``fixed``."""
    if isinstance(raw.get("levels"), list):
        out["levels"] = _unique([i for i in raw["levels"] if isinstance(i, str)])
    for field in ("unticked", "ticked"):
        if isinstance(raw.get(field), list):
            ids = _unique([i for i in raw[field] if _is_text(i)])
            if ids:
                out[field] = ids
    if out.get("unticked") and out.get("ticked"):
        off = set(out["unticked"])
        out["ticked"] = [i for i in out["ticked"] if i not in off]
        if not out["ticked"]:
            del out["ticked"]
    if "ticked" in raw:
        out.pop("levels", None)
    if raw.get("fixed") is True:
        out["fixed"] = True


def _normalize_partitioning(raw):
    if not _is_obj(raw):
        return None
    source = _normalize_source(raw.get("source"))
    if source is None:
        return None
    out = {"source": source}
    _normalize_level_fields(raw, out)
    if raw.get("rest") == "exclude":
        out["rest"] = "exclude"
    if "labels" in raw and _is_obj(raw["labels"]):
        labels = {k: v for k, v in raw["labels"].items() if isinstance(v, str)}
        if labels:
            out["labels"] = labels
    if "binning" in raw:
        out["binning"] = normalize_binning(raw["binning"])
    if "colors" in raw:
        colors = _normalize_colors(raw["colors"], False)
        if colors:
            out["colors"] = colors
    return _unknown(raw, _PARTITIONING_FIELDS, out)


def _normalize_small(raw):
    if not _is_obj(raw):
        return None
    out = {}
    if "threshold" in raw and _is_int(raw["threshold"]) and raw["threshold"] >= 1 and raw["threshold"] != _DEFAULT_SMALL["threshold"]:
        out["threshold"] = raw["threshold"]
    if "mode" in raw and raw["mode"] in _SMALL_MODES and raw["mode"] != _DEFAULT_SMALL["mode"]:
        out["mode"] = raw["mode"]
    _unknown(raw, ("threshold", "mode"), out)
    return out or None


def _normalize_group_overrides(raw, off_keys):
    if not isinstance(raw, list):
        return None
    entries = {}
    for entry in raw:
        if not _is_obj(entry) or not _is_text(entry.get("name")):
            continue
        out = {"name": entry["name"]}
        if "label" in entry and isinstance(entry["label"], str):
            out["label"] = entry["label"]
        if "color" in entry and is_colour_string(entry["color"]):
            out["color"] = entry["color"]
        key = None
        if "key" in entry:
            key = valid_key(entry["key"])
            if key and not _is_small(key):
                out["key"] = key
        if "off" in entry and entry["off"] is True and out.get("key"):
            off_keys.append(out["key"])
        _unknown(entry, _OVERRIDE_FIELDS, out)
        ident = f"k{key_text(out['key'])}" if out.get("key") else f"n{out['name']}"
        entries.pop(ident, None)
        if out.get("key") or "label" in out or "color" in out:
            entries[ident] = out
    return list(entries.values()) or None


def canonical_statistic(stat):
    """``canonicalStatistic``: an old id as its current one."""
    return STATISTIC_ALIASES.get(stat, stat) if isinstance(stat, str) else stat


def normalize_grouping(raw):
    """``normalizeGrouping(raw).recipe``: every field valid, defaults left out, unknown fields kept.

    Raises:
        Refused: ``newer_version``, a recipe of a version this build does not read (the page returns it as stored).
    """
    if not _is_obj(raw):
        return {"version": GROUPING_VERSION, "partitionings": []}
    version = raw["version"] if "version" in raw and _is_int(raw["version"]) and raw["version"] >= 1 else GROUPING_VERSION
    if version > GROUPING_VERSION:
        raise _refused("newer_version", "The grouping is of a newer version than this one reads.")
    out = {"version": int(version), "partitionings": []}
    for item in raw["partitionings"] if isinstance(raw.get("partitionings"), list) else []:
        part = _normalize_partitioning(item)
        if part:
            out["partitionings"].append(part)
    for p in out["partitionings"]:
        if "order" in p:
            rule = normalize_factor_order(p["order"], bool(p.get("binning")))
            if rule:
                p["order"] = rule
            else:
                del p["order"]
        if p.get("binning", {}).get("outside") == "exclude":
            del p["binning"]["outside"]
    del out["partitionings"][_limit("partitionings"):]
    if "separator" in raw and isinstance(raw["separator"], str) and raw["separator"] != _DEFAULT_SEPARATOR:
        out["separator"] = raw["separator"]
    if "small" in raw:
        small = _normalize_small(raw["small"])
        if small:
            out["small"] = small
    if isinstance(raw.get("offered"), list):
        kept = _unique([s for s in (canonical_statistic(s) for s in raw["offered"]) if isinstance(s, str) and s in STATISTIC_IDS])
        if kept:
            out["offered"] = kept
    if isinstance(raw.get("layers"), list):
        kept = _unique([n for n in raw["layers"] if _is_text(n)])
        if kept:
            out["layers"] = kept
    if "detect_above" in raw and _is_num(raw["detect_above"]) and raw["detect_above"] != 0:
        out["detect_above"] = raw["detect_above"]
    if "clip" in raw and (raw["clip"] is None or (_is_num(raw["clip"]) and raw["clip"] > 0)) and raw["clip"] != 10:
        out["clip"] = raw["clip"]
    if "colors" in raw:
        colors = _normalize_colors(raw["colors"], True)
        if colors:
            out["colors"] = colors
    off_keys = []
    if "groupOverrides" in raw:
        overrides = _normalize_group_overrides(raw["groupOverrides"], off_keys)
        if overrides:
            out["groupOverrides"] = overrides
    visible = with_migrated_off(normalize_visible(raw["visible"]) if "visible" in raw else None, off_keys)
    if visible:
        out["visible"] = visible
    if "order" in raw:
        order = normalize_order(raw["order"])
        if order:
            out["order"] = order
    return _unknown(raw, _GROUPING_FIELDS, out)


def page_reading(recipe):
    """A normalised recipe as the page reads its order: ``ruleOf`` drops the rule AND the reverse of a ``by`` this build does not know."""
    order = recipe.get("order")
    if _is_obj(order) and not rule_of(order)[2]:
        rest = {k: v for k, v in order.items() if k not in ("by", "reverse")}
        out = {k: v for k, v in recipe.items() if k != "order"}
        if rest:
            out["order"] = rest
        return out
    return recipe


# ------------------------------------------------------------------------------------------------ the cell-gene plot (sections.js, plot-levels.js)

_ids_missing = object()


def _clean_ids(raw):
    """``cleanIds``: a list of non-empty strings without duplicates, None for none (or for a value that is no such list)."""
    if raw is _ids_missing or not isinstance(raw, list) or not all(_is_text(i) for i in raw):
        return None
    return _unique(raw) or None


def axis_with_levels(axis):
    """``axisWithLevels``: ``unticked``, ``ticked`` and ``levels`` cleaned (empty or invalid ones are gone), ``fixed`` only as ``true``."""
    out = dict(axis)
    for key in ("unticked", "ticked", "levels"):
        found = _clean_ids(axis.get(key, _ids_missing))
        if found:
            out[key] = found
        else:
            out.pop(key, None)
    if out.get("ticked"):
        out.pop("levels", None)
    if out.get("unticked") and out.get("ticked"):
        off = set(out["unticked"])
        out["ticked"] = [i for i in out["ticked"] if i not in off]
        if not out["ticked"]:
            del out["ticked"]
    if out.get("fixed") is not True:
        out.pop("fixed", None)
    return out


def _clean_statistic(raw, fallback, what):
    if not _is_obj(raw):
        return dict(fallback)
    out = {**raw, "stat": canonical_statistic(raw.get("stat"))}
    if not (isinstance(out["stat"], str) and out["stat"] in STATISTIC_IDS) or (out["stat"] == "zscore_mean" and what == "size"):
        out["stat"] = fallback["stat"]
    if out["stat"] == "count":
        out.pop("layer", None)
    elif not _is_text(raw.get("layer")):
        out["layer"] = DEFAULT_LAYER
    if "detect_above" in raw and not _is_num(raw["detect_above"]):
        del out["detect_above"]
    return out


def _clean_entry(raw):
    if _is_obj(raw) and _is_text(raw.get("gene")) and not _is_text(raw.get("source")):
        return {"gene": raw["gene"]}
    if not _is_obj(raw) or not _is_text(raw.get("source")):
        return None
    out = dict(raw)
    if raw.get("rows") not in _ROWS:
        out["rows"] = "genes"
    if "title" in raw and not _is_text(raw["title"]):
        del out["title"]
    for key in ("color", "size", "genes", "gene"):
        out.pop(key, None)
    return out


def is_old_statistic_id(stat):
    return isinstance(stat, str) and stat in STATISTIC_ALIASES


def normalize_cell_gene(raw):
    """``normalizeCellGene(raw).config`` for the fields the numbers read (the others are as stored)."""
    src = raw if _is_obj(raw) else {}
    config = {**src, "version": 1}
    old = lambda channel: _is_obj(channel) and is_old_statistic_id(channel.get("stat"))          # noqa: E731
    if old(src.get("size")):
        config.pop("dotMin", None)
        config.pop("dotMax", None)
    if old(src.get("color")):
        config.pop("limits", None)
        config.pop("center", None)
        if not _is_obj(src.get("height")):
            config.pop("heightLimits", None)
    if old(src.get("height")):
        config.pop("heightLimits", None)
    if src.get("mode") not in _MODES:
        config["mode"] = "dots"
    axis = src.get("cellAxis")
    if _is_obj(axis) and axis.get("type") in ("obs", GROUP_AXIS) and _is_text(axis.get("key")):
        config["cellAxis"] = axis_with_levels(axis)
    else:
        config.pop("cellAxis", None)
    config.pop("offer", None)
    config["color"] = _clean_statistic(src.get("color"), _DEFAULT_COLOR, "color")
    config["size"] = _clean_statistic(src.get("size"), _DEFAULT_SIZE, "size")
    config["sections"] = [e for e in (_clean_entry(s) for s in (src["sections"] if isinstance(src.get("sections"), list) else [])) if e]
    if "height" in src:
        if _is_obj(src["height"]):
            config["height"] = _clean_statistic(src["height"], _DEFAULT_COLOR, "height")
        else:
            config.pop("height", None)
    if src.get("view") != "3d":
        config.pop("view", None)
    if src.get("scale") not in _SCALINGS or src.get("scale") == "none":
        config.pop("scale", None)
    if src.get("boxes") not in _BOXES or src.get("boxes") == "gene_groups":
        config.pop("boxes", None)
    if src.get("cells") != "groups":
        config.pop("cells", None)
    if src.get("swap") is not True:
        config.pop("swap", None)
    if config.get("scale") in _Z_SCALINGS and config["color"]["stat"] == "zscore_mean":
        del config["scale"]
    return config


# ------------------------------------------------------------------------------------------------ the one entry

def config_of(panel, stored):
    """``stored`` (the stored configuration of the panel ``panel``) as the page reads it; a panel type with no normaliser here is returned as it is."""
    if not stored:
        return stored
    kind = "-".join(str(panel).split("-")[:-1])
    if kind == "cell-grouping" and "partitionings" in stored:
        return page_reading(normalize_grouping(stored))
    if kind == "cell-gene":
        return normalize_cell_gene(stored)
    return stored
