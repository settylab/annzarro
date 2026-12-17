"""Adapters of the grid and of the grouping: ``count.count@1``, ``grid.counts@1`` and ``groups.build@1``.

A factor (input aspect ``factor:*``) is the raw column of a category, boolean or text source, or ``{"codes", "levels"}`` as a ``bin.*`` step returns
it. Levels are the product's LEVEL IDS (``c:<value>``, ``bin:<i>``, ``@zero``, ``@na``), which a stored ``visible`` names. A column tagged with
``categories`` has a level per category in that order, an empty one kept; a boolean ``c:false``, ``c:true``; text its values in code point order, the empty text the level ``c:`` (first);
None, NaN and a nullable column's missing value are missing. A number no ``bin.*`` step cut is the stop ``NoDefaultBinning`` (the product's default binning is not modelled). A dict with ``shown`` has
no level for an off group, except as an input of a ``groups.build`` node, which keeps the cells in its groups and turns off every group that has an off level (``_off_by_inner``). Only ``factor`` inputs are read, in order, on the node's rows. ``_factor``: ``with_na`` puts a cell with no value in
``@na``, last, when any is (a cell a bin rule left out by ``outside`` stays -1); ``grouping``: every cell with no level has no value.

An input the page's mode does not read (``MODES[mode]`` of the count-plot model: an ``x``, ``y`` or ``split`` it keeps stored, ``keptForOtherModes``) is no
axis. Every axis is held to its grid limit and to the ``groups`` limit. A number too large for a double in ``thresholds`` is the bin node's stop.

``grid.counts``, ``count.count``: ``counts`` over the factors as axes (``cell_grid``); ``mode`` is the page's name (a stored one it does not know, null included, is a bar), ``sets`` is None;
``unticked``, ``ticked``, ``fixed``, ``levels`` and ``rest`` are the factor nodes'.

``groups.build`` on a ``groups`` node: ``group_cells`` of the factors (labels as text), with ``separator``, ``small``, ``visible``. On a ``factor:*``
node (a source, no factor input) the value is the factor, ``{"codes", "levels"}``: the default ``rest`` puts a cell with no value in ``@na`` (last),
``exclude`` in none; a factor node with its own ``groups.build`` step has decided that, any other has the default. ``unticked``, ``ticked``,
``levels`` are the stop ``NarrowedByLevels``, a ``bin.*`` step with ``outside: exclude`` (refused by the product) the stop ``OutsideExcluded``. A float category is written as the page writes a
number. More stored categories than an axis may have (the grid's limit of its mode and place, a grouping's 2,000) leaves the occupied ones, and more
occupied ones than that is the stop ``TooManyLevels``; ``rest`` other than other or exclude is the stop ``RestRefused``; a ``visible`` of an unknown mode is dropped
(every group on), as the page does.

A stop (``OffByOverride``, ``NoGroupShown``; the node says "not computed" with the name): an entry of ``groupOverrides`` with ``off: true`` and a
key, in the ``look`` of a node of the grouping's panel (the page moves it into ``visible``; the specification keeps the entry), and a ``visible`` of
mode ``only`` with no key (the page turns every group off).
"""
import numpy as np

#: The grid's mode of each mode of the page (``MODES[...].wire`` of the count-plot model).
_WIRE = {"bar": "categorical", "pie": "categorical", "heatmap": "categorical", "histogram": "1d", "density": "1d",
         "hist2d": "2d", "density2d": "2d", "venn": "sets", "upset": "sets"}

NEEDS = {
    "count.count@1": ("factor",),
    "grid.counts@1": ("factor",),
    "groups.build@1": (),
}


def _plain(v):
    """A label as a plain Python value (bytes decoded, numpy scalars unwrapped)."""
    if isinstance(v, bytes):
        return v.decode("utf-8", "replace")
    return v.item() if isinstance(v, np.generic) else v


def _missing(a):
    """Which cells of the raw column are missing: None, NaN, a missing value of a nullable column. The empty text is a value (level ``c:``)."""
    kind = a.dtype.kind
    if kind in "fc":
        return np.isnan(a)
    if kind == "O":
        return np.array([v is None or type(v).__name__ == "NAType" or (isinstance(v, float) and v != v)
                         for v in a.tolist()], dtype=bool)
    return np.zeros(a.shape, dtype=bool)


def _number_text(value, text):
    """``Number.prototype.toString`` of the value, given its shortest round-trip digits ``text`` (the page writes a number so)."""
    if value == 0:
        return "0"
    mant, _, exp = text.lstrip("-").partition("e")
    whole, _, frac = mant.partition(".")
    digits = whole + frac
    n = len(whole) + (int(exp) if exp else 0)
    n -= len(digits) - len(digits.lstrip("0"))
    s = digits.strip("0") or "0"
    k = len(s)
    sign = "-" if value < 0 else ""
    if k <= n <= 21:
        return sign + s + "0" * (n - k)
    if 0 < n <= 21:
        return sign + s[:n] + "." + s[n:]
    if -6 < n <= 0:
        return sign + "0." + "0" * (-n) + s
    e = n - 1
    return sign + s[0] + ("." + s[1:] if k > 1 else "") + ("e+" if e >= 0 else "e-") + str(abs(e))


def _level_id(v):
    v = _plain(v)
    if v is None or v != v:
        return "@na"
    if isinstance(v, bool):
        return "c:" + str(v).lower()
    if isinstance(v, float):
        return "c:" + (_number_text(v, repr(v)) if abs(v) != float("inf") else "Infinity" if v > 0 else "-Infinity")
    return "c:" + str(v)


def _factorize(column):
    a = np.asarray(column)
    cats = getattr(column, "categories", None)
    if cats is not None:
        ids = [_level_id(c) for c in cats]
        if len(set(ids)) != len(ids):
            return None
        index = {_plain(c): i for i, c in reversed(list(enumerate(cats)))}
        codes = np.array([index.get(_plain(v), -1) for v in a.ravel().tolist()], dtype=np.int64).reshape(a.shape)
        return codes, ids, codes < 0
    gone = _missing(a)
    present = [_plain(v) for v in a[~gone].ravel().tolist()]
    codes = np.full(a.shape, -1, dtype=np.int64)
    if a.dtype.kind == "b" or (a.dtype.kind == "O" and present and all(isinstance(v, bool) for v in present)):
        codes[~gone] = [int(v) for v in present]
        return codes, ["c:false", "c:true"], gone
    if a.dtype.kind in "iuf":
        raise NoDefaultBinning("a number column no bin rule cut: the default binning is not written")
    if a.dtype.kind not in "USO" or not all(isinstance(v, str) for v in present):
        return None
    levels, inverse = np.unique(np.asarray(present, dtype=str), return_inverse=True)
    codes[~gone] = np.asarray(inverse).reshape(-1)
    return codes, ["c:" + str(v) for v in levels.tolist()], gone


def _occupied(codes, levels, limit):
    """More stored categories than ``limit``: only the levels that hold a cell, refused when those are over it as well."""
    if limit is None or sum(1 for v in levels if not str(v).startswith("@")) <= limit:
        return codes, levels
    used = set(np.unique(codes[codes >= 0]).tolist())
    keep = [i for i in range(len(levels)) if i in used]
    if sum(1 for i in keep if not str(levels[i]).startswith("@")) > limit:
        raise TooManyLevels("more levels than %d" % limit)
    lut = np.full(len(levels) + 1, -1, dtype=np.int64)
    lut[keep] = np.arange(len(keep))
    return lut[codes], [levels[i] for i in keep]


def _factor(value, text=False, with_na=False, grouping=False, limit=None, keep_off=False):
    if value is None:
        return None
    stored = False
    if isinstance(value, dict):
        if value.get("codes") is None or value.get("levels") is None:
            return None
        codes, levels = np.asarray(value["codes"], dtype=np.int64), [_plain(v) for v in value["levels"]]
        stored = bool(value.get("stored"))
        gone = codes < 0 if grouping else np.asarray(value["missing"] if value.get("missing") is not None else np.zeros(codes.shape), dtype=bool)
        shown = value.get("shown")
        if shown is not None and len(shown) == len(levels) and not all(shown) and not keep_off:      # keep_off: a grouping built on it keeps them
            codes = np.append(np.where(shown, np.cumsum(shown) - 1, -1), -1)[codes]
            levels = [v for v, on in zip(levels, shown) if on]
    else:
        made = _factorize(value)
        if made is None:
            return None
        codes, levels, gone = made
        stored = getattr(value, "categories", None) is not None
    if stored:
        codes, levels = _occupied(codes, levels, limit)
    if with_na and gone.any():
        codes, levels = np.where(gone, len(levels), codes), levels + ["@na"]
    return codes, ([str(v) for v in levels] if text else levels)


def _aspect(ctx, i):
    aspects = ctx.get("aspects") or []
    return str(aspects[i]).split(":")[0] if i < len(aspects) else ""


#: Most levels one partitioning of a grouping may make, and most groups a grouping may have (the default of limits.groups).
_GROUP_LEVELS = 2000
#: The levels an axis may have, by the grid's mode, at the limits' defaults (limits.grid_2d_bins, grid_2d_split, grid_1d_bins, grid_1d_split,
#: grid_categorical_levels); a site's own (``ctx["limits"]``, by those names, and ``groups``) replace them.
_AXIS_LIMITS = {"2d": (512, 512, 8), "1d": (2000, 200), "categorical": (200, 200)}
_DEFAULT_BINS = {"equal_count": 4, "equal_width": 10, "log": 10}


def _limit(ctx, name, default):
    v = (ctx.get("limits") or {}).get(name)
    v = int(v) if isinstance(v, float) and v.is_integer() else v          # a whole float, as the product's check
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else default


def _axis_limits(ctx, mode):
    """The levels each axis of ``mode`` may have, in force at the site (the defaults where the site names none), or ()."""
    if mode == "2d":
        b = _limit(ctx, "grid_2d_bins", 512)
        return b, b, _limit(ctx, "grid_2d_split", 8)
    if mode == "1d":
        return _limit(ctx, "grid_1d_bins", 2000), _limit(ctx, "grid_1d_split", 200)
    if mode == "categorical":
        c = _limit(ctx, "grid_categorical_levels", 200)
        return c, c
    return ()


def _limit_of(limits, n, ctx):
    """The limit of axis ``n``: its grid limit (none for a further axis) held to the ``groups`` limit."""
    groups = _limit(ctx, "groups", _GROUP_LEVELS)
    return min(limits[n], groups) if n < len(limits) else groups


def _n_levels(levels, grouping=False):
    """The levels that count for a limit."""
    return len(levels) if grouping else sum(1 for v in levels if not str(v).startswith("@"))


def _is_grouping(ctx, i):
    """Whether input ``i`` is a grouping carried as a factor: a node with no bin rule of its own whose input is a ``groups.build`` node."""
    names = (ctx.get("node") or {}).get("inputs") or []
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    mine = nodes.get(names[i]) or {} if i < len(names) else {}
    if any(str(s.get("rule", "")).startswith(("bin.", "groups.build")) for s in mine.get("steps") or []):
        return any(str(s.get("rule", "")).startswith("groups.build") for s in mine.get("steps") or [])
    return any(str(s.get("rule", "")).startswith("groups.build") for above in mine.get("inputs") or [] for s in (nodes.get(above) or {}).get("steps") or [])


def _is_number(t):
    """A threshold the bin node reads as a number."""
    if not isinstance(t, (int, float)):
        return False
    try:
        float(t)
    except OverflowError:
        return False
    return True


def _check_bins(steps, limit):
    """A binned axis declares ``bins`` (+ the zero bin) levels; more than its limit is refused before any read (the product's ``too_many_bins``)."""
    for s in steps:
        rule = str(s.get("rule", "")).split("@")[0]
        if not rule.startswith("bin.") or rule == "bin.categories":
            continue
        method = rule.split(".")[1]
        if method == "manual":
            made = len({float(t) for t in s.get("thresholds") or [] if _is_number(t)}) + 1      # doubles, as the product; a non-number is the bin node's stop
        else:
            made = s.get("bins") if isinstance(s.get("bins"), int) else _DEFAULT_BINS.get(method, 0)
        if made + (1 if s.get("zero_bin") else 0) > limit:
            raise TooManyBins("%d bins (with the zero bin) on an axis that takes %d" % (made + (1 if s.get("zero_bin") else 0), limit))


#: ``MODES[mode]`` of the count-plot model; ``TOP_LEVEL_MODES`` send the value's factor.
_READS = {"bar": ("x", "split"), "pie": ("x",), "histogram": ("x", "split"), "density": ("x", "split"), "hist2d": ("x", "y", "split"),
          "density2d": ("x", "y", "split"), "heatmap": ("x", "y")}
_TOP_LEVEL_MODES = ("hist2d", "heatmap")


def _value_factor_dropped(ctx):
    """Whether the ``factor:value`` input names a source the page's ``normalizeSource`` drops (it needs a text type and a text key): the page then
    drops the whole value (``normalizeValue``), as it does a top_level with no factor of its own."""
    aspects = ctx.get("aspects") or []
    names = (ctx.get("node") or {}).get("inputs") or []
    if "factor:value" not in aspects or aspects.index("factor:value") >= len(names):
        return False
    made = ((ctx.get("spec") or {}).get("nodes") or {}).get(names[aspects.index("factor:value")])
    if made is None:
        return False
    source = made.get("source")
    return not (isinstance(source, dict) and isinstance(source.get("key"), str) and source["key"] and isinstance(source.get("slot"), str) and source["slot"])


def _value_kind(ctx):
    """The kind of the panel's value, from ``count.range`` (None: no value or a count)."""
    panel = (ctx.get("node") or {}).get("panel")
    for other in ((ctx.get("spec") or {}).get("nodes") or {}).values():
        for step in other.get("steps") or [] if other.get("panel") == panel else []:
            if str(step.get("rule", "")).startswith("count.range") and step.get("kind") in ("share", "measure", "top_level"):
                if step["kind"] != "top_level" or ("factor:value" in (ctx.get("aspects") or []) and not _value_factor_dropped(ctx)):
                    return step["kind"]      # the page drops a top_level with no factor of its own, or one whose factor it cannot read


def _read_by_mode(ctx, i, page_mode):
    """Whether the page sends input ``i`` in its mode (``splitUsed``; the ``value`` factor only in ``TOP_LEVEL_MODES``)."""
    aspects = ctx.get("aspects") or []
    label = str(aspects[i]).partition(":")[2] if i < len(aspects) else ""
    if page_mode not in _READS:
        return True
    if label == "value":
        return page_mode in _TOP_LEVEL_MODES and not _value_factor_dropped(ctx)
    if label == "split" and page_mode == "hist2d" and _value_kind(ctx):
        return False
    return label in _READS[page_mode] or label not in ("x", "y", "split")


def _axes(inputs, ctx, text=False, with_na=False, mode=None, page_mode=None):
    """``(codes list, levels list)`` of the ``factor`` inputs in order, or None when there is none or one is not computed."""
    picked = [i for i in range(len(inputs)) if _aspect(ctx, i) == "factor" and _read_by_mode(ctx, i, page_mode)]
    if not picked:
        return None
    limits = _axis_limits(ctx, mode)
    for n, i in enumerate(picked):
        _check_bins(_steps_of_input(ctx, i), _limit_of(limits, n, ctx))
    made = [_factor(inputs[i], text, with_na, limit=_limit_of(limits, n, ctx)) for n, i in enumerate(picked)]
    if any(m is None for m in made):
        return None
    for n, m in enumerate(made):
        count = _n_levels(m[1], grouping=_is_grouping(ctx, picked[n]))
        if count > _limit_of(limits, n, ctx):
            raise TooManyLevels("axis %d has %d levels; a %s grid takes %d there" % (n + 1, count, mode, _limit_of(limits, n, ctx)))
    return [m[0] for m in made], [m[1] for m in made]


def _n_groups(codes):
    """The groups the partitionings make together: the distinct combinations of levels over the cells that have a level in each."""
    keep = np.logical_and.reduce([c >= 0 for c in codes])
    ids = np.zeros(int(keep.sum()), dtype=np.int64)
    for c in codes:
        _, ids = np.unique(ids * (int(c.max(initial=-1)) + 2) + c[keep], return_inverse=True)
        ids = np.asarray(ids).reshape(-1).astype(np.int64)
    return int(ids.max() + 1) if ids.size else 0


def _check_rest(step):
    if step.get("rest") not in (None, "other", "exclude"):
        raise RestRefused("rest must be other or exclude")


def grid_counts(function, value, step, inputs, ctx):
    _check_rest(step)
    mode = step.get("mode")
    if "mode" in step and not (isinstance(mode, str) and mode in _WIRE):
        mode = "bar"                  # a stored mode the page does not know (null, a list, a number, another name) is drawn as a bar
    axes = _axes(inputs, ctx, with_na=True, mode=_WIRE.get(mode, mode), page_mode=mode)
    if axes is None:
        return None
    kwargs = {} if mode is None else {"mode": _WIRE.get(mode, mode)}
    if kwargs.get("mode") == "sets":
        return None
    return function(axes[0], axes[1], **kwargs)


def _steps_of_input(ctx, i):
    names = (ctx.get("node") or {}).get("inputs") or []
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    return ((nodes.get(names[i]) or {}).get("steps") or []) if i < len(names) else []


def _kinds(steps):
    rules = [str(s.get("rule")) for s in steps]
    return any(r.startswith("groups.build") for r in rules), not any(r.startswith("bin.") and s.get("outside") == "exclude" for r, s in zip(rules, steps))


OffByOverride, NoGroupShown, NoDefaultBinning, NarrowedByLevels, OutsideExcluded, TooManyLevels, RestRefused, TooManyBins, TooManyGroups = (
    type(name, (Exception,), {}) for name in ("OffByOverride", "NoGroupShown", "NoDefaultBinning", "NarrowedByLevels", "OutsideExcluded",
                                              "TooManyLevels", "RestRefused", "TooManyBins", "TooManyGroups"))


def _stop_on_old_forms(step, ctx):
    visible = step.get("visible")
    if isinstance(visible, dict) and visible.get("mode") == "only" and not visible.get("keys"):
        raise NoGroupShown("only, and no group named")
    panel = (ctx.get("node") or {}).get("panel")
    for node in ((ctx.get("spec") or {}).get("nodes") or {}).values():
        if panel is not None and node.get("panel") == panel and any(
                isinstance(e, dict) and e.get("off") is True and e.get("key") for e in (node.get("look") or {}).get("groupOverrides") or []):
            raise OffByOverride("a group switched off in an older link")


def _off_levels(value):
    """The level names an inner grouping (a factor that carries ``shown``) has turned off, as text."""
    shown = value.get("shown") if isinstance(value, dict) else None
    if shown is None or len(shown) != len(value["levels"]):
        return set()
    return {str(v) for v, on in zip(value["levels"], shown) if not on}


def _off_by_inner(result, off):
    """A group that has a level its inner grouping turned off is off too (the page's ``offByOf``, grouping-order.js; the cells stay in it, so
    the counts are the server's)."""
    if result is None or not any(off):
        return result
    keys = result["keys"]
    result["shown"] = [bool(on) and (key == ["@small"] or not any(level in gone for level, gone in zip(key, off)))
                       for key, on in zip(keys, result["shown"])]
    return result


def groups_build(function, value, step, inputs, ctx):
    _stop_on_old_forms(step, ctx)
    _check_rest(step)
    picked = [i for i in range(len(inputs)) if _aspect(ctx, i) == "factor"]
    if not picked:
        if value is None:
            return None
        if any(step.get(k) for k in ("unticked", "ticked", "levels")):
            raise NarrowedByLevels("a grouping narrowed by ticked, unticked or levels is not computed here")
        if not _kinds((ctx.get("node") or {}).get("steps") or [])[1]:
            raise OutsideExcluded("a bin rule that leaves values out (outside exclude) is refused for a grouping")
        made = _factor(value, with_na=step.get("rest") != "exclude", grouping=True)
        if made is None:
            return None
        out = {"codes": made[0], "levels": made[1]}
        if getattr(value, "categories", None) is not None or (isinstance(value, dict) and value.get("stored")):
            out["stored"] = True
        if isinstance(value, dict) and value.get("edges") is not None:
            out["edges"] = value["edges"]
        return out
    codes, levels, off = [], [], []
    limit = _limit(ctx, "groups", _GROUP_LEVELS)
    every_cell_grouped = not any(
        s.get("rest") == "exclude" for i in picked for s in _steps_of_input(ctx, i) if str(s.get("rule", "")).startswith("groups.build"))
    for n, i in enumerate(picked):
        resolved, clamps = _kinds(_steps_of_input(ctx, i))
        if not clamps:
            raise OutsideExcluded("a bin rule that leaves values out (outside exclude) is refused for a grouping")
        made = _factor(inputs[i], True, with_na=not resolved, grouping=True, limit=limit, keep_off=True)
        if made is None:
            return None
        if _n_levels(made[1]) > limit:
            raise TooManyLevels("partitioning %d has %d levels; a grouping takes %d" % (n + 1, _n_levels(made[1]), limit))
        codes.append(made[0])
        levels.append(made[1])
        off.append(_off_levels(inputs[i]))
        if every_cell_grouped and n < len(picked) - 1 and _n_groups(codes) > limit:
            raise TooManyGroups("more than %d groups after %d partitionings" % (limit, n + 1))
    if _n_groups(codes) > limit:
        raise TooManyGroups("%d groups; a grouping takes %d" % (_n_groups(codes), limit))
    given = {k: step[k] for k in ("separator", "small", "visible") if step.get(k) is not None}
    visible = given.get("visible")
    if "visible" in given and not (isinstance(visible, dict) and visible.get("mode") in ("except", "only")):
        del given["visible"]                    # the page drops a visible of an unknown mode: every group on
    return _off_by_inner(function(codes, levels, **given), off)


ADAPTERS = {
    "count.count@1": grid_counts,
    "grid.counts@1": grid_counts,
    "groups.build@1": groups_build,
}
