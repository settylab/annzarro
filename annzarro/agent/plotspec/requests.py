"""The body the page sends for a grid and for a grouping, made from a stored configuration (a port of the page's mappers).

Only the page knows how a stored configuration becomes a request: ``planGrid`` (static/js/utils/count-plot-model.js) for
a Count Plot's grid and ``serverRequest`` (static/js/utils/cell-grouping.js) for a grouping. The plot specification
needs the same mapping in Python, so this module repeats it, and ``annzarro/tests/data/request_vectors.json`` (written
by ``annzarro/tests/js/request-vectors.test.mjs`` from the page's own functions) holds it to the page: a mode, a method
or a choice added on either side fails ``annzarro/tests/agent/plotspec/test_requests.py`` until the other follows (Q43 (a);
design-0100-one-source.md section 7).

Both functions are pure: a stored configuration (the page's normaliser's output, so a default is not written) and a
context in, the body out. The context is data, the answers of the page's functions: ``subset``, ``features``,
``numeric`` (the sources read as numbers), ``levels`` (levels of a categorical source), ``source_levels`` (levels a
source is known to have, for the level limit), ``tables`` (a table source's cells as ``{length, rows}``), ``inline``
(the recipe a source of another panel carries: ``{recipe}`` or ``{grouping}``), ``off`` (a grouping's groups turned off:
``{total, off}``), ``thresholds`` (a grouping's Expressed above), and for a grouping ``want`` and ``edges_default``. A
source is named in each table by ``source_id``.

A grid the page does not send (no input yet, a number needed, a limit broken) raises ``NoRequest``.
"""
import base64
import json

import numpy as np

from annzarro.core import binning, cell_grid, cell_groups, cell_sources, cost_limits

# The shapes of a request, the wire form of a table's cells and the roles of three source types, read from the server's
# own lists: a source of a table is the one with a ``ref`` field; a grouping is the source that is not stored and has
# no column; a gene on a layer is the stored source (the vectors hold the pick: a wrong one fails the measure threshold).
_GROUPING_SHAPE, _GRID_SHAPE = cell_groups.SHAPES[0], cell_groups.SHAPES[1]
_TABLE = next(t for t, fields in cell_groups._SOURCE_FIELDS.items() if "ref" in fields)
_GROUP = next(t for t in cell_sources.NOT_STORED if "column" not in cell_groups._SOURCE_FIELDS[t])
_LAYER = cell_sources.STORED[2]
_BITSET = "bitset-base64"

#: The fields of a source the server reads.
_SOURCE_FIELDS = ("type", "key", "column", "layer")
#: What the page's inputs are named, in the order it reads them.
_INPUTS = ("x", "y", "split")
MAX_NESTING = cell_groups.MAX_NESTING

# The words of the binning the builder writes by name. The server's tuples list them in an order of their own (its EDGES_FROM
# is ("all", "shown"), the page's ['shown', 'all']), so each is a named constant, checked against the server's list here.
_CLAMP, _EXCLUDE = "clamp", "exclude"
_ALL, _SHOWN = "all", "shown"
_KEPT = "kept"
_MANUAL, _CATEGORIES = "manual", "categories"
_REST_EXCLUDE = "exclude"
for _word, _list in ((_CLAMP, binning.OUTSIDE), (_EXCLUDE, binning.OUTSIDE), (_ALL, binning.EDGES_FROM), (_SHOWN, binning.EDGES_FROM),
                     (_KEPT, binning.EDGES_WITHIN), (_MANUAL, binning.METHODS), (_CATEGORIES, binning.METHODS)):
    if _word not in _list:
        raise ImportError(f"The server no longer lists {_word!r} among {_list}: the builder follows it.")
_DEFAULT_SMALL = {"threshold": 10, "mode": "keep"}
_DEFAULT_BINS = {"equal_count": 4, "equal_width": 10, "log": 10}
_DERIVED = ("equal_count", "equal_width", "log")
_DENSITY_BINS = {"density": 512, "density2d": 256}
_PIE_BINS = 10
_COUNT_BINS = {"one": 50, "two": 100}
_SET_OPS = (">", ">=", "<", "<=")

# What each mode of the Count Plot reads (count-plot-model.js MODES): the inputs it takes, the wire mode, the bin
# dimension, the inputs that must be numbers, a density, and the most sets. The test holds the keys to the panel schema
# and the wire modes to the server's.
_G, _D1, _D2, _S = (m for m in ("categorical", "1d", "2d", "sets"))
_MODES = {
    "bar": {"x": True, "split": True, "wire": _G, "dim": "one"},
    "pie": {"x": True, "wire": _G, "dim": "one"},
    "histogram": {"x": True, "split": True, "wire": _D1, "dim": "one", "numeric": ("x",)},
    "density": {"x": True, "split": True, "wire": _D1, "dim": "one", "numeric": ("x",), "density": True},
    "hist2d": {"x": True, "y": True, "split": True, "wire": _D2, "dim": "two", "numeric": ("x", "y")},
    "density2d": {"x": True, "y": True, "split": True, "wire": _D2, "dim": "two", "numeric": ("x", "y"), "density": True},
    "heatmap": {"x": True, "y": True, "wire": _G, "dim": "two"},
    "venn": {"sets": True, "wire": _S, "sets_max": 3},
    "upset": {"sets": True, "wire": _S, "sets_max": 16},
}
#: The modes that colour a rectangle by its most frequent level.
_TOP_LEVEL = ("hist2d", "heatmap")


class NoRequest(Exception):
    """The page sends nothing for this configuration: ``state`` is ``empty``, ``unusable`` or ``refused``, with its ``reason``."""

    def __init__(self, state, reason=None):
        super().__init__(f"{state}: {reason}")
        self.state, self.reason = state, reason


def source_id(source):
    """A source's name in the context's tables: its type, key, column and layer, joined by ``:``."""
    return ":".join(str(source[f]) for f in _SOURCE_FIELDS if source.get(f) is not None)


def _limit(name):
    return cost_limits.COST_LIMITS[name].default


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and np.isfinite(v)


def _of(ctx, table, source):
    found = (ctx.get(table) or {}).get(source_id(source))
    return found


# --- levels (utils/plot-levels.js) ------------------------------------------------------------------------------------------


def _ids(raw):
    out = []
    for i in raw if isinstance(raw, list) else []:
        if isinstance(i, str) and i != "" and i not in out:
            out.append(i)
    return out


def _level_state(axis):
    legacy = axis.get("ticked") is None and axis.get("levels") is not None
    unticked = _ids(axis.get("unticked"))
    ticked = [i for i in _ids(axis.get("levels") if legacy else axis.get("ticked")) if i not in unticked]
    return {"unticked": unticked, "ticked": ticked, "fixed": axis.get("fixed") is True or legacy}


def _effective_levels(axis):
    """The levels that decide what the server computes: a fixed list, else the unticked ones; never both."""
    state = _level_state(axis)
    if state["fixed"]:
        return {"levels": state["ticked"]}
    return {"unticked": state["unticked"]} if state["unticked"] else {}


# --- binning (utils/binning.js effectiveBinning) -----------------------------------------------------------------------------


def _effective_binning(b, edges_default):
    method = b["method"]
    out = {"method": method}
    if method in _DEFAULT_BINS:
        out["bins"] = b["bins"] if "bins" in b else _DEFAULT_BINS[method]
    if method == _MANUAL:
        out["thresholds"] = list(b["thresholds"])
    if b.get("zero_bin"):
        out["zero_bin"] = True
    if "range" in b:
        out["range"] = list(b["range"])
    # the end bins: a grouping clamps what is outside, unless the binning says otherwise
    if method not in (_MANUAL, _CATEGORIES):
        out["outside"] = b.get("outside") or _CLAMP
    if method != _MANUAL:
        shown = _SHOWN if method == _CATEGORIES else edges_default
        out["edges_from"] = b.get("edges_from") or shown
    if b.get("edges_within") == _KEPT and method in _DERIVED:
        out["edges_within"] = _KEPT
    return out


# --- the grouping's request (utils/cell-grouping.js serverRequest) -------------------------------------------------------------


def _effective_small(recipe):
    return {**_DEFAULT_SMALL, **(recipe.get("small") or {})}


class _Tables:
    """The tables of a request, each packed once and named ``s0``, ``s1``, ... in the order they are first met."""

    def __init__(self):
        self.refs, self.data = {}, {}

    def ref_for(self, key, cells):
        if key not in self.refs:
            self.refs[key] = f"s{len(self.refs)}"
            flags = np.zeros(cells["length"], dtype=bool)
            flags[cells["rows"]] = True
            self.data[self.refs[key]] = {"encoding": _BITSET, "length": cells["length"],
                                         "data": base64.b64encode(np.packbits(flags, bitorder="little").tobytes()).decode("ascii")}
        return self.refs[key]


def _wire_partitions(recipe, ctx, depth, tables, edges_default=_ALL):
    if depth > MAX_NESTING + 1:
        raise ValueError(f"Groupings nest at most {MAX_NESTING} deep.")
    out = []
    for p in recipe["partitionings"]:
        source = {f: p["source"][f] for f in _SOURCE_FIELDS if p["source"].get(f) is not None}
        cells = _of(ctx, "tables", p["source"]) if p["source"]["type"] == _TABLE else None
        if cells is not None:
            source = {"type": p["source"]["type"], "ref": tables.ref_for(p["source"]["key"], cells)}
        inline = _of(ctx, "inline", p["source"])
        if inline and inline.get("recipe"):
            source["recipe"] = inline["recipe"]
        if inline and inline.get("grouping"):
            source["recipe"] = {"partitionings": _wire_partitions(inline["grouping"], ctx, depth + 1, tables),
                                "small": _effective_small(inline["grouping"])}
        body = {"source": source}
        body.update(_effective_levels(p))
        if p.get("rest") == _REST_EXCLUDE:
            body["rest"] = _REST_EXCLUDE
        if p.get("binning"):
            body["binning"] = _effective_binning(p["binning"], edges_default)
        out.append(body)
    return out


def _grouping_body(recipe, ctx, want, edges_default):
    tables = _Tables()
    request = {"shape": _GROUPING_SHAPE, "partitionings": _wire_partitions(recipe, ctx, 1, tables, edges_default),
               "small": _effective_small(recipe), "subset": ctx.get("subset") or None,
               "want": {"codes": bool(want.get("codes")), "histograms": list(want.get("histograms") or [])}}
    if tables.data:
        request["sets"] = tables.data
    if ctx.get("features") is not None:
        request["features"] = ctx["features"]
    return request


def grouping_request(config, ctx):
    """The body the page sends for the groups of a grouping's stored recipe (``serverRequest``)."""
    return _grouping_body(config, ctx, ctx.get("want") or {}, ctx.get("edges_default") or _ALL)


# --- the Count Plot's grid (utils/count-plot-model.js planGrid) ------------------------------------------------------------------


def _mode_limits(mode):
    cat, bins1, split1 = _limit("grid_categorical_levels"), _limit("grid_1d_bins"), _limit("grid_1d_split")
    bins2, split2 = _limit("grid_2d_bins"), _limit("grid_2d_split")
    one = {"x": {"bins": bins1}, "split": {"levels": split1}}
    return {
        "bar": {"x": {"levels": cat, "bins": cat}}, "pie": {"x": {"levels": cat, "bins": cat}},
        "heatmap": {"x": {"levels": cat, "bins": cat}, "y": {"levels": cat, "bins": cat}},
        "histogram": one, "density": one,
        "hist2d": {"x": {"bins": bins2}, "y": {"bins": bins2}, "split": {"levels": split2}, "factor": {"levels": split2}},
        "density2d": {"x": {"bins": bins2}, "y": {"bins": bins2}, "split": {"levels": split2}},
    }.get(mode, {})


def _split_used(config):
    if not _MODES[config["mode"]].get("split"):
        return False
    value = config.get("value")
    return config["mode"] != "hist2d" or not value or value["kind"] == "count"


def _is_binned(p, ctx):
    return source_id(p["source"]) in (ctx.get("numeric") or []) and not (p.get("binning") and p["binning"]["method"] == _CATEGORIES)


def _prepared(p, mode, input_name, numeric):
    """An input made ready to send: a number gets the count plot's default binning, and every binning excludes."""
    if not numeric:
        return p
    spec = _MODES[mode]
    stored = p.get("binning") or {"method": "equal_width"}
    if stored["method"] == _MANUAL:
        return {**p, "binning": dict(stored)}
    fixed = spec.get("density") and input_name in ("x", "y")
    if fixed:
        bins = min(_DENSITY_BINS[mode], _limit("grid_2d_bins" if mode == "density2d" else "grid_1d_bins"))
    elif "bins" in stored:
        bins = stored["bins"]
    else:
        bins = _PIE_BINS if mode == "pie" else _COUNT_BINS[spec["dim"]]
    return {**p, "binning": {**stored, "bins": bins, "outside": _EXCLUDE if fixed else stored.get("outside") or _EXCLUDE}}


def _size_of(p, numeric, ctx):
    if not numeric:
        return _of(ctx, "levels", p["source"])
    b = p["binning"]
    return (len(b["thresholds"]) + 1 if b["method"] == _MANUAL else b["bins"]) + (1 if b.get("zero_bin") else 0)


def _limit_plan(plan, ctx, limits):
    """An input over its level limit asks for the ticked levels alone (count-levels-limit.js limitPlan)."""
    too_many = []
    out = []
    for e in plan:
        cap = None if e["numeric"] or e["input"] not in limits else limits[e["input"]].get("levels")
        count = _of(ctx, "source_levels", e["partitioning"]["source"]) if cap is not None else None
        if not (_is_number(count) and _is_number(cap) and count > cap):
            out.append(e)
            continue
        state = _level_state(e["partitioning"])
        ticked = len(state["ticked"])
        many = ticked > cap
        if (ticked == 0 or many) and not many:
            out.append(e)
            continue
        if many:
            too_many.append(e["input"])
        wired = {k: v for k, v in e["partitioning"].items() if k not in ("ticked", "unticked", "fixed")}
        wired["levels"] = list(state["ticked"])
        out.append({**e, "partitioning": wired})
    return out, too_many


def _check_limits(config, plan, ctx):
    limits = _mode_limits(config["mode"])
    sizes = [_size_of(e["partitioning"], e["numeric"], ctx) for e in plan]

    def cap_of(e):
        return limits.get(e["input"], {}).get("bins" if e["numeric"] else "levels")

    limited = [(e, s) for e, s in zip(plan, sizes) if cap_of(e) is not None]
    over = [e for e, s in limited if s is not None and s > cap_of(e)]
    if over:
        raise NoRequest("refused", "too_many_bins" if over[0]["numeric"] else "too_many_levels")
    cells = int(np.prod(sizes, dtype=object)) if all(s is not None for s in sizes) else 0
    if cells > _limit("grid_cells"):
        raise NoRequest("refused", "grid_too_large")


def _member_on_wire(s):
    """A set's member as the request carries it: a table has none; a group is its key only (set-plot-model.js memberOnWire)."""
    m = s.get("member")
    if not m:
        return None
    if isinstance(m.get("group"), list):
        return {"group": list(m["group"])}
    if m.get("op") is not None:
        return {"op": m["op"], "value": m["value"]}
    return {"levels": list(m["levels"])}


def _sets_axes(sets):
    """Each set as an axis, in the canonical order of its wire form (set-order.js setsAxes)."""
    members = [_member_on_wire(s) for s in sets]
    wire = [json.dumps([s["source"], members[i]], sort_keys=True, separators=(",", ":"), ensure_ascii=False) for i, s in enumerate(sets)]
    order = sorted(range(len(sets)), key=lambda i: (wire[i], i))
    return [{"source": sets[i]["source"]} for i in order], [members[i] for i in order]


def _wire_source(source, ctx):
    out = {f: source[f] for f in _SOURCE_FIELDS if source.get(f) is not None}
    inline = _of(ctx, "inline", source)
    if inline and inline.get("recipe"):
        out["recipe"] = inline["recipe"]
    return out


def _measure_threshold(config, ctx):
    """The threshold a measure counts cells above: the plot's own, else the grouping axis's when the measure is a gene on a layer."""
    m = config.get("measure")
    if not m:
        return None
    if m.get("above") is not None:
        return m["above"]
    if m["source"]["type"] != _LAYER:
        return None
    axis = next((config[f] for f in _INPUTS if config.get(f) and config[f]["source"]["type"] == _GROUP), None)
    t = _of(ctx, "thresholds", axis["source"]) if axis else None
    if axis is None or not _is_number(t):
        return None
    # 0 is what the server reads when none is sent
    return None if t == 0 else t


def grid_request(config, ctx):
    """The body the page sends for a Count Plot's stored configuration (``planGrid``); ``NoRequest`` when it sends none."""
    spec = _MODES[config["mode"]]
    value = config.get("value")
    members = None
    if spec.get("sets"):
        sets = config.get("sets") or []
        most = min(spec["sets_max"], _limit("grid_sets"))
        if len(sets) < 2:
            raise NoRequest("empty", "choose_sets")
        if len(sets) > most:
            raise NoRequest("unusable" if config["mode"] == "venn" else "refused", "too_many_sets")
        partitionings, members = _sets_axes(sets)
        inputs = [{"input": "sets"} for _ in sets]
    else:
        if not config.get("x"):
            raise NoRequest("empty", "choose_x")
        if spec.get("y") and not config.get("y"):
            raise NoRequest("empty", "choose_y")
        wanted = [(i, config[i]) for i in _INPUTS if spec.get(i) and config.get(i) and not (i == "split" and not _split_used(config))]
        if value and value["kind"] == "top_level" and config["mode"] in _TOP_LEVEL:
            wanted.append(("factor", value["factor"]))
        plan = []
        for name, p in wanted:
            numeric = _is_binned(p, ctx)
            plan.append({"input": name, "numeric": numeric, "partitioning": _prepared(p, config["mode"], name, numeric)})
        unusable = next((e for e in plan if e["input"] in spec.get("numeric", ()) and not e["numeric"]), None)
        if unusable:
            raise NoRequest("unusable", "needs_numeric")
        plan, _too_many = _limit_plan(plan, ctx, _mode_limits(config["mode"]))
        _check_limits(config, plan, ctx)
        inputs = [{"input": e["input"]} for e in plan]
        partitionings = [e["partitioning"] for e in plan]
    body = _grouping_body({"partitionings": partitionings}, ctx, {}, _SHOWN)
    request = {"shape": _GRID_SHAPE, "mode": spec["wire"], "partitionings": body["partitionings"], "subset": body["subset"]}
    if body.get("sets"):
        request["sets"] = body["sets"]
    if spec.get("density"):
        request["density"] = True
    # the groups an input grouping has turned off do not count for its axis's limit: only an axis whose groups are over it is sent them
    limits = _mode_limits(config["mode"])
    off = []
    for p, e in zip(partitionings, inputs):
        cap = limits.get(e["input"], {}).get("levels")
        found = _of(ctx, "off", p["source"]) or {"off": [], "total": 0}
        off.append(found["off"] if cap is not None and found["total"] > cap else [])
    if any(off):
        request["groups_off"] = off
    if members:
        for member, part in zip(members, request["partitionings"]):
            if member is not None:
                part["member"] = member
    # a 3D height that is a statistic reads the same measure's moments (every statistic is made of them)
    height = config.get("height")
    height_stat = config.get("view") is not None and isinstance(height, str) and height.startswith("stat:")
    if ((value and value["kind"] == "measure") or height_stat) and config.get("measure"):
        measure = {"id": "m0", "source": _wire_source(config["measure"]["source"], ctx)}
        above = _measure_threshold(config, ctx)
        if above is not None:
            measure["above"] = above
        request["measures"] = [measure]
    return request
