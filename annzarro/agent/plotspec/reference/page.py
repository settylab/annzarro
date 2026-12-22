"""Reference functions of what the page does to a colour and to the points of a Cell or Gene Plot, and of a Cell-Gene colour bar: the
definition in Python of the page's own computation, equal to it. The rules are ``color.log10``, ``color.domain``, ``points.drop``,
``draw.order``, ``cellgene.range`` and (``categorical_colours``) ``colour.categorical``.

They work on plain numpy arrays and lists, which is what the evaluator hands them. The page's missing value is NaN (a float array), and where a
function takes a list it also reads ``None`` as missing. Held to the page by ``tests/js/reference-page-vectors.test.mjs`` and
``tests/agent/plotspec/test_reference_page.py`` (design 11.5): a number the page holds as float32 is identical after rounding to float32,
a float64 within 1e-9 relative (chosen), a count, a mask, an order and a list of levels identical. Where the page's number is a float32
(the colour domain, the log floor) the function returns the float64 that holds it, and the specification writes ``np.float32(x)``.

Signatures (a parameter marked "chosen" is this module's choice; the page reads a settings object):

* ``log_color_values(values, floor=None)`` returns ``(values, floor)``: the log10 colours (float64) and the floor used (the least positive
  value when none is given; ``None`` and every value NaN when there is none).
* ``color_domain(values, color_min, color_max, center, log, units, keep)`` returns ``(lo, hi)``. ``values`` is the colour of every point;
  ``keep`` (chosen) the points drawn apart from the outlier rule (the mask of ``drawn_points`` with ``hide_outliers`` off), all when
  ``None``; ``units`` is ``colorRangeUnits`` ("data" reads a bound as data units under Log).
* ``drawn_points(x, y, z, color, colour_kind, hide_nan, hide_outliers, color_min, color_max, center)`` returns a dict: ``mask`` (a bool array),
  ``drawn``, ``no_xyz``, ``no_color``, ``outliers`` (each hidden point counted once, under the first reason that applies, so
  ``drawn + no_xyz + no_color + outliers`` is the number of points), ``color_nan`` and ``color_outliers`` (the page's own counts, which
  also count a point that is hidden for another reason). A table filter and a group turned off are other rules and not read.
* ``draw_order(colors, scale, centred, color_min, color_max, by_color, three_d)`` returns the point indexes (int64) from the one drawn
  first to the one on top. ``scale`` is the colour map's name; ``by_color`` is Strong on top; ``three_d`` (chosen) skips the sort.
* ``color_range(values, rows, color_min, color_max, center)`` returns ``(lo, hi)`` of one colour bar over the rows of a matrix of
  rows by groups. The page applies Min, Max and Center to the genes' bar only; a section's own bar takes none.
* ``categorical_colours(values, categories, palette, stored, palette_colours, default_colours, rank_of)`` returns the levels in the order
  they are drawn, their cells, their colours, the palette source that won, the colour groups of a column with more than 64 levels, and
  the cells with no category. ``palette_colours`` (chosen) are the colours of the named palette for ``len(levels)`` levels, or for the 64
  groups when there are more than 64 (``None`` when the name is not known); ``default_colours`` those of the default palette: the page
  generates them, and the specification's palette tables are the evaluator's to hold. ``rank_of`` maps a level to its rank over the WHOLE
  column (the server's ``rank_codes``: most cells first, ties by category order); without it the levels are ranked over the points given.

An infinite colour is no value, as a missing one: it is no end of the range and never an outlier, and Hide NaN hides it.
"""
import math
import re

import numpy as np

from . import rule
from .rows import _JS_SPACE, js_to_number

#: the colour maps whose draw order is by |v| whatever the range (utils/color-scales.js DIVERGING_SCALES)
DIVERGING_SCALES = ("RdBu", "Picnic", "Bluered")
#: categories past which a column is drawn in colour groups, rank r in colour r mod 64 (utils/categories.js GROUP_COLOURS)
GROUP_COLOURS = 64
#: a string Plotly can draw as a colour (utils/uns-palette.js COLOUR)
_COLOUR = re.compile(r"^(#([0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})|(rgb|hsl)a?\([^)]*\)|[a-z]+)$", re.IGNORECASE)


def _floats(values):
    """``values`` as float64, None as NaN."""
    return np.asarray([math.nan if v is None else v for v in values] if isinstance(values, (list, tuple)) else values, dtype=np.float64)


@rule("color.log10", 2)
def log_color_values(values, floor=None):
    """log10 colours: ``v > f ? log10(v) : log10(f)`` with ``f`` the floor, else the least positive value; a missing or infinite value is missing."""
    v = _floats(values)
    f = float(floor) if floor is not None and floor > 0 else None
    if f is None:
        positive = v[(v > 0) & (v < math.inf)]
        f = float(positive.min()) if positive.size else None
    if f is None:
        return np.full(v.shape, math.nan), None
    with np.errstate(divide="ignore", invalid="ignore"):
        logs = np.where(v > f, np.log10(np.where(v > f, v, 1.0)), math.log10(f))
    return np.where(np.isfinite(v), logs, math.nan), f


def _bound(v, log):
    """A typed bound in data units as it is drawn: ``log10(v)`` under Log, none at or below 0 (array-stats.js ``restoreColorRange``)."""
    if not log or v is None or not math.isfinite(v):
        return v
    return math.log10(v) if v > 0 else None


@rule("color.domain", 2)
def color_domain(values, color_min=None, color_max=None, center=False, log=False, units="drawn", keep=None):
    """The colour range drawn (color-bound.js ``colourRange``): the typed bounds, one that is not typed the least or greatest finite value of the
    points drawn apart from the outlier rule (NaN when there is none); centred, ``-m`` and ``m`` with ``m`` the larger absolute limit."""
    v = _floats(values)
    if units == "data":
        color_min, color_max = _bound(color_min, log), _bound(color_max, log)
    shown = v[np.isfinite(v) if keep is None else np.isfinite(v) & np.asarray(keep, dtype=bool)]
    low = float(color_min) if color_min is not None else float(shown.min()) if shown.size else math.nan
    high = float(color_max) if color_max is not None else float(shown.max()) if shown.size else math.nan
    m = math.nan if math.isnan(low) or math.isnan(high) else max(abs(low), abs(high))
    return (-m, m) if center and m > 0 else (low, high)


def _has_axis_value(v):
    """Whether an axis value is a point the page can place: a number or a label; missing is None, NaN and ''
    (plot-make.js hasAxisValue). An infinity is a value."""
    if v is None or (isinstance(v, str) and v == ""):
        return False
    if isinstance(v, (float, np.floating)):
        return not math.isnan(v)
    return True


_THOUSANDS = re.compile("[%s]*[+-]?[0-9]{1,3}(,[0-9]{3})+([.][0-9]*)?[%s]*" % (_JS_SPACE, _JS_SPACE))


def number_of(text):
    """The number the page takes a text for, NaN when not all of it is one (array-stats.js ``numberOf``): ``Number(text)``, thousands commas allowed,
    and a blank text is none."""
    if not text.strip(_JS_SPACE):
        return math.nan
    return js_to_number(text.replace(",", "") if _THOUSANDS.fullmatch(text) else text)


def text_reads_as_numbers(values, sample=1000):
    """Whether the page takes a column of texts (None missing) for a numerical one: 80 % or more of the first ``sample`` present values of every
    ``n // (4 * sample)``-th are numbers (:func:`number_of`; array-stats.js ``inferValueType``)."""
    present = [v for v in values[::max(1, len(values) // (4 * sample))] if v is not None][:sample]
    return bool(present) and sum(1 for v in present if not math.isnan(number_of(v))) / len(present) >= 0.8


def _missing_category(v):
    """plot-make-helper.js isMissingCategory."""
    return v is None or (isinstance(v, str) and v.lower() in ("", "nan")) or (isinstance(v, (float, np.floating)) and math.isnan(v))


@rule("points.drop", 2)
def drawn_points(x, y, z=None, color=None, colour_kind="numerical", hide_nan=False, hide_outliers=False, color_min=None, color_max=None,
                 center=False):
    """Which points are drawn: not those with no x, y or z (``z`` only when it is given), not those with no colour when ``hide_nan`` is on
    (a numerical colour that is not finite, a categorical one that is missing), and with ``hide_outliers`` not those of a finite colour
    outside the range drawn (``color_domain`` of the points the other reasons leave; the bounds in drawn units). See the module docstring
    for the dict returned."""
    n = len(x)
    zeros = {"drawn": 0, "no_xyz": 0, "no_color": 0, "outliers": 0, "color_nan": 0, "color_outliers": 0}
    if n == 0:
        return {"mask": np.zeros(0, dtype=bool), **zeros}
    has_x = np.array([_has_axis_value(v) for v in x], dtype=bool)
    has_y = np.array([_has_axis_value(v) for v in y], dtype=bool)
    has_z = np.array([_has_axis_value(v) for v in z], dtype=bool) if z is not None else np.ones(n, dtype=bool)
    coords = has_x & has_y & has_z
    valid = np.ones(n, dtype=bool)
    inside = np.ones(n, dtype=bool)
    color_nan = color_outliers = 0
    if color is not None and colour_kind == "numerical":
        c = _floats(color)
        if hide_nan:
            valid = np.isfinite(c)
            color_nan = int(np.count_nonzero(~valid))
        if hide_outliers:
            low, high = color_domain(c, color_min, color_max, center, keep=coords & valid)
            inside = ~np.isfinite(c) | ((c >= low) & (c <= high))
            color_outliers = int(np.count_nonzero(~inside))
    elif color is not None and colour_kind == "categorical" and hide_nan:
        valid = np.array([not _missing_category(v) for v in color], dtype=bool)
        color_nan = int(np.count_nonzero(~valid))
    mask = coords & valid & inside
    no_xyz = int(np.count_nonzero(~coords))
    no_color = int(np.count_nonzero(coords & ~valid))
    outliers = int(np.count_nonzero(coords & valid & ~inside))
    return {"mask": mask, "drawn": int(np.count_nonzero(mask)), "no_xyz": no_xyz, "no_color": no_color, "outliers": outliers,
            "color_nan": color_nan, "color_outliers": color_outliers}


@rule("draw.order", 1)
def draw_order(colors, scale=None, centred=False, color_min=None, color_max=None, by_color=True, three_d=False):
    """The draw order: a stable ascending sort of the points by ``abs(v)`` (centred, or a diverging map, or a range that is empty or not
    finite) or by the value normalised to the range and clamped to 0 and 1, a missing (non-finite) value first, ties in point order. The
    range is ``color_min`` and ``color_max``, else the finite min and max of the colours. Strong on top off, or 3D: the points' own order."""
    v = _floats(colors)
    if not by_color or three_d:
        return np.arange(v.size, dtype=np.int64)
    finite = np.isfinite(v)
    low, high = color_min, color_max
    if low is None:
        low = float(v[finite].min()) if finite.any() else math.inf
    if high is None:
        high = float(v[finite].max()) if finite.any() else -math.inf
    with np.errstate(invalid="ignore", over="ignore"):
        if centred or scale in DIVERGING_SCALES or not (math.isfinite(low) and math.isfinite(high) and high > low):
            key = np.abs(v)
        else:
            key = np.where(v <= low, 0.0, np.where(v >= high, 1.0, (v - low) / (high - low)))
    key = np.where(finite, key, -math.inf)
    return np.argsort(key, kind="stable").astype(np.int64)


@rule("cellgene.range", 1)
def color_range(values, rows=None, color_min=None, color_max=None, center=None):
    """The colour range of a bar over ``rows`` of the matrix: the lowest and highest value that is not NaN, ``color_min`` and ``color_max``
    where set, ``0, 1`` when either end is not finite, symmetric about ``center`` where set, and never empty (``lo - 0.5, lo + 0.5``)."""
    m = np.asarray(values, dtype=np.float64)
    low, high = math.inf, -math.inf
    for r in (range(m.shape[0]) if rows is None else rows):
        part = m[r][~np.isnan(m[r])]
        if part.size:
            if part.min() < low:
                low = float(part.min())
            if part.max() > high:
                high = float(part.max())
    if color_min is not None:
        low = color_min
    if color_max is not None:
        high = color_max
    if not (math.isfinite(low) and math.isfinite(high)):
        low, high = 0.0, 1.0
    if center is not None:
        half = max(abs(high - center), abs(center - low))
        low, high = center - half, center + half
    return (float(low), float(high)) if high > low else (float(low - 0.5), float(low + 0.5))


def _usable_stored(colours, n):
    """The stored colours when they fit ``n`` levels: a list of at least ``n`` of which the first ``n`` are colours (uns-palette.js)."""
    if not isinstance(colours, (list, tuple)) or len(colours) < n or not n > 0:
        return None
    return list(colours) if all(isinstance(c, str) and _COLOUR.match(c.strip()) for c in colours[:n]) else None


@rule("colour.categorical", 1)
def categorical_colours(values, categories=None, palette="uns", stored=None, palette_colours=None, default_colours=None, rank_of=None):
    """The levels of a categorical colour column in the order they are drawn, with their cells and colours (processCategories).

    The levels are ``categories`` then each other value in the order it first appears; a missing value (None, NaN, '' or 'nan' in any
    case) is in none and counted in ``missing``. Up to 64 levels, level ``i`` has colour ``i`` of the palette that won: under ``"uns"``
    the stored colours when there are as many as levels and the ones used are colours, else the named palette (``source`` "palette"),
    else the default (``source`` "default"). Past 64 levels the stored colours are not used: level rank ``r`` (most cells first, ties by
    category order) is in group ``r % 64`` and has the colour of that group, and one group is drawn at a time. A level with no cell is
    in ``levels`` and not drawn."""
    levels = list(categories) if categories is not None else []
    slot = {}
    for i, level in enumerate(levels):
        slot.setdefault(level, i)
    cells = [0] * len(levels)
    missing = 0
    for v in values:
        if _missing_category(v):
            missing += 1
            continue
        i = slot.get(v)
        if i is None:
            i = len(levels)
            levels.append(v)
            slot[v] = i
            cells.append(0)
        cells[i] += 1
    n = len(levels)
    grouped = n > GROUP_COLOURS
    named = palette if palette not in (None, "", "uns", "default") else None
    colours, source = default_colours, "default"
    if grouped:
        if named and palette_colours is not None:
            colours, source = palette_colours, "palette"
    elif palette == "uns" and _usable_stored(stored, n) is not None:
        colours, source = _usable_stored(stored, n), "stored"
    elif palette != "uns" and named and palette_colours is not None:
        colours, source = palette_colours, "palette"
    result = {"levels": levels, "cells": cells, "source": source, "grouped": grouped, "missing": missing}
    if not grouped:
        result.update(colours=[colours[i % len(colours)] for i in range(n)], rank=None, group=None, groups=[])
        return result
    local = {i: r for r, i in enumerate(sorted((i for i in range(n) if cells[i] > 0), key=lambda i: (-cells[i], i)))}
    unranked = n
    rank, group, present = [None] * n, [None] * n, {}
    for i in range(n):
        if cells[i] == 0:
            continue
        r = local[i] if rank_of is None else rank_of.get(levels[i], -1)
        if r < 0:
            r = unranked
            unranked += 1
        rank[i], group[i] = r, r % GROUP_COLOURS
        present.setdefault(group[i], []).append((r, i))
    groups = [{"group": g, "colour": colours[g], "cells": sum(cells[i] for _, i in members),
               "levels": [levels[i] for _, i in sorted(members)]} for g, members in sorted(present.items())]
    result.update(colours=[None if g is None else colours[g] for g in group], rank=rank, group=group, groups=groups)
    return result
