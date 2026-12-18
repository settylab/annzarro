"""Adapters of the Cell Count's page math: the order of levels, a bar's height, the colour scale's range, the regions of a set plot, a density's
bandwidth and the top level of a row. The reference functions are ``level_order``, ``bar_height``, ``count_range``, ``set_regions``,
``density_bandwidth`` and ``count_top_level``; ``venn.fit`` has no reference (the page's own fit), so its node stays pseudocode.

What a node's value is, by rule:

* A ``counts`` input is what the grid function returns: ``{"counts": uint32 array (the first axis slowest), "shape": [levels per axis],
  "cells_counted": int, "cells_shown": int}``. Its axes are the node's ``factor:<name>`` inputs, in the order of the node's inputs (``x``, then ``split``
  or ``y``; ``factor`` is the summed-away factor of a top level; for a set plot each set is one such input).
* A ``factor:*`` input is a raw column (an array of numbers or of text) or ``{"codes", "levels", "edges"?}``. Only its levels (a column
  is factorized: the distinct values, sorted, a missing one dropped) and, for a density, its raw numbers are read.
* A ``values`` input is the Cell Count's value per table row: a float64 array, one number per row of the grid (what the share and statistic rules
  return). A ``measure`` input holds the measure's moments as ``{"moments": flat list, "pooled": (n, sum, sumsq) or None}`` when a producer makes
  them; a raw per-cell column there carries no moments. A ``groups`` input (or any input that is a dict with ``sizes``) is what the group builder
  returns: ``sizes`` and ``keys`` (the collected group is the key ``["@small"]``).
* ``bar.height``: returns the height of each table row, a list of floats (None where the page shows none). A height that is a share or a count
  is the reference's; a height that is a statistic of the measure is the ``values`` input itself, because the moments are not in the node.
* ``order.levels``: returns ``{"order": [index], "levels": [names] or None}``. Its running ``value`` is the heights of the table rows when the
  previous step made them. It reads the x axis of a plot, the groups of a Cell-Gene plot (input with ``sizes``) or the sets of a set plot.
* ``count.range``: returns ``{"lo", "hi", "mid"}`` (None where the scale is automatic); the data's range is the finite smallest and largest of
  the ``values`` (else the ``counts``) input. When one limit only is set and that input is there but has no value (not computed), the range is not
  known and the result is None.
* ``sets.regions``: returns the reference's dict (``universe``, ``in_no_set``, ``order``, ``regions``, ``shown``, ``hidden``, ``region_sizes``...);
  every axis must hold a member level ``@in``, else the node is no set plot and the result is None. The sort, its reverse and the set order are
  read from the node's ``order.levels`` step.
* ``density.kde``: the reference's dict for the first numeric ``factor:*`` input (one axis), or ``{"<axis>": dict, ...}`` for two.
* ``count.top_level``: the reference's dict (``levels``, ``level``, ``share``, ``held``) of the grid summed over its ``factor:factor`` axis.

A set order by name needs the page's collator rank of each name (``name_rank``), which cannot be computed here: such a node gives None.
"""
import numpy as np

NEEDS = {
    "order.levels@1": (),
    "count.top_level@1": ("counts", "factor"),
    "bar.height@1": ("counts", "factor"),
    "count.range@1": (),
    "sets.regions@1": ("counts", "factor"),
    "density.kde@1": ("factor",),
}

_IN = "@in"
_SMALL = "@small"
_MEASURE_RULES = ("count.stat", "count.fraction_of_total", "count.zscore")


def _root(aspect):
    return str(aspect).split(":", 1)[0]


def _inputs_of(ctx, inputs, root):
    """``[(index, label, value)]`` of the inputs whose aspect is ``root`` (``factor`` for ``factor:x``), label the part after the colon."""
    out = []
    for i, aspect in enumerate(ctx.get("aspects") or []):
        if _root(aspect) == root and i < len(inputs):
            out.append((i, str(aspect).split(":", 1)[1] if ":" in str(aspect) else "", inputs[i]))
    return out


def _first(ctx, inputs, root):
    found = _inputs_of(ctx, inputs, root)
    return found[0][2] if found else None


def _step_of(ctx, root, wanted):
    """The first step, of the node that feeds the input ``root``, whose rule id starts with one of ``wanted``; else None."""
    names = (ctx.get("node") or {}).get("inputs") or []
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    for i, aspect in enumerate(ctx.get("aspects") or []):
        if _root(aspect) == root and i < len(names):
            for step in (nodes.get(names[i]) or {}).get("steps") or []:
                if str(step.get("rule", "")).split("@")[0].startswith(wanted):
                    return step
    return None


def _own_step(ctx, rule):
    """The node's own step of ``rule`` (``order.levels``), a sibling of the step being run, or None."""
    for step in (ctx.get("node") or {}).get("steps") or []:
        if str(step.get("rule", "")).split("@")[0] == rule:
            return step
    return None


def _grid(counts):
    """The counts and the shape of a grid input, or None."""
    if not isinstance(counts, dict) or counts.get("counts") is None or counts.get("shape") is None:
        return None
    return counts


def _missing(v):
    return v is None or (isinstance(v, float) and v != v) or (isinstance(v, str) and v == "")


def _levels_of(factor):
    """The level labels of a factor input: its ``levels``, or the distinct non-missing values of a raw column (numbers numerically, text by code
    point); None when the input is not a factor."""
    if isinstance(factor, dict):
        levels = factor.get("levels")
        return None if levels is None else list(levels)
    if factor is None:
        return None
    column = np.asarray(factor)
    items = [v.item() if isinstance(v, np.generic) else v for v in column.ravel().tolist()] if column.dtype.kind != "O" else column.ravel().tolist()
    return sorted({v for v in items if not _missing(v)})


def _axes_of_grid(ctx, inputs, grid, with_levels=False):
    """``[{"input": label, "levels": n}]`` of the grid's axes, from the ``factor`` inputs in order; None when their number is not the grid's.
    With ``with_levels`` the axis holds the level labels and must name exactly the grid's number of levels."""
    shape = [int(d) for d in grid["shape"]]
    found = _inputs_of(ctx, inputs, "factor")
    if len(found) != len(shape):
        return None
    axes = []
    for (i, label, factor), dim in zip(found, shape):
        if with_levels:
            levels = _levels_of(factor)
            if levels is None or len(levels) != dim:
                return None
            axes.append({"input": label, "levels": levels})
        else:
            axes.append({"input": label, "levels": dim})
    return axes


def _numbers(values):
    """A list of floats from a value input (array or list), or None."""
    if values is None:
        return None
    return [float(v) for v in np.asarray(values, dtype=np.float64).ravel().tolist()]


# --- bar.height ---------------------------------------------------------------------------------------------------------------------------------

def _value_of(ctx):
    """The config's ``value`` of the colour (``{"kind", "of"}``) and its measure statistic, from the rule that made the ``values`` input."""
    step = _step_of(ctx, "values", ("count.share", "count.stat", "count.fraction_of_total", "count.zscore"))
    if step is None:
        return None, None
    rule = str(step["rule"]).split("@")[0]
    if rule.startswith("count.share"):
        return {"kind": "share", "of": step.get("base") or (rule.split(":", 1)[1] if ":" in rule else None)}, None
    stat = step.get("stat") or rule.split(".", 1)[1]
    return {"kind": "measure"}, stat


def bar_height_adapter(function, value, step, inputs, ctx):
    grid = _grid(_first(ctx, inputs, "counts"))
    if grid is None:
        return None
    axes = _axes_of_grid(ctx, inputs, grid)
    if axes is None:
        return None
    color = _step_of(ctx, "color", ("count.range",))
    mode = (color or {}).get("mode") or "bar"
    kind, stat = _value_of(ctx)
    measure = _first(ctx, inputs, "measure")
    moments = pooled = None
    if isinstance(measure, dict) and measure.get("moments") is not None:
        moments, pooled = list(measure["moments"]), measure.get("pooled")
    height = step.get("height")
    if kind is not None and kind.get("kind") == "measure" and moments is None and height is None:
        values = _first(ctx, inputs, "values")
        return _numbers(values) if values is not None else None
    return function([float(c) for c in np.asarray(grid["counts"]).ravel().tolist()], axes, moments, pooled, value=kind, measure_stat=stat,
                    height=height, arrangement=step.get("arrangement"), mode=mode)


# --- order.levels -------------------------------------------------------------------------------------------------------------------------------

def _sets_axes(ctx, inputs, grid):
    """The axes of a set plot's grid (each with its member level ``@in``), or None when some axis has none."""
    axes = _axes_of_grid(ctx, inputs, grid, with_levels=True)
    if axes is None or not axes or any(_IN not in a["levels"] for a in axes):
        return None
    return [{"set": s, "levels": a["levels"]} for s, a in enumerate(axes)]


def _flat(grid):
    return [float(c) for c in np.asarray(grid["counts"]).ravel().tolist()]


def _by_name(set_order):
    return isinstance(set_order, dict) and set_order.get("by") == "name"


def _groups_of(ctx, inputs):
    """The input that is what the group builder returns (a dict with ``sizes``), or None."""
    for i, aspect in enumerate(ctx.get("aspects") or []):
        v = inputs[i] if i < len(inputs) else None
        if isinstance(v, dict) and v.get("sizes") is not None:
            return v
    return None


def order_levels_adapter(function, value, step, inputs, ctx):
    set_order = step.get("set_order")
    groups = _groups_of(ctx, inputs)
    if groups is not None:
        keys = groups.get("keys")
        collected = groups.get("collected")
        if collected is None:
            collected = [False] * len(groups["sizes"]) if keys is None else [list(k) == [_SMALL] for k in keys]
        return function("groups", sizes=list(groups["sizes"]), collected=list(collected), base=step.get("group_order"),
                        sort_groups=bool(step.get("sort_groups")), names=groups.get("groups"))
    grid = _grid(_first(ctx, inputs, "counts"))
    if grid is None:
        return None
    factors = _inputs_of(ctx, inputs, "factor")
    sets_input = _inputs_of(ctx, inputs, "sets")
    sets = _sets_axes(ctx, inputs, grid)
    if sets_input or set_order is not None or sets is not None:
        if sets is None or _by_name(set_order):
            return None
        sizes = ctx["refs"]["set_regions"](_flat(grid), sets, grid.get("cells_shown") or 0, mode="upset")["set_size"]
        return function("sets", n=len(sets), set_order=set_order, sizes=sizes)
    if not factors:
        return None
    shape = [int(d) for d in grid["shape"]]
    pick = next((k for k, (i, label, f) in enumerate(factors) if label == "x"), 0)
    if len(factors) != len(shape):
        return None
    levels = _levels_of(factors[pick][2])
    if levels is None or len(levels) != shape[pick]:
        return None
    stride = int(np.prod(shape[pick + 1:], dtype=np.int64))
    rows = int(np.prod(shape, dtype=np.int64))
    level_of_row = [(r // stride) % shape[pick] for r in range(rows)]
    heights = None
    if value is not None and not isinstance(value, dict):
        heights = _numbers(value)
        if heights is not None and len(heights) != rows:
            heights = None
    return function("axis", levels=levels, listed=step.get("group_order"), level_of_row=level_of_row, values=heights, sort=step.get("sort"),
                    reverse=bool(step.get("reverse")))


# --- count.range --------------------------------------------------------------------------------------------------------------------------------

def count_range_adapter(function, value, step, inputs, ctx):
    values_in = _inputs_of(ctx, inputs, "values")
    if values_in:
        data = values_in[0][2]
        if isinstance(data, dict):            # a value kind the page does not know makes no values step: the counts grid itself is carried (the page draws counts)
            data = data.get("counts")
    else:
        grid = _grid(_first(ctx, inputs, "counts"))
        data = None if grid is None else grid["counts"]
    lone = (step.get("min") is None) != (step.get("max") is None)
    if data is None and lone and (step.get("lo") is None or step.get("hi") is None) and (values_in or _inputs_of(ctx, inputs, "counts")):
        return None
    data_range = None
    if step.get("lo") is not None and step.get("hi") is not None:
        data_range = [step["lo"], step["hi"]]
    elif data is not None:
        x = np.asarray(data, dtype=np.float64).ravel()
        x = x[np.isfinite(x)]
        data_range = [float(x.min()), float(x.max())] if x.size else None
    mode = step.get("mode") or ""
    if step.get("view") == "3d":
        mode = "3d"
    return function(step.get("min"), step.get("max"), step.get("center"), mode=mode,
                    diverging=step.get("kind") == "measure" and step.get("stat") == "zscore", data_range=data_range)


# --- sets.regions -------------------------------------------------------------------------------------------------------------------------------

def set_regions_adapter(function, value, step, inputs, ctx):
    grid = _grid(_first(ctx, inputs, "counts"))
    if grid is None:
        return None
    axes = _sets_axes(ctx, inputs, grid)
    if axes is None:
        return None
    order = _own_step(ctx, "order.levels") or {}
    set_order = order.get("set_order")
    if _by_name(set_order):
        return None
    color = _step_of(ctx, "color", ("count.range",))
    mode = (color or {}).get("mode")
    return function(_flat(grid), axes, grid.get("cells_shown") or 0, mode=mode if mode in ("upset", "venn") else "upset", set_order=set_order,
                    sort=order.get("sort"), top=step.get("top"), min_size=step.get("min_size"), sort_reverse=bool(order.get("sort_reverse")))


# --- density.kde --------------------------------------------------------------------------------------------------------------------------------

def density_adapter(function, value, step, inputs, ctx):
    axes = []
    for i, label, factor in _inputs_of(ctx, inputs, "factor"):
        if factor is None or isinstance(factor, dict):
            continue
        column = np.asarray(factor)
        if column.dtype.kind in "biuf":
            axes.append((label, column))
    if not axes:
        return None
    adjust = step.get("adjust")
    kwargs = {"dims": len(axes)}
    if adjust is not None:
        kwargs["adjust"] = adjust
    results = {label: function(column, **kwargs) for label, column in axes}
    return next(iter(results.values())) if len(results) == 1 else results


# --- count.top_level ----------------------------------------------------------------------------------------------------------------------------

def top_level_adapter(function, value, step, inputs, ctx):
    grid = _grid(_first(ctx, inputs, "counts"))
    if grid is None:
        return None
    found = _inputs_of(ctx, inputs, "factor")
    shape = [int(d) for d in grid["shape"]]
    if len(found) != len(shape):
        return None
    at = next((k for k, (i, label, f) in enumerate(found) if label == "factor"), None)
    if at is None:
        return None
    levels = _levels_of(found[at][2])
    kept = [k for k in range(len(shape)) if k != at]
    rows = int(np.prod([shape[k] for k in kept], dtype=np.int64)) if kept else 1
    counts = np.asarray(grid["counts"]).ravel()
    cells = []
    for c in range(counts.size):
        index = np.unravel_index(c, shape)
        row = 0
        for k in kept:
            row = row * shape[k] + int(index[k])
        cells.append((row, int(index[at]), float(counts[c])))
    return function(cells, rows, shape[at], levels if levels is not None and len(levels) == shape[at] else None)


ADAPTERS = {
    "order.levels@1": order_levels_adapter,
    "count.top_level@1": top_level_adapter,
    "bar.height@1": bar_height_adapter,
    "count.range@1": count_range_adapter,
    "sets.regions@1": set_regions_adapter,
    "density.kde@1": density_adapter,
}
