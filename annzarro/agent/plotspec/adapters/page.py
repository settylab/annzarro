"""Adapters of the page family: what the page does to a colour and to the points of a Cell Plot, and a Cell-Gene colour bar.

What a node's value is, for each rule:

* ``color.log10@1``: the node of a colour (aspect ``color``). It consumes the colour column over the node's rows (a numeric array) and returns
  the log10 colours (a float64 array, NaN for a missing value); with the step's ``on`` false the column is returned unchanged. The floor the
  reference also returns is not part of the value (the specification names it an output of the server).
* ``points.drop@1`` stops (named) on an axis by a grouping, on a Color row that hides levels of a categorical colour (``hiddenLevels``, kept by the
  builder in the node's ``settings``), and as the two stops below. ``off_hidden`` is the page's exclusive ``off`` count, not its ``filterStats.offHidden``.
* ``points.drop@1``: the node of the mask (aspect ``mask``), with no source. It reads its inputs by aspect: ``x`` and ``y`` (and ``z``
  when present) are the axis columns over the rows, ``color`` (when present) the colour: a numeric array, a text array, or a factor
  ``{"codes", "levels"}`` (a colour by a grouping; code -1 is missing). The value is the dict ``drawn_points`` returns (``mask``,
  ``drawn``, ``no_xyz``, ``no_color``, ``outliers``, ``color_nan``, ``color_outliers``) plus, for a numeric colour only, two keys the
  colour scale reads: ``color`` (the colour values the mask was made from, float64) and ``keep`` (the points drawn apart from the outlier
  rule: the mask a second call of ``drawn_points`` with ``hide_outliers`` off gives).
* ``color.domain@1``: the node of the colour scale (aspect ``colorScale``), no source. It reads the input of aspect ``mask`` (the dict
  above) and returns ``[lo, hi]``, the range ``color_domain`` gives over the colours of the mask's dict. The log flag is that of the
  ``color.log10`` step of the mask's colour node (found through the specification); a mask with no ``color`` key (a categorical colour,
  or no colour) gives None. ``first_load`` is True (the document is drawn for the first time, so typed Min and Max of an unlocked range hold, as in lane 10); ``locked_limits`` is the page's own state, not in the specification: the reference default.
* ``draw.order@1``: the node of the draw order (aspect ``draw``), no source. It reads ``color`` (a numeric array: required; a factor gives the
  points' own order, a categorical colour is not sorted), ``colorScale`` (``[lo, hi]``, optional: absent or None, the range is the data's)
  and ``z`` (present: a 3D plot is not sorted). The value is the order, an int64 array of positions in the node's rows, over ALL points
  of the colour (the mask is not read). ``centred`` is the ``center`` of the ``color.domain`` step of the colour scale; the colour map
  name is not in the specification, so a diverging map is not recognised here.
* ``cellgene.range@1``: a colour bar (no node of the specification has it yet). It consumes a matrix of rows by groups (a 2D array) and
  returns ``[lo, hi]`` over all its rows. ``limits`` is ``[min, max]`` (an entry that is not a number is not set). ``dot_min``, ``dot_max`` and
  ``height_limits`` are other ranges the reference does not compute.

Plain Python: numpy and the standard library only.
"""
import re

import numpy as np

NEEDS = {
    "color.log10@1": (),
    "points.drop@1": ("x", "y"),
    "color.domain@1": ("mask",),
    "draw.order@1": ("color",),
    "cellgene.range@1": (),
}


def _base(aspect):
    return str(aspect).split(":")[0]


def _find(ctx, inputs, name):
    """(position, value) of the first input whose aspect is ``name``; (None, None) when there is none."""
    for i, aspect in enumerate(ctx.get("aspects") or []):
        if _base(aspect) == name and i < len(inputs):
            return i, inputs[i]
    return None, None


def _input_node(ctx, position):
    """The specification's node behind input ``position`` of this node, or {}."""
    names = (ctx.get("node") or {}).get("inputs") or []
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    return nodes.get(names[position], {}) if position is not None and position < len(names) else {}


def _step_of(node, rule):
    for step in node.get("steps") or []:
        if str(step.get("rule", "")).split("@")[0] == rule:
            return step
    return None


def _is_factor(value):
    return isinstance(value, dict) and "codes" in value and "levels" in value


#: JavaScript's WhiteSpace and LineTerminator, which parseFloat skips before the number.
_JS_SPACE = "\t\n\v\f\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
#: The prefix parseFloat reads: a sign, then Infinity or a decimal literal (digits with an optional point and exponent, or a point and digits).
_JS_FLOAT = re.compile(r"[+-]?(?:Infinity|[0-9]+\.?[0-9]*(?:[eE][+-]?[0-9]+)?|\.[0-9]+(?:[eE][+-]?[0-9]+)?)")


class TextColourReadAsNumbers(Exception):
    """A text colour that the page reads as numbers (array-stats.js inferValueType): what it then draws of the strings is not computed here."""


class ColourValuesNotMirrored(Exception):
    """A colour with a value of a type the page's inferValueType is not mirrored for."""


def _parses(text):
    """True when JavaScript's ``!Number.isNaN(parseFloat(text))``: the text, after leading white space, starts with a number."""
    return _JS_FLOAT.match(text.lstrip(_JS_SPACE)) is not None


def _page_kind(items, max_sample=1000):
    """``inferValueType`` of array-stats.js over a list of values: 'numerical' or 'categorical'.

    Present values only (None and a float NaN are missing; the text "NaN" is present), the sampling stride ``max(1, floor(n / (4 * max_sample)))``
    from the start until ``max_sample`` present values were seen, booleans 80% or more: categorical, ``parseFloat`` not NaN for 80% or more:
    numerical. A value that is no text, number, boolean or None is the stop ``ColourValuesNotMirrored``."""
    n = len(items)
    if not n:
        return "categorical"
    present = numeric = booleans = 0
    for i in range(0, n, max(1, n // (max_sample * 4))):
        if present >= max_sample:
            break
        v = items[i]
        if v is None or (isinstance(v, float) and v != v):
            continue
        if isinstance(v, (bool, np.bool_)):
            present += 1
            booleans += 1
        elif isinstance(v, str):
            present += 1
            numeric += _parses(v)
        elif isinstance(v, (int, float, np.integer, np.floating)):
            present += 1
            numeric += 1
        else:
            raise ColourValuesNotMirrored("a colour value of type %s: the page's numerical-or-categorical rule is not mirrored for it" % type(v).__name__)
    if present == 0 or booleans / present >= 0.8:
        return "categorical"
    return "numerical" if numeric / present >= 0.8 else "categorical"


def _numeric(value):
    """True for a colour the page draws as numbers: a numeric array (or a list of numbers and None) that is no boolean and lists no categories.

    The page draws a boolean column as categories (array-stats.js inferValueType: booleans count as categorical; plot-make.js convertBooleans
    labels them "true"/"false") and a column with ``categories`` as categorical (plot-make.js ``data.categories[key]``), whatever the dtype of
    its values: the reader tags such a column with ``categories`` (export.py ``_Tagged``). A column of text (or of text and booleans among
    other values) is judged as the page judges it, ``_page_kind``: categories are False; numbers are the stop ``TextColourReadAsNumbers``, since
    what the page then draws of a string (plot-make.js keeps the strings; Hide NaN coerces with ``isNaN``, which is no ``parseFloat``) is not computed."""
    if _is_factor(value) or getattr(value, "categories", None) is not None:
        return False
    array = np.asarray(value)
    if array.dtype.kind == "b":
        return False
    if array.dtype.kind in "fiu":
        return True
    if array.dtype.kind not in "OU":
        return False
    items = array.ravel().tolist()
    if array.dtype.kind == "O" and not any(isinstance(v, (str, bool, np.bool_)) for v in items):
        return True
    if _page_kind(items) == "numerical":
        raise TextColourReadAsNumbers("the page reads this text colour as numbers (at least 80% of its values start with a number); how it draws them is not computed here")
    return False


def _labels(value):
    """A factor as the list of its labels, None for the missing; any other value as it is."""
    if _is_factor(value):
        levels = list(value["levels"])
        return [None if c < 0 else levels[c] for c in np.asarray(value["codes"]).tolist()]
    return value


#: The stops of a mask, named (the script prints the class name): a table filter that is not computed, and a table that keeps the other points
#: while the page would hide a grey one.
#: ``HiddenLevels``: the Color row hides legend entries of a categorical colour; ``AxisByGrouping``: an axis of the plot is a grouping.
TableFilterNotComputed, GreyPointWouldBeHidden, HiddenLevels, AxisByGrouping = (
    type(name, (Exception,), {}) for name in ("TableFilterNotComputed", "GreyPointWouldBeHidden", "HiddenLevels", "AxisByGrouping"))


def _log10(function, value, step, inputs, ctx):
    if value is None:
        return None
    if step.get("on") is False:
        return value
    if not _numeric(value):
        return value                    # the page logs a numerical colour only (plot-make.js applyLogColor); a categorical one stays as it is
    floor = step.get("floor")
    logs, used = function(value, floor)
    return logs


def _greys_differ(function, ctx, inputs, x, y, z, colors, kind, given, result):
    """True when the page would draw a point the script drops: a table that keeps the other points (removeNonTableEntries off).

    The page then hides a missing or an outlying colour on the table's points only (plot-make.js:2193-2207), and the other points are
    drawn grey. The reference has no such rule, so it is applied as it stands only when it drops no point outside the table."""
    _, rows = _find(ctx, inputs, "rows")
    if rows is None:
        return False                    # the caller has stopped on a rows input that is not computed (it is no "no table")
    count = len(x)
    mine = ctx.get("rows")
    positions = np.arange(count, dtype=np.int64) if mine is None else np.asarray(mine, dtype=np.int64)
    grey = ~np.isin(positions, np.asarray(rows, dtype=np.int64))
    if positions.size != count or not grey.any():
        return False
    plain = function(x, y, z, colors, kind, False, False, given["color_min"], given["color_max"])["mask"]
    return bool(np.any((plain != result["mask"])[grey]))


def _without_off_groups(factor, result):
    """The mask without the cells of a group turned off in the grouping that colours the plot (the page leaves them out: ``series.hide``,
    plot-make.js offMask). ``off_hidden`` counts the cells that were otherwise drawn: the page's ``exclusive.off``, not its ``filterStats.offHidden``,
    which counts every off cell, whether another rule dropped it or not."""
    shown = factor.get("shown")
    levels = factor["levels"]
    if shown is None or len(shown) != len(levels) or all(shown):
        return result
    codes = np.asarray(factor["codes"], dtype=np.int64)
    off = np.zeros(codes.shape, dtype=bool)
    present = codes >= 0
    off[present] = ~np.asarray(shown, dtype=bool)[codes[present]]
    mask = result["mask"] & ~off
    return dict(result, mask=mask, drawn=int(np.count_nonzero(mask)), off_hidden=int(np.count_nonzero(result["mask"] & off)))


def _mask(function, value, step, inputs, ctx):
    _, x = _find(ctx, inputs, "x")
    _, y = _find(ctx, inputs, "y")
    if x is None or y is None:
        return None
    iz, z = _find(ctx, inputs, "z")
    ic, color = _find(ctx, inputs, "color")
    if iz is not None and z is None:
        return None
    if ic is not None and color is None:
        return None
    if any(_is_factor(axis) for axis in (x, y, z)):
        raise AxisByGrouping("an axis that is a grouping: the page's off groups and groups' places on the axis are not computed here")
    ir, rows = _find(ctx, inputs, "rows")
    if ir is not None and rows is None and (step.get("hide_nan") or step.get("hide_outliers")):
        raise TableFilterNotComputed("the table's points are not known, so which grey points the page hides is not")
    kind = "numerical" if color is None or _numeric(color) else "categorical"
    hidden = (ctx.get("node") or {}).get("settings", {}).get("hiddenLevels")
    if hidden and color is not None and kind == "categorical":
        raise HiddenLevels("the colour's legend hides levels (%d); the page leaves their points out and counts them apart, which is not computed" % len(hidden))
    colors = _labels(color) if kind == "categorical" else color
    units = _scale_units(ctx)
    log = _drawn_in_log(_input_node(ctx, ic))
    given = {"hide_nan": bool(step.get("hide_nan")), "hide_outliers": bool(step.get("hide_outliers")),
             "color_min": _bound_in_drawn_units(step.get("min"), units, log),
             "color_max": _bound_in_drawn_units(step.get("max"), units, log)}
    result = function(x, y, z, colors, kind, given["hide_nan"], given["hide_outliers"], given["color_min"], given["color_max"])
    if color is not None and kind == "numerical":
        keep = result["mask"]
        if given["hide_outliers"]:
            keep = function(x, y, z, colors, kind, given["hide_nan"], False, given["color_min"], given["color_max"])["mask"]
        result = dict(result, color=np.asarray(color, dtype=np.float64), keep=keep)
    if _greys_differ(function, ctx, inputs, x, y, z, colors, kind, given, result):
        raise GreyPointWouldBeHidden("the page hides a missing or outlying colour on the table's points only; the reference drops it everywhere")
    if _is_factor(color):
        result = _without_off_groups(color, result)
    return result


def _bound_in_drawn_units(value, units, log):
    """A typed colour bound as the colours are drawn: under Log a bound in data units is log10 of it (array-stats.js restoreColorRange,
    colorBoundFromData); at or below 0 it has no value here."""
    if not (units == "data" and log) or value is None or not np.isfinite(value):
        return value
    return float(np.log10(value)) if value > 0 else None


def _drawn_in_log(colour_node):
    """True when the colour node of the plot has a ``color.log10`` step that is on."""
    step = _step_of(colour_node, "color.log10")
    return step is not None and step.get("on") is not False


def _scale_units(ctx):
    """``units`` of the ``color.domain`` step of this panel's colour scale, None when there is none."""
    panel = (ctx.get("node") or {}).get("panel")
    for node in ((ctx.get("spec") or {}).get("nodes") or {}).values():
        if panel is not None and node.get("panel") == panel and _base(node.get("aspect", "")) == "colorScale":
            step = _step_of(node, "color.domain")
            if step is not None:
                return step.get("units")
    return None


def _domain(function, value, step, inputs, ctx):
    im, mask = _find(ctx, inputs, "mask")
    if not isinstance(mask, dict):
        return None
    if mask.get("color") is None:
        ctx.get("quiet", []).append("the colour is categories or none: it has no range")
        return None
    colour_node = None
    mask_node = _input_node(ctx, im)
    nodes = (ctx.get("spec") or {}).get("nodes") or {}
    for name in mask_node.get("inputs") or []:
        if _base((nodes.get(name) or {}).get("aspect", "")) == "color":
            colour_node = nodes[name]
    logged = _step_of(colour_node or {}, "color.log10")
    log = bool(logged is not None and logged.get("on") is not False)
    options = {"locked": bool(step.get("locked")), "center": bool(step.get("center")), "hide_outliers": bool(step.get("hide_outliers")),
               "log": log}
    units = step.get("units")
    low, high = function(mask["color"], step.get("min"), step.get("max"), options["locked"], options["center"], options["hide_outliers"],
                         options["log"], "drawn" if units is None else units, True, None, mask["keep"])
    return [low, high]


def _order(function, value, step, inputs, ctx):
    ic, color = _find(ctx, inputs, "color")
    if color is None:
        return None
    iz, z = _find(ctx, inputs, "z")
    by_color = step.get("by_color")
    by_color = True if by_color is None else bool(by_color)
    if _is_factor(color) or not _numeric(color):
        count = len(color["codes"]) if _is_factor(color) else len(color)
        return function(np.zeros(count), None, False, None, None, False, False)
    iscale, scale = _find(ctx, inputs, "colorScale")
    low = high = None
    if scale is not None:
        low, high = scale[0], scale[1]
    centred = bool((_step_of(_input_node(ctx, iscale), "color.domain") or {}).get("center"))
    return function(color, None, centred, low, high, by_color, z is not None)


def _range(function, value, step, inputs, ctx):
    if value is None:
        return None
    limits = step.get("limits")
    low = high = None
    if isinstance(limits, (list, tuple)):
        low = limits[0] if len(limits) > 0 and isinstance(limits[0], (int, float)) else None
        high = limits[1] if len(limits) > 1 and isinstance(limits[1], (int, float)) else None
    center = step.get("center")
    return list(function(value, None, low, high, center))


ADAPTERS = {
    "color.log10@1": _log10,
    "points.drop@1": _mask,
    "color.domain@1": _domain,
    "draw.order@1": _order,
    "cellgene.range@1": _range,
}
